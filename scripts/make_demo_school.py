r"""체험 모드용 가상 학교를 만든다: 예시 문항 + 가상 중학교 1학년 3개 반의 3개월 풀이·멘토 기록.
(비용·외부 쓰기 없음. 학생·교사·기록은 모두 가상. 이메일은 실제로 쓸 수 없는 .invalid 주소)

    python scripts\make_demo_school.py          # -> practice_data/ (예시 문항·그림·demo_school/db.json)
    $env:DEMO = "on"; python -m app.server       # 체험 모드로 실행 (http://localhost:7860)

하는 일
    1) 예시 문항: make_practice_data.py -> 04 정규화 -> 21 보정 -> 22 그림 문항 (책 4·5장과 같은 명령)
       결과 practice_data/norm/aihub_A_fixed.jsonl, aihub_B_sel.jsonl, 그림 practice_data/figures/
    2) 가상 학교: 관리자 1, 담임 3, 학생 75(1학년 1~3반 x 25). 2026-09-01 ~ 2026-11-30 학교 오는 날(평일, 추석·한글날 제외)
       학생마다 실력(theta)과 참여율이 다르고, 실제 엔진(app.engine)으로 문제를 내고 채점해 answer_log 를 만든다.
       1·2반은 멘토 연결 켜짐, 3반은 꺼짐. 켜진 반에서 한 번에 2문제 이상 틀린 학생은 같은 반 멘토에게 도움을 받기도 한다.
    3) practice_data/demo_school/db.json : DemoDB(app/demo.py) 가 읽는 표 묶음 (Supabase 표와 같은 열 이름)

정직하게 밝혀 둘 것
    도움을 받은 학생은 그 단원 실력이 오르도록(+0.5) 생성기가 '효과'를 넣었다. 관리자 통계·검정 연습용이며
    실제 멘토링 효과의 근거가 아니다. db.json 의 "_about" 과 체험 화면에도 같은 문장을 보여 준다.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import random
import subprocess
import sys
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.engine import Pool, Rules, next_question, record_answer, start_session  # noqa: E402

KST = timezone(timedelta(hours=9))
START, END = date(2026, 9, 1), date(2026, 11, 30)
HOLIDAYS = {"2026-09-24": "추석 연휴", "2026-09-25": "추석 연휴", "2026-10-09": "한글날"}
UNITS = ["M04", "M10", "M17", "M22"]                       # 중1 예시 단원
FOCUS = {9: ["M04"], 10: ["M10", "M17"], 11: ["M17", "M22"]}  # 달마다 진도 단원
LEVEL_OFFSET = {"low": -1.0, "mid": 0.0, "high": 1.0}
MENTEE_GAIN, MENTOR_GAIN = 0.5, 0.1
ABOUT = ("가상 학교 체험 데이터입니다. 학생·교사·풀이 기록은 모두 생성기가 만든 가상의 것입니다. "
         "1·2반은 멘토 연결을 켜고 3반은 껐으며, 도움을 받은 학생의 단원 실력이 오르는 '효과'(+0.5)를 생성기가 일부러 넣었습니다. "
         "관리자 통계·검정 연습용이며 실제 멘토링 효과의 근거가 아닙니다.")
FAMILY = "김이박최정강조윤장임한오서신권황안송류홍"
GIVEN = "하서도윤지민준은우예시주아린온결별솔찬율"


def _load(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _run(*args) -> None:
    r = subprocess.run([sys.executable, *map(str, args)], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                       env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"})
    if r.returncode != 0:
        raise SystemExit(f"실패: {' '.join(map(str, args))}\n{r.stdout}\n{r.stderr}")


def make_questions(out: Path) -> list[Path]:
    """책 4·5장 명령 그대로: 예시 데이터 -> 04 -> 21 -> 22"""
    _load("practice_gen", "make_practice_data.py").build(out)
    root, norm = out / "aihub_sample", out / "norm"
    raw = root / "3.개방데이터" / "1.데이터"
    _run("scripts/04_normalize_aihub.py", "--root", root, "--out", norm)
    _run("scripts/21_aihub_fix.py", "--src", norm / "aihub_A.jsonl", "--out", norm / "aihub_A_fixed.jsonl", "--ov", out / "none.jsonl")
    _run("scripts/22_aihub_b_figures.py", "--src", norm / "aihub_B.jsonl", "--out", norm / "aihub_B_sel.jsonl",
         "--ov", out / "none.jsonl", "--units", "M17,M22", "--raw", raw, "--fig-dir", out / "figures")
    return [norm / "aihub_A_fixed.jsonl", norm / "aihub_B_sel.jsonl"]


def uid(email: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "demo-school:" + email))


def school_days() -> list[date]:
    d, out = START, []
    while d <= END:
        if d.weekday() < 5 and d.isoformat() not in HOLIDAYS:
            out.append(d)
        d += timedelta(days=1)
    return out


def people(rng: random.Random):
    roster, profiles, students = [], [], []
    names = set()

    def name() -> str:
        while True:
            n = rng.choice(FAMILY) + rng.choice(GIVEN) + rng.choice(GIVEN)
            if n not in names:
                names.add(n)
                return n

    def add(email, nm, role, cls=None, no=None, subject=None):
        roster.append({"email": email, "name": nm, "role": role, "school_year": 2026, "grade": 1 if cls else None,
                       "class_no": cls, "student_no": no, "subject": subject, "active": True})
        profiles.append({"id": uid(email), "email": email, "name": nm, "role": role})

    add("admin@demo-school.invalid", "관리자(체험)", "admin")
    for c in (1, 2, 3):
        add(f"t{c}@demo-school.invalid", name() + " 선생님", "teacher", c, None, "수학")
    for c in (1, 2, 3):
        for no in range(1, 26):
            email = f"s1{c}{no:02d}@demo-school.invalid"
            nm = name()
            add(email, nm, "student", c, no)
            theta = rng.gauss(0, 1)
            students.append({"id": uid(email), "name": nm, "cls": c, "theta": theta,
                             "p": min(0.95, max(0.15, 0.55 + 0.15 * theta + rng.gauss(0, 0.15))),
                             "skill": {u: theta + rng.gauss(0, 0.3) for u in UNITS}})
    return roster, profiles, students


def stamp(d: date, minute: int) -> str:
    return datetime(d.year, d.month, d.day, 10, 40, tzinfo=KST).__add__(timedelta(minutes=minute)).isoformat(timespec="seconds")


def simulate(pool: Pool, students: list[dict], rng: random.Random):
    answers, mentoring = [], []
    by_cls = {c: [s for s in students if s["cls"] == c] for c in (1, 2, 3)}
    optin = {s["id"] for c in by_cls for s in sorted(by_cls[c], key=lambda s: -s["theta"])[:8]}   # 반마다 상위 8명 멘토 신청
    rules = Rules()
    for d in school_days():
        for s in students:
            if rng.random() >= s["p"]:
                continue
            unit = rng.choice(FOCUS[d.month]) if rng.random() < 0.8 else rng.choice(UNITS)
            sk = s["skill"][unit]
            level = "low" if sk < -0.3 else ("mid" if sk < 0.8 else "high")
            sess = start_session(pool, unit, level, rules)
            if sess.finished:
                continue
            key = f"{s['id'][:8]}-{d.isoformat()}"
            minute = rng.choice([0, 130, 150])                      # 쉬는 시간·점심
            wrong_q = []
            while True:
                nq = next_question(sess, pool, rng=rng)
                if nq is None:
                    break
                q, _ = nq
                p = 1 / (1 + math.exp(-(s["skill"][unit] - LEVEL_OFFSET[q["difficulty"]])))
                ok = rng.random() < p
                res = record_answer(sess, pool, q["answer"] if ok else ("9" if q["qtype"] == "multiple_choice" else "__오답__"))
                e = sess.log[-1]
                answers.append({"student_id": s["id"], "session_key": key, "unit_id": unit, "qid": e["qid"],
                                "phase": e["phase"], "level": e["level"], "correct": e["correct"], "done": res["done"],
                                "answered_at": stamp(d, minute + len(sess.log)), "day": d.isoformat()})
                s["skill"][unit] += 0.02                                # 풀수록 조금씩 는다(연습 효과)
                if not e["correct"]:
                    wrong_q.append(e["qid"])
                if res["done"]:
                    break
            if s["cls"] in (1, 2) and len(wrong_q) >= 2 and rng.random() < 0.5:
                mentors = [m for m in by_cls[s["cls"]] if m["id"] in optin and m["id"] != s["id"] and m["skill"][unit] >= 0.5]
                if mentors:
                    m = max(mentors, key=lambda m: (m["skill"][unit], m["id"]))
                    mentoring.append({"mentor_id": m["id"], "mentee_id": s["id"], "unit_id": unit, "qid": wrong_q[-1],
                                      "created_at": stamp(d, 140), "day": d.isoformat()})
                    s["skill"][unit] += MENTEE_GAIN                     # 생성기가 넣은 '효과' (연습용)
                    m["skill"][unit] += MENTOR_GAIN
    return answers, mentoring, optin


def build(out: Path, seed: int = 2026) -> dict:
    files = make_questions(out)
    rows = []
    for f in files:
        with open(f, encoding="utf-8") as fh:
            rows += [json.loads(l) for l in fh if l.strip()]
    pool = Pool([r for r in rows if r.get("grade_code") == "m1" and r.get("unit_id") in UNITS])
    rng = random.Random(seed)
    roster, profiles, students = people(rng)
    answers, mentoring, optin = simulate(pool, students, rng)
    for i, r in enumerate(answers):
        r["id"] = f"a{i:06d}"
    for i, r in enumerate(mentoring):
        r["id"] = f"m{i:05d}"
    teachers = {r["class_no"]: uid(r["email"]) for r in roster if r["role"] == "teacher"}
    low = sorted(students, key=lambda s: s["p"])[:6]
    notes = [{"id": f"n{i}", "student_id": s["id"], "teacher_id": teachers[s["cls"]], "reason": "참여 저조",
              "note": "쉬는 시간에 함께 한 문제씩 풀어 보기로 함 (체험용 메모)", "follow_up_on": "2026-12-01",
              "created_at": "2026-11-20T15:30:00+09:00"} for i, s in enumerate(low)]
    db = {
        "_about": ABOUT,
        "allowed_users": roster, "profiles": profiles,
        "answer_log": answers, "mentoring_log": mentoring,
        "mentor_optin": [{"student_id": sid, "opt_in": True, "updated_at": "2026-09-15T12:00:00+09:00"} for sid in sorted(optin)],
        "class_settings": [{"class_id": f"1-{c}", "mentoring_on": c in (1, 2), "updated_by": teachers[c],
                            "updated_at": "2026-09-01T08:00:00+09:00"} for c in (1, 2, 3)],
        "counseling_notes": notes,
        "calendar_exceptions": [{"exception_date": d, "title": t} for d, t in sorted(HOLIDAYS.items())],
        "school_settings": [{"id": 1, "school_name": "가상중학교(체험)", "school_year": 2026, "term_start": "2026-09-01"}],
        "question_flags": [], "question_issue_reports": [],
    }
    target = out / "demo_school" / "db.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(db, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return {"question_files": files, "answers": len(answers), "mentoring": len(mentoring), "db": target}


def main() -> None:
    ap = argparse.ArgumentParser(description="체험 모드용 가상 학교 만들기")
    ap.add_argument("--out", type=Path, default=ROOT / "practice_data")
    ap.add_argument("--seed", type=int, default=2026)
    a = ap.parse_args()
    info = build(a.out, a.seed)
    print(f"가상 학교: 학생 75·담임 3·관리자 1 | 풀이 기록 {info['answers']}줄 | 멘토링 {info['mentoring']}번 -> {info['db']}")
    print('체험 모드 실행:  $env:DEMO = "on"; python -m app.server   ->  http://localhost:7860')


if __name__ == "__main__":
    main()
