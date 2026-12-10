"""관리자 통계: 학년·반·월별 지표, 멘토링 효과 비교, 반 비교, 순열 검정, SVG 꺾은선 그래프.
모두 순수 함수(네트워크·DB 없음)라 운영 데이터와 체험 데이터에 같은 코드를 쓴다.

지표 (반 x 월)
    참여율      그 달에 한 문제라도 푼 학생 / 학급 학생 수
    정답률      맞힌 제출 / 전체 제출 (재도전 포함)
    목표 달성률  하루 목표(재도전 제외 3문제) 를 채운 '학생-날' / (학생 수 x 그 달 학교 오는 날)
    멘토링      그 반 학생이 '배웠어요'를 누른 횟수
효과 분석 (관찰 자료라 인과를 단정하지 않는다)
    ① 멘토링 전후 vs 같은 조건 비교 집단: 멘토 연결이 켜진 반에서 도움을 받은 학생(그 단원 첫 도움)과,
       멘토 연결이 꺼진 반에서 같은 상황(한 날 한 단원에서 2문제 이상 틀림)이 생긴 학생을 같은 방식으로 잰다.
       전 = 그날 이전 그 단원 최근 10문제 정답률, 후 = 그날 이후 처음 10문제 정답률 (양쪽 3문제 이상일 때만).
       '많이 틀린 다음에는 원래 실력으로 돌아가며 오르기 쉽다(평균으로의 회귀)'는 점을 비교 집단으로 덜어 낸다.
    ② 반 비교: 학생마다 첫 달과 마지막 달의 정답률 차이(각 달 5문제 이상)를 켜진 반과 꺼진 반으로 나눠 비교.
    검정: 두 집단 평균 차이의 순열 검정(집단 이름표를 섞어 5000번, 양쪽, 시드 고정), 효과 크기 Cohen's d.
"""
from __future__ import annotations

import calendar
import html
import math
import random
from collections import defaultdict
from datetime import date

GOAL = 3
# 그래프 색: dataviz 기준 팔레트의 범주 1~3번(파랑·주황·청록). 세 반까지는 어떤 두 색끼리도 색각 이상 구분 검증 통과.
# 네 번째부터는 같은 회색 계열로 접고 표·이름표로 구분한다(색을 새로 만들지 않음).
SERIES = ["#257de0", "#f47230", "#00b894"]
OTHER = "#8c8c8c"


def month_of(day: str) -> str:
    return str(day)[:7]


def school_days_in_month(month: str, exceptions: set[str], start: date | None = None, until: date | None = None) -> int:
    """그 달의 학교 오는 날(평일, 예외일 제외). 학기 시작(start) 전과 오늘(until) 뒤의 날은 세지 않는다
    (진행 중인 달·학기 첫 달의 목표 달성률이 부당하게 낮아지지 않게)."""
    y, m = int(month[:4]), int(month[5:7])
    n = calendar.monthrange(y, m)[1]
    days = (date(y, m, d) for d in range(1, n + 1))
    return sum(1 for d in days if d.weekday() < 5 and d.isoformat() not in exceptions
               and (start is None or d >= start) and (until is None or d <= until))


def _grade_of(class_id: str) -> int:
    try:
        return int(str(class_id).split("-")[0])
    except ValueError:
        return 0


# ================================================================ 반 x 월 표
def class_month_table(answers: list[dict], students: list[dict], mentoring: list[dict], exceptions: set[str],
                      goal: int = GOAL, start: date | None = None, until: date | None = None) -> list[dict]:
    cls_of = {s["id"]: s["class_id"] for s in students}
    size: dict[str, int] = defaultdict(int)
    for s in students:
        size[s["class_id"]] += 1
    acc = defaultdict(lambda: {"answers": 0, "correct": 0, "active": set(), "goal": defaultdict(int), "mentoring": 0})
    months = set()
    for r in answers:
        c = cls_of.get(r["student_id"])
        if not c:
            continue
        m = month_of(r["day"])
        months.add(m)
        a = acc[(c, m)]
        a["answers"] += 1
        a["correct"] += 1 if r.get("correct") else 0
        a["active"].add(r["student_id"])
        if r.get("phase") != "retry":
            a["goal"][(r["student_id"], str(r["day"])[:10])] += 1
    for r in mentoring:
        c = cls_of.get(r.get("mentee_id"))
        if c:
            m = month_of(r.get("day") or r.get("created_at"))
            months.add(m)
            acc[(c, m)]["mentoring"] += 1
    out = []
    for c in sorted(size, key=lambda c: tuple(int(x) if x.isdigit() else 0 for x in str(c).split("-"))):
        for m in sorted(months):
            a = acc.get((c, m))
            n, sd = size[c], school_days_in_month(m, exceptions, start, until)
            answers_n = a["answers"] if a else 0
            out.append({
                "grade": _grade_of(c), "class_id": c, "month": m, "students": n,
                "active": len(a["active"]) if a else 0,
                "participation": (len(a["active"]) / n) if a and n else 0.0,
                "answers": answers_n,
                "accuracy": (a["correct"] / answers_n) if answers_n else None,
                "goal_rate": (sum(1 for v in a["goal"].values() if v >= goal) / (n * sd)) if a and n and sd else 0.0,
                "mentoring": a["mentoring"] if a else 0,
            })
    return out


def grade_month_table(table: list[dict]) -> list[dict]:
    """반 표를 학년으로 합친다 (학생 수로 가중)."""
    g = defaultdict(lambda: {"students": 0, "active": 0, "answers": 0, "correct": 0.0, "goal_num": 0.0, "mentoring": 0})
    for r in table:
        x = g[(r["grade"], r["month"])]
        x["students"] += r["students"]
        x["active"] += r["active"]
        x["answers"] += r["answers"]
        x["correct"] += (r["accuracy"] or 0) * r["answers"]
        x["goal_num"] += r["goal_rate"] * r["students"]
        x["mentoring"] += r["mentoring"]
    return [{"grade": k[0], "month": k[1], "students": v["students"], "active": v["active"],
             "participation": v["active"] / v["students"] if v["students"] else 0.0, "answers": v["answers"],
             "accuracy": v["correct"] / v["answers"] if v["answers"] else None,
             "goal_rate": v["goal_num"] / v["students"] if v["students"] else 0.0, "mentoring": v["mentoring"]}
            for k, v in sorted(g.items())]


# ================================================================ 검정
def _mean(xs):
    return sum(xs) / len(xs) if xs else None


def permutation_p(a: list[float], b: list[float], iters: int = 5000, seed: int = 2026) -> float | None:
    """두 집단 평균 차이가 우연(이름표를 섞은 것)으로 이만큼 클 확률. 양쪽 검정. 한쪽이 2개 미만이면 None."""
    if len(a) < 2 or len(b) < 2:
        return None
    obs = abs(_mean(a) - _mean(b))
    pooled, na = list(a) + list(b), len(a)
    rng = random.Random(seed)
    hit = 0
    for _ in range(iters):
        rng.shuffle(pooled)
        if abs(_mean(pooled[:na]) - _mean(pooled[na:])) >= obs - 1e-12:
            hit += 1
    return (hit + 1) / (iters + 1)


def cohen_d(a: list[float], b: list[float]) -> float | None:
    if len(a) < 2 or len(b) < 2:
        return None
    ma, mb = _mean(a), _mean(b)
    va = sum((x - ma) ** 2 for x in a) / (len(a) - 1)
    vb = sum((x - mb) ** 2 for x in b) / (len(b) - 1)
    sd = math.sqrt(((len(a) - 1) * va + (len(b) - 1) * vb) / (len(a) + len(b) - 2))
    if sd == 0:
        return None                                       # 집단 안 흩어짐이 없으면 효과 크기를 정의할 수 없음
    return (ma - mb) / sd


def interpret(diff: float | None, p: float | None, n1: int, n2: int) -> str:
    if p is None or diff is None or min(n1, n2) < 10:
        return "사례가 적어(각 집단 10건 미만) 판단하기 어렵습니다. 기록이 더 쌓인 뒤 다시 보세요."
    pp = f"{diff * 100:+.1f}%p"
    if p < 0.05:
        return (f"차이 {pp}: 우연만으로 이 정도 차이가 날 가능성은 낮습니다(p = {p:.3f}). "
                "다만 학생을 무작위로 나누지 않았으므로 멘토링 때문이라고 단정할 수는 없습니다 "
                "(반 분위기, 담임의 지도 방식, 진도 차이 등이 함께 작용했을 수 있음).")
    return f"차이 {pp}: 우연으로도 생길 수 있는 크기의 차이입니다(p = {p:.3f}). 효과가 있다고 말하기 어렵습니다."


def _acc(rs):
    return sum(1 for r in rs if r.get("correct")) / len(rs) if rs else None


def _by_student_unit(answers):
    out = defaultdict(list)
    for r in sorted(answers, key=lambda r: (str(r.get("answered_at") or r["day"]))):
        out[(r["student_id"], r["unit_id"])].append(r)
    return out


def _pre_post(rows: list[dict], day: str, k: int, need: int):
    pre = [r for r in rows if str(r["day"])[:10] < day][-k:]
    post = [r for r in rows if str(r["day"])[:10] > day][:k]
    if len(pre) < need or len(post) < need:
        return None
    return _acc(pre), _acc(post)


def _group(pairs):
    pre = [p for p, _ in pairs]
    post = [q for _, q in pairs]
    return {"n": len(pairs), "pre": _mean(pre), "post": _mean(post),
            "gain": _mean([q - p for p, q in pairs]), "gains": [q - p for p, q in pairs]}


def mentoring_effect(answers: list[dict], mentoring: list[dict], students: list[dict], on_classes: set[str],
                     k: int = 10, need: int = 3, trigger: int = 2) -> dict:
    cls_of = {s["id"]: s["class_id"] for s in students}
    rows = _by_student_unit(answers)
    first_help: dict[tuple, str] = {}
    for m in sorted(mentoring, key=lambda m: str(m.get("day") or m.get("created_at"))):
        key = (m["mentee_id"], m["unit_id"])
        if cls_of.get(m["mentee_id"]) in on_classes and key not in first_help:
            first_help[key] = str(m.get("day") or m.get("created_at"))[:10]
    mentored = [x for key, d in first_help.items() if (x := _pre_post(rows.get(key, []), d, k, need))]
    wrong_day: dict[tuple, dict] = defaultdict(lambda: defaultdict(int))
    for (sid, unit), rs in rows.items():
        if cls_of.get(sid) in on_classes or cls_of.get(sid) is None:
            continue
        for r in rs:
            if not r.get("correct"):
                wrong_day[(sid, unit)][str(r["day"])[:10]] += 1
    comp = []
    for key, days in wrong_day.items():
        for d in sorted(d for d, n in days.items() if n >= trigger):   # 앞뒤 기록이 충분한 첫 날 (없으면 그 학생·단원은 빠짐)
            if x := _pre_post(rows[key], d, k, need):
                comp.append(x)
                break
    gm, gc = _group(mentored), _group(comp)
    diff = (gm["gain"] - gc["gain"]) if gm["n"] and gc["n"] else None
    return {"mentored": gm, "comparison": gc, "diff": diff, "p": permutation_p(gm["gains"], gc["gains"]),
            "d": cohen_d(gm["gains"], gc["gains"])}


def class_change(answers: list[dict], students: list[dict], on_classes: set[str], need: int = 5) -> dict:
    cls_of = {s["id"]: s["class_id"] for s in students}
    months = sorted({month_of(r["day"]) for r in answers if r["student_id"] in cls_of})
    if len(months) < 2:
        return {"first": months[0] if months else None, "last": None, "on": _group([]), "off": _group([]),
                "diff": None, "p": None, "d": None}
    first, last = months[0], months[-1]
    per = defaultdict(lambda: {first: [], last: []})
    for r in answers:
        m = month_of(r["day"])
        if r["student_id"] in cls_of and m in (first, last):
            per[r["student_id"]][m].append(r)
    on, off = [], []
    for sid, d in per.items():
        if len(d[first]) >= need and len(d[last]) >= need:
            (on if cls_of[sid] in on_classes else off).append((_acc(d[first]), _acc(d[last])))
    g_on, g_off = _group(on), _group(off)
    diff = (g_on["gain"] - g_off["gain"]) if g_on["n"] and g_off["n"] else None
    return {"first": first, "last": last, "on": g_on, "off": g_off, "diff": diff,
            "p": permutation_p(g_on["gains"], g_off["gains"]), "d": cohen_d(g_on["gains"], g_off["gains"])}


# ================================================================ SVG 꺾은선 그래프
def _nice_top(v: float) -> float:
    """눈금 4칸이 깔끔한 정수가 되는 위 끝 (예: 68 -> 80, 7 -> 8)"""
    if v <= 4:
        return 4
    step = 10 ** (len(str(int(v))) - 1)
    for k in (1, 2, 4, 5, 8, 10):
        if k * step >= v and (k * step) % 4 == 0:
            return k * step
    return math.ceil(v / (4 * step)) * 4 * step


def _spread(ys: list[float], gap: float, lo: float, hi: float) -> list[float]:
    """끝점 이름표가 겹치지 않게 세로 위치를 gap 이상 벌린다 (순서 유지)."""
    order = sorted(range(len(ys)), key=lambda i: ys[i])
    out = list(ys)
    prev = lo - gap
    for i in order:
        out[i] = max(out[i], prev + gap)
        prev = out[i]
    over = prev - hi
    if over > 0:
        for i in order:
            out[i] -= over
    return out


def line_chart(title: str, months: list[str], series: dict[str, list], percent: bool = False,
               ongoing: str | None = None, width: int = 360, height: int = 230) -> str:
    """한 지표 = 한 그래프(축 하나). 선 2px, 점 8px(흰 테두리 2px), 범례 + 마지막 점 옆 이름표(겹치지 않게),
    점마다 마우스를 올리면 값. ongoing 달(진행 중인 달)은 축 이름에 '*' 를 붙인다."""
    L, R, T, B = 40, 66, 34, 30
    pw, ph = width - L - R, height - T - B
    vals = [v for vs in series.values() for v in vs if v is not None]
    top = 1.0 if percent else _nice_top(max(vals, default=1))
    fmt = (lambda v: f"{round(v * 100)}%") if percent else (lambda v: f"{v:g}")
    x = (lambda i: L + (pw * i / (len(months) - 1) if len(months) > 1 else pw / 2))
    y = (lambda v: T + ph - ph * (v / top if top else 0))
    e = html.escape
    parts = [f'<svg viewBox="0 0 {width} {height}" width="100%" role="img" aria-label="{e(title)}" '
             f'style="max-width:{width + 120}px;font-family:inherit">', f"<title>{e(title)}</title>"]
    for t in range(5):                                       # 옅은 가로 눈금선
        v = top * t / 4
        parts.append(f'<line x1="{L}" x2="{L + pw}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="#e6e6e6" stroke-width="1"/>')
        parts.append(f'<text x="{L - 6}" y="{y(v) + 4:.1f}" text-anchor="end" font-size="12" fill="#666">{e(fmt(v))}</text>')
    for i, m in enumerate(months):
        parts.append(f'<text x="{x(i):.1f}" y="{height - 8}" text-anchor="middle" font-size="12" fill="#666">'
                     f'{int(m[5:])}월{"*" if m == ongoing else ""}</text>')
    lx = L
    for n, label in enumerate(series):                       # 범례 (위쪽 한 줄)
        col = SERIES[n] if n < len(SERIES) else OTHER
        parts.append(f'<rect x="{lx}" y="11" width="14" height="4" rx="2" fill="{col}"/>'
                     f'<text x="{lx + 18}" y="17" font-size="12" fill="#333">{e(label)}</text>')
        lx += 18 + 12 * len(label) + 16
    ends = []
    for n, (label, vs) in enumerate(series.items()):
        col = SERIES[n] if n < len(SERIES) else OTHER
        pts = [(x(i), y(v), v, months[i]) for i, v in enumerate(vs) if v is not None]
        if len(pts) > 1:
            d = " ".join(f"{'M' if j == 0 else 'L'}{px:.1f},{py:.1f}" for j, (px, py, _, _) in enumerate(pts))
            parts.append(f'<path d="{d}" fill="none" stroke="{col}" stroke-width="2" stroke-linejoin="round"/>')
        for px, py, v, m in pts:
            parts.append(f'<g><circle cx="{px:.1f}" cy="{py:.1f}" r="10" fill="transparent"/>'
                         f'<circle cx="{px:.1f}" cy="{py:.1f}" r="4" fill="{col}" stroke="#fff" stroke-width="2"/>'
                         f"<title>{e(label)} · {e(m)} · {e(fmt(v))}</title></g>")
        if pts:
            ends.append((pts[-1], label))
    ys = _spread([p[1] + 4 for p, _ in ends], 14, T + 4, T + ph + 4)
    for ((px, _, v, _), label), ty in zip(ends, ys):         # 끝점 이름표 (글자 색은 본문 색)
        parts.append(f'<text x="{px + 8:.1f}" y="{ty:.1f}" font-size="12" fill="#333">{e(label)} {e(fmt(v))}</text>')
    parts.append("</svg>")
    return "".join(parts)
