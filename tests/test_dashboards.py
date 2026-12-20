import asyncio
import unittest
import urllib.parse
from datetime import date

from starlette.applications import Starlette
from starlette.routing import Route

from app import auth, belts, dashboards
from app.engine import Pool
from app.server import Guard
from app.store import Store, StoreError, today_kst

CFG = auth.Config(supabase_url="https://x.supabase.co", auth_key="k", service_key="sb_secret_k",
                  secret="s" * 32, base_url="http://localhost:7860")
TODAY = today_kst().isoformat()


class FakeStore(Store):
    def __init__(self):
        super().__init__(CFG)
        self.notes_added, self.active_set, self.role_set = [], [], []
        self.classes = [{"id": "c1", "school_year": 2026, "grade": 1, "class_no": 3}]
        self.students = [{"id": "s1", "name": "김하나", "email": "a@x", "class_id": "c1", "student_no": 1},
                         {"id": "s2", "name": "이둘", "email": "b@x", "class_id": "c1", "student_no": 2}]
        self.rows = [{"student_id": "s1", "day": TODAY, "unit_id": "U1", "qid": f"Q{i}", "phase": "ladder",
                      "correct": True, "level": "low", "answered_at": TODAY + "T12:00"} for i in range(3)]
        self.ready, self.optins, self.taught, self.class_on = True, set(), {}, True
        self.optin_set, self.class_set = None, None
        self.log_ok = True

    def log_answer(self, uid, session_key, unit_id, qid, phase, level, correct, done):
        if not self.log_ok:
            return False
        latest = max((r.get("answered_at", "") for r in self.rows), default="")
        stamp = TODAY + "T23:59:" + str(len(self.rows) % 60).zfill(2)
        if latest >= stamp:
            stamp = TODAY + "T23:59:" + str((len(self.rows) + 1) % 60).zfill(2)
        self.rows.append({"student_id": uid, "day": TODAY, "unit_id": unit_id, "qid": qid,
                          "phase": phase, "level": level, "correct": correct,
                          "answered_at": stamp})
        return True

    def exceptions(self): return set()
    def calendar_rows(self): return getattr(self, "cal", [])
    def classes_for(self, user): return self.classes if user["role"] == "admin" or user["uid"] == "t1" else []
    def students_of(self, ids): return [s for s in self.students if s["class_id"] in ids]
    def answers_of(self, uid, since): return [r for r in self.rows if r["student_id"] == uid]
    def answers_of_many(self, uids, since): return [r for r in self.rows if r["student_id"] in uids]
    def answers_all(self, since): return list(self.rows)
    def followups_due(self, ids, d): return []
    def notes_of(self, sid, limit=20): return []
    def add_note(self, sid, tid, reason, note, fu): self.notes_added.append((sid, tid, reason, note, fu)); return True
    def roster(self):
        return [{"email": "t@x", "name": "홍", "role": "teacher", "active": True, "grade": 1, "class_no": 3},
                {"email": "seongui2030@gmail.com", "name": "admin", "role": "admin", "active": True},
                {"email": "a@x", "name": "김하나", "role": "student", "active": True, "grade": 1, "class_no": 3, "student_no": 1}]
    def set_active(self, email, active): self.active_set.append((email, active)); return True
    def set_role(self, email, role): self.role_set.append((email, role)); return True
    # 멘토 (db/007)
    def mentoring_ready(self): return self.ready
    def mentor_optins(self, uids): return {u for u in uids if u in self.optins}
    def taught_counts(self, uids): return {u: n for u, n in self.taught.items() if u in uids}
    def learned_count(self, uid): return 0
    def class_mentoring_on(self, cid): return self.class_on
    def set_mentor_optin(self, uid, on): self.optin_set = (uid, on); return True
    def set_class_mentoring(self, cid, on, by): self.class_set = (cid, on, by); return True
    def reports_ready(self): return False                     # 오류 신고 표(db/008) 없음 (실제 네트워크 호출 방지)


def cookie_for(uid, role, email="x@x"):
    tok = auth.sign({"uid": uid, "email": email, "name": "테스트", "role": role}, CFG.secret, 600)
    return {auth.SESSION_COOKIE: tok}


def make_app(store, on_mentor_change=None, question_pool=None):
    app = Starlette(routes=[Route(p, fn, methods=m) for p, fn, m in
                            dashboards.routes(CFG, store, on_mentor_change, question_pool)])
    return Guard(app, secret=CFG.secret)


async def call(app, path, method="GET", cookies=None, form=None, query="", origin=None):
    body = urllib.parse.urlencode(form or {}).encode()
    headers = [(b"host", b"localhost:7860")]
    if cookies:
        headers.append((b"cookie", "; ".join(f"{k}={v}" for k, v in cookies.items()).encode()))
    if origin:
        headers.append((b"origin", origin.encode()))
    if method == "POST":
        headers.append((b"content-type", b"application/x-www-form-urlencoded"))
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http",
             "path": path, "raw_path": path.encode(), "query_string": query.encode(), "headers": headers,
             "server": ("localhost", 7860), "client": ("c", 1), "root_path": ""}
    out = {"status": None, "headers": [], "body": b""}
    sent = False

    async def receive():
        nonlocal sent
        if sent:
            return {"type": "http.disconnect"}
        sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(m):
        if m["type"] == "http.response.start":
            out["status"], out["headers"] = m["status"], m["headers"]
        elif m["type"] == "http.response.body":
            out["body"] += m.get("body", b"")
    await app(scope, receive, send)
    out["text"] = out["body"].decode("utf-8", "replace")
    out["loc"] = next((v.decode() for k, v in out["headers"] if k == b"location"), None)
    return out


def run(c):
    return asyncio.run(c)


class TestDashboards(unittest.TestCase):
    def setUp(self):
        self.store = FakeStore()
        self.app = make_app(self.store)
        self.stu = cookie_for("s1", "student")
        self.tea = cookie_for("t1", "teacher")
        self.adm = cookie_for("a1", "admin", "seongui2030@gmail.com")

    def stuck_pool(self):
        return Pool([{"id": "QSTUCK", "unit_id": "U1", "difficulty": "low", "qtype": "short_answer",
                      "stem_md": "비밀이 아닌 문제 본문", "answer": "123456", "solution_md": "해설 비밀"}])

    def add_stuck_for(self, uid="s1"):
        for i in range(2):
            self.store.rows.append({"student_id": uid, "day": TODAY, "unit_id": "U1", "qid": "QSTUCK",
                                    "phase": "retry" if i else "ladder", "level": "low", "correct": False,
                                    "answered_at": TODAY + f"T12:0{i}:00"})

    def test_login_required(self):
        for p in ("/me", "/me/stuck", "/me/stuck/question", "/teacher", "/admin", "/teacher/student"):
            r = run(call(self.app, p))
            self.assertEqual((r["status"], r["loc"]), (303, "/login"), p)

    def test_student_page_shows_goal_met(self):
        r = run(call(self.app, "/me", cookies=self.stu))
        self.assertEqual(r["status"], 200)
        self.assertIn("<b>3문제</b><span>오늘 푼 문제 (목표 3)</span>", r["text"])
        self.assertIn("목표 달성", r["text"])
        self.assertNotIn("멘토로 나설게요", r["text"])
        self.assertNotIn("이둘", r["text"])

    def test_student_menu_links_to_repeated_wrong_questions(self):
        r = run(call(self.app, "/me", cookies=self.stu))
        self.assertIn('href="/me/stuck"', r["text"])
        self.assertIn("반복 오답", r["text"])

    def test_stuck_list_only_shows_own_questions_and_public_content(self):
        self.add_stuck_for("s1")
        self.add_stuck_for("s2")
        app = make_app(self.store, question_pool=self.stuck_pool())
        r = run(call(app, "/me/stuck", cookies=self.stu))
        self.assertEqual(r["status"], 200)
        self.assertIn("2번 틀림", r["text"])
        self.assertNotIn("비밀이 아닌 문제 본문", r["text"])
        self.assertNotIn("해설 비밀", r["text"])
        self.assertNotIn("123456", r["text"])
        self.assertIn('href="/me/stuck/question?qid=QSTUCK"', r["text"])
        r = run(call(app, "/me/stuck/question", cookies=self.stu, query="qid=QSTUCK"))
        self.assertIn("비밀이 아닌 문제 본문", r["text"])
        self.assertNotIn("해설 비밀", r["text"])
        self.assertNotIn("123456", r["text"])

    def test_stuck_question_requires_own_unresolved_item(self):
        self.add_stuck_for("s2")
        app = make_app(self.store, question_pool=self.stuck_pool())
        r = run(call(app, "/me/stuck/question", cookies=self.stu, query="qid=QSTUCK"))
        self.assertEqual(r["status"], 404)
        self.assertNotIn("비밀이 아닌 문제 본문", r["text"])

    def test_stuck_retry_wrong_stays_listed_and_correct_removes_it(self):
        self.store.rows = [{"student_id": "s1", "day": TODAY, "unit_id": "U1", "qid": f"HIGH{i}",
                            "phase": "ladder", "level": "high", "correct": True,
                            "answered_at": TODAY + f"T11:0{i}:00"} for i in range(5)]
        self.add_stuck_for("s1")
        app = make_app(self.store, question_pool=self.stuck_pool())
        self.assertIsNone(belts.student_belts(self.store.rows)["U1"]["belt"])
        wrong = run(call(app, "/me/stuck/retry", "POST", self.stu,
                         {"qid": "QSTUCK", "response": "0"}))
        self.assertEqual((wrong["status"], wrong["loc"]), (303, "/me/stuck?msg=stuck_wrong&hl=QSTUCK"))
        self.assertEqual(self.store.rows[-1]["phase"], "retry")
        self.assertFalse(self.store.rows[-1]["correct"])
        r = run(call(app, "/me/stuck", cookies=self.stu))
        self.assertIn("QSTUCK", r["text"])
        right = run(call(app, "/me/stuck/retry", "POST", self.stu,
                         {"qid": "QSTUCK", "response": "123456"}))
        self.assertEqual((right["status"], right["loc"]), (303, "/me/stuck?msg=stuck_solved"))
        self.assertEqual(self.store.rows[-1]["phase"], "retry")
        self.assertTrue(self.store.rows[-1]["correct"])
        r = run(call(app, "/me/stuck", cookies=self.stu))
        self.assertNotIn("QSTUCK", r["text"])
        self.assertIn("모두 해결", r["text"])
        self.assertEqual(belts.student_belts(self.store.rows)["U1"]["belt"], "black")

    def test_stuck_retry_rejects_non_student_cross_site_and_failed_write(self):
        self.add_stuck_for("s1")
        app = make_app(self.store, question_pool=self.stuck_pool())
        self.assertEqual(run(call(app, "/me/stuck/retry", "POST", self.tea,
                                  {"qid": "QSTUCK", "response": "123456"}))['status'], 403)
        self.assertEqual(run(call(app, "/me/stuck/retry", "POST", self.stu,
                                  {"qid": "QSTUCK", "response": "123456"},
                                  origin="https://evil.example"))['status'], 403)
        self.store.log_ok = False
        r = run(call(app, "/me/stuck/retry", "POST", self.stu,
                     {"qid": "QSTUCK", "response": "123456"}))
        self.assertEqual((r["status"], r["loc"]), (303, "/me/stuck?msg=stuck_save_bad"))
        r = run(call(app, "/me/stuck", cookies=self.stu))
        self.assertIn("QSTUCK", r["text"])

    def test_stuck_retry_is_unavailable_for_unpublished_question(self):
        self.add_stuck_for("s1")
        app = make_app(self.store, question_pool=Pool([]))
        r = run(call(app, "/me/stuck", cookies=self.stu))
        self.assertNotIn("현재 다시 풀 수 있는 공개 문항이 아니에요", r["text"])   # 출제에서 빠진 문항은 목록에서 제외(A안)
        self.assertIn("출제에서 빠진 문항 1개", r["text"])

    def test_student_cannot_open_teacher_or_admin(self):
        for p in ("/teacher", "/admin"):
            self.assertEqual(run(call(self.app, p, cookies=self.stu))["status"], 403)

    def test_teacher_sees_class_table(self):
        r = run(call(self.app, "/teacher", cookies=self.tea))
        self.assertEqual(r["status"], 200)
        self.assertIn("김하나", r["text"])
        self.assertIn("이둘", r["text"])
        self.assertIn("1/2", r["text"])                  # 오늘 목표 달성 1/2

    def test_pending_student_listed_without_link(self):
        self.store.students.append({"id": "pending:c@x", "name": "아직학생", "email": "c@x", "class_id": "c1",
                                    "student_no": 3, "pending": True})
        r = run(call(self.app, "/teacher", cookies=self.tea))
        self.assertIn("아직학생", r["text"])
        self.assertIn("로그인 전", r["text"])
        self.assertNotIn("id=pending", r["text"])
        r = run(call(self.app, "/teacher/student", cookies=self.tea, query="id=pending:c@x"))
        self.assertEqual(r["status"], 403)

    def test_teacher_without_class_gets_hint(self):
        r = run(call(self.app, "/teacher", cookies=cookie_for("t9", "teacher")))
        self.assertIn("담임 학급이 없어요", r["text"])

    def test_teacher_cannot_open_other_class_student(self):
        r = run(call(self.app, "/teacher/student", cookies=self.tea, query="id=zzz"))
        self.assertEqual(r["status"], 403)

    def test_teacher_student_page_and_note(self):
        r = run(call(self.app, "/teacher/student", cookies=self.tea, query="id=s1"))
        self.assertEqual(r["status"], 200)
        self.assertIn("상담 메모", r["text"])
        r = run(call(self.app, "/teacher/note", "POST", self.tea,
                     {"student_id": "s1", "reason": "미접속", "note": "면담", "follow_up_on": "2026-12-01"}))
        self.assertEqual(r["status"], 303)
        self.assertIn("note_ok", r["loc"])
        self.assertEqual(self.store.notes_added[0][:3], ("s1", "t1", "미접속"))

    def test_note_for_student_outside_class_rejected(self):
        r = run(call(self.app, "/teacher/note", "POST", self.tea, {"student_id": "zzz", "reason": "x"}))
        self.assertEqual(r["status"], 403)
        self.assertEqual(self.store.notes_added, [])

    def test_note_requires_reason_and_same_site(self):
        r = run(call(self.app, "/teacher/note", "POST", self.tea, {"student_id": "s1", "reason": "  "}))
        self.assertIn("note_bad", r["loc"])
        r = run(call(self.app, "/teacher/note", "POST", self.tea, {"student_id": "s1", "reason": "x"},
                     origin="https://evil.example"))
        self.assertEqual(r["status"], 403)

    def test_admin_page_and_actions(self):
        r = run(call(self.app, "/admin", cookies=self.adm))
        self.assertEqual(r["status"], 200)
        self.assertIn("명단 관리", r["text"])
        self.assertIn("t@x", r["text"])
        r = run(call(self.app, "/admin/user", "POST", self.adm, {"email": "t@x", "action": "role_admin"}))
        self.assertEqual(self.store.role_set, [("t@x", "admin")])
        r = run(call(self.app, "/admin/user", "POST", self.adm, {"email": "a@x", "action": "deactivate"}))
        self.assertEqual(self.store.active_set, [("a@x", False)])

    def test_admin_roster_note_matches_login_check(self):
        # 로그인할 때마다 명단(active=true)을 확인하므로(app.auth.login_user) 비활성이면 이미 가입한 사람도 다음 로그인부터 막힌다.
        # 이미 로그인한 화면은 로그인 유지 시간(SESSION_TTL) 동안 그대로다.
        text = run(call(self.app, "/admin", cookies=self.adm))["text"]
        self.assertNotIn("이미 가입한 사람은 로그인 가능", text)
        self.assertIn("다음 로그인부터", text)
        self.assertIn("최대 12시간", text)

    def test_admin_cannot_change_self_or_bad_action(self):
        r = run(call(self.app, "/admin/user", "POST", self.adm, {"email": "seongui2030@gmail.com", "action": "role_student"}))
        self.assertIn("self", r["loc"])
        self.assertEqual(self.store.role_set, [])
        r = run(call(self.app, "/admin/user", "POST", self.adm, {"email": "t@x", "action": "role_root"}))
        self.assertIn("user_bad", r["loc"])

    def test_non_admin_cannot_post_admin_actions(self):
        r = run(call(self.app, "/admin/user", "POST", self.tea, {"email": "a@x", "action": "role_admin"}))
        self.assertEqual(r["status"], 403)
        self.assertEqual(self.store.role_set, [])

    def test_html_escaped(self):
        self.store.students[0]["name"] = "<script>alert(1)</script>"
        r = run(call(self.app, "/teacher", cookies=self.tea))
        self.assertNotIn("<script>alert(1)", r["text"])
        self.assertIn("&lt;script&gt;", r["text"])

    def test_db_failure_shows_friendly_error(self):
        from app.store import StoreError

        def boom(*a, **k):
            raise StoreError("x")
        self.store.answers_of = boom
        r = run(call(self.app, "/me", cookies=self.stu))
        self.assertEqual(r["status"], 503)
        self.assertIn("불러오지 못했어요", r["text"])

    def test_student_page_shows_belts_and_mentor_card(self):
        self.store.rows = [{"student_id": "s1", "day": TODAY, "unit_id": "U1", "qid": f"H{i}", "phase": "ladder",
                            "correct": True, "level": "high", "answered_at": TODAY + "T12:00"} for i in range(5)]
        self.store.taught = {"s1": 3}
        r = run(call(self.app, "/me", cookies=self.stu))
        self.assertEqual(r["status"], 200)
        self.assertIn("belt-black", r["text"])
        self.assertIn("검은띠 2단", r["text"])
        self.assertIn("멘토로 나설게요", r["text"])

        self.store.optins = {"s1"}
        r = run(call(self.app, "/me", cookies=self.stu))
        self.assertIn("신청함", r["text"])
        self.assertIn("멘토 신청 끄기", r["text"])

        self.store.ready = False
        r = run(call(self.app, "/me", cookies=self.stu))
        self.assertEqual(r["status"], 200)
        self.assertNotIn("가르치며 배우기", r["text"])

    def test_me_mentor_toggle_and_security(self):
        changes = []
        app = make_app(self.store, on_mentor_change=changes.append)
        r = run(call(app, "/me/mentor", "POST", form={"on": "1"}))
        self.assertEqual((r["status"], r["loc"]), (303, "/login"))
        r = run(call(app, "/me/mentor", "POST", self.stu, {"on": "1"}, origin="https://evil.example"))
        self.assertEqual(r["status"], 403)
        r = run(call(app, "/me/mentor", "POST", self.stu, {"on": "1"}))
        self.assertEqual(r["status"], 303)
        self.assertIn("mentor_on", r["loc"])
        self.assertEqual(self.store.optin_set, ("s1", True))
        self.assertEqual(changes, [None])
        r = run(call(app, "/me/mentor", "POST", self.stu, {"on": "0"}))
        self.assertIn("mentor_off", r["loc"])
        self.assertEqual(self.store.optin_set, ("s1", False))

        from app.store import StoreError
        def boom(*a, **k):
            raise StoreError("x")
        self.store.set_mentor_optin = boom
        r = run(call(app, "/me/mentor", "POST", self.stu, {"on": "1"}))
        self.assertIn("mentor_bad", r["loc"])

    def test_teacher_shows_belts_and_mentoring_table(self):
        self.store.rows = [{"student_id": "s1", "day": TODAY, "unit_id": "U1", "qid": f"H{i}", "phase": "ladder",
                            "correct": True, "level": "high", "answered_at": TODAY + "T12:00"} for i in range(5)]
        self.store.rows += [{"student_id": "s2", "day": TODAY, "unit_id": "U1", "qid": "Q9", "phase": "ladder",
                             "correct": False, "level": "low", "answered_at": TODAY + "T12:01"},
                            {"student_id": "s2", "day": TODAY, "unit_id": "U1", "qid": "Q9", "phase": "retry",
                             "correct": False, "level": "low", "answered_at": TODAY + "T12:02"}]
        self.store.optins = {"s1"}
        self.store.taught = {"s1": 3}
        r = run(call(self.app, "/teacher", cookies=self.tea))
        self.assertEqual(r["status"], 200)
        self.assertIn("⬛1", r["text"])
        self.assertIn("김하나 ✋ 검은띠 2단", r["text"])
        self.assertIn("이둘(1)", r["text"])
        self.assertIn("켜짐", r["text"])

        self.store.optins = set()
        self.store.class_on = False
        r = run(call(self.app, "/teacher", cookies=self.tea))
        self.assertIn("김하나 검은띠 2단", r["text"])
        self.assertNotIn("✋ 검은띠", r["text"])
        self.assertIn("꺼짐", r["text"])

        self.store.ready = False
        r = run(call(self.app, "/teacher", cookies=self.tea))
        self.assertIn("db/007_mentoring.sql", r["text"])

    def test_teacher_mentoring_toggle_and_security(self):
        changes = []
        app = make_app(self.store, on_mentor_change=changes.append)
        r = run(call(app, "/teacher/mentoring", "POST", form={"class_id": "c1", "on": "0"}))
        self.assertEqual((r["status"], r["loc"]), (303, "/login"))
        self.assertEqual(run(call(app, "/teacher/mentoring", "POST", self.stu, {"class_id": "c1", "on": "0"}))["status"], 403)
        self.assertEqual(run(call(app, "/teacher/mentoring", "POST", self.tea, {"class_id": "c99", "on": "0"}))["status"], 403)
        self.assertEqual(run(call(app, "/teacher/mentoring", "POST", self.tea, {"class_id": "c1", "on": "0"},
                                  origin="https://evil.example"))["status"], 403)
        r = run(call(app, "/teacher/mentoring", "POST", self.tea, {"class_id": "c1", "on": "0"}))
        self.assertEqual(r["status"], 303)
        self.assertIn("class_off", r["loc"])
        self.assertEqual(self.store.class_set, ("c1", False, "t1"))
        self.assertEqual(changes, ["c1"])

    def test_teacher_student_shows_unit_belts(self):
        self.store.rows = [{"student_id": "s1", "day": TODAY, "unit_id": "U01", "qid": f"H{i}", "phase": "ladder",
                            "correct": True, "level": "high", "answered_at": TODAY + "T12:00"} for i in range(5)]
        self.store.taught = {"s1": 3}
        r = run(call(self.app, "/teacher/student", cookies=self.tea, query="id=s1"))
        self.assertEqual(r["status"], 200)
        self.assertIn("멘토로 가르친 횟수 3회", r["text"])
        self.assertIn("검은띠 2단", r["text"])
        self.assertIn("belt-black", r["text"])
        self.assertEqual(r["text"].count("다항식의 연산"), 2)


class TestStuckQuestionMath(unittest.TestCase):
    """반복 오답 다시 풀기 화면: 모든 단원의 LaTeX 가 수식으로 보이고(KaTeX), 글자 크기는 문제 풀기 화면(14px)과 같게."""

    STEM = ("다음은 학생 3명의 점수이다. **옳지 않은** 것은?\n"
            "| 학생 | 점수 |\n| --- | --- |\n| 가 | $\\frac{3}{4}$ |\n"
            "블록 수식: \\[ \\sqrt{2}^{2}=2 \\] 그리고 $a<b$ 이다.\n"
            "<script>alert(1)</script>")
    CHOICES = ["① $\\{1\\} \\in\\{1, 2, \\{1\\}\\}$", "② $\\frac{1}{2}$", "③ $x^{2}$", "④ $\\sqrt{3}$", "⑤ $2 \\le 3$"]

    def setUp(self):
        self.store = FakeStore()
        for i in range(2):
            self.store.rows.append({"student_id": "s1", "day": TODAY, "unit_id": "U09", "qid": "QMATH",
                                    "phase": "retry" if i else "ladder", "level": "low", "correct": False,
                                    "answered_at": TODAY + f"T12:0{i}:00"})
        pool = Pool([{"id": "QMATH", "unit_id": "U09", "difficulty": "low", "qtype": "multiple_choice",
                      "stem_md": self.STEM, "choices": self.CHOICES, "answer": "4", "solution_md": "해설비밀"}])
        self.app = make_app(self.store, question_pool=pool)
        self.stu = cookie_for("s1", "student")
        self.r = run(call(self.app, "/me/stuck/question", cookies=self.stu, query="qid=QMATH"))
        self.t = self.r["text"]

    def test_katex_loaded_with_same_delimiters_as_quiz(self):
        self.assertEqual(self.r["status"], 200)
        self.assertIn("katex.min.css", self.t)
        self.assertIn("katex.min.js", self.t)
        self.assertIn("auto-render.min.js", self.t)
        self.assertIn("renderMathInElement", self.t)
        for left in ("left:'$$'", "left:'$'", "left:'\\\\['", "left:'\\\\('"):   # 문제 풀기 화면(LATEX)과 같은 4가지
            self.assertIn(left, self.t)

    def test_stem_math_kept_and_display_math_normalized(self):
        self.assertIn("$\\frac{3}{4}$", self.t)
        self.assertIn("$$\\sqrt{2}^{2}=2$$", self.t)          # \[ … \] -> $$ … $$ (문제 풀기 화면과 같은 정리)
        self.assertIn("$a&lt;b$", self.t)                      # 수식 속 < 도 안전하게(KaTeX 는 글자로 읽음)

    def test_choices_math_kept(self):
        self.assertIn("$\\{1\\} \\in\\{1, 2, \\{1\\}\\}$", self.t)
        self.assertIn("$\\frac{1}{2}$", self.t)
        self.assertIn('class="q-choice"', self.t)

    def test_markdown_bold_breaks_and_table(self):
        self.assertIn("<b>옳지 않은</b>", self.t)
        self.assertIn("<br>", self.t)
        self.assertIn("<table", self.t)
        self.assertIn("<th>학생</th>", self.t)
        self.assertIn("<td>가</td>", self.t)
        self.assertNotIn("| --- |", self.t)

    def test_html_in_question_is_escaped(self):
        self.assertNotIn("<script>alert(1)</script>", self.t)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", self.t)

    def test_font_size_matches_quiz_screen(self):
        self.assertRegex(self.t, r"\.question-body\{[^}]*font-size:14px")
        self.assertRegex(self.t, r"\.q-choice\{[^}]*font-size:14px")

    def test_answer_and_solution_not_shown_before_submit(self):
        self.assertNotIn("해설비밀", self.t)

    def test_other_pages_do_not_load_katex(self):
        for p in ("/me", "/me/stuck"):                        # 공통 CSS 의 .katex 규칙은 있어도, 프로그램은 불러오지 않아야 함
            t = run(call(self.app, p, cookies=self.stu))["text"]
            self.assertNotIn("katex.min.js", t, p)
            self.assertNotIn("renderMathInElement", t, p)


class MentorStore(FakeStore):
    """두 반: c1(김하나=멘티 s1, 이멘토=멘토 s2), c2(박다른반=멘토 s3). 단원 U1."""

    def __init__(self):
        super().__init__()
        self.classes = [{"id": "c1", "school_year": 2026, "grade": 1, "class_no": 3},
                        {"id": "c2", "school_year": 2026, "grade": 1, "class_no": 4}]
        self.students = [{"id": "s1", "name": "김하나", "email": "a@x", "class_id": "c1", "student_no": 1},
                         {"id": "s2", "name": "이멘토", "email": "b@x", "class_id": "c1", "student_no": 2},
                         {"id": "s3", "name": "박다른반", "email": "c@x", "class_id": "c2", "student_no": 1}]
        self.rows = [{"student_id": sid, "day": TODAY, "unit_id": "U1", "qid": f"{sid}-H{i}", "phase": "ladder",
                      "correct": True, "level": "high", "answered_at": TODAY + f"T10:0{i}:00"}
                     for sid in ("s2", "s3") for i in range(5)]
        self.optins, self.taught = {"s2", "s3"}, {"s2": 3}
        self.logged, self.mentor_log_ok = [], True

    def classes_for(self, user):
        if user["role"] == "student":
            cid = next((s["class_id"] for s in self.students if s["email"] == user.get("email")), None)
            return [c for c in self.classes if c["id"] == cid]
        return super().classes_for(user)

    def log_mentoring(self, mid, uid, unit, qid):
        if not self.mentor_log_ok:
            return False
        self.logged.append((mid, uid, unit, qid))
        return True


class TestStuckColorsAndMentors(unittest.TestCase):
    """반복 오답: 누적 횟수 색 구분 + 방금 또 틀린 문항 강조 + 다시 풀기 화면의 같은 반 멘토(이름 + 배웠어요 버튼)."""

    def setUp(self):
        self.store = MentorStore()
        self.changed = []
        self.pool = Pool([{"id": q, "unit_id": "U1", "difficulty": "low", "qtype": "short_answer",
                           "stem_md": "문제 " + q, "answer": "7", "solution_md": "해설"} for q in ("Q2", "Q3", "Q5", "QX")])
        self.app = make_app(self.store, on_mentor_change=self.changed.append, question_pool=self.pool)
        self.stu = cookie_for("s1", "student", "a@x")
        self.add_wrong("s1", "Q2", 2)

    def add_wrong(self, uid, qid, n):
        for i in range(n):
            self.store.rows.append({"student_id": uid, "day": TODAY, "unit_id": "U1", "qid": qid,
                                    "phase": "retry" if i else "ladder", "level": "low", "correct": False,
                                    "answered_at": TODAY + f"T12:{len(self.store.rows) % 60:02d}:00"})

    def get(self, path, query="", cookies=None):
        return run(call(self.app, path, cookies=cookies or self.stu, query=query))

    def post_mentor(self, mentor, qid="Q2", cookies=None, origin=None):
        return run(call(self.app, "/me/stuck/mentor", "POST", cookies or self.stu, {"qid": qid, "mentor": mentor}, origin=origin))

    # ---- 1. 누적 횟수 색
    def test_wrong_count_color_tiers(self):
        self.assertEqual([dashboards.wrong_class(n) for n in (2, 3, 4, 5, 9)], ["wn-2", "wn-3", "wn-3", "wn-5", "wn-5"])
        self.add_wrong("s1", "Q3", 3)
        self.add_wrong("s1", "Q5", 5)
        t = self.get("/me/stuck")["text"]
        self.assertIn('class="wn wn-2">2번 틀림', t)
        self.assertIn('class="wn wn-3">3번 틀림', t)
        self.assertIn('class="wn wn-5">5번 틀림', t)
        for c in (".wn-2{", ".wn-3{", ".wn-5{"):
            self.assertIn(c, t)
        self.assertNotIn("방금 +1", t)

    # ---- 2. 방금 또 틀린 문항 강조
    def test_failed_retry_highlights_that_item(self):
        self.add_wrong("s1", "Q3", 3)
        r = run(call(self.app, "/me/stuck/retry", "POST", self.stu, {"qid": "Q2", "response": "0"}))
        self.assertEqual(r["loc"], "/me/stuck?msg=stuck_wrong&hl=Q2")
        t = self.get("/me/stuck", "msg=stuck_wrong&hl=Q2")["text"]
        self.assertEqual(t.count("⬆ 방금 +1"), 1)
        self.assertEqual(t.count('<li class="just">'), 1)
        just = t.split('<li class="just">', 1)[1].split("</li>", 1)[0]
        self.assertIn("3번 틀림", just)                       # 2 -> 3
        self.assertIn("qid=Q2", just)

    def test_highlight_ignores_foreign_or_unknown_qid(self):
        self.add_wrong("s2", "QX", 2)                         # 다른 학생의 반복 오답
        for hl in ("QX", "NOPE", "<b>x</b>"):
            t = self.get("/me/stuck", "msg=stuck_wrong&hl=" + urllib.parse.quote(hl))["text"]
            self.assertNotIn("방금 +1", t, hl)
            self.assertNotIn('<li class="just">', t, hl)
            self.assertNotIn("<b>x</b>", t)

    # ---- 3. 다시 풀기 화면의 멘토
    def test_retry_page_shows_same_class_optin_mentor_with_button(self):
        t = self.get("/me/stuck/question", "qid=Q2")["text"]
        self.assertIn("이 단원 멘토", t)
        self.assertIn("이멘토", t)
        self.assertIn("검은띠 2단", t)                         # 가르친 3회 -> 2단
        self.assertNotIn("박다른반", t)                         # 다른 반 제외
        self.assertIn('action="/me/stuck/mentor"', t)
        self.assertIn('value="s2"', t)
        self.assertNotIn('value="s1"', t)                      # 자기 자신 제외
        self.assertIn("이 친구에게 배웠어요", t)
        self.assertNotIn("해설", t)

    def test_mentor_self_is_not_offered(self):
        self.add_wrong("s2", "Q2", 2)
        t = self.get("/me/stuck/question", "qid=Q2", cookie_for("s2", "student", "b@x"))["text"]
        self.assertNotIn('value="s2"', t)
        self.assertIn("선생님이나 친구에게", t)

    def test_no_optin_or_class_off_shows_general_hint(self):
        self.store.optins = {"s3"}
        t = self.get("/me/stuck/question", "qid=Q2")["text"]
        self.assertNotIn("이멘토", t)
        self.assertIn("선생님이나 친구에게", t)
        self.assertNotIn('action="/me/stuck/mentor"', t)
        self.store.optins, self.store.class_on = {"s2", "s3"}, False
        t = self.get("/me/stuck/question", "qid=Q2")["text"]
        self.assertNotIn("이멘토", t)
        self.assertIn("선생님이나 친구에게", t)

    def test_without_mentoring_tables_nothing_shown(self):
        self.store.ready = False
        r = self.get("/me/stuck/question", "qid=Q2")
        self.assertEqual(r["status"], 200)
        self.assertNotIn("멘토", r["text"])
        self.assertNotIn("선생님이나 친구에게", r["text"])

    def test_mentor_lookup_failure_is_quiet(self):
        def boom(*a, **k):
            raise dashboards.StoreError("x")
        self.store.students_of = boom
        r = self.get("/me/stuck/question", "qid=Q2")
        self.assertEqual(r["status"], 200)
        self.assertIn("문제 Q2", r["text"])
        self.assertNotIn("이멘토", r["text"])

    # ---- 4. '이 친구에게 배웠어요' 기록
    def test_pick_offered_mentor_records(self):
        r = self.post_mentor("s2")
        self.assertEqual((r["status"], r["loc"]), (303, "/me/stuck/question?qid=Q2&msg=mentor_logged"))
        self.assertEqual(self.store.logged, [("s2", "s1", "U1", "Q2")])
        self.assertEqual(self.changed, ["c1"])
        t = self.get("/me/stuck/question", "qid=Q2&msg=mentor_logged")["text"]
        self.assertIn("고마워요", t)
        self.assertNotIn('action="/me/stuck/mentor"', t)      # 같은 화면에서 중복 기록 방지

    def test_cannot_pick_other_class_unoffered_self_or_unknown(self):
        self.store.optins = {"s3"}
        for mid in ("s3", "s2", "s1", "zz", ""):              # 다른 반 / 신청 끔 / 자기 자신 / 없는 학생 / 빈 값
            r = self.post_mentor(mid)
            self.assertEqual(r["loc"], "/me/stuck/question?qid=Q2&msg=mentor_pick", mid)
        self.assertEqual(self.store.logged, [])

    def test_mentor_post_security_and_failures(self):
        self.assertEqual(self.post_mentor("s2", origin="https://evil.example")["status"], 403)
        self.assertEqual(self.post_mentor("s2", cookies=cookie_for("t1", "teacher", "t@x"))["status"], 403)
        self.assertEqual(self.post_mentor("s2", qid="Q3")["loc"], "/me/stuck?msg=stuck_bad")   # 내 반복 오답이 아님
        self.assertEqual(run(call(self.app, "/me/stuck/mentor", "POST", None, {"qid": "Q2", "mentor": "s2"}))["loc"], "/login")
        self.store.mentor_log_ok = False
        self.assertEqual(self.post_mentor("s2")["loc"], "/me/stuck/question?qid=Q2&msg=mentor_log_bad")
        self.assertEqual(self.store.logged, [])
        self.assertEqual(self.changed, [])


class TestStuckQuestionHtmlTable(unittest.TestCase):
    """문제 글 속 HTML 표(줄기와 잎 그림 등)를 다시 풀기 화면에서도 표로 (허용한 태그·속성만)."""

    STEM = ("다음은 등교 시간을 줄기와 잎 그림으로 나타낸 것이다.\n물음에 답하시오.\n시간\n\n(0|8은 8분)\n\n"
            '<table>\n<tr><td>줄기</td><td colspan="11">잎</td></tr>\n'
            "<tr><td>0</td><td>8</td><td>8</td><td>9</td><td></td><td></td></tr>\n"
            '<tr><td rowspan="2">1</td><td>$\\frac{1}{2}$</td><td>**5**</td></tr>\n</table>\n'
            "학생 수는?")

    def test_html_table_rendered_as_table(self):
        h = dashboards.md_html(self.STEM)
        self.assertIn("<table>", h)
        self.assertIn('<td colspan="11">잎</td>', h)
        self.assertIn('<td rowspan="2">1</td>', h)
        self.assertIn("<td></td>", h)
        self.assertNotIn("&lt;table", h)
        self.assertNotIn("&lt;td", h)
        self.assertIn('<div class="scroll"><table>', h)
        table = h[h.index("<table>"):h.index("</table>")]
        self.assertNotIn("<br>", table)                           # 표 안 줄바꿈이 빈 줄을 만들지 않게
        self.assertIn("$\\frac{1}{2}$", table)                   # KaTeX 가 그리도록 수식 유지
        self.assertIn("<b>5</b>", table)
        self.assertIn("학생 수는?", h)
        self.assertIn("물음에 답하시오.", h)

    def test_only_whitelisted_tags_and_attrs_survive(self):
        bad = ('<table onclick="x()"><tr><td onclick="alert(1)" colspan="abc">a</td>'
               '<td colspan="2" style="color:red">b<script>alert(2)</script></td>'
               '<td><img src=x onerror=alert(3)></td></tr></table><script>alert(4)</script><b onmouseover=1>c</b>')
        h = dashboards.md_html(bad)
        self.assertIn("<table>", h)
        self.assertIn('<td colspan="2">', h)
        self.assertIn("&lt;script&gt;", h)                       # 위험한 태그는 글자로만
        self.assertIn("&lt;img", h)
        import re
        for name, attrs in re.findall(r"<(/?[a-zA-Z]+)([^>]*)>", h):    # 실제로 살아 있는 태그·속성만 검사
            self.assertIn(name.strip("/").lower(), {"table", "tr", "td", "th", "thead", "tbody", "div", "b", "br"}, name)
            self.assertRegex(attrs, r'^(\s+(colspan|rowspan)="\d{1,2}"|\s+class="scroll")*$', name + attrs)

    def test_unclosed_table_stays_escaped(self):
        h = dashboards.md_html("<table><tr><td>1</td></tr>")
        self.assertNotIn("<table>", h)
        self.assertIn("&lt;table&gt;", h)

    def test_retry_page_shows_table(self):
        store = FakeStore()
        for i in range(2):
            store.rows.append({"student_id": "s1", "day": TODAY, "unit_id": "M32", "qid": "QTAB", "phase": "ladder",
                               "level": "low", "correct": False, "answered_at": TODAY + f"T12:0{i}:00"})
        pool = Pool([{"id": "QTAB", "unit_id": "M32", "difficulty": "low", "qtype": "short_answer",
                      "stem_md": self.STEM, "answer": "9", "solution_md": "해설"}])
        t = run(call(make_app(store, question_pool=pool), "/me/stuck/question", cookies=cookie_for("s1", "student"),
                     query="qid=QTAB"))["text"]
        self.assertIn('<td colspan="11">잎</td>', t)
        self.assertNotIn("&lt;table&gt;", t)


class ReportDashStore(FakeStore):
    """FakeStore + 오류 신고 표(db/008)."""

    def __init__(self):
        super().__init__()
        self.reports, self.flags, self.status_set, self.report_ready, self.add_ok = [], {}, [], True, True

    def reports_ready(self): return self.report_ready
    def reports_count_today(self, uid): return sum(1 for r in self.reports if r["reporter_id"] == uid)
    def reports_for(self, qid): return [r for r in self.reports if r["qid"] == qid]
    def reports_all(self, limit=1000): return list(reversed(self.reports))
    def hidden_qids(self): return {k for k, v in self.flags.items() if v[0]}

    def add_report(self, row):
        if not self.add_ok:
            return False
        if any(r["qid"] == row["qid"] and r["reporter_id"] == row["reporter_id"] for r in self.reports):
            return "dup"
        self.reports.append(dict(row, status="new", created_at=TODAY + "T12:%02d" % len(self.reports), admin_note=""))
        return "ok"

    def set_hidden(self, qid, hidden, reason, by):
        self.flags[qid] = (hidden, reason, by)
        return True

    def set_report_status(self, qid, status, note, by):
        self.status_set.append((qid, status, note, by))
        for r in self.reports:
            if r["qid"] == qid:
                r["status"], r["admin_note"] = status, note
        return True


class TestQuestionReports(unittest.TestCase):
    """반복 오답 다시 풀기의 오류 신고 + 관리자 신고 처리 화면(/admin/reports)."""

    def setUp(self):
        self.store, self.mails = ReportDashStore(), []
        for uid in ("s1", "s2"):
            for i in range(2):
                self.store.rows.append({"student_id": uid, "day": TODAY, "unit_id": "U1", "qid": "QSTUCK",
                                        "phase": "retry" if i else "ladder", "level": "low", "correct": False,
                                        "answered_at": TODAY + f"T12:0{i}:00"})
        self.pool = Pool([{"id": "QSTUCK", "source": "aihub", "source_ref": "S3_중등_1_000001", "unit_id": "U1",
                           "difficulty": "low", "qtype": "short_answer",
                           "stem_md": "문제 본문", "answer": "123456", "solution_md": "해설 비밀"},
                          {"id": "QOTHER", "unit_id": "U1", "difficulty": "low", "qtype": "short_answer",
                           "stem_md": "다른 문제", "answer": "1", "solution_md": "x"}])
        self.app = Guard(Starlette(routes=[Route(p, fn, methods=mm) for p, fn, mm in dashboards.routes(
            CFG, self.store, None, self.pool, report_send=lambda s, b: self.mails.append(s))]), secret=CFG.secret)
        self.s1, self.s2 = cookie_for("s1", "student"), cookie_for("s2", "student")
        self.tea, self.adm = cookie_for("t1", "teacher"), cookie_for("a1", "admin", "seongui2030@gmail.com")

    def post(self, path, form, cookies, origin=None):
        return run(call(self.app, path, "POST", cookies, form, origin=origin))

    def get(self, path, cookies, query=""):
        return run(call(self.app, path, cookies=cookies, query=query))

    def report(self, cookies, qid="QSTUCK", kind="answer", note=""):
        return self.post("/me/stuck/report", {"qid": qid, "kind": kind, "note": note}, cookies)

    # ---- 학생: 다시 풀기 화면 신고
    def test_retry_page_has_report_form(self):
        t = self.get("/me/stuck/question", self.s1, "qid=QSTUCK")["text"]
        self.assertIn('action="/me/stuck/report"', t)
        for k in ("stem", "figure", "answer", "math", "other"):
            self.assertIn('name="kind" value="' + k + '"', t)
        self.store.report_ready = False
        t = self.get("/me/stuck/question", self.s1, "qid=QSTUCK")["text"]
        self.assertNotIn('action="/me/stuck/report"', t)

    def test_report_saved_and_mailed(self):
        r = self.report(self.s1, note="정답이 이상해요")
        self.assertEqual(r["loc"], "/me/stuck/question?qid=QSTUCK&msg=report_ok")
        row = self.store.reports[0]
        self.assertEqual((row["qid"], row["reporter_id"], row["screen"], row["note"]), ("QSTUCK", "s1", "stuck", "정답이 이상해요"))
        self.assertNotIn("123456", str(row["snapshot"]))
        self.assertEqual(len(self.mails), 1)
        self.assertIn("고마워", self.get("/me/stuck/question", self.s1, "qid=QSTUCK&msg=report_ok")["text"])

    def test_report_rules(self):
        self.assertEqual(self.report(self.s1, qid="QOTHER")["loc"], "/me/stuck?msg=stuck_bad")      # 내 반복 오답이 아님
        self.assertEqual(self.report(self.s1, kind="")["loc"], "/me/stuck/question?qid=QSTUCK&msg=report_bad")
        self.assertEqual(self.post("/me/stuck/report", {"qid": "QSTUCK", "kind": "answer"}, self.s1,
                                   origin="https://evil.example")["status"], 403)
        self.assertEqual(self.report(self.tea)["status"], 403)
        self.report(self.s1)
        self.assertEqual(self.report(self.s1)["loc"], "/me/stuck/question?qid=QSTUCK&msg=report_dup")
        self.store.add_ok = False
        self.assertEqual(self.report(self.s2)["loc"], "/me/stuck/question?qid=QSTUCK&msg=report_fail")

    def test_two_students_hide_and_it_leaves_stuck_list(self):
        self.report(self.s1)
        r = self.report(self.s2)
        self.assertEqual(r["loc"], "/me/stuck?msg=report_hidden")
        self.assertNotIn("QSTUCK", self.pool.active_ids())
        self.assertEqual(self.store.flags["QSTUCK"], (True, "auto", "s2"))
        t = self.get("/me/stuck", self.s1)["text"]
        self.assertNotIn("qid=QSTUCK", t)
        self.assertEqual(self.get("/me/stuck/question", self.s1, "qid=QSTUCK")["status"], 404)

    # ---- 관리자
    def test_admin_list_and_detail(self):
        self.report(self.s1, note="<b>정답</b> 이상")
        self.report(self.s2, kind="figure")
        t = self.get("/admin/reports", self.adm)["text"]
        self.assertEqual(self.get("/admin/reports", self.adm)["status"], 200)
        self.assertIn("QSTUCK", t)
        self.assertIn("숨김", t)
        self.assertIn("qid=QSTUCK", t)
        d = self.get("/admin/reports", self.adm, "qid=QSTUCK")["text"]
        self.assertIn("123456", d)                               # 관리자는 정답·해설 확인
        self.assertIn("해설 비밀", d)
        self.assertIn("&lt;b&gt;정답&lt;/b&gt; 이상", d)          # 학생 메모는 이스케이프
        self.assertNotIn("<b>정답</b> 이상", d)
        self.assertIn('action="/admin/reports/action"', d)

    def test_admin_only(self):
        for ck in (self.s1, self.tea):
            self.assertEqual(self.get("/admin/reports", ck)["status"], 403)
            self.assertEqual(self.get("/admin/reports.csv", ck)["status"], 403)
            self.assertEqual(self.post("/admin/reports/action", {"qid": "QSTUCK", "action": "hide"}, ck)["status"], 403)
        self.assertNotIn("QSTUCK", self.store.flags)

    def test_admin_hide_unhide_and_status(self):
        self.report(self.s1)
        r = self.post("/admin/reports/action", {"qid": "QSTUCK", "action": "hide"}, self.adm)
        self.assertEqual(r["loc"], "/admin/reports?qid=QSTUCK&msg=report_done")
        self.assertNotIn("QSTUCK", self.pool.active_ids())
        self.assertEqual(self.store.flags["QSTUCK"], (True, "admin", "a1"))
        self.post("/admin/reports/action", {"qid": "QSTUCK", "action": "unhide"}, self.adm)
        self.assertIn("QSTUCK", self.pool.active_ids())
        self.post("/admin/reports/action", {"qid": "QSTUCK", "action": "status_fixed", "admin_note": "정답 수정"}, self.adm)
        self.assertEqual(self.store.status_set[-1], ("QSTUCK", "fixed", "정답 수정", "a1"))
        bad = self.post("/admin/reports/action", {"qid": "QSTUCK", "action": "drop_table"}, self.adm)
        self.assertEqual(bad["loc"], "/admin/reports?qid=QSTUCK&msg=report_action_bad")
        self.assertEqual(self.post("/admin/reports/action", {"qid": "QSTUCK", "action": "hide"}, self.adm,
                                   origin="https://evil.example")["status"], 403)

    def test_admin_csv(self):
        self.report(self.s1, note="메모, 쉼표")
        r = self.get("/admin/reports.csv", self.adm)
        self.assertEqual(r["status"], 200)
        ctype = next(v.decode() for k, v in r["headers"] if k == b"content-type")
        self.assertIn("text/csv", ctype)
        self.assertIn("QSTUCK", r["text"])
        self.assertIn('"메모, 쉼표"', r["text"])

    def test_admin_csv_has_source_ref(self):
        import csv as _csv
        self.report(self.s1)
        # 학생 출제 목록에 없는 문항(교사가 신고한 초안 등): 스냅숏의 원본 번호로 채움
        self.store.reports.append({"qid": "QDRAFT", "reporter_id": "t1", "reporter_role": "teacher", "kind": "stem",
                                   "note": "", "screen": "quiz", "status": "new", "admin_note": "",
                                   "created_at": TODAY + "T13:00",
                                   "snapshot": {"source": "ebsi", "source_ref": "ebsi_h2_2025_06_12", "stem": "x"}})
        text = self.get("/admin/reports.csv", self.adm)["text"].lstrip("﻿")
        rows = {r["qid"]: r for r in _csv.DictReader(text.splitlines())}
        self.assertEqual(list(rows["QSTUCK"])[:3], ["qid", "source", "source_ref"])
        self.assertEqual((rows["QSTUCK"]["source"], rows["QSTUCK"]["source_ref"]), ("aihub", "S3_중등_1_000001"))
        self.assertEqual((rows["QDRAFT"]["source"], rows["QDRAFT"]["source_ref"]), ("ebsi", "ebsi_h2_2025_06_12"))

    def test_report_snapshot_and_detail_show_source(self):
        self.report(self.s1)
        snap = self.store.reports[0]["snapshot"]
        self.assertEqual((snap["source"], snap["source_ref"]), ("aihub", "S3_중등_1_000001"))
        self.assertNotIn("123456", str(snap))
        d = self.get("/admin/reports", self.adm, "qid=QSTUCK")["text"]
        self.assertIn("출처: aihub · S3_중등_1_000001", d)

    def test_admin_nav_link(self):
        self.assertIn('href="/admin/reports"', self.get("/admin", self.adm)["text"])
        self.assertNotIn('href="/admin/reports"', self.get("/me", self.s1)["text"])

    def test_tables_missing_admin_page_explains(self):
        self.store.report_ready = False
        t = self.get("/admin/reports", self.adm)["text"]
        self.assertIn("008_question_reports.sql", t)


class TestRetiredStuckExcluded(unittest.TestCase):
    """출제에서 빠진(퇴역·비공개) 문항의 반복 오답은 목록·단원 띠·교사 표에서 뺀다 (다시 풀어 해결할 방법이 없으므로).
    s1: U1 '상' 5문제 모두 정답(검은띠 조건) + QSTUCK 2번 오답."""

    def setUp(self):
        self.store = FakeStore()
        self.store.rows = [{"student_id": "s1", "day": TODAY, "unit_id": "U1", "qid": f"HIGH{i}", "phase": "ladder",
                            "level": "high", "correct": True, "answered_at": TODAY + f"T11:0{i}:00"} for i in range(5)]
        for i in range(2):
            self.store.rows.append({"student_id": "s1", "day": TODAY, "unit_id": "U1", "qid": "QSTUCK",
                                    "phase": "retry" if i else "ladder", "level": "low", "correct": False,
                                    "answered_at": TODAY + f"T12:0{i}:00"})
        q = lambda qid: {"id": qid, "unit_id": "U1", "difficulty": "low", "qtype": "short_answer",
                         "stem_md": "문제 " + qid, "answer": "1", "solution_md": "해설"}
        self.live = make_app(self.store, question_pool=Pool([q("QSTUCK"), q("QLIVE")]))      # 아직 출제 중
        self.retired = make_app(self.store, question_pool=Pool([q("QLIVE")]))               # QSTUCK 퇴역
        self.stu, self.tea = cookie_for("s1", "student"), cookie_for("t1", "teacher")

    def text(self, app, path, cookies=None, query=""):
        return run(call(app, path, cookies=cookies or self.stu, query=query))["text"]

    def test_pure_functions_accept_active_set(self):
        from app.store import stuck_items
        rows = self.store.rows
        self.assertEqual(stuck_items(rows), {("s1", "QSTUCK"): 2})
        self.assertEqual(stuck_items(rows, active={"QSTUCK"}), {("s1", "QSTUCK"): 2})
        self.assertEqual(stuck_items(rows, active={"QLIVE"}), {})
        self.assertIsNone(belts.student_belts(rows)["U1"]["belt"])
        self.assertEqual(belts.student_belts(rows, active={"QLIVE"})["U1"]["belt"], "black")
        studs = [{"id": "s1", "name": "김하나"}]
        self.assertEqual(belts.class_view(studs, rows, {"s1"}, {})["U1"]["mentors"], [])
        v = belts.class_view(studs, rows, {"s1"}, {}, active={"QLIVE"})["U1"]
        self.assertEqual([m["id"] for m in v["mentors"]], ["s1"])
        self.assertEqual(v["stuck"], [])

    def test_stuck_list_hides_retired_with_note(self):
        t = self.text(self.live, "/me/stuck")
        self.assertIn("qid=QSTUCK", t)
        self.assertNotIn("출제에서 빠진 문항", t)
        t = self.text(self.retired, "/me/stuck")
        self.assertNotIn("QSTUCK", t)
        self.assertNotIn("현재 다시 풀 수 있는 공개 문항이 아니에요", t)
        self.assertIn("출제에서 빠진 문항 1개", t)

    def test_retired_question_cannot_be_opened_or_retried(self):
        self.assertEqual(run(call(self.retired, "/me/stuck/question", cookies=self.stu, query="qid=QSTUCK"))["status"], 404)
        r = run(call(self.retired, "/me/stuck/retry", "POST", self.stu, {"qid": "QSTUCK", "response": "1"}))
        self.assertEqual(r["loc"], "/me/stuck?msg=stuck_bad")

    def test_retired_stuck_does_not_block_black_belt(self):
        live, retired = self.text(self.live, "/me"), self.text(self.retired, "/me")
        self.assertEqual(retired.count("belt b-black"), live.count("belt b-black") + 1)   # 단원 표 U1 이 검은띠로
        self.assertIn("검은띠! 친구에게", retired)
        self.assertNotIn("검은띠! 친구에게", live)

    def test_teacher_pages_ignore_retired_stuck(self):
        live, retired = self.text(self.live, "/teacher", self.tea), self.text(self.retired, "/teacher", self.tea)
        self.assertIn('<span class="warn">1문항</span>', live)
        self.assertNotIn('<span class="warn">1문항</span>', retired)
        self.assertIn("<b>1</b><span>반복 오답이 있는 학생</span>", live)
        self.assertIn("<b>0</b><span>반복 오답이 있는 학생</span>", retired)
        live = self.text(self.live, "/teacher/student", self.tea, "id=s1")
        retired = self.text(self.retired, "/teacher/student", self.tea, "id=s1")
        self.assertIn("<code>QSTUCK</code>", live)
        self.assertNotIn("<code>QSTUCK</code>", retired)
        self.assertIn("없어요 👍", retired)

    def test_without_pool_nothing_is_filtered(self):
        t = self.text(make_app(self.store), "/me/stuck")
        self.assertIn("2번 틀림", t)
        self.assertNotIn("출제에서 빠진 문항", t)


class TestMealCard(unittest.TestCase):
    """오늘 점심 카드: /me·/teacher·/admin 에 붙고, 급식이 없으면(빈 문자열) 아무것도 안 붙는다."""
    CARD = '<div class="card meal">🍱 오늘 점심 테스트</div>'

    def setUp(self):
        self.store = FakeStore()
        self.app = make_app(self.store)

    def page(self, path, cookies, card):
        from unittest import mock
        with mock.patch.object(dashboards.MEAL, "today_card", return_value=card) as m:
            r = run(call(self.app, path, cookies=cookies))
        return r, m

    def test_card_on_three_pages(self):
        for path, ck in (("/me", cookie_for("s1", "student")), ("/teacher", cookie_for("t1", "teacher")),
                         ("/admin", cookie_for("a1", "admin", "seongui2030@gmail.com"))):
            r, m = self.page(path, ck, self.CARD)
            self.assertEqual(r["status"], 200, path)
            self.assertIn(self.CARD, r["text"], path)
            self.assertLess(r["text"].index("</h1>"), r["text"].index(self.CARD), path)   # 제목 바로 아래
            m.assert_called_once()

    def test_no_card_when_empty(self):
        r, _ = self.page("/me", cookie_for("s1", "student"), "")
        self.assertEqual(r["status"], 200)
        self.assertNotIn("오늘 점심", r["text"])

    def test_not_on_other_pages(self):
        r, m = self.page("/me/stuck", cookie_for("s1", "student"), self.CARD)
        self.assertNotIn(self.CARD, r["text"])



class TestCalendarTitles(unittest.TestCase):
    """학사 일정(나이스·CSV)의 이름이 학생 /me 와 담임의 학생 상세 달력 칸에 보인다."""

    def setUp(self):
        self.store = FakeStore()
        self.store.cal = [{"exception_date": TODAY, "kind": "info", "title": "체육대회"}]
        self.app = make_app(self.store)

    def test_me_calendar_shows_event_name(self):
        r = run(call(self.app, "/me", cookies=cookie_for("s1", "student")))
        self.assertEqual(r["status"], 200)
        self.assertRegex(r["text"], r'title="체육대회( · 오늘의 띠: [^"]+)?"')
        self.assertIn("k-info", r["text"])

    def test_teacher_student_detail_shows_event_name(self):
        r = run(call(self.app, "/teacher/student", cookies=cookie_for("t1", "teacher"), query="id=s1"))
        self.assertEqual(r["status"], 200)
        self.assertRegex(r["text"], r'title="체육대회( · 오늘의 띠: [^"]+)?"')

    def test_calendar_failure_does_not_break_page(self):
        def boom():
            raise StoreError("x")
        self.store.calendar_rows = boom
        r = run(call(self.app, "/me", cookies=cookie_for("s1", "student")))
        self.assertEqual(r["status"], 200)


if __name__ == "__main__":
    unittest.main()
