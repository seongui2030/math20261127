"""관리자 '🏫 접속 제한' (/admin/network) — 학교 와이파이에서만 동작 (app/network.py, db/010).

  - 지금 설정(ALLOWED_NETWORKS·TRUSTED_PROXY_HOPS)과 '내 접속 IP'(프록시 경로 포함)를 보여 준다.
    학교 와이파이에서 이 화면을 열어 '학교 안' 으로 나오는지 확인한 뒤 학생에게 알린다.
  - 교사에게 학교 밖 접속을 허락한다: 오늘 하루 / 7일 / 날짜 지정(최대 90일). 기한이 지나면 저절로 효력 없음. 언제든 취소.
규칙: 관리자만. 모든 POST 는 같은 사이트 요청만. 감사 기록에는 이메일을 쓰지 않는다(일 수만).
"""
from __future__ import annotations

from datetime import datetime

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import RedirectResponse

from app import auth
from app import network as NW
from app.dashboards import esc, form_of, layout, same_site
from app.store import KST, StoreError, today_kst

MSG = {"granted": "외부 접속을 허락했어요. 1분 안에 적용돼요.", "revoked": "외부 접속 허락을 취소했어요. 1분 안에 적용돼요.",
       "bad": "허락하지 못했어요. 명단의 교사인지, 기한(오늘~90일 안)이 맞는지 확인해 주세요.",
       "fail": "저장하지 못했어요. 010 SQL 을 실행했는지 확인하고 잠시 뒤 다시 해 주세요."}


def routes(cfg: auth.Config, store) -> list[tuple[str, object, list[str]]]:

    def admin_of(request: Request):
        user = auth.user_from_cookies(request.cookies, cfg.secret)
        if not user:
            return None, RedirectResponse("/login", status_code=303)
        if user["role"] != "admin":
            return user, layout("권한 없음", user, '<div class="card"><h1>권한이 없어요</h1><p>이 화면은 볼 수 없어요.</p></div>', 403)
        return user, None

    def post_guard(request: Request):
        user, denied = admin_of(request)
        if denied is None and not same_site(request):
            denied = layout("권한 없음", user, '<div class="card"><h1>권한이 없어요</h1></div>', 403)
        return user, denied

    def go(key: str):
        return RedirectResponse("/admin/network?msg=" + key, status_code=303)

    def teachers() -> list[dict]:
        return [r for r in store.roster() if r["role"] == "teacher" and r.get("active")]

    def page(request: Request):
        user, denied = admin_of(request)
        if denied:
            return denied
        nets, bad, hops = NW.settings_from_env()
        on = bool(nets or bad)
        chain = NW.forwarded_chain(request.headers)
        peer = request.client.host if request.client else None
        ip = NW.client_ip(request.headers, peer, hops)
        is_in = NW.inside(ip, nets)
        if not on:
            status = ('<p>지금은 <b>꺼져 있어요</b>. 어디서나 접속할 수 있어요.</p>'
                      '<p class="muted">켜려면 Space → Settings → Variables 에 <code>ALLOWED_NETWORKS</code>(학교 공인 IP, 예: '
                      "<code>203.0.113.0/24</code>)를 넣고 다시 시작하세요. 학교 와이파이에서 이 화면을 열면 아래 '내 접속 IP' 가 "
                      "학교 공인 IP 예요.</p>")
        else:
            status = ("<p>켜져 있어요: 학생은 <b>학교 와이파이</b>에서만, 교사는 학교 안 또는 허락받은 기간에만, 관리자는 어디서나.</p>"
                      "<p>허용 주소: " + (", ".join("<code>" + esc(str(n)) + "</code>" for n in nets) or "(없음)") + "</p>" +
                      ('<p class="bad">읽지 못한 값: ' + ", ".join("<code>" + esc(b) + "</code>" for b in bad) +
                       " — 고칠 때까지 학생·교사는 들어올 수 없어요.</p>" if bad else ""))
        where = ("" if not on else (' · <b class="ok">학교 안</b>' if is_in else ' · <b class="bad">학교 밖</b>'))
        mine = ('<h2>내 접속 IP</h2><p><b>' + esc(ip or "알 수 없음") + "</b>" + where + "</p>"
                '<p class="muted">프록시 경로(X-Forwarded-For, 왼쪽=처음): ' +
                (" → ".join("<code>" + esc(x) + "</code>" for x in chain) if chain else "없음(프록시 없이 직접 연결)") +
                " · 믿는 프록시 수 TRUSTED_PROXY_HOPS=" + str(hops) +
                ". 학교 와이파이에서 연 '내 접속 IP' 가 학교 공인 IP 와 다르면, 경로에서 학교 IP 가 오른쪽에서 몇 번째인지 보고 "
                "그 수로 TRUSTED_PROXY_HOPS 를 맞추세요.</p>")
        try:
            grants = store.remote_grants()
            tlist = teachers()
        except StoreError:
            grants, tlist = {}, []
        now = datetime.now(KST)
        trs = []
        for t in tlist:
            e = esc(t["email"])
            g = grants.get(t["email"])
            live = g is not None and g > now
            state = ('<span class="ok">' + g.astimezone(KST).strftime("%m-%d %H:%M") + "까지</span>" if live
                     else ('<span class="muted">지남</span>' if g else '<span class="muted">없음</span>'))
            grant = ('<form class="inline" method="post" action="/admin/network/grant"><input type="hidden" name="email" value="' + e + '">'
                     '<select name="how"><option value="today">오늘 하루</option><option value="7">7일</option>'
                     '<option value="date">날짜 지정 →</option></select> <input type="date" name="until"> '
                     '<button class="sub">허락</button></form>')
            revoke = ('' if not g else '<form class="inline" method="post" action="/admin/network/revoke">'
                      '<input type="hidden" name="email" value="' + e + '"><button class="sub">취소</button></form>')
            cls = f"{t.get('grade')}-{t.get('class_no')}" if t.get("grade") else ""
            trs.append("<tr><td>" + esc(t.get("name") or "") + "</td><td>" + cls + "</td><td>" + state + "</td><td>" + grant + " " +
                       revoke + "</td></tr>")
        table = ('<div class="scroll"><table><tr><th>교사</th><th>학급</th><th>외부 접속</th><th>관리</th></tr>' +
                 ("".join(trs) or '<tr><td colspan="4">명단에 교사가 없어요</td></tr>') + "</table></div>")
        body = ('<h1>🏫 접속 제한 (학교 와이파이)</h1><div class="card">' + status + mine + "</div>"
                '<div class="card"><h2>교사 외부 접속 허락</h2>'
                '<p class="muted">학교 밖(집·출장)에서 써야 하는 교사에게만 기간을 정해 허락하세요. 기한(그날 23:59)이 지나면 저절로 막혀요. '
                "학생은 허락할 수 없어요. 허락하지 않아도 학교 안에서는 늘 쓸 수 있어요.</p>" + table + "</div>"
                '<p class="muted">한계: LTE·집 와이파이는 막혀요. 교육청 통합망처럼 여러 학교가 공인 IP 를 함께 쓰면 그 학교들도 학교 안으로 보여요. '
                "학교 공인 IP 가 바뀌면 다시 적어야 해요.</p>")
        flash = request.query_params.get("msg")
        if flash in MSG:
            body = '<div class="msg">' + MSG[flash] + "</div>" + body
        return layout("접속 제한", user, body)

    async def grant(request: Request):
        user, denied = post_guard(request)
        if denied:
            return denied
        f = await form_of(request)
        email = (f.get("email") or "").strip().lower()
        until = NW.grant_until(f.get("how") or "", f.get("until") or "", today_kst())
        try:
            ok_teacher = any(t["email"] == email for t in await run_in_threadpool(teachers))
        except StoreError:
            return go("fail")
        if not ok_teacher or until is None:
            return go("bad")
        try:
            ok = await run_in_threadpool(store.grant_remote, email, until, user["uid"])
        except StoreError:
            ok = False
        if not ok:
            return go("fail")
        NW.clear_cache()
        store.audit(user["uid"], "remote_grant", None, {"days": (until.date() - today_kst()).days + 1})
        return go("granted")

    async def revoke(request: Request):
        user, denied = post_guard(request)
        if denied:
            return denied
        f = await form_of(request)
        email = (f.get("email") or "").strip().lower()
        try:
            ok = await run_in_threadpool(store.revoke_remote, email) if email else False
        except StoreError:
            ok = False
        if not ok:
            return go("fail")
        NW.clear_cache()
        store.audit(user["uid"], "remote_revoke", None, {})
        return go("revoked")

    return [("/admin/network", page, ["GET"]), ("/admin/network/grant", grant, ["POST"]),
            ("/admin/network/revoke", revoke, ["POST"])]
