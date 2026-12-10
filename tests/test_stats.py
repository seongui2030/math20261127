"""관리자 통계 (2026-12-09): 학년·반·월별 지표, 멘토링 효과 비교(같은 조건 비교 집단), 반 비교, 순열 검정, SVG 그래프, 화면.
통계 함수는 네트워크 없이 시험한다. 화면은 체험 DB(app/demo.DemoDB)로 시험한다."""
import random
import unittest
from datetime import date, timedelta

from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

from app import auth, dashboards, demo, stats
from app.server import Guard
from app.store import Store

CFG = demo.config()


def ans(sid, day, unit="M04", correct=True, phase="ladder"):
    return {"student_id": sid, "day": day, "unit_id": unit, "phase": phase, "correct": correct,
            "answered_at": day + "T10:40:00+09:00"}


STUDENTS = [{"id": "a1", "class_id": "1-1"}, {"id": "a2", "class_id": "1-1"},
            {"id": "b1", "class_id": "1-2"}, {"id": "b2", "class_id": "1-2"}]


class TableTest(unittest.TestCase):
    def test_class_month_metrics(self):
        rows = [ans("a1", "2026-09-01")] * 3 + [ans("a1", "2026-09-02", correct=False)] + \
               [ans("b1", "2026-09-01")] + [ans("a2", "2026-10-01")] * 3
        ment = [{"mentor_id": "a2", "mentee_id": "a1", "unit_id": "M04", "day": "2026-09-02"}]
        t = stats.class_month_table(rows, STUDENTS, ment, set())
        r = next(x for x in t if x["class_id"] == "1-1" and x["month"] == "2026-09")
        self.assertEqual((r["students"], r["active"], r["answers"]), (2, 1, 4))
        self.assertAlmostEqual(r["participation"], 0.5)
        self.assertAlmostEqual(r["accuracy"], 0.75)
        sd = stats.school_days_in_month("2026-09", set())
        self.assertAlmostEqual(r["goal_rate"], 1 / (2 * sd))         # a1 의 9/1 하루만 3문제 이상
        self.assertEqual(r["mentoring"], 1)
        r2 = next(x for x in t if x["class_id"] == "1-1" and x["month"] == "2026-10")
        self.assertEqual(r2["mentoring"], 0)

    def test_retry_not_counted_for_goal(self):
        rows = [ans("a1", "2026-09-01")] * 2 + [ans("a1", "2026-09-01", phase="retry")]
        r = next(x for x in stats.class_month_table(rows, STUDENTS, [], set()) if x["class_id"] == "1-1")
        self.assertEqual(r["goal_rate"], 0)

    def test_grade_rows_weight_by_students(self):
        rows = [ans("a1", "2026-09-01")] * 3 + [ans("b1", "2026-09-01", correct=False)]
        g = stats.grade_month_table(stats.class_month_table(rows, STUDENTS, [], set()))
        r = next(x for x in g if x["month"] == "2026-09")
        self.assertEqual((r["grade"], r["students"], r["active"], r["answers"]), (1, 4, 2, 4))
        self.assertAlmostEqual(r["accuracy"], 0.75)

    def test_school_days_skip_weekend_and_exceptions(self):
        self.assertEqual(stats.school_days_in_month("2026-09", set()), 22)
        self.assertEqual(stats.school_days_in_month("2026-09", {"2026-09-24", "2026-09-26"}), 21)

    def test_school_days_only_between_term_start_and_today(self):
        # 진행 중인 달은 오늘까지, 학기 시작 전 날짜는 빼고 센다 (달성률이 부당하게 낮아지지 않게)
        self.assertEqual(stats.school_days_in_month("2026-12", set(), start=date(2026, 9, 1), until=date(2026, 12, 9)), 7)
        self.assertEqual(stats.school_days_in_month("2026-09", set(), start=date(2026, 9, 8)), 17)
        rows = [ans("a1", "2026-12-01")] * 3
        r = next(x for x in stats.class_month_table(rows, STUDENTS, [], set(), until=date(2026, 12, 2))
                 if x["class_id"] == "1-1")
        self.assertAlmostEqual(r["goal_rate"], 1 / (2 * 2))


class TestsTest(unittest.TestCase):
    def test_permutation_detects_clear_difference(self):
        a = [0.5 + 0.01 * i for i in range(20)]
        b = [0.0 + 0.01 * i for i in range(20)]
        self.assertLess(stats.permutation_p(a, b), 0.01)

    def test_permutation_no_difference(self):
        rng = random.Random(1)
        a = [rng.random() for _ in range(30)]
        b = [rng.random() for _ in range(30)]
        self.assertGreater(stats.permutation_p(a, b), 0.05)

    def test_permutation_deterministic_and_small_n(self):
        self.assertEqual(stats.permutation_p([1, 2, 3], [0, 1]), stats.permutation_p([1, 2, 3], [0, 1]))
        self.assertIsNone(stats.permutation_p([1], [0, 1]))

    def test_cohen_d(self):
        self.assertAlmostEqual(stats.cohen_d([1, 2, 3], [1, 2, 3]), 0.0)
        self.assertGreater(stats.cohen_d([3, 4, 5], [1, 2, 3]), 1.5)


def series(sid, start, n, unit, acc_pattern):
    d = date.fromisoformat(start)
    out = []
    for i in range(n):
        out.append(ans(sid, (d + timedelta(days=i)).isoformat(), unit, acc_pattern(i)))
    return out


class EffectTest(unittest.TestCase):
    def test_mentoring_vs_same_situation_comparison(self):
        students = [{"id": f"m{i}", "class_id": "1-1"} for i in range(12)] + \
                   [{"id": f"c{i}", "class_id": "1-3"} for i in range(12)]
        rows, ment = [], []
        for i in range(12):
            # 멘토링 반: 전 6문제 중 2개 정답 -> 9/10 날 2개 틀림 + 멘토링 -> 후 6문제 모두 정답
            rows += series(f"m{i}", "2026-09-01", 6, "M04", lambda k: k < 2)
            rows += [ans(f"m{i}", "2026-09-10", "M04", False)] * 2
            rows += series(f"m{i}", "2026-09-11", 6, "M04", lambda k: True)
            ment.append({"mentor_id": "x", "mentee_id": f"m{i}", "unit_id": "M04", "day": "2026-09-10"})
            # 꺼진 반: 같은 조건(2개 틀림)이지만 멘토링 없음 -> 후 6문제 중 3개 정답
            rows += series(f"c{i}", "2026-09-01", 6, "M04", lambda k: k < 2)
            rows += [ans(f"c{i}", "2026-09-10", "M04", False)] * 2
            rows += series(f"c{i}", "2026-09-11", 6, "M04", lambda k: k % 2 == 0)
        e = stats.mentoring_effect(rows, ment, students, on_classes={"1-1"})
        self.assertEqual((e["mentored"]["n"], e["comparison"]["n"]), (12, 12))
        self.assertAlmostEqual(e["mentored"]["pre"], 2 / 6)
        self.assertAlmostEqual(e["mentored"]["post"], 1.0)
        self.assertAlmostEqual(e["comparison"]["post"], 0.5)
        self.assertAlmostEqual(e["diff"], 0.5)
        self.assertLess(e["p"], 0.01)

    def test_comparison_uses_first_trigger_with_enough_history(self):
        # 꺼진 반 학생의 첫 '2문제 틀린 날'은 앞 기록이 모자람 -> 그다음 조건 맞는 날로 잰다 (학생을 통째로 빼지 않음)
        students = [{"id": "c0", "class_id": "1-3"}]
        rows = [ans("c0", "2026-09-01", "M04", False)] * 2
        rows += series("c0", "2026-09-02", 4, "M04", lambda k: True)
        rows += [ans("c0", "2026-09-10", "M04", False)] * 2
        rows += series("c0", "2026-09-11", 4, "M04", lambda k: True)
        e = stats.mentoring_effect(rows, [], students, on_classes=set())
        self.assertEqual(e["comparison"]["n"], 1)
        self.assertAlmostEqual(e["comparison"]["post"], 1.0)

    def test_class_change(self):
        students = [{"id": f"m{i}", "class_id": "1-1"} for i in range(10)] + \
                   [{"id": f"c{i}", "class_id": "1-3"} for i in range(10)]
        rows = []
        for i in range(10):
            rows += series(f"m{i}", "2026-09-01", 6, "M04", lambda k: k < 3) + series(f"m{i}", "2026-11-02", 6, "M04", lambda k: k < 5)
            rows += series(f"c{i}", "2026-09-01", 6, "M04", lambda k: k < 3) + series(f"c{i}", "2026-11-02", 6, "M04", lambda k: k < 3)
        c = stats.class_change(rows, students, on_classes={"1-1"})
        self.assertEqual((c["first"], c["last"]), ("2026-09", "2026-11"))
        self.assertAlmostEqual(c["on"]["gain"], 2 / 6)
        self.assertAlmostEqual(c["off"]["gain"], 0.0)
        self.assertLess(c["p"], 0.01)

    def test_interpretation_warns_about_causality(self):
        txt = stats.interpret(0.5, 0.001, 12, 12)
        self.assertIn("단정", txt)
        self.assertIn("우연", stats.interpret(0.01, 0.6, 12, 12))
        self.assertIn("적어", stats.interpret(0.3, 0.04, 4, 5))


class ChartTest(unittest.TestCase):
    def test_svg_has_legend_title_tooltips_and_gaps(self):
        svg = stats.line_chart("정답률", ["2026-09", "2026-10"], {"1반": [0.5, 0.6], "3반": [0.4, None]}, percent=True)
        self.assertTrue(svg.startswith("<svg"))
        self.assertIn("1반", svg)
        self.assertIn("<title>1반 · 2026-10 · 60%</title>", svg)
        self.assertIn('role="img"', svg)
        self.assertNotIn("NaN", svg)

    def test_nice_ticks_and_label_spread(self):
        self.assertEqual(stats._nice_top(68), 80)                  # 눈금 0·20·40·60·80 (소수 눈금 없음)
        self.assertEqual(stats._nice_top(3), 4)
        ys = stats._spread([100.0, 101.0, 103.0], 14, 0, 300)
        self.assertTrue(all(b - a >= 14 for a, b in zip(sorted(ys), sorted(ys)[1:])))
        svg = stats.line_chart("t", ["2026-11", "2026-12"], {"1반": [1, 2]}, ongoing="2026-12")
        self.assertIn("12월*", svg)


DB_TABLES = {
    "allowed_users": [
        {"email": "ad@d.invalid", "name": "관리", "role": "admin", "school_year": 2026, "active": True},
        {"email": "t@d.invalid", "name": "담임", "role": "teacher", "school_year": 2026, "grade": 1, "class_no": 1, "active": True},
        {"email": "s@d.invalid", "name": "학생", "role": "student", "school_year": 2026, "grade": 1, "class_no": 1, "student_no": 1, "active": True},
    ],
    "profiles": [{"id": "u-ad", "email": "ad@d.invalid", "name": "관리", "role": "admin"},
                 {"id": "u-t", "email": "t@d.invalid", "name": "담임", "role": "teacher"},
                 {"id": "u-s", "email": "s@d.invalid", "name": "학생", "role": "student"}],
}


class StatsPageTest(unittest.TestCase):
    def setUp(self):
        db = demo.DemoDB(DB_TABLES)
        today = date.today()
        for k in range(4):
            db.tables.setdefault("answer_log", []).append(
                ans("u-s", (today - timedelta(days=k)).isoformat(), correct=k % 2 == 0))
        store = Store(CFG, db)
        routes = [Route(p, f, methods=m) for p, f, m in dashboards.routes(CFG, store=store)]
        routes += [Route(p, f, methods=m) for p, f, m in demo.routes(CFG, db)]
        app = Starlette(routes=routes)
        app.add_middleware(Guard, secret=CFG.secret)
        self.c = TestClient(app)

    def login(self, email):
        self.c.cookies.clear()
        self.c.get("/demo/login?email=" + email, follow_redirects=False)

    def test_admin_sees_charts_tables_and_effect_section(self):
        self.login("ad%40d.invalid")
        r = self.c.get("/admin/stats")
        self.assertEqual(r.status_code, 200)
        for word in ("<svg", "참여율", "정답률", "목표 달성률", "멘토링", "1학년 1반", "표로 보기", "효과"):
            self.assertIn(word, r.text)

    def test_csv(self):
        self.login("ad%40d.invalid")
        r = self.c.get("/admin/stats.csv")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.text.lstrip("﻿").startswith("학년,반,월,"))

    def test_teacher_and_student_forbidden(self):
        for e in ("t%40d.invalid", "s%40d.invalid"):
            self.login(e)
            self.assertEqual(self.c.get("/admin/stats").status_code, 403)

    def test_nav_link_for_admin(self):
        self.login("ad%40d.invalid")
        self.assertIn('href="/admin/stats"', self.c.get("/admin").text)


if __name__ == "__main__":
    unittest.main()
