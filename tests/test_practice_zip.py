"""연수용 실습 압축파일 (2026-12-09): scripts/make_practice_zip.py
- 압축을 풀면 저장소 이름 폴더 하나 (math-ai-tutor-2022/)
- 앱 코드·예시 데이터·가상 학교·안내 문서가 들어 있고, 운영 정보·개인정보·AI Hub 원문은 들어 있지 않다
- 만들 때 비밀 값·개인정보 검사를 하고, 걸리면 압축파일을 만들지 않는다"""
import importlib.util
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_script(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


PZ = load_script("practice_zip", "make_practice_zip.py")
NAME = "math-ai-tutor-2022"


class SelectTest(unittest.TestCase):
    def test_keeps_code_and_drops_school_files(self):
        files = ["app/main.py", "scripts/04_normalize_aihub.py", "tests/test_engine.py", "db/001_schema.sql",
                 "configs/curriculum_units.yaml", "requirements.txt", "Dockerfile", "AGENTS.md", ".gitignore",
                 "PROJECT_STATUS.md", "DEPLOY.md", "docs/009_문항_오류신고_기능.md", "readme_.md",
                 "tools/review/elementary_ov1.py", "tools/review/aihub_ov_all.py", "tools/review/report_lookup.py",
                 "KakaoTalk_20261129_132530232.png", "data/aihub_normalized/aihub_A.jsonl", "mentor자격.md"]
        kept = PZ.select(files)
        for f in ("app/main.py", "scripts/04_normalize_aihub.py", "tests/test_engine.py", "db/001_schema.sql",
                  "configs/curriculum_units.yaml", "requirements.txt", "Dockerfile", "AGENTS.md", ".gitignore",
                  "tools/review/aihub_ov_all.py", "tools/review/report_lookup.py"):
            self.assertIn(f, kept)
        for f in ("PROJECT_STATUS.md", "DEPLOY.md", "docs/009_문항_오류신고_기능.md", "readme_.md",
                  "tools/review/elementary_ov1.py", "KakaoTalk_20261129_132530232.png",
                  "data/aihub_normalized/aihub_A.jsonl", "mentor자격.md"):
            self.assertNotIn(f, kept)


class CheckTest(unittest.TestCase):
    def test_finds_secrets_and_personal_tokens(self):
        probs = PZ.find_problems({"a.py": "KEY = 'sb_secret_abcdefghijklmnop'",
                                  "b.md": "연락: someone.real@gmail.com",
                                  "c.py": "ok = 1"}, tokens=["someone.real"])
        self.assertEqual(sorted(p[0] for p in probs), ["a.py", "b.md"])

    def test_jwt_and_hf_token_patterns(self):
        probs = PZ.find_problems({"x": "eyJhbGciOiJIUzI1NiIsInR5cCI6.eyJyb2xlIjoic2VydmljZV9yb2xlIn0.abc",
                                  "y": "hf_ABCDEFGHIJKLMNOPQRSTUVWXYZ12"}, tokens=[])
        self.assertEqual(len(probs), 2)

    def test_scrub_replaces_owner_email_only(self):
        text = 'adm = "owner99@gmail.com"; other = "hana@gmail.com"'
        out = PZ.scrub(text, ["owner99"])
        self.assertNotIn("owner99", out)
        self.assertIn("hana@gmail.com", out)
        self.assertIn(PZ.SAFE_EMAIL, out)


class BuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.zip = PZ.build(NAME, Path(cls.tmp.name))
        cls.zf = zipfile.ZipFile(cls.zip)
        cls.names = cls.zf.namelist()

    @classmethod
    def tearDownClass(cls):
        cls.zf.close()
        cls.tmp.cleanup()

    def test_zip_name_is_repo_name_and_one_top_folder(self):
        self.assertEqual(self.zip.name, NAME + ".zip")
        self.assertEqual({n.split("/")[0] for n in self.names}, {NAME})

    def test_has_what_trainees_need(self):
        for f in ("app/demo.py", "app/stats.py", "app/server.py", "scripts/make_practice_data.py",
                  "scripts/make_demo_school.py", "scripts/demo.ps1", "README.md", ".env.example",
                  "docs/연수_Supabase_구글_설정.md", "PROJECT_STATUS.md", "requirements.txt",
                  "practice_data/demo_school/db.json", "practice_data/norm/aihub_A_fixed.jsonl",
                  "practice_data/norm/aihub_B_sel.jsonl",
                  "practice_data/aihub_sample/3.개방데이터/1.데이터/Training/02.라벨링데이터/TL_05.중학교_1학년_01.객관식.zip"):
            self.assertIn(f"{NAME}/{f}", self.names, f)
        self.assertTrue(any(n.startswith(f"{NAME}/practice_data/figures/") and n.endswith(".png") for n in self.names))

    def test_has_no_school_or_original_data(self):
        bad = [n for n in self.names if n.startswith(f"{NAME}/data/") or "/tools/review/aihub_ov_batch" in n
               or n.endswith("DEPLOY.md") or "/docs/0" in n or "KakaoTalk" in n]
        self.assertEqual(bad, [])

    def test_no_secrets_or_owner_tokens_inside(self):
        texts = {}
        for n in self.names:
            if n.endswith((".py", ".md", ".txt", ".sql", ".yaml", ".csv", ".json", ".jsonl", ".ps1", ".gs", ".html", ".example")) \
                    or n.endswith(("Dockerfile", ".gitignore", ".dockerignore")):
                texts[n] = self.zf.read(n).decode("utf-8", errors="replace")
        self.assertEqual(PZ.find_problems(texts, PZ.personal_tokens(ROOT)), [])

    def test_trainee_status_and_readme_explain_start(self):
        readme = self.zf.read(f"{NAME}/README.md").decode("utf-8")
        for w in ("git init", "scripts\\demo.ps1", "DEMO", "AI Hub", "가상",
                  "Expand-Archive", "cd D:\\연수\\math-ai-tutor-2022"):      # 압축 풀기~체험 모드 명령은 반드시 기록 (사용자 요청)
            self.assertIn(w, readme)
        self.assertIn("SUPABASE_URL", self.zf.read(f"{NAME}/.env.example").decode("utf-8"))
        self.assertNotIn("=sb_", self.zf.read(f"{NAME}/.env.example").decode("utf-8"))

    def test_readme_starts_with_space_header(self):
        # 압축 폴더에서 deploy_hf.ps1 로 배포하면 이 README 가 Space 의 README 가 된다 → Space 설정 머리말 필수 (1권 12-4)
        readme = self.zf.read(f"{NAME}/README.md").decode("utf-8")
        self.assertTrue(readme.startswith(PZ.space_header()), readme[:80])
        self.assertEqual(readme.count(PZ.space_header()), 1)


class SpaceHeaderTest(unittest.TestCase):
    def test_header_comes_from_repo_readme(self):
        h = PZ.space_header()
        self.assertTrue(h.startswith("---\n") and h.endswith("---\n"), h)
        self.assertIn("sdk: docker", h)
        self.assertIn("app_port: 7860", h)
        self.assertTrue((ROOT / "README.md").read_text(encoding="utf-8").startswith(h))

    def test_with_space_header_adds_once(self):
        once = PZ.with_space_header("# 제목\n")
        self.assertEqual(once, PZ.space_header() + "\n# 제목\n")
        self.assertEqual(PZ.with_space_header(once), once)


if __name__ == "__main__":
    unittest.main()
