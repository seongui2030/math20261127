r"""운영 비서(/ops)의 상태 기록: 작업 잠금 + 아직 DB 에 반영하지 않은 수정 목록.
파일 하나(data/review/ops_state.json, GitHub 비공개)를 읽고 쓴다. DB·Storage 에는 아무것도 쓰지 않는다.

사용 예 (PowerShell, 프로젝트 폴더에서)
    python tools\review\ops_state.py status
    python tools\review\ops_state.py check ebsi-add ebsi:h1          # 시작해도 되나? (안 되면 종료 코드 1)
    python tools\review\ops_state.py lock take ebsi-add ebsi:h1 --step "0 사전 점검"
    python tools\review\ops_state.py lock step "5 원본 대조" --waiting G3
    python tools\review\ops_state.py lock clear
    python tools\review\ops_state.py pending add P-20261214-1 ebsi:h3 "해설 그림 11장 반영" --file data\ebsi\load\ebsi_h3_update_20261214.jsonl --step "Storage 15장 업로드" --step "06 --refresh"
    python tools\review\ops_state.py pending done P-20261214-1 --note "06 실행함"

규칙 (계획서 tools/ops_orchestration_plan.md 4절)
    R1 잠금이 있으면 어떤 작업도 새로 시작하지 않는다.
    R2 같은 영역(area)에 '대기' 미반영 항목이 있으면 시작 전에 멈추고 묻는다. ('결정' 항목은 막지 않음)
    R3 같은 영역에 신고 수정과 새 회차가 함께 있으면 신고 수정이 먼저.
"""
import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATE_FILE = ROOT / "data" / "review" / "ops_state.json"
AREAS = ("ebsi:h1", "ebsi:h2", "ebsi:h3", "aihub", "elementary")
TASKS = ("ebsi-add", "report-triage")
FIRST = ("report-triage",)                  # R3: 같은 영역이면 이 작업이 먼저
KST = timezone(timedelta(hours=9))


class OpsError(Exception):
    """사람에게 그대로 보여 줄 수 있는 오류."""


def now():
    return datetime.now(KST).strftime("%Y-%m-%dT%H:%M")


def _check_area(area):
    if area not in AREAS:
        raise ValueError(f"모르는 영역: {area} (가능: {', '.join(AREAS)})")


# ------------------------------------------------------------------ 파일
def load(path=STATE_FILE):
    path = Path(path)
    if not path.exists():
        return {"lock": None, "pending": [], "log": []}
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, state):
    """임시 파일에 다 쓴 뒤 바꿔 넣는다. 쓰다가 오류가 나면 원래 파일이 그대로 남는다."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".ops_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def _log(state, event):
    state["log"].append({"time": now(), "event": event})


# ------------------------------------------------------------------ 규칙
def can_start(state, task, area):
    """(시작 가능?, 이유 목록)."""
    _check_area(area)
    why = []
    lock = state.get("lock")
    if lock:                                                                     # R1
        wait = f", {lock['waiting']} 승인 대기" if lock.get("waiting") else ""
        why.append(f"잠금: {lock['task']}({lock['area']}) 가 '{lock.get('step', '')}' 단계{wait} — 먼저 끝내거나 취소")
    for p in state.get("pending", []):                                           # R2
        if p["area"] == area and p["status"] == "대기" and p.get("kind", "미반영") == "미반영":
            why.append(f"미반영 {p['id']}: {p['what']} — 사용자 할 일: {', '.join(p.get('user_steps') or []) or '기록 없음'}")
    return (not why, why)


def order(tasks):
    """[(task, area)...] 를 R3 에 맞게 정렬. 같은 영역 안에서만 신고 수정을 앞으로, 나머지 순서는 유지."""
    first_area = {}
    for i, (_, area) in enumerate(tasks):
        first_area.setdefault(area, i)
    return sorted(tasks, key=lambda t: (first_area[t[1]], 0 if t[0] in FIRST else 1))


# ------------------------------------------------------------------ 잠금
def acquire(state, task, area, step=""):
    ok, why = can_start(state, task, area)
    if state.get("lock"):
        raise OpsError(why[0])
    state["lock"] = {"task": task, "area": area, "since": now(), "step": step, "waiting": None}
    _log(state, f"잠금 {task} {area} {step}".strip())
    return why                                     # R2 경고는 지휘자가 이미 물어본 뒤일 수 있으므로 돌려만 줌


def set_step(state, step, waiting=None):
    if not state.get("lock"):
        raise OpsError("잠금 없음: 먼저 lock take")
    state["lock"]["step"], state["lock"]["waiting"] = step, waiting
    _log(state, f"단계 {step}" + (f" ({waiting} 승인 대기)" if waiting else ""))


def release(state):
    lock = state.get("lock")
    if not lock:
        return "잠금 없음"
    state["lock"] = None
    _log(state, f"잠금 해제 {lock['task']}")
    return f"{lock['task']} 잠금을 풀었어요"


# ------------------------------------------------------------------ 미반영 목록
def add_pending(state, pid, area, what, files=None, user_steps=None, kind="미반영"):
    _check_area(area)
    if any(p["id"] == pid for p in state["pending"]):
        raise OpsError(f"이미 있는 id: {pid}")
    state["pending"].append({"id": pid, "area": area, "what": what, "kind": kind, "files": files or [],
                             "user_steps": user_steps or [], "status": "대기", "created": now()})
    _log(state, f"{kind} 등록 {pid}")


def mark_done(state, pid, note=""):
    for p in state["pending"]:
        if p["id"] == pid:
            p["status"], p["done"], p["note"] = "완료", now(), note
            _log(state, f"완료 {pid} {note}".strip())
            return p
    raise OpsError(f"없는 id: {pid}")


# ------------------------------------------------------------------ 보기
def status_text(state):
    lines = []
    lock = state.get("lock")
    if lock:
        wait = f" · {lock['waiting']} 승인 대기" if lock.get("waiting") else ""
        lines.append(f"[잠금] {lock['task']} ({lock['area']}) · 단계 '{lock['step']}'{wait} · {lock['since']} 부터")
    else:
        lines.append("[잠금] 없음")
    waiting = [p for p in state["pending"] if p["status"] == "대기"]
    lines.append(f"[대기 {len(waiting)}개]")
    for p in waiting:
        lines.append(f"  - {p['id']} [{p['area']}·{p.get('kind', '미반영')}] {p['what']}")
        for s in p.get("user_steps") or []:
            lines.append(f"      · {s}")
    done = [p for p in state["pending"] if p["status"] == "완료"]
    if done:
        lines.append(f"[완료 {len(done)}개] " + ", ".join(p["id"] for p in done))
    return "\n".join(lines)


# ------------------------------------------------------------------ 명령
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file", type=Path, default=STATE_FILE)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    c = sub.add_parser("check"); c.add_argument("task", choices=TASKS); c.add_argument("area")
    lk = sub.add_parser("lock").add_subparsers(dest="op", required=True)
    t = lk.add_parser("take"); t.add_argument("task", choices=TASKS); t.add_argument("area"); t.add_argument("--step", default="")
    s = lk.add_parser("step"); s.add_argument("step"); s.add_argument("--waiting")
    lk.add_parser("clear")
    pd = sub.add_parser("pending").add_subparsers(dest="op", required=True)
    ad = pd.add_parser("add"); ad.add_argument("id"); ad.add_argument("area"); ad.add_argument("what")
    ad.add_argument("--file", dest="files", action="append", default=[])
    ad.add_argument("--step", dest="steps", action="append", default=[])
    ad.add_argument("--kind", choices=["미반영", "결정"], default="미반영")
    d = pd.add_parser("done"); d.add_argument("id"); d.add_argument("--note", default="")
    a = ap.parse_args(argv)

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    st = load(a.file)
    try:
        if a.cmd == "status":
            print(status_text(st))
            return 0
        if a.cmd == "check":
            ok, why = can_start(st, a.task, a.area)
            print("시작 가능" if ok else "멈춤:\n  - " + "\n  - ".join(why))
            return 0 if ok else 1
        if a.cmd == "lock":
            if a.op == "take":
                for w in acquire(st, a.task, a.area, a.step):
                    print("경고(알고 진행):", w)
            elif a.op == "step":
                set_step(st, a.step, a.waiting)
            else:
                print(release(st))
        elif a.cmd == "pending":
            if a.op == "add":
                add_pending(st, a.id, a.area, a.what, a.files, a.steps, a.kind)
            else:
                mark_done(st, a.id, a.note)
        save(a.file, st)
        print(status_text(st))
        return 0
    except (OpsError, ValueError) as e:
        print("오류:", e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
