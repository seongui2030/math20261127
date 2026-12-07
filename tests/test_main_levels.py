import unittest

from app import main as m
from app.engine import LEVEL_KO, Pool, Rules
from app.tutor import Tutor


def _rows(counts: dict[str, int], unit_id: str = "M35"):
    out = []
    for lv, n in counts.items():
        for i in range(n):
            out.append({
                "source": "t", "source_ref": f"{unit_id}-{lv}-{i}", "unit_id": unit_id, "difficulty": lv,
                "qtype": "multiple_choice", "stem_md": f"{unit_id} {lv} 문제 {i}",
                "choices": ["① 1", "② 2", "③ 3", "④ 4", "⑤ 5"], "answer": "1",
                "solution_md": "해설", "status": "published", "rights_status": "ok",
            })
    return out


class TestMainLevelSelection(unittest.TestCase):
    def setUp(self):
        self.old_tutors = dict(m.TUTORS)

    def tearDown(self):
        m.TUTORS.clear()
        m.TUTORS.update(self.old_tutors)

    def test_pick_unit_only_shows_available_levels_and_starts_matching_difficulty(self):
        # M35 확률(하 44, 중 8, 상 3): 상 선택 시 첫 문제가 난이도 상으로 출력되어야 함
        rows = _rows({"low": 44, "mid": 8, "high": 3}, "M35")
        tutor = Tutor(Pool(rows), [{"id": "M35", "name": "확률", "level": "middle"}])
        m.TUTORS["student"] = tutor
        m.TUTORS["teacher"] = tutor

        c = {"uid": "s1", "role": "student", "name": "김학생"}
        unit_out = m.pick_unit("M35", c)
        for lv in ("low", "mid", "high"):
            self.assertTrue(unit_out[m.level_btns[lv]]["visible"], lv)

        quiz_out = m.pick_level("high", unit_out[m.ctx])
        self.assertIn("1번째 문제 · 난이도 상", quiz_out[m.q_md])
        self.assertEqual(quiz_out[m.msg], "")

    def test_zero_count_level_card_is_hidden(self):
        # 상 문항이 0개인 단원은 하·중 카드만 보여야 함
        rows = _rows({"low": 12, "mid": 5, "high": 0}, "M08")
        tutor = Tutor(Pool(rows), [{"id": "M08", "name": "문자의 사용과 식의 값", "level": "middle"}])
        m.TUTORS["student"] = tutor
        m.TUTORS["teacher"] = tutor

        c = {"uid": "s1", "role": "student", "name": "김학생"}
        unit_out = m.pick_unit("M08", c)
        self.assertTrue(unit_out[m.level_btns["low"]]["visible"])
        self.assertTrue(unit_out[m.level_btns["mid"]]["visible"])
        self.assertFalse(unit_out[m.level_btns["high"]]["visible"])

        # 예외적으로 비어 있는 난이도로 시작하더라도 사용자에게 이동 안내가 표시됨
        quiz_out = m.pick_level("high", unit_out[m.ctx])
        self.assertIn("난이도 중", quiz_out[m.q_md])
        self.assertIn(LEVEL_KO["mid"], quiz_out[m.msg])


if __name__ == "__main__":
    unittest.main()
