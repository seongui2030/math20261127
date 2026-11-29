import asyncio
import unittest
import urllib.parse
from datetime import date

from starlette.applications import Starlette
from starlette.routing import Route

from app import auth, dashboards
from app.server import Guard
from app.store import Store, today_kst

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

    def exceptions(self): return set()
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


def cookie_for(uid, role, email="x@x"):
    tok = auth.sign({"uid": uid, "email": email, "name": "테스트", "role": role}, CFG.secret, 600)
    return {auth.SESSION_COOKIE: tok}


def make_app(store):
    app = Starlette(routes=[Route(p, fn, methods=m) for p, fn, m in dashboards.routes(CFG, store)])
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

    def test_login_required(self):
        for p in ("/me", "/teacher", "/admin", "/teacher/student"):
            r = run(call(self.app, p))
            self.assertEqual((r["status"], r["loc"]), (303, "/login"), p)

    def test_student_page_shows_goal_met(self):
        r = run(call(self.app, "/me", cookies=self.stu))
        self.assertEqual(r["status"], 200)
        self.assertIn("3/3", r["text"])
        self.assertIn("목표 달성", r["text"])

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


if __name__ == "__main__":
    unittest.main()
