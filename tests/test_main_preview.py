"""주관식 답 미리보기: 답 쓰기 칸 바로 아래·기호 입력판 위에 있고, 입력할 때마다 갱신되는지."""
import unittest

from app import main as m
from app.engine import Pool
from app.tutor import Tutor


def _config():
    return m.demo.get_config_file() if hasattr(m.demo, "get_config_file") else m.demo.config


def _find(node, comp_id):
    if node.get("id") == comp_id:
        return node
    for ch in node.get("children", []) or []:
        hit = _find(ch, comp_id)
        if hit:
            return hit
    return None


class TestPreviewLayout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cfg = _config()
        cls.quiz = _find(cfg["layout"], m.quiz_col._id)
        cls.pad = _find(cfg["layout"], m.pad_col._id)
        cls.deps = cfg["dependencies"]

    def test_preview_between_answer_box_and_mathpad(self):
        # Gradio 는 이어진 입력 칸(답 고르기·답 쓰기)을 보이지 않는 묶음(Form)으로 감싼다 -> 답 칸이 든 바로 아래 자식 기준
        kids = self.quiz["children"]
        order = [ch["id"] for ch in kids]
        i_text = next(i for i, ch in enumerate(kids) if _find(ch, m.text._id))
        i_prev, i_pad = order.index(m.preview_md._id), order.index(m.pad_col._id)
        self.assertEqual(i_prev, i_text + 1, "미리보기는 답 쓰기 칸 바로 다음이어야 함")
        self.assertLess(i_prev, i_pad, "미리보기는 기호 입력판보다 위에 있어야 함")

    def test_preview_not_inside_mathpad(self):
        self.assertIsNone(_find(self.pad, m.preview_md._id), "미리보기가 기호 버튼 묶음 안에 있으면 휴대폰에서 가려짐")

    def test_answer_change_updates_preview(self):
        hits = [d for d in self.deps if [m.text._id, "change"] in [list(t) for t in d.get("targets", [])]
                and m.preview_md._id in d.get("outputs", [])]
        self.assertEqual(len(hits), 1, "답이 바뀌면(글자 입력·기호 버튼) 미리보기가 갱신돼야 함")
        pad_targets = [d for d in self.deps if any(t[0] == m.pad_btns[0][0]._id for t in d.get("targets", []))]
        self.assertIn(m.text._id, pad_targets[0]["outputs"], "기호 버튼은 답 칸을 바꾸고, 그 변화로 미리보기가 갱신됨")


class TestPreviewContent(unittest.TestCase):
    def test_preview_text(self):
        out = m.answer_preview("2^11×5×7")
        self.assertTrue(out.startswith("미리보기: $"), out)
        self.assertIn("2^{11}", out)
        self.assertEqual(m.answer_preview("   "), "")

    def test_short_answer_question_starts_with_empty_visible_preview(self):
        old = dict(m.TUTORS)
        try:
            rows = [{"source": "t", "source_ref": f"M01-low-{i}", "unit_id": "M01", "difficulty": "low",
                     "qtype": "short_answer", "stem_md": f"문제 {i}", "choices": [], "answer": "12",
                     "solution_md": "해설", "status": "published", "rights_status": "cleared"} for i in range(12)]
            tutor = Tutor(Pool(rows), [{"id": "M01", "name": "소인수분해", "level": "middle"}])
            m.TUTORS["student"] = m.TUTORS["teacher"] = tutor
            out = m.pick_level("low", {"uid": "s1", "role": "student", "name": "김학생", "unit": "M01"})
            self.assertTrue(out[m.text]["visible"])
            self.assertEqual(out[m.preview_md]["value"], "")
            self.assertTrue(out[m.preview_md]["visible"], "주관식이면 미리보기 자리가 보여야 함")
        finally:
            m.TUTORS.clear()
            m.TUTORS.update(old)

    def test_multiple_choice_hides_preview(self):
        old = dict(m.TUTORS)
        try:
            rows = [{"source": "t", "source_ref": f"M01-low-{i}", "unit_id": "M01", "difficulty": "low",
                     "qtype": "multiple_choice", "stem_md": f"문제 {i}", "choices": ["① 1", "② 2", "③ 3", "④ 4", "⑤ 5"],
                     "answer": "1", "solution_md": "해설", "status": "published", "rights_status": "cleared"} for i in range(12)]
            tutor = Tutor(Pool(rows), [{"id": "M01", "name": "소인수분해", "level": "middle"}])
            m.TUTORS["student"] = m.TUTORS["teacher"] = tutor
            out = m.pick_level("low", {"uid": "s1", "role": "student", "name": "김학생", "unit": "M01"})
            self.assertFalse(out[m.preview_md]["visible"], "객관식에는 미리보기가 없어야 함")
        finally:
            m.TUTORS.clear()
            m.TUTORS.update(old)


if __name__ == "__main__":
    unittest.main()
