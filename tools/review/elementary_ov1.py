r"""초등 손 보정 1차 (2026-12-09): 오류 신고·점검 중 규칙으로 다루기 애매한 문항.
- S3_초등_5_004911 (E32 분수의 곱셈): '두 수의 곱을 구해 보세요. 7 $\frac{2}{3}$' 이 대분수 7⅔ 로 보임.
  해설은 7 × 2/3 = 14/3 = 4 2/3 이므로 두 수를 쉼표로 나눠 보이게 한다. (직접 계산 확인: 7 × 2/3 = 14/3 = 4 2/3)
(신고 12-09 'E01 지문 앞 숫자 8' 은 규칙 R1b(21_aihub_fix.py rule_leftover_number)로 고침)
    python tools/review/elementary_ov1.py   (data/aihub_elementary/review/elementary_overrides.jsonl 을 새로 씀)
    python scripts/21_aihub_fix.py --strict --src data/aihub_elementary/aihub_A.jsonl --out data/aihub_elementary/elementary_A_fixed.jsonl --ov data/aihub_elementary/review/elementary_overrides.jsonl"""
import json
from pathlib import Path

OV = Path(__file__).resolve().parents[2] / "data/aihub_elementary/review/elementary_overrides.jsonl"
N = "초등 보정 1차"

ROWS = [
    {"source_ref": "S3_초등_5_004911", "stem_subs": [[r"7 $\frac{2}{3}$", r"$7$, $\frac{2}{3}$"]],
     "note": N + " / 곱할 두 수가 대분수 7⅔ 로 보여 쉼표로 나눔"},
]

OV.parent.mkdir(parents=True, exist_ok=True)
with open(OV, "w", encoding="utf-8") as f:
    for r in ROWS:
        f.write(json.dumps({"note": N, **r}, ensure_ascii=False) + "\n")
print(len(ROWS), "줄 ->", OV)
