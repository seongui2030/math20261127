"""학습 엔진 시뮬레이션: 실제 문항 파일(aihub_A.jsonl)로 가상 학생이 한 세션을 푸는 과정을 출력합니다.
DB·키 없이 PC 에서 바로 돌려 볼 수 있습니다.

    python scripts\\sim_session.py --file data\\aihub_normalized\\aihub_A.jsonl --unit U12 --level low --acc 0.7 0.5 0.3
      --acc : 하/중/상 난이도별 가상 학생의 정답률 (기본 0.8 0.6 0.4)
"""
import argparse
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.engine import LEVEL_KO, LEVELS, Pool, Rules, next_question, record_answer, start_session, summary  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def wrong_answer(q):
    return "9" if q["qtype"] == "multiple_choice" else "__오답__"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", type=Path, required=True)
    ap.add_argument("--unit", required=True)
    ap.add_argument("--level", default="low", choices=LEVELS)
    ap.add_argument("--acc", type=float, nargs=3, default=[0.8, 0.6, 0.4])
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    rows = [json.loads(l) for l in a.file.open(encoding="utf-8") if l.strip()]
    for r in rows:
        r["id"] = r["source_ref"]
    pool = Pool(rows)
    c = pool.counts(a.unit)
    print(f"{a.unit} 문항 수  하 {c['low']} / 중 {c['mid']} / 상 {c['high']}  (한 칸이 {Rules().min_pool}개 미만이면 얇은 칸)")
    rng = random.Random(a.seed)
    s = start_session(pool, a.unit, a.level)
    if s.finished:
        print("이 단원은 사용할 수 있는 난이도가 없습니다:", sorted(s.flags))
        return
    acc = dict(zip(LEVELS, a.acc))
    while True:
        nq = next_question(s, pool, rng=rng)
        if nq is None:
            break
        q, phase = nq
        ok = rng.random() < acc[q["difficulty"]]
        resp = q["answer"] if ok else wrong_answer(q)
        r = record_answer(s, pool, resp)
        print(f"  {len(s.log)}번째 [{('재도전' if phase == 'retry' else '사다리')}] 난이도 {LEVEL_KO[r['level_before']]} "
              f"{q['id']:<20} {'정답' if r['correct'] else '오답'} -> 다음 난이도 {LEVEL_KO[r['level_after']]}")
        if r["done"]:
            break
    sm = summary(s)
    print(f"끝: {sm['answered']}문제 중 {sm['correct']}문제 정답 | 최종 난이도 {LEVEL_KO[sm['final_level']]} | "
          f"재도전 해결 {len(sm['recovered'])} | 반복 오답 {len(sm['stuck'])} | 표시 {sm['flags'] or '없음'}")


if __name__ == "__main__":
    main()
