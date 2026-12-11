"""나이스 학사일정을 받아 분류 결과를 보여 줍니다 (DB 에 쓰지 않음). 관리자 화면 [나이스에서 불러오기]와 같은 규칙.

  $env:NEIS_KEY = "인증키"; $env:NEIS_SCHOOL = "X00:0000000"
  python scripts/neis_schedule_preview.py                      # 이번 학년도
  python scripts/neis_schedule_preview.py --year 2027
  python scripts/neis_schedule_preview.py --csv "..\\학사일정.csv"   # 올려 둔 CSV 와 비교 (새로 생김·바뀜·없어짐)

인증키는 이 창에서만 쓰이게 환경변수로 줍니다. 명령 기록·파일·대화창에 남기지 마세요.
"""
import argparse
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from app import neis_schedule as NS          # noqa: E402
from app import roster as RO                 # noqa: E402
from app import school_calendar as SC        # noqa: E402
from app.store import today_kst              # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="나이스 학사일정 미리 보기 (DB 에 쓰지 않음)")
    ap.add_argument("--year", type=int, help="학년도 (비우면 이번 학년도)")
    ap.add_argument("--csv", help="비교할 학사 일정 CSV (시작일,종료일,구분,이름)")
    a = ap.parse_args()

    school = NS.school_code()
    if not school:
        sys.exit("NEIS_SCHOOL(또는 MEAL_SCHOOL) 환경변수에 시도교육청코드:학교코드 를 넣어 주세요. 예: X00:0000000")
    year = a.year or NS.school_year(today_kst())
    start, end = NS.year_range(year)
    try:
        raw = NS.fetch_all(school, start, end, os.environ.get("NEIS_KEY", "").strip())
    except NS.NeisError as e:
        sys.exit(str(e))
    rows = NS.merge(raw)
    print(f"{year}학년도 {start} ~ {end}: 나이스 {len(raw)}건 → {len(rows)}일")
    for r in SC.ranges(rows):
        span = r["start"] if r["end"] == r["start"] else r["start"] + " ~ " + r["end"]
        print(f"  {span:<25} {SC.KIND_KO[r['kind']]:<4} {r['title']}")
    off = SC.off_days(rows)
    print(f"앱을 쓰지 않는 날 {len(off)}일 · 표시만 {len(rows) - len(off)}일")
    if a.csv:
        saved, problems = SC.parse_calendar(RO.decode_csv(pathlib.Path(a.csv).read_bytes()))
        if problems:
            print("CSV 에 고칠 곳이 있어 비교하지 않았어요:", *problems[:10], sep="\n  ")
            return
        d = NS.diff(rows, saved, start, end)
        print(f"\nCSV 와 비교: 같음 {d['same']} · 새로 생김 {len(d['added'])} · 바뀜 {len(d['changed'])} · 없어짐 {len(d['removed'])}")
        for r in d["added"]:
            print(f"  + {r['exception_date']} {SC.KIND_KO[r['kind']]} {r['title']}")
        for o, n in d["changed"]:
            print(f"  ~ {n['exception_date']} {SC.KIND_KO[o['kind']]} {o['title']} → {SC.KIND_KO[n['kind']]} {n['title']}")
        for r in d["removed"]:
            print(f"  - {r['exception_date']} {SC.KIND_KO[r['kind']]} {r['title']} (나이스에 없음)")


if __name__ == "__main__":
    main()
