"""1권(수학 비서 1권) 따라 하기용 소스코드 압축파일: scripts/make_book1_zip.py
- 2권 실습 압축파일(make_practice_zip.py)의 비밀 값 검사·예시 데이터를 그대로 쓰고, 1권 16장 파일을 더 넣는다
- 실제 문항(data/)·학교 운영 문서·손 보정 묶음은 넣지 않는다"""
import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_script(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


B1 = load_script("book1_zip", "make_book1_zip.py")
PZ = load_script("practice_zip_for_b1", "make_practice_zip.py")


class SelectTest(unittest.TestCase):
    FILES = ["app/main.py", "app/images.py", "scripts/06_load_supabase.py", "tests/test_engine.py",
             "db/001_schema.sql", "configs/curriculum_units.yaml", "requirements.txt", "Dockerfile", "AGENTS.md",
             ".claude/skills/ops/SKILL.md", ".claude/skills/ebsi-add/SKILL.md", ".claude/agents/ebsi-adder.md",
             ".claude/agents/report-fixer.md",
             "tools/review/ebsi_add_check.py", "tools/review/ops_state.py", "tools/review/regress.py",
             "tools/review/install.py", "tools/review/report_lookup.py", "tools/review/aihub_ov_all.py",
             "tools/ebsi_add_skill_plan.md", "tools/ops_orchestration_plan.md", "tools/choice_figure_fix_plan.md",
             "tools/favicon_app_icon_prompt.md",
             # 빼야 하는 것
             "PROJECT_STATUS.md", "DEPLOY.md", "docs/005_EBSi_처리_설계와_인수인계.md", "data/ebsi/load/ebsi_h1.jsonl",
             "tools/review/aihub_ov_batch1.py", "tools/review/elementary_ov1.py", "assets/QR.png",
             "scripts/make_practice_zip.py", "tests/test_practice_zip.py",
             "scripts/make_book1_zip.py", "tests/test_book1_zip.py", "mentor자격.md"]

    def test_keeps_book1_files(self):
        kept = B1.select(self.FILES)
        for f in ("app/main.py", "app/images.py", "scripts/06_load_supabase.py", "tests/test_engine.py",
                  ".claude/skills/ops/SKILL.md", ".claude/agents/ebsi-adder.md", ".claude/agents/report-fixer.md",
                  "tools/review/ebsi_add_check.py", "tools/review/ops_state.py", "tools/review/regress.py",
                  "tools/review/install.py", "tools/ops_orchestration_plan.md", "tools/choice_figure_fix_plan.md"):
            self.assertIn(f, kept)

    def test_drops_data_school_docs_and_author_tools(self):
        kept = B1.select(self.FILES)
        for f in ("PROJECT_STATUS.md", "DEPLOY.md", "docs/005_EBSi_처리_설계와_인수인계.md",
                  "data/ebsi/load/ebsi_h1.jsonl", "tools/review/aihub_ov_batch1.py", "tools/review/elementary_ov1.py",
                  "scripts/make_practice_zip.py", "tests/test_practice_zip.py",
                  "scripts/make_book1_zip.py", "tests/test_book1_zip.py", "mentor자격.md"):
            self.assertNotIn(f, kept)

    def test_keeps_elementary_unit_list_doc_only(self):
        # 12-15 압축파일 시험(1권 07-2)에서 발견: 23_elementary_units.py 가 읽는 단원 목록이 docs/ 와 함께 빠져
        # FileNotFoundError. 교육과정 단원 목록이라 넣고, 다른 학교 운영 문서는 계속 뺀다.
        kept = B1.select(["docs/초등_단원목록_2022.md", "docs/005_EBSi_처리_설계와_인수인계.md",
                          "scripts/23_elementary_units.py"])
        self.assertEqual(kept, ["docs/초등_단원목록_2022.md", "scripts/23_elementary_units.py"])

    def test_qr_original_not_needed(self):
        # 앱 QR 원본은 책(1권 15-9)에 이미 있고, 앱 실행에 필요 없다
        self.assertNotIn("assets/QR.png", B1.select(self.FILES))

    def test_practice_zip_skips_book1_builder(self):
        # 2권 압축파일을 다시 만들 때 1권용 도구가 끼어 들어가 테스트가 깨지지 않게
        kept = PZ.select(["scripts/make_book1_zip.py", "tests/test_book1_zip.py", "app/main.py"])
        self.assertEqual(kept, ["app/main.py"])

    def test_book1_only_files_go_to_book1_not_practice(self):
        # 12-15 압축파일 시험에서 발견: 1권 16장 테스트·스킬이 2권 압축에 들어가 tools/review 모듈이 없어 ERROR 2
        book1_only = [".claude/skills/ops/SKILL.md", ".claude/skills/ebsi-add/SKILL.md",
                      "tests/test_ops_state.py", "tests/test_ebsi_add_check.py"]
        files = book1_only + ["app/main.py", "tests/test_question_picture.py", ".claude/skills/report-triage/SKILL.md"]
        self.assertEqual(PZ.select(files), [".claude/skills/report-triage/SKILL.md", "app/main.py",
                                            "tests/test_question_picture.py"])
        kept = B1.select(files)
        for f in book1_only + ["tests/test_question_picture.py"]:
            self.assertIn(f, kept)


class ReadmeTest(unittest.TestCase):
    def test_readme_maps_chapters(self):
        text = B1.README
        for ch in ("03", "06", "09", "11", "12", "13", "14", "16"):
            self.assertIn(f"| {ch}", text)
        for word in ("data/", "practice_data/", "python -m unittest", "demo.ps1", ".env.example"):
            self.assertIn(word, text)

    def test_readme_has_no_hard_rule_or_secret(self):
        self.assertNotIn("\n---\n", B1.README)
        self.assertEqual(PZ.find_problems({"README.md": B1.README}, []), [])

    def test_zip_readme_starts_with_space_header(self):
        # 본문에는 가로줄이 없고, 압축에 넣을 때만 맨 위에 Space 설정 머리말을 붙인다 (1권 12-4)
        text = B1.readme_bytes().decode("utf-8")
        self.assertTrue(text.startswith(PZ.space_header()))
        self.assertTrue(text.endswith(B1.README))


if __name__ == "__main__":
    unittest.main()
