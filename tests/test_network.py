"""학교 와이파이에서만 동작 (app/network.py, /admin/network, db/010).
- 학생: 학교 공인 IP(ALLOWED_NETWORKS) 안에서만 /app·/me 등 로그인 화면이 열린다.
- 교사: 학교 안, 또는 관리자가 준 '외부 접속 허락' 기한 안에서만.
- 관리자: 어디서나.
- 접속 IP 는 맨 앞 프록시가 붙인 X-Forwarded-For 의 오른쪽 값(TRUSTED_PROXY_HOPS)만 믿는다(왼쪽 값은 위조 가능).
실제 DB 는 쓰지 않는다."""
import asyncio
import re
import unittest
from datetime import datetime, timedelta, timezone

from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from app import auth, dashboards, demo
from app import network as NW
from app.server import Guard
from app.store import KST, Store, StoreError

CFG = demo.config()
NOW = datetime(2026, 12, 10, 15, 0, tzinfo=KST)


class PureTest(unittest.TestCase):
    def test_parse_networks(self):
        nets, bad = NW.parse_networks(" 203.0.113.0/24, 198.51.100.7 ,잘못, 2001:db8::/32")
        self.assertEqual([str(n) for n in nets], ["203.0.113.0/24", "198.51.100.7/32", "2001:db8::/32"])
        self.assertEqual(bad, ["잘못"])
        self.assertEqual(NW.parse_networks(""), ([], []))

    def test_client_ip_uses_rightmost_hops(self):
        h = {"x-forwarded-for": "203.0.113.5, 8.8.8.8"}            # 왼쪽은 학생이 마음대로 적을 수 있는 값
        self.assertEqual(NW.client_ip(h, "10.0.0.1", hops=1), "8.8.8.8")
        self.assertEqual(NW.client_ip(h, "10.0.0.1", hops=2), "203.0.113.5")
        self.assertIsNone(NW.client_ip(h, "10.0.0.1", hops=3))      # 프록시 수보다 적으면 모름(=학교 밖)
        self.assertEqual(NW.client_ip({}, "127.0.0.1", hops=1), "127.0.0.1")   # 프록시 없는 내 PC
        self.assertEqual(NW.client_ip({"x-forwarded-for": "8.8.8.8:5123"}, None, hops=1), "8.8.8.8")
        self.assertEqual(NW.client_ip({"x-forwarded-for": "[2001:db8::1]:443"}, None, hops=1), "2001:db8::1")

    def test_inside(self):
        nets, _ = NW.parse_networks("203.0.113.0/24")
        self.assertTrue(NW.inside("203.0.113.77", nets))
        self.assertFalse(NW.inside("8.8.8.8", nets))
        self.assertFalse(NW.inside(None, nets))
        self.assertFalse(NW.inside("이상한값", nets))

    def test_allowed_by_role(self):
        later, past = NOW + timedelta(hours=1), NOW - timedelta(minutes=1)
        self.assertTrue(NW.allowed("student", True, None, NOW))
        self.assertFalse(NW.allowed("student", False, later, NOW))   # 학생에게는 허락이 없다
        self.assertTrue(NW.allowed("teacher", True, None, NOW))
        self.assertTrue(NW.allowed("teacher", False, later, NOW))
        self.assertFalse(NW.allowed("teacher", False, past, NOW))
        self.assertFalse(NW.allowed("teacher", False, None, NOW))
        self.assertTrue(NW.allowed("admin", False, None, NOW))

    def test_grant_until(self):
        today = NOW.date()
        self.assertEqual(NW.grant_until("today", "", today), datetime(2026, 12, 10, 23, 59, 59, tzinfo=KST))
        self.assertEqual(NW.grant_until("7", "", today), datetime(2026, 12, 16, 23, 59, 59, tzinfo=KST))
        self.assertEqual(NW.grant_until("date", "2026-12-20", today), datetime(2026, 12, 20, 23, 59, 59, tzinfo=KST))
        for how, d in (("date", "2026-12-09"), ("date", "2027-04-01"), ("date", "이상"), ("이상", "")):
            self.assertIsNone(NW.grant_until(how, d, today), (how, d))


# ---------------------------------------------------------------------- 문지기 (ASGI)
def cookie(role, email):
    return {auth.SESSION_COOKIE: auth.sign({"uid": "u-" + role, "email": email, "name": "x", "role": role}, CFG.secret, 600)}


def gate(grants=None, nets="203.0.113.0/24", hops=1, fail=False):
    async def ok(request):
        return PlainTextResponse("열림")
    inner = Starlette(routes=[Route(p, ok) for p in ("/app", "/app/x", "/me", "/teacher", "/admin", "/login", "/healthz")])

    def lookup(email):
        if fail:
            raise StoreError("조회 실패")
        return (grants or {}).get(email)
    NW.clear_cache()
    n, bad = NW.parse_networks(nets)
    return NW.NetworkGuard(inner, CFG.secret, n, bad, hops, lookup, now=lambda: NOW)


async def hit(app, path, cookies=None, xff=None, ws=False):
    headers = [(b"host", b"x")]
    if cookies:
        headers.append((b"cookie", "; ".join(f"{k}={v}" for k, v in cookies.items()).encode()))
    if xff:
        headers.append((b"x-forwarded-for", xff.encode()))
    scope = {"type": "websocket" if ws else "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET",
             "scheme": "http", "path": path, "raw_path": path.encode(), "query_string": b"", "headers": headers,
             "server": ("x", 80), "client": ("10.0.0.9", 1), "root_path": ""}
    out = {"status": None, "body": b"", "closed": None}

    async def receive():
        return {"type": "websocket.connect"} if ws else {"type": "http.request", "body": b"", "more_body": False}

    async def send(m):
        if m["type"] == "http.response.start":
            out["status"] = m["status"]
        elif m["type"] == "http.response.body":
            out["body"] += m.get("body", b"")
        elif m["type"] == "websocket.close":
            out["closed"] = m.get("code")
    await app(scope, receive, send)
    out["text"] = out["body"].decode("utf-8", "replace")
    return out


def run(c):
    return asyncio.run(c)


SCHOOL, HOME = "203.0.113.9", "8.8.8.8"


class GuardTest(unittest.TestCase):
    def test_student_inside_and_outside(self):
        app = gate()
        stu = cookie("student", "s@x")
        for p in ("/app", "/app/x", "/me"):
            self.assertEqual(run(hit(app, p, stu, SCHOOL))["status"], 200, p)
            r = run(hit(app, p, stu, HOME))
            self.assertEqual(r["status"], 403, p)
            self.assertIn("학교 와이파이", r["text"])

    def test_spoofed_left_value_does_not_help(self):
        r = run(hit(gate(), "/app", cookie("student", "s@x"), SCHOOL + ", " + HOME))
        self.assertEqual(r["status"], 403)

    def test_open_paths_and_not_logged_in_pass(self):
        app = gate()
        for p in ("/login", "/healthz"):
            self.assertEqual(run(hit(app, p, cookie("student", "s@x"), HOME))["status"], 200, p)
        self.assertEqual(run(hit(app, "/app", None, HOME))["status"], 200)     # 로그인 확인은 Guard 가 한다

    def test_teacher_needs_grant_outside(self):
        t = cookie("teacher", "t@x")
        self.assertEqual(run(hit(gate(), "/teacher", t, SCHOOL))["status"], 200)
        r = run(hit(gate(), "/teacher", t, HOME))
        self.assertEqual(r["status"], 403)
        self.assertIn("관리자", r["text"])
        self.assertEqual(run(hit(gate({"t@x": NOW + timedelta(hours=2)}), "/teacher", t, HOME))["status"], 200)
        self.assertEqual(run(hit(gate({"t@x": NOW - timedelta(seconds=1)}), "/teacher", t, HOME))["status"], 403)

    def test_teacher_outside_cannot_open_student_screen(self):
        # 허락받은 교사도 /app(문제 풀기)·/me 는 쓸 수 있지만, 학생은 어떤 경우에도 밖에서 못 연다 — 교사 허락이 학생에게 번지지 않음
        app = gate({"t@x": NOW + timedelta(hours=2)})
        self.assertEqual(run(hit(app, "/app", cookie("student", "t@x"), HOME))["status"], 403)

    def test_lookup_failure_denies_teacher_outside(self):
        self.assertEqual(run(hit(gate(fail=True), "/teacher", cookie("teacher", "t@x"), HOME))["status"], 403)

    def test_admin_anywhere(self):
        self.assertEqual(run(hit(gate(), "/admin", cookie("admin", "a@x"), HOME))["status"], 200)

    def test_off_when_no_networks(self):
        self.assertEqual(run(hit(gate(nets=""), "/app", cookie("student", "s@x"), HOME))["status"], 200)

    def test_bad_setting_fails_closed(self):
        app = gate(nets="잘못된값")
        self.assertEqual(run(hit(app, "/app", cookie("student", "s@x"), SCHOOL))["status"], 403)
        self.assertEqual(run(hit(app, "/admin", cookie("admin", "a@x"), HOME))["status"], 200)

    def test_websocket_closed_outside(self):
        r = run(hit(gate(), "/app/x", cookie("student", "s@x"), HOME, ws=True))
        self.assertEqual(r["closed"], 1008)

    def test_grant_lookup_is_cached(self):
        calls = []

        def lookup(email):
            calls.append(email)
            return NOW + timedelta(hours=1)
        NW.clear_cache()
        nets, _ = NW.parse_networks("203.0.113.0/24")

        async def ok(request):
            return PlainTextResponse("열림")
        app = NW.NetworkGuard(Starlette(routes=[Route("/teacher", ok)]), CFG.secret, nets, [], 1, lookup, now=lambda: NOW)
        for _ in range(3):
            run(hit(app, "/teacher", cookie("teacher", "t@x"), HOME))
        self.assertEqual(calls, ["t@x"])
        NW.clear_cache()
        run(hit(app, "/teacher", cookie("teacher", "t@x"), HOME))
        self.assertEqual(len(calls), 2)


class SettingsTest(unittest.TestCase):
    def test_from_env(self):
        nets, bad, hops = NW.settings_from_env({"ALLOWED_NETWORKS": "203.0.113.0/24", "TRUSTED_PROXY_HOPS": "2"})
        self.assertEqual(([str(n) for n in nets], bad, hops), (["203.0.113.0/24"], [], 2))
        self.assertEqual(NW.settings_from_env({}), ([], [], 1))
        self.assertEqual(NW.settings_from_env({"TRUSTED_PROXY_HOPS": "x"})[2], 1)


# ---------------------------------------------------------------------- 관리자 화면 /admin/network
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


class AdminPageTest(unittest.TestCase):
    def setUp(self):
        self.env = {"ALLOWED_NETWORKS": "203.0.113.0/24", "TRUSTED_PROXY_HOPS": "1"}
        NW.ENV_OVERRIDE = self.env
        self.db = demo.DemoDB(DB_TABLES)
        store = Store(CFG, self.db)
        routes = [Route(p, f, methods=m) for p, f, m in dashboards.routes(CFG, store=store)]
        routes += [Route(p, f, methods=m) for p, f, m in demo.routes(CFG, self.db)]
        app = Starlette(routes=routes)
        app.add_middleware(Guard, secret=CFG.secret)
        self.c = TestClient(app)

    def tearDown(self):
        NW.ENV_OVERRIDE = None

    def login(self, email):
        self.c.cookies.clear()
        self.c.get("/demo/login?email=" + email, follow_redirects=False)

    def test_admin_only(self):
        for e in ("t%40d.invalid", "s%40d.invalid"):
            self.login(e)
            self.assertEqual(self.c.get("/admin/network").status_code, 403)
            r = self.c.post("/admin/network/grant", data={"email": "t@d.invalid", "how": "today"})
            self.assertEqual(r.status_code, 403)

    def test_page_shows_status_ip_chain_and_teachers(self):
        self.login("ad%40d.invalid")
        r = self.c.get("/admin/network", headers={"x-forwarded-for": "1.1.1.1, 203.0.113.9"})
        self.assertEqual(r.status_code, 200)
        for word in ("학교 와이파이", "203.0.113.0/24", "203.0.113.9", "1.1.1.1", "학교 안", "담임", "외부 접속 허락"):
            self.assertIn(word, r.text)
        self.assertNotIn("학생</td>", r.text)                     # 학생에게는 허락 칸이 없다
        self.assertIn('href="/admin/network"', self.c.get("/admin").text)

    def test_page_when_off(self):
        self.env.clear()
        self.login("ad%40d.invalid")
        self.assertIn("꺼져 있어요", self.c.get("/admin/network").text)

    def test_grant_and_revoke(self):
        self.login("ad%40d.invalid")
        r = self.c.post("/admin/network/grant", data={"email": "t@d.invalid", "how": "7"}, follow_redirects=False)
        self.assertEqual((r.status_code, r.headers["location"]), (303, "/admin/network?msg=granted"))
        g = self.db.tables["remote_access"]
        self.assertEqual(len(g), 1)
        self.assertEqual(g[0]["email"], "t@d.invalid")
        until = datetime.fromisoformat(g[0]["until"])
        self.assertGreater(until, datetime.now(timezone.utc) + timedelta(days=6))
        audit = [a for a in self.db.tables.get("admin_audit", []) if a.get("action") == "remote_grant"]
        self.assertTrue(audit and "t@d.invalid" not in str(audit[0].get("detail")))   # 감사 기록에 이메일을 쓰지 않음
        self.assertIn("담임", self.c.get("/admin/network").text)
        r = self.c.post("/admin/network/revoke", data={"email": "t@d.invalid"}, follow_redirects=False)
        self.assertEqual(r.headers["location"], "/admin/network?msg=revoked")
        self.assertEqual(self.db.tables["remote_access"], [])

    def test_grant_only_to_teachers_and_valid_period(self):
        self.login("ad%40d.invalid")
        for data in ({"email": "s@d.invalid", "how": "today"}, {"email": "없음@d.invalid", "how": "today"},
                     {"email": "t@d.invalid", "how": "date", "until": "2000-01-01"}):
            r = self.c.post("/admin/network/grant", data=data, follow_redirects=False)
            self.assertEqual(r.headers["location"], "/admin/network?msg=bad", data)
        self.assertEqual(self.db.tables.get("remote_access", []), [])

    def test_cross_site_refused(self):
        self.login("ad%40d.invalid")
        r = self.c.post("/admin/network/grant", data={"email": "t@d.invalid", "how": "today"},
                        headers={"origin": "https://evil.example"})
        self.assertEqual(r.status_code, 403)


class StoreGrantTest(unittest.TestCase):
    def test_remote_until(self):
        db = demo.DemoDB({"remote_access": [{"email": "t@x", "until": "2026-12-10T23:59:59+09:00"}]})
        st = Store(CFG, db)
        self.assertEqual(st.remote_until("t@x"), datetime(2026, 12, 10, 23, 59, 59, tzinfo=KST))
        self.assertIsNone(st.remote_until("other@x"))

    def test_remote_until_raises_when_table_missing(self):
        def http(method, url, headers, body=None, timeout=30):
            return 404, {"code": "42P01", "message": "relation does not exist"}
        with self.assertRaises(StoreError):
            Store(CFG, http).remote_until("t@x")


if __name__ == "__main__":
    unittest.main()
