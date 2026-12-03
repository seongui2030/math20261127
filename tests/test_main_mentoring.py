import unittest

from app import main as m
from app.engine import Pool, Rules
from app.tutor import Tutor


class FakeStore:
    def __init__(self):
        self.ready = True
        self.class_on = True
        self.optins = {"s1", "s2"}
        self.taught = {"s1": 0, "s2": 3}
        self.logged = []
        self.log_ok = True
        self.students_calls = 0

    def classes_for(self, u):
        return [{"id": "1-3"}]

    def mentoring_ready(self):
        return self.ready

    def class_mentoring_on(self, cid):
        return self.class_on

    def students_of(self, ids):
        self.students_calls += 1
        return [{"id": "s1", "name": "김민수"}, {"id": "s2", "name": "김민수"}, {"id": "s3", "name": "이학생"}]

    def answers_of_many(self, ids, since):
        return [
            {"student_id": sid, "day": "2026-12-03", "unit_id": "U01", "qid": f"h{i}",
             "phase": "ladder", "level": "high", "correct": True, "answered_at": f"2026-12-03T12:0{i}"}
            for sid in ("s1", "s2") for i in range(5)
        ]

    def mentor_optins(self, uids):
        return {u for u in uids if u in self.optins}

    def taught_counts(self, uids):
        return {u: self.taught.get(u, 0) for u in uids}

    def log_answer(self, *a, **k):
        return True

    def log_mentoring(self, mid, uid, unit_id, qid):
        if not self.log_ok:
            return False
        self.logged.append((mid, uid, unit_id, qid))
        return True


def make_rows():
    return [
        {"source": "t", "source_ref": f"q{i}", "unit_id": "U01", "difficulty": "low",
         "qtype": "multiple_choice", "stem_md": f"문제 {i}",
         "choices": ["① 1", "② 2", "③ 3", "④ 4", "⑤ 5"], "answer": "2",
         "solution_md": "해설", "status": "published", "rights_status": "ok"}
        for i in range(4)
    ]


class TestMainMentoring(unittest.TestCase):
    def setUp(self):
        self.old_store = m.STORE
        self.old_tutors = dict(m.TUTORS)
        self.store = FakeStore()
        m.STORE = self.store
        m.clear_mentor_cache()

    def tearDown(self):
        m.STORE = self.old_store
        m.TUTORS.clear()
        m.TUTORS.update(self.old_tutors)
        m.clear_mentor_cache()

    def test_mentor_offer_roles_settings_and_duplicate_names(self):
        # 교사·관리자 시험 풀이에는 멘토 안내가 나오지 않음
        self.assertEqual(m.mentor_offer({"uid": "t1", "email": "t@x", "role": "teacher"}, "U01", "q1"), {})

        # 신청한 동명이인 멘토 2명이 모두 선택지에 포함되며 본인(s3)은 제외됨
        c = {"uid": "s3", "email": "s3@x", "role": "student"}
        out = m.mentor_offer(c, "U01", "q9")
        self.assertEqual(out[m.mentor_pick]["choices"], [
            ("김민수 (⬛ 검은띠 1단)", "s1"),
            ("김민수 (⬛ 검은띠 2단)", "s2"),
        ])
        self.assertTrue(out[m.mentor_btn]["visible"])

        # 본인(s1)은 자기 자신을 멘토로 볼 수 없고 s2만 보임
        out_s1 = m.mentor_offer({"uid": "s1", "email": "s1@x", "role": "student"}, "U01", "q9")
        self.assertEqual(out_s1[m.mentor_pick]["choices"], [("김민수 (⬛ 검은띠 2단)", "s2")])

        # 학급 멘토 연결이 꺼지면 일반 안내만 표시
        m.clear_mentor_cache()
        self.store.class_on = False
        out_off = m.mentor_offer({"uid": "s3", "email": "s3@x", "role": "student"}, "U01", "q9")
        self.assertFalse(out_off[m.mentor_pick]["visible"])
        self.assertIn("선생님이나 친구에게", out_off[m.mentor_md])

    def test_class_mentor_cache_and_invalidation(self):
        c = {"uid": "s3", "email": "s3@x", "role": "student"}
        m.class_mentor_view(c)
        m.class_mentor_view(c)
        self.assertEqual(self.store.students_calls, 1)
        m.clear_mentor_cache("1-3")
        m.class_mentor_view(c)
        self.assertEqual(self.store.students_calls, 2)

    def test_on_mentor_validation_success_and_failure(self):
        c = {"uid": "s3", "email": "s3@x", "role": "student"}
        m.mentor_offer(c, "U01", "q9")

        warn = m.on_mentor(None, c)
        self.assertIn("먼저 골라", warn[m.msg])
        self.assertEqual(self.store.logged, [])

        self.store.log_ok = False
        fail = m.on_mentor("s2", c)
        self.assertTrue(fail[m.mentor_pick]["visible"])
        self.assertIn("기록하지 못했어요", fail[m.mentor_md])

        self.store.log_ok = True
        ok = m.on_mentor("s2", c)
        self.assertEqual(self.store.logged, [("s2", "s3", "U01", "q9")])
        self.assertFalse(ok[m.mentor_pick]["visible"])
        self.assertFalse(ok[m.mentor_btn]["visible"])
        self.assertIn("김민수", ok[m.mentor_md])

    def test_on_submit_triggers_mentor_offer_on_stuck(self):
        rules = Rules(min_problems=3, max_problems=8, min_pool=1, retry_gap=0, max_retry_attempts=2)
        tutor = Tutor(Pool(make_rows()), [{"id": "U01", "name": "다항식의 연산", "level": "high"}], rules=rules)
        m.TUTORS["student"] = tutor
        m.TUTORS["teacher"] = tutor

        c = {"uid": "s3", "email": "s3@x", "role": "student", "name": "이학생", "st": tutor.start("U01", "하", seed=1)}
        # 첫 오답 -> retry 1차 오답 -> retry 2차 오답(stuck 확정)
        for step in range(3):
            tutor.current(c["st"])
            out = m.on_submit("①", [], "", c)
            if step < 2:
                self.assertNotIn(m.mentor_col, out)
        self.assertIn(m.mentor_col, out)
        self.assertTrue(out[m.mentor_col]["visible"])
        self.assertEqual(len(out[m.mentor_pick]["choices"]), 2)


if __name__ == "__main__":
    unittest.main()
