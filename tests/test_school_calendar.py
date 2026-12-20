"""관리자 '📅 학사 일정' (/admin/calendar, db/010): 학생이 앱을 쓰지 않는 날(시험·방학·휴일·행사)을 CSV 로 올린다.
CSV 해석·기간 묶기·월별 집계는 순수 함수로, 화면은 체험 DB(app/demo.DemoDB)로 시험한다. 실제 DB 는 쓰지 않는다."""
import re
import unittest
from datetime import date, timedelta

from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

from app import dashboards, demo, stats
from app import school_calendar as SC
from app.server import Guard
from app.store import Store, StoreError, is_school_day

CFG = demo.config()

HEAD = "시작일,종료일,구분,이름\n"


class ParseTest(unittest.TestCase):
    def test_korean_header_range_and_single_day(self):
        rows, problems = SC.parse_calendar(HEAD + "2026-10-05,2026-10-07,시험,2학기 중간고사\n2026-10-09,,휴일,한글날\n")
        self.assertEqual(problems, [])
        self.assertEqual([(r["exception_date"], r["kind"], r["title"]) for r in rows],
                         [("2026-10-05", "exam", "2학기 중간고사"), ("2026-10-06", "exam", "2학기 중간고사"),
                          ("2026-10-07", "exam", "2학기 중간고사"), ("2026-10-09", "holiday", "한글날")])

    def test_english_header_and_date_formats(self):
        rows, problems = SC.parse_calendar("start,end,kind,title\n2026.7.20,2026/07/22,vacation,여름방학\n")
        self.assertEqual(problems, [])
        self.assertEqual([r["exception_date"] for r in rows], ["2026-07-20", "2026-07-21", "2026-07-22"])
        self.assertTrue(all(r["kind"] == "vacation" for r in rows))

    def test_kind_words(self):
        text = HEAD + "".join(f"2026-11-{i + 1:02d},,{w},x\n" for i, w in enumerate(
            ["중간고사", "기말고사", "여름방학", "겨울방학", "대체공휴일", "재량휴업일", "공휴일", "체육대회", "행사"]))
        rows, problems = SC.parse_calendar(text)
        self.assertEqual(problems, [])
        self.assertEqual([r["kind"] for r in rows],
                         ["exam", "exam", "vacation", "vacation", "holiday", "holiday", "holiday", "event", "event"])

    def test_problems_have_row_numbers_and_nothing_partial(self):
        rows, problems = SC.parse_calendar(HEAD + "2026-10-05,2026-10-04,시험,거꾸로\n2026-13-01,,휴일,없는 달\n"
                                                  "2026-10-10,,뭔가,모르는 구분\n,,휴일,날짜 없음\n")
        self.assertEqual(len(problems), 4)
        for n, p in zip((2, 3, 4, 5), problems):
            self.assertIn(f"{n}행", p)

    def test_missing_columns(self):
        rows, problems = SC.parse_calendar("날짜,이름\n2026-10-05,x\n")
        self.assertEqual(rows, [])
        self.assertTrue(problems and "시작일" in problems[0])

    def test_too_long_range(self):
        _, problems = SC.parse_calendar(HEAD + "2026-01-01,2026-12-31,방학,너무 김\n")
        self.assertTrue(problems and "2행" in problems[0])

    def test_overlap_later_row_wins_and_is_counted(self):
        rows, problems = SC.parse_calendar(HEAD + "2026-12-21,2026-12-31,방학,겨울방학\n2026-12-25,,휴일,성탄절\n")
        self.assertEqual(problems, [])
        by = {r["exception_date"]: r for r in rows}
        self.assertEqual((by["2026-12-25"]["kind"], by["2026-12-25"]["title"]), ("holiday", "성탄절"))
        self.assertEqual(len(rows), 11)
        self.assertEqual(SC.overlaps(HEAD + "2026-12-21,2026-12-31,방학,겨울방학\n2026-12-25,,휴일,성탄절\n"), 1)

    def test_ranges_group_consecutive_same_kind_and_title(self):
        rows, _ = SC.parse_calendar(HEAD + "2026-10-05,2026-10-07,시험,중간\n2026-10-09,,휴일,한글날\n2026-10-12,2026-10-13,시험,중간\n")
        self.assertEqual(SC.ranges(rows), [
            {"start": "2026-10-05", "end": "2026-10-07", "kind": "exam", "title": "중간", "days": 3},
            {"start": "2026-10-09", "end": "2026-10-09", "kind": "holiday", "title": "한글날", "days": 1},
            {"start": "2026-10-12", "end": "2026-10-13", "kind": "exam", "title": "중간", "days": 2}])

    def test_month_summary_counts_weekdays_only(self):
        # 2026-10-03(토)·04(일)은 원래 쉬는 날이라 세지 않는다
        rows, _ = SC.parse_calendar(HEAD + "2026-10-02,2026-10-07,시험,중간\n2026-11-02,,휴일,재량\n")
        s = SC.month_summary(rows, ["2026-10", "2026-11", "2026-12"])
        self.assertEqual(s["2026-10"], {"exam": 4})
        self.assertEqual(s["2026-11"], {"holiday": 1})
        self.assertEqual(s["2026-12"], {})


class ExamCountsAsNoAppDayTest(unittest.TestCase):
    """시험 기간도 '앱을 쓰지 않는 날': 목표 달성률 분모·연속일·미접속 계산에서 빠진다."""

    def test_exam_day_is_not_school_day(self):
        rows, _ = SC.parse_calendar(HEAD + "2026-10-05,2026-10-07,시험,중간\n")
        exc = {r["exception_date"] for r in rows}
        self.assertFalse(is_school_day(date(2026, 10, 6), exc))
        self.assertEqual(stats.school_days_in_month("2026-10", set()) - stats.school_days_in_month("2026-10", exc), 3)


class StoreTest(unittest.TestCase):
    def test_rows_without_kind_column_fall_back_to_holiday(self):
        db = demo.DemoDB({"calendar_exceptions": [{"exception_date": "2026-10-09", "title": "한글날"}]})
        rows = Store(CFG, db).calendar_rows()
        self.assertEqual(rows, [{"exception_date": "2026-10-09", "title": "한글날", "kind": "holiday"}])

    def test_save_merge_and_replace(self):
        db = demo.DemoDB({"calendar_exceptions": [{"exception_date": "2026-03-02", "title": "옛 일정", "kind": "event"}]})
        st = Store(CFG, db)
        new = [{"exception_date": "2026-10-09", "title": "한글날", "kind": "holiday"}]
        self.assertTrue(st.save_calendar(new, replace=False))
        self.assertEqual(len(db.tables["calendar_exceptions"]), 2)
        self.assertTrue(st.save_calendar(new, replace=True))
        self.assertEqual([r["exception_date"] for r in db.tables["calendar_exceptions"]], ["2026-10-09"])

    def test_ready_false_when_kind_column_missing(self):
        def http(method, url, headers, body=None, timeout=30):
            return (400, {"code": "42703", "message": "column calendar_exceptions.kind does not exist"}) if "kind" in url else (200, [])
        self.assertFalse(Store(CFG, http).calendar_ready())


DB_TABLES = {
    "allowed_users": [
        {"email": "ad@d.invalid", "name": "관리", "role": "admin", "school_year": 2026, "active": True},
        {"email": "ad2@d.invalid", "name": "관리2", "role": "admin", "school_year": 2026, "active": True},
        {"email": "t@d.invalid", "name": "담임", "role": "teacher", "school_year": 2026, "grade": 1, "class_no": 1, "active": True},
        {"email": "s@d.invalid", "name": "학생", "role": "student", "school_year": 2026, "grade": 1, "class_no": 1, "student_no": 1, "active": True},
    ],
    "profiles": [{"id": "u-ad", "email": "ad@d.invalid", "name": "관리", "role": "admin"},
                 {"id": "u-ad2", "email": "ad2@d.invalid", "name": "관리2", "role": "admin"},
                 {"id": "u-t", "email": "t@d.invalid", "name": "담임", "role": "teacher"},
                 {"id": "u-s", "email": "s@d.invalid", "name": "학생", "role": "student"}],
    "calendar_exceptions": [{"exception_date": "2026-03-02", "title": "옛 일정", "kind": "event"}],
}


class PageTest(unittest.TestCase):
    def setUp(self):
        self.db = demo.DemoDB(DB_TABLES)
        today = date.today()
        self.db.tables["answer_log"] = [{"student_id": "u-s", "day": (today - timedelta(days=k)).isoformat(), "unit_id": "M04",
                                         "phase": "ladder", "correct": True, "answered_at": (today - timedelta(days=k)).isoformat() + "T10:00:00+09:00"}
                                        for k in range(3)]
        store = Store(CFG, self.db)
        routes = [Route(p, f, methods=m) for p, f, m in dashboards.routes(CFG, store=store)]
        routes += [Route(p, f, methods=m) for p, f, m in demo.routes(CFG, self.db)]
        app = Starlette(routes=routes)
        app.add_middleware(Guard, secret=CFG.secret)
        self.c = TestClient(app)

    def login(self, email):
        self.c.cookies.clear()
        self.c.get("/demo/login?email=" + email, follow_redirects=False)

    def upload(self, text: str, enc="utf-8", headers=None):
        return self.c.post("/admin/calendar/upload", files={"file": ("cal.csv", text.encode(enc), "text/csv")}, headers=headers or {})

    def token_of(self, html: str) -> str:
        m = re.search(r'name="token" value="([^"]+)"', html)
        return m.group(1) if m else ""

    def test_login_and_admin_only(self):
        self.c.cookies.clear()
        r = self.c.get("/admin/calendar", follow_redirects=False)
        self.assertEqual((r.status_code, r.headers["location"]), (303, "/login"))
        for e in ("t%40d.invalid", "s%40d.invalid"):
            self.login(e)
            self.assertEqual(self.c.get("/admin/calendar").status_code, 403)
            self.assertEqual(self.upload(HEAD + "2026-10-09,,휴일,한글날\n").status_code, 403)

    def test_page_lists_current_ranges_and_nav_link(self):
        self.login("ad%40d.invalid")
        r = self.c.get("/admin/calendar")
        self.assertEqual(r.status_code, 200)
        for word in ("학사 일정", "옛 일정", "시작일,종료일,구분,이름", "앱을 쓰지 않는 날"):
            self.assertIn(word, r.text)
        self.assertIn('href="/admin/calendar"', self.c.get("/admin").text)

    def test_preview_then_apply_merge(self):
        self.login("ad%40d.invalid")
        r = self.upload(HEAD + "2026-10-05,2026-10-07,시험,2학기 중간고사\n2026-10-09,,휴일,한글날\n")
        self.assertEqual(r.status_code, 200)
        self.assertIn("미리보기", r.text)
        self.assertIn("2학기 중간고사", r.text)
        self.assertEqual(len(self.db.tables["calendar_exceptions"]), 1)        # 미리보기는 저장하지 않는다
        tok = self.token_of(r.text)
        self.assertTrue(tok)
        r = self.c.post("/admin/calendar/apply", data={"token": tok}, follow_redirects=False)
        self.assertEqual((r.status_code, r.headers["location"]), (303, "/admin/calendar?msg=saved"))
        days = sorted(x["exception_date"] for x in self.db.tables["calendar_exceptions"])
        self.assertEqual(days, ["2026-03-02", "2026-10-05", "2026-10-06", "2026-10-07", "2026-10-09"])
        self.assertTrue(any(a.get("action") == "calendar_upload" for a in self.db.tables.get("admin_audit", [])))
        # 같은 표는 한 번만 쓸 수 있다
        r = self.c.post("/admin/calendar/apply", data={"token": tok}, follow_redirects=False)
        self.assertEqual(r.headers["location"], "/admin/calendar?msg=expired")

    def test_apply_replace_removes_old(self):
        self.login("ad%40d.invalid")
        tok = self.token_of(self.upload(HEAD + "2026-10-09,,휴일,한글날\n").text)
        self.c.post("/admin/calendar/apply", data={"token": tok, "replace": "on"}, follow_redirects=False)
        self.assertEqual([x["exception_date"] for x in self.db.tables["calendar_exceptions"]], ["2026-10-09"])

    def test_cp949_upload(self):
        self.login("ad%40d.invalid")
        r = self.upload(HEAD + "2026-10-09,,휴일,한글날\n", enc="cp949")
        self.assertIn("한글날", r.text)
        self.assertTrue(self.token_of(r.text))

    def test_problems_block_apply(self):
        self.login("ad%40d.invalid")
        r = self.upload(HEAD + "2026-10-09,,뭔가,이상\n")
        self.assertIn("고칠 곳", r.text)
        self.assertEqual(self.token_of(r.text), "")

    def test_token_belongs_to_uploader(self):
        self.login("ad%40d.invalid")
        tok = self.token_of(self.upload(HEAD + "2026-10-09,,휴일,한글날\n").text)
        self.login("ad2%40d.invalid")
        r = self.c.post("/admin/calendar/apply", data={"token": tok}, follow_redirects=False)
        self.assertEqual(r.headers["location"], "/admin/calendar?msg=expired")
        self.assertEqual(len(self.db.tables["calendar_exceptions"]), 1)

    def test_cross_site_post_refused(self):
        self.login("ad%40d.invalid")
        r = self.upload(HEAD + "2026-10-09,,휴일,한글날\n", headers={"origin": "https://evil.example"})
        self.assertEqual(r.status_code, 403)

    def test_download_csv_admin_only(self):
        self.c.cookies.clear()
        r = self.c.get("/admin/calendar.csv", follow_redirects=False)
        self.assertEqual((r.status_code, r.headers["location"]), (303, "/login"))
        for e in ("t%40d.invalid", "s%40d.invalid"):
            self.login(e)
            self.assertEqual(self.c.get("/admin/calendar.csv").status_code, 403)

    def test_download_csv_is_upload_format_and_round_trips(self):
        self.db.tables["calendar_exceptions"] += [
            {"exception_date": d, "title": "새 학기 준비기간", "kind": "vacation"} for d in ("2027-02-22", "2027-02-23", "2027-02-24")] + [
            {"exception_date": "2026-10-09", "title": "한글날", "kind": "holiday"},
            {"exception_date": "2026-11-12", "title": "학교 축제, 2학년", "kind": "info"}]
        self.login("ad%40d.invalid")
        r = self.c.get("/admin/calendar.csv")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.headers["content-type"].startswith("text/csv"))
        self.assertIn("attachment", r.headers["content-disposition"])
        self.assertTrue(r.content.startswith("\ufeff".encode("utf-8")))        # 엑셀에서 한글이 깨지지 않게
        lines = r.content.decode("utf-8-sig").splitlines()
        self.assertEqual(lines[0], "시작일,종료일,구분,이름")
        self.assertIn("2027-02-22,2027-02-24,방학,새 학기 준비기간", lines)    # 이어진 날은 한 줄
        self.assertIn('2026-11-12,2026-11-12,표시만,"학교 축제, 2학년"', lines)
        # 내려받은 파일을 그대로 다시 올리면 같은 일정이 된다
        rows, problems = SC.parse_calendar(r.content.decode("utf-8-sig"))
        self.assertEqual(problems, [])
        key = lambda x: (x["exception_date"], x["kind"], x["title"])
        self.assertEqual(sorted(map(key, rows)), sorted(map(key, self.db.tables["calendar_exceptions"])))

    def test_page_has_download_link(self):
        self.login("ad%40d.invalid")
        self.assertIn('href="/admin/calendar.csv"', self.c.get("/admin/calendar").text)

    def test_stats_page_shows_no_app_days(self):
        self.login("ad%40d.invalid")
        m = date.today().replace(day=1)
        wd = next(m + timedelta(days=i) for i in range(7) if (m + timedelta(days=i)).weekday() < 5)
        self.db.tables["calendar_exceptions"].append({"exception_date": wd.isoformat(), "title": "기말고사", "kind": "exam"})
        r = self.c.get("/admin/stats")
        self.assertEqual(r.status_code, 200)
        self.assertIn("앱을 쓰지 않는 날", r.text)
        self.assertIn("시험 1일", r.text)
        csv_text = self.c.get("/admin/stats.csv").text
        self.assertIn("앱사용일", csv_text.splitlines()[0])


class NotReadyTest(unittest.TestCase):
    def test_page_asks_to_run_010(self):
        class NoKind(Store):
            def calendar_ready(self): return False
            def calendar_rows(self): return []
        db = demo.DemoDB(DB_TABLES)
        store = NoKind(CFG, db)
        routes = [Route(p, f, methods=m) for p, f, m in dashboards.routes(CFG, store=store)]
        routes += [Route(p, f, methods=m) for p, f, m in demo.routes(CFG, db)]
        app = Starlette(routes=routes)
        app.add_middleware(Guard, secret=CFG.secret)
        c = TestClient(app)
        c.get("/demo/login?email=ad%40d.invalid", follow_redirects=False)
        self.assertIn("010_calendar_network.sql", c.get("/admin/calendar").text)


if __name__ == "__main__":
    unittest.main()
