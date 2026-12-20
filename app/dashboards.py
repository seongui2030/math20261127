"""학생·교사·관리자 대시보드 (서버가 만드는 가벼운 HTML 쪽지 화면 — 휴대폰·패드에서도 잘 보임).

  /me                학생(누구나 자기 것): 이번 달 달력, 오늘 목표(3문제), 연속일
  /teacher           교사: 담임 학급 현황(오늘 달성, 며칠째 미접속, 반복 오답) / 관리자는 모든 학급
  /teacher/student   한 학생의 달력·반복 오답·상담 메모(쓰기)
  /admin             관리자: 전체 통계, 명단 보기, 활성/비활성, 역할 변경

규칙: 교사는 자기 담임 학급 학생만, 관리자는 전체. 모든 쓰기(POST)는 같은 사이트에서 보낸 요청만 받습니다.
"""
from __future__ import annotations

import html
import base64
import csv
import io
import os
import re
import urllib.parse
import uuid
from datetime import date, timedelta

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse, Response

from app import auth
from app import belts as B
from app import meal as MEAL
from app import reports as R
from app.data_source import unit_names
from app.store import (GOAL, first_day, Store, StoreError, class_today, daily_counts, month_cells, school_days_between,
                       stuck_items, streak, today_kst)
from app.engine import grade, public_view
from app.images import load_stack
from app.tutor import break_sentences, fix_math

HISTORY_DAYS = 365          # 단원 띠는 최근 1년 기록으로 계산

esc = html.escape
ROLE_KO = {"student": "학생", "teacher": "교사", "admin": "관리자"}
MSG = {"note_ok": "상담 메모를 저장했어요.", "note_bad": "상담 메모를 저장하지 못했어요. 사유를 적었는지 확인해 주세요.",
       "user_ok": "변경했어요.", "user_bad": "변경하지 못했어요.", "self": "자기 자신의 역할·상태는 바꿀 수 없어요.",
       "mentor_on": "멘토 신청을 켰어요. 반복 오답으로 막힌 같은 반 친구 화면에 이름이 보여요. 🥋",
       "mentor_off": "멘토 신청을 껐어요.", "mentor_bad": "바꾸지 못했어요. 잠시 뒤 다시 해 주세요.",
       "class_on": "이 학급의 멘토 연결을 켰어요.", "class_off": "이 학급의 멘토 연결을 껐어요.",
       "stuck_wrong": "아직 해결되지 않았어요. 다시 생각해 보고 도전해 보세요.",
       "stuck_solved": "맞혔어요! 반복 오답 목록에서 해결된 문항을 정리했어요. 🥳",
       "stuck_bad": "문항을 다시 확인할 수 없어요. 반복 오답 목록에서 선택해 주세요.",
       "stuck_save_bad": "답을 기록하지 못했어요. 해결 상태를 변경하지 않았습니다. 잠시 뒤 다시 시도해 주세요.",
       "mentor_logged": "🙏 고마워요! 배운 친구를 기록했어요. 가르친 친구의 멘토 단이 올라가요.",
       "mentor_pick": "배운 친구를 아래 멘토 중에서 골라 주세요.",
       "mentor_log_bad": "기록하지 못했어요. 잠시 뒤 다시 눌러 주세요.",
       "report_ok": "🙏 신고 고마워! 선생님이 확인할게.", "report_dup": "🙏 오늘 이미 신고한 문제예요. 고마워!",
       "report_limit": "오늘은 신고를 더 보낼 수 없어요(하루 10건). 선생님께 직접 알려 줘.",
       "report_bad": "어떤 오류인지 먼저 골라 줘.", "report_off": "지금은 신고 기능을 쓸 수 없어요.",
       "report_fail": "신고를 저장하지 못했어요. 잠시 뒤 다시 해 주세요.",
       "report_hidden": "🙏 신고 고마워! 이 문제는 확인할 때까지 잠시 숨겼어요. 반복 오답 목록에서도 빠져요.",
       "report_done": "처리했어요.", "report_action_bad": "처리하지 못했어요. 다시 확인해 주세요."}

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
.retry-link{display:inline-block;margin-top:8px;padding:8px 12px;border-radius:10px;background:#4f46e5;color:#fff;text-decoration:none;font-weight:700}
.question-body{font-size:14px;line-height:1.75;white-space:normal;overflow-wrap:anywhere}
.q-choice{display:block;margin:10px 0;font-size:14px;line-height:1.6}
.question-body .katex,.q-choice .katex{font-size:1.05em}
.question-body table{width:auto;margin:8px 0}.question-body th,.question-body td{border:1px solid #e5e7eb;font-size:14px;padding:4px 8px}
.belt-yellow{background:#fde68a}.belt-blue{background:#bfdbfe}.belt-black{background:#111827;color:#fff}.belt-black small{color:#e5e7eb}
.belt{display:inline-block;border-radius:999px;padding:2px 10px;font-size:.85rem;font-weight:700;white-space:nowrap}
.b-yellow{background:#fde68a}.b-blue{background:#bfdbfe}.b-black{background:#111827;color:#fff}.b-none{background:#e5e7eb;color:#6b7280}
.wn{display:inline-block;border-radius:999px;padding:1px 9px;font-weight:700;font-size:.9rem}
.wn-2{background:#ffedd5;color:#c2410c}.wn-3{background:#fee2e2;color:#b91c1c}.wn-5{background:#f3e8ff;color:#6b21a8}
.hot{color:#b91c1c;font-weight:700;font-size:.85rem;margin-left:6px}
li.just{background:#fef2f2;border-left:4px solid #dc2626;border-radius:8px;padding:6px 10px;margin:6px 0}
.mentor-box{background:#f0fdf4;border-radius:12px;padding:10px 14px;margin:10px 0;font-size:14px}
.cal td small.ev{border-radius:4px;padding:0 2px;color:#374151;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.k-info{background:#d1fae5}.k-exam{background:#fde68a}.k-vacation{background:#bfdbfe}.k-holiday{background:#fecaca}.k-event{background:#ddd6fe}
.meal{background:#fff8ed}.meal h2{margin:0 0 6px}.meal p{margin:4px 0}.meal summary{cursor:pointer;color:#6b7280;font-size:14px}.meal ul{margin:6px 0;padding-left:20px;font-size:14px}
details.report{margin:12px 0;font-size:14px}details.report summary{cursor:pointer;color:#6b7280;font-weight:600}
.report .q-choice{margin:6px 0}
"""


# 수식(KaTeX): 문제 풀기 화면(Gradio, app.main.LATEX)과 같은 구분 기호 4가지. 반복 오답 다시 풀기 화면에만 붙인다.
KATEX = "https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/"
KATEX_HEAD = ('<link rel="stylesheet" href="' + KATEX + 'katex.min.css">'
              '<script defer src="' + KATEX + 'katex.min.js"></script>'
              '<script defer src="' + KATEX + 'contrib/auto-render.min.js" onload="renderMathInElement(document.querySelector(\'main\'),'
              "{delimiters:[{left:'$$',right:'$$',display:true},{left:'$',right:'$',display:false},"
              r"{left:'\\[',right:'\\]',display:true},{left:'\\(',right:'\\)',display:false}],throwOnError:false})"
              '"></script>')

_MATH = re.compile(r"(\$\$.+?\$\$|\$[^$]+\$)", re.S)
_TABLE_SEP = re.compile(r"^\|?[\s:|-]+\|?$")


def _md_inline(s: str) -> str:
    """수식 밖 글: HTML 이스케이프 + 굵은 글씨(**…**)."""
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", esc(s))


def _md_table(lines: list[str]) -> str:
    rows = [ln.strip().strip("|").split("|") for ln in lines if not _TABLE_SEP.match(ln.strip())]
    if not rows:
        return ""
    head = "".join("<th>" + _md_inline(c.strip()) + "</th>" for c in rows[0])
    body = "".join("<tr>" + "".join("<td>" + _md_inline(c.strip()) + "</td>" for c in r) + "</tr>" for r in rows[1:])
    return '<div class="scroll"><table><tr>' + head + "</tr>" + body + "</table></div>"


_HTML_TABLE = re.compile(r"<table\b[^>]*>.*?</table\s*>", re.I | re.S)
_TABLE_TAG = re.compile(r"<(/?)(table|thead|tbody|tr|th|td)\b([^>]*)>", re.I)
_SPAN_ATTR = re.compile(r"\b(colspan|rowspan)\s*=\s*[\"']?(\d{1,2})[\"']?(?=[\s>/]|$)", re.I)


def _inline_math(s: str) -> str:
    """칸 속 글: 수식($…$)은 그대로(이스케이프만), 나머지는 _md_inline."""
    parts = _MATH.split(fix_math(s))
    return "".join(esc(p) if i % 2 else _md_inline(p) for i, p in enumerate(parts))


def _html_table(block: str) -> str:
    """문제 글 속 HTML 표를 허용 목록으로 다시 만든다: 태그는 table·thead·tbody·tr·th·td,
    속성은 colspan·rowspan(숫자 1~2자리)만. 칸 속 글과 그 밖의 태그(<script>, <img> 등)는 모두 글자로."""
    out, pos = [], 0
    for m in _TABLE_TAG.finditer(block):
        text = block[pos:m.start()]
        if text.strip():
            out.append(_inline_math(text.strip()))
        close, name, attrs = m.group(1), m.group(2).lower(), m.group(3)
        keep = "" if close else "".join(f' {a.lower()}="{int(v)}"' for a, v in _SPAN_ATTR.findall(attrs))
        out.append(f"<{close}{name}{keep}>")
        pos = m.end()
    return '<div class="scroll">' + "".join(out) + "</div>"


def md_html(text) -> str:
    """문항 글(마크다운 + LaTeX) -> 화면용 HTML. 문제 풀기 화면과 같이 fix_math·break_sentences 로 정리하고,
    수식($…$, $$…$$)은 그대로 두어 KaTeX 가 그리게 한다. 수식 밖 글은 이스케이프(굵은 글씨·줄바꿈·표만 변환).
    HTML 표(<table>…</table>)는 _html_table 로 허용한 태그·속성만 남겨 표로 보인다."""
    tables: list[str] = []

    def keep_table(m):
        tables.append(_html_table(m.group(0)))
        return "\n\x01" + str(len(tables) - 1) + "\x01\n"
    t = _HTML_TABLE.sub(keep_table, str(text or ""))
    t = break_sentences(fix_math(t))
    maths: list[str] = []

    def keep(m):
        maths.append(m.group(0))
        return "\x00" + str(len(maths) - 1) + "\x00"
    t = _MATH.sub(keep, t)
    out, lines, i = [], t.split("\n"), 0
    while i < len(lines):
        if lines[i].strip().startswith("|"):
            block = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                block.append(lines[i])
                i += 1
            out.append(_md_table(block))
            continue
        out.append(_md_inline(lines[i].rstrip()))
        i += 1
    h = re.sub(r"(<br>){3,}", "<br><br>", "<br>".join(out))
    h = re.sub("\x00(\\d+)\x00", lambda m: esc(maths[int(m.group(1))]), h)
    return re.sub("\x01(\\d+)\x01", lambda m: tables[int(m.group(1))], h)


def _demo_banner() -> str:
    """체험 모드(DEMO=on)일 때만 화면 위에 안내 한 줄."""
    if os.environ.get("DEMO", "").strip().lower() != "on":
        return ""
    from app import demo
    return '<p class="card" style="background:#fff4d6">' + esc(demo.BANNER) + "</p>"


def layout(title: str, user: dict, body: str, status: int = 200, math: bool = False) -> HTMLResponse:
    nav = ['<a href="/app">✏️ 문제 풀기</a>', '<a href="/me">📅 내 기록</a>']
    if user["role"] == "student":
        nav.append('<a href="/me/stuck">🔁 반복 오답</a>')
    if user["role"] in ("teacher", "admin"):
        nav.append('<a href="/teacher">👩‍🏫 교사</a>')
    if user["role"] == "admin":
        nav.append('<a href="/admin">🛠️ 관리자</a>')
        nav.append('<a href="/admin/stats">📊 통계</a>')
        nav.append('<a href="/admin/reports">🚩 오류 신고</a>')
        nav.append('<a href="/admin/calendar">📅 학사 일정</a>')
        nav.append('<a href="/admin/network">🏫 접속 제한</a>')
        nav.append('<a href="/admin/year">📦 학년도 전환</a>')
    who = esc(((user.get("label") or "") + " " + (user.get("name") or "")).strip()) + " (" + ROLE_KO.get(user["role"], "") + ") · <a href=\"/logout\">로그아웃</a>"
    page = ('<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1"><title>' + esc(title) +
            ' · 수학 AI 튜터</title><style>' + CSS + '</style>' + (KATEX_HEAD if math else "") + '</head><body><nav>' + "".join(nav) +
            '<span class="who">' + who + '</span></nav><main>' + _demo_banner() + body + '</main></body></html>')
    return HTMLResponse(page, status_code=status)


def with_meal(body: str) -> str:
    """오늘 점심 카드(app.meal)를 첫 제목(h1) 바로 아래에 넣는다. 급식이 없거나 설정이 없으면 그대로."""
    card = MEAL.today_card(today_kst())
    if not card:
        return body
    i = body.find("</h1>")
    return body[:i + 5] + card + body[i + 5:] if i >= 0 else card + body


def wrong_class(n: int) -> str:
    """반복 오답 누적 횟수 색: 2번 주황, 3~4번 빨강, 5번 이상 진한 보라."""
    return "wn-5" if n >= 5 else "wn-3" if n >= 3 else "wn-2"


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
            title = c.get("title") or ""
            if title:                                     # 학사 일정 이름: 칸에는 6글자, 전체는 손가락·마우스를 대면
                short = title if len(title) <= 6 else title[:6] + "…"
                extra += '<small class="ev k-' + esc(c.get("kind") or "info") + '">' + esc(short) + "</small>"
            belt = c.get("belt")
            mark = "🥋" if belt else ("✅" if c["state"] == "done" else "")
            cls = c["state"] + (" belt-" + belt if belt else "")
            tips = [title] if title else []
            if belt:
                tips.append("오늘의 띠: " + B.BELT_KO[belt])
            tip = (' title="' + esc(" · ".join(tips)) + '"') if tips else ""
            cells.append('<td class="' + cls + '"' + tip + ">" + str(c["day"]) + mark + extra + "</td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return '<div class="scroll"><table class="cal"><tr>' + head + "</tr>" + "".join(rows) + "</table></div>"


def legend() -> str:
    return ('<p class="muted">🥋 오늘의 띠: <span class="tag belt-yellow">노란띠 = 목표 ' + str(GOAL) + '문제 달성</span> '
            '<span class="tag belt-blue">파란띠 = 목표 달성 + 중 문제 ' + str(B.DAY_OK) + '개 이상 정답</span> '
            '<span class="tag belt-black">검은띠 = 목표 달성 + 상 문제 ' + str(B.DAY_OK) + '개 이상 정답</span><br>'
            '<span class="tag some">조금 풀었어요</span> <span class="tag miss">못 푼 날</span> <span class="tag off">쉬는 날</span></p>')


def belt_chip(belt: str | None, taught: int = 0) -> str:
    return '<span class="belt b-' + (belt or "none") + '">' + esc(B.belt_label(belt, taught)) + "</span>"


def unit_belt_table(rows: list[dict], taught: int = 0, active: set | None = None) -> str:
    """단원 띠 표 (새 문제 풀이 기준). 띠가 높은 단원부터."""
    info = B.student_belts(rows, active)
    if not info:
        return '<p class="muted">아직 푼 단원이 없어요. 문제를 풀면 단원마다 띠가 생겨요.</p>'
    names = unit_names()
    order = {None: 0, "yellow": 1, "blue": 2, "black": 3}
    trs = []
    for uid, v in sorted(info.items(), key=lambda kv: (-order[kv[1]["belt"]], -sum(x[0] for x in kv[1]["counts"].values()))):
        c = v["counts"]
        cell = lambda lv: "{}/{}".format(c[lv][1], c[lv][0]) if c[lv][0] else "-"
        trs.append("<tr><td>" + esc(names.get(uid, uid)) + "</td><td>" + belt_chip(v["belt"], taught) + "</td><td>" + cell("low") +
                   "</td><td>" + cell("mid") + "</td><td>" + cell("high") + '</td><td class="muted">' + esc(v["next"]) + "</td></tr>")
    return ('<div class="scroll"><table><tr><th>단원</th><th>띠</th><th>하 (맞힘/풂)</th><th>중</th><th>상</th><th>다음 단계</th></tr>' +
            "".join(trs) + "</table></div>"
            '<p class="muted">단원 띠: 그 난이도 문제를 ' + str(B.UNIT_MIN) + "개 이상 풀고 정답률 " + str(int(B.UNIT_RATE * 100)) +
            "% 이상이면 노란띠(하)·파란띠(중)·검은띠(상). 검은띠는 그 단원에 반복 오답이 없어야 해요. 다시 풀기는 세지 않아요.</p>")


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


async def form_values_of(request: Request) -> dict[str, list[str]]:
    raw = (await request.body()).decode("utf-8", "replace")
    return urllib.parse.parse_qs(raw, keep_blank_values=True)


def routes(cfg: auth.Config, store: Store | None = None, on_mentor_change=None, question_pool=None,
           report_send=None) -> list[tuple[str, object, list[str]]]:
    """report_send: 오류 신고 메일 보내는 함수(None 이면 reports.notify_async)."""
    store = store or Store(cfg)
    # 지금 학생에게 출제 중인 문항. 이 밖의(퇴역·비공개) 문항은 다시 풀 수 없으므로 반복 오답·단원 띠·교사 표에서 뺀다.
    def active_now():
        """요청마다 계산: 오류 신고로 숨긴 문항도 바로 빠지게."""
        return question_pool.active_ids() if question_pool is not None else None

    def user_of(request: Request):
        return auth.user_from_cookies(request.cookies, cfg.secret)

    def need_login():
        return RedirectResponse("/login", status_code=303)

    def sorry(user: dict, text: str = "지금은 기록을 불러오지 못했어요. 잠시 뒤 다시 시도해 주세요."):
        return layout("오류", user, '<div class="card"><h1>앗!</h1><p>' + esc(text) + "</p></div>", 503)

    def forbidden(user: dict):
        return layout("권한 없음", user, '<div class="card"><h1>권한이 없어요</h1><p>이 화면은 볼 수 없어요.</p></div>', 403)

    def student_or_forbidden(user: dict):
        return None if user.get("role") == "student" else forbidden(user)

    def stuck_rows(user: dict):
        since = today_kst() - timedelta(days=HISTORY_DAYS)
        rows = store.answers_of(user["uid"], since)
        stuck = stuck_items([dict(r, student_id=user["uid"]) for r in rows], active=active_now())
        return rows, stuck

    def question_figure(q: dict) -> str:
        v = public_view(q)
        paths = v.get("figure_paths") or ([v["figure_path"]] if v.get("figure_path") else [])
        if v.get("show_item_image") and v.get("item_image_path"):
            paths = [v["item_image_path"]]
        if not paths:
            return ""
        try:
            image = load_stack(paths)
            if image is None:
                return '<p class="muted">문제 그림을 불러오지 못했어요. 그림이 꼭 필요한 문항이면 선생님께 알려 주세요.</p>'
            buff = io.BytesIO()
            image.save(buff, format="PNG")
            encoded = base64.b64encode(buff.getvalue()).decode("ascii")
            return '<img alt="문제 그림" style="max-width:100%;height:auto" src="data:image/png;base64,' + encoded + '">'
        except Exception:
            return '<p class="muted">문제 그림을 표시하지 못했어요. 선생님께 알려 주세요.</p>'

    def stuck_list(request: Request):
        user = user_of(request)
        if not user:
            return need_login()
        denied = student_or_forbidden(user)
        if denied:
            return denied
        try:
            rows, stuck = stuck_rows(user)
        except StoreError:
            return sorry(user)
        latest = {}
        for r in rows:
            latest[r["qid"]] = r
        names = unit_names()
        hl = request.query_params.get("hl", "")
        hl = hl if (user["uid"], hl) in stuck else ""          # 내 미해결 문항일 때만 '방금 +1' 강조
        items = []
        for (_uid, qid), wrong_n in sorted(stuck.items(), key=lambda x: (latest.get(x[0][1], {}).get("unit_id", ""), x[0][1])):
            row = latest.get(qid, {})
            q = question_pool.by_id.get(qid) if question_pool is not None else None
            unit_id = row.get("unit_id") or (q or {}).get("unit_id", "")
            unit_name = names.get(unit_id, unit_id or "단원 미상")
            level = B.LEVEL_KO.get(row.get("level"), "난이도 미상")
            if q:
                action = ('<a class="retry-link" href="/me/stuck/question?qid=' + urllib.parse.quote(qid, safe="") + '">문제 보고 다시 풀기</a>')
            else:
                action = '<span class="muted">현재 다시 풀 수 있는 공개 문항이 아니에요. 선생님께 알려 주세요.</span>'
            just = qid == hl
            items.append(('<li class="just">' if just else '<li>') + '<b>' + esc(unit_name) + '</b> · ' + esc(level) +
                         ' · <span class="wn ' + wrong_class(wrong_n) + '">' + str(wrong_n) + '번 틀림</span>' +
                         ('<span class="hot">⬆ 방금 +1</span>' if just else '') + '<br>' + action + '</li>')
        content = ("<ul>" + "".join(items) + "</ul>" if items else
                   '<p class="ok">미해결 반복 오답을 모두 해결했어요! 🥳</p>')
        gone = len(stuck_items([dict(r, student_id=user["uid"]) for r in rows])) - len(stuck) if question_pool is not None else 0
        if gone > 0:
            content += ('<p class="muted">출제에서 빠진 문항 ' + str(gone) + '개는 다시 풀 수 없어서 목록에서 제외했어요. '
                        "(단원 띠에도 영향을 주지 않아요)</p>")
        body = ('<h1>🔁 반복 오답</h1><div class="card"><p>내가 아직 맞히지 못한 문항이에요. 문제를 다시 풀어 맞히면 이 목록에서 사라지고 단원 띠에도 반영됩니다.</p>' +
                content + '<p><a href="/me">← 내 기록</a></p></div>')
        flash = request.query_params.get("msg")
        if flash in MSG:
            body = '<div class="msg">' + MSG[flash] + "</div>" + body
        return layout("반복 오답", user, body)

    def stuck_question(request: Request):
        user = user_of(request)
        if not user:
            return need_login()
        denied = student_or_forbidden(user)
        if denied:
            return denied
        qid = request.query_params.get("qid", "")
        try:
            rows, stuck = stuck_rows(user)
        except StoreError:
            return sorry(user)
        if (user["uid"], qid) not in stuck:
            return layout("문항을 찾을 수 없음", user,
                          '<div class="card"><h1>문항을 다시 확인할 수 없어요.</h1><p><a href="/me/stuck">반복 오답 목록으로 돌아가기</a></p></div>', 404)
        q = question_pool.by_id.get(qid) if question_pool is not None else None
        if not q:
            return layout("공개 문항을 찾을 수 없음", user,
                          '<div class="card"><h1>현재 다시 풀 수 있는 공개 문항이 아니에요.</h1><p>선생님께 알려 주세요.</p><p><a href="/me/stuck">반복 오답 목록으로 돌아가기</a></p></div>', 404)
        v = public_view(q)
        stem = md_html(v.get("stem_md"))
        choices = v.get("choices") or []
        if v.get("qtype") == "multiple_choice":
            tag = "checkbox" if v.get("multi") else "radio"
            answer_controls = "".join('<label class="q-choice"><input type="' + tag + '" name="response" value="' +
                                       str(i) + '" required> ' + md_html(choice) + "</label>"
                                       for i, choice in enumerate(choices, 1))
            if v.get("multi"):
                answer_controls = answer_controls.replace(' required', '')
            if v.get("multi"):
                answer_controls += '<p class="muted">정답이 여러 개일 수 있어요. 해당하는 보기를 모두 고르세요.</p>'
        else:
            answer_controls = '<label>답 <input name="response" autocomplete="off" required></label>'
        body = ('<h1>🔁 반복 오답 다시 풀기</h1><div class="card"><p class="muted">' +
                esc(unit_names().get(q.get("unit_id", ""), q.get("unit_id", ""))) + " · 난이도 " +
                esc(B.LEVEL_KO.get(q.get("difficulty"), "미상")) + '</p>' +
                mentor_box(user, q, qid, request.query_params.get("msg") == "mentor_logged") +
                '<div class="question-body">' + stem + "</div>" +
                question_figure(q) + '<form method="post" action="/me/stuck/retry"><input type="hidden" name="qid" value="' +
                esc(qid) + '"><div class="card">' + answer_controls + '</div><button>답 제출</button></form>' +
                report_form(qid) + '<p><a href="/me/stuck">← 반복 오답 목록</a></p></div>')
        flash = request.query_params.get("msg")
        if flash in MSG:
            body = '<div class="msg">' + MSG[flash] + "</div>" + body
        return layout("반복 오답 재도전", user, body, math=True)

    async def stuck_retry(request: Request):
        user = user_of(request)
        if not user:
            return need_login()
        denied = student_or_forbidden(user)
        if denied:
            return denied
        if not same_site(request):
            return forbidden(user)
        form = await form_values_of(request)
        qid = (form.get("qid") or [""])[0]
        answers = form.get("response") or []
        response = answers if question_pool is not None and qid in question_pool.by_id and \
            public_view(question_pool.by_id[qid]).get("multi") \
            else (answers[0] if answers else "")
        try:
            rows, stuck = stuck_rows(user)
        except StoreError:
            return sorry(user)
        q = question_pool.by_id.get(qid) if question_pool is not None else None
        if (user["uid"], qid) not in stuck or not q:
            return RedirectResponse("/me/stuck?msg=stuck_bad", status_code=303)
        correct = grade(q, response)
        saved = store.log_answer(user["uid"], "stuck-" + uuid.uuid4().hex[:12], q["unit_id"], qid,
                                 "retry", q["difficulty"], correct, False)
        if not saved:
            return RedirectResponse("/me/stuck?msg=stuck_save_bad", status_code=303)
        if correct:
            return RedirectResponse("/me/stuck?msg=stuck_solved", status_code=303)
        return RedirectResponse("/me/stuck?msg=stuck_wrong&hl=" + urllib.parse.quote(qid, safe=""), status_code=303)

    # ------------------------------------------------------------------ 문항 오류 신고 (db/008)
    def reports_ready() -> bool:
        try:
            return bool(store.reports_ready())
        except Exception:
            return False

    def report_form(qid: str) -> str:
        if not reports_ready():
            return ""
        kinds = "".join('<label class="q-choice"><input type="radio" name="kind" value="' + k + '" required> ' + esc(v) + "</label>"
                        for k, v in R.KINDS.items())
        return ('<details class="report"><summary>🚩 문제에 오류가 있어요</summary>'
                '<form method="post" action="/me/stuck/report"><input type="hidden" name="qid" value="' + esc(qid) + '">'
                "<p>어떤 오류인가요?</p>" + kinds +
                '<p><input name="note" maxlength="' + str(R.NOTE_MAX) + '" placeholder="한 줄 설명 (선택) 예: 정답이 ③ 같아요" '
                'style="width:100%"></p><button class="sub">신고 보내기</button></form></details>')

    async def stuck_report(request: Request):
        user = user_of(request)
        if not user:
            return need_login()
        denied = student_or_forbidden(user)
        if denied:
            return denied
        if not same_site(request):
            return forbidden(user)
        f = await form_of(request)
        qid = f.get("qid", "")

        def work():
            _rows, stuck = stuck_rows(user)
            q = question_pool.by_id.get(qid) if question_pool is not None else None
            if (user["uid"], qid) not in stuck or not q:
                return None
            v = public_view(q)
            snap = {"stem": str(v.get("stem_md") or "")[:4000], "choices": list(v.get("choices") or []),
                    "figure_paths": list(v.get("figure_paths") or []), "answered": False,   # 정답·해설은 넣지 않음
                    "source": q.get("source") or "", "source_ref": q.get("source_ref") or ""}
            return R.submit_report(store, question_pool, user, qid, f.get("kind"), f.get("note", ""), "stuck", snap,
                                   send=report_send)
        try:
            res = await run_in_threadpool(work)
        except StoreError:
            res = {"code": "fail", "hidden": False}
        if res is None:
            return RedirectResponse("/me/stuck?msg=stuck_bad", status_code=303)
        if res["code"] == "ok" and res["hidden"]:
            return RedirectResponse("/me/stuck?msg=report_hidden", status_code=303)
        return RedirectResponse("/me/stuck/question?qid=" + urllib.parse.quote(qid, safe="") + "&msg=report_" + res["code"],
                                status_code=303)

    def admin_reports(request: Request):
        user = user_of(request)
        if not user:
            return need_login()
        if user["role"] != "admin":
            return forbidden(user)
        if not reports_ready():
            return layout("오류 신고", user, '<div class="card"><h1>🚩 오류 신고</h1><p>오류 신고 기능을 쓰려면 Supabase 에서 '
                          "<code>db/008_question_reports.sql</code> 을 한 번 실행해 주세요.</p></div>")
        try:
            rows = store.reports_all()
        except StoreError:
            return sorry(user)
        qid = request.query_params.get("qid", "")
        hidden = question_pool.hidden if question_pool is not None else set()
        names = unit_names()
        flash = request.query_params.get("msg")
        top = ('<div class="msg">' + MSG[flash] + "</div>") if flash in MSG else ""
        if qid:
            return layout("오류 신고 · " + qid, user, top + report_detail(qid, [r for r in rows if r["qid"] == qid], hidden, names),
                          math=True)
        trs = []
        for g in R.group_reports(rows):
            q = (question_pool.by_id.get(g["qid"]) if question_pool is not None else None) or {}
            kinds = ", ".join(esc(R.KINDS.get(k, k)) + " " + str(n) for k, n in g["kinds"].items())
            trs.append('<tr><td><a href="/admin/reports?qid=' + urllib.parse.quote(g["qid"], safe="") + '">' + esc(g["qid"]) +
                       "</a></td><td>" + esc(names.get(q.get("unit_id", ""), q.get("unit_id", "-"))) + " · " +
                       esc(B.LEVEL_KO.get(q.get("difficulty"), "-")) + "</td><td>" + str(g["reporters"]) + "명</td><td>" + kinds +
                       "</td><td>" + esc(R.STATUS.get(g["status"], g["status"])) + "</td><td>" +
                       ('<span class="bad">🙈 숨김</span>' if g["qid"] in hidden else "출제 중") + "</td><td>" +
                       esc(str(g["last_at"])[:16].replace("T", " ")) + "</td></tr>")
        open_n = sum(1 for g in R.group_reports(rows) if g["status"] in R.OPEN)
        body = (top + '<h1>🚩 오류 신고</h1><div class="kpis"><div class="kpi"><b>' + str(open_n) + '</b><span>처리할 문항</span></div>'
                '<div class="kpi"><b>' + str(len(hidden)) + '</b><span>숨긴 문항</span></div></div>'
                '<div class="card scroll"><p><a href="/admin/reports.csv">⬇️ CSV 내려받기</a> '
                '<span class="muted">(보정 작업 목록으로 쓰세요)</span></p><table><tr><th>문항</th><th>단원·난이도</th><th>신고</th>'
                "<th>유형</th><th>상태</th><th>숨김</th><th>최근 신고</th></tr>" +
                ("".join(trs) or '<tr><td colspan="7">아직 신고가 없어요 👍</td></tr>') + "</table>"
                '<p class="muted">서로 다른 학생 ' + str(R.AUTO_HIDE_STUDENTS) + "명 이상 또는 교사·관리자 1명이 신고하면 학생 출제에서 "
                "자동으로 숨겨요. 고친 뒤 '다시 공개'를 누르세요.</p></div>")
        return layout("오류 신고", user, body)

    def origin_of(qid: str, rows: list[dict]) -> tuple[str, str]:
        """원본 번호 (source, source_ref): 학생 출제 목록의 문항, 없으면 가장 최근 신고 스냅숏(초안·퇴역 문항)."""
        q = (question_pool.by_id.get(qid) if question_pool is not None else None) or {}
        if q.get("source_ref"):
            return str(q.get("source") or ""), str(q["source_ref"])
        for r in sorted(rows, key=lambda r: str(r.get("created_at") or ""), reverse=True):
            snap = r.get("snapshot") or {}
            if snap.get("source_ref"):
                return str(snap.get("source") or ""), str(snap["source_ref"])
        return str(q.get("source") or ""), ""

    def report_detail(qid: str, rows: list[dict], hidden: set, names: dict) -> str:
        q = question_pool.by_id.get(qid) if question_pool is not None else None
        source, source_ref = origin_of(qid, rows)
        origin = ('<p class="muted">출처: ' + esc(source or "?") + " · " + esc(source_ref) + "</p>") if source_ref else ""
        if q:
            choices = "".join('<div class="q-choice">' + md_html(c) + "</div>" for c in (q.get("choices") or []))
            src = ('<p class="muted">' + esc(names.get(q.get("unit_id", ""), q.get("unit_id", ""))) + " · 난이도 " +
                   esc(B.LEVEL_KO.get(q.get("difficulty"), "미상")) + '</p><div class="question-body">' + md_html(q.get("stem_md")) +
                   "</div>" + question_figure(q) + choices +
                   "<p><b>정답:</b> " + esc(str(q.get("answer", ""))) +
                   (" <span class=\"muted\">(허용: " + esc(", ".join(map(str, q.get("accepted_answers") or []))) + ")</span>"
                    if q.get("accepted_answers") else "") + "</p>"
                   '<div class="question-body"><b>해설</b><br>' + md_html(q.get("solution_md") or "(없음)") + "</div>")
        else:
            src = '<p class="muted">학생 출제 목록에 없는 문항이에요(검수 전 초안이거나 퇴역). 아래 신고 당시 지문을 참고하세요.</p>'
        trs = []
        for r in rows:
            snap = r.get("snapshot") or {}
            state = ("제출 후 · " + ("정답" if snap.get("correct") else "오답")) if snap.get("answered") else "제출 전"
            trs.append("<tr><td>" + esc(str(r.get("created_at", ""))[:16].replace("T", " ")) + "</td><td>" +
                       esc(ROLE_KO.get(r.get("reporter_role"), "")) + "</td><td>" + esc(R.KINDS.get(r["kind"], r["kind"])) +
                       "</td><td>" + ("문제 풀기" if r.get("screen") == "quiz" else "반복 오답") + " · " + state + "</td><td>" +
                       esc(r.get("note") or "") + "</td><td>" + esc(R.STATUS.get(r.get("status"), r.get("status") or "")) + "</td></tr>")
        if not q and rows:
            snap = rows[0].get("snapshot") or {}
            src += '<div class="question-body">' + md_html(snap.get("stem")) + "</div>" + \
                "".join('<div class="q-choice">' + md_html(c) + "</div>" for c in (snap.get("choices") or []))
        is_hidden = qid in hidden
        hq = '<input type="hidden" name="qid" value="' + esc(qid) + '">'
        opts = "".join('<option value="status_' + k + '">' + esc(v) + "</option>" for k, v in R.STATUS.items())
        last_note = next((r.get("admin_note") for r in rows if r.get("admin_note")), "")
        actions = ('<form class="inline" method="post" action="/admin/reports/action">' + hq +
                   '<input type="hidden" name="action" value="' + ("unhide" if is_hidden else "hide") + '"><button' +
                   (' class="sub"' if is_hidden else "") + ">" + ("다시 공개" if is_hidden else "🙈 학생 출제에서 숨기기") + "</button></form>"
                   '<form method="post" action="/admin/reports/action" style="margin-top:10px">' + hq +
                   '상태 <select name="action">' + opts + '</select> <input name="admin_note" maxlength="500" placeholder="관리자 메모" '
                   'value="' + esc(last_note or "") + '"> <button>저장</button></form>')
        return ('<p><a href="/admin/reports">← 신고 목록</a></p><h1>🚩 ' + esc(qid) + " " +
                ('<span class="bad">🙈 숨김</span>' if is_hidden else '<span class="ok">출제 중</span>') + "</h1>" + origin +
                '<div class="card">' + actions + "</div>"
                '<div class="card"><h2>문항</h2>' + src + "</div>"
                '<div class="card scroll"><h2>신고 ' + str(len(rows)) + "건</h2><table><tr><th>시각</th><th>신고자</th><th>유형</th>"
                "<th>화면</th><th>메모</th><th>상태</th></tr>" + "".join(trs) + "</table></div>")

    async def admin_report_action(request: Request):
        user = user_of(request)
        if not user:
            return need_login()
        if user["role"] != "admin" or not same_site(request):
            return forbidden(user)
        f = await form_of(request)
        qid, action, note = f.get("qid", ""), f.get("action", ""), " ".join((f.get("admin_note") or "").split())[:500]
        back = "/admin/reports?qid=" + urllib.parse.quote(qid, safe="") + "&msg="

        def work():
            if action in ("hide", "unhide"):
                ok = store.set_hidden(qid, action == "hide", "admin", user["uid"])
                if ok and question_pool is not None:
                    (question_pool.hide if action == "hide" else question_pool.unhide)(qid)
                return ok
            if action.startswith("status_") and action[7:] in R.STATUS:
                return store.set_report_status(qid, action[7:], note, user["uid"])
            return None
        if not qid:
            return RedirectResponse("/admin/reports", status_code=303)
        try:
            res = await run_in_threadpool(work)
        except StoreError:
            res = False
        if res is None:
            return RedirectResponse(back + "report_action_bad", status_code=303)
        return RedirectResponse(back + ("report_done" if res else "report_action_bad"), status_code=303)

    def admin_reports_csv(request: Request):
        user = user_of(request)
        if not user:
            return need_login()
        if user["role"] != "admin":
            return forbidden(user)
        try:
            rows = store.reports_all()
        except StoreError:
            return sorry(user)
        hidden = question_pool.hidden if question_pool is not None else set()
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["qid", "source", "source_ref", "unit_id", "difficulty", "status", "hidden", "reporters", "kinds", "notes",
                    "last_at"])
        for g in R.group_reports(rows):
            q = (question_pool.by_id.get(g["qid"]) if question_pool is not None else None) or {}
            source, source_ref = origin_of(g["qid"], g["rows"])
            w.writerow([g["qid"], source, source_ref, q.get("unit_id", ""), q.get("difficulty", ""), g["status"],
                        "yes" if g["qid"] in hidden else "no",
                        g["reporters"], ";".join(f"{k}:{n}" for k, n in g["kinds"].items()),
                        " / ".join(r["note"] for r in g["rows"] if r.get("note")), g["last_at"]])
        return Response("﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="question_reports.csv"'})

    # ---------------------------------------------------------- 관리자 통계 (app/stats.py)
    def stats_data(user: dict, grade: str | None):
        """(반 x 월 표, 학년 x 월 표, 멘토링 효과, 반 비교, 학급 목록, 연결 켜진 반)"""
        from app import stats as S
        settings = store.school_settings() or {}
        since = date.fromisoformat(str(settings["term_start"])) if settings.get("term_start") else today_kst() - timedelta(days=200)
        classes = [c for c in store.classes_for(user) if not grade or str(c["grade"]) == grade]
        studs = store.students_of([c["id"] for c in classes])
        rows = store.answers_all(since)
        ment = store.mentoring_all()
        from app import school_calendar as SC
        cal = store.calendar_rows()
        exc = SC.off_days(cal)                            # 'info'(표시만) 날은 앱을 쓰는 날이라 빼지 않음
        on = {c["id"] for c in classes if store.class_mentoring_on(c["id"])}
        start = since if settings.get("term_start") else None
        table = S.class_month_table(rows, studs, ment, exc, start=start, until=today_kst())
        for r in table:                                   # 앱을 쓰는 날(평일 - 학사 일정). 목표 달성률의 분모
            r["school_days"] = S.school_days_in_month(r["month"], exc, start, today_kst())
        return (table, S.grade_month_table(table), S.mentoring_effect(rows, ment, studs, on),
                S.class_change(rows, studs, on), classes, on, cal)

    def admin_stats(request: Request):
        from app import stats as S
        user = user_of(request)
        if not user:
            return need_login()
        if user["role"] != "admin":
            return forbidden(user)
        grade = request.query_params.get("grade") or None
        try:
            table, gtable, eff, chg, classes, on, cal = stats_data(user, grade)
        except StoreError:
            return sorry(user)
        months = sorted({r["month"] for r in table})
        names = {c["id"]: label(c) for c in classes}
        one_grade = len({c["grade"] for c in classes}) == 1
        short = {c["id"]: (f"{c['class_no']}반" if one_grade else label(c)) for c in classes}   # 그래프 이름표는 짧게
        ongoing = today_kst().isoformat()[:7]
        pct = lambda v: "-" if v is None else f"{v * 100:.0f}%"
        charts = []
        for key, title, is_pct in (("participation", "참여율", True), ("accuracy", "정답률", True),
                                   ("goal_rate", "목표 달성률", True), ("mentoring", "멘토링 횟수", False)):
            series = {short[c["id"]]: [next((r[key] for r in table if r["class_id"] == c["id"] and r["month"] == m), None)
                                       for m in months] for c in classes}
            charts.append('<div class="card"><h3>' + title + "</h3>" +
                          (S.line_chart(title, months, series, percent=is_pct, ongoing=ongoing) if months else "<p>기록이 없어요.</p>") + "</div>")
        trs = "".join("<tr><td>" + esc(names.get(r["class_id"], r["class_id"])) + ("" if r["class_id"] in on else " (멘토 꺼짐)") +
                      "</td><td>" + r["month"] + "</td><td>" + str(r["students"]) + "</td><td>" + str(r["active"]) + " (" + pct(r["participation"]) +
                      ")</td><td>" + str(r["answers"]) + "</td><td>" + pct(r["accuracy"]) + "</td><td>" + pct(r["goal_rate"]) +
                      "</td><td>" + str(r["mentoring"]) + "</td></tr>" for r in table)
        gtrs = "".join("<tr><td>" + str(r["grade"]) + "학년</td><td>" + r["month"] + "</td><td>" + str(r["students"]) + "</td><td>" +
                       pct(r["participation"]) + "</td><td>" + str(r["answers"]) + "</td><td>" + pct(r["accuracy"]) + "</td><td>" +
                       pct(r["goal_rate"]) + "</td><td>" + str(r["mentoring"]) + "</td></tr>" for r in gtable)
        head = "<tr><th>{}</th><th>월</th><th>학생</th><th>참여</th><th>푼 문제</th><th>정답률</th><th>목표 달성률</th><th>멘토링</th></tr>"

        def grp(name, g):
            return ("<tr><td>" + name + "</td><td>" + str(g["n"]) + "</td><td>" + pct(g["pre"]) + "</td><td>" + pct(g["post"]) +
                    "</td><td>" + ("-" if g["gain"] is None else f"{g['gain'] * 100:+.1f}%p") + "</td></tr>")
        d_txt = lambda d: "-" if d is None else f"{d:.2f}"
        from app import school_calendar as SC
        msum = SC.month_summary(cal, months)
        sdays = {r["month"]: r["school_days"] for r in table}
        off = ('<div class="card scroll"><h3>📅 앱을 쓰지 않는 날 (학사 일정)</h3>'
               '<p class="muted">관리자 <a href="/admin/calendar">학사 일정</a>에 올린 시험·방학·휴일·행사 날(평일)은 '
               "목표 달성률의 분모(앱을 쓰는 날)에서 빠져요. 그래서 시험 기간에 접속이 줄어도 목표 달성률이 떨어져 보이지 않아요.</p>"
               "<table><tr><th>월</th><th>앱을 쓰는 날</th><th>앱을 쓰지 않는 날(평일)</th></tr>" +
               "".join("<tr><td>" + m + "</td><td>" + str(sdays.get(m, 0)) + "일</td><td>" +
                       (SC.summary_text(msum[m]) or "-") + "</td></tr>" for m in months) + "</table></div>") if months else ""
        effect = ('<div class="card"><h2>🤝 멘토링 효과 살펴보기</h2>'
                  '<p>① <b>도움 받은 학생</b>(멘토 연결이 켜진 반)과, 멘토 연결이 꺼진 반에서 <b>같은 상황</b>'
                  '(한 날 한 단원에서 2문제 이상 틀림)이 생긴 학생을 같은 방법으로 비교합니다. '
                  '전 = 그날 이전 그 단원 최근 10문제, 후 = 그날 이후 처음 10문제의 정답률.</p>'
                  '<table><tr><th>집단</th><th>사례</th><th>전</th><th>후</th><th>향상</th></tr>' +
                  grp("도움 받은 학생", eff["mentored"]) + grp("같은 상황·도움 없음(비교)", eff["comparison"]) + "</table>"
                  "<p><b>판단</b>: " + esc(S.interpret(eff["diff"], eff["p"], eff["mentored"]["n"], eff["comparison"]["n"])) +
                  " 효과 크기 d = " + d_txt(eff["d"]) + "</p>"
                  "<p>② <b>반 비교</b>: 학생마다 " + esc(str(chg["first"])) + " 와 " + esc(str(chg["last"])) +
                  " 의 정답률 차이(각 달 5문제 이상 푼 학생)를 비교합니다.</p>"
                  '<table><tr><th>집단</th><th>학생</th><th>첫 달</th><th>마지막 달</th><th>향상</th></tr>' +
                  grp("멘토 연결 켜진 반", chg["on"]) + grp("멘토 연결 꺼진 반", chg["off"]) + "</table>"
                  "<p><b>판단</b>: " + esc(S.interpret(chg["diff"], chg["p"], chg["on"]["n"], chg["off"]["n"])) +
                  " 효과 크기 d = " + d_txt(chg["d"]) + "</p>"
                  '<p class="muted">p 값은 순열 검정(집단 이름표를 5000번 섞어 비교)으로 구했습니다. '
                  "학교 기록은 실험이 아니라 관찰 자료라서, 차이가 의미 있어 보여도 원인을 단정하지 말고 "
                  "담임 의견·학생 면담과 함께 판단하세요. 원인을 더 분명히 보려면 반별로 멘토 연결을 몇 주씩 번갈아 켜고 끄는 방법이 있습니다.</p></div>")
        grades = sorted({c["grade"] for c in store.classes_for(user)})
        flt = ('<form method="get" action="/admin/stats"><select name="grade"><option value="">전체 학년</option>' +
               "".join(f'<option value="{g}"{" selected" if str(g) == grade else ""}>{g}학년</option>' for g in grades) +
               '</select> <button>보기</button> <a href="/admin/stats.csv' + (f"?grade={grade}" if grade else "") +
               '">⬇️ CSV 내려받기</a></form>')
        body = ('<h1>📊 학습 통계</h1><div class="card">' + flt + "</div>" +
                '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(340px,1fr));gap:8px">' + "".join(charts) + "</div>" +
                ('<p class="muted">* 진행 중인 달: 아직 끝나지 않아 푼 문제·멘토링 횟수가 적게 보입니다. '
                 "비율(참여율·정답률·목표 달성률)은 오늘까지의 날짜로 계산합니다.</p>" if ongoing in months else "") +
                '<div class="card scroll"><details><summary>표로 보기 (반 x 월)</summary><table>' + head.format("반") + trs +
                '</table></details><details><summary>표로 보기 (학년 x 월)</summary><table>' + head.format("학년") + gtrs +
                "</table></details></div>" + off + effect)
        return layout("학습 통계", user, body)

    def admin_stats_csv(request: Request):
        user = user_of(request)
        if not user:
            return need_login()
        if user["role"] != "admin":
            return forbidden(user)
        try:
            table, _, _, _, classes, on, _cal = stats_data(user, request.query_params.get("grade") or None)
        except StoreError:
            return sorry(user)
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["학년", "반", "월", "멘토연결", "학생수", "참여학생", "참여율", "푼문제", "정답률", "목표달성률", "멘토링", "앱사용일"])
        r4 = lambda v: "" if v is None else f"{v:.4f}"
        for r in table:
            w.writerow([r["grade"], r["class_id"], r["month"], "켜짐" if r["class_id"] in on else "꺼짐", r["students"], r["active"],
                        r4(r["participation"]), r["answers"], r4(r["accuracy"]), r4(r["goal_rate"]), r["mentoring"], r["school_days"]])
        return Response("﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="learning_stats.csv"'})

    def stuck_mentors(user: dict, unit_id: str):
        """다시 풀기 화면의 멘토: (학급 id, [멘토]) — 풀이 화면(app.main.mentor_offer)과 같은 규칙.
        같은 반·그 단원 검은띠·멘토 신청·본인 제외·학급 연결 켜짐. 멘토 표(007)가 없거나 조회 실패면 None."""
        try:
            if not store.mentoring_ready():
                return None
            classes = store.classes_for({"role": "student", "uid": user["uid"], "email": user.get("email") or ""})
            if not classes:
                return None
            cid = classes[0]["id"]
            if not store.class_mentoring_on(cid):
                return cid, []
            students = store.students_of([cid])
            ids = [s["id"] for s in students]
            rows = store.answers_of_many(ids, today_kst() - timedelta(days=HISTORY_DAYS))
            view = B.class_view(students, rows, store.mentor_optins(ids), store.taught_counts(ids), active_now())
            return cid, B.mentors_for(view, unit_id, user["uid"])
        except StoreError:
            return None

    def mentor_box(user: dict, q: dict, qid: str, logged: bool) -> str:
        found = stuck_mentors(user, q.get("unit_id", ""))
        if found is None:
            return ""
        mentors = found[1]
        if not mentors:
            return ('<div class="mentor-box">🤔 이 문제는 여러 번 틀렸어요. 쉬는 시간에 선생님이나 친구에게 물어보고 같이 풀어 봐요!</div>')
        names = ", ".join("<b>" + esc(m["name"]) + "</b> (" + esc(m["label"]) + ")" for m in mentors)
        box = '<div class="mentor-box">🥋 이 단원 멘토: ' + names + '<br>쉬는 시간에 물어보고 같이 풀어 봐요!'
        if logged:
            return box + "</div>"
        picks = "".join('<label class="q-choice"><input type="radio" name="mentor" value="' + esc(m["id"]) + '" required> ' +
                        esc(m["name"]) + "</label>" for m in mentors)
        return (box + '<form method="post" action="/me/stuck/mentor"><input type="hidden" name="qid" value="' + esc(qid) + '">' +
                picks + '<button class="sub">🙏 이 친구에게 배웠어요</button></form></div>')

    async def stuck_mentor(request: Request):
        user = user_of(request)
        if not user:
            return need_login()
        denied = student_or_forbidden(user)
        if denied:
            return denied
        if not same_site(request):
            return forbidden(user)
        f = await form_of(request)
        qid, mid = f.get("qid", ""), f.get("mentor", "")

        def work():
            _rows, stuck = stuck_rows(user)
            q = question_pool.by_id.get(qid) if question_pool is not None else None
            if (user["uid"], qid) not in stuck or not q:
                return "stuck_bad", None
            found = stuck_mentors(user, q["unit_id"])
            if not found or not mid or mid not in {m["id"] for m in found[1]}:
                return "mentor_pick", None
            ok = store.log_mentoring(mid, user["uid"], q["unit_id"], qid)
            return ("mentor_logged" if ok else "mentor_log_bad"), (found[0] if ok else None)
        try:
            res, cid = await run_in_threadpool(work)
        except StoreError:
            res, cid = "mentor_log_bad", None
        if res == "stuck_bad":
            return RedirectResponse("/me/stuck?msg=stuck_bad", status_code=303)
        if cid and on_mentor_change:
            on_mentor_change(cid)
        return RedirectResponse("/me/stuck/question?qid=" + urllib.parse.quote(qid, safe="") + "&msg=" + res, status_code=303)

    def calendar_titles() -> dict:
        """{'2026-10-05': {'title': '체육대회', 'kind': 'info'}} — 달력 칸에 붙일 학사 일정 이름. 못 읽으면 빈 표(화면은 그대로)."""
        try:
            return {r["exception_date"]: {"title": r["title"], "kind": r["kind"]} for r in store.calendar_rows() if r.get("title")}
        except StoreError:
            return {}

    # ------------------------------------------------------------------ 학생
    def me(request: Request):
        user = user_of(request)
        if not user:
            return need_login()
        today = today_kst()
        y, m = parse_month(request.query_params.get("m"), today)
        try:
            rows = store.answers_of(user["uid"], min(date(y, m, 1) - timedelta(days=70), today - timedelta(days=HISTORY_DAYS)))
            exc = store.exceptions()
            ready = store.mentoring_ready()
            taught = store.taught_counts([user["uid"]]).get(user["uid"], 0) if ready else 0
            learned = store.learned_count(user["uid"]) if ready else 0
            opted = user["uid"] in store.mentor_optins([user["uid"]]) if ready else False
        except StoreError:
            return sorry(user)
        titles = calendar_titles()
        daily = daily_counts(rows)
        day_b = B.day_belts(rows)
        month_key = "{}-{:02d}".format(y, m)
        black_days = sum(1 for k, v in day_b.items() if k.startswith(month_key) and v == "black")
        t = daily.get(today.isoformat(), {"answered": 0, "correct": 0})
        left = max(0, GOAL - t["answered"])
        goal_txt = ('<span class="ok">오늘 목표 달성! 🎉</span>' if left == 0
                    else '<span class="warn">오늘 ' + str(left) + "문제만 더 풀면 목표 달성!</span>")
        month_total = sum(v["answered"] for k, v in daily.items() if k.startswith("{}-{:02d}".format(y, m)))
        month_days = sum(1 for k, v in daily.items() if k.startswith("{}-{:02d}".format(y, m)) and v["answered"] >= GOAL)
        body = ("<h1>📅 " + esc(user["name"] or "") + "의 기록</h1>"
                '<div class="kpis"><div class="kpi"><b>' + str(t["answered"]) + "문제</b><span>오늘 푼 문제 (목표 "
                + str(GOAL) + ")</span></div>"
                '<div class="kpi"><b>' + str(streak(daily, today, exc)) + '일</b><span>연속 목표 달성</span></div>'
                '<div class="kpi"><b>' + str(month_days) + '일</b><span>이번 달 목표 달성일</span></div>'
                '<div class="kpi"><b>' + str(month_total) + '</b><span>이번 달 푼 문제</span></div>'
                '<div class="kpi"><b>' + belt_chip(day_b.get(today.isoformat())) + '</b><span>오늘의 띠</span></div>'
                '<div class="kpi"><b>' + str(black_days) + '일</b><span>이번 달 검은띠 날</span></div></div>'
                '<div class="card"><p>' + goal_txt + "</p>" + month_nav("/me", y, m) +
                calendar_html(month_cells(daily, y, m, today, exc, titles=titles, since=first_day(rows) or date.max, belts=day_b)) +
                legend() + "</div>"
                '<div class="card"><h2>🥋 단원 띠</h2>' + unit_belt_table(rows, taught, active_now()) + "</div>" +
                mentor_card(rows, ready, opted, taught, learned))
        body = with_meal(body)
        flash = request.query_params.get("msg")
        if flash in MSG:
            body = '<div class="msg">' + MSG[flash] + "</div>" + body
        return layout("내 기록", user, body)

    def mentor_card(rows, ready, opted, taught, learned) -> str:
        if not ready:
            return ""
        blacks = [names_of(u) for u, v in B.student_belts(rows, active_now()).items() if v["belt"] == "black"]
        head = ('<div class="card"><h2>🤝 멘토 (가르치며 배우기)</h2>'
                "<p>친구에게 가르친 횟수 <b>" + str(taught) + "회</b> · 친구에게 배운 횟수 <b>" + str(learned) + "회</b></p>")
        if not blacks:
            return head + ('<p class="muted">검은띠 단원이 생기면 그 단원의 멘토로 나설 수 있어요. 막힌 친구에게 가르쳐 주면 '
                           "단이 올라가요(가르친 횟수 " + ", ".join(str(s) for s in B.DAN_STEPS) + "회 → 2·3·4단).</p></div>")
        state = '<span class="ok">신청함</span>' if opted else '<span class="muted">신청 안 함</span>'
        btn = ('<form method="post" action="/me/mentor"><input type="hidden" name="on" value="' + ("0" if opted else "1") + '">'
               "<button" + (' class="sub"' if opted else "") + ">" + ("멘토 신청 끄기" if opted else "🥋 멘토로 나설게요") + "</button></form>")
        return head + ("<p>내 검은띠 단원: " + esc(", ".join(blacks)) + "</p><p>멘토 신청: " + state + "</p>" + btn +
                       '<p class="muted">신청하면, 같은 반 친구가 이 단원 문제를 반복해서 틀렸을 때 친구 화면에 내 이름과 띠가 보여요. '
                       "친구가 '이 친구에게 배웠어요'를 누르면 가르친 횟수가 올라가요. 언제든 끌 수 있어요.</p></div>")

    def names_of(uid: str) -> str:
        return unit_names().get(uid, uid)

    async def me_mentor(request: Request):
        user = user_of(request)
        if not user:
            return need_login()
        if not same_site(request):
            return forbidden(user)
        f = await form_of(request)
        on = f.get("on") == "1"
        try:
            ok = await run_in_threadpool(store.set_mentor_optin, user["uid"], on)
        except StoreError:
            ok = False
        if ok and on_mentor_change:
            on_mentor_change(None)
        return RedirectResponse("/me?msg=" + (("mentor_on" if on else "mentor_off") if ok else "mentor_bad"), status_code=303)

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
            ids = [s["id"] for s in mine]
            rows = store.answers_of_many(ids, today - timedelta(days=HISTORY_DAYS))
            exc = store.exceptions()
            due = store.followups_due(ids, today)
            ready = store.mentoring_ready()
            optins = store.mentor_optins(ids) if ready else set()
            taught = store.taught_counts(ids) if ready else {}
            class_on = store.class_mentoring_on(cls["id"]) if ready else False
        except StoreError:
            return sorry(user)
        since14 = (today - timedelta(days=14)).isoformat()
        stats = class_today(mine, [r for r in rows if str(r["day"]) >= since14], today, exc, active=active_now())
        by_sid: dict[str, list] = {}
        for r in rows:
            by_sid.setdefault(r["student_id"], []).append(r)
        belt_cnt = {sid: [v["belt"] for v in B.student_belts(rs, active_now()).values()] for sid, rs in by_sid.items()}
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
            bl = belt_cnt.get(s["id"], [])
            belts_txt = " ".join(B.BELT_ICON[b] + str(bl.count(b)) for b in reversed(B.BELTS) if bl.count(b)) or "-"
            trs.append("<tr><td>" + str(s["student_no"] or "") + "</td><td>" + who + "</td><td>" + st + "</td><td>" + str(s["answered"]) + "문제 / 정답 " +
                       str(s["correct"]) + "</td><td>" + idle + "</td><td>" + stuck + "</td><td>" + str(s["met_days"]) + "일</td><td>" +
                       belts_txt + "</td></tr>")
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
                "<th>반복 오답</th><th>최근 14일 달성</th><th>단원 띠</th></tr>" + "".join(trs) + "</table>"
                '<p class="muted">반복 오답 = 같은 문항을 2번 이상 틀렸고 아직 맞히지 못한 문항. 단원 띠 = ⬛검은띠·🟦파란띠·🟨노란띠 단원 수. '
                "이름을 누르면 달력·단원 띠·상담 메모가 열려요.</p></div>" +
                class_mentor_card(cls, mine, rows, optins, taught, class_on, ready))
        body = with_meal(body)
        flash = request.query_params.get("msg")
        if flash in MSG:
            body = '<div class="msg">' + MSG[flash] + "</div>" + body
        return layout("교사", user, body)

    def class_mentor_card(cls, mine, rows, optins, taught, class_on, ready) -> str:
        if not ready:
            return ('<div class="card"><h2>🤝 멘토 연결</h2><p class="muted">멘토 기능을 쓰려면 Supabase 에서 '
                    "<code>db/007_mentoring.sql</code> 을 한 번 실행해 주세요.</p></div>")
        view = B.class_view(mine, rows, optins, taught, active_now())
        names = unit_names()
        trs = []
        for uid, v in sorted(view.items(), key=lambda kv: (-len(kv[1]["stuck"]), names.get(kv[0], kv[0]))):
            ms = ", ".join(esc(m["name"]) + (" ✋" if m["opt_in"] else "") + " " + esc(m["label"].split(" ", 1)[1]) for m in v["mentors"]) or "-"
            st = ", ".join(esc(x["name"]) + "(" + str(x["n"]) + ")" for x in v["stuck"]) or "-"
            trs.append("<tr><td>" + esc(names.get(uid, uid)) + "</td><td>" + ms + "</td><td>" + st + "</td></tr>")
        toggle = ('<form method="post" action="/teacher/mentoring"><input type="hidden" name="class_id" value="' + esc(cls["id"]) + '">'
                  '<input type="hidden" name="on" value="' + ("0" if class_on else "1") + '">이 학급 멘토 연결: ' +
                  ('<span class="ok">켜짐</span> <button class="sub">끄기</button>' if class_on
                   else '<span class="bad">꺼짐</span> <button>켜기</button>') + "</form>")
        return ('<div class="card"><h2>🤝 단원별 멘토와 도움이 필요한 학생</h2>' + toggle +
                '<div class="scroll"><table><tr><th>단원</th><th>멘토(검은띠, ✋=신청함)</th><th>도움이 필요한 학생(반복 오답 수)</th></tr>' +
                ("".join(trs) or '<tr><td colspan="3">아직 검은띠나 반복 오답이 없어요</td></tr>') + "</table></div>"
                '<p class="muted">학생 풀이 화면에는 ✋ 신청한 멘토만 보여요(같은 반, 같은 단원). 쉬는 시간 짝 활동에 이 표를 써 보세요. '
                "연결을 끄면 학생 화면에 멘토가 보이지 않아요.</p></div>")

    async def teacher_mentoring(request: Request):
        user = user_of(request)
        if not user:
            return need_login()
        if user["role"] not in ("teacher", "admin") or not same_site(request):
            return forbidden(user)
        f = await form_of(request)
        cid, on = f.get("class_id", ""), f.get("on") == "1"

        def work():
            classes, _s = teacher_scope(user)
            if not any(c["id"] == cid for c in classes):
                return None
            return store.set_class_mentoring(cid, on, user["uid"])
        try:
            res = await run_in_threadpool(work)
        except StoreError:
            return sorry(user)
        if res is None:
            return forbidden(user)
        if res and on_mentor_change:
            on_mentor_change(cid)
        return RedirectResponse("/teacher?c=" + urllib.parse.quote(cid) + "&msg=" + (("class_on" if on else "class_off") if res else "user_bad"),
                                status_code=303)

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
            rows = store.answers_of(sid, min(date(y, m, 1) - timedelta(days=70), today - timedelta(days=HISTORY_DAYS)))
            exc = store.exceptions()
            notes = store.notes_of(sid)
            taught = store.taught_counts([sid]).get(sid, 0) if store.mentoring_ready() else 0
        except StoreError:
            return sorry(user)
        titles = calendar_titles()
        daily = daily_counts(rows)
        stuck = stuck_items([dict(r, student_id=sid) for r in rows], active=active_now())
        units: dict[str, list] = {}
        for r in rows:
            u = units.setdefault(r["unit_id"], [0, 0])
            u[0] += 1
            u[1] += 1 if r["correct"] else 0
        names = unit_names()
        unit_rows = "".join("<tr><td>" + esc(names.get(k, k)) + "</td><td>" + str(v[0]) + "</td><td>" + str(v[1]) + "</td></tr>"
                            for k, v in sorted(units.items(), key=lambda kv: -kv[1][0])[:10]) or '<tr><td colspan="3">기록 없음</td></tr>'
        stuck_html = ("<ul>" + "".join("<li><code>" + esc(q) + "</code> — " + str(n) + "번 틀림</li>" for (_s, q), n in stuck.items()) + "</ul>") \
            if stuck else "<p>없어요 👍</p>"
        note_rows = "".join("<tr><td>" + esc(str(n["created_at"])[:10]) + "</td><td>" + esc(n["reason"]) + "</td><td>" +
                            esc(n.get("note") or "") + "</td><td>" + esc(str(n.get("follow_up_on") or "")) + "</td></tr>"
                            for n in notes) or '<tr><td colspan="4">아직 메모가 없어요</td></tr>'
        body = ('<p><a href="/teacher">← 학급 현황</a></p><h1>' + esc(stu["name"]) + " 학생</h1>"
                '<div class="card"><p>연속 목표 달성 <b>' + str(streak(daily, today, exc)) + "일</b></p>" +
                month_nav("/teacher/student", y, m, "id=" + urllib.parse.quote(sid) + "&amp;") +
                calendar_html(month_cells(daily, y, m, today, exc, titles=titles, since=first_day(rows) or date.max,
                                          belts=B.day_belts(rows))) +
                legend() + "</div>"
                '<div class="card"><h2>반복 오답 문항</h2>' + stuck_html + "</div>"
                '<div class="card"><h2>🥋 단원 띠 <span class="muted">(멘토로 가르친 횟수 ' + str(taught) + "회)</span></h2>" +
                unit_belt_table(rows, taught, active_now()) + "</div>"
                '<div class="card scroll"><h2>최근 풀이한 단원 (다시 풀기 포함)</h2><table><tr><th>단원</th><th>푼 횟수</th><th>정답</th></tr>' +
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
                '<p class="muted">역할을 바꾸면 그 사람이 <b>다시 로그인할 때</b> 적용돼요. 비활성으로 두면 새로 가입할 수 없고, 이미 가입한 사람도 <b>다음 로그인부터</b> 들어올 수 없어요'
                f'(지금 로그인해 있는 화면은 로그인 유지 시간 동안, 최대 {auth.SESSION_TTL // 3600}시간 더 열려 있어요). 담임 화면 학생 목록·학급 통계에서도 빠지고, '
                '지난 풀이 기록은 학년도 전환 때까지 남아요(자퇴·전출·휴학은 비활성, 복학은 다시 활성). '
                "표시는 최대 200명.</p>"
                '<div class="scroll"><table><tr><th>이름</th><th>이메일</th><th>역할</th><th>학년-반-번</th><th>상태</th><th>관리</th></tr>' +
                "".join(trs) + "</table></div></div>")
        body = with_meal(body)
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

    from app import admin_network, admin_year, school_calendar   # 학년도 전환(009) · 학사 일정·접속 제한(010)
    return [("/me", me, ["GET"]), ("/me/stuck", stuck_list, ["GET"]),
            ("/me/stuck/question", stuck_question, ["GET"]), ("/me/stuck/retry", stuck_retry, ["POST"]),
            ("/me/stuck/mentor", stuck_mentor, ["POST"]),
            ("/me/stuck/report", stuck_report, ["POST"]), ("/admin/reports", admin_reports, ["GET"]),
            ("/admin/reports.csv", admin_reports_csv, ["GET"]), ("/admin/reports/action", admin_report_action, ["POST"]),
            ("/me/mentor", me_mentor, ["POST"]), ("/teacher", teacher, ["GET"]),
            ("/teacher/student", teacher_student, ["GET"]), ("/teacher/note", teacher_note, ["POST"]),
            ("/teacher/mentoring", teacher_mentoring, ["POST"]), ("/admin", admin, ["GET"]), ("/admin/user", admin_user, ["POST"]),
            ("/admin/stats", admin_stats, ["GET"]), ("/admin/stats.csv", admin_stats_csv, ["GET"])] + admin_year.routes(cfg, store) +         school_calendar.routes(cfg, store) + admin_network.routes(cfg, store)
