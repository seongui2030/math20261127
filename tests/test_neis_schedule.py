"""나이스 학사일정(SchoolSchedule) 불러오기 — 분류·합치기·쪽 나눠 받기·비교, 관리자 화면(불러오기 → 미리보기 → 저장),
'표시만'(info) 날은 앱 사용일 계산에서 빼지 않기. 인터넷·실제 DB 는 쓰지 않는다(가짜 응답 + app/demo.DemoDB)."""
import re
import unittest
from datetime import date
from unittest import mock

from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

from app import dashboards, demo, meal
from app import neis_schedule as NS
from app import school_calendar as SC
from app.server import Guard
from app.store import Store

CFG = demo.config()
SCHOOL = ("X00", "0000000")


def row(ymd, name, sb="해당없음", grades="123", level="고등학교"):
    flags = {"ONE_GRADE_EVENT_YN": "1", "TW_GRADE_EVENT_YN": "2", "THREE_GRADE_EVENT_YN": "3",
             "FR_GRADE_EVENT_YN": "4", "FIV_GRADE_EVENT_YN": "5", "SIX_GRADE_EVENT_YN": "6"}
    r = {"AA_YMD": ymd, "EVENT_NM": name, "SBTR_DD_SC_NM": sb, "SCHUL_CRSE_SC_NM": level, "EVENT_CNTNT": ""}
    r.update({k: ("Y" if n in grades else "N") for k, n in flags.items()})
    return r


def page(rows, total=None):
    return {"SchoolSchedule": [{"head": [{"list_total_count": len(rows) if total is None else total},
                                         {"RESULT": {"CODE": "INFO-000", "MESSAGE": "정상 처리되었습니다."}}]},
                               {"row": rows}]}


NO_DATA = {"RESULT": {"CODE": "INFO-200", "MESSAGE": "해당하는 데이터가 없습니다."}}
BAD_KEY = {"RESULT": {"CODE": "ERROR-290", "MESSAGE": "인증키가 유효하지 않습니다."}}


class ClassifyTest(unittest.TestCase):
    """추천안(12-11 사용자 승인): 수업일 행사·일부 학년 일정은 '표시만', 공휴일·휴업일·시험은 앱을 쓰지 않는 날.
    12-11 사용자 결정: 일부 학년만의 시험(예 '2학기 기말고사(1,2)')도 시험."""

    def k(self, *a, **kw):
        return NS.classify(row("20261005", *a, **kw))

    def test_table(self):
        self.assertEqual(self.k("개천절", "공휴일"), "holiday")
        self.assertEqual(self.k("대체공휴일", "공휴일"), "holiday")
        self.assertEqual(self.k("재량휴업일", "휴업일"), "holiday")
        self.assertEqual(self.k("여름방학", "휴업일"), "vacation")
        self.assertEqual(self.k("겨울방학", "해당없음"), "vacation")            # 휴업일로 안 적은 학교도 있음
        self.assertEqual(self.k("2학기 중간고사"), "exam")
        self.assertEqual(self.k("전국연합학력평가"), "exam")
        self.assertEqual(self.k("입학식(1), 개학식(2,3)"), "info")             # 수업하는 날의 행사
        self.assertEqual(self.k("여름방학식"), "info")                          # 방학식은 수업하는 날
        self.assertEqual(self.k("체육대회"), "info")

    def test_some_grades_only_is_info(self):
        self.assertEqual(self.k("기초학력진단검사(1,2학년)", grades="12"), "info")
        self.assertEqual(self.k("개교기념일", "휴업일", grades="12"), "info")
        self.assertEqual(self.k("3학년 겨울방학", "휴업일", grades="3"), "info")

    def test_some_grades_exam_is_exam(self):
        self.assertEqual(self.k("2학기 기말고사(1,2)", grades="12"), "exam")
        self.assertEqual(self.k("3학년 모의고사", grades="3"), "exam")
        self.assertEqual(self.k("전국연합학력평가", grades="12"), "exam")

    def test_no_grade_flags_means_whole_school(self):
        self.assertEqual(self.k("중간고사", grades=""), "exam")

    def test_elementary_uses_six_grades(self):
        self.assertEqual(self.k("재량휴업일", "휴업일", grades="123", level="초등학교"), "info")
        self.assertEqual(self.k("재량휴업일", "휴업일", grades="123456", level="초등학교"), "holiday")

    def test_saturday_closure_skipped(self):
        self.assertIsNone(self.k("토요휴업일", "휴업일"))


class MergeTest(unittest.TestCase):
    def test_one_row_per_day_strongest_kind_and_joined_titles(self):
        rows = NS.merge([row("20261005", "체육대회"), row("20261005", "개교기념일", "휴업일"),
                         row("20261006", "중간고사"), row("20261006", "중간고사"),
                         row("20261007", "토요휴업일", "휴업일")])
        self.assertEqual(rows, [{"exception_date": "2026-10-05", "kind": "holiday", "title": "체육대회 · 개교기념일"},
                                {"exception_date": "2026-10-06", "kind": "exam", "title": "중간고사"}])

    def test_title_cut_and_bad_date_skipped(self):
        rows = NS.merge([row("20261005", "가" * 100), row("2026-13-40", "이상한 날")])
        self.assertEqual(len(rows), 1)
        self.assertEqual(len(rows[0]["title"]), 60)


class YearAndUrlTest(unittest.TestCase):
    def test_school_year_range(self):
        self.assertEqual(NS.school_year(date(2026, 12, 11)), 2026)
        self.assertEqual(NS.school_year(date(2027, 2, 10)), 2026)
        self.assertEqual(NS.school_year(date(2027, 3, 2)), 2027)
        self.assertEqual(NS.year_range(2026), (date(2026, 3, 1), date(2027, 2, 28)))
        self.assertEqual(NS.year_range(2027), (date(2027, 3, 1), date(2028, 2, 29)))      # 윤년

    def test_url(self):
        u = NS.api_url(SCHOOL, date(2026, 3, 1), date(2027, 2, 28), "abc", 2)
        for part in ("open.neis.go.kr/hub/SchoolSchedule?", "Type=json", "pIndex=2", "pSize=1000", "KEY=abc",
                     "ATPT_OFCDC_SC_CODE=X00", "SD_SCHUL_CODE=0000000", "AA_FROM_YMD=20260301", "AA_TO_YMD=20270228"):
            self.assertIn(part, u)

    def test_school_setting_neis_first_then_meal(self):
        with mock.patch.dict("os.environ", {"NEIS_SCHOOL": "X00:0000000", "MEAL_SCHOOL": "Y11:1111111"}):
            self.assertEqual(NS.school_code(), ("X00", "0000000"))
        with mock.patch.dict("os.environ", {"NEIS_SCHOOL": "", "MEAL_SCHOOL": "Y11:1111111"}):
            self.assertEqual(NS.school_code(), ("Y11", "1111111"))
        with mock.patch.dict("os.environ", {"NEIS_SCHOOL": "", "MEAL_SCHOOL": ""}):
            self.assertIsNone(NS.school_code())


class FetchTest(unittest.TestCase):
    def test_pages_until_total(self):
        calls = []

        def fetch(url):
            calls.append(url)
            p = int(re.search(r"pIndex=(\d+)", url).group(1))
            return page([row("20261005", f"행사{p}-{i}") for i in range(1000 if p == 1 else 5)], total=1005)
        rows = NS.fetch_all(SCHOOL, date(2026, 3, 1), date(2027, 2, 28), "k", fetch)
        self.assertEqual(len(rows), 1005)
        self.assertEqual(len(calls), 2)

    def test_no_data_is_empty(self):
        self.assertEqual(NS.fetch_all(SCHOOL, date(2026, 3, 1), date(2027, 2, 28), "k", lambda u: NO_DATA), [])

    def test_errors(self):
        with self.assertRaises(NS.NeisError) as e:
            NS.fetch_all(SCHOOL, date(2026, 3, 1), date(2027, 2, 28), "", lambda u: page([]))
        self.assertIn("인증키", str(e.exception))
        with self.assertRaises(NS.NeisError) as e:
            NS.fetch_all(SCHOOL, date(2026, 3, 1), date(2027, 2, 28), "k", lambda u: BAD_KEY)
        self.assertIn("ERROR-290", str(e.exception))
        with self.assertRaises(NS.NeisError):
            NS.fetch_all(SCHOOL, date(2026, 3, 1), date(2027, 2, 28), "k", lambda u: (_ for _ in ()).throw(OSError("timeout")))

    def test_key_is_not_in_error_message(self):
        try:
            NS.fetch_all(SCHOOL, date(2026, 3, 1), date(2027, 2, 28), "SECRETKEY123", lambda u: (_ for _ in ()).throw(OSError(u)))
        except NS.NeisError as e:
            self.assertNotIn("SECRETKEY123", str(e))


class DiffTest(unittest.TestCase):
    def test_added_changed_removed_within_range(self):
        saved = [{"exception_date": "2026-03-02", "kind": "holiday", "title": "대체휴일"},
                 {"exception_date": "2026-05-04", "kind": "holiday", "title": "재량휴업"},
                 {"exception_date": "2026-10-05", "kind": "event", "title": "체육대회"},
                 {"exception_date": "2025-12-25", "kind": "holiday", "title": "지난 학년도"}]
        new = [{"exception_date": "2026-03-02", "kind": "holiday", "title": "대체휴일"},
               {"exception_date": "2026-10-05", "kind": "info", "title": "체육대회"},
               {"exception_date": "2026-10-09", "kind": "holiday", "title": "한글날"}]
        d = NS.diff(new, saved, date(2026, 3, 1), date(2027, 2, 28))
        self.assertEqual([r["exception_date"] for r in d["added"]], ["2026-10-09"])
        self.assertEqual([(o["kind"], n["kind"]) for o, n in d["changed"]], [("event", "info")])
        self.assertEqual([r["exception_date"] for r in d["removed"]], ["2026-05-04"])     # 지난 학년도는 안 셈
        self.assertEqual(d["same"], 1)


class InfoDaysTest(unittest.TestCase):
    """'표시만' 날은 달력에 이름만 보이고, 목표 달성률·연속일·미접속 계산(앱을 쓰지 않는 날)에는 들어가지 않는다."""

    def test_store_exceptions_skip_info(self):
        db = demo.DemoDB({"calendar_exceptions": [{"exception_date": "2026-10-05", "title": "체육대회", "kind": "info"},
                                                  {"exception_date": "2026-10-09", "title": "한글날", "kind": "holiday"}]})
        self.assertEqual(Store(CFG, db).exceptions(), {"2026-10-09"})
        self.assertEqual(len(Store(CFG, db).calendar_rows()), 2)

    def test_month_summary_and_off_days_skip_info(self):
        rows = [{"exception_date": "2026-10-05", "title": "체육대회", "kind": "info"},
                {"exception_date": "2026-10-06", "title": "중간고사", "kind": "exam"}]
        self.assertEqual(SC.month_summary(rows, ["2026-10"]), {"2026-10": {"exam": 1}})
        self.assertEqual(SC.off_days(rows), {"2026-10-06"})

    def test_csv_accepts_display_only_word(self):
        self.assertEqual(SC.kind_of("표시만"), "info")
        self.assertEqual(SC.kind_of("일정"), "info")


class MealSchoolTest(unittest.TestCase):
    def test_meal_reads_neis_school_first(self):
        seen = []
        with mock.patch.dict("os.environ", {"NEIS_SCHOOL": "X00:0000000", "MEAL_SCHOOL": ""}):
            meal.today_card(date(2026, 12, 11), fetch=lambda u: (seen.append(u), {"RESULT": {"CODE": "INFO-200"}})[1],
                            cache=meal.MealCache())
        self.assertIn("SD_SCHUL_CODE=0000000", seen[0])


DB_TABLES = {
    "allowed_users": [
        {"email": "ad@d.invalid", "name": "관리", "role": "admin", "school_year": 2026, "active": True},
        {"email": "t@d.invalid", "name": "담임", "role": "teacher", "school_year": 2026, "grade": 1, "class_no": 1, "active": True},
    ],
    "profiles": [{"id": "u-ad", "email": "ad@d.invalid", "name": "관리", "role": "admin"},
                 {"id": "u-t", "email": "t@d.invalid", "name": "담임", "role": "teacher"}],
    "calendar_exceptions": [{"exception_date": "2026-05-04", "title": "재량휴업(CSV 보충)", "kind": "holiday"},
                            {"exception_date": "2025-12-25", "title": "지난 학년도", "kind": "holiday"}],
}
NEIS_ROWS = [row("20261009", "한글날", "공휴일"), row("20261005", "체육대회"), row("20261006", "중간고사"),
             row("20261010", "토요휴업일", "휴업일")]
ENV = {"NEIS_SCHOOL": "X00:0000000", "NEIS_KEY": "k"}


class PageTest(unittest.TestCase):
    def setUp(self):
        self.db = demo.DemoDB(DB_TABLES)
        store = Store(CFG, self.db)
        routes = [Route(p, f, methods=m) for p, f, m in dashboards.routes(CFG, store=store)]
        routes += [Route(p, f, methods=m) for p, f, m in demo.routes(CFG, self.db)]
        app = Starlette(routes=routes)
        app.add_middleware(Guard, secret=CFG.secret)
        self.c = TestClient(app)

    def login(self, email):
        self.c.cookies.clear()
        self.c.get("/demo/login?email=" + email, follow_redirects=False)

    def neis(self, fetch_result=None, env=ENV, year="2026", headers=None):
        with mock.patch.dict("os.environ", env), \
                mock.patch.object(NS, "fetch_json", return_value=fetch_result if fetch_result is not None else page(NEIS_ROWS)) as f:
            r = self.c.post("/admin/calendar/neis", data={"year": year}, headers=headers or {})
        return r, f

    def token_of(self, html):
        m = re.search(r'name="token" value="([^"]+)"', html)
        return m.group(1) if m else ""

    def days(self):
        return {x["exception_date"]: (x["kind"], x["title"]) for x in self.db.tables["calendar_exceptions"]}

    def test_page_shows_neis_button_and_key_notice(self):
        self.login("ad%40d.invalid")
        with mock.patch.dict("os.environ", ENV):
            self.assertIn("나이스에서 불러오기", self.c.get("/admin/calendar").text)
        with mock.patch.dict("os.environ", {"NEIS_SCHOOL": "X00:0000000", "NEIS_KEY": ""}):
            self.assertIn("NEIS_KEY", self.c.get("/admin/calendar").text)
        with mock.patch.dict("os.environ", {"NEIS_SCHOOL": "", "MEAL_SCHOOL": "", "NEIS_KEY": "k"}):
            self.assertIn("NEIS_SCHOOL", self.c.get("/admin/calendar").text)

    def test_preview_shows_diff_then_merge_save_keeps_csv_rows(self):
        self.login("ad%40d.invalid")
        r, f = self.neis()
        self.assertEqual(r.status_code, 200)
        self.assertIn("AA_FROM_YMD=20260301", f.call_args[0][0])
        for word in ("미리보기", "한글날", "체육대회", "표시만", "새로 생김", "없어짐"):
            self.assertIn(word, r.text)
        self.assertEqual(len(self.db.tables["calendar_exceptions"]), 2)              # 미리보기는 저장하지 않는다
        r = self.c.post("/admin/calendar/apply", data={"token": self.token_of(r.text)}, follow_redirects=False)
        self.assertEqual(r.headers["location"], "/admin/calendar?msg=saved")
        d = self.days()
        self.assertEqual(d["2026-10-05"], ("info", "체육대회"))
        self.assertEqual(d["2026-10-06"], ("exam", "중간고사"))
        self.assertEqual(d["2026-10-09"], ("holiday", "한글날"))
        self.assertIn("2026-05-04", d)                                               # CSV 보충분은 남음
        self.assertNotIn("2026-10-10", d)                                            # 토요휴업일은 넣지 않음
        audit = [a for a in self.db.tables.get("admin_audit", []) if a.get("action") == "calendar_neis"]
        self.assertTrue(audit)

    def test_replace_year_removes_only_that_school_year(self):
        self.login("ad%40d.invalid")
        r, _ = self.neis()
        self.c.post("/admin/calendar/apply", data={"token": self.token_of(r.text), "replace": "on"}, follow_redirects=False)
        d = self.days()
        self.assertNotIn("2026-05-04", d)                                            # 이 학년도의 옛 일정은 지움
        self.assertIn("2025-12-25", d)                                               # 지난 학년도는 그대로
        self.assertIn("2026-10-09", d)

    def test_errors_show_message_and_save_nothing(self):
        self.login("ad%40d.invalid")
        r, _ = self.neis(BAD_KEY)
        self.assertEqual(r.status_code, 200)
        self.assertIn("ERROR-290", r.text)
        self.assertEqual(self.token_of(r.text), "")
        r, f = self.neis(env={"NEIS_SCHOOL": "X00:0000000", "NEIS_KEY": ""})
        self.assertIn("NEIS_KEY", r.text)
        f.assert_not_called()
        r, _ = self.neis(NO_DATA)
        self.assertIn("일정이 없어요", r.text)
        self.assertEqual(self.token_of(r.text), "")

    def test_year_must_be_this_or_next(self):
        self.login("ad%40d.invalid")
        r, f = self.neis(year="1999")
        self.assertEqual(r.status_code, 400)
        f.assert_not_called()

    def test_admin_only_and_same_site(self):
        self.login("t%40d.invalid")
        r, f = self.neis()
        self.assertEqual(r.status_code, 403)
        f.assert_not_called()
        self.login("ad%40d.invalid")
        r, f = self.neis(headers={"origin": "https://evil.example"})
        self.assertEqual(r.status_code, 403)
        f.assert_not_called()


class CalendarTitlesTest(unittest.TestCase):
    def test_cell_shows_short_title_full_tooltip_and_escapes(self):
        weeks = [[{"day": 5, "state": "some", "n": 2, "title": "<b>체육대회</b> · 학부모 공개수업의 날", "kind": "info"}]]
        h = dashboards.calendar_html(weeks)
        self.assertIn("2문제", h)                                   # 푼 수도 그대로 보임
        self.assertIn('title="&lt;b&gt;체육대회&lt;/b&gt; · 학부모 공개수업의 날"', h)
        self.assertNotIn("<b>체육대회", h)
        self.assertIn("k-info", h)


if __name__ == "__main__":
    unittest.main()
