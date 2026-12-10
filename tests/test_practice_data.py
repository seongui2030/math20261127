"""실습용 예시 데이터 (2026-12-09): AI Hub 와 같은 폴더·파일·JSON 구조의 직접 만든 문항으로
04 정규화 → 21 보정 → 22 그림 문항까지 책의 명령이 끝까지 돌아가는지 확인한다.
예시 문항은 원본 AI Hub 글을 쓰지 않고 생성기가 숫자를 바꿔 만든다(정답은 생성기가 계산)."""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.engine import grade  # noqa: E402


def load_script(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


GEN = load_script("practice_gen", "make_practice_data.py")
UNITS = {"E01", "E25", "M04", "M10", "M17", "M22", "U04", "U12"}
DATA = "3.개방데이터/1.데이터"


def read_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def run(*args):
    r = subprocess.run([sys.executable, *map(str, args)], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                       env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"})
    if r.returncode != 0:
        raise AssertionError(f"실패: {args}\n{r.stdout}\n{r.stderr}")
    return r.stdout


class PracticeDataTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name) / "practice_data"
        cls.key = GEN.build(cls.out)                     # {source_ref: 정답 정보}
        cls.root = cls.out / "aihub_sample"
        cls.norm = Path(cls.tmp.name) / "norm"
        run("scripts/04_normalize_aihub.py", "--root", cls.root, "--out", cls.norm)
        cls.rows = {t: read_jsonl(cls.norm / f"aihub_{t}.jsonl") for t in "ABC"}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    # ---- 구조
    def test_folders_and_zip_names_like_aihub(self):
        lab = sorted(p.name for p in (self.root / DATA).rglob("*L_*.zip"))
        raw = sorted(p.name for p in (self.root / DATA).rglob("*S_*.zip"))
        self.assertIn("TL_05.중학교_1학년_01.객관식.zip", lab)
        self.assertIn("VL_01.초등학교_3학년_02.주관식.zip", lab)
        self.assertEqual(len(lab), len(raw))
        for p in (self.root / DATA).rglob("TL_*.zip"):
            self.assertEqual(p.parent.name, "02.라벨링데이터")
            self.assertEqual(p.parent.parent.name, "Training")

    def test_label_json_has_aihub_keys_and_example_names(self):
        z = next((self.root / DATA).rglob("TL_05*객관식.zip"))
        with zipfile.ZipFile(z) as zf:
            d = json.loads(zf.read(zf.infolist()[0]).decode("utf-8"))
        self.assertEqual(set(d), {"raw_data_info", "source_data_info", "learning_data_info"})
        self.assertTrue(d["source_data_info"]["source_data_name"].startswith("EX_"))
        self.assertIn("예시", d["raw_data_info"]["publisher"])
        self.assertIn("2022_achievement_standard", d["source_data_info"])
        box = d["learning_data_info"][0]["class_info_list"][0]
        self.assertEqual(box["Type"], "Bounding_Box")

    def test_raw_png_pairs_with_label(self):
        lab = next((self.root / DATA).rglob("VL_05*객관식.zip"))
        raw = lab.parents[1] / "01.원천데이터" / lab.name.replace("VL_", "VS_")
        with zipfile.ZipFile(lab) as a, zipfile.ZipFile(raw) as b:
            names_a = {Path(i.filename).stem for i in a.infolist()}
            names_b = {Path(i.filename).stem for i in b.infolist()}
        self.assertEqual(names_a, names_b)

    def test_deterministic(self):
        with tempfile.TemporaryDirectory() as t:
            GEN.build(Path(t) / "p")
            for z in self.out.rglob("*.zip"):
                other = Path(t) / "p" / z.relative_to(self.out)
                self.assertEqual(z.read_bytes(), other.read_bytes(), z.name)

    # ---- 04 정규화
    def test_tiers_and_units(self):
        n = {t: len(v) for t, v in self.rows.items()}
        self.assertGreater(n["A"], 100)
        self.assertGreater(n["B"], 10)
        self.assertGreater(n["C"], 3)
        ab = [r for t in "AB" for r in self.rows[t]]
        self.assertEqual({r["unit_id"] for r in ab}, UNITS)
        per = Counter(r["unit_id"] for r in ab)
        for u in UNITS:
            self.assertGreaterEqual(per[u], 10, u)      # 단원 카드가 열리는 수 (min_pool)
        self.assertFalse([r for r in ab if "unit_unmapped" in r["source_meta"]["flags"]])

    def test_answers_match_generator_and_self_grade(self):
        for t in "AB":
            for r in self.rows[t]:
                k = self.key[r["source_ref"]]
                if r["qtype"] == "multiple_choice":
                    self.assertEqual(r["answer"], str(k["index"]), r["source_ref"])
                self.assertTrue(grade(r, r["answer"]), r["source_ref"])

    def test_defects_are_planted_for_practice(self):
        flags = Counter(f for t in "ABC" for r in self.rows[t] for f in r["source_meta"]["flags"])
        for f in ("decimal_space_fixed", "html_cleaned", "table_rendered", "answer_marker_inferred", "solution_missing"):
            self.assertGreater(flags[f], 0, f)
        reasons = Counter(x.split(":")[0] for r in self.rows["C"] for x in r["source_meta"]["reasons"])
        self.assertGreater(reasons["choices_incomplete"], 0)
        self.assertGreater(reasons["broken_math_in_stem_or_choice"], 0)

    # ---- 21 보정
    def test_fix21_rules_fire(self):
        out = Path(self.tmp.name) / "fixed.jsonl"
        txt = run("scripts/21_aihub_fix.py", "--src", self.norm / "aihub_A.jsonl", "--out", out,
                  "--ov", Path(self.tmp.name) / "none.jsonl")
        for rule in ("R1_sub_label", "R2_answer_label", "R6_stem_number"):
            self.assertIn(rule, txt)
        fixed = read_jsonl(out)
        self.assertTrue(all(grade(r, r["answer"]) for r in fixed))

    # ---- 22 그림 문항
    def test_fig22_crops_from_practice_raw(self):
        out = Path(self.tmp.name) / "b_sel.jsonl"
        figs = Path(self.tmp.name) / "figs"
        txt = run("scripts/22_aihub_b_figures.py", "--src", self.norm / "aihub_B.jsonl", "--out", out,
                  "--ov", Path(self.tmp.name) / "none.jsonl", "--raw", self.root / DATA, "--fig-dir", figs)
        sel = read_jsonl(out)
        self.assertGreaterEqual(len(sel), 10, txt)
        self.assertEqual({r["unit_id"] for r in sel}, {"M17", "M22"})
        for r in sel:
            for p in r["figure_paths"]:
                self.assertTrue((figs / Path(p).name).exists(), p)


if __name__ == "__main__":
    unittest.main()
