import json
import os
import tempfile
import unittest
from pathlib import Path

from app.data_source import load_local, load_units
from app.engine import Pool
from app.tutor import (Tutor, break_bogi, format_question_md, format_result_md, format_summary_md)


def make_rows():
    rows = []
    for lv in ("low", "mid", "high"):
        for i in range(12):
            rows.append({"source": "t", "source_ref": f"{lv}{i}", "unit_id": "U01", "difficulty": lv,
                         "qtype": "multiple_choice", "stem_md": f"문제 {lv}{i}",
                         "choices": ["① 1", "② 2", "③ 3", "④ 4", "⑤ 5"], "answer": "2",
                         "solution_md": "해설", "status": "draft", "rights_status": "unreviewed",
                         "source_meta": {"answer_display_md": "②"}})
    return rows


class TestTutor(unittest.TestCase):
    def setUp(self):
        self.t = Tutor(Pool(make_rows()), [{"id": "U01", "name": "다항식의 연산", "level": "high"},
                                          {"id": "U99", "name": "빈 단원", "level": "high"}])

    def test_unit_choices_skip_empty(self):
        ch = self.t.unit_choices()
        self.assertEqual([v for _, v in ch], ["U01"])

    def test_full_flow_no_answer_leak(self):
        st = self.t.start("U01", "하", seed=1)
        n = 0
        while True:
            info = self.t.current(st)
            if info is None:
                break
            self.assertNotIn("answer", info["view"])
            self.assertNotIn("해설", format_question_md(info))
            res = self.t.submit(st, "②")
            self.assertIn("정답", format_result_md(res))
            n += 1
            self.assertLessEqual(n, 8)
        self.assertEqual(n, 3)  # 다 맞히면 3문제에서 끝
        self.assertIn("3개", format_summary_md(self.t.finish_summary(st)))

    def test_wrong_then_retry(self):
        st = self.t.start("U01", "중", seed=2)
        self.t.current(st); self.t.submit(st, "①")
        phases = []
        for _ in range(7):
            info = self.t.current(st)
            if info is None:
                break
            phases.append(info["phase"]); self.t.submit(st, "①")
        self.assertIn("retry", phases)

    def test_log_saved_once(self):
        import app.tutor as mod
        with tempfile.TemporaryDirectory() as d:
            old = mod.LOG_DIR; mod.LOG_DIR = Path(d)
            try:
                st = self.t.start("U01", "하", seed=3)
                while self.t.current(st):
                    self.t.submit(st, "②")
                p = self.t.save_log(st); self.assertIsNotNone(p)
                self.assertIsNone(self.t.save_log(st))
                line = json.loads(p.read_text(encoding="utf-8").splitlines()[0])
                self.assertNotIn("answer", json.dumps(line, ensure_ascii=False).replace("answered", ""))
            finally:
                mod.LOG_DIR = old

    def test_answer_log_each_submit(self):
        import app.tutor as mod
        with tempfile.TemporaryDirectory() as d:
            old = mod.LOG_DIR; mod.LOG_DIR = Path(d)
            try:
                st = self.t.start("U01", "하", seed=4)
                self.t.current(st); res = self.t.submit(st, "①"); self.t.log_answer(st, res, who="민수")
                self.t.current(st); res = self.t.submit(st, "②"); self.t.log_answer(st, res, who="민수")
                f = next(Path(d).glob("*.answers.jsonl"))
                lines = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()]
                self.assertEqual(len(lines), 2)
                self.assertEqual(lines[0]["who"], "민수"); self.assertFalse(lines[0]["correct"])
                self.assertTrue(lines[1]["correct"]); self.assertEqual(lines[0]["sid"], lines[1]["sid"])
                self.assertNotIn("answer", lines[0])
            finally:
                mod.LOG_DIR = old

    def test_loader_modes_and_units(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "q.jsonl"
            rows = make_rows()
            rows[0]["status"] = "published"; rows[0]["rights_status"] = "cleared"
            p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
            self.assertEqual(len(load_local(p, "teacher")), 36)
            self.assertEqual(len(load_local(p, "student")), 1)
        self.assertTrue(any(u["id"] == "M01" for u in load_units()))


class BogiBreakTest(unittest.TestCase):
    """보기 'ㄱ. ㄴ. ㄷ.' 가 한 줄로 붙은 지문을 화면에서 항목마다 줄 바꿈 (2026-12-08 신고)"""

    def test_items_on_own_lines(self):
        s = r"모두 고른 것은? 보기 ㄱ. $x^{2}=4$ ㄴ. $6(x+3)^{2}=0$ ㄷ. $2 x^{2}+4 x+2=0$ ㄹ. $x^{2}-x+\frac{1}{4}=0$"
        out = break_bogi(s)
        self.assertEqual(out.split("  \n"), ["모두 고른 것은? 보기", r"ㄱ. $x^{2}=4$", r"ㄴ. $6(x+3)^{2}=0$",
                                            r"ㄷ. $2 x^{2}+4 x+2=0$", r"ㄹ. $x^{2}-x+\frac{1}{4}=0$"])

    def test_box_header_and_old_jamo(self):
        out = break_bogi("몇 개인가?\n\n|보기| ㄱ. $a$ ᄂ. $b$ ㄷ. $c$")
        self.assertEqual(out, "몇 개인가?\n\n보기  \nㄱ. $a$  \nᄂ. $b$  \nㄷ. $c$")

    def test_untouched_without_first_item(self):
        for s in ("① ㄱ, ㄴ", "정답은 ㄴ, ㄷ 이다.", r"$ㄱ. x ㄴ. y$", ""):
            self.assertEqual(break_bogi(s), s)

    def test_question_md_uses_it(self):
        info = {"stem": "옳은 것은? ㄱ. 가 ㄴ. 나", "is_mc": True, "choices": ["① ㄱ", "② ㄴ"], "multi": False}
        md = format_question_md(info)
        self.assertIn("  \nㄱ. 가", md)
        self.assertIn("  \nㄴ. 나", md)
        self.assertIn("① ㄱ", md)


if __name__ == "__main__":
    unittest.main()
