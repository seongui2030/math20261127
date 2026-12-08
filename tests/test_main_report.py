"""문제 풀기 화면의 '🚩 문제에 오류가 있어요' 신고와 '이 문제 건너뛰기' (가짜 저장소·가짜 메일)."""
import unittest

from app import main as m
from app.engine import Pool, Rules
from app.tutor import Tutor
from tests.test_reports import FakeStore as ReportStore

UNITS = [{"id": "U09", "name": "집합", "level": "high", "areas": ["common"]}]


def qs():
    return [{"id": f"Q{i}", "source": "aihub", "source_ref": f"S3_REF_{i}", "unit_id": "U09", "difficulty": "low",
             "qtype": "short_answer",
             "stem_md": f"문제 {i}", "answer": "777", "solution_md": "해설비밀"} for i in range(8)]


class FakeStore(ReportStore):
    def __init__(self):
        super().__init__()
        self.logged, self.flagged = [], set()

    def log_answer(self, *a):
        self.logged.append(a)
        return True

    def hidden_qids(self):
        return set(self.flagged)


def upd(x):
    return x if isinstance(x, dict) else {}


class ReportBase(unittest.TestCase):
    def setUp(self):
        self.old = (m.STORE, dict(m.TUTORS), m.REPORT_SEND)
        self.store, self.mails = FakeStore(), []
        self.tutor = Tutor(Pool(qs()), UNITS, rules=Rules(min_pool=1))
        m.STORE = self.store
        m.TUTORS["teacher"] = m.TUTORS["student"] = self.tutor
        m.REPORT_SEND = lambda subject, body: self.mails.append(subject)
        m.clear_reports_cache()
        self.c = self.new_ctx("s1")
        self.out = m.render_question(self.c)

    def tearDown(self):
        m.STORE, m.REPORT_SEND = self.old[0], self.old[2]
        m.TUTORS.clear()
        m.TUTORS.update(self.old[1])
        m.clear_reports_cache()

    def new_ctx(self, uid, role="student"):
        c = {"uid": uid, "role": role, "name": "테스트", "email": uid + "@x", "unit": "U09"}
        c["st"] = self.tutor.start("U09", "하", seed=1)
        return c

    def shown(self, c=None):
        return (c or self.c)["shown_qid"]


class TestWiring(ReportBase):
    def test_events_connected(self):
        cfg = m.demo.get_config_file() if hasattr(m.demo, "get_config_file") else m.demo.config
        deps = cfg["dependencies"]

        def inputs_of(comp, ev="click"):
            return [d["inputs"] for d in deps if [comp._id, ev] in [list(t) for t in d.get("targets", [])]]
        self.assertTrue(inputs_of(m.report_btn))
        self.assertTrue(inputs_of(m.report_cancel))
        send = inputs_of(m.report_send)
        self.assertEqual(len(send), 1)
        for comp in (m.report_kind, m.report_note, m.ctx):
            self.assertIn(comp._id, send[0])
        self.assertTrue(inputs_of(m.skip_btn))

    def test_kind_choices(self):
        cfg = m.demo.get_config_file() if hasattr(m.demo, "get_config_file") else m.demo.config
        comp = next(x for x in cfg["components"] if x["id"] == m.report_kind._id)
        values = [ch[1] if isinstance(ch, (list, tuple)) else ch for ch in comp["props"]["choices"]]
        self.assertEqual(values, ["stem", "figure", "answer", "math", "other"])


class TestReportButton(ReportBase):
    def test_button_shown_with_question_and_panel_closed(self):
        self.assertTrue(upd(self.out[m.report_btn]).get("visible"))
        self.assertTrue(upd(self.out[m.report_btn]).get("interactive", True))
        self.assertFalse(upd(self.out[m.report_col]).get("visible"))
        self.assertFalse(upd(self.out[m.skip_btn]).get("visible"))

    def test_button_hidden_when_tables_missing_or_no_store(self):
        self.store.ready = False
        m.clear_reports_cache()
        self.assertFalse(upd(m.render_question(self.c)[m.report_btn]).get("visible"))
        m.STORE = None
        m.clear_reports_cache()
        self.assertFalse(upd(m.render_question(self.c)[m.report_btn]).get("visible"))

    def test_open_and_cancel(self):
        out = m.on_report_open(self.c)
        self.assertTrue(upd(out[m.report_col]).get("visible"))
        self.assertIsNone(upd(out[m.report_kind]).get("value"))
        self.assertFalse(upd(m.on_report_cancel(self.c)[m.report_col]).get("visible"))


class TestSendReport(ReportBase):
    def test_send_before_submit_offers_skip(self):
        qid = self.shown()
        out = m.on_report_send("answer", " 정답이 이상해요 ", self.c)
        self.assertIn("고마워", out[m.msg])
        self.assertFalse(upd(out[m.report_col]).get("visible"))
        self.assertFalse(upd(out[m.report_btn]).get("interactive"))
        self.assertTrue(upd(out[m.skip_btn]).get("visible"))
        row = self.store.rows[0]
        self.assertEqual((row["qid"], row["reporter_id"], row["kind"], row["screen"], row["note"]),
                         (qid, "s1", "answer", "quiz", "정답이 이상해요"))
        snap = row["snapshot"]
        self.assertIn("문제", snap["stem"])
        self.assertFalse(snap["answered"])
        self.assertNotIn("777", str(snap))                       # 정답·해설은 스냅숏에 넣지 않음
        self.assertNotIn("해설비밀", str(snap))
        self.assertEqual((snap["source"], snap["source_ref"]), ("aihub", "S3_REF_" + qid[1:]))   # 원본 번호 (보정용)
        self.assertEqual(len(self.mails), 1)

    def test_send_without_kind(self):
        out = m.on_report_send(None, "", self.c)
        self.assertIn("먼저 골라", out[m.msg])
        self.assertEqual(self.store.rows, [])

    def test_send_after_submit_records_result_and_no_skip(self):
        m.on_submit(None, None, "1", self.c)
        out = m.on_report_send("figure", "", self.c)
        self.assertIn("고마워", out[m.msg])
        self.assertFalse(upd(out.get(m.skip_btn)).get("visible", False))
        snap = self.store.rows[0]["snapshot"]
        self.assertTrue(snap["answered"])
        self.assertFalse(snap["correct"])

    def test_duplicate_and_failure_messages(self):
        m.on_report_send("answer", "", self.c)
        self.assertIn("이미 신고", m.on_report_send("answer", "", self.c)[m.msg])
        c2 = self.new_ctx("s2")
        m.render_question(c2)
        self.store.add_ok = False
        out = m.on_report_send("answer", "", c2)
        self.assertIn("저장하지 못했어요", out[m.msg])
        self.assertNotIn(m.report_col, out)                       # 패널은 열린 채로 다시 시도 가능

    def test_two_students_hide_question_from_student_pool(self):
        qid = self.shown()
        m.on_report_send("answer", "", self.c)
        c2 = self.new_ctx("s2")
        m.render_question(c2)
        self.assertEqual(self.shown(c2), qid)                     # 같은 seed -> 같은 문제
        out = m.on_report_send("answer", "", c2)
        self.assertIn("잠시 숨겼어요", out[m.msg])
        self.assertNotIn(qid, m.TUTORS["student"].pool.active_ids())
        c3 = self.new_ctx("s3")
        m.render_question(c3)
        self.assertNotEqual(self.shown(c3), qid)


class TestSkip(ReportBase):
    def test_skip_moves_to_next_without_record(self):
        qid = self.shown()
        m.on_report_send("stem", "", self.c)
        out = m.on_skip(self.c)
        self.assertNotEqual(self.shown(), qid)
        self.assertEqual(self.store.logged, [])
        self.assertEqual(self.c["st"]["session"].log, [])
        self.assertIn("건너뛰", out[m.msg])

    def test_skip_after_submit_does_nothing(self):
        m.on_submit(None, None, "1", self.c)
        n = len(self.c["st"]["session"].log)
        m.on_skip(self.c)
        self.assertEqual(len(self.c["st"]["session"].log), n)


class TestLoadHidden(ReportBase):
    def test_hidden_flags_applied_at_start(self):
        self.store.flagged = {"Q1", "Q2"}
        self.assertEqual(m.load_hidden(), 2)
        self.assertNotIn("Q1", m.TUTORS["student"].pool.active_ids())
        m.STORE = None
        self.assertEqual(m.load_hidden(), 0)


if __name__ == "__main__":
    unittest.main()
