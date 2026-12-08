"""신고 문항 조회 도구 (tools/review/report_lookup.py): 신고 CSV -> 로컬 원본 문항 묶음(md·json). DB 미사용."""
import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("report_lookup", ROOT / "tools" / "review" / "report_lookup.py")
RL = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(RL)

ITEM_A = {"source": "aihub", "source_ref": "S3_중등_1_000001", "unit_id": "M32", "difficulty": "low",
          "qtype": "multiple_choice", "stem_md": "줄기와 잎 그림 문제", "choices": ["① 1", "② 2", "③ 3", "④ 4", "⑤ 5"],
          "answer": "3", "accepted_answers": [], "solution_md": "해설 A"}
ITEM_B = {"source": "aihub", "source_ref": "S3_중등_2_000777", "unit_id": "M27", "difficulty": "mid",
          "qtype": "short_answer", "stem_md": "닮음 문제", "answer": "12", "accepted_answers": ["12cm"], "solution_md": "해설 B",
          "figure_paths": ["aihub/b/2_000777_1.png", "aihub/b/없는그림.png"]}
ITEM_E = {"source": "ebsi", "source_ref": "ebsi_h2_2025_06_12", "id": "ebsi_h2_2025_06_12", "unit_id": "U31",
          "difficulty": "high", "qtype": "short_answer", "stem_md": "미분계수 문제", "answer": "5", "solution_md": "해설 E"}

ADMIN_CSV = ("qid,source,source_ref,unit_id,difficulty,status,hidden,reporters,kinds,notes,last_at\n"
             "uuid-a,aihub,S3_중등_1_000001,M32,low,new,yes,2,answer:2,정답이 4 같아요 / 이상해요,2026-12-08T10:00\n"
             "uuid-b,aihub,S3_중등_2_000777,M27,mid,checking,no,1,figure:1,,2026-12-08T09:00\n"
             "uuid-e,ebsi,ebsi_h2_2025_06_12,U31,high,new,no,1,math:1,,2026-12-07T09:00\n"
             "uuid-x,aihub,S3_없음,M01,low,new,no,1,stem:1,,2026-12-07T08:00\n")
SQL_CSV = ("qid,source,source_ref,unit_id,difficulty,kind,note,screen,status,created_at\n"
           "uuid-a,aihub,S3_중등_1_000001,M32,low,answer,정답이 4 같아요,quiz,new,2026-12-08T10:00\n"
           "uuid-a,aihub,S3_중등_1_000001,M32,low,figure,,stuck,new,2026-12-08T11:00\n")


class LookupBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.a = d / "aihub_A_fixed.jsonl"
        self.b = d / "aihub_B_sel.jsonl"
        self.e = d / "ebsi_h2.jsonl"
        for p, item in ((self.a, ITEM_A), (self.b, ITEM_B), (self.e, ITEM_E)):
            p.write_text(json.dumps(item, ensure_ascii=False) + "\n", encoding="utf-8")
        self.figs = d / "figs"
        self.figs.mkdir()
        (self.figs / "2_000777_1.png").write_bytes(b"png")
        self.fig_map = {"aihub/b/": self.figs}
        self.csv = d / "reports.csv"
        self.csv.write_text("﻿" + ADMIN_CSV, encoding="utf-8")
        self.out = d / "out"

    def tearDown(self):
        self.tmp.cleanup()

    def bundle(self, csv_text=None):
        if csv_text is not None:
            self.csv.write_text(csv_text, encoding="utf-8")
        index = RL.load_index([self.a, self.b, self.e])
        return RL.build_bundle(RL.read_reports(self.csv), index, self.fig_map)


class TestFindAndRoute(LookupBase):
    def test_finds_items_from_each_file_with_route(self):
        items = {x["qid"]: x for x in self.bundle()}
        a, b, e, x = items["uuid-a"], items["uuid-b"], items["uuid-e"], items["uuid-x"]
        self.assertEqual(a["item"]["answer"], "3")
        self.assertEqual(a["item"]["solution_md"], "해설 A")
        self.assertIn("aihub_ov_batch", a["route"])
        self.assertIn("21_aihub_fix.py", a["route"])
        self.assertIn("aihub_b_ov", b["route"])
        self.assertIn("22_aihub_b_figures.py", b["route"])
        self.assertIn("EBSi", e["route"])
        self.assertIn("사람 확인", e["route"])
        self.assertIsNone(x["item"])
        self.assertIn("로컬에 없음", x["route"])

    def test_report_fields_kept(self):
        a = next(x for x in self.bundle() if x["qid"] == "uuid-a")
        self.assertEqual(a["kinds"], {"answer": 2})
        self.assertIn("정답이 4 같아요", a["notes"])
        self.assertEqual(a["reporters"], 2)
        self.assertEqual(a["file"], "aihub_A_fixed.jsonl")

    def test_figure_existence(self):
        b = next(x for x in self.bundle() if x["qid"] == "uuid-b")
        self.assertEqual(b["figures"], [{"path": "aihub/b/2_000777_1.png", "exists": True},
                                        {"path": "aihub/b/없는그림.png", "exists": False}])

    def test_sql_export_format_grouped(self):
        items = self.bundle(SQL_CSV)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["kinds"], {"answer": 1, "figure": 1})
        self.assertEqual(items[0]["reporters"], 2)
        self.assertEqual(items[0]["screens"], ["quiz", "stuck"])

    def test_find_by_id_when_source_ref_missing(self):
        items = self.bundle("qid,source_ref,kinds\nebsi_h2_2025_06_12,,math:1\n")
        self.assertEqual(items[0]["item"]["source_ref"], "ebsi_h2_2025_06_12")


class TestOutput(LookupBase):
    def test_markdown_has_answer_and_solution(self):
        md = RL.render_md(self.bundle(), "reports.csv")
        for s in ("S3_중등_1_000001", "줄기와 잎 그림 문제", "정답", "해설 A", "12cm", "❌ 없음", "로컬에 없음"):
            self.assertIn(s, md)

    def test_main_writes_files_and_prints_counts_only(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = RL.main([str(self.csv), "--out", str(self.out), "--files", str(self.a), str(self.b), str(self.e),
                            "--date", "20261208"])
        self.assertEqual(code, 0)
        md, js = self.out / "report_bundle_20261208.md", self.out / "report_bundle_20261208.json"
        self.assertTrue(md.exists() and js.exists())
        data = json.loads(js.read_text(encoding="utf-8"))
        self.assertEqual(len(data["items"]), 4)
        printed = buf.getvalue()
        self.assertIn("4", printed)
        for secret in ("해설 A", "줄기와 잎", "정답이 4"):
            self.assertNotIn(secret, printed)                   # 화면에는 건수만

    def test_default_out_is_data_review(self):
        self.assertEqual(RL.DEFAULT_OUT, ROOT / "data" / "review")

    def test_missing_csv(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(RL.main([str(self.out / "none.csv"), "--out", str(self.out)]), 1)


class TestSkillFile(unittest.TestCase):
    def test_skill_exists_with_rules(self):
        p = ROOT / ".claude" / "skills" / "report-triage" / "SKILL.md"
        self.assertTrue(p.exists())
        t = p.read_text(encoding="utf-8")
        self.assertTrue(t.startswith("---\nname: report-triage\n"))
        for must in ("report_lookup.py", "승인", "두 번", "06_load_supabase.py", "Supabase", "git push",
                     "report_triage_", "사람 확인"):
            self.assertIn(must, t, must)


if __name__ == "__main__":
    unittest.main()
