"""관리자 '📅 학사 일정' (/admin/calendar, db/010_calendar_network.sql)

학교 연간 일정표에서 학생이 앱을 쓰지 않는 날(시험·방학·휴일·행사)을 CSV 로 올립니다.
  CSV 열: 시작일,종료일,구분,이름   (영문 머리글 start,end,kind,title 도 됨. 종료일을 비우면 하루)
  구분  : 시험(중간고사·기말고사) / 방학(여름방학·겨울방학) / 휴일(공휴일·대체공휴일·재량휴업일) / 행사
  날짜  : 2026-10-05, 2026.10.5, 2026/10/05

구분과 관계없이 올린 날은 모두 '앱을 쓰지 않는 날'입니다. 목표 달성률의 분모(학교 오는 날), 연속일, 미접속 일수에서
빠집니다(app.store.is_school_day). 시험 기간은 통계 화면에 '시험'으로 따로 표시합니다. 토·일은 원래 빠지므로 집계에서 세지 않습니다.

순서: 파일 올리기 -> 미리보기(저장 안 함) -> '이대로 저장'. 파일은 서버에 저장하지 않고 미리보기 표만 메모리에 10분 둡니다.
규칙: 관리자만. 모든 POST 는 같은 사이트 요청만.
"""
from __future__ import annotations

import csv
import io
import re
import secrets
import time
from datetime import date, timedelta

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import RedirectResponse

from app import auth
from app import roster as RO
from app.dashboards import esc, form_of, layout, same_site
from app.store import StoreError

KIND_KO = {"exam": "시험", "vacation": "방학", "holiday": "휴일", "event": "행사"}
KIND_COLOR = {"exam": "#fde68a", "vacation": "#bfdbfe", "holiday": "#fecaca", "event": "#ddd6fe"}
MAX_SPAN = 120                   # 한 줄의 기간 (일)
MAX_DAYS = 1000                  # 한 파일에서 만들어지는 날 수
PENDING: dict[str, tuple[str, list[dict], float]] = {}     # 미리보기 표 -> (관리자 id, 행, 만료 시각)
PENDING_TTL = 600

HEADERS = {"시작일": "start", "start": "start", "종료일": "end", "end": "end",
           "구분": "kind", "kind": "kind", "이름": "title", "title": "title", "내용": "title"}
DATE_RE = re.compile(r"^\s*(\d{4})\s*[-./]\s*(\d{1,2})\s*[-./]\s*(\d{1,2})\s*\.?\s*$")


def kind_of(word: str) -> str | None:
    w = (word or "").replace(" ", "").lower()
    if not w:
        return None
    if w in KIND_COLOR:
        return w
    if "시험" in w or "고사" in w or "평가" in w:
        return "exam"
    if "방학" in w:
        return "vacation"
    if "휴" in w:                                    # 휴일·공휴일·대체공휴일·재량휴업일·휴업
        return "holiday"
    if "행사" in w or "대회" in w or "축제" in w or "체험" in w or "수련" in w:
        return "event"
    return None


def to_date(text: str) -> date | None:
    m = DATE_RE.match(text or "")
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def _lines(text: str):
    """(행 번호, {start,end,kind,title}) 또는 머리글 문제."""
    rows = [r for r in csv.reader(io.StringIO((text or "").lstrip("﻿")))]
    if not rows:
        return None, []
    head = [HEADERS.get(h.strip().lower()) for h in rows[0]]
    if "start" not in head or "kind" not in head:
        return "첫 줄(머리글)에 시작일,종료일,구분,이름 이 있어야 해요.", []
    out = []
    for n, r in enumerate(rows[1:], 2):
        if not any((v or "").strip() for v in r):
            continue
        out.append((n, {k: (r[i] or "").strip() for i, k in enumerate(head) if k and i < len(r)}))
    return None, out


def parse_calendar(text: str) -> tuple[list[dict], list[str]]:
    """CSV -> ([{exception_date, kind, title}] 날짜순, 문제 목록). 문제가 하나라도 있으면 저장하지 않는다(화면이 막음).
    같은 날이 두 번 나오면 아래 줄이 이긴다."""
    bad_head, lines = _lines(text)
    if bad_head:
        return [], [bad_head]
    by: dict[str, dict] = {}
    problems: list[str] = []
    for n, r in lines:
        title = " ".join((r.get("title") or "").split())[:60]
        start = to_date(r.get("start", ""))
        end = to_date(r.get("end", "")) if r.get("end") else start
        kind = kind_of(r.get("kind", ""))
        if start is None or end is None:
            problems.append(f"{n}행({esc(title)}): 날짜를 읽을 수 없어요. 예: 2026-10-05")
            continue
        if end < start:
            problems.append(f"{n}행({esc(title)}): 종료일이 시작일보다 앞이에요.")
            continue
        if (end - start).days + 1 > MAX_SPAN:
            problems.append(f"{n}행({esc(title)}): 한 줄의 기간은 {MAX_SPAN}일까지예요.")
            continue
        if kind is None:
            problems.append(f"{n}행({esc(title)}): 구분은 시험·방학·휴일·행사 중 하나로 적어 주세요.")
            continue
        d = start
        while d <= end:
            by[d.isoformat()] = {"exception_date": d.isoformat(), "kind": kind, "title": title or KIND_KO[kind]}
            d += timedelta(days=1)
    if len(by) > MAX_DAYS:
        problems.append(f"한 번에 {MAX_DAYS}일까지 올릴 수 있어요.")
    return [by[k] for k in sorted(by)], problems


def overlaps(text: str) -> int:
    """여러 줄에 겹쳐 나온 날 수 (미리보기 안내용)."""
    _, lines = _lines(text)
    seen: dict[str, int] = {}
    for _n, r in lines:
        s = to_date(r.get("start", ""))
        e = to_date(r.get("end", "")) if r.get("end") else s
        if s is None or e is None or e < s or (e - s).days + 1 > MAX_SPAN:
            continue
        for i in range((e - s).days + 1):
            k = (s + timedelta(days=i)).isoformat()
            seen[k] = seen.get(k, 0) + 1
    return sum(1 for v in seen.values() if v > 1)


def ranges(rows: list[dict]) -> list[dict]:
    """이어진 날(같은 구분·이름)을 기간 하나로 묶는다."""
    out: list[dict] = []
    for r in sorted(rows, key=lambda r: r["exception_date"]):
        d = date.fromisoformat(r["exception_date"])
        last = out[-1] if out else None
        if (last and last["kind"] == r["kind"] and last["title"] == r["title"]
                and date.fromisoformat(last["end"]) + timedelta(days=1) == d):
            last["end"], last["days"] = r["exception_date"], last["days"] + 1
        else:
            out.append({"start": r["exception_date"], "end": r["exception_date"], "kind": r["kind"],
                        "title": r["title"], "days": 1})
    return out


def month_summary(rows: list[dict], months: list[str]) -> dict[str, dict[str, int]]:
    """{'2026-10': {'exam': 4, ...}} — 달마다 앱을 쓰지 않는 평일 수를 구분별로 (토·일은 원래 쉬는 날이라 세지 않음)."""
    out: dict[str, dict[str, int]] = {m: {} for m in months}
    for r in rows:
        m = r["exception_date"][:7]
        if m in out and date.fromisoformat(r["exception_date"]).weekday() < 5:
            out[m][r["kind"]] = out[m].get(r["kind"], 0) + 1
    return out


def summary_text(counts: dict[str, int]) -> str:
    """{'exam': 4, 'holiday': 1} -> '시험 4일 · 휴일 1일'"""
    return " · ".join(f"{KIND_KO[k]} {counts[k]}일" for k in KIND_KO if counts.get(k))


def chip(kind: str) -> str:
    return f'<span style="background:{KIND_COLOR.get(kind, "#eee")};border-radius:6px;padding:1px 6px">{KIND_KO.get(kind, kind)}</span>'


def range_table(rows: list[dict], limit: int = 200) -> str:
    rs = ranges(rows)
    if not rs:
        return '<p class="muted">올린 일정이 없어요.</p>'
    trs = "".join("<tr><td>" + r["start"] + ("" if r["end"] == r["start"] else " ~ " + r["end"]) + "</td><td>" + chip(r["kind"]) +
                  "</td><td>" + esc(r["title"]) + "</td><td>" + str(r["days"]) + "일</td></tr>" for r in rs[:limit])
    more = f'<p class="muted">… {len(rs) - limit}개 더 있어요.</p>' if len(rs) > limit else ""
    return ('<div class="scroll"><table><tr><th>기간</th><th>구분</th><th>이름</th><th>날 수</th></tr>' + trs + "</table></div>" + more)


MSG = {"saved": "📅 학사 일정을 저장했어요. 통계·달력에 바로 반영돼요.",
       "expired": "미리보기가 만료됐거나 찾을 수 없어요. 파일을 다시 올려 주세요.",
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

    def page(request: Request, user: dict, extra: str = ""):
        try:
            ready = store.calendar_ready()
            rows = store.calendar_rows()
        except StoreError:
            return layout("학사 일정", user, '<div class="card"><h1>앗!</h1><p>일정을 불러오지 못했어요. 잠시 뒤 다시 해 주세요.</p></div>', 503)
        need = ("" if ready else '<p class="bad">시험·방학 구분을 저장하려면 Supabase 에서 <code>db/010_calendar_network.sql</code> 을 '
                "한 번 실행해 주세요. (실행 전에 올린 날은 모두 '휴일'로 보여요)</p>")
        body = ('<h1>📅 학사 일정</h1><div class="card"><p>학교 연간 일정표에서 <b>학생이 앱을 쓰지 않는 날</b>(시험·방학·휴일·행사)을 올려요. '
                "올린 날은 모두 목표 달성률의 분모(학교 오는 날)·연속일·미접속 일수에서 빠지고, 통계 화면에 구분별로 표시돼요. "
                "토·일은 원래 빠지므로 적지 않아도 돼요.</p>" + need +
                '<form method="post" action="/admin/calendar/upload" enctype="multipart/form-data"><p>CSV 파일 '
                '<input type="file" name="file" accept=".csv"> <button>미리보기</button></p></form>'
                '<p class="muted">열: <code>시작일,종료일,구분,이름</code> · 종료일을 비우면 하루 · 구분은 시험/방학/휴일/행사 '
                "(중간고사·기말고사·여름방학·대체공휴일·재량휴업일처럼 적어도 돼요) · 엑셀에서 저장한 CSV(CP949)도 돼요.</p>"
                '<pre>시작일,종료일,구분,이름\n2026-04-27,2026-04-30,시험,1학기 중간고사\n2026-05-25,,휴일,대체공휴일\n'
                "2026-07-20,2026-08-16,방학,여름방학</pre>" + extra + "</div>"
                '<div class="card"><h2>지금 저장된 일정 (' + str(len(rows)) + "일)</h2>" + range_table(rows) + "</div>")
        flash = request.query_params.get("msg")
        if flash in MSG:
            body = '<div class="msg">' + MSG[flash] + "</div>" + body
        return layout("학사 일정", user, body)

    def page_get(request: Request):
        user, denied = admin_of(request)
        return denied or page(request, user)

    async def upload(request: Request):
        user, denied = post_guard(request)
        if denied:
            return denied
        form = await request.form()
        up = form.get("file")
        if up is None or isinstance(up, str) or not getattr(up, "filename", ""):
            return page(request, user, '<div class="msg">CSV 파일을 골라 주세요.</div>')
        data = await up.read(RO.MAX_BYTES + 1)
        if len(data) > RO.MAX_BYTES:
            return page(request, user, '<p class="bad">파일이 너무 커요(1MB 까지).</p>')
        try:
            text = RO.decode_csv(data)
        except ValueError as e:
            return page(request, user, '<p class="bad">' + esc(str(e)) + "</p>")
        rows, problems = parse_calendar(text)
        out = '<div class="card"><h2>미리보기</h2><p>' + str(len(rows)) + "일"
        if rows:
            out += " (" + rows[0]["exception_date"] + " ~ " + rows[-1]["exception_date"] + ")"
        n_over = overlaps(text)
        out += "</p>" + (f'<p class="muted">여러 줄에 겹친 날 {n_over}일은 아래 줄의 구분·이름을 따라요.</p>' if n_over else "")
        out += range_table(rows)
        if problems or not rows:
            out += ('<p class="bad">고칠 곳이 있어 저장하지 않았어요. CSV 를 고친 뒤 다시 올려 주세요.</p><ul>' +
                    "".join("<li>" + p + "</li>" for p in (problems or ["올릴 날이 없어요."])[:50]) + "</ul></div>")
            return page(request, user, out)
        now = time.time()
        for k in [k for k, v in PENDING.items() if v[2] < now]:
            PENDING.pop(k, None)
        token = secrets.token_urlsafe(16)
        PENDING[token] = (user["uid"], rows, now + PENDING_TTL)
        out += ('<form method="post" action="/admin/calendar/apply"><input type="hidden" name="token" value="' + token + '">'
                '<p><label><input type="checkbox" name="replace"> 기존 일정을 모두 지우고 이 파일로 바꾸기</label> '
                '<span class="muted">(체크하지 않으면 같은 날짜만 바꾸고 나머지는 그대로 둬요)</span></p>'
                "<button>✅ 이대로 저장</button></form>"
                '<p class="muted">10분 안에 눌러 주세요. 파일은 서버에 저장하지 않아요.</p></div>')
        return page(request, user, out)

    async def apply(request: Request):
        user, denied = post_guard(request)
        if denied:
            return denied
        f = await form_of(request)
        tok = f.get("token") or ""
        item = PENDING.get(tok)
        if not item or item[0] != user["uid"] or item[2] < time.time():
            return RedirectResponse("/admin/calendar?msg=expired", status_code=303)
        PENDING.pop(tok, None)
        rows, replace = item[1], bool(f.get("replace"))
        try:
            ok = await run_in_threadpool(store.save_calendar, rows, replace)
        except StoreError:
            ok = False
        if not ok:
            return RedirectResponse("/admin/calendar?msg=fail", status_code=303)
        counts: dict[str, int] = {}
        for r in rows:
            counts[r["kind"]] = counts.get(r["kind"], 0) + 1
        store.audit(user["uid"], "calendar_upload", None, {"days": len(rows), "replace": replace, **counts})
        return RedirectResponse("/admin/calendar?msg=saved", status_code=303)

    return [("/admin/calendar", page_get, ["GET"]), ("/admin/calendar/upload", upload, ["POST"]),
            ("/admin/calendar/apply", apply, ["POST"])]
