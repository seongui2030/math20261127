"""수학 AI 튜터 — 카드형 화면 (Gradio). 휴대폰·패드에서도 쓰기 좋게 큰 카드 버튼으로 진행합니다.

두 가지로 실행할 수 있습니다.
  python -m app.server   로그인(구글)이 붙은 정식 실행. 학생·교사·관리자 역할에 따라 보이는 문제가 다름
  python -m app.main     로그인 없이 내 PC 에서 화면만 시험하는 개발용 (교사 시험 모드)

흐름: (개발용만: 이름 입력) → 영역 카드 → 단원 카드 → 난이도 카드 → 문제 풀이 → 결과

환경변수 (모두 선택):
    DATA_SOURCE=local|supabase   기본 local (DB 와 같은 적재 파일: AI Hub 보정본 + EBSi 고1·고2·고3)
    LOCAL_QUESTIONS=<jsonl 경로>
    SUPABASE_URL, SUPABASE_SERVICE_KEY   DATA_SOURCE=supabase 일 때 (서버에서만, HF Secrets 권장)
    STUDENT_POOL=draft           학생에게도 검수 전(draft) 문항을 보여 줌 (기본: 이용 허락 확인된 published 만)
    TEACHER_PASSWORD             (개발용) 설정하면 아이디 teacher + 이 비밀번호로 열림
    HOST, PORT                   (개발용) 기본 127.0.0.1, 비우면 빈 포트 자동
"""
from __future__ import annotations

import inspect
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import gradio as gr  # noqa: E402

import time  # noqa: E402
from datetime import timedelta  # noqa: E402

from app import auth  # noqa: E402
from app import belts as B  # noqa: E402
from app.data_source import load_areas, load_questions, load_units, visible_for  # noqa: E402
from app import reports as R  # noqa: E402
from app.engine import LEVEL_KO, LEVELS, Pool, Rules, public_view, to_latex  # noqa: E402
from app.intent import level_from_text, rank_questions, rank_units  # noqa: E402
from app.images import load_stack, question_picture_paths  # noqa: E402
from app.tutor import (Tutor, format_question_md, format_result_md,  # noqa: E402
                       format_summary_md)

AUTH_ON = os.environ.get("TUTOR_AUTH") == "on"
SECRET = os.environ.get("APP_SECRET", "")
STUDENT_SEES_DRAFT = os.environ.get("STUDENT_POOL") == "draft"
ROLE_KO = {"student": "학생", "teacher": "교사", "admin": "관리자"}

_ALL_ROWS = load_questions("teacher")                                   # 검수 전 문항 포함 전체
_UNITS = load_units({r.get("unit_id") for r in _ALL_ROWS})              # 시범 단원 + 문항이 있는 단원
_STUDENT_ROWS = _ALL_ROWS if STUDENT_SEES_DRAFT else [r for r in _ALL_ROWS if visible_for(r, "student")]
TUTORS = {"teacher": Tutor(Pool(_ALL_ROWS), _UNITS), "student": Tutor(Pool(_STUDENT_ROWS), _UNITS)}
AREAS = load_areas()
STORE = None
if AUTH_ON:                                              # 정식 실행에서만 Supabase 에 풀이 기록을 남김
    from app.store import Store  # noqa: E402
    from app import demo  # noqa: E402
    if demo.enabled():
        demo.refuse_on_production()                     # 운영 키가 있는 서버에서는 체험 모드 거부
    STORE = demo.store() if demo.enabled() else Store(auth.Config.from_env())   # 체험 모드는 가상 학교 DB(app/demo.py)

LATEX = [{"left": "$$", "right": "$$", "display": True}, {"left": "$", "right": "$", "display": False},
         {"left": "\\[", "right": "\\]", "display": True}, {"left": "\\(", "right": "\\)", "display": False}]
CIRCLED = "①②③④⑤"
LEVEL_CARD = {"low": "🌱 하\n기본부터 차근차근", "mid": "🌿 중\n조금 더 생각해 보기", "high": "🌳 상\n도전해 볼까?"}
AREA_ICON = {"common": "📘", "math1": "📗", "math2": "📙", "stats": "🎲", "middle": "🧩",
             "e3": "🌱", "e4": "🌿", "e5": "🌳", "e6": "🍎"}
# 수학 기호 버튼: (버튼 글자, 답 칸에 붙일 글자). 채점 전에 engine.to_latex() 가 LaTeX 로 바꾼다.
#  '선분'·'순환점'은 앞에 친 글자 위에 붙는다: A → 선분 → B → 선분 = A̅B̅,  0.1 → 순환점 = 0.1̇
#  6행 5열 순서(왼쪽→오른쪽, 위→아래). 마지막 칸(6행 5열)은 '모두 지우기', 그 아래에 '한 글자 지우기'를 따로 둔다.
MATH_KEYS = [("−", "-"), ("±", "±"), ("×", "×"), ("÷", "÷"), ("π", "π"),
             ("√", "√"), ("√( )", "√("), ("/ 분수", "/"), ("x²", "²"), ("xⁿ ^", "^"),
             ("≤", "≤"), ("≥", "≥"), ("0.1̇ 순환점", "̇"), ("(", "("), (")", ")"),
             ("∠ 각", "∠"), ("° 도", "°"), ("℃", "℃"), ("|x| 절댓값", "|"), ("A̅B̅ 선분", "̅"),
             ("≡ 합동", "≡"), ("∽ 닮음", "∽"), ("△ 삼각형", "△"), ("∫ 적분", "∫"), ("lim", "lim"),
             ("Δ 델타", "Δ"), ("α", "α"), ("β", "β"), ("γ", "γ")]

CSS = r"""
.cards { flex-wrap: wrap !important; gap: 12px !important; }
.cards > * { flex: 1 1 200px !important; min-width: 160px !important; }
.card button, button.card { min-height: 84px; font-size: 1.1rem; line-height: 1.4; white-space: pre-line;
                            border-radius: 16px; }
.big button, button.big { min-height: 56px; font-size: 1.1rem; border-radius: 14px; }
.gradio-container { max-width: 900px !important; margin: auto; }
@media (max-width: 640px) { .cards > * { flex: 1 1 100% !important; } }
/* 기호 입력판: 휴대폰에서도 6행 5열로 고정 */
.mathpad { display: grid !important; grid-template-columns: repeat(5, minmax(0, 1fr)) !important; gap: 6px !important; }
.mathpad > * { min-width: 0 !important; width: 100% !important; }
.mathpad button { font-size: 1.05rem; min-height: 48px; padding: 4px 2px !important; white-space: normal; line-height: 1.15; }
.mathpad-back button { min-height: 48px; font-size: 1.05rem; }
/* 해설: 문제마다 블록 수식(\[ \])·수식 속 한글(\text)·표가 섞여 글꼴·크기가 달라지지 않게 본문과 같게 맞춘다 */
.solution, .solution p, .solution li, .solution td, .solution th { font-size: 1.05rem !important; line-height: 1.75 !important; }
.solution .katex { font-size: 1.05em !important; }
.solution .katex-display { margin: 0.35em 0 !important; text-align: left !important; overflow-x: auto; overflow-y: hidden; }
.solution .katex-display > .katex { text-align: left !important; }
.solution .katex .text, .solution .katex .textrm, .solution .katex .mord.text { font-family: inherit !important; }
/* 첫 화면: 위쪽 메뉴 링크는 글자 중간에서 줄바꿈하지 않음 */
.topbar a { white-space: nowrap; }
"""


def _vis(v):
    return gr.update(visible=v)


def is_teacher(c) -> bool:
    """개발용(로그인 없음)은 교사 시험 모드. 정식 실행에서는 교사·관리자만."""
    return (not AUTH_ON) or (c or {}).get("role") in ("teacher", "admin")


def T(c) -> Tutor:
    return (c or {}).get("_intent_tutor") or TUTORS["teacher" if is_teacher(c) else "student"]


# ------------------------------------------------------------------ 화면 구성
_blocks_kwargs = {"title": "수학 AI 튜터"}
if "css" in inspect.signature(gr.Blocks.__init__).parameters:
    _blocks_kwargs["css"] = CSS
    LAUNCH_CSS = {}
else:                                                    # css 를 launch()/mount 에서 받는 새 버전
    LAUNCH_CSS = {"css": CSS}

with gr.Blocks(**_blocks_kwargs) as demo:
    ctx = gr.State({})
    who_md = gr.Markdown("", elem_classes="topbar")       # 이름 줄 + 메뉴 줄 (링크 글자가 쪼개지지 않게 CSS .topbar a)
    say = gr.Markdown("")
    msg = gr.Markdown("")

    # 0. 인사 (개발용에서만 보임)
    with gr.Column(visible=False) as welcome_col:
        gr.Markdown("# 🧮 수학 AI 튜터\n*교사 시험 모드: 검수 전(draft) 문항이 포함됩니다.*")
        name_box = gr.Textbox(label="이름 또는 별명", value="선생님", placeholder="예: 민수")
        hello_btn = gr.Button("들어가기 🚪", variant="primary", elem_classes="big")

    # 1. 영역 카드
    with gr.Column(visible=False) as area_col:
        # '찾아서 시작'은 입력칸 안쪽 오른쪽 버튼(submit_btn). 누르면 Enter 와 같은 submit 이벤트
        intent_query = gr.Textbox(label="🔎 바로 찾기: 풀고 싶은 단원이나 문제, 그냥 말해 줘",
                                  placeholder="예: 주사위 문제, 확률 문제, 중학교 확률 하 단계부터",
                                  submit_btn="찾아서 시작",
                                  interactive=True)              # 학생이 글자를 칠 수 있게 (연결 없으면 Gradio 가 읽기 전용으로 그림)
        intent_md = gr.Markdown("")
        with gr.Row(elem_classes="cards"):
            area_btns = {}
            for a in AREAS:
                n_units = sum(1 for u in _UNITS if a["id"] in u["areas"] and TUTORS["teacher"].pool.usable_levels(u["id"], TUTORS["teacher"].rules))
                if n_units:
                    area_btns[a["id"]] = gr.Button(f"{AREA_ICON.get(a['id'], '📚')} {a['name']}", elem_classes="card")

    # 2. 단원 카드 (영역마다 한 묶음)
    with gr.Column(visible=False) as unit_col:
        back_to_area = gr.Button("← 영역 다시 고르기", elem_classes="big")
        unit_groups, unit_btns = {}, {}
        for aid in area_btns:
            with gr.Column(visible=False) as grp:
                with gr.Row(elem_classes="cards"):
                    for u in _UNITS:
                        pool = TUTORS["teacher"].pool
                        if aid in u["areas"] and pool.usable_levels(u["id"], TUTORS["teacher"].rules):
                            c = pool.counts(u["id"])
                            label = u["name"] + (f"\n하 {c['low']}·중 {c['mid']}·상 {c['high']}" if not AUTH_ON else "")
                            unit_btns[(aid, u["id"])] = gr.Button(label, elem_classes="card")
            unit_groups[aid] = grp

    # 3. 난이도 카드
    with gr.Column(visible=False) as level_col:
        back_to_unit = gr.Button("← 단원 다시 고르기", elem_classes="big")
        with gr.Row(elem_classes="cards"):
            level_btns = {lv: gr.Button(LEVEL_CARD[lv], elem_classes="card") for lv in LEVELS}

    # 4. 풀이
    with gr.Column(visible=False) as quiz_col:
        q_md = gr.Markdown(latex_delimiters=LATEX)
        q_img = gr.Image(type="pil", label="그림", interactive=False, visible=False)
        radio = gr.Radio(choices=list(CIRCLED), label="답 고르기", visible=False)
        checks = gr.CheckboxGroup(choices=list(CIRCLED), label="답 고르기 (여러 개)", visible=False)
        text = gr.Textbox(label="답 쓰기", visible=False,
                          placeholder="예: 12, 3/4, 2√3, (1+√5)/2 — 아래 기호 버튼을 눌러도 돼요")
        # 답 미리보기: 답 쓰기 칸 바로 아래·기호 입력판 위 (주관식일 때만 보임). 채점과 같은 규칙(to_latex)으로 수식 모양을 보여 준다.
        preview_md = gr.Markdown("", latex_delimiters=LATEX, visible=False)
        # 수학 기호 입력기 (주관식일 때만 보임). 누르면 답 칸 끝에 기호가 붙고, 위의 미리보기가 바로 바뀐다.
        with gr.Column(visible=False) as pad_col:
            with gr.Row(elem_classes="mathpad"):                         # 6행 5열 (CSS grid)
                pad_btns = [(gr.Button(lbl, size="sm", min_width=0), tok) for lbl, tok in MATH_KEYS]
                clear_btn = gr.Button("모두 지우기", size="sm", min_width=0)  # 6행 5열 칸
            with gr.Row(elem_classes="mathpad-back"):
                back_btn = gr.Button("⌫ 한 글자 지우기", size="sm")
        submit_btn = gr.Button("제출", variant="primary", elem_classes="big")
        result_md = gr.Markdown(latex_delimiters=LATEX, elem_classes="solution")
        sol_img = gr.Image(type="pil", label="해설 그림", interactive=False, visible=False)
        # 멘토 연결: 반복 오답이 된 순간, 같은 반의 이 단원 검은띠(멘토 신청한 친구)를 보여 준다
        with gr.Column(visible=False) as mentor_col:
            mentor_md = gr.Markdown("")
            mentor_pick = gr.Radio(choices=[], label="누구에게 배웠나요?", visible=False)
            mentor_btn = gr.Button("🙏 이 친구에게 배웠어요", visible=False, elem_classes="big")
        next_btn = gr.Button("다음 문제", visible=False, elem_classes="big")
        # 문항 오류 신고 (db/008): 작은 버튼 -> 유형 고르기·한 줄 설명 -> 보내기. 제출 전이면 '건너뛰기'가 나타난다.
        report_btn = gr.Button("🚩 문제에 오류가 있어요", size="sm", variant="secondary", visible=False)
        with gr.Column(visible=False) as report_col:
            report_kind = gr.Radio(choices=[(v, k) for k, v in R.KINDS.items()], label="어떤 오류인가요?")
            report_note = gr.Textbox(label="한 줄 설명 (선택)", max_lines=2,
                                     placeholder="예: 정답이 ③ 같아요, 그림이 안 보여요", interactive=True)
            with gr.Row():
                report_send = gr.Button("신고 보내기", variant="primary")
                report_cancel = gr.Button("취소")
        skip_btn = gr.Button("⏭ 이 문제 건너뛰기", visible=False)

    # 5. 결과
    with gr.Column(visible=False) as summary_col:
        summary_md = gr.Markdown()
        again_btn = gr.Button("🏠 처음 카드로", elem_classes="big")

STEPS = {"welcome": welcome_col, "area": area_col, "unit": unit_col, "level": level_col,
         "quiz": quiz_col, "summary": summary_col}
ALL = [ctx, who_md, say, msg, *STEPS.values(), intent_query, intent_md, *unit_groups.values(), *area_btns.values(), *unit_btns.values(),
       *level_btns.values(), q_md, q_img, radio, checks, text, pad_col, preview_md, submit_btn, result_md, sol_img, next_btn, summary_md,
       mentor_col, mentor_md, mentor_pick, mentor_btn, report_btn, report_col, report_kind, report_note, skip_btn]


def view(step: str, area: str | None = None, **kw) -> dict:
    """어느 화면을 보여 줄지 + 바꿀 값들을 한 번에 돌려준다. (dict 로 돌려주면 적은 것만 바뀜. 모르는 step 이면 모두 숨김)"""
    out = {comp: _vis(name == step) for name, comp in STEPS.items()}
    out.update({g: _vis(step == "unit" and aid == area) for aid, g in unit_groups.items()})
    out[msg] = ""
    names = {"ctx": ctx, "who": who_md, "say": say, "msg": msg, "q_md": q_md, "radio": radio, "checks": checks,
             "text": text, "pad": pad_col, "preview": preview_md, "q_img": q_img, "sol_img": sol_img,
             "submit": submit_btn, "result": result_md, "next": next_btn, "summary": summary_md,
             "mentor": mentor_col, "mentor_md": mentor_md, "mentor_pick": mentor_pick, "mentor_btn": mentor_btn,
             "report": report_btn, "report_col": report_col, "skip": skip_btn,
             **{f"lv_{lv}": b for lv, b in level_btns.items()}}
    for k, v in kw.items():
        out[names[k]] = v
    return out


def unit_name(uid):
    return next((u["name"] for u in _UNITS if u["id"] == uid), uid)


def card_visibility(c) -> dict:
    """이 사용자가 풀 수 있는 문제가 있는 영역·단원 카드만 보이게 한다. 보일 카드가 하나도 없으면 False 도 함께 돌려준다."""
    t = T(c)
    out, any_visible = {}, False
    usable = {u["id"]: bool(t.pool.usable_levels(u["id"], t.rules)) for u in _UNITS}
    for aid, b in area_btns.items():
        show = any(usable[u["id"]] for u in _UNITS if aid in u["areas"])
        out[b] = _vis(show)
        any_visible = any_visible or show
    for (aid, uid), b in unit_btns.items():
        out[b] = _vis(usable[uid])
    return out, any_visible


def current_user(request) -> dict | None:
    try:
        cookies = request.request.cookies
    except AttributeError:
        cookies = getattr(request, "cookies", None) or {}
    return auth.user_from_cookies(cookies, SECRET)


# ------------------------------------------------------------------ 동작
def who_line(u: dict) -> str:
    """위쪽 사용자 줄: 첫 줄은 이름·역할, 둘째 줄은 짧은 메뉴(문제 풀기·내 기록·[교사|관리자]·로그아웃) 한 줄."""
    who_name = (u.get("label") + " " if u.get("label") else "") + u["name"]
    links = ["[✏️ 문제 풀기](/app)", "[📅 내 기록](/me)"]       # 학생은 이 둘 + 로그아웃 (반복 오답은 내 기록 화면 메뉴에서)
    if u["role"] == "teacher":
        links.append("[👩‍🏫 교사](/teacher)")
    if u["role"] == "admin":
        links.append("[🛠️ 관리자](/admin)")               # 오류 신고·학년도 전환은 관리자 화면 메뉴에서
    links.append("[로그아웃](/logout)")
    return f"👤 **{who_name}** ({ROLE_KO.get(u['role'], u['role'])})  \n" + " · ".join(links)


def on_load(request: gr.Request):
    if not AUTH_ON:
        return view("welcome", who="")
    u = current_user(request)
    if not u:
        return view("none", say="## 로그인이 필요해요\n[로그인 화면으로 가기](/login)")
    c = {"uid": u["uid"], "email": u["email"], "name": u["name"], "role": u["role"], "label": u.get("label") or ""}
    cards, any_visible = card_visibility(c)
    who = who_line(u)
    if not any_visible:
        out = view("none", ctx=c, who=who, say=f"## 안녕, {u['name']}! 👋\n아직 학생에게 공개된 문제가 없어요. 선생님이 준비하는 중이에요. 🙏")
    else:
        out = view("area", ctx=c, who=who, say=f"## 반가워, {u['name']}! 👋\n왔구나. 먼저 공부하고 싶은 **영역 카드**를 골라 볼래?")
    out.update(cards)
    return out


def on_hello(name, c):
    name = (name or "").strip() or "친구"
    c = {"name": name, "role": "teacher"}
    out = view("area", ctx=c, say=f"## 반가워, {name}! 👋\n왔구나. 먼저 공부하고 싶은 **영역 카드**를 골라 볼래?")
    out.update(card_visibility(c)[0])
    return out


def go_welcome():
    return view("welcome" if not AUTH_ON else "none", say="" if not AUTH_ON else "## 로그인이 필요해요\n[로그인 화면으로 가기](/login)")


def pick_area(aid, c):
    c = dict(c or {}, area=aid)
    c.pop("_intent_tutor", None)
    nm = c.get("name", "친구")
    return view("unit", area=aid, ctx=c, say=f"## 좋아, {nm}!\n이제 풀어 보고 싶은 **단원 카드**를 눌러 봐. 🃏")


def pick_unit(uid, c):
    c = dict(c or {}, unit=uid)
    c.pop("_intent_tutor", None)
    t = T(c)
    n = t.pool.counts(uid)                           # 이 사용자에게 실제로 나오는 문항 수
    usable = set(t.pool.usable_levels(uid, t.rules))
    counts = f"하: {n['low']}, 중: {n['mid']}, 상: {n['high']}"
    vis = {f"lv_{lv}": _vis(lv in usable) for lv in LEVELS}
    return view("level", ctx=c, say=f"## {unit_name(uid)} 🙌 &nbsp; <small>{counts}</small>\n"
                                    "좋은 선택이야! 어느 난이도부터 시작해 볼까?", **vis)


def back_area(c):
    return view("area", say="## 영역 카드를 다시 골라 볼래?")


def back_unit(c):
    return pick_area((c or {}).get("area"), c or {})


def render_question(c):
    t = T(c)
    st = c["st"]
    info = t.current(st)
    if info is None:
        t.save_log(st, who=c.get("name", "teacher"))
        md = format_summary_md(t.finish_summary(st), teacher=is_teacher(c))
        return view("summary", ctx=c, say=f"## 수고했어, {c.get('name', '친구')}! 🎉", summary=md)
    n = len(info["choices"])
    labels = list(CIRCLED[:n]) if n else list(CIRCLED)
    mc = info["is_mc"]
    qid_tag = ("  \n`ID: " + str(info["view"]["id"]) + "`") if is_teacher(c) else ""
    v = info["view"]
    # 보기가 그림이면 원본 문항 이미지(번호 있음), 아니면 그림, 그림이 없는 B등급이면 원본 문항 이미지 (app/images.py)
    paths, pic_label = question_picture_paths(v, info["choices"])
    pic = load_stack(paths)
    if pic is None and pic_label == "그림" and v.get("show_item_image") and v.get("item_image_path"):
        pic, pic_label = load_stack([v["item_image_path"]]), "원본 문항"     # 그림을 못 읽으면 원본으로 한 번 더
    moved = next((f.split(":", 1)[1] for f in st["session"].flags if f.startswith("start_moved:")), None)
    note = ""
    if moved and not st["session"].log:
        src, dst = moved.split("->", 1)
        note = f"ℹ️ '{LEVEL_KO[src]}' 난이도 문항이 없어 가까운 '{LEVEL_KO[dst]}' 난이도로 시작해요."
    c["shown_qid"] = str(v["id"])                        # 오류 신고가 가리킬 문항
    return view("quiz", ctx=c, say="", msg=note,
                report=gr.update(visible=reports_on(), interactive=True), report_col=_vis(False), skip=_vis(False),
                q_img=gr.update(value=pic, visible=pic is not None, label=pic_label),
                sol_img=gr.update(value=None, visible=False),
                q_md=f"### {info['header']}" + qid_tag + "\n\n" + format_question_md(info),
                radio=gr.update(choices=labels, value=None, visible=mc and not info["multi"]),
                checks=gr.update(choices=labels, value=[], visible=mc and info["multi"]),
                text=gr.update(value="", visible=not mc), pad=_vis(not mc), preview=gr.update(value="", visible=not mc),
                submit=gr.update(visible=True, interactive=True), result="", next=_vis(False), mentor=_vis(False))


def pick_level(lv, c):
    c = dict(c or {})
    if "unit" not in c:
        return go_welcome()
    c["st"] = T(c).start(c["unit"], LEVEL_KO[lv])
    return render_question(c)


def natural_start(query, c):
    """단원명이면 기존 난이도 선택으로, 상황형 질의면 가장 가까운 공개 문항으로 이동."""
    query = (query or "").strip()
    c = dict(c or {})
    if not query:
        return {intent_md: "공부하고 싶은 단원이나 상황을 입력해 주세요."}

    t = T(c)
    level = level_from_text(query)
    units = [u for u in _UNITS if t.pool.usable_levels(u["id"], t.rules)]
    unit_matches = rank_units(query, units)
    if unit_matches and unit_matches[0][0] >= 10:
        best_score, unit = unit_matches[0]
        if len(unit_matches) > 1 and unit_matches[1][0] >= best_score * 0.88:
            picks = " · ".join(f"{m['name']} ({'중학교 복습' if m['level']=='middle' else '고등'})" for _, m in unit_matches[:3])
            return {intent_md: f"비슷한 단원이 여럿 있어요: **{picks}**. `중학교 확률` 또는 `고등 확률`처럼 범위를 적어 주세요."}
        c["area"] = (unit.get("areas") or [None])[0]
        c["unit"] = unit["id"]
        c.pop("_intent_tutor", None)
        out = pick_unit(unit["id"], c)
        out[intent_md] = f"추천 단원: **{unit['name']}**. 난이도를 골라 주세요." if level is None else f"추천: **{unit['name']} · {LEVEL_KO[level]}**"
        if level is not None:
            out.update(pick_level(level, c))
        return out

    matches = rank_questions(query, [x for k, x in t.pool.by_id.items() if k not in t.pool.hidden], limit=5)
    if not matches or matches[0][0] < 2:
        return {intent_md: "가까운 문항을 찾지 못했어요. 단원 이름을 입력하거나 영역 카드를 골라 주세요."}
    score, q = matches[0]
    unit = next((u for u in _UNITS if u["id"] == q.get("unit_id")), None)
    if not unit:
        return {intent_md: "문항의 단원 정보를 확인하지 못했어요. 영역 카드를 골라 주세요."}
    qlevel = q.get("difficulty") if q.get("difficulty") in LEVELS else "low"
    requested = level or qlevel
    direct_rules = Rules(min_problems=1, max_problems=1, min_pool=1)
    c["_intent_tutor"] = Tutor(Pool([q]), [unit], rules=direct_rules)
    c["unit"] = unit["id"]
    c["area"] = (unit.get("areas") or [None])[0]
    c["st"] = c["_intent_tutor"].start(unit["id"], LEVEL_KO[requested])
    out = render_question(c)
    out[intent_md] = f"내용이 가까운 **{unit['name']} · {LEVEL_KO[qlevel]}** 문제를 열었어요. 문항 본문과 보기의 단어가 겹치는 정도로 추천했습니다."
    return out


def on_submit(radio_v, checks_v, text_v, c):
    if not c or "st" not in c:
        return go_welcome()
    t = T(c)
    info = t.current(c["st"])
    if info is None:
        return render_question(c)
    resp = checks_v if info["multi"] else (radio_v if info["is_mc"] else (text_v or "").strip())
    if not resp:
        return {msg: "⚠️ 답을 먼저 입력하거나 선택하세요."}
    res = t.submit(c["st"], resp)
    t.log_answer(c["st"], res, who=c.get("name", "teacher"))
    if STORE is not None and c.get("role") == "student" and c.get("uid"):     # 교사·관리자의 시험 풀이는 통계에 넣지 않음
        e = c["st"]["session"].log[-1]
        STORE.log_answer(c["uid"], c["st"].get("sid", ""), c["st"]["session"].unit_id, e["qid"], e["phase"],
                         e["level"], e["correct"], res["done"])
    spic = load_stack(res["reveal"].get("solution_figure_paths"))
    out = {msg: "", submit_btn: gr.update(interactive=False), result_md: format_result_md(res),
           sol_img: gr.update(value=spic, visible=spic is not None),
           next_btn: gr.update(visible=True, value="결과 보기" if res["done"] else "다음 문제")}
    sess = c["st"]["session"]
    last = sess.log[-1] if sess.log else {}
    if last and not last["correct"] and last["qid"] in sess.stuck:          # 방금 '반복 오답'이 됨
        out.update(mentor_offer(c, sess.unit_id, last["qid"]))
    return out


# ------------------------------------------------------------------ 문항 오류 신고 (db/008_question_reports.sql)
REPORT_SEND = None                                     # 메일 보내는 함수 (None 이면 reports.notify_async). 시험에서 바꿔 끼움
_REPORTS = {"at": 0.0, "on": False}
REPORTS_TTL = 300                                      # 신고 표가 있는지 5분에 한 번만 확인


def clear_reports_cache() -> None:
    _REPORTS["at"] = 0.0


def reports_on() -> bool:
    """신고 버튼을 보일지: 정식 실행(저장소 있음)이고 008 SQL 을 실행했을 때."""
    if STORE is None:
        return False
    if time.time() - _REPORTS["at"] > REPORTS_TTL:
        try:
            on = bool(STORE.reports_ready())
        except Exception:
            on = False
        _REPORTS.update(at=time.time(), on=on)
    return _REPORTS["on"]


def load_hidden() -> int:
    """앱 시작 때 DB 의 숨김 문항(question_flags)을 학생 출제에 적용한다."""
    if STORE is None:
        return 0
    try:
        ids = STORE.hidden_qids()
    except Exception:
        return 0
    for qid in ids:
        TUTORS["student"].pool.hide(qid)
    return len(ids)


def on_report_open(c):
    return {msg: "", report_col: _vis(True), report_kind: gr.update(value=None), report_note: gr.update(value="")}


def on_report_cancel(c):
    return {report_col: _vis(False)}


REPORT_MSG = {"ok": "🙏 신고 고마워! 선생님이 확인할게.", "dup": "🙏 오늘 이미 신고한 문제예요. 고마워!",
              "limit": "오늘은 신고를 더 보낼 수 없어요(하루 10건). 선생님께 직접 알려 줘.",
              "bad": "⚠️ 이 문제는 신고할 수 없어요.", "off": "지금은 신고 기능을 쓸 수 없어요.",
              "fail": "⚠️ 신고를 저장하지 못했어요. 잠시 뒤 다시 해 주세요."}


def on_report_send(kind, note, c):
    if not c or "st" not in c or not c.get("shown_qid"):
        return {msg: "⚠️ 신고할 문제를 찾지 못했어요."}
    if not kind:
        return {msg: "⚠️ 어떤 오류인지 먼저 골라 줘."}
    t, qid, sess = T(c), c["shown_qid"], c["st"]["session"]
    answered = sess.pending != qid
    q = t.pool.by_id.get(qid) or {}
    v = public_view(q)
    snap = {"stem": str(v.get("stem_md") or "")[:4000], "choices": list(v.get("choices") or []),
            "figure_paths": list(v.get("figure_paths") or []), "answered": answered,   # 정답·해설은 넣지 않음
            "source": q.get("source") or "", "source_ref": q.get("source_ref") or ""}  # 원본 번호 (보정할 때 찾기용)
    last = next((e for e in reversed(sess.log) if e["qid"] == qid), None) if answered else None
    if last:
        snap.update(correct=bool(last["correct"]), phase=last["phase"])
    res = R.submit_report(STORE, TUTORS["student"].pool, {"uid": c.get("uid"), "role": c.get("role", "student")},
                          qid, kind, note, "quiz", snap, send=REPORT_SEND, known=t.pool.by_id)
    text = REPORT_MSG[res["code"]]
    if res["code"] == "fail":
        return {msg: text}                                # 패널은 열어 두어 다시 보낼 수 있게
    if res["code"] == "ok" and res["hidden"]:
        text += " 이 문제는 다른 친구들에게 잠시 숨겼어요."
    out = {msg: text, report_col: _vis(False)}
    if res["code"] in ("ok", "dup"):
        out[report_btn] = gr.update(interactive=False)
        out[skip_btn] = _vis(not answered)
    return out


def on_skip(c):
    if not c or "st" not in c:
        return go_welcome()
    if T(c).skip(c["st"]) is None:
        return {msg: "이미 답을 낸 문제는 건너뛸 수 없어요. '다음 문제'를 눌러 줘."}
    out = render_question(c)
    out[msg] = "⏭ 신고한 문제는 건너뛰었어요. 다음 문제로 가자!"
    return out


# ------------------------------------------------------------------ 멘토 연결 (db/007_mentoring.sql)
_MENTOR_CACHE: dict[str, tuple[float, dict]] = {}      # 학급 id -> (시각, 단원별 멘토 표)
MENTOR_TTL = 600                                       # 10분 동안 학급 명단·기록 조회를 다시 쓰지 않음


def clear_mentor_cache(cid: str | None = None) -> None:
    """교사·학생 화면에서 멘토 설정이 바뀌면 학급 캐시를 즉시 비운다."""
    if cid:
        _MENTOR_CACHE.pop(cid, None)
    else:
        _MENTOR_CACHE.clear()


def active_qids() -> set:
    """지금 학생에게 출제 중인 문항 id. 출제에서 빠진(퇴역·비공개) 문항의 반복 오답은 멘토 자격·학급 표에서 뺀다."""
    return set(TUTORS["student"].pool.by_id)


def class_mentor_view(c: dict) -> dict:
    """이 학생 학급의 단원별 멘토 표 (멘토 기능이 꺼져 있거나 표가 없으면 빈 dict)."""
    if STORE is None or c.get("role") != "student" or not c.get("uid") or not c.get("email"):
        return {}
    from app.store import StoreError, today_kst
    try:
        classes = STORE.classes_for({"role": "student", "email": c["email"]})
        if not classes:
            return {}
        cid = classes[0]["id"]
        hit = _MENTOR_CACHE.get(cid)
        if hit and time.time() - hit[0] < MENTOR_TTL:
            return hit[1]
        view = {}
        if STORE.mentoring_ready() and STORE.class_mentoring_on(cid):
            students = STORE.students_of([cid])
            ids = [s["id"] for s in students]
            rows = STORE.answers_of_many(ids, today_kst() - timedelta(days=365))
            view = B.class_view(students, rows, STORE.mentor_optins(ids), STORE.taught_counts(ids), active_qids())
        _MENTOR_CACHE[cid] = (time.time(), view)
        return view
    except StoreError:
        return {}


def mentor_offer(c: dict, unit_id: str, qid: str) -> dict:
    """반복 오답이 된 문제 아래에 멘토 안내를 붙인다. 교사·관리자 시험 풀이에는 보이지 않는다."""
    if c.get("role") != "student":
        return {}
    mentors = B.mentors_for(class_mentor_view(c), unit_id, c.get("uid"))
    if not mentors:
        return {mentor_col: _vis(True), mentor_pick: gr.update(visible=False), mentor_btn: gr.update(visible=False),
                mentor_md: "🤔 **이 문제는 여러 번 틀렸어요.** 쉬는 시간에 선생님이나 친구에게 물어보고 같이 풀어 봐요!"}
    opts = {m["id"]: m["name"] for m in mentors}
    choices = [(f"{m['name']} ({m['label']})", m["id"]) for m in mentors]
    c["mentor_opts"], c["mentor_q"] = opts, [unit_id, qid]
    names = ", ".join(f"**{lbl}**" for lbl, _ in choices)
    return {ctx: c, mentor_col: _vis(True),
            mentor_md: "🥋 **이 문제는 여러 번 틀렸어요. 같은 반 멘토에게 물어볼까요?**  \n이 단원 멘토: " + names +
                       "  \n같이 풀어 본 뒤, 배운 친구를 골라 아래 버튼을 눌러 주세요.",
            mentor_pick: gr.update(choices=choices, value=None, visible=True),
            mentor_btn: gr.update(visible=True, interactive=True)}


def on_mentor(pick, c):
    c = dict(c or {})
    name = (c.get("mentor_opts") or {}).get(pick)
    if not pick or not name:
        return {msg: "⚠️ 배운 친구를 먼저 골라 주세요."}
    unit_id, qid = (c.get("mentor_q") or [None, None])
    if not unit_id:
        return {msg: "⚠️ 단원 정보를 찾을 수 없어요."}
    ok = STORE is not None and STORE.log_mentoring(pick, c.get("uid"), unit_id, qid)
    done = f"🙏 고마워요! **{name}** 에게 배운 것을 기록했어요. 가르친 친구의 멘토 단이 올라가요." if ok \
        else "기록하지 못했어요. 잠시 뒤 다시 눌러 주세요."
    return {msg: "", mentor_md: done, mentor_pick: gr.update(visible=not ok), mentor_btn: gr.update(visible=not ok)}


def answer_preview(v):
    """답 칸의 글자를 채점과 같은 규칙(to_latex)으로 바꿔 수식 모양으로 보여 준다."""
    v = (v or "").strip()
    if not v:
        return ""
    tex = to_latex(v)
    if not tex or "$" in tex:
        return ""
    return f"미리보기: ${tex}$"


def on_next(c):
    if not c or "st" not in c:
        return go_welcome()
    return render_question(c)


def on_again(c):
    c = {k: v for k, v in (c or {}).items() if k in ("uid", "email", "name", "role", "label")}
    nm = c.get("name", "친구")
    return view("area", ctx=c, say=f"## 또 왔구나, {nm}! 👋\n이번엔 어떤 영역을 해 볼까?")


with demo:  # 버튼 연결은 반드시 Blocks 안에서 해야 합니다
    demo.load(on_load, None, ALL)
    hello_btn.click(on_hello, [name_box, ctx], ALL)
    intent_query.submit(natural_start, [intent_query, ctx], ALL)   # 바로 찾기: Enter 또는 칸 안 '찾아서 시작' 버튼
    for _aid, _b in area_btns.items():
        _b.click(lambda c, a=_aid: pick_area(a, c), [ctx], ALL)
    for (_aid, _uid), _b in unit_btns.items():
        _b.click(lambda c, u=_uid: pick_unit(u, c), [ctx], ALL)
    for _lv, _b in level_btns.items():
        _b.click(lambda c, l=_lv: pick_level(l, c), [ctx], ALL)
    back_to_area.click(back_area, [ctx], ALL)
    back_to_unit.click(back_unit, [ctx], ALL)
    submit_btn.click(on_submit, [radio, checks, text, ctx], ALL)
    for _pb, _tok in pad_btns:
        _pb.click(lambda v, t=_tok: (v or "") + t, [text], [text])
    back_btn.click(lambda v: (v or "")[:-1], [text], [text])
    clear_btn.click(lambda v: "", [text], [text])
    text.change(answer_preview, [text], [preview_md])
    next_btn.click(on_next, [ctx], ALL)
    mentor_btn.click(on_mentor, [mentor_pick, ctx], ALL)
    report_btn.click(on_report_open, [ctx], ALL)                    # 🚩 문제에 오류가 있어요
    report_cancel.click(on_report_cancel, [ctx], ALL)
    report_send.click(on_report_send, [report_kind, report_note, ctx], ALL)
    skip_btn.click(on_skip, [ctx], ALL)
    again_btn.click(on_again, [ctx], ALL)


# 점심시간에 학생 100여 명이 동시에 누르므로, 같은 동작을 여러 명이 한꺼번에 처리하게 한다 (기본은 한 번에 1명씩)
try:
    demo.queue(default_concurrency_limit=int(os.environ.get("CONCURRENCY", "30")))
except TypeError:                                         # 옛 Gradio 버전
    demo.queue()


if __name__ == "__main__":
    pw = os.environ.get("TEACHER_PASSWORD")
    demo.launch(auth=("teacher", pw) if pw else None,
                server_name=os.environ.get("HOST", "127.0.0.1"),
                server_port=int(os.environ["PORT"]) if os.environ.get("PORT") else None, **LAUNCH_CSS)
