r"""문제 본문(stem)·보기 고침 기록 도구 (프로젝트 루트에서 실행)

    python tools/review/stemfix.py tools/review/stems/<exam>.py

배치 파일 형식
    STEMS = [
        (exam, n, "깨짐 설명", {"subs": [(OLD, NEW), ...]}),          # 지금 본문에서 OLD -> NEW (각 1곳 정확히)
        (exam, n, "깨짐 설명", {"stem": "새 본문 전체"}),
        (exam, n, "깨짐 설명", {"choice_subs": [(OLD, NEW), ...]}),   # 보기 문자열들에서 바꿈
        (exam, n, "깨짐 설명", {"choices": [...5개...]}),
    ]
동작
    - data/ebsi/review/stem_overrides.jsonl 에 최종 stem_latex/choices 추가 (12번 재실행 때도 적용)
    - data/ebsi/review/stem_issues.jsonl 에 status=fixed 기록
    - data/ebsi/latex/<exam>.jsonl 의 해당 문항도 바로 고침 (stem_source=manual)
"""
import datetime
import json
import runpy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LATEX = ROOT / "data/ebsi/latex"
OV = ROOT / "data/ebsi/review/stem_overrides.jsonl"
ISS = ROOT / "data/ebsi/review/stem_issues.jsonl"


def main():
    batch = runpy.run_path(sys.argv[1])
    today = datetime.date.today().isoformat()
    by_exam = {}
    for exam, n, issue, spec in batch["STEMS"]:
        by_exam.setdefault(exam, []).append((n, issue, spec))
    ov_rows, iss_rows = [], []
    for exam, items in by_exam.items():
        p = LATEX / f"{exam}.jsonl"
        qs = [json.loads(l) for l in open(p, encoding="utf-8")]
        idx = {q["number"]: q for q in qs}
        for n, issue, spec in items:
            q = idx[n]
            stem, choices = q["stem_latex"], list(q["choices"])
            if "stem" in spec:
                stem = spec["stem"]
            for old, new in spec.get("subs", []):
                c = stem.count(old)
                if c != 1:
                    sys.exit(f"{exam} {n}: 본문에서 '{old}' {c}곳 (1곳이어야 함)")
                stem = stem.replace(old, new)
            if "choices" in spec:
                choices = spec["choices"]
            for old, new in spec.get("choice_subs", []):
                hit = [i for i, ch in enumerate(choices) if old in ch]
                if len(hit) != 1:
                    sys.exit(f"{exam} {n}: 보기에서 '{old}' {len(hit)}개 (1개여야 함)")
                choices[hit[0]] = choices[hit[0]].replace(old, new)
            q["stem_latex"], q["choices"], q["stem_source"] = stem, choices, "manual"
            ov_rows.append({"exam": exam, "number": n, "stem_latex": stem, "choices": choices,
                            "note": "원본 문항 이미지 대조", "date": today})
            iss_rows.append({"exam": exam, "number": n, "issue": issue, "status": "fixed",
                             "date": today, "fixed_date": today})
            print(f"{exam} {n}번 고침: {issue}")
        with open(p, "w", encoding="utf-8") as f:
            for q in qs:
                f.write(json.dumps(q, ensure_ascii=False) + "\n")
    with open(OV, "a", encoding="utf-8") as f:
        for r in ov_rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(ISS, "a", encoding="utf-8") as f:
        for r in iss_rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
