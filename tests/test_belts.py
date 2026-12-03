import unittest

from app import belts as B


def row(day="2026-12-03", unit_id="U1", qid="q1", phase="ladder", level="low", correct=True, sid="s1", at="T12:00:00"):
    return {"student_id": sid, "day": day, "unit_id": unit_id, "qid": qid, "phase": phase,
            "level": level, "correct": correct, "answered_at": day + at}


class TestDayBelts(unittest.TestCase):
    def test_day_belts_thresholds_and_retry_excluded(self):
        rows = [
            # 12-01: 2개 + retry 2개 -> 목표 3 미달 -> 띠 없음
            row("2026-12-01", qid="a1", level="high", correct=True),
            row("2026-12-01", qid="a2", level="high", correct=True),
            row("2026-12-01", qid="a3", phase="retry", level="high", correct=True),
            # 12-02: 3개, 중 1개만 정답 -> 노란띠
            row("2026-12-02", qid="b1", level="mid", correct=True),
            row("2026-12-02", qid="b2", level="mid", correct=False),
            row("2026-12-02", qid="b3", level="low", correct=False),
            # 12-03: 3개, 중 2개 정답 -> 파란띠
            row("2026-12-03", qid="c1", level="mid", correct=True),
            row("2026-12-03", qid="c2", level="mid", correct=True),
            row("2026-12-03", qid="c3", level="low", correct=False),
            # 12-04: 3개, 상 2개 정답 -> 검은띠
            row("2026-12-04", qid="d1", level="high", correct=True),
            row("2026-12-04", qid="d2", level="high", correct=True),
            row("2026-12-04", qid="d3", level="low", correct=False),
        ]
        self.assertEqual(B.day_belts(rows), {
            "2026-12-02": "yellow",
            "2026-12-03": "blue",
            "2026-12-04": "black",
        })


class TestUnitBelts(unittest.TestCase):
    def test_unit_belt_progression_and_accuracy(self):
        # 하 5문제 중 3개만 맞힘(60%) -> 띠 없음, (3+2)/(5+2) = 5/7 >= 70% -> 2개 더 맞히기
        rows = [row(qid=f"l{i}", level="low", correct=(i < 3)) for i in range(5)]
        info = B.student_belts(rows)["U1"]
        self.assertIsNone(info["belt"])
        self.assertEqual(info["next"], "🟨 노란띠까지: '하' 문제 2개 더 맞히기")

        # 하 2개 더 맞힘(5/7) -> 노란띠
        rows += [row(qid="l5", level="low", correct=True), row(qid="l6", level="low", correct=True)]
        info = B.student_belts(rows)["U1"]
        self.assertEqual(info["belt"], "yellow")
        self.assertIn("파란띠까지", info["next"])

        # 중 5개 중 4개 맞힘(80%) -> 파란띠, retry는 횟수에 섞이지 않음
        rows += [row(qid=f"m{i}", level="mid", correct=(i < 4)) for i in range(5)]
        rows += [row(qid="m4", phase="retry", level="mid", correct=True)]
        self.assertEqual(B.student_belts(rows)["U1"]["belt"], "blue")

    def test_stuck_blocks_black_belt_until_resolved(self):
        # 상 5문제 맞혔지만 qx 문항을 2번 틀린 채 해결 안 됨 -> 파란띠 머무름 + 0개 더 맞히기 문구 없음
        rows = [row(qid=f"m{i}", level="mid", correct=True) for i in range(5)]
        rows += [row(qid=f"h{i}", level="high", correct=True) for i in range(5)]
        rows += [row(qid="qx", level="low", correct=False, at="T10:00:00"),
                 row(qid="qx", phase="retry", level="low", correct=False, at="T10:05:00")]
        info = B.student_belts(rows)["U1"]
        self.assertEqual(info["belt"], "blue")
        self.assertEqual(info["next"], "⬛ 검은띠까지: 반복 오답 해결하기")

        # 이후 retry에서 qx 맞히면 검은띠 승급
        rows.append(row(qid="qx", phase="retry", level="low", correct=True, at="T10:10:00"))
        info = B.student_belts(rows)["U1"]
        self.assertEqual(info["belt"], "black")
        self.assertIn("단이 올라가요", info["next"])


class TestDanAndMentoring(unittest.TestCase):
    def test_dan_and_labels(self):
        self.assertEqual([B.dan(n) for n in (0, 2, 3, 9, 10, 19, 20, 30)], [1, 1, 2, 2, 3, 3, 4, 4])
        self.assertEqual(B.belt_label(None), "아직 띠 없음")
        self.assertEqual(B.belt_label("yellow"), "🟨 노란띠")
        self.assertEqual(B.belt_label("black", 0), "⬛ 검은띠 1단")
        self.assertEqual(B.belt_label("black", 10), "⬛ 검은띠 3단")

    def test_class_view_and_mentors_for(self):
        students = [{"id": "s1", "name": "김하나"}, {"id": "s2", "name": "이둘"}, {"id": "s3", "name": "박셋"}]
        rows = [row(sid="s1", qid=f"h{i}", level="high", correct=True) for i in range(5)]
        rows += [row(sid="s2", qid=f"h{i}", level="high", correct=True) for i in range(5)]
        rows += [row(sid="s3", qid="q9", level="low", correct=False, at="T10:00:00"),
                 row(sid="s3", qid="q9", phase="retry", level="low", correct=False, at="T10:05:00")]
        # 타 반 학생 기록은 무시되어야 함
        rows += [row(sid="other", qid=f"h{i}", level="high", correct=True) for i in range(5)]

        view = B.class_view(students, rows, optins={"s1"}, taught={"s1": 3})
        self.assertEqual(len(view["U1"]["mentors"]), 2)
        self.assertEqual(view["U1"]["stuck"], [{"id": "s3", "name": "박셋", "n": 1}])

        # s3 입장: 신청한 s1(2단)만 보임
        self.assertEqual(B.mentors_for(view, "U1", exclude="s3"),
                         [{"id": "s1", "name": "김하나", "label": "⬛ 검은띠 2단", "opt_in": True}])
        # s1 본인 입장: 자기 자신은 제외
        self.assertEqual(B.mentors_for(view, "U1", exclude="s1"), [])


if __name__ == "__main__":
    unittest.main()
