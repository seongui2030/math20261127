"""라벨 전수 조사 도구(scripts/survey_aihub_labels_v3.py)의 단원 목록 읽기 (1권 03-4).

초등 단원(E01~E48)이 curriculum_units.yaml 에 들어온 뒤에도 고등 42개·중학교 35개를 그대로 읽어야
'고등 단원 재고' 줄이 책과 같게 나온다(단원 42개 x 3 = 126칸, 문항 0개인 단원도 표시).
"""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_script(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


SURVEY = load_script("survey_v3", "survey_aihub_labels_v3.py")


class LoadAllUnitsTest(unittest.TestCase):
    def test_reads_high_and_middle_units_from_real_yaml_with_elementary(self):
        units = SURVEY.load_all_units(ROOT / "configs" / "curriculum_units.yaml")
        levels = [lvl for _, _, lvl in units]
        self.assertEqual((levels.count("high"), levels.count("middle")), (42, 35))
        self.assertEqual(units[0], ("U01", "다항식의 연산", "high"))
        self.assertFalse(any(uid.startswith("E") for uid, _, _ in units))

    def test_pairs_each_id_with_its_own_name(self):
        text = (
            'areas:\n  - {id: common, name: "공통수학", sort_order: 1}\n'
            'units:\n'
            '  - id: U01\n    name: "다항식의 연산"\n    level: high\n'
            '  - id: E01\n    name: "덧셈과 뺄셈"\n    level: elementary\n'
            '  - id: M04\n    name: "정수와 유리수의 계산"\n    level: middle\n'
        )
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "units.yaml"
            p.write_text(text, encoding="utf-8")
            self.assertEqual(SURVEY.load_all_units(p),
                             [("U01", "다항식의 연산", "high"), ("M04", "정수와 유리수의 계산", "middle")])

    def test_missing_file_gives_empty_list(self):
        self.assertEqual(SURVEY.load_all_units(ROOT / "configs" / "없는파일.yaml"), [])


if __name__ == "__main__":
    unittest.main()
