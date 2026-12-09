"""영역 카드 이름: 수학Ⅰ -> 대수, 수학Ⅱ -> 미적분Ⅰ (영역 id math1·math2 와 소속 단원은 그대로)."""
import unittest
from pathlib import Path

from app.data_source import load_areas, load_units
from app.intent import rank_units

ROOT = Path(__file__).resolve().parents[1]


class TestAreaNames(unittest.TestCase):
    def test_area_names_and_order(self):
        self.assertEqual([(a["id"], a["name"]) for a in load_areas()],
                         [("common", "공통수학"), ("math1", "대수"), ("math2", "미적분Ⅰ"),
                          ("stats", "확률과 통계"), ("middle", "중학교 복습"),
                          ("e3", "초등 3학년"), ("e4", "초등 4학년"), ("e5", "초등 5학년"), ("e6", "초등 6학년")])

    def test_units_keep_area_ids(self):
        units = load_units({f"U{i}" for i in range(21, 37)})
        self.assertEqual(sum(1 for u in units if "math1" in u["areas"]), 8)
        self.assertEqual(sum(1 for u in units if "math2" in u["areas"]), 8)

    def test_old_names_gone_from_area_cards(self):
        names = {a["name"] for a in load_areas()}
        self.assertNotIn("수학Ⅰ", names)
        self.assertNotIn("수학Ⅱ", names)

    def test_natural_language_new_subject_words_prefer_high_school(self):
        units = [{"id": "M01", "name": "소인수분해", "level": "middle", "areas": ["middle"]},
                 {"id": "U21", "name": "지수", "level": "high", "areas": ["math1"]}]
        for q in ("대수 공부하고 싶어", "미적분 문제 풀래", "수학1 할래"):
            ranked = rank_units(q, units)
            self.assertTrue(ranked, q)
            self.assertEqual(ranked[0][1]["id"], "U21", q)

    def test_seed_sql_matches_yaml(self):
        sql = (ROOT / "db" / "002_seed_units.sql").read_text(encoding="utf-8")
        self.assertIn("('math1', '대수', 2)", sql)
        self.assertIn("('math2', '미적분Ⅰ', 3)", sql)
        self.assertNotIn("'수학Ⅰ'", sql)
        self.assertNotIn("'수학Ⅱ'", sql)


if __name__ == "__main__":
    unittest.main()
