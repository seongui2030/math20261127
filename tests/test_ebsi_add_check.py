"""tools/review/ebsi_add_check.py 자체 테스트 (가짜 파일로, 실제 data/ 는 건드리지 않음)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "review"))
import ebsi_add_check as ck  # noqa: E402


def row(exam, n, **kw):
    """적재 파일 한 행을 흉내 낸 것."""
    r = {"source_ref": f"{exam}_q{n:02d}", "answer": "1", "stem_md": f"문항 {n}",
         "item_image_path": f"ebsi/h1/{exam}/q{n:02d}.png", "figure_path": None, "figure_paths": [],
         "source_meta": {"exam": exam, "number": n, "visual_check": "verified", "solution_figure_paths": []},
         "embedding": "[0.1,0.2]"}
    r.update(kw)
    return r


class FindNewExams(unittest.TestCase):
    def make(self, names):
        d = Path(tempfile.mkdtemp())
        for n in names:
            (d / n).write_bytes(b"%PDF")
        return d

    def test_pair_missing_solution(self):
        d = self.make(["2026_03_hs1_problem.pdf"])
        new, problems = ck.find_new_exams(d, loaded=set())
        self.assertEqual(new, [])
        self.assertTrue(any("2026_03_hs1" in p and "해설" in p for p in problems))

    def test_already_loaded_is_not_new(self):
        d = self.make(["2025_10_hs1_problem.pdf", "2025_10_hs1_solution.pdf",
                       "2026_03_hs1_problem.pdf", "2026_03_hs1_solution.pdf"])
        new, problems = ck.find_new_exams(d, loaded={"2025_10_hs1"})
        self.assertEqual(new, ["2026_03_hs1"])
        self.assertEqual(problems, [])

    def test_extra_file_of_loaded_exam_ignored(self):
        d = self.make(["2021_11_hs3_problem.pdf", "2021_11_hs3_solution.pdf", "2021_11_hs3_problem_odd.pdf"])
        new, problems = ck.find_new_exams(d, loaded={"2021_11_hs3"})
        self.assertEqual((new, problems), ([], []))

    def test_bad_name(self):
        d = self.make(["2026-03-hs1_problem.pdf"])
        new, problems = ck.find_new_exams(d, loaded=set())
        self.assertEqual(new, [])
        self.assertTrue(any("이름" in p for p in problems))


class Numbers(unittest.TestCase):
    def test_thirty_ok(self):
        self.assertEqual(ck.check_numbers([{"number": i} for i in range(1, 31)]), [])

    def test_missing_and_duplicate(self):
        nums = [{"number": i} for i in range(1, 30)] + [{"number": "5"}]
        problems = ck.check_numbers(nums)
        self.assertTrue(any("30" in p for p in problems))     # 빠진 번호
        self.assertTrue(any("5" in p and "중복" in p for p in problems))


class Stale(unittest.TestCase):
    def test_stale_found(self):
        rows = [{"number": 1, "visual_check": "verified"}, {"number": 2, "visual_check": "stale"},
                {"number": 3, "visual_check": "fixed"}, {"number": 4}]
        self.assertEqual(ck.not_verified(rows), [2, 4])


class SplitRows(unittest.TestCase):
    def setUp(self):
        self.old = [row("2025_10_hs1", n) for n in range(1, 31)]
        self.new_rows = [dict(r) for r in self.old] + [row("2026_03_hs1", n) for n in range(1, 31)]

    def test_new_exam_extracted(self):
        add, problems = ck.split_rows(self.old, self.new_rows, ["2026_03_hs1"])
        self.assertEqual(problems, [])
        self.assertEqual(len(add), 30)
        self.assertTrue(all(r["source_ref"].startswith("2026_03_hs1_") for r in add))

    def test_existing_row_changed_is_blocked(self):
        self.new_rows[4] = dict(self.new_rows[4], answer="2")  # 기존 회차 5번 정답이 바뀜
        add, problems = ck.split_rows(self.old, self.new_rows, ["2026_03_hs1"])
        self.assertTrue(any("2025_10_hs1_q05" in p and "answer" in p for p in problems))

    def test_existing_row_missing_is_blocked(self):
        del self.new_rows[0]
        _, problems = ck.split_rows(self.old, self.new_rows, ["2026_03_hs1"])
        self.assertTrue(any("2025_10_hs1_q01" in p for p in problems))

    def test_embedding_difference_ignored(self):
        self.new_rows[0] = dict(self.new_rows[0], embedding="[0.1,0.2000001]")
        _, problems = ck.split_rows(self.old, self.new_rows, ["2026_03_hs1"])
        self.assertEqual(problems, [])

    def test_new_exam_must_have_30(self):
        add, problems = ck.split_rows(self.old, self.new_rows[:-1], ["2026_03_hs1"])
        self.assertTrue(any("29" in p for p in problems))

    def test_unexpected_exam_is_blocked(self):
        extra = self.new_rows + [row("2026_06_hs1", 1)]
        _, problems = ck.split_rows(self.old, extra, ["2026_03_hs1"])
        self.assertTrue(any("2026_06_hs1" in p for p in problems))


class Images(unittest.TestCase):
    def test_image_paths_all_fields(self):
        r = row("2026_03_hs1", 7, figure_path="ebsi/h1/2026_03_hs1/q07_fig1.png",
                figure_paths=["ebsi/h1/2026_03_hs1/q07_fig1.png"])
        r["source_meta"]["solution_figure_paths"] = ["ebsi/h1/2026_03_hs1/s07_fig1.png"]
        self.assertEqual(ck.image_paths(r), ["ebsi/h1/2026_03_hs1/q07.png",
                                             "ebsi/h1/2026_03_hs1/q07_fig1.png",
                                             "ebsi/h1/2026_03_hs1/s07_fig1.png"])

    def test_missing_uploads(self):
        root = Path(tempfile.mkdtemp())
        (root / "ebsi/h1/2026_03_hs1").mkdir(parents=True)
        (root / "ebsi/h1/2026_03_hs1/q01.png").write_bytes(b"png")
        rows = [row("2026_03_hs1", 1), row("2026_03_hs1", 2)]
        self.assertEqual(ck.missing_uploads(rows, root), ["ebsi/h1/2026_03_hs1/q02.png"])

    def test_copy_uploads(self):
        figs = Path(tempfile.mkdtemp())
        (figs / "2026_03_hs1").mkdir()
        (figs / "2026_03_hs1/q01.png").write_bytes(b"png")
        root = Path(tempfile.mkdtemp()) / "up"
        copied, missing = ck.copy_uploads([row("2026_03_hs1", 1), row("2026_03_hs1", 2)], figs, root)
        self.assertEqual(copied, 1)
        self.assertEqual(missing, ["ebsi/h1/2026_03_hs1/q02.png"])
        self.assertTrue((root / "ebsi/h1/2026_03_hs1/q01.png").exists())


class MultiPiece(unittest.TestCase):
    def test_lists_two_piece_items(self):
        rows = [{"number": 1, "item_segments": [{"page": 1}]},
                {"number": 22, "item_segments": [{"page": 7}, {"page": 8}]}]
        self.assertEqual(ck.multi_piece(rows), [(22, [7, 8])])


class Jsonl(unittest.TestCase):
    def test_roundtrip(self):
        p = Path(tempfile.mkdtemp()) / "a.jsonl"
        ck.write_jsonl(p, [{"a": "가"}, {"b": 1}])
        self.assertEqual(ck.read_jsonl(p), [{"a": "가"}, {"b": 1}])
        self.assertIn("가", p.read_text(encoding="utf-8"))


class ItemReport(unittest.TestCase):
    """회차 하나의 중간 파일들을 가짜로 만들어 '막는 문제'와 '참고'가 제대로 갈리는지 본다."""

    def make(self, sol_extra=None, tags=30, latex_extra=None):
        ebsi = Path(tempfile.mkdtemp()) / "data" / "ebsi"
        e = "2026_03_hs1"
        latex = [{"exam": e, "number": n, "needs_review": n == 7} for n in range(1, 31)]
        for n, kw in (latex_extra or {}).items():
            latex[n - 1].update(kw)
        sol = [{"exam": e, "number": n, "answer": "3", "answer_check": "ok", "visual_check": "verified"}
               for n in range(1, 31)]
        for n, kw in (sol_extra or {}).items():
            sol[n - 1].update(kw)
        figs = [{"exam": e, "number": n, "item_segments": [{"page": 1}]} for n in range(1, 31)]
        ck.write_jsonl(ebsi / "latex" / f"{e}.jsonl", latex)
        ck.write_jsonl(ebsi / "solutions" / f"{e}.jsonl", sol)
        ck.write_jsonl(ebsi / "figures" / f"{e}.jsonl", figs)
        ck.write_jsonl(ebsi / "review" / "unit_tags.jsonl",
                       [{"exam": e, "number": n, "unit_id": "U01", "confidence": "high"} for n in range(1, tags + 1)])
        return ck.item_report(e, ebsi)

    def test_all_good(self):
        block, info = self.make()
        self.assertEqual(block, [])
        self.assertTrue(any("needs_review" in x and "7" in x for x in info))

    def test_mismatch_is_info_not_block(self):
        block, info = self.make({25: {"answer_check": "mismatch"}})
        self.assertEqual(block, [])
        self.assertTrue(any("mismatch" in x and "25" in x for x in info))

    def test_stale_blocks(self):
        block, _ = self.make({3: {"visual_check": "stale"}})
        self.assertTrue(any("visual_check" in x and "3" in x for x in block))

    def test_empty_answer_blocks(self):
        block, _ = self.make({30: {"answer": ""}})
        self.assertTrue(any("정답 빈칸" in x for x in block))

    def test_picture_choices_are_reported(self):
        block, info = self.make(latex_extra={5: {"choices": ["", "", "", "", ""]}})
        self.assertEqual(block, [])
        self.assertTrue(any("보기가 그림" in x and "5" in x for x in info))

    def test_text_choices_not_reported(self):
        _, info = self.make(latex_extra={5: {"choices": ["$1$", "$2$", "$3$", "$4$", "$5$"]}})
        self.assertFalse(any("보기가 그림" in x for x in info))

    def test_untagged_blocks(self):
        block, _ = self.make(tags=28)
        self.assertTrue(any("단원 태그 없음" in x and "29" in x for x in block))


if __name__ == "__main__":
    unittest.main()
