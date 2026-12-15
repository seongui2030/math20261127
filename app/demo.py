"""체험 모드 (DEMO=on): Supabase·구글 로그인 없이 가상 학교로 학생·담임·관리자 화면을 체험한다.

    $env:DEMO = "on"
    python -m app.server            # http://localhost:7860 -> 계정 고르기 화면

어떻게 동작하나
    - 가상 학교 기록: practice_data/demo_school/db.json (scripts/make_demo_school.py 가 만듦)
    - DemoDB: 메모리 안에서 Supabase REST(PostgREST) 흉내를 낸다. app.store.Store 의 http 자리에 끼워 쓰므로
      대시보드·풀이 화면 코드는 운영과 똑같이 돈다. 쓰기(풀이 기록·멘토·메모)는 메모리에만 남고 서버를 끄면 사라진다.
    - 기록 날짜는 '오늘'이 마지막 주가 되도록 7일 단위로 옮겨 보여 준다(요일은 그대로).
    - 로그인: 계정 목록에서 골라 들어간다. 받는 쿠키는 실제 로그인과 같은 서명 쿠키라 Guard·역할 확인이 그대로 동작.
    - 문항: practice_data/norm 의 예시 문항(DATA_SOURCE=local), 그림: practice_data/figures.
가상 기록 속 멘토링 '효과'는 생성기가 일부러 넣은 값이다(통계 연습용). 실제 효과의 근거가 아니다.
"""
from __future__ import annotations

import html
import json
import os
import secrets
import urllib.parse
from datetime import date, datetime, timedelta
from pathlib import Path

from starlette.requests import Request
from starlette.responses import HTMLResponse, PlainTextResponse, RedirectResponse

from app import auth
from app.store import KST, Store, today_kst

ROOT = Path(__file__).resolve().parents[1]
PRACTICE = ROOT / "practice_data"
DB_FILE = PRACTICE / "demo_school" / "db.json"
QUESTION_FILES = [PRACTICE / "norm" / "aihub_A_fixed.jsonl", PRACTICE / "norm" / "aihub_B_sel.jsonl"]
FIGURES = PRACTICE / "figures"
BANNER = "🧪 체험 모드 · 가상 학교 데이터입니다. 여기서 한 풀이·설정은 서버를 끄면 사라져요."
_SECRET = secrets.token_urlsafe(32)                 # 실행할 때마다 새로 (체험용)
SPECIAL = {"select", "order", "limit", "offset", "on_conflict"}
UNIQUE = {"question_issue_reports": ("reporter_id", "qid", "day"), "allowed_users": ("email",)}
DATE_FIELDS = ("day", "answered_at", "created_at", "updated_at", "follow_up_on", "exception_date", "resolved_at", "term_start")


def enabled() -> bool:
    return os.environ.get("DEMO", "").strip().lower() == "on"


def config() -> auth.Config:
    return auth.Config(supabase_url="http://demo.local", auth_key="demo", service_key="demo",
                       secret=os.environ.get("APP_SECRET", "").strip() if len(os.environ.get("APP_SECRET", "").strip()) >= 24 else _SECRET,
                       base_url=os.environ.get("BASE_URL", "http://localhost:7860").strip().rstrip("/"))


# ================================================================ 가짜 Supabase REST
def _s(v) -> str:
    if v is True:
        return "true"
    if v is False:
        return "false"
    return "null" if v is None else str(v)


def _items(val: str) -> set[str]:
    """in.(a,"b c",d) -> {'a', 'b c', 'd'}"""
    body = val[1:-1] if val.startswith("(") and val.endswith(")") else val
    out, cur, quoted = [], "", False
    for ch in body:
        if ch == '"':
            quoted = not quoted
        elif ch == "," and not quoted:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    out.append(cur)
    return {x for x in out if x != ""}


def _cmp(a, b) -> int:
    try:
        fa, fb = float(a), float(b)
        return (fa > fb) - (fa < fb)
    except (TypeError, ValueError):
        sa, sb = _s(a), str(b)
        return (sa > sb) - (sa < sb)


def _match(row: dict, col: str, cond: str) -> bool:
    op, _, val = cond.partition(".")
    cell = row.get(col)
    if op == "eq":
        return _s(cell) == val
    if op == "neq":
        return _s(cell) != val
    if op == "in":
        return _s(cell) in _items(val)
    if op == "is":
        return _s(cell) == val
    if cell is None:
        return False
    c = _cmp(cell, val)
    return {"gt": c > 0, "gte": c >= 0, "lt": c < 0, "lte": c <= 0}.get(op, False)


class DemoDB:
    """Store 가 보내는 요청(GET·POST·PATCH·DELETE, rpc)을 메모리 표로 처리한다."""

    def __init__(self, tables: dict | None = None):
        self.tables = {k: [dict(r) for r in v] for k, v in (tables or {}).items() if not k.startswith("_")}
        self._n = 0

    def __call__(self, method: str, url: str, headers: dict, body=None, timeout: int = 30):
        path = url.split("/rest/v1/", 1)[1]
        name, _, qs = path.partition("?")
        params = urllib.parse.parse_qsl(qs, keep_blank_values=True)
        if name.startswith("rpc/"):
            return 200, {"sync_roster": 0, "rollover_archive": 0}.get(name[4:], {})
        opt = {k: v for k, v in params if k in SPECIAL}
        conds = [(k, v) for k, v in params if k not in SPECIAL]
        table = self.tables.setdefault(name, [])
        hit = [r for r in table if all(_match(r, k, v) for k, v in conds)]
        if method == "GET":
            return 200, self._read(hit, opt)
        if method == "PATCH":
            for r in hit:
                r.update(body or {})
            return 204, None
        if method == "DELETE":
            self.tables[name] = [r for r in table if r not in hit]
            return 204, None
        if method == "POST":
            return self._insert(name, body, opt.get("on_conflict"), (headers or {}).get("Prefer", ""))
        return 405, {"message": "지원하지 않는 요청"}

    def _read(self, rows: list, opt: dict) -> list:
        rows = list(rows)
        for part in reversed([p for p in opt.get("order", "").split(",") if p]):
            col, _, how = part.partition(".")
            present = [r for r in rows if r.get(col) is not None]
            absent = [r for r in rows if r.get(col) is None]
            present.sort(key=lambda r: (isinstance(r[col], str), r[col]), reverse=how.startswith("desc"))
            rows = present + absent
        off = int(opt.get("offset") or 0)
        rows = rows[off:off + int(opt["limit"])] if opt.get("limit") else rows[off:]
        cols = [c for c in opt.get("select", "*").split(",") if c]
        if "*" in cols:
            return [dict(r) for r in rows]
        return [{c: r.get(c) for c in cols} for r in rows]

    def _insert(self, name: str, body, conflict: str | None, prefer: str):
        table = self.tables[name]
        now = datetime.now(KST)
        out = []
        for one in (body if isinstance(body, list) else [body]):
            r = dict(one or {})
            self._n += 1
            r.setdefault("id", f"demo-{name}-{self._n}")
            r.setdefault("created_at", now.isoformat(timespec="seconds"))
            if name == "answer_log":
                r.setdefault("answered_at", now.isoformat(timespec="seconds"))
            if name in ("answer_log", "mentoring_log", "question_issue_reports"):
                r.setdefault("day", now.date().isoformat())
            if name == "question_issue_reports":
                r.setdefault("status", "new")
            if conflict and "merge-duplicates" in prefer:
                old = next((x for x in table if all(_s(x.get(k)) == _s(r.get(k)) for k in conflict.split(","))), None)
                if old is not None:
                    old.update({k: v for k, v in r.items() if k not in ("id", "created_at")})
                    out.append(old)
                    continue
            if name == "allowed_users":
                r.setdefault("active", True)                 # db/003 의 default true (새 행에만; merge 는 위에서 보낸 열만 갱신)
            key = UNIQUE.get(name)
            if key and any(all(_s(x.get(k)) == _s(r.get(k)) for k in key) for x in table):
                return 409, {"message": "duplicate key"}
            table.append(r)
            out.append(r)
        return 201, (out if "return=representation" in prefer else None)


def shift_dates(tables: dict, today: date) -> dict:
    """마지막 기록일이 이번 주(today 포함 7일 안)가 되도록 날짜를 7일 단위로 옮긴다. 요일은 그대로."""
    last = None
    for name in ("answer_log", "mentoring_log"):
        for r in tables.get(name, []):
            for f in ("day", "answered_at", "created_at"):
                if r.get(f):
                    d = date.fromisoformat(str(r[f])[:10])
                    last = d if last is None or d > last else last
    if last is None:
        return tables
    gap = ((today - last).days // 7) * 7
    out = {}
    for name, rows in tables.items():
        if name.startswith("_") or not isinstance(rows, list):
            out[name] = rows
            continue
        new = []
        for r in rows:
            r = dict(r)
            for f in DATE_FIELDS:
                v = r.get(f)
                if isinstance(v, str) and len(v) >= 10 and v[4] == "-":
                    r[f] = (date.fromisoformat(v[:10]) + timedelta(days=gap)).isoformat() + v[10:]
            new.append(r)
        out[name] = new
    return out


_DB: DemoDB | None = None


def db() -> DemoDB:
    """서버 하나에 가상 학교 DB 하나 (풀이 화면과 대시보드가 같은 것을 씀)."""
    global _DB
    if _DB is None:
        f = Path(os.environ.get("DEMO_DB") or DB_FILE)
        if not f.exists():
            raise SystemExit(f"[체험 모드] 가상 학교 파일이 없습니다: {f}\n먼저 실행하세요: python scripts\\make_demo_school.py")
        _DB = DemoDB(shift_dates(json.loads(f.read_text(encoding="utf-8")), today_kst()))
    return _DB


def store() -> Store:
    return Store(config(), http=db())


PRODUCTION_KEYS = ("SUPABASE_URL", "SUPABASE_SERVICE_KEY", "SUPABASE_PUBLISHABLE_KEY")


def refuse_on_production() -> None:
    """안전장치: 운영 Supabase 키가 설정된 서버(예: 학교 운영 Space)에서는 체험 모드를 켜지 않는다.
    체험 로그인은 아무 계정이나 골라 들어가는 화면이라, 운영 주소에서 열리면 안 되기 때문."""
    found = [k for k in PRODUCTION_KEYS if os.environ.get(k, "").strip()]
    if found:
        raise SystemExit("[중단] 운영 설정(" + ", ".join(found) + ")이 있는 서버에서는 체험 모드(DEMO=on)를 켤 수 없습니다. "
                         "운영 서버라면 DEMO 변수를 지우세요. 체험용이라면 Supabase 변수가 없는 PowerShell 창이나 별도 Space 에서 실행하세요.")


def setup() -> auth.Config:
    """server.create_app 이 체험 모드일 때 부른다: 문항·그림 위치와 로그인 설정을 체험용으로."""
    refuse_on_production()
    cfg = config()
    os.environ["TUTOR_AUTH"] = "on"
    os.environ["APP_SECRET"] = cfg.secret
    os.environ.setdefault("DATA_SOURCE", "local")
    os.environ.setdefault("STUDENT_POOL", "draft")      # 예시 문항은 모두 검수 전(draft) -> 학생 화면에도 보이게 (빈 값을 직접 주면 존중)
    if os.environ.get("DATA_SOURCE") == "local" and not os.environ.get("LOCAL_QUESTIONS"):
        missing = [str(p) for p in QUESTION_FILES if not p.exists()]
        if missing:
            raise SystemExit("[체험 모드] 예시 문항이 없습니다: " + ", ".join(missing) +
                             "\n먼저 실행하세요: python scripts\\make_demo_school.py")
        os.environ["LOCAL_QUESTIONS"] = ",".join(str(p) for p in QUESTION_FILES)
    from app import images
    images.LOCAL_MAP["aihub/b/"] = FIGURES
    db()
    print("[체험 모드] 가상 학교로 시작합니다. 기록은 메모리에만 남아요. " + cfg.base_url + "/login", flush=True)
    return cfg


# ================================================================ 체험 로그인
def _page(body: str, status: int = 200) -> HTMLResponse:
    css = ("body{font-family:system-ui,'Malgun Gothic',sans-serif;max-width:860px;margin:24px auto;padding:0 16px;color:#222}"
           ".banner{background:#fff4d6;border:1px solid #f0c36d;padding:10px 14px;border-radius:10px}"
           "a.acc{display:inline-block;margin:4px;padding:8px 12px;border:1px solid #bbb;border-radius:10px;"
           "text-decoration:none;color:#222;background:#fafafa}a.acc:hover{background:#eef5ff}"
           "details{margin:8px 0}summary{cursor:pointer;font-weight:600}.muted{color:#666;font-size:14px}")
    return HTMLResponse('<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">'
                        '<meta name="viewport" content="width=device-width, initial-scale=1">'
                        f"<title>체험 모드 · 수학 AI 튜터</title><style>{css}</style></head><body>{body}</body></html>",
                        status_code=status)


def _session(database: DemoDB, email: str) -> dict | None:
    email = (email or "").strip().lower()
    row = next((r for r in database.tables.get("allowed_users", []) if r.get("email") == email and r.get("active")), None)
    prof = next((p for p in database.tables.get("profiles", []) if (p.get("email") or "").lower() == email), None)
    if not row or not prof:
        return None
    role = prof.get("role") or row["role"]
    return {"uid": prof["id"], "email": email, "name": prof.get("name") or email.split("@")[0], "role": role,
            "label": auth.class_label(row, role)}


def routes(cfg: auth.Config, database: DemoDB) -> list[tuple[str, object, list[str]]]:
    def acc(r: dict, text: str) -> str:
        return ('<a class="acc" href="/demo/login?email=' + urllib.parse.quote(r["email"], safe="") + '">' +
                html.escape(text) + "</a>")

    async def login(request: Request):
        people = [r for r in database.tables.get("allowed_users", []) if r.get("active")]
        admins = [r for r in people if r["role"] == "admin"]
        teachers = sorted((r for r in people if r["role"] == "teacher"), key=lambda r: (r.get("grade") or 0, r.get("class_no") or 0))
        studs = [r for r in people if r["role"] == "student"]
        classes = sorted({(r.get("grade"), r.get("class_no")) for r in studs})
        parts = ["<h1>🧮 수학 AI 튜터 · 체험 모드</h1>", f'<p class="banner">{html.escape(BANNER)}<br>'
                 "가상 학생의 멘토링 '효과'는 통계 연습을 위해 생성기가 넣은 값이에요.</p>",
                 "<h2>🛠️ 관리자</h2>" + "".join(acc(r, r.get("name") or r["email"]) for r in admins),
                 "<h2>👩‍🏫 담임</h2>" + "".join(acc(r, f"{r.get('grade')}학년 {r.get('class_no')}반 · {r.get('name')}") for r in teachers),
                 "<h2>🧑‍🎓 학생</h2>"]
        for g, c in classes:
            mine = sorted((r for r in studs if (r.get("grade"), r.get("class_no")) == (g, c)), key=lambda r: r.get("student_no") or 0)
            parts.append(f"<details{' open' if (g, c) == classes[0] else ''}><summary>{g}학년 {c}반 ({len(mine)}명)</summary>" +
                         "".join(acc(r, f"{r.get('student_no')}번 {r.get('name')}") for r in mine) + "</details>")
        parts.append('<p class="muted">실제 운영에서는 이 화면 대신 구글 로그인을 씁니다(책 10장).</p>')
        return _page("".join(parts))

    async def pick(request: Request):
        user = _session(database, request.query_params.get("email", ""))
        if not user:
            return _page('<h1>들어갈 수 없는 계정이에요</h1><p><a href="/login">계정 다시 고르기</a></p>', 403)
        resp = RedirectResponse("/app" if user["role"] == "student" else ("/admin" if user["role"] == "admin" else "/teacher"),
                                status_code=303)
        resp.set_cookie(auth.SESSION_COOKIE, auth.sign(user, cfg.secret, auth.SESSION_TTL), max_age=auth.SESSION_TTL,
                        httponly=True, samesite="lax", secure=cfg.secure_cookie, path="/")
        return resp

    async def logout(request: Request):
        resp = RedirectResponse("/login", status_code=303)
        resp.delete_cookie(auth.SESSION_COOKIE, path="/")
        return resp

    async def home(request: Request):
        return RedirectResponse("/app" if auth.user_from_cookies(request.cookies, cfg.secret) else "/login", status_code=303)

    async def to_login(request: Request):
        return RedirectResponse("/login", status_code=303)

    async def healthz(request: Request):
        return PlainTextResponse("ok")

    return [("/", home, ["GET"]), ("/login", login, ["GET"]), ("/login/start", to_login, ["GET"]),
            ("/demo/login", pick, ["GET"]), ("/logout", logout, ["GET"]), ("/healthz", healthz, ["GET"])]
