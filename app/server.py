"""로그인이 붙은 서버: Gradio 화면 앞에 로그인 문을 세웁니다.

실행 (저장소 루트에서):   python -m app.server
필요한 환경변수 (PowerShell 에서 $env:이름="값" 으로 설정. 채팅·코드·GitHub 에 적지 마세요):
    SUPABASE_URL             https://<프로젝트ID>.supabase.co
    SUPABASE_SERVICE_KEY     서버 비밀 키 (sb_secret_...)  -- DB 조회용, 브라우저로 나가지 않음
    SUPABASE_PUBLISHABLE_KEY 공개용 키 (sb_publishable_...) -- 로그인 API 호출용 (없으면 위 키로 대체)
    APP_SECRET               쿠키 서명용 임의 문자열 (24자 이상). 바꾸면 모두 다시 로그인해야 함
    BASE_URL                 이 앱의 주소 (기본 http://localhost:7860)
선택: PORT(기본 7860), HOST(기본 127.0.0.1), STUDENT_POOL=draft (학생에게도 검수 전 문제를 보여 줌)

주소 구조
    /login        로그인 안내 화면     /login/start  구글 로그인 시작     /auth/callback  로그인 복귀 지점
    /logout       로그아웃            /app          문제 풀이 화면 (로그인한 사람만)
"""
from __future__ import annotations

import html
import inspect
import os
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from starlette.requests import Request  # noqa: E402
from starlette.responses import HTMLResponse, PlainTextResponse, RedirectResponse  # noqa: E402

from app import auth  # noqa: E402

PAGE = """<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>수학 AI 튜터</title>
<style>
body{{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
background:linear-gradient(135deg,#4338ca,#0ea5e9);font-family:system-ui,-apple-system,"Malgun Gothic",sans-serif;color:#1f2937}}
.card{{background:#fff;border-radius:24px;padding:36px 28px;max-width:360px;width:calc(100% - 40px);text-align:center;box-shadow:0 20px 50px rgba(0,0,0,.25)}}
h1{{margin:0 0 6px;font-size:1.6rem}} p{{line-height:1.6;margin:10px 0}} .sub{{color:#6b7280;font-size:.92rem}}
a.btn{{display:block;margin-top:22px;padding:15px;border-radius:14px;background:#4f46e5;color:#fff;text-decoration:none;font-weight:700;font-size:1.05rem}}
.err{{color:#b91c1c;font-weight:600}}
</style></head><body><div class="card">{body}</div></body></html>"""


def page(body: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(PAGE.format(body=body), status_code=status)


def build_routes(cfg: auth.Config, http=auth.http_json) -> list[tuple[str, object]]:
    """(경로, 처리 함수) 목록. 함수는 Request 를 받아 응답을 돌려준다."""

    base_host = urllib.parse.urlparse(cfg.base_url).netloc

    def current(request: Request):
        return auth.user_from_cookies(request.cookies, cfg.secret)

    base_name = base_host.split(":")[0]
    LOCAL = {"localhost", "127.0.0.1"}

    def wrong_host(request: Request):
        """내 PC 에서 localhost 대신 127.0.0.1 로(또는 반대로) 접속하면 쿠키가 갈라져 로그인이 깨진다 -> 정식 주소로 돌려보냄.
        배포(https 도메인) 환경에서는 프록시 때문에 Host 가 달라 보일 수 있으므로 이 처리를 하지 않는다."""
        h = (request.headers.get("host") or "").split(":")[0]
        if base_name in LOCAL and h in LOCAL and h != base_name:
            return RedirectResponse(cfg.base_url + request.url.path, status_code=303)
        return None

    async def home(request: Request):
        if wrong_host(request):
            return wrong_host(request)
        return RedirectResponse("/app" if current(request) else "/login", status_code=303)

    async def login(request: Request):
        if wrong_host(request):
            return wrong_host(request)
        if current(request):
            return RedirectResponse("/app", status_code=303)
        # 허깅페이스 화면(액자) 안에서 열렸을 때 구글이 로그인을 막으므로, 눌렀을 때 액자를 벗어나 전체 창으로 이동한다.
        return page('<h1>🧮 수학 AI 튜터</h1><p>안녕! 학교에서 등록한<br><b>구글 계정</b>으로 들어와.</p>'
                    '<a class="btn" target="_top" href="/login/start">Google로 로그인</a>'
                    '<p class="sub">등록되지 않은 계정은 들어올 수 없어요.</p>'
                    '<p class="sub">로그인 화면이 안 열리면 주소창에<br><b>' + html.escape(base_host) + '</b><br>을 직접 입력하세요.</p>')

    async def login_start(request: Request):
        if wrong_host(request):
            return wrong_host(request)
        verifier, challenge = auth.make_pkce()
        resp = RedirectResponse(auth.authorize_url(cfg, challenge), status_code=303)
        resp.set_cookie(auth.PKCE_COOKIE, auth.sign({"v": verifier}, cfg.secret, auth.PKCE_TTL),
                        max_age=auth.PKCE_TTL, httponly=True, samesite="lax", secure=cfg.secure_cookie, path="/")
        return resp

    def fail(reason: str, why: str = "", request: Request | None = None):
        # 서버 창에만 남기는 진단 줄 (이메일·키는 적지 않음)
        host = request.headers.get("host") if request is not None else ""
        print(f"[로그인 거절] 사유={why or 'unknown'} 접속주소={host}", flush=True)
        resp = page('<h1>로그인할 수 없어요</h1><p class="err">%s</p>'
                    '<a class="btn" target="_top" href="/login">처음으로</a>' % html.escape(reason), 403)
        resp.delete_cookie(auth.PKCE_COOKIE, path="/")
        return resp

    async def callback(request: Request):
        q = request.query_params
        if q.get("error") or q.get("error_description"):
            # 명단에 없으면 Supabase 가 가입 단계에서 거절하고 '가입 중 오류'로 알려 준다
            return fail("허용 명단에 없는 계정이거나 로그인이 취소됐어요. 선생님께 등록을 요청해 주세요.",
                        "provider_error:" + str(q.get("error_code") or q.get("error") or ""), request)
        code = q.get("code")
        pk = auth.verify(request.cookies.get(auth.PKCE_COOKIE), cfg.secret)
        if not code or not pk or not pk.get("v"):
            why = ("code_missing" if not code else
                   "pkce_cookie_missing" if not request.cookies.get(auth.PKCE_COOKIE) else "pkce_cookie_invalid_or_expired")
            return fail("로그인 시간이 지났거나 잘못된 접근이에요. 처음부터 다시 시도해 주세요.", why, request)
        try:
            user = auth.login_user(cfg, code, pk["v"], http)
        except auth.AuthError as e:
            return fail(e.reason, e.code, request)
        resp = RedirectResponse("/app", status_code=303)
        resp.set_cookie(auth.SESSION_COOKIE, auth.sign(user, cfg.secret, auth.SESSION_TTL),
                        max_age=auth.SESSION_TTL, httponly=True, samesite="lax", secure=cfg.secure_cookie, path="/")
        resp.delete_cookie(auth.PKCE_COOKIE, path="/")
        return resp

    async def logout(request: Request):
        resp = RedirectResponse("/login", status_code=303)
        resp.delete_cookie(auth.SESSION_COOKIE, path="/")
        resp.delete_cookie(auth.PKCE_COOKIE, path="/")
        return resp

    async def healthz(request: Request):
        return PlainTextResponse("ok")

    return [("/", home), ("/login", login), ("/login/start", login_start),
            ("/auth/callback", callback), ("/logout", logout), ("/healthz", healthz)]


class Guard:
    """/app 아래는 로그인한 사람만. 아니면 /login 으로 돌려보낸다. (순수 ASGI 라서 Gradio 의 실시간 통신을 방해하지 않음)"""

    PROTECTED = ("/app", "/me", "/teacher", "/admin")        # 로그인 필요한 곳 (각 화면의 역할 확인은 화면이 따로 함)

    def __init__(self, app, secret: str, protect=None):
        if protect is None:
            protect = self.PROTECTED
        self.app, self.secret = app, secret
        self.protect = (protect,) if isinstance(protect, str) else tuple(protect)

    def guarded(self, path: str) -> bool:
        return any(path == p or path.startswith(p + "/") for p in self.protect)

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket") and self.guarded(scope["path"]):
            if not auth.user_from_cookies(Request(scope).cookies, self.secret):
                if scope["type"] == "http":
                    await RedirectResponse("/login", status_code=303)(scope, receive, send)
                else:
                    await send({"type": "websocket.close", "code": 1008})
                return
        await self.app(scope, receive, send)


def create_app():
    from app import demo
    if demo.enabled():                                  # 체험 모드: Supabase·구글 없이 가상 학교로 (app/demo.py)
        cfg = demo.setup()
    else:
        cfg = auth.Config.from_env()
        missing = cfg.problems()
        if missing:
            sys.exit("[중단] 환경변수가 필요합니다: " + ", ".join(missing))
    os.environ["TUTOR_AUTH"] = "on"                      # 화면(main.py)이 로그인 모드로 만들어지게 함
    os.environ["APP_SECRET"] = cfg.secret
    from fastapi import FastAPI
    import gradio as gr
    from app import main as ui

    n_hidden = ui.load_hidden()                         # 오류 신고로 숨긴 문항(db/008)을 학생 출제에서 뺀다
    if n_hidden:
        print(f"[오류 신고] 숨긴 문항 {n_hidden}개를 학생 출제에서 뺐어요.")
    app = FastAPI()
    if demo.enabled():
        for path, fn, methods in demo.routes(cfg, demo.db()):
            app.add_route(path, fn, methods=methods)
    else:
        for path, fn in build_routes(cfg):
            app.add_route(path, fn, methods=["GET"])
    from app import dashboards
    for path, fn, methods in dashboards.routes(cfg, store=ui.STORE if demo.enabled() else None,
                                               on_mentor_change=ui.clear_mentor_cache,
                                               question_pool=ui.TUTORS["student"].pool):
        app.add_route(path, fn, methods=methods)
    app.add_middleware(Guard, secret=cfg.secret)
    from app import network                              # 학교 와이파이에서만 (ALLOWED_NETWORKS 가 있을 때만 켜짐)
    nets, bad, hops = network.settings_from_env()
    if nets or bad:
        from app.store import Store
        grant_store = ui.STORE if demo.enabled() else Store(cfg)
        app.add_middleware(network.NetworkGuard, secret=cfg.secret, nets=nets, bad=bad, hops=hops,
                           grant_lookup=grant_store.remote_until)
        print(f"[접속 제한] 켜짐: 학교 주소 {len(nets)}개, 프록시 {hops}단" + (f", 읽지 못한 값 {len(bad)}개(학생·교사 막힘)" if bad else ""))
    extra = {k: v for k, v in ui.LAUNCH_CSS.items() if k in inspect.signature(gr.mount_gradio_app).parameters}
    return gr.mount_gradio_app(app, ui.demo, path="/app", **extra)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(create_app(), host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "7860")),
                proxy_headers=True, forwarded_allow_ips="*")      # 허깅페이스 같은 프록시 뒤에서 https 주소를 올바르게 인식
