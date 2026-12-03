import unittest
from datetime import date

from app import auth
from app.store import (Store, StoreError, class_today, daily_counts, month_cells, school_days_between, streak,
                       stuck_items)

CFG = auth.Config(supabase_url="https://x.supabase.co", auth_key="k", service_key="sb_secret_k",
                  secret="s" * 32, base_url="http://localhost:7860")


def A(day, qid="q1", phase="ladder", correct=True, sid="s1"):
    return {"student_id": sid, "day": day, "qid": qid, "phase": phase, "correct": correct, "unit_id": "U1",
            "answered_at": day + "T12:00:00"}


class TestAggregates(unittest.TestCase):
    def test_daily_counts_separates_retry(self):
        d = daily_counts([A("2026-11-27"), A("2026-11-27", correct=False), A("2026-11-27", phase="retry")])
        self.assertEqual(d["2026-11-27"], {"answered": 2, "correct": 1, "retry": 1})

    def test_streak_skips_weekend_and_today_not_yet(self):
        # 2026-11-30 월 오늘(아직 0), 11-27 금, 11-26 목 목표 달성 -> 주말 건너뛰고 2
        daily = {"2026-11-27": {"answered": 3}, "2026-11-26": {"answered": 4}}
        self.assertEqual(streak(daily, date(2026, 11, 30), set()), 2)
        # 오늘 달성이면 3
        daily["2026-11-30"] = {"answered": 3}
        self.assertEqual(streak(daily, date(2026, 11, 30), set()), 3)

    def test_streak_broken_by_missed_school_day(self):
        daily = {"2026-11-26": {"answered": 3}, "2026-11-24": {"answered": 3}}   # 25일(수) 빠짐
        self.assertEqual(streak(daily, date(2026, 11, 27), set()), 1)

    def test_streak_exception_day_is_skipped(self):
        daily = {"2026-11-26": {"answered": 3}, "2026-11-24": {"answered": 3}}
        self.assertEqual(streak(daily, date(2026, 11, 27), {"2026-11-25"}), 2)

    def test_stuck_requires_two_wrongs_and_last_wrong(self):
        rows = [A("2026-11-25", "a", correct=False), A("2026-11-26", "a", correct=False),   # 해결 안 됨
                A("2026-11-25", "b", correct=False), A("2026-11-26", "b", correct=False),
                A("2026-11-27", "b", phase="retry", correct=True),                          # 해결됨
                A("2026-11-25", "c", correct=False)]                                         # 1번만 틀림
        self.assertEqual(stuck_items(rows), {("s1", "a"): 2})

    def test_month_cells_states(self):
        daily = {"2026-11-23": {"answered": 3}, "2026-11-24": {"answered": 1}}
        weeks = month_cells(daily, 2026, 11, date(2026, 11, 27), set(), belts={"2026-11-23": "blue"})
        flat = {c["day"]: c["state"] for w in weeks for c in w if c["day"]}
        by_day = {c["day"]: c for w in weeks for c in w if c["day"]}
        self.assertEqual(flat[23], "done")
        self.assertEqual(by_day[23].get("belt"), "blue")
        self.assertNotIn("belt", by_day[24])
        self.assertEqual(flat[24], "some")
        self.assertEqual(flat[25], "miss")
        self.assertEqual(flat[28], "off")          # 토
        self.assertEqual(flat[27], "today")
        self.assertEqual(flat[30], "future")

    def test_streak_counts_weekend_when_done(self):
        daily = {"2026-11-29": {"answered": 3}, "2026-11-27": {"answered": 3}}   # 일요일 + 금요일
        self.assertEqual(streak(daily, date(2026, 11, 29), set()), 2)

    def test_calendar_before_first_record_not_red(self):
        daily = {"2026-11-26": {"answered": 1}}
        weeks = month_cells(daily, 2026, 11, date(2026, 11, 27), set(), since=date(2026, 11, 26))
        flat = {c["day"]: c["state"] for w in weeks for c in w if c["day"]}
        self.assertEqual(flat[25], "off")
        self.assertEqual(flat[26], "some")

    def test_class_today_flags(self):
        students = [{"id": "s1", "name": "가", "student_no": 1}, {"id": "s2", "name": "나", "student_no": 2},
                    {"id": "s3", "name": "다", "student_no": 3}]
        today = date(2026, 11, 27)
        rows = [A("2026-11-27", f"q{i}", sid="s1") for i in range(3)]            # s1 달성
        rows += [A("2026-11-27", "x", sid="s2", correct=False)]                    # s2 진행 중
        rows += [A("2026-11-20", "y", sid="s3")]                                   # s3: 11-23~26 평일 4일 미접속
        by = {s["id"]: s for s in class_today(students, rows, today, set())}
        self.assertTrue(by["s1"]["met"])
        self.assertFalse(by["s2"]["met"])
        self.assertEqual(by["s2"]["answered"], 1)
        self.assertEqual(by["s3"]["idle"], 4)       # 26·25·24·23일(평일 4일) 안 함, 주말은 제외, 20일에 풀었음
        self.assertTrue(by["s3"]["alert"])

    def test_school_days_between(self):
        self.assertEqual(school_days_between(date(2026, 11, 23), date(2026, 11, 29), set()), 5)
        self.assertEqual(school_days_between(date(2026, 11, 23), date(2026, 11, 29), {"2026-11-25"}), 4)


class FakeDB:
    """아주 단순한 가짜 Supabase REST: 호출을 기록하고 준비된 응답을 돌려준다."""

    def __init__(self):
        self.calls, self.tables, self.fail = [], {}, False

    def __call__(self, method, url, headers, body=None, timeout=30):
        self.calls.append((method, url, body, headers))
        if self.fail:
            return 500, {}
        path = url.split("/rest/v1/")[1]
        table = path.split("?")[0]
        if method == "GET":
            rows = self.tables.get(table, [])
            if "offset=" in path:
                off = int(path.split("offset=")[1].split("&")[0])
                lim = int(path.split("limit=")[1].split("&")[0])
                rows = rows[off:off + lim]
            return 200, rows
        return 201, None


class TestStore(unittest.TestCase):
    def test_log_answer_posts_one_row(self):
        db = FakeDB()
        ok = Store(CFG, db).log_answer("u1", "abc", "U01", "Q1", "ladder", "low", True, False)
        self.assertTrue(ok)
        m, url, body, h = db.calls[0]
        self.assertEqual(m, "POST")
        self.assertTrue(url.endswith("/rest/v1/answer_log"))
        self.assertEqual(body["student_id"], "u1")
        self.assertEqual(body["qid"], "Q1")
        self.assertNotIn("answer", body)
        self.assertEqual(h["Prefer"], "return=minimal")

    def test_log_failure_returns_false_not_raise(self):
        db = FakeDB()
        db.fail = True
        self.assertFalse(Store(CFG, db).log_answer("u1", "a", "U", "Q", "ladder", "low", True, False))

    def test_get_all_pages(self):
        db = FakeDB()
        db.tables["answer_log"] = [{"i": i} for i in range(2300)]
        rows = Store(CFG, db).get_all("answer_log?select=i&order=i.asc")
        self.assertEqual(len(rows), 2300)

    def test_get_failure_raises(self):
        db = FakeDB()
        db.fail = True
        with self.assertRaises(StoreError):
            Store(CFG, db).get("profiles?select=id")

    def test_set_role_patches_both_tables(self):
        db = FakeDB()
        self.assertTrue(Store(CFG, db).set_role("T@Gmail.com", "teacher"))
        urls = [c[1] for c in db.calls]
        self.assertTrue(any("allowed_users?email=eq.t%40gmail.com" in u for u in urls))
        self.assertTrue(any("profiles?email=eq.t%40gmail.com" in u for u in urls))


class TestRosterBased(unittest.TestCase):
    def make(self):
        db = FakeDB()
        db.tables["allowed_users"] = [
            {"email": "a@x.com", "name": "가", "grade": 1, "class_no": 6, "student_no": 1, "school_year": 2026},
            {"email": "b@x.com", "name": "나", "grade": 1, "class_no": 6, "student_no": 2, "school_year": 2026},
            {"email": "c@x.com", "name": "다", "grade": 1, "class_no": 7, "student_no": 1, "school_year": 2026}]
        db.tables["profiles"] = [{"id": "u-a", "email": "a@x.com"}]
        return Store(CFG, db), db

    def test_admin_classes_from_roster(self):
        st, _ = self.make()
        cl = st.classes_for({"role": "admin", "uid": "x", "email": "adm@x.com"})
        self.assertEqual([c["id"] for c in cl], ["1-6", "1-7"])

    def test_teacher_class_from_own_roster_row(self):
        st, db = self.make()
        db.tables["allowed_users"] = [{"email": "t@x.com", "grade": 1, "class_no": 6, "school_year": 2026}]
        cl = st.classes_for({"role": "teacher", "uid": "t", "email": "T@x.com"})
        self.assertEqual([c["id"] for c in cl], ["1-6"])
        self.assertIn("email=eq.t%40x.com", db.calls[0][1])

    def test_students_include_not_logged_in_as_pending(self):
        st, _ = self.make()
        got = st.students_of(["1-6"])
        self.assertEqual([(s["name"], s["pending"]) for s in got], [("가", False), ("나", True)])
        self.assertEqual(got[0]["id"], "u-a")
        self.assertEqual(got[1]["id"], "pending:b@x.com")

    def test_pending_ids_not_sent_to_answer_queries(self):
        st, db = self.make()
        self.assertEqual(st.answers_of_many(["pending:b@x.com"], date(2026, 11, 1)), [])
        self.assertEqual(db.calls, [])

    def test_class_today_pending_never_alerts(self):
        students = [{"id": "pending:b@x.com", "name": "나", "student_no": 2, "pending": True}]
        r = class_today(students, [], date(2026, 11, 27), set())[0]
        self.assertTrue(r["pending"])
        self.assertFalse(r["alert"])


class TestMentoringStore(unittest.TestCase):
    def test_mentoring_fallback_when_sql_not_applied(self):
        db = FakeDB()
        db.fail = True
        st = Store(CFG, db)
        self.assertFalse(st.mentoring_ready())
        self.assertEqual(st.mentor_optins(["u1"]), set())
        self.assertTrue(st.class_mentoring_on("1-6"))
        self.assertEqual(st.taught_counts(["u1"]), {})
        self.assertEqual(st.learned_count("u1"), 0)

    def test_mentoring_crud_and_counts(self):
        db = FakeDB()
        db.tables["mentor_optin"] = [{"student_id": "u1"}]
        db.tables["class_settings"] = [{"class_id": "1-6", "mentoring_on": False}]
        db.tables["mentoring_log"] = [{"mentor_id": "u1"}, {"mentor_id": "u1"}, {"mentor_id": "u2"}]
        st = Store(CFG, db)
        self.assertTrue(st.mentoring_ready())
        self.assertEqual(st.mentor_optins(["u1", "pending:x@y"]), {"u1"})
        self.assertFalse(st.class_mentoring_on("1-6"))
        self.assertEqual(st.taught_counts(["u1", "u2", "pending:x@y"]), {"u1": 2, "u2": 1})
        self.assertEqual(st.learned_count("u1"), 3)

        self.assertTrue(st.set_mentor_optin("u1", True))
        self.assertTrue(st.set_class_mentoring("1-6", True, "t1"))
        self.assertFalse(st.log_mentoring("u1", "u1", "U1", "Q1"))
        self.assertTrue(st.log_mentoring("u1", "u2", "U1", "Q1"))

    def test_answers_select_level(self):
        db = FakeDB()
        st = Store(CFG, db)
        st.answers_of("u1", date(2026, 11, 1))
        st.answers_of_many(["u1"], date(2026, 11, 1))
        self.assertIn("level", db.calls[0][1])
        self.assertIn("level", db.calls[1][1])


if __name__ == "__main__":
    unittest.main()
