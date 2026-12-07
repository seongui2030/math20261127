"""태권도 띠로 보는 학습 단계 (네트워크 없이 시험할 수 있는 순수 함수만).

두 가지 띠
  오늘의 띠 (달력 칸 색)   그날 어느 난이도까지 풀어 냈는지
      노란띠 = 하루 목표(3문제) 달성
      파란띠 = 목표 달성 + '중' 문제를 DAY_OK(2)개 이상 맞힘
      검은띠 = 목표 달성 + '상' 문제를 DAY_OK(2)개 이상 맞힘
  단원 띠 (쌓이는 실력)    그 단원 누적 기록(새 문제 풀이만, 다시 풀기 제외)
      노란띠 = '하' 문제 UNIT_MIN(5)개 이상, 정답률 UNIT_RATE(70%) 이상
      파란띠 = '중' 문제 같은 기준
      검은띠 = '상' 문제 같은 기준 + 그 단원에 반복 오답 없음
  단 (멘토 활동)           검은띠는 1단부터. 친구에게 가르친 횟수가 DAN_STEPS 를 넘을 때마다 한 단씩 오른다.
기준 숫자는 이 파일 위쪽 상수만 바꾸면 모든 화면에 반영된다.
"""
from __future__ import annotations

from app.store import GOAL, stuck_items

DAY_OK = 2                     # 오늘의 띠: 그 난이도에서 맞혀야 하는 문제 수
UNIT_MIN = 5                   # 단원 띠: 그 난이도에서 풀어야 하는 문제 수
UNIT_RATE = 0.7                # 단원 띠: 정답률
DAN_STEPS = (3, 10, 20)        # 가르친 횟수 3·10·20 회 -> 2·3·4단

BELTS = ("yellow", "blue", "black")
BELT_LEVEL = {"yellow": "low", "blue": "mid", "black": "high"}
BELT_KO = {"yellow": "노란띠", "blue": "파란띠", "black": "검은띠"}
BELT_ICON = {"yellow": "🟨", "blue": "🟦", "black": "⬛"}
LEVEL_KO = {"low": "하", "mid": "중", "high": "상"}


def day_stats(rows: list[dict]) -> dict[str, dict]:
    """날짜별 {'answered', 'ok': {'low','mid','high'} 맞힌 수}. 새 문제 풀이(ladder)만 센다."""
    out: dict[str, dict] = {}
    for r in rows:
        if r.get("phase") == "retry":
            continue
        d = out.setdefault(str(r["day"]), {"answered": 0, "ok": {"low": 0, "mid": 0, "high": 0}})
        d["answered"] += 1
        if r.get("correct") and r.get("level") in d["ok"]:
            d["ok"][r["level"]] += 1
    return out


def day_belt(stat: dict | None, goal: int = GOAL) -> str | None:
    if not stat or stat.get("answered", 0) < goal:
        return None
    ok = stat.get("ok") or {}
    if ok.get("high", 0) >= DAY_OK:
        return "black"
    if ok.get("mid", 0) >= DAY_OK:
        return "blue"
    return "yellow"


def day_belts(rows: list[dict], goal: int = GOAL) -> dict[str, str]:
    """{'2026-12-03': 'blue', ...} 띠가 있는 날만."""
    return {d: b for d, s in day_stats(rows).items() if (b := day_belt(s, goal))}


def _unit_counts(rows: list[dict]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for r in rows:
        if r.get("phase") == "retry" or not r.get("unit_id"):
            continue
        u = out.setdefault(r["unit_id"], {lv: [0, 0] for lv in LEVEL_KO})
        if r.get("level") in u:
            u[r["level"]][0] += 1
            u[r["level"]][1] += 1 if r.get("correct") else 0
    return out


def _passed(n_ok: list[int]) -> bool:
    n, ok = n_ok
    return n >= UNIT_MIN and ok >= UNIT_RATE * n


def unit_belts(rows: list[dict], stuck_units: set[str] | None = None) -> dict[str, dict]:
    """단원별 {'belt': None|yellow|blue|black, 'counts': {lv: [푼 수, 맞힌 수]}, 'next': 다음 띠까지 안내 글}.
    stuck_units: 반복 오답이 남아 있는 단원(검은띠 조건)."""
    stuck_units = stuck_units or set()
    out = {}
    for uid, c in _unit_counts(rows).items():
        belt = None
        for b in BELTS:
            lv = BELT_LEVEL[b]
            if _passed(c[lv]) and (b != "black" or uid not in stuck_units):
                belt = b
        out[uid] = {"belt": belt, "counts": c, "next": next_step(belt, c, uid in stuck_units)}
    return out


def next_step(belt: str | None, counts: dict, stuck: bool) -> str:
    """다음 띠까지 무엇을 하면 되는지 한 줄로."""
    if belt == "black":
        return "검은띠! 친구에게 가르치면 단이 올라가요"
    nxt = BELTS[BELTS.index(belt) + 1] if belt else "yellow"
    lv = BELT_LEVEL[nxt]
    n, ok = counts[lv]
    need_n = max(0, UNIT_MIN - n)
    # 정답률 UNIT_RATE 를 넘기려면 앞으로 몇 개를 더 맞혀야 하는지 (모두 맞힌다고 할 때)
    need_ok, nn, kk = 0, n, ok
    while nn < UNIT_MIN or kk < UNIT_RATE * nn:
        nn, kk, need_ok = nn + 1, kk + 1, need_ok + 1
        if need_ok > 50:
            break
    need = max(need_n, need_ok)
    parts = [f"'{LEVEL_KO[lv]}' 문제 {need}개 더 맞히기"] if need else []
    if nxt == "black" and stuck:
        parts.append("반복 오답 해결하기")
    return f"{BELT_ICON[nxt]} {BELT_KO[nxt]}까지: " + ", ".join(parts)


def dan(taught: int) -> int:
    """검은띠의 단. 가르친 적이 없으면 1단."""
    return 1 + sum(1 for s in DAN_STEPS if taught >= s)


def stuck_units_of(rows: list[dict], stuck_qids: set[str]) -> set[str]:
    """반복 오답 문항이 속한 단원."""
    return {r["unit_id"] for r in rows if r.get("qid") in stuck_qids and r.get("unit_id")}


def student_belts(rows: list[dict], active: set | None = None) -> dict[str, dict]:
    """한 학생의 기록(answered_at 오름차순) -> 단원 띠. 반복 오답 단원은 검은띠에서 뺀다.
    active: 출제 중인 문항 id 모음(주면 출제에서 빠진 문항의 반복 오답은 검은띠를 막지 않음)."""
    stuck = {q for (_s, q) in stuck_items([dict(r, student_id="me") for r in rows], active=active)}
    return unit_belts(rows, stuck_units_of(rows, stuck))


def class_view(students: list[dict], rows: list[dict], optins: set[str], taught: dict[str, int],
               active: set | None = None) -> dict[str, dict]:
    """학급 단원별 {'mentors': [{id,name,label,opt_in}], 'stuck': [{id,name,n}]}.
    mentors = 그 단원 검은띠 학생, stuck = 그 단원에 반복 오답이 남은 학생. rows 는 answered_at 오름차순.
    active: 출제 중인 문항 id 모음(student_belts 와 같음)."""
    by: dict[str, list] = {}
    for r in rows:
        by.setdefault(r["student_id"], []).append(r)
    names = {s["id"]: s["name"] for s in students}
    out: dict[str, dict] = {}
    for sid, mine in by.items():
        if sid not in names:
            continue
        for uid, info in student_belts(mine, active).items():
            if info["belt"] == "black":
                out.setdefault(uid, {"mentors": [], "stuck": []})["mentors"].append(
                    {"id": sid, "name": names[sid], "label": belt_label("black", taught.get(sid, 0)), "opt_in": sid in optins})
    for (sid, qid), n in stuck_items(rows, active=active).items():
        if sid not in names:
            continue
        uid = next((r["unit_id"] for r in by.get(sid, []) if r["qid"] == qid), None)
        if uid:
            lst = out.setdefault(uid, {"mentors": [], "stuck": []})["stuck"]
            hit = next((x for x in lst if x["id"] == sid), None)
            if hit:
                hit["n"] += 1
            else:
                lst.append({"id": sid, "name": names[sid], "n": 1})
    return out


def mentors_for(view: dict[str, dict], unit_id: str, exclude: str) -> list[dict]:
    """풀이 화면에 보여 줄 멘토: 그 단원 검은띠 + 멘토 신청을 켠 학생(자기 자신 제외)."""
    return [m for m in view.get(unit_id, {}).get("mentors", []) if m["opt_in"] and m["id"] != exclude]


def belt_label(belt: str | None, taught: int = 0) -> str:
    if not belt:
        return "아직 띠 없음"
    s = f"{BELT_ICON[belt]} {BELT_KO[belt]}"
    return s + (f" {dan(taught)}단" if belt == "black" else "")
