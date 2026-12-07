"""문항 오류 신고: 규칙(검증·자동 숨김·메일 내용)과 신고 처리 핵심 (가짜 저장소·가짜 메일, 실제 DB·Gmail 미사용)."""
import unittest

from app import reports as R
from app.engine import Pool


def q(qid, unit="U09", diff="mid"):
    return {"id": qid, "unit_id": unit, "difficulty": diff, "qtype": "short_answer", "stem_md": "문제 " + qid,
            "answer": "3", "solution_md": "해설"}


class FakeStore:
    def __init__(self):
        self.ready, self.rows, self.hidden, self.add_ok, self.today = True, [], {}, True, {}

    def reports_ready(self):
        return self.ready

    def reports_count_today(self, uid):
        return self.today.get(uid, 0)

    def add_report(self, row):
        if not self.add_ok:
            return False
        if any(r["qid"] == row["qid"] and r["reporter_id"] == row["reporter_id"] for r in self.rows):
            return "dup"
        self.rows.append(dict(row, status="new"))
        return "ok"

    def reports_for(self, qid):
        return [r for r in self.rows if r["qid"] == qid]

    def set_hidden(self, qid, hidden, reason, by):
        self.hidden[qid] = (hidden, reason, by)
        return True


def stu(uid):
    return {"uid": uid, "role": "student", "name": "학생" + uid, "email": uid + "@school.kr"}


class TestRules(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(set(R.KINDS), {"stem", "figure", "answer", "math", "other"})

    def test_clean_note(self):
        self.assertEqual(R.clean_note("  a\nb  "), "a b")
        self.assertEqual(len(R.clean_note("가" * 500)), R.NOTE_MAX)
        self.assertEqual(R.clean_note(None), "")

    def test_should_hide(self):
        s = lambda uid, role="student", st="new": {"reporter_id": uid, "reporter_role": role, "status": st}
        self.assertFalse(R.should_hide([s("a")]))
        self.assertFalse(R.should_hide([s("a"), s("a")]))                       # 같은 학생 두 번 = 1명
        self.assertTrue(R.should_hide([s("a"), s("b")]))                        # 서로 다른 학생 2명
        self.assertTrue(R.should_hide([s("t", "teacher")]))                     # 교사 1번
        self.assertTrue(R.should_hide([s("x", "admin")]))
        self.assertFalse(R.should_hide([s("a", st="no_issue"), s("b")]))        # 처리 끝난 신고는 세지 않음

    def test_mail_text_has_no_personal_info(self):
        subject, body = R.mail_text(q("Q1"), "answer", 2, True, "https://x.hf.space")
        self.assertIn("Q1", subject)
        self.assertIn("정답·보기 불일치", body)
        self.assertIn("자동 숨김", body)
        self.assertIn("https://x.hf.space/admin/reports?qid=Q1", body)
        for secret in ("학생", "@", "이름"):
            self.assertNotIn(secret, subject + body.replace("신고 학생 수", ""))

    def test_notify_needs_https_url_and_token_and_never_raises(self):
        sent = []
        post = lambda url, payload: sent.append((url, payload)) or 200
        self.assertFalse(R.notify("s", "b", url="", token="t", post=post))
        self.assertFalse(R.notify("s", "b", url="https://g", token="", post=post))
        self.assertFalse(R.notify("s", "b", url="http://g", token="t", post=post))
        self.assertEqual(sent, [])
        self.assertTrue(R.notify("s", "b", url="https://g", token="tok", post=post))
        self.assertIn(b'"token": "tok"', sent[0][1])

        def boom(url, payload):
            raise OSError("down")
        self.assertFalse(R.notify("s", "b", url="https://g", token="t", post=boom))
        self.assertFalse(R.notify("s", "b", url="https://g", token="t", post=lambda u, p: 500))


class TestSubmitReport(unittest.TestCase):
    def setUp(self):
        self.store, self.mails = FakeStore(), []
        self.pool = Pool([q("Q1"), q("Q2")])
        self.send = lambda subject, body: self.mails.append((subject, body))

    def submit(self, user, qid="Q1", kind="answer", note="", **kw):
        return R.submit_report(self.store, self.pool, user, qid, kind, note, "quiz", {"stem": "x"}, send=self.send, **kw)

    def test_first_report_saved_and_mailed_not_hidden(self):
        r = self.submit(stu("a"), note="정답이 4 같아요")
        self.assertEqual((r["code"], r["hidden"]), ("ok", False))
        row = self.store.rows[0]
        self.assertEqual((row["qid"], row["reporter_id"], row["reporter_role"], row["kind"], row["screen"]),
                         ("Q1", "a", "student", "answer", "quiz"))
        self.assertEqual(row["note"], "정답이 4 같아요")
        self.assertEqual(len(self.mails), 1)
        self.assertIn("Q1", self.pool.active_ids())

    def test_second_student_hides_and_mails_again(self):
        self.submit(stu("a"))
        r = self.submit(stu("b"))
        self.assertEqual((r["code"], r["hidden"]), ("ok", True))
        self.assertNotIn("Q1", self.pool.active_ids())
        self.assertEqual(self.store.hidden["Q1"], (True, "auto", "b"))
        self.assertEqual(len(self.mails), 2)
        self.assertIn("자동 숨김: 예", self.mails[1][1])
        self.submit(stu("c"))                                   # 이미 숨긴 뒤 추가 신고 -> 메일 없음
        self.assertEqual(len(self.mails), 2)

    def test_teacher_report_hides_at_once(self):
        r = self.submit({"uid": "t1", "role": "teacher"})
        self.assertTrue(r["hidden"])
        self.assertNotIn("Q1", self.pool.active_ids())

    def test_duplicate_same_day(self):
        self.submit(stu("a"))
        self.assertEqual(self.submit(stu("a"))["code"], "dup")
        self.assertEqual(len(self.store.rows), 1)
        self.assertEqual(len(self.mails), 1)

    def test_bad_kind_or_unknown_question(self):
        self.assertEqual(self.submit(stu("a"), kind="")["code"], "bad")
        self.assertEqual(self.submit(stu("a"), kind="hack")["code"], "bad")
        self.assertEqual(self.submit(stu("a"), qid="NOPE")["code"], "bad")
        self.assertEqual(self.submit(stu("a"), qid="DRAFT", known={"DRAFT"})["code"], "ok")   # 교사용 초안 문항
        self.assertEqual(len(self.store.rows), 1)

    def test_daily_limit_for_students(self):
        self.store.today["a"] = R.DAILY_MAX
        self.assertEqual(self.submit(stu("a"))["code"], "limit")
        self.store.today["t1"] = R.DAILY_MAX
        self.assertEqual(self.submit({"uid": "t1", "role": "teacher"})["code"], "ok")

    def test_table_missing_or_save_failure(self):
        self.store.ready = False
        self.assertEqual(self.submit(stu("a"))["code"], "off")
        self.store.ready, self.store.add_ok = True, False
        self.assertEqual(self.submit(stu("a"))["code"], "fail")
        self.assertEqual(self.mails, [])
        self.assertIn("Q1", self.pool.active_ids())

    def test_store_error_is_fail(self):
        from app.store import StoreError

        def boom(*a):
            raise StoreError("x")
        self.store.reports_for = boom
        self.assertEqual(self.submit(stu("a"))["code"], "fail")

    def test_note_is_cleaned(self):
        self.submit(stu("a"), note="가" * 999)
        self.assertEqual(len(self.store.rows[0]["note"]), R.NOTE_MAX)


class TestSqlMatchesCode(unittest.TestCase):
    """001 에 예전 question_reports 표(question_id·reason 열)가 있어 새 표는 question_issue_reports 이름을 쓴다."""

    def test_table_names(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        sql = (root / "db" / "008_question_reports.sql").read_text(encoding="utf-8")
        store = (root / "app" / "store.py").read_text(encoding="utf-8")
        self.assertIn("create table if not exists question_issue_reports (", sql)
        self.assertIn("create table if not exists question_flags (", sql)
        self.assertNotIn("on question_reports ", sql)
        self.assertNotIn("idx_reports_", sql.replace("idx_issue_reports_", ""))
        self.assertNotIn('"question_reports', store)
        self.assertNotIn("question_reports?", store)
        self.assertIn("question_issue_reports?", store)


class TestGroups(unittest.TestCase):
    def test_group_rows_by_question(self):
        rows = [{"qid": "Q1", "reporter_id": "a", "kind": "answer", "status": "new", "note": "n1", "created_at": "2026-12-08T10:00"},
                {"qid": "Q1", "reporter_id": "b", "kind": "figure", "status": "new", "note": "", "created_at": "2026-12-08T11:00"},
                {"qid": "Q2", "reporter_id": "a", "kind": "stem", "status": "fixed", "note": "", "created_at": "2026-12-07T09:00"}]
        g = R.group_reports(rows)
        self.assertEqual([x["qid"] for x in g], ["Q1", "Q2"])             # 미해결·최근 먼저
        self.assertEqual(g[0]["reporters"], 2)
        self.assertEqual(g[0]["kinds"], {"answer": 1, "figure": 1})
        self.assertEqual(g[0]["status"], "new")
        self.assertEqual(g[0]["last_at"], "2026-12-08T11:00")
        self.assertEqual(g[1]["status"], "fixed")


if __name__ == "__main__":
    unittest.main()
