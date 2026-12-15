"""체험 모드 (2026-12-09): Supabase·구글 로그인 없이 가상 학교로 학생·담임·관리자 화면을 체험한다.
- DemoDB: 메모리 안에서 Supabase REST(PostgREST) 흉내. Store 의 http 자리에 끼워 쓴다.
- 가상 학교 생성기(scripts/make_demo_school.py): 실제 엔진으로 3개월 풀이·멘토 기록을 만든다.
- 체험 로그인: 계정을 골라 들어가면 실제 로그인과 같은 서명 쿠키를 받는다."""
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import auth, demo  # noqa: E402
from app.server import Guard  # noqa: E402
from app.store import Store, today_kst  # noqa: E402


def load_script(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


SCHOOL = load_script("demo_school", "make_demo_school.py")
CFG = demo.config()


def small_db():
    return demo.DemoDB({
        "allowed_users": [
            {"email": "t1@demo.invalid", "name": "담임1", "role": "teacher", "school_year": 2026, "grade": 1, "class_no": 1, "active": True},
            {"email": "s1@demo.invalid", "name": "가", "role": "student", "school_year": 2026, "grade": 1, "class_no": 1, "student_no": 2, "active": True},
            {"email": "s2@demo.invalid", "name": "나", "role": "student", "school_year": 2026, "grade": 1, "class_no": 1, "student_no": 1, "active": True},
            {"email": "s3@demo.invalid", "name": "다", "role": "student", "school_year": 2026, "grade": 1, "class_no": 2, "student_no": 1, "active": False},
        ],
        "profiles": [{"id": "u-t1", "email": "t1@demo.invalid", "name": "담임1", "role": "teacher"},
                     {"id": "u-s1", "email": "s1@demo.invalid", "name": "가", "role": "student"},
                     {"id": "u-s2", "email": "s2@demo.invalid", "name": "나", "role": "student"}],
    })


class DemoDBTest(unittest.TestCase):
    def test_get_filters_order_select(self):
        db = small_db()
        st, rows = db("GET", CFG.supabase_url + "/rest/v1/allowed_users?role=eq.student&active=eq.true&grade=in.(1,3)"
                      "&select=email,student_no&order=grade.asc,class_no.asc,student_no.asc", {})
        self.assertEqual(st, 200)
        self.assertEqual(rows, [{"email": "s2@demo.invalid", "student_no": 1}, {"email": "s1@demo.invalid", "student_no": 2}])

    def test_in_with_quoted_values_and_limit_offset(self):
        db = small_db()
        st, rows = db("GET", CFG.supabase_url + '/rest/v1/profiles?email=in.(%22s1%40demo.invalid%22,%22s2%40demo.invalid%22)'
                      "&select=id&order=id.asc&limit=1&offset=1", {})
        self.assertEqual(rows, [{"id": "u-s2"}])

    def test_unknown_table_reads_empty(self):
        self.assertEqual(small_db()("GET", CFG.supabase_url + "/rest/v1/mentoring_log?select=id&limit=1", {}), (200, []))

    def test_insert_fills_id_time_and_day(self):
        db = small_db()
        st, _ = db("POST", CFG.supabase_url + "/rest/v1/answer_log", {"Prefer": "return=minimal"},
                   {"student_id": "u-s1", "qid": "Q1", "correct": True})
        self.assertEqual(st, 201)
        row = db.tables["answer_log"][0]
        self.assertTrue(row["id"])
        self.assertEqual(row["day"], today_kst().isoformat())
        self.assertTrue(row["answered_at"].startswith(row["day"][:4]))

    def test_upsert_on_conflict_and_patch(self):
        db = small_db()
        url = CFG.supabase_url + "/rest/v1/mentor_optin?on_conflict=student_id"
        pref = {"Prefer": "resolution=merge-duplicates,return=minimal"}
        db("POST", url, pref, {"student_id": "u-s1", "opt_in": True})
        db("POST", url, pref, {"student_id": "u-s1", "opt_in": False})
        self.assertEqual([r["opt_in"] for r in db.tables["mentor_optin"]], [False])
        db("PATCH", CFG.supabase_url + "/rest/v1/allowed_users?email=eq.s1%40demo.invalid", {}, {"active": False})
        self.assertFalse(next(r for r in db.tables["allowed_users"] if r["email"] == "s1@demo.invalid")["active"])

    def test_new_roster_row_is_active_like_db_default(self):
        # db/003: active boolean not null default true -> 학년도 전환 ④ 로 올린 전입생이 담임 화면에 보여야 함(09-3 실습 3)
        db = small_db()
        s = Store(CFG, db)
        row = {"email": "new@demo.invalid", "name": "전입생", "role": "student", "school_year": 2026,
               "grade": 1, "class_no": 1, "student_no": 26, "subject": None}
        self.assertTrue(s.upsert_roster([row]))
        studs = s.students_of(["1-1"])
        self.assertIn("pending:new@demo.invalid", [x["id"] for x in studs])
        # 이미 있는 행을 다시 올릴 때는(merge) active 를 바꾸지 않음 - DB 도 보낸 열만 갱신
        db("PATCH", CFG.supabase_url + "/rest/v1/allowed_users?email=eq.new%40demo.invalid", {}, {"active": False})
        self.assertTrue(s.upsert_roster([dict(row, student_no=27)]))
        new = next(r for r in db.tables["allowed_users"] if r["email"] == "new@demo.invalid")
        self.assertEqual((new["active"], new["student_no"]), (False, 27))

    def test_duplicate_report_same_day_is_409(self):
        db = small_db()
        url = CFG.supabase_url + "/rest/v1/question_issue_reports"
        row = {"reporter_id": "u-s1", "qid": "Q1", "kind": "answer"}
        self.assertEqual(db("POST", url, {}, row)[0], 201)
        self.assertEqual(db("POST", url, {}, dict(row))[0], 409)

    def test_store_works_on_demo_db(self):
        s = Store(CFG, small_db())
        self.assertTrue(s.log_answer("u-s1", "k", "M04", "Q1", "ladder", "low", True, False))
        self.assertEqual(len(s.answers_of("u-s1", today_kst() - timedelta(days=1))), 1)
        cls = s.classes_for({"role": "teacher", "email": "t1@demo.invalid"})
        self.assertEqual([c["id"] for c in cls], ["1-1"])
        studs = s.students_of(["1-1"])
        self.assertEqual([x["id"] for x in studs], ["u-s2", "u-s1"])
        self.assertTrue(s.mentoring_ready())
        self.assertTrue(s.log_mentoring("u-s2", "u-s1", "M04", None))
        self.assertEqual(s.taught_counts(["u-s2"]), {"u-s2": 1})

    def test_shift_dates_keeps_weekday_and_ends_this_week(self):
        tables = {"answer_log": [{"answered_at": "2026-11-27T10:00:00+09:00", "day": "2026-11-27"}],
                  "mentoring_log": [{"created_at": "2026-11-20T10:00:00+09:00"}],
                  "school_settings": [{"id": 1, "term_start": "2026-09-01"}]}
        today = date(2027, 3, 10)
        out = demo.shift_dates(tables, today)
        d = date.fromisoformat(out["answer_log"][0]["day"])
        self.assertEqual(d.weekday(), date(2026, 11, 27).weekday())
        self.assertTrue(today - timedelta(days=6) <= d <= today)
        self.assertEqual(out["answer_log"][0]["answered_at"][:10], out["answer_log"][0]["day"])
        self.assertEqual((d - date.fromisoformat(out["mentoring_log"][0]["created_at"][:10])).days, 7)
        moved = date.fromisoformat(out["school_settings"][0]["term_start"]) - date(2026, 9, 1)
        self.assertEqual(moved, d - date(2026, 11, 27))            # 학기 시작일도 같이 옮김


class DemoSchoolTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name) / "practice_data"
        cls.info = SCHOOL.build(cls.out)
        cls.db = json.loads((cls.out / "demo_school" / "db.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_people(self):
        roster = self.db["allowed_users"]
        roles = [r["role"] for r in roster]
        self.assertEqual((roles.count("student"), roles.count("teacher"), roles.count("admin")), (75, 3, 1))
        for c in (1, 2, 3):
            self.assertEqual(sum(1 for r in roster if r["role"] == "student" and r["class_no"] == c), 25)
        self.assertTrue(all(r["email"].endswith(".invalid") for r in roster))     # 실제로 쓸 수 없는 주소
        self.assertEqual(len(self.db["profiles"]), 79)

    def test_answers_use_real_question_ids_and_cover_three_months(self):
        qids = set()
        for f in self.info["question_files"]:
            with open(f, encoding="utf-8") as fh:
                qids |= {json.loads(l)["source_ref"] for l in fh}
        log = self.db["answer_log"]
        self.assertGreater(len(log), 3000)
        self.assertTrue({r["qid"] for r in log} <= qids)
        days = sorted({r["day"] for r in log})
        self.assertGreaterEqual((date.fromisoformat(days[-1]) - date.fromisoformat(days[0])).days, 80)
        self.assertTrue(all(date.fromisoformat(d).weekday() < 5 for d in days))   # 학교 오는 날만

    def test_mentoring_only_in_classes_with_it_on(self):
        on = {r["class_id"]: r["mentoring_on"] for r in self.db["class_settings"]}
        self.assertEqual(on, {"1-1": True, "1-2": True, "1-3": False})
        cls_of = {p["id"]: None for p in self.db["profiles"]}
        email_cls = {r["email"]: f"{r['grade']}-{r['class_no']}" for r in self.db["allowed_users"] if r["role"] == "student"}
        for p in self.db["profiles"]:
            cls_of[p["id"]] = email_cls.get(p["email"])
        logs = self.db["mentoring_log"]
        self.assertGreater(len(logs), 20)
        self.assertFalse([m for m in logs if cls_of[m["mentee_id"]] == "1-3"])
        self.assertTrue(all(cls_of[m["mentor_id"]] == cls_of[m["mentee_id"]] for m in logs))   # 같은 반끼리

    def test_states_simulated_effect_honestly(self):
        self.assertIn("가상", self.db["_about"])
        self.assertIn("효과", self.db["_about"])

    def test_deterministic(self):
        with tempfile.TemporaryDirectory() as t:
            SCHOOL.build(Path(t) / "p")
            a = (self.out / "demo_school" / "db.json").read_bytes()
            b = (Path(t) / "p" / "demo_school" / "db.json").read_bytes()
            self.assertEqual(a, b)


class DemoLoginTest(unittest.TestCase):
    def setUp(self):
        self.db = small_db()
        routes = [Route(p, f, methods=m) for p, f, m in demo.routes(CFG, self.db)]

        async def teacher(request):
            from starlette.responses import PlainTextResponse
            u = auth.user_from_cookies(request.cookies, CFG.secret)
            return PlainTextResponse(f"{u['role']} {u['name']} {u['label']}")
        routes.append(Route("/teacher", teacher))
        app = Starlette(routes=routes)
        app.add_middleware(Guard, secret=CFG.secret)
        self.client = TestClient(app)

    def test_login_page_lists_accounts_and_says_demo(self):
        r = self.client.get("/login")
        self.assertEqual(r.status_code, 200)
        self.assertIn("체험 모드", r.text)
        self.assertIn("담임1", r.text)
        self.assertNotIn("s3@demo.invalid", r.text)          # 비활성 계정은 목록에 없음

    def test_pick_account_sets_signed_cookie(self):
        r = self.client.get("/demo/login?email=t1%40demo.invalid", follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        r = self.client.get("/teacher")
        self.assertEqual(r.text, "teacher 담임1 1학년 1반 담임")

    def test_unknown_account_refused(self):
        r = self.client.get("/demo/login?email=nobody%40x", follow_redirects=False)
        self.assertEqual(r.status_code, 403)

    def test_guard_still_protects(self):
        r = self.client.get("/teacher", follow_redirects=False)
        self.assertEqual(r.status_code, 303)


class DemoBannerTest(unittest.TestCase):
    def test_dashboard_layout_shows_banner_only_in_demo(self):
        from app import dashboards
        user = {"uid": "u", "name": "가", "role": "student", "label": ""}
        old = os.environ.pop("DEMO", None)
        try:
            self.assertNotIn("체험 모드", dashboards.layout("t", user, "<p>x</p>").body.decode("utf-8"))
            os.environ["DEMO"] = "on"
            self.assertIn("체험 모드", dashboards.layout("t", user, "<p>x</p>").body.decode("utf-8"))
        finally:
            os.environ.pop("DEMO", None)
            if old is not None:
                os.environ["DEMO"] = old


class DefaultQuestionsTest(unittest.TestCase):
    """실제 문항(data/)이 없는 연수생 저장소에서는 예시 문항(practice_data/norm)을 기본으로 쓴다."""

    def _root(self, files):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        root = Path(t.name)
        for f in files:
            (root / f).parent.mkdir(parents=True, exist_ok=True)
            (root / f).write_text("", encoding="utf-8")
        return root

    def test_real_data_first(self):
        from app import data_source
        root = self._root(["data/aihub_normalized/aihub_A_fixed.jsonl", "practice_data/norm/aihub_A_fixed.jsonl"])
        spec = data_source.default_local(root)
        self.assertIn("aihub_normalized", spec)
        self.assertNotIn("practice_data", spec)

    def test_practice_when_no_real_data(self):
        from app import data_source
        root = self._root(["practice_data/norm/aihub_A_fixed.jsonl", "practice_data/norm/aihub_B_sel.jsonl"])
        parts = data_source.default_local(root).split(",")
        self.assertEqual([Path(p).name for p in parts], ["aihub_A_fixed.jsonl", "aihub_B_sel.jsonl"])

    def test_nothing_points_to_real_file_for_clear_error(self):
        from app import data_source
        self.assertTrue(data_source.default_local(self._root([])).endswith("aihub_A.jsonl"))


class DemoSafetyTest(unittest.TestCase):
    """운영 서버(Supabase 키가 있는 곳)에서는 DEMO=on 이어도 체험 모드를 거부한다."""
    KEYS = ("SUPABASE_URL", "SUPABASE_SERVICE_KEY", "SUPABASE_PUBLISHABLE_KEY")

    def setUp(self):
        self.saved = {k: os.environ.pop(k, None) for k in self.KEYS}

    def tearDown(self):
        for k, v in self.saved.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v

    def test_refuses_when_production_keys_present(self):
        for k in self.KEYS:
            os.environ[k] = "x"
            with self.assertRaises(SystemExit) as cm:
                demo.refuse_on_production()
            self.assertIn(k, str(cm.exception))
            os.environ.pop(k)

    def test_allows_when_no_keys(self):
        demo.refuse_on_production()          # 예외 없음

    def test_refusal_message_points_to_local_window_only(self):
        """체험은 내 PC 에서만 한다(체험 Space 는 만들지 않음, 12-15 결정) -> 안내에 'Space' 를 권하지 않는다."""
        os.environ["SUPABASE_URL"] = "x"
        with self.assertRaises(SystemExit) as cm:
            demo.refuse_on_production()
        msg = str(cm.exception)
        self.assertIn("Supabase 변수가 없는 PowerShell 창에서 실행하세요", msg)
        self.assertNotIn("Space", msg)

    def test_setup_lets_students_see_practice_questions(self):
        # 예시 문항은 모두 draft 라서, 체험 모드 학생 화면이 비지 않게 STUDENT_POOL=draft 를 기본으로 (12-09 캡처 중 발견)
        with tempfile.TemporaryDirectory() as t:
            dbf = Path(t) / "db.json"
            dbf.write_text(json.dumps({"allowed_users": [], "profiles": []}), encoding="utf-8")
            keep = {k: os.environ.get(k) for k in ("DEMO_DB", "LOCAL_QUESTIONS", "STUDENT_POOL", "TUTOR_AUTH", "APP_SECRET", "DATA_SOURCE")}
            from app import images
            keep_map = dict(images.LOCAL_MAP)
            self.addCleanup(lambda: (images.LOCAL_MAP.clear(), images.LOCAL_MAP.update(keep_map)))
            try:
                os.environ["DEMO_DB"] = str(dbf)
                os.environ["LOCAL_QUESTIONS"] = str(dbf)
                os.environ.pop("STUDENT_POOL", None)
                demo._DB = None
                demo.setup()
                self.assertEqual(os.environ.get("STUDENT_POOL"), "draft")
                os.environ["STUDENT_POOL"] = ""                       # 직접 비워 두면(공개 문항만) 그 뜻을 존중
                demo._DB = None
                demo.setup()
                self.assertEqual(os.environ.get("STUDENT_POOL"), "")
            finally:
                demo._DB = None
                for k, v in keep.items():
                    os.environ.pop(k, None)
                    if v is not None:
                        os.environ[k] = v

    def test_setup_checks_first(self):
        os.environ["SUPABASE_SERVICE_KEY"] = "x"
        with self.assertRaises(SystemExit):
            demo.setup()


class DemoScriptTest(unittest.TestCase):
    def test_demo_ps1_has_utf8_bom(self):
        # Windows PowerShell 5.1 은 BOM 없는 UTF-8 .ps1 을 cp949 로 읽어 한글 안내가 깨진다 (12-09 연수 시험에서 발견)
        self.assertTrue((ROOT / "scripts" / "demo.ps1").read_bytes().startswith(b"\xef\xbb\xbf"))


class DemoConfigTest(unittest.TestCase):
    def test_config_needs_no_secrets_and_is_valid(self):
        cfg = demo.config()
        self.assertEqual(cfg.problems(), [])
        self.assertIn("demo", cfg.supabase_url)

    def test_off_by_default(self):
        old = os.environ.pop("DEMO", None)
        try:
            self.assertFalse(demo.enabled())
            os.environ["DEMO"] = "on"
            self.assertTrue(demo.enabled())
        finally:
            os.environ.pop("DEMO", None)
            if old is not None:
                os.environ["DEMO"] = old


if __name__ == "__main__":
    unittest.main()
