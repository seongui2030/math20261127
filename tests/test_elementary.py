"""초등 3~6학년 추가 (2026-12-09): 정규화(04)·단원 설정·단원 SQL 검사·퇴역(07) 안전장치."""
import csv
import importlib.util
import io
import json
import sys
import tempfile
import unittest
import zipfile
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def load_script(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod                      # dataclass 가 모듈을 찾을 수 있게 먼저 등록
    spec.loader.exec_module(mod)
    return mod


N04 = load_script("n04", "04_normalize_aihub.py")
SEED = load_script("seed", "gen_seed_units.py")
R07 = load_script("r07", "07_retire_missing.py")
YAML = yaml.safe_load((ROOT / "configs" / "curriculum_units.yaml").read_text(encoding="utf-8"))
ELEM_UNITS = [u for u in YAML["units"] if u.get("level") == "elementary"]
GRADE_AREA = {"e3": "e3", "e4": "e4", "e5": "e5", "e6": "e6"}


def elem_label(grade="3학년", semester="2학기", code="4수03-06", ans="5 cm"):
    """초등 라벨 JSON 한 개 (실제 구조를 줄인 것)"""
    box = lambda t: {"Type": "Bounding_Box", "Type_value": [[10, 10, 300, 40]], "text_description": t}
    return {
        "raw_data_info": {"school": "초등학교", "grade": grade, "semester": semester, "revision_year": "2015"},
        "source_data_info": {"source_data_name": "S3_초등_3_000001", "2009_achievement_standard": [" "],
                             "2015_achievement_standard": ["[4수02-06] 원의 중심, 반지름, 지름을 알고"],
                             "2022_achievement_standard": [f"[{code}] 원의 중심, 반지름, 지름을 이해하고"],
                             "level_of_difficulty": "하", "types_of_problems": "주관식"},
        "learning_data_info": [
            {"class_name": "문항(텍스트)", "class_info_list": [box("지름이 10 cm 인 원의 반지름은 몇 cm 인가요?")]},
            {"class_name": "정답(텍스트)", "class_info_list": [box(ans)]},
            {"class_name": "해설(텍스트)", "class_info_list": [box("반지름은 지름의 반이므로 10 ÷ 2 = 5 (cm) 입니다.")]},
        ],
    }


class NormalizeElementaryTest(unittest.TestCase):
    def test_grade_codes(self):
        for g, c in (("3학년", "e3"), ("4학년", "e4"), ("5학년", "e5"), ("6학년", "e6")):
            self.assertEqual(N04.GRADE_CODE[("초등학교", g)], c)
        self.assertEqual(N04.GRADE_CODE[("중학교", "1학년")], "m1")           # 기존 학년 그대로

    def test_unit_by_grade_semester_code(self):
        um = {"elem": {("e3", "2학기", "4수03-06"): {"unit_id": "E09", "confidence": "high"}}}
        row, tier = N04.normalize_one(elem_label(), {"split": "training"}, um, Counter())
        self.assertEqual((row["grade_code"], row["unit_id"], row["difficulty"], tier), ("e3", "E09", "low", "A"))
        self.assertEqual(row["source_meta"]["unit_basis"], "elementary")
        self.assertEqual(row["answer"], "5 cm")

    def test_same_code_other_semester_is_not_mapped(self):
        um = {"elem": {("e3", "1학기", "4수03-06"): {"unit_id": "E02", "confidence": "high"}}}
        row, _ = N04.normalize_one(elem_label(semester="2학기"), {"split": "training"}, um, Counter())
        self.assertIsNone(row["unit_id"])
        self.assertIn("unit_unmapped", row["source_meta"]["flags"])

    def test_load_elem_map(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "m.csv"
            p.write_text("grade_code,semester,code_2022,unit_id,unit_name,confidence\n"
                         "e3,2학기,4수03-06,E09,원 (2학기),high\n", encoding="utf-8-sig")
            m = N04.load_elem_map(p)
        self.assertEqual(m[("e3", "2학기", "4수03-06")]["unit_id"], "E09")

    def test_reads_zip_part0_and_filters_school(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for name, school in (("TL_01.초등학교_3학년_02.주관식.zip.part0", "초등학교"),
                                 ("TL_05.중학교_1학년_02.주관식.zip.part0", "중학교")):
                with zipfile.ZipFile(root / name, "w") as z:
                    lab = elem_label()
                    lab["raw_data_info"]["school"] = school
                    z.writestr("a.json", json.dumps(lab, ensure_ascii=False))
            got = list(N04.iter_label_files(root, None, school="초등학교"))
            allz = list(N04.iter_label_files(root, None))
        self.assertEqual([o["zip"] for _, o in got], ["TL_01.초등학교_3학년_02.주관식.zip.part0"])
        self.assertEqual(len(allz), 2)

    def test_load_all_units_includes_elementary(self):
        ids = [u for u, _ in N04.load_all_units(ROOT / "configs" / "curriculum_units.yaml")]
        self.assertIn("E01", ids)
        self.assertIn("E48", ids)
        self.assertIn("M35", ids)


class ElementaryConfigTest(unittest.TestCase):
    def test_areas_per_grade(self):
        areas = {a["id"]: a["name"] for a in YAML["areas"]}
        self.assertEqual([areas[g] for g in ("e3", "e4", "e5", "e6")],
                         ["초등 3학년", "초등 4학년", "초등 5학년", "초등 6학년"])

    def test_48_units_12_per_grade_with_semester(self):
        self.assertEqual([u["id"] for u in ELEM_UNITS], [f"E{i:02d}" for i in range(1, 49)])
        per = Counter(u["areas"][0] for u in ELEM_UNITS)
        self.assertEqual(per, {"e3": 12, "e4": 12, "e5": 12, "e6": 12})
        for i, u in enumerate(ELEM_UNITS):
            sem = "1학기" if (i // 6) % 2 == 0 else "2학기"
            self.assertTrue(u["name"].endswith(f"({sem})"), u["name"])
            self.assertEqual(u["areas"], [f"e{3 + i // 12}"])

    def test_unit_names_unique_across_all_levels(self):
        names = [u["name"] for u in YAML["units"]]
        self.assertEqual(len(names), len(set(names)))

    def test_unit_map_rows_match_grade_and_semester(self):
        by_id = {u["id"]: u for u in ELEM_UNITS}
        rows = list(csv.DictReader(io.StringIO((ROOT / "configs" / "elementary_unit_map.csv").read_text(encoding="utf-8-sig"))))
        self.assertGreaterEqual(len(rows), 89)
        keys = [(r["grade_code"], r["semester"], r["code_2022"]) for r in rows]
        self.assertEqual(len(keys), len(set(keys)))
        for r in rows:
            u = by_id[r["unit_id"]]
            self.assertEqual(u["areas"], [r["grade_code"]], r)
            self.assertTrue(u["name"].endswith(f"({r['semester']})"), r)
            self.assertIn(r["confidence"], ("high", "medium"))

    def test_seed_validate_accepts_elementary(self):
        by_name = SEED.validate(YAML)
        self.assertEqual(sum(1 for u in by_name.values() if u["level"] == "elementary"), 48)

    def test_seed_validate_rejects_wrong_prefix(self):
        bad = json.loads(json.dumps(YAML))
        next(u for u in bad["units"] if u["id"] == "E01")["id"] = "M99"
        with self.assertRaises(SystemExit):
            SEED.validate(bad)


F21 = load_script("f21", "21_aihub_fix.py")


def sa(answer, solution, stem="계산해 보세요.", choices=None, qtype="short_answer"):
    return {"source_ref": "t", "qtype": qtype, "stem_md": stem, "choices": choices or [], "answer": answer,
            "accepted_answers": [answer], "solution_md": solution}


class StrictCheckTest(unittest.TestCase):
    """21 --strict (초등): 의심 문항은 넉넉히 제외 — 해설 100% 정확 원칙"""

    def test_passes_clean_item(self):
        self.assertIsNone(F21.strict_check(sa("8개", "$24 \\div 3=8$ 이므로 8개입니다.")))

    def test_no_solution(self):
        self.assertEqual(F21.strict_check(sa("8", "")), "S1 해설 없음")

    def test_unbalanced_dollar(self):
        self.assertTrue(F21.strict_check(sa("8", "$24 \\div 3=8 입니다.")).startswith("S2"))
        self.assertTrue(F21.strict_check(sa("8", "8", stem="계산 $3+5")).startswith("S2"))

    def test_answer_missing_from_solution(self):
        # 실제 사례: 정답은 1÷8 인데 해설은 7÷9 (S3_초등_6_010256)
        self.assertTrue(F21.strict_check(sa("1 \\div 8=\\frac{1}{8}", "$7 \\div 9=\\frac{7}{9}$")).startswith("S3"))

    def test_unit_notation_difference_is_ok(self):
        sol = "$15 \\mathrm{~L} 200 \\mathrm{~mL}-7 \\mathrm{~L} 400 \\mathrm{~mL}=7 \\mathrm{~L} 800 \\mathrm{~mL}$"
        self.assertIsNone(F21.strict_check(sa("7L 800mL", sol)))

    def test_word_or_symbol_answer_must_appear_in_solution(self):
        # 해설이 정답을 말하지 않으면 학생이 확인할 수 없음 -> 제외 (S3_초등_5_002919 '나, 라')
        self.assertTrue(F21.strict_check(sa("해원", "경호와 동주의 말이 틀렸습니다.")).startswith("S3"))
        self.assertTrue(F21.strict_check(sa("나, 라", "정육면체는 정사각형 6 개로 둘러싸인 도형입니다.")).startswith("S3"))
        self.assertIsNone(F21.strict_check(sa("야구", "55가 가장 크므로 야구입니다.")))
        self.assertIsNone(F21.strict_check(sa("㉠, ㉤", "많이 탄 버스는 ㉠ 46명, ㉤ 44명입니다.")))

    def test_broken_choice_fragment(self):
        ch = ["① } 5 \\frac{1}{4} \\div 3 \\\\ \\text {", "② 2", "③ 3", "④ 4", "⑤ 5"]
        r = sa("2", "풀이 2", choices=ch, qtype="multiple_choice")
        self.assertTrue(F21.strict_check(r).startswith("S4"))

    def test_symbol_label_answer_accepts_short_forms(self):
        r = sa("㉡ 11 \\frac{1}{3}", "$=11 \\frac{1}{3}$")
        self.assertTrue(F21.rule_symbol_answer(r))
        self.assertIn("㉡", r["accepted_answers"])
        self.assertIn("11 \\frac{1}{3}", r["accepted_answers"])
        self.assertEqual(r["answer"], "㉡ 11 \\frac{1}{3}")


class StrictCheckMoreTest(unittest.TestCase):
    """샘플 80문항 직접 풀이에서 찾은 결함 유형 (2026-12-09)"""

    def test_s5_broken_glyphs(self):
        for bad_sol in ("$3:(\\neg)=2:8$, 12", "㉡ $16$ Ⓛ $12$", "$2074$ ㉡ $&gt;$ ㉢ 12"):
            self.assertTrue(F21.strict_check(sa("12", bad_sol)).startswith("S5"), bad_sol)
        self.assertTrue(F21.strict_check(sa("35명", "175와 140의 최대공약수 35", stem="풍선 I75개와 행운권 I40장")).startswith("S5"))
        self.assertIsNone(F21.strict_check(sa("2", "$4\\gt 2$ 이므로 2", stem="I 와 V 중 큰 수")))   # 숫자 옆이 아니면 괜찮음

    def test_s6_stem_math_ends_with_operator(self):
        r = sa("1 \\frac{1}{18}", "$\\bigcirc=1 \\frac{1}{18}$", stem="값을 구하세요. $\\frac{5}{6}+\\frac{4}{9}=2 \\frac{1}{3}-$")
        self.assertTrue(F21.strict_check(r).startswith("S6"))

    def test_s7_stem_numbers_absent_from_solution(self):
        # 실제 사례 S3_초등_5_004542: 지문 5/12-3/8, 정답·해설은 다른 문제(3 6/9 - 2 5/9)
        r = sa("1 \\frac{1}{9}", "$=3 \\frac{6}{9}-2 \\frac{5}{9}=1 \\frac{1}{9}$", stem="$\\frac{5}{12}-\\frac{3}{8}$")
        self.assertTrue(F21.strict_check(r).startswith("S7"))
        ok = sa("1 \\frac{5}{8}", "$\\frac{72}{96}+\\frac{84}{96}=1 \\frac{5}{8}$ (12, 8 의 공배수 96)", stem="$\\frac{9}{12}+\\frac{7}{8}$")
        self.assertIsNone(F21.strict_check(ok))

    def test_s7_missing_data_after_daum(self):
        r = sa("7", "(8+4+6+5+9+10) ÷ 6 = 7", stem="다음 6개의 수들의 평균은 얼마인가요?")
        self.assertTrue(F21.strict_check(r).startswith("S7"))

    def test_s8_answer_too_complex(self):
        r = sa("\\begin{aligned} 10+4 &=14 \\end{aligned}", "$\\begin{aligned} 10+4 &=14 \\end{aligned}$")
        self.assertTrue(F21.strict_check(r).startswith("S8"))

    def test_s9_wrong_equality_in_solution(self):
        # 실제 사례 S3_초등_5_004628: 6×1 / 5×4 = 3/20 = 3/10 (3/20 이 틀림)
        bad = sa("\\frac{3}{10}", "$\\frac{6}{5} \\times \\frac{1}{4}=\\frac{6 \\times 1}{5 \\times 4}=\\frac{3}{20}=\\frac{3}{10}$",
                 stem="계산해 보세요. $\\frac{6}{5} \\times \\frac{1}{4}$")
        self.assertTrue(F21.strict_check(bad).startswith("S9"))

    def test_s9_correct_chains_pass(self):
        cases = [("4 \\frac{11}{15}", "$\\frac{8}{15}+4 \\frac{3}{15}=4 \\frac{11}{15}$", "$\\frac{8}{15}+4 \\frac{1}{5}$"),
                 ("15", "$110 \\div 7=15 \\cdots 5$, $6 \\times 2.5=15$", "$6 \\times 2.5$"),
                 ("3", "$\\begin{array}{l}(54+42) \\div 6-78 \\div 6 \\\\ =96 \\div 6-78 \\div 6 \\\\ =16-13=3\\end{array}$", "$54+42$"),
                 ("1.7", "$15.3 \\div 9=\\frac{153}{90}=\\frac{17}{10}=1.7$", "$15.3 \\div 9$")]
        for ans, sol, stem in cases:
            self.assertIsNone(F21.strict_check(sa(ans, sol, stem=stem)), sol)

    def test_s9_separate_equations_not_joined(self):
        # 실제 오판 사례: 줄바꿈·\quad·부등호·\cdot 로 나뉜 서로 다른 식
        for sol in ("$\\begin{array}{l}65 \\times 5=325 \\\\ 65 \\times 50=3250\\end{array}$",
                    "$\\frac{1}{2} \\times \\frac{1}{8}=\\frac{1}{16} \\quad \\frac{1}{6} \\times \\frac{1}{3}=\\frac{1}{18}$",
                    "$18 \\div 6=3\\lt 6 \\times 3=18$",
                    "$\\frac{3}{5}=\\frac{18}{30} \\cdot \\frac{7}{10}=\\frac{21}{30}$",
                    "$(\\text { 금성 })=45 \\times 0.91=40.95(\\mathrm{~kg}) \\\\ (\\text { 수성 })=45 \\times 0.38=17.1(\\mathrm{~kg})$"):
            self.assertIsNone(F21.wrong_equality(sol), sol)
        self.assertTrue(F21.wrong_equality("$800 \\div 125=8$"))                       # 실제 오류 (6.4)
        self.assertTrue(F21.wrong_equality("$\\begin{aligned} 5 \\times 3 & =15 \\\\ & =16\\end{aligned}$"))   # 이어지는 줄

    def test_eval_latex_basic(self):
        from fractions import Fraction as Fr
        self.assertEqual(F21.eval_latex("2 \\frac{3}{7} \\times 4"), Fr(17, 7) * 4)
        self.assertEqual(F21.eval_latex("(2+6) \\div 4"), 2)
        self.assertEqual(F21.eval_latex("0.4 \\times 45"), 18)
        self.assertIsNone(F21.eval_latex("15 \\cdots 5"))
        self.assertIsNone(F21.eval_latex("3(\\mathrm{~kg})"))

    def test_number_with_counter_accepts_number_only(self):
        r = sa("36상자", "$4 \\times 9=36$ (상자)")
        self.assertTrue(F21.rule_symbol_answer(r))
        self.assertIn("36", r["accepted_answers"])
        self.assertEqual(r["answer"], "36상자")

    def test_trailing_comma_answer_fixed(self):
        r = sa("이등변삼각형,", "길이가 같으므로 이등변삼각형입니다.")
        self.assertTrue(F21.rule_symbol_answer(r))
        self.assertEqual(r["answer"], "이등변삼각형")
        self.assertIn("이등변삼각형", r["accepted_answers"])


class LeftoverNumberTest(unittest.TestCase):
    """R1b (--strict): 원본 소문항 번호가 지문 수식 앞에 남은 것 (12-09 신고: E01 '계산해 보세요. 8 $678-353$')"""

    def test_separate_number_before_math(self):
        cases = [("계산해 보세요. 8 $678-353$", "$678-353=325$", "계산해 보세요. $678-353$"),
                 ("나눗셈을 하세요. 12 $24 \\div 4$", "$24 \\div 4=6$", "나눗셈을 하세요. $24 \\div 4$")]
        for stem, sol, want in cases:
            r = sa("x", sol, stem=stem)
            self.assertTrue(F21.rule_leftover_number(r), stem)
            self.assertEqual(r["stem_md"], want)

    def test_glued_number_in_math(self):
        r = sa("488", "$\\begin{array}{r}342 \\\\ +\\quad 146 \\\\ \\hline 488\\end{array}$", stem="계산해 보세요. $8342+146$")
        self.assertTrue(F21.rule_leftover_number(r))
        self.assertEqual(r["stem_md"], "계산해 보세요. $342+146$")

    def test_real_numbers_kept(self):
        for stem, sol in (("두 수의 곱을 구해 보세요. 7 $\\frac{2}{3}$", "$7 \\times \\frac{2}{3}=4 \\frac{2}{3}$"),
                          ("수로 표현해 보세요. 0 $\\frac{1}{2}$ 1", "반반이다이므로 $\\frac{1}{2}$"),
                          ("다음 수가 7의 배수일 때 알맞은 수를 구해 보세요. 7 $\\square$ 2", "$742 \\div 7=106$"),
                          ("계산해 보세요. 5 $5+3$", "$5+5+3=13$")):           # 번호처럼 보여도 해설에 쓰인 수면 둠
            r = sa("x", sol, stem=stem)
            self.assertFalse(F21.rule_leftover_number(r), stem)
            self.assertEqual(r["stem_md"], stem)


class FigureStrictTest(unittest.TestCase):
    """22 --strict: 그림 문항(B)에도 같은 초등 점검을 적용"""

    def setUp(self):
        self.f22 = load_script("f22", "22_aihub_b_figures.py")

    def test_strict_excludes_mismatched_solution(self):
        r = sa("1 \\div 8=\\frac{1}{8}", "$7 \\div 9=\\frac{7}{9}$", stem="그림을 보고 답하세요.")
        self.assertTrue(self.f22.apply_rules(r, {}, Counter(), strict=True).startswith("S3"))
        r2 = sa("1 \\div 8=\\frac{1}{8}", "$7 \\div 9=\\frac{7}{9}$", stem="그림을 보고 답하세요.")
        self.assertIsNone(self.f22.apply_rules(r2, {}, Counter()))           # 중·고등(기본)은 예전 그대로

    def test_strict_strips_source_number_and_keeps_clean(self):
        r = sa("8개", "$24 \\div 3=8$ (개)", stem="46. 그림을 보고 몇 개인지 쓰세요.")
        self.assertIsNone(self.f22.apply_rules(r, {}, Counter(), strict=True))
        self.assertEqual(r["stem_md"], "그림을 보고 몇 개인지 쓰세요.")


class RetireScopeTest(unittest.TestCase):
    """07: 주어진 파일에 있는 학년만 퇴역 대상 -> A·B 두 파일만 줘도 초등 문항은 퇴역되지 않음"""

    def test_only_grades_in_files(self):
        db = [{"source_ref": "m-1", "grade_code": "m1"}, {"source_ref": "m-2", "grade_code": "m1"},
              {"source_ref": "e-1", "grade_code": "e3"}, {"source_ref": "h-1", "grade_code": "h1"}]
        keep_refs, keep_grades = {"m-1", "h-1"}, {"m1", "h1"}
        self.assertEqual(R07.retire_targets(db, keep_refs, keep_grades), ["m-2"])

    def test_all_grades_when_elementary_file_given(self):
        db = [{"source_ref": "e-1", "grade_code": "e3"}, {"source_ref": "e-2", "grade_code": "e3"}]
        self.assertEqual(R07.retire_targets(db, {"e-1"}, {"e3"}), ["e-2"])


if __name__ == "__main__":
    unittest.main()
