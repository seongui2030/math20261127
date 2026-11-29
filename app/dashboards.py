"""학생·교사·관리자 대시보드 (서버가 만드는 가벼운 HTML 쪽지 화면 — 휴대폰·패드에서도 잘 보임).

  /me                학생(누구나 자기 것): 이번 달 달력, 오늘 목표(3문제), 연속일
  /teacher           교사: 담임 학급 현황(오늘 달성, 며칠째 미접속, 반복 오답) / 관리자는 모든 학급
  /teacher/student   한 학생의 달력·반복 오답·상담 메모(쓰기)
  /admin             관리자: 전체 통계, 명단 보기, 활성/비활성, 역할 변경

규칙: 교사는 자기 담임 학급 학생만, 관리자는 전체. 모든 쓰기(POST)는 같은 사이트에서 보낸 요청만 받습니다.
"""
from __future__ import annotations

import html
import urllib.parse
from datetime import date, timedelta

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse

from app import auth
from app.store import (GOAL, first_day, Store, StoreError, class_today, daily_counts, month_cells, school_days_between,
                       stuck_items, streak, today_kst)

esc = html.escape
ROLE_KO = {"student": "학생", "teacher": "교사", "admin": "관리자"}
MSG = {"note_ok": "상담 메모를 저장했어요.", "note_bad": "상담 메모를 저장하지 못했어요. 사유를 적었는지 확인해 주세요.",
       "user_ok": "변경했어요.", "user_bad": "변경하지 못했어요.", "self": "자기 자신의 역할·상태는 바꿀 수 없어요."}

CSS = """
*{box-sizing:border-box} body{margin:0;background:#f3f4f6;color:#1f2937;font-family:system-ui,-apple-system,"Malgun Gothic",sans-serif}
nav{background:#4338ca;color:#fff;padding:10px 14px;display:flex;flex-wrap:wrap;gap:6px 16px;align-items:center}
nav a{color:#fff;text-decoration:none;font-weight:600;padding:6px 4px} nav .who{margin-left:auto;font-size:.9rem;opacity:.9}
main{max-width:960px;margin:0 auto;padding:16px} h1{font-size:1.4rem;margin:8px 0 14px} h2{font-size:1.1rem;margin:22px 0 8px}
.card{background:#fff;border-radius:16px;padding:16px;margin:12px 0;box-shadow:0 1px 3px rgba(0,0,0,.08)}
.kpis{display:flex;flex-wrap:wrap;gap:12px}.kpi{flex:1 1 140px;background:#fff;border-radius:16px;padding:14px;text-align:center;box-shadow:0 1px 3px rgba(0,0,0,.08)}
.kpi b{display:block;font-size:1.8rem;color:#4338ca}.kpi span{color:#6b7280;font-size:.88rem}
table{border-collapse:collapse;width:100%} th,td{padding:8px 6px;text-align:left;border-bottom:1px solid #e5e7eb;font-size:.95rem}
th{color:#6b7280;font-weight:600;font-size:.85rem} .scroll{overflow-x:auto}
.cal th,.cal td{text-align:center;border:1px solid #e5e7eb;width:14.28%;height:54px;vertical-align:top;padding:4px}
.cal td small{display:block;font-size:.7rem;color:#6b7280}
.done{background:#bbf7d0}.some{background:#fef9c3}.miss{background:#fee2e2}.off{background:#f3f4f6;color:#9ca3af}
.today{background:#e0e7ff;border:2px solid #4338ca!important}.future{color:#9ca3af}.empty{background:#fff}
.ok{color:#15803d;font-weight:700}.warn{color:#b45309;font-weight:700}.bad{color:#b91c1c;font-weight:700}
.msg{background:#e0e7ff;border-radius:12px;padding:10px 14px;margin:10px 0}
input,select,textarea,button{font:inherit;padding:8px 10px;border-radius:10px;border:1px solid #d1d5db;max-width:100%}
button{background:#4f46e5;color:#fff;border:0;font-weight:700;cursor:pointer} button.sub{background:#6b7280}
textarea{width:100%} form.inline{display:inline} .muted{color:#6b7280;font-size:.9rem} a{color:#4338ca}
.tag{display:inline-block;border-radius:999px;padding:2px 10px;font-size:.8rem;background:#e5e7eb}
"""


def layout(title: str, user: dict, body: str, status: int = 200) -> HTMLResponse:
    nav = ['<a href="/app">✏️ 문제 풀기</a>', '<a href="/me">📅 내 기록</a>']
    if user["role"] in ("teacher", "admin"):
        nav.append('<a href="/teacher">👩‍🏫 교사</a>')
    if user["role"] == "admin":
        nav.append('<a href="/admin">🛠️ 관리자</a>')
    who = esc(((user.get("label") or "") + " " + (user.get("name") or "")).strip()) + " (" + ROLE_KO.get(user["role"], "") + ") · <a href=\"/logout\">로그아웃</a>"
    page = ('<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1"><title>' + esc(title) +
            ' · 수학 AI 튜터</title><style>' + CSS + '</style></head><body><nav>' + "".join(nav) +
            '<span class="who">' + who + '</span></nav><main>' + body + '</main></body></html>')
    return HTMLResponse(page, status_code=status)


def calendar_html(weeks: list[list[dict]]) -> str:
    head = "".join("<th>" + d + "</th>" for d in "일월화수목금토")
    rows = []
    for w in weeks:
        cells = []
        for c in w:
            if c["state"] == "empty":
                cells.append('<td class="empty"></td>')
                continue
            extra = ("<small>" + str(c["n"]) + "문제</small>") if c["n"] else ""
            if c.get("title"):
                extra = "<small>" + esc(c["title"]) + "</small>"
            mark = "✅" if c["state"] == "done" else ""
            cells.append('<td class="' + c["state"] + '">' + str(c["day"]) + mark + extra + "</td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return '<div class="scroll"><table class="cal"><tr>' + head + "</tr>" + "".join(rows) + "</table></div>"


def legend() -> str:
    return ('<p class="muted"><span class="tag done">✅ 목표 달성</span> <span class="tag some">조금 풀었어요</span> '
            '<span class="tag miss">못 푼 날</span> <span class="tag off">쉬는 날</span></p>')


def parse_month(q: str | None, today: date) -> tuple[int, int]:
    try:
        y, m = (q or "").split("-")
        y, m = int(y), int(m)
        if 2000 <= y <= 2100 and 1 <= m <= 12:
            return y, m
    except ValueError:
        pass
    return today.year, today.month


def shift_month(y: int, m: int, k: int) -> tuple[int, int]:
    n = y * 12 + (m - 1) + k
    return n // 12, n % 12 + 1


def month_nav(base: str, y: int, m: int, extra: str = "") -> str:
    py, pm = shift_month(y, m, -1)
    ny, nm = shift_month(y, m, 1)
    return ('<p><a href="{b}?{e}m={py}-{pm:02d}">◀ 이전 달</a> &nbsp; <b>{y}년 {m}월</b> &nbsp; '
            '<a href="{b}?{e}m={ny}-{nm:02d}">다음 달 ▶</a></p>').format(b=base, e=extra, py=py, pm=pm, y=y, m=m, ny=ny, nm=nm)


def same_site(request: Request) -> bool:
    """다른 사이트에서 몰래 보낸 쓰기 요청을 막는다. (Origin 이 있으면 우리 주소와 같아야 함)"""
    origin = request.headers.get("origin")
    if not origin:
        return True
    host = request.headers.get("x-forwarded-host") or request.headers.get("host", "")
    return urllib.parse.urlparse(origin).netloc == host.split(",")[0].strip()


async def form_of(request: Request) -> dict:
    raw = (await request.body()).decode("utf-8", "replace")
    return {k: v[0] for k, v in urllib.parse.parse_qs(raw, keep_blank_values=True).items()}


def routes(cfg: auth.Config, store: Store | None = None) -> list[tuple[str, object, list[str]]]:
    store = store or Store(cfg)

    def user_of(request: Request):
        return auth.user_from_cookies(request.cookies, cfg.secret)

    def need_login():
        return RedirectResponse("/login", status_code=303)

    def sorry(user: dict, text: str = "지금은 기록을 불러오지 못했어요. 잠시 뒤 다시 시도해 주세요."):
        return layout("오류", user, '<div class="card"><h1>앗!</h1><p>' + esc(text) + "</p></div>", 503)

    def forbidden(user: dict):
        return layout("권한 없음", user, '<div class="card"><h1>권한이 없어요</h1><p>이 화면은 볼 수 없어요.</p></div>', 403)

    # ------------------------------------------------------------------ 학생
    def me(request: Request):
        user = user_of(request)
        if not user:
            return need_login()
        today = today_kst()
        y, m = parse_month(request.query_params.get("m"), today)
        try:
            rows = store.answers_of(user["uid"], date(y, m, 1) - timedelta(days=70))
            exc = store.exceptions()
        except StoreError:
            return sorry(user)
        daily = daily_counts(rows)
        t = daily.get(today.isoformat(), {"answered": 0, "correct": 0})
        left = max(0, GOAL - t["answered"])
        goal_txt = ('<span class="ok">오늘 목표 달성! 🎉</span>' if left == 0
                    else '<span class="warn">오늘 ' + str(left) + "문제만 더 풀면 목표 달성!</span>")
        month_total = sum(v["answered"] for k, v in daily.items() if k.startswith("{}-{:02d}".format(y, m)))
        month_days = sum(1 for k, v in daily.items() if k.startswith("{}-{:02d}".format(y, m)) and v["answered"] >= GOAL)
        body = ("<h1>📅 " + esc(user["name"] or "") + "의 기록</h1>"
                '<div class="kpis"><div class="kpi"><b>' + str(t["answered"]) + "/" + str(GOAL) + "</b><span>오늘 푼 문제</span></div>"
                '<div class="kpi"><b>' + str(streak(daily, today, exc)) + '일</b><span>연속 목표 달성</span></div>'
                '<div class="kpi"><b>' + str(month_days) + '일</b><span>이번 달 목표 달성일</span></div>'
                '<div class="kpi"><b>' + str(month_total) + '</b><span>이번 달 푼 문제</span></div></div>'
                '<div class="card"><p>' + goal_txt + "</p>" + month_nav("/me", y, m) +
                calendar_html(month_cells(daily, y, m, today, exc, since=first_day(rows) or date.max)) + legend() + "</div>")
        return layout("내 기록", user, body)

    # ------------------------------------------------------------------ 교사
    def teacher_scope(user: dict):
        classes = store.classes_for(user)
        return classes, store.students_of([c["id"] for c in classes])

    def label(c: dict) -> str:
        return "{}학년 {}반".format(c["grade"], c["class_no"])

    def teacher(request: Request):
        user = user_of(request)
        if not user:
            return need_login()
        if user["role"] not in ("teacher", "admin"):
            return forbidden(user)
        today = today_kst()
        try:
            classes, students = teacher_scope(user)
            if not classes:
                return layout("교사", user, '<div class="card"><h1>담임 학급이 없어요</h1>'
                              "<p>명단(교사 파일)에 학년·반이 적혀 있어야 학급이 연결돼요. 관리자에게 문의하세요.</p></div>")
            sel = request.query_params.get("c") or classes[0]["id"]
            cls = next((c for c in classes if c["id"] == sel), classes[0])
            mine = [s for s in students if s["class_id"] == cls["id"]]
            rows = store.answers_of_many([s["id"] for s in mine], today - timedelta(days=14))
            exc = store.exceptions()
            due = store.followups_due([s["id"] for s in mine], today)
        except StoreError:
            return sorry(user)
        stats = class_today(mine, rows, today, exc)
        met = sum(1 for s in stats if s["met"])
        started = sum(1 for s in stats if s["answered"] > 0)
        pending_n = sum(1 for s in stats if s["pending"])
        alerts = [s for s in stats if s["alert"]]
        stuck_n = sum(1 for s in stats if s["stuck"])
        tabs = " ".join('<a class="tag" href="/teacher?c={}">{}</a>'.format(esc(c["id"]), label(c)) for c in classes) \
            if len(classes) > 1 else ""
        trs = []
        for s in sorted(stats, key=lambda s: (not s["alert"], s["student_no"])):
            if s["pending"]:
                st = '<span class="muted">로그인 전</span>'
            elif s["met"]:
                st = '<span class="ok">✅ 달성</span>'
            elif s["answered"]:
                st = '<span class="warn">진행 중</span>'
            else:
                st = '<span class="bad">아직</span>'
            idle = ('<span class="bad">' + str(s["idle"]) + "일째 안 함</span>") if s["alert"] else (
                (str(s["idle"]) + "일") if s["idle"] else "-")
            stuck = ('<span class="warn">' + str(s["stuck"]) + "문항</span>") if s["stuck"] else "-"
            who = esc(s["name"]) if s["pending"] else ('<a href="/teacher/student?id=' + esc(s["id"]) + '">' + esc(s["name"]) + "</a>")
            trs.append("<tr><td>" + str(s["student_no"] or "") + "</td><td>" + who + "</td><td>" + st + "</td><td>" + str(s["answered"]) + "문제 / 정답 " +
                       str(s["correct"]) + "</td><td>" + idle + "</td><td>" + stuck + "</td><td>" + str(s["met_days"]) + "일</td></tr>")
        names = {s["id"]: s["name"] for s in mine}
        due_html = ""
        if due:
            items = "".join("<li>" + esc(names.get(d["student_id"], "?")) + " — " + esc(d["reason"]) + " (" + esc(str(d["follow_up_on"])) + ")</li>" for d in due)
            due_html = '<div class="card"><h2>📌 오늘까지 다시 만날 학생</h2><ul>' + items + "</ul></div>"
        body = ("<h1>👩‍🏫 " + label(cls) + " 현황 <span class=\"muted\">" + today.isoformat() + "</span></h1>" + tabs +
                '<div class="kpis"><div class="kpi"><b>' + str(met) + "/" + str(len(stats)) + "</b><span>오늘 목표 달성</span></div>"
                '<div class="kpi"><b>' + str(started) + '</b><span>오늘 시작한 학생</span></div>'
                '<div class="kpi"><b>' + str(len(alerts)) + '</b><span>3일 이상 미접속</span></div>'
                '<div class="kpi"><b>' + str(pending_n) + '</b><span>아직 로그인 전</span></div>'
                '<div class="kpi"><b>' + str(stuck_n) + '</b><span>반복 오답이 있는 학생</span></div></div>' + due_html +
                '<div class="card scroll"><table><tr><th>번호</th><th>이름</th><th>오늘</th><th>푼 문제</th><th>미접속(평일)</th>'
                "<th>반복 오답</th><th>최근 14일 달성</th></tr>" + "".join(trs) + "</table>"
                '<p class="muted">반복 오답 = 같은 문항을 2번 이상 틀렸고 아직 맞히지 못한 문항. 이름을 누르면 달력과 상담 메모가 열려요.</p></div>')
        return layout("교사", user, body)

    def teacher_student(request: Request):
        user = user_of(request)
        if not user:
            return need_login()
        if user["role"] not in ("teacher", "admin"):
            return forbidden(user)
        sid = request.query_params.get("id", "")
        today = today_kst()
        y, m = parse_month(request.query_params.get("m"), today)
        try:
            _classes, students = teacher_scope(user)
            stu = next((s for s in students if s["id"] == sid), None)
            if not stu or stu.get("pending"):
                return forbidden(user)
            rows = store.answers_of(sid, date(y, m, 1) - timedelta(days=70))
            exc = store.exceptions()
            notes = store.notes_of(sid)
        except StoreError:
            return sorry(user)
        daily = daily_counts(rows)
        stuck = stuck_items([dict(r, student_id=sid) for r in rows])
        units: dict[str, list] = {}
        for r in rows:
            u = units.setdefault(r["unit_id"], [0, 0])
            u[0] += 1
            u[1] += 1 if r["correct"] else 0
        unit_rows = "".join("<tr><td>" + esc(k) + "</td><td>" + str(v[0]) + "</td><td>" + str(v[1]) + "</td></tr>"
                            for k, v in sorted(units.items(), key=lambda kv: -kv[1][0])[:10]) or '<tr><td colspan="3">기록 없음</td></tr>'
        stuck_html = ("<ul>" + "".join("<li><code>" + esc(q) + "</code> — " + str(n) + "번 틀림</li>" for (_s, q), n in stuck.items()) + "</ul>") \
            if stuck else "<p>없어요 👍</p>"
        note_rows = "".join("<tr><td>" + esc(str(n["created_at"])[:10]) + "</td><td>" + esc(n["reason"]) + "</td><td>" +
                            esc(n.get("note") or "") + "</td><td>" + esc(str(n.get("follow_up_on") or "")) + "</td></tr>"
                            for n in notes) or '<tr><td colspan="4">아직 메모가 없어요</td></tr>'
        body = ('<p><a href="/teacher">← 학급 현황</a></p><h1>' + esc(stu["name"]) + " 학생</h1>"
                '<div class="card"><p>연속 목표 달성 <b>' + str(streak(daily, today, exc)) + "일</b></p>" +
                month_nav("/teacher/student", y, m, "id=" + urllib.parse.quote(sid) + "&amp;") +
                calendar_html(month_cells(daily, y, m, today, exc, since=first_day(rows) or date.max)) + legend() + "</div>"
                '<div class="card"><h2>반복 오답 문항</h2>' + stuck_html + "</div>"
                '<div class="card scroll"><h2>최근 풀이한 단원 (최근 약 10주)</h2><table><tr><th>단원</th><th>푼 횟수</th><th>정답</th></tr>' +
                unit_rows + "</table></div>"
                '<div class="card"><h2>📝 상담 메모</h2>'
                '<form method="post" action="/teacher/note"><input type="hidden" name="student_id" value="' + esc(sid) + '">'
                '<p><input name="reason" placeholder="사유 (예: 3일째 미접속, 같은 문제 반복 오답)" required style="width:100%"></p>'
                '<p><textarea name="note" rows="3" placeholder="상담 내용·약속 (선택)"></textarea></p>'
                '<p>다시 만날 날 (선택) <input type="date" name="follow_up_on"> <button>저장</button></p></form>'
                '<div class="scroll"><table><tr><th>날짜</th><th>사유</th><th>내용</th><th>다시 만날 날</th></tr>' + note_rows + "</table></div></div>")
        flash = request.query_params.get("msg")
        if flash in MSG:
            body = '<div class="msg">' + MSG[flash] + "</div>" + body
        return layout("학생", user, body)

    async def teacher_note(request: Request):
        user = user_of(request)
        if not user:
            return need_login()
        if user["role"] not in ("teacher", "admin") or not same_site(request):
            return forbidden(user)
        f = await form_of(request)
        sid = f.get("student_id", "")
        back = "/teacher/student?id=" + urllib.parse.quote(sid) + "&msg="

        def work():
            _c, students = teacher_scope(user)
            if not any(s["id"] == sid for s in students):
                return None
            reason = (f.get("reason") or "").strip()[:200]
            if not reason:
                return False
            fu = (f.get("follow_up_on") or "").strip() or None
            if fu:
                try:
                    date.fromisoformat(fu)
                except ValueError:
                    fu = None
            return store.add_note(sid, user["uid"], reason, (f.get("note") or "").strip()[:2000], fu)
        try:
            res = await run_in_threadpool(work)
        except StoreError:
            return sorry(user)
        if res is None:
            return forbidden(user)
        return RedirectResponse(back + ("note_ok" if res else "note_bad"), status_code=303)

    # ------------------------------------------------------------------ 관리자
    def admin(request: Request):
        user = user_of(request)
        if not user:
            return need_login()
        if user["role"] != "admin":
            return forbidden(user)
        today = today_kst()
        q = request.query_params
        try:
            roster = store.roster()
            classes = store.classes_for(user)
            students = store.students_of([c["id"] for c in classes])
            rows = store.answers_all(today - timedelta(days=7))
            exc = store.exceptions()
        except StoreError:
            return sorry(user)
        counts = {r: sum(1 for x in roster if x["role"] == r and x["active"]) for r in ROLE_KO}
        by_day = daily_counts([dict(r, student_id=r["student_id"]) for r in rows])
        per_student: dict[str, dict] = {}
        for r in rows:
            per_student.setdefault(r["student_id"], []).append(r)
        today_students = {sid for sid, rs in per_student.items() if any(str(x["day"]) == today.isoformat() and x["phase"] != "retry" for x in rs)}
        met_today = sum(1 for sid, rs in per_student.items()
                        if sum(1 for x in rs if str(x["day"]) == today.isoformat() and x["phase"] != "retry") >= GOAL)
        week_active = len(per_student)
        sd = school_days_between(today - timedelta(days=6), today, exc)
        cls_rows = []
        cname = {c["id"]: label(c) for c in classes}
        for c in classes:
            mine = [s for s in students if s["class_id"] == c["id"]]
            ids = {s["id"] for s in mine}
            cls_rows.append("<tr><td>" + label(c) + "</td><td>" + str(len(mine)) + "</td><td>" +
                            str(sum(1 for i in ids if i in today_students)) + "</td><td>" +
                            str(sum(1 for i in ids if i in per_student)) + "</td></tr>")
        total_today = by_day.get(today.isoformat(), {"answered": 0})["answered"]
        # 명단 필터
        role = q.get("role") or "teacher"
        text = (q.get("q") or "").strip().lower()
        shown = [x for x in roster if (role == "all" or x["role"] == role)
                 and (not q.get("grade") or str(x.get("grade")) == q.get("grade"))
                 and (not q.get("class_no") or str(x.get("class_no")) == q.get("class_no"))
                 and (not text or text in x["email"] or text in (x.get("name") or "").lower())]
        trs = []
        for x in shown[:200]:
            e = esc(x["email"])
            me_row = x["email"] == user["email"]
            opts = "".join('<option value="role_{r}"{s}>{k}</option>'.format(r=r, k=k, s=" selected" if r == x["role"] else "")
                           for r, k in ROLE_KO.items())
            act = "deactivate" if x["active"] else "activate"
            btn = "" if me_row else (
                '<form class="inline" method="post" action="/admin/user"><input type="hidden" name="email" value="' + e + '">'
                '<select name="action">' + opts + '</select> <button class="sub">역할 변경</button></form> '
                '<form class="inline" method="post" action="/admin/user"><input type="hidden" name="email" value="' + e + '">'
                '<input type="hidden" name="action" value="' + act + '"><button class="sub">' +
                ("비활성" if x["active"] else "다시 활성") + "</button></form>")
            cls = (str(x.get("grade") or "") + "-" + str(x.get("class_no") or "") + ("-" + str(x["student_no"]) if x.get("student_no") else "")) if x.get("grade") else ""
            trs.append("<tr><td>" + esc(x.get("name") or "") + "</td><td>" + e + "</td><td>" + ROLE_KO.get(x["role"], "") +
                       "</td><td>" + cls + "</td><td>" + ("사용" if x["active"] else '<span class="bad">비활성</span>') +
                       "</td><td>" + (btn or '<span class="muted">(나)</span>') + "</td></tr>")
        flt = ('<form method="get" action="/admin"><select name="role">' +
               "".join('<option value="{v}"{s}>{k}</option>'.format(v=v, k=k, s=" selected" if v == role else "")
                       for v, k in [("teacher", "교사"), ("admin", "관리자"), ("student", "학생"), ("all", "전체")]) +
               '</select> 학년 <input name="grade" size="2" value="' + esc(q.get("grade") or "") + '"> 반 <input name="class_no" size="2" value="' +
               esc(q.get("class_no") or "") + '"> 검색 <input name="q" value="' + esc(q.get("q") or "") + '"> <button>보기</button></form>')
        body = ("<h1>🛠️ 관리자 <span class=\"muted\">" + today.isoformat() + "</span></h1>"
                '<div class="kpis"><div class="kpi"><b>' + str(counts["student"]) + "</b><span>학생(활성)</span></div>"
                '<div class="kpi"><b>' + str(counts["teacher"]) + "</b><span>교사</span></div>"
                '<div class="kpi"><b>' + str(len(today_students)) + "</b><span>오늘 푼 학생</span></div>"
                '<div class="kpi"><b>' + str(met_today) + "</b><span>오늘 목표 달성</span></div>"
                '<div class="kpi"><b>' + str(total_today) + "</b><span>오늘 푼 문제</span></div>"
                '<div class="kpi"><b>' + str(week_active) + "</b><span>최근 7일 참여 학생 (평일 " + str(sd) + "일)</span></div></div>"
                '<div class="card scroll"><h2>학급별 참여</h2><table><tr><th>학급</th><th>학생 수</th><th>오늘 푼 학생</th><th>7일 내 참여</th></tr>' +
                ("".join(cls_rows) or '<tr><td colspan="4">학급이 없어요</td></tr>') + "</table></div>"
                '<div class="card"><h2>명단 관리</h2>' + flt +
                '<p class="muted">역할을 바꾸면 그 사람이 <b>다시 로그인할 때</b> 적용돼요. 비활성으로 두면 새로 가입할 수 없어요(이미 가입한 사람은 로그인 가능). '
                "표시는 최대 200명.</p>"
                '<div class="scroll"><table><tr><th>이름</th><th>이메일</th><th>역할</th><th>학년-반-번</th><th>상태</th><th>관리</th></tr>' +
                "".join(trs) + "</table></div></div>")
        flash = q.get("msg")
        if flash in MSG:
            body = '<div class="msg">' + MSG[flash] + "</div>" + body
        return layout("관리자", user, body)

    async def admin_user(request: Request):
        user = user_of(request)
        if not user:
            return need_login()
        if user["role"] != "admin" or not same_site(request):
            return forbidden(user)
        f = await form_of(request)
        email = (f.get("email") or "").strip().lower()
        action = f.get("action") or ""
        if not email or email == user["email"]:
            return RedirectResponse("/admin?msg=self", status_code=303)

        def work():
            if action in ("activate", "deactivate"):
                return store.set_active(email, action == "activate")
            if action.startswith("role_") and action[5:] in ROLE_KO:
                return store.set_role(email, action[5:])
            return False
        try:
            ok = await run_in_threadpool(work)
        except StoreError:
            return sorry(user)
        return RedirectResponse("/admin?msg=" + ("user_ok" if ok else "user_bad"), status_code=303)

    return [("/me", me, ["GET"]), ("/teacher", teacher, ["GET"]), ("/teacher/student", teacher_student, ["GET"]),
            ("/teacher/note", teacher_note, ["POST"]), ("/admin", admin, ["GET"]), ("/admin/user", admin_user, ["POST"])]
