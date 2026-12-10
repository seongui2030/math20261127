"""학교 와이파이에서만 동작하게 하기 (접속 IP 제한)

환경변수 (허깅페이스 Space -> Settings -> Variables)
    ALLOWED_NETWORKS     학교 공인 IP 목록. 쉼표로 구분, 한 개 주소 또는 CIDR.  예: 203.0.113.0/24, 198.51.100.7
                         비워 두면 이 기능은 꺼져 있어요(어디서나 접속).
    TRUSTED_PROXY_HOPS   앱 앞에 있는 프록시 수 (기본 1). 관리자 '🏫 접속 제한' 화면의 '내 접속 IP' 로 맞는지 확인합니다.

규칙 (로그인이 필요한 /app·/me·/teacher·/admin 에만 적용. 로그인 화면·/healthz 는 그대로)
    학생   : 학교 안에서만.
    교사   : 학교 안, 또는 관리자가 준 '외부 접속 허락'(db/010 remote_access) 기한 안.
    관리자 : 어디서나 (설정이 잘못돼도 관리자는 들어와서 고칠 수 있게).
    설정값이 잘못돼 쓸 수 있는 주소가 하나도 없으면 학생·교사는 막습니다(안전한 쪽).

접속 IP: 브라우저가 보낸 X-Forwarded-For 의 왼쪽 값은 누구나 마음대로 적을 수 있으므로 믿지 않습니다.
         프록시는 오른쪽 끝에 자기가 본 주소를 덧붙이므로, 오른쪽에서 TRUSTED_PROXY_HOPS 번째 값을 씁니다.
         (uvicorn 의 proxy_headers 는 맨 왼쪽 값을 쓰므로 여기서는 쓰지 않습니다.)
한계: 학교 밖 와이파이·LTE 는 막힙니다. 교육청 통합망처럼 여러 학교가 공인 IP 를 함께 쓰면 그 학교들도 '학교 안'으로 보입니다.
      학교 공인 IP 가 바뀌면 ALLOWED_NETWORKS 를 다시 적어야 합니다.
"""
from __future__ import annotations

import html
import ipaddress
import os
import time
from datetime import date, datetime, time as dtime, timedelta

from starlette.requests import HTTPConnection
from starlette.responses import HTMLResponse

from app import auth
from app.store import KST, StoreError

PROTECTED = ("/app", "/me", "/teacher", "/admin")
CACHE_TTL = 60                         # 교사 허락 조회를 60초 동안 기억 (Gradio 는 요청이 많음)
MAX_GRANT_DAYS = 90
ENV_OVERRIDE: dict | None = None       # 시험용: 환경변수 대신 쓸 값
_CACHE: dict[str, tuple[float, datetime | None]] = {}


def clear_cache() -> None:
    _CACHE.clear()


def parse_networks(text: str):
    """'203.0.113.0/24, 198.51.100.7' -> ([네트워크], [읽지 못한 값])"""
    nets, bad = [], []
    for part in (text or "").split(","):
        p = part.strip()
        if not p:
            continue
        try:
            nets.append(ipaddress.ip_network(p, strict=False))
        except ValueError:
            bad.append(p)
    return nets, bad


def settings_from_env(env=None):
    """(네트워크 목록, 읽지 못한 값, 프록시 수)"""
    env = env if env is not None else (ENV_OVERRIDE if ENV_OVERRIDE is not None else os.environ)
    nets, bad = parse_networks(env.get("ALLOWED_NETWORKS", ""))
    try:
        hops = max(1, int(env.get("TRUSTED_PROXY_HOPS", "1")))
    except ValueError:
        hops = 1
    return nets, bad, hops


def _host(value: str) -> str:
    v = value.strip()
    if v.startswith("["):                       # [IPv6]:port
        return v[1:v.find("]")] if "]" in v else v
    if v.count(":") == 1:                       # IPv4:port
        return v.split(":")[0]
    return v


def forwarded_chain(headers) -> list[str]:
    vals = []
    for k, v in (headers.items() if hasattr(headers, "items") else headers):
        k = k.decode("latin1") if isinstance(k, bytes) else k
        if k.lower() == "x-forwarded-for":
            vals.append(v.decode("latin1") if isinstance(v, bytes) else v)
    return [_host(p) for p in ",".join(vals).split(",") if p.strip()]


def client_ip(headers, peer: str | None, hops: int = 1) -> str | None:
    """믿을 수 있는 접속 IP. 프록시가 없으면(내 PC) 직접 연결한 주소. 모르면 None(= 학교 밖으로 본다)."""
    chain = forwarded_chain(headers)
    if not chain:
        return peer
    return chain[-hops] if len(chain) >= hops else None


def inside(ip: str | None, nets) -> bool:
    if not ip:
        return False
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(a.version == n.version and a in n for n in nets)


def allowed(role: str, is_inside: bool, grant_until: datetime | None, now: datetime) -> bool:
    if role == "admin" or is_inside:
        return True
    return role == "teacher" and grant_until is not None and grant_until > now


def grant_until(how: str, until: str, today: date) -> datetime | None:
    """허락 기한(그날 23:59:59 KST). how: 'today' · '7' · 'date'(until=YYYY-MM-DD). 지난 날·90일 넘게·이상한 값은 None."""
    if how == "today":
        d = today
    elif how == "7":
        d = today + timedelta(days=6)
    elif how == "date":
        try:
            d = date.fromisoformat((until or "").strip())
        except ValueError:
            return None
    else:
        return None
    if d < today or (d - today).days > MAX_GRANT_DAYS:
        return None
    return datetime.combine(d, dtime(23, 59, 59), tzinfo=KST)


DENY = """<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>수학 AI 튜터</title>
<style>body{{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:#eef2ff;
font-family:system-ui,-apple-system,"Malgun Gothic",sans-serif;color:#1f2937}}
.card{{background:#fff;border-radius:20px;padding:32px 26px;max-width:380px;width:calc(100% - 40px);text-align:center;
box-shadow:0 10px 30px rgba(0,0,0,.12)}} p{{line-height:1.6}} a{{color:#4f46e5}}</style></head>
<body><div class="card"><h1>🏫 학교 와이파이에서만 열려요</h1><p>{msg}</p><p><a href="/logout">로그아웃</a></p></div></body></html>"""


def deny_page(role: str) -> HTMLResponse:
    msg = ("학교 밖에서 써야 하면 관리자에게 <b>외부 접속 허락</b>을 요청해 주세요." if role == "teacher"
           else "학교 와이파이에 연결한 뒤 다시 열어 주세요.")
    return HTMLResponse(DENY.format(msg=msg), status_code=403)


class NetworkGuard:
    """로그인한 학생·교사가 학교 밖에서 들어오면 막는다 (순수 ASGI). 로그인 안 한 요청은 그대로 넘겨 Guard 가 처리."""

    def __init__(self, app, secret: str, nets, bad, hops: int, grant_lookup, now=None):
        self.app, self.secret, self.nets, self.bad, self.hops = app, secret, list(nets), list(bad), hops
        self.lookup = grant_lookup
        self.now = now or (lambda: datetime.now(KST))
        self.on = bool(self.nets or self.bad)

    def _grant(self, email: str) -> datetime | None:
        hit = _CACHE.get(email)
        if hit and hit[0] > time.time():
            return hit[1]
        try:
            until = self.lookup(email)
        except StoreError:
            print("[접속 제한] 교사 외부 접속 허락을 조회하지 못해 막았어요.", flush=True)
            return None                                   # 실패는 기억하지 않음
        _CACHE[email] = (time.time() + CACHE_TTL, until)
        return until

    async def __call__(self, scope, receive, send):
        if (not self.on or scope["type"] not in ("http", "websocket")
                or not any(scope["path"] == p or scope["path"].startswith(p + "/") for p in PROTECTED)):
            return await self.app(scope, receive, send)
        user = auth.user_from_cookies(HTTPConnection(scope).cookies, self.secret)
        if not user:
            return await self.app(scope, receive, send)
        peer = (scope.get("client") or (None,))[0]
        ip = client_ip(scope.get("headers") or [], peer, self.hops)
        is_in = inside(ip, self.nets)
        until = None
        if not is_in and user["role"] == "teacher":
            until = self._grant((user.get("email") or "").lower())
        if allowed(user["role"], is_in, until, self.now()):
            return await self.app(scope, receive, send)
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        await deny_page(user["role"])(scope, receive, send)


def esc(s) -> str:
    return html.escape(str(s))
