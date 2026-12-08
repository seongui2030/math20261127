"""학습 엔진 단위 시험.  실행: python -m unittest tests.test_engine -v   (저장소 루트에서)"""
import random
import unittest

from app.engine import (Pool, Rules, daily_goal_met, grade, next_question, normalize_answer, parse_choice_set, to_latex,
                        public_view, record_answer, start_session, summary)


def mc(qid, unit="U01", diff="low", ans="1"):
    return {"id": qid, "unit_id": unit, "difficulty": diff, "qtype": "multiple_choice", "stem_md": "문제",
            "choices": ["① a", "② b", "③ c", "④ d", "⑤ e"], "answer": ans, "accepted_answers": [],
            "solution_md": "해설", "source_meta": {"secret": 1}}


def make_pool(n_low=12, n_mid=12, n_high=12, unit="U01"):
    qs = []
    for lv, n in (("low", n_low), ("mid", n_mid), ("high", n_high)):
        qs += [mc(f"{unit}-{lv}-{i}", unit, lv) for i in range(n)]
    return Pool(qs)


class GradeTests(unittest.TestCase):
    def test_single_choice(self):
        q = mc("a", ans="3")
        for r in (3, "3", "③", " 3 "):
            self.assertTrue(grade(q, r), r)
        for r in (2, "", None, "1,3", "10", "6", [3, 1]):
            self.assertFalse(grade(q, r), r)

    def test_multi_choice_is_set_comparison(self):
        q = mc("a", ans="1,5")
        for r in ("1,5", "5,1", "①⑤", [5, 1], "1 5", {"⑤", "①"}):
            self.assertTrue(grade(q, r), r)
        for r in ("1", "1,5,2", "5", "15", ""):
            self.assertFalse(grade(q, r), r)

    def test_short_answer_equivalences(self):
        q = {"qtype": "short_answer", "answer": "\\frac{1}{2}", "accepted_answers": []}
        for r in ("1/2", "0.5", "$\\frac{1}{2}$", " 0.50 ", "\\dfrac{1}{2}", "x=1/2", "２/４"):
            self.assertTrue(grade(q, r), r)
        for r in ("1/3", "", "2", "0.51"):
            self.assertFalse(grade(q, r), r)

    def test_short_answer_text_and_symbols(self):
        q = {"qtype": "short_answer", "answer": "㉠", "accepted_answers": ["㉠"]}
        self.assertTrue(grade(q, "ㄱ"))
        self.assertTrue(grade(q, "㉠"))
        self.assertFalse(grade(q, "ㄴ"))
        q2 = {"qtype": "short_answer", "answer": "-3", "accepted_answers": []}
        self.assertTrue(grade(q2, "−3"))          # 유니코드 마이너스
        self.assertTrue(grade(q2, "-3."))
        self.assertFalse(grade(q2, "3"))
        q3 = {"qtype": "short_answer", "answer": "1,000", "accepted_answers": []}
        self.assertTrue(grade(q3, "1000"))
        q4 = {"qtype": "short_answer", "answer": "3, 7", "accepted_answers": []}
        self.assertTrue(grade(q4, "3,7"))
        self.assertFalse(grade(q4, "37"))

    def test_to_latex_conversion(self):
        cases = {
            "2√3": r"2\sqrt{3}", "√(x+1)": r"\sqrt{x+1}", "3/4": r"\frac{3}{4}", "x²": "x^{2}",
            "x^(n+1)": "x^{n+1}", "π/2": r"\frac{\pi}{2}", "∛8": r"\sqrt[3]{8}", "-√2/2": r"-\frac{\sqrt{2}}{2}",
            "(1+√5)/2": r"\frac{1+\sqrt{5}}{2}", "10⁻³": "10^{-3}", r"\frac{1}{2}": r"\frac{1}{2}",
            "sqrt(5)": r"\sqrt{5}", "3√2+1": r"3\sqrt{2}+1",
            "A̅B̅": r"\overline{AB}", "0.1̇": r"0.\dot{1}", "0.1̇2̇": r"0.\dot{1}\dot{2}",
            "∠x=50°": r"\angle x=50^{\circ}", "7℃": r"7^{\circ}\mathrm{C}", "|x-2|": "|x-2|",
            "α+β": r"\alpha +\beta", "△ABC≡△DEF": r"\triangle ABC\equiv \triangle DEF", "lim": r"\lim",
            "∫": r"\int", "Δ": r"\Delta", "3×4÷2": r"3\times 4\div 2",
        }
        for s, want in cases.items():
            self.assertEqual(to_latex(s), want, s)

    def test_short_answer_same_value_different_form(self):
        sa = lambda a: {"qtype": "short_answer", "answer": a, "accepted_answers": []}
        ok = [(r"2\sqrt{3}", "√12"), (r"2\sqrt{3}", "2√3"), (r"\frac{\sqrt{3}}{3}", "1/√3"), (r"\frac{\pi}{2}", "π/2"),
              (r"\frac{1+\sqrt{5}}{2}", "(1+√5)/2"), ("2x+1", "1+2x"), ("x^{2}+2x", "x(x+2)"), ("8", "2³"),
              (r"\sqrt[3]{2}", "∛2"), (r"3\sqrt{2}", "√18"), ("133", " 133 ")]
        bad = [(r"\frac{\pi}{2}", "1.57"), (r"3\sqrt{2}", "4.24"), (r"2\sqrt{3}", "2√2"), ("2x+1", "2x-1"),
               ("133", "134"), (r"\sqrt{2}", "2"), ("5", "x"), ("3", "import os"), ("3", "x.subs(x,3)"),
               ("3", "exit(3)"), ("1", "a.b")]
        ok += [("50", "50°"), ("7", "7℃"), (r"\overline{AB}", "A̅B̅"), ("12", "3×4"), ("50", "50")]
        for a, r in ok:
            self.assertTrue(grade(sa(a), r), (a, r))
        for a, r in bad:
            self.assertFalse(grade(sa(a), r), (a, r))

    def test_division_by_zero_is_safe(self):
        q = {"qtype": "short_answer", "answer": "1/0", "accepted_answers": []}
        self.assertTrue(grade(q, "1/0") is True)       # 같은 글자면 정답, 오류는 나지 않음
        self.assertFalse(grade({"qtype": "short_answer", "answer": "2", "accepted_answers": []}, "1/0"))

    def test_inequality_spellings_and_units(self):
        sa = lambda a: {"qtype": "short_answer", "answer": a, "accepted_answers": []}
        for r in ("x≥-2", "x>=-2", "x \\ge -2"):
            self.assertTrue(grade(sa("x \\geq-2"), r), r)
        self.assertTrue(grade(sa("-3 \\lt x \\leq 4"), "-3<x≤4"))
        self.assertTrue(grade(sa("12cm"), "12"))
        self.assertTrue(grade(sa("5개"), "5"))
        self.assertFalse(grade(sa("12cm"), "13"))
        self.assertTrue(grade(sa("㉠"), "ㄱ"))

    def test_parse_choice_set(self):
        self.assertEqual(parse_choice_set("④"), {4})
        self.assertIsNone(parse_choice_set("7"))
        self.assertIsNone(parse_choice_set(None))


class PublicViewTests(unittest.TestCase):
    def test_no_leak(self):
        v = public_view(mc("a", ans="1,5"))
        self.assertNotIn("answer", v)
        self.assertNotIn("solution_md", v)
        self.assertNotIn("source_meta", v)
        self.assertTrue(v["multi"])
        self.assertFalse(public_view(mc("b", ans="2"))["multi"])


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.rng = random.Random(1)
        self.pool = make_pool()

    def ask(self, s):
        return next_question(s, self.pool, rng=self.rng)

    def answer(self, s, correct):
        q, _ = self.ask(s)
        r = "1" if correct else "2"        # 모든 문항 정답은 1
        return q, record_answer(s, self.pool, r)

    def test_correct_climbs_and_wrong_stays(self):
        s = start_session(self.pool, "U01", "low")
        _, r = self.answer(s, True)
        self.assertEqual((r["level_before"], r["level_after"]), ("low", "mid"))
        _, r = self.answer(s, False)
        self.assertEqual((r["level_before"], r["level_after"]), ("mid", "mid"))
        _, r = self.answer(s, True)
        self.assertEqual(r["level_after"], "high")

    def test_two_wrongs_step_down(self):
        s = start_session(self.pool, "U01", "mid")
        self.answer(s, False)
        _, r = self.answer(s, False)
        self.assertEqual(r["level_after"], "low")

    def test_retry_comes_after_gap_and_clears(self):
        s = start_session(self.pool, "U01", "low")
        q1, _ = self.answer(s, False)
        q2, _ = self.ask(s); self.assertNotEqual(q2["id"], q1["id"]); record_answer(s, self.pool, "1")
        q3, _ = self.ask(s); self.assertNotEqual(q3["id"], q1["id"]); record_answer(s, self.pool, "1")
        q4, phase = self.ask(s)
        self.assertEqual((q4["id"], phase), (q1["id"], "retry"))
        r = record_answer(s, self.pool, "1")
        self.assertTrue(r["correct"])
        self.assertEqual(summary(s)["recovered"], [q1["id"]])
        self.assertTrue(r["done"])                      # 4문제 풀었고 남은 재도전 없음

    def test_stuck_after_max_attempts(self):
        s = start_session(self.pool, "U01", "low", Rules(max_problems=20))
        q1, _ = self.answer(s, False)
        for _ in range(40):
            if s.finished:
                break
            q, phase = self.ask(s)
            record_answer(s, self.pool, "2" if q["id"] == q1["id"] else "1")
        self.assertIn(q1["id"], summary(s)["stuck"])
        self.assertEqual(summary(s)["pending_retry"], [])

    def test_minimum_three_and_cap(self):
        s = start_session(self.pool, "U01", "low")
        for i in range(2):
            self.answer(s, True)
            self.assertFalse(s.finished)
        _, r = self.answer(s, True)
        self.assertTrue(r["done"])                      # 3문제 모두 맞히면 끝
        s2 = start_session(self.pool, "U01", "low")
        n = 0
        while not s2.finished:
            self.answer(s2, False); n += 1
            self.assertLessEqual(n, 8)
        self.assertEqual(len(s2.log), 8)

    def test_no_question_twice_in_session_except_retry(self):
        s = start_session(self.pool, "U01", "low", Rules(max_problems=8))
        ids = []
        while not s.finished:
            q, phase = self.ask(s)
            if phase == "ladder":
                self.assertNotIn(q["id"], ids)
                ids.append(q["id"])
            record_answer(s, self.pool, "1")

    def test_empty_level_is_skipped_and_flagged(self):
        pool = make_pool(n_low=12, n_mid=12, n_high=0)
        s = start_session(pool, "U01", "mid")
        self.assertIn("thin:high", s.flags)
        q, _ = next_question(s, pool, rng=self.rng)
        record_answer(s, pool, "1")                      # 맞혀도 문항 없는 high 로 올라가지 않는다
        self.assertEqual(s.level, "mid")

    def test_start_on_empty_level_moves_to_nearest(self):
        pool = make_pool(n_low=12, n_mid=12, n_high=0)
        s = start_session(pool, "U01", "high")
        self.assertEqual(s.level, "mid")
        self.assertIn("start_moved:high->mid", s.flags)

    def test_small_nonempty_level_can_start_and_match_selected_level(self):
        # M35 확률처럼 하 44·중 8·상 3인 경우: 상을 선택하면 첫 문제가 상으로 출제됨
        pool = make_pool(n_low=44, n_mid=8, n_high=3)
        s = start_session(pool, "U01", "high")
        self.assertEqual(s.level, "high")
        q, _ = next_question(s, pool, rng=self.rng)
        self.assertEqual(q["difficulty"], "high")

    def test_unit_without_data_finishes_immediately(self):
        s = start_session(self.pool, "U99", "low")
        self.assertTrue(s.finished)
        self.assertIn("no_usable_level", s.flags)
        self.assertIsNone(next_question(s, self.pool))

    def test_pending_question_is_stable(self):
        s = start_session(self.pool, "U01", "low")
        q1, _ = self.ask(s)
        q2, _ = self.ask(s)
        self.assertEqual(q1["id"], q2["id"])             # 새로고침해도 같은 문제

    def test_seen_questions_are_avoided_when_possible(self):
        s = start_session(self.pool, "U01", "low")
        seen = {f"U01-low-{i}" for i in range(11)}
        q, _ = next_question(s, self.pool, seen=seen, rng=self.rng)
        self.assertEqual(q["id"], "U01-low-11")

    def test_daily_goal(self):
        self.assertFalse(daily_goal_met(2))
        self.assertTrue(daily_goal_met(3))

    def test_summary_has_no_answers(self):
        s = start_session(self.pool, "U01", "low")
        self.answer(s, True)
        text = str(summary(s))
        self.assertNotIn("해설", text)


class ThinUnitTests(unittest.TestCase):
    """난이도별로 10개가 안 돼도 단원 전체가 10개 이상이면 풀 수 있다 (얇은 단원)."""

    def test_usable_levels(self):
        self.assertEqual(make_pool(12, 3, 0).usable_levels("U01"), ["low", "mid"])
        self.assertEqual(make_pool(3, 7, 3).usable_levels("U01"), ["low", "mid", "high"])
        self.assertEqual(make_pool(0, 8, 2).usable_levels("U01"), ["mid", "high"])
        self.assertEqual(make_pool(2, 2, 2).usable_levels("U01"), [])                 # 합계 6개면 카드 없음

    def test_hidden_still_count_toward_min_pool(self):
        """오류 신고로 숨긴 문항도 단원 합계(min_pool)에는 센다 -> 신고 몇 건으로 단원 카드가 사라지지 않게 (12-08 M33)."""
        pool = make_pool(6, 4, 1)                                  # 합계 11
        pool.hide("U01-mid-0")
        pool.hide("U01-mid-1")                                     # 숨기지 않은 문항은 9개
        self.assertEqual(pool.usable_levels("U01"), ["low", "mid", "high"])
        self.assertEqual(pool.counts("U01"), {"low": 6, "mid": 2, "high": 1})   # 출제·화면 숫자는 숨긴 것 뺌

    def test_level_with_only_hidden_is_not_usable(self):
        pool = make_pool(9, 0, 1)
        pool.hide("U01-high-0")                                    # 상 난이도는 숨긴 문항뿐
        self.assertEqual(pool.usable_levels("U01"), ["low"])
        for i in range(9):
            pool.hide(f"U01-low-{i}")                              # 모두 숨기면 카드 없음
        self.assertEqual(pool.usable_levels("U01"), [])

    def test_thin_unit_session_runs(self):
        pool = make_pool(0, 8, 2)
        s = start_session(pool, "U01", "low")
        self.assertEqual(s.level, "mid")                                              # 문항 없는 '하' 대신 '중'
        q, _ = next_question(s, pool, rng=random.Random(1))
        record_answer(s, pool, "1")
        self.assertEqual(s.level, "high")                                             # 맞히면 '상'으로


class HiddenAndSkipTests(unittest.TestCase):
    """오류 신고로 숨긴 문항은 출제에서 빠지고, 신고한 문제는 기록 없이 건너뛸 수 있다."""

    def test_hidden_question_not_picked_and_unhide_restores(self):
        from app.engine import Pool as P
        pool = P([mc("A", diff="low"), mc("B", diff="low")])
        pool.hide("A")
        self.assertEqual([x["id"] for x in pool.cell("U01", "low")], ["B"])
        self.assertEqual(pool.counts("U01")["low"], 1)
        self.assertEqual(pool.active_ids(), {"B"})
        self.assertIn("A", pool.by_id)                                  # 원본은 남김(관리자 화면·다시 공개용)
        pool.unhide("A")
        self.assertEqual(pool.active_ids(), {"A", "B"})

    def test_pending_and_retry_of_hidden_question_dropped(self):
        pool = make_pool()
        s = start_session(pool, "U01", "low")
        q, _ = next_question(s, pool, rng=random.Random(1))
        pool.hide(q["id"])
        q2, _ = next_question(s, pool, rng=random.Random(1))
        self.assertNotEqual(q2["id"], q["id"])
        record_answer(s, pool, "5")                                     # 틀림 -> 재도전 대기열
        self.assertTrue(any(r["qid"] == q2["id"] for r in s.retry))
        pool.hide(q2["id"])
        for _ in range(20):
            got = next_question(s, pool, rng=random.Random(2))
            if got is None:
                break
            self.assertNotEqual(got[0]["id"], q2["id"])
            record_answer(s, pool, "1")
        self.assertFalse(any(r["qid"] == q2["id"] for r in s.retry))

    def test_skip_question_moves_on_without_record(self):
        from app.engine import skip_question
        pool = make_pool()
        s = start_session(pool, "U01", "low")
        q, _ = next_question(s, pool, rng=random.Random(3))
        self.assertEqual(skip_question(s, pool), q["id"])
        self.assertEqual(s.log, [])
        self.assertIsNone(s.pending)
        q2, _ = next_question(s, pool, rng=random.Random(3))
        self.assertNotEqual(q2["id"], q["id"])
        self.assertIsNone(skip_question(start_session(pool, "U01", "low"), pool))   # 풀던 문제가 없으면 아무 일 없음


if __name__ == "__main__":
    unittest.main()
