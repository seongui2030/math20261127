r"""AI Hub 손 보정 덮어쓰기 파일을 처음부터 다시 만든다: aihub_ov_batch1.py, 2, 3 ... 을 번호 순서대로 실행.
    python tools/review/aihub_ov_all.py && python scripts/21_aihub_fix.py"""
import re
import runpy
from pathlib import Path

HERE = Path(__file__).resolve().parent
OV = HERE.parents[1] / "data/aihub_normalized/review/aihub_overrides.jsonl"
if OV.exists():
    OV.unlink()
files = sorted(HERE.glob("aihub_ov_batch*.py"), key=lambda p: int(re.search(r"(\d+)", p.stem).group(1)))
for p in files:
    runpy.run_path(str(p), run_name="__main__")
print(len(files), "개 배치 ->", OV)
