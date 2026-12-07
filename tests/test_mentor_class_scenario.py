"""반별 협동학습 시나리오: 멘토 자격 조건과 멘티의 멘토 지목 (가상 학생·기록, 실제 DB 미사용).

두 반(1-3, 1-4) · 집합 단원(U09)
  1-3 김멘토   상 6문제 중 5개 정답(83%), 멘토 신청     -> 멘토 자격 있음
  1-3 박다섯미만 상 4문제 모두 정답                     -> 문제 수 부족(5개 미만)
  1-3 최정답률  상 7문제 중 4개 정답(57%)              -> 정답률 부족(70% 미만)
  1-3 정반복오답 상 6/6, 같은 단원 반복 오답 남음         -> 검은띠 아님
  1-3 한미신청  상 5/5, 멘토 신청 안 함                 -> 교사 표에만, 학생 화면엔 없음
  1-3 이멘티    반복 오답이 생긴 학생
  1-4 오다른반  상 5/5, 멘토 신청                       -> 다른 반 멘토
  1-4 윤다른반멘티 반복 오답이 생긴 학생
"""
import unittest

from app import main as m

U = "U09"
DAY = "2026-12-07"


def _rows(sid, level, n, ok):
    return [{"student_id": sid, "day": DAY, "unit_id": U, "qid": f"{sid}-{level}-{i}", "phase": "ladder",
             "level": level, "correct": i < ok, "answered_at": f"{DAY}T10:{i:02d}"} for i in range(n)]


STUDENTS = {
    "1-3": [("s1", "김멘토"), ("s2", "박다섯미만"), ("s3", "최정답률"), ("s4", "정반복오답"), ("s5", "한미신청"), ("s6", "이멘티")],
    "1-4": [("s7", "오다른반"), ("s8", "윤다른반멘티")],
}
ROWS = (_rows("s1", "high", 6, 5) + _rows("s2", "high", 4, 4) + _rows("s3", "high", 7, 4) + _rows("s4", "high", 6, 6)
        + [{"student_id": "s4", "day": DAY, "unit_id": U, "qid": "s4-mid-x", "phase": ph, "level": "mid", "correct": False,
            "answered_at": f"{DAY}T11:0{k}"} for k, ph in enumerate(("ladder", "retry"))]   # 같은 문항 2번 오답
        + _rows("s5", "high", 5, 5) + _rows("s7", "high", 5, 5))


class FakeStore:
    def __init__(self):
        self.ready, self.on, self.optins, self.logged = True, {"1-3": True, "1-4": True}, {"s1", "s7"}, []

    def classes_for(self, u):
        sid = u["email"].split("@")[0]
        return [{"id": cid} for cid, ss in STUDENTS.items() if any(s == sid for s, _ in ss)]

    def mentoring_ready(self):
        return self.ready

    def class_mentoring_on(self, cid):
        return self.on[cid]

    def students_of(self, cids):
        return [{"id": s, "name": n} for c in cids for s, n in STUDENTS[c]]

    def answers_of_many(self, ids, since):
        return [r for r in ROWS if r["student_id"] in ids]

    def mentor_optins(self, ids):
        return {i for i in ids if i in self.optins}

    def taught_counts(self, ids):
        out = {}
        for mid, *_ in self.logged:
            if mid in ids:
                out[mid] = out.get(mid, 0) + 1
        return out

    def log_mentoring(self, mid, uid, unit, qid):
        self.logged.append((mid, uid, unit, qid))
        return True


def stu(sid):
    return {"uid": sid, "email": sid + "@x", "role": "student"}


class MentorScenarioBase(unittest.TestCase):
    def setUp(self):
        self.old_store, self.old_active = m.STORE, m.active_qids
        self.store = FakeStore()
        m.STORE = self.store
        m.active_qids = lambda: None                            # 가상 문항이라 출제 중 문항 거르기는 끔
        m.clear_mentor_cache()

    def tearDown(self):
        m.STORE, m.active_qids = self.old_store, self.old_active
        m.clear_mentor_cache()

    def offered(self, sid, unit=U):
        out = m.mentor_offer(stu(sid), unit, "q-stuck")
        return [v for _, v in (out.get(m.mentor_pick, {}).get("choices") or [])]

    def refresh(self):
        m.clear_mentor_cache()


class TestMentorEligibility(MentorScenarioBase):
    """멘토 자격: 그 단원 상 5문제 이상·정답률 70% 이상·반복 오답 없음 + 본인 신청 + 같은 반·학급 연결 켜짐."""

    def setUp(self):
        super().setUp()
        self.mentors = {x["id"]: x for x in m.class_mentor_view(stu("s6")).get(U, {}).get("mentors", [])}

    def test_black_belt_is_candidate(self):
        self.assertIn("s1", self.mentors)

    def test_fewer_than_five_high_problems_excluded(self):
        self.assertNotIn("s2", self.mentors)

    def test_accuracy_below_70_percent_excluded(self):
        self.assertNotIn("s3", self.mentors)

    def test_unresolved_repeat_wrong_in_unit_excluded(self):
        self.assertNotIn("s4", self.mentors)

    def test_black_belt_without_optin_not_shown_to_mentee(self):
        self.assertIn("s5", self.mentors)                       # 교사 표에는 검은띠로 보임
        self.assertFalse(self.mentors["s5"]["opt_in"])
        self.assertNotIn("s5", self.offered("s6"))              # 학생 화면에는 안 보임
        self.store.optins.add("s5")
        self.refresh()
        self.assertEqual(sorted(self.offered("s6")), ["s1", "s5"])   # 신청을 켜면 나타남

    def test_other_class_not_in_class_table(self):
        self.assertNotIn("s7", self.mentors)

    def test_repeat_wrong_on_retired_question_does_not_block(self):
        live = {r["qid"] for r in ROWS} - {"s4-mid-x"}          # s4 의 반복 오답 문항이 출제에서 빠짐
        m.active_qids = lambda: live
        self.refresh()
        view = m.class_mentor_view(stu("s6")).get(U, {})
        self.assertIn("s4", {x["id"] for x in view.get("mentors", [])})
        self.assertNotIn("s4", {x["id"] for x in view.get("stuck", [])})

    def test_main_active_qids_is_student_pool(self):
        m.active_qids = self.old_active
        self.assertEqual(m.active_qids(), set(m.TUTORS["student"].pool.by_id))


class TestMentorsByClass(MentorScenarioBase):
    """반별: 멘티에게는 같은 반·같은 단원·신청한 멘토만 보인다."""

    def test_each_class_sees_only_own_mentors(self):
        self.assertEqual(self.offered("s6"), ["s1"])
        self.assertEqual(self.offered("s8"), ["s7"])

    def test_mentor_does_not_see_self(self):
        self.assertNotIn("s1", self.offered("s1"))

    def test_other_unit_shows_general_hint(self):
        self.assertEqual(self.offered("s6", "U10"), [])
        self.assertIn("선생님이나 친구에게", m.mentor_offer(stu("s6"), "U10", "q").get(m.mentor_md, ""))

    def test_teacher_trial_has_no_mentor_offer(self):
        self.assertEqual(m.mentor_offer({"uid": "t1", "email": "t@x", "role": "teacher"}, U, "q"), {})

    def test_class_switch_off_affects_only_that_class(self):
        self.store.on["1-3"] = False
        self.refresh()
        self.assertEqual(self.offered("s6"), [])
        self.assertEqual(self.offered("s8"), ["s7"])

    def test_without_mentoring_tables_falls_back_quietly(self):
        self.store.ready = False
        self.refresh()
        self.assertEqual(self.offered("s6"), [])


class TestMenteeDesignatesMentor(MentorScenarioBase):
    """멘티의 지목: 반복 오답 순간 제시된 같은 반 멘토 중에서만 고를 수 있다."""

    def setUp(self):
        super().setUp()
        self.c = stu("s6")
        m.mentor_offer(self.c, U, "U09-q77")                     # 반복 오답 순간 -> 후보 [s1]

    def test_nothing_picked(self):
        r = m.on_mentor(None, self.c)
        self.assertIn("먼저 골라", r[m.msg])
        self.assertEqual(self.store.logged, [])

    def test_cannot_pick_other_class_unoffered_or_self(self):
        for sid in ("s7", "s5", "s6"):                           # 다른 반 / 신청 안 함 / 자기 자신
            r = m.on_mentor(sid, self.c)
            self.assertIn("먼저 골라", r[m.msg], sid)
        self.assertEqual(self.store.logged, [])

    def test_pick_offered_mentor_records_and_closes(self):
        r = m.on_mentor("s1", self.c)
        self.assertEqual(self.store.logged, [("s1", "s6", U, "U09-q77")])
        self.assertFalse(r[m.mentor_pick]["visible"])
        self.assertFalse(r[m.mentor_btn]["visible"])

    def test_teaching_three_times_raises_dan(self):
        for i in range(3):
            m.mentor_offer(self.c, U, f"U09-q{i}")
            m.on_mentor("s1", self.c)
        self.refresh()
        label = {x["id"]: x["label"] for x in m.class_mentor_view(stu("s6"))[U]["mentors"]}["s1"]
        self.assertEqual(label, "⬛ 검은띠 2단")


if __name__ == "__main__":
    unittest.main()
