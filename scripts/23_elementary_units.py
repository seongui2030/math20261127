r"""초등 3~6학년 단원(E01~E48)과 '성취기준 -> 단원' 대응표를 만든다 (비용·외부 쓰기 없음).

    python scripts\23_elementary_units.py              # YAML 의 초등 단원 구역 + configs\elementary_unit_map.csv 다시 쓰기
    python scripts\23_elementary_units.py --count      # AI Hub 초등 라벨을 읽어 대응표에 문항 수(problem_count)도 채움

왜 따로 대응표를 두나
    중·고등은 성취기준 코드 하나가 단원 하나로 정해져 standard_unit_map.csv 로 충분했다.
    초등은 같은 코드가 여러 학기에 나온다 (예: [4수01-04] 곱셈 = 3학년 1학기 '곱셈', 3학년 2학기 '곱셈', 4학년 1학기 '곱셈과 나눗셈').
    그래서 (학년, 학기, 2022 성취기준 코드) 세 개를 열쇠로 단원을 정한다. AI Hub 라벨에는 이 세 값이 모두 들어 있다.
단원 이름
    docs\초등_단원목록_2022.md 의 학기별 단원 6개씩 (교과서 단원 구성). DB 의 단원 이름은 겹치면 안 되므로
    모두 '이름 (n학기)' 로 쓴다 (예: '곱셈 (1학기)', '곱셈 (2학기)'). 영역(카드)은 학년별 e3~e6.
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
LIST_MD = ROOT / "docs" / "초등_단원목록_2022.md"
YAML = ROOT / "configs" / "curriculum_units.yaml"
MAP = ROOT / "configs" / "elementary_unit_map.csv"
RAW = Path("D:/AIHub_Data/download/30.수학_교과_문제_풀이과정_데이터/3.개방데이터/1.데이터")
BEGIN, END = "  # ---- 초등 단원 (자동 생성: scripts/23_elementary_units.py) ----", "  # ---- 초등 단원 끝 ----"

# (학년, 학기, 2022 성취기준 코드) -> 그 학기 단원 번호(1~6).  confidence 가 medium 인 것은 MEDIUM 에 적는다.
RULES: dict[tuple[int, int], dict[int, list[str]]] = {
    (3, 1): {1: ["4수01-03"], 2: ["4수03-01", "4수03-02", "4수03-09", "4수03-10"], 3: ["4수01-05", "4수01-06"],
             4: ["4수01-04"], 5: ["4수03-13", "4수03-14", "4수03-15", "4수03-16"],
             6: ["4수01-09", "4수01-11", "4수01-12", "4수01-14"]},
    (3, 2): {1: ["4수01-04", "4수01-08"], 2: ["4수01-05", "4수01-06"], 3: ["4수03-06", "4수03-07"],
             4: ["4수01-09", "4수01-10", "4수01-11"],
             5: ["4수03-17", "4수03-18", "4수03-19", "4수03-20", "4수03-21", "4수03-22", "4수03-23"],
             6: ["4수04-01", "4수04-03"]},
    (4, 1): {1: ["4수01-01", "4수01-02"], 2: ["4수03-02", "4수03-24", "4수03-25"],
             3: ["4수01-04", "4수01-05", "4수01-07", "4수01-08"], 4: ["4수03-04", "6수03-02"],
             5: ["4수04-01", "4수04-03"], 6: ["4수02-01", "4수02-02"]},
    (4, 2): {1: ["4수01-15"], 2: ["4수03-08", "4수03-09"], 3: ["4수01-13", "4수01-14", "4수01-16"],
             4: ["4수03-03", "4수03-10"], 5: ["4수04-02", "4수04-03"], 6: ["4수03-11", "4수03-12"]},
    (5, 1): {1: ["6수01-01"], 2: ["6수01-04", "6수01-05"], 3: ["6수02-01"], 4: ["6수01-06", "6수01-07", "6수01-12"],
             5: ["6수01-08"], 6: ["6수03-11", "6수03-12", "6수03-13", "6수03-14"]},
    (5, 2): {1: ["6수01-02", "6수01-03"], 2: ["6수01-09"], 3: ["6수03-01", "6수03-02"], 4: ["6수01-13", "6수01-15"],
             5: ["6수03-03", "6수03-04"], 6: ["6수04-01", "6수04-04", "6수04-05"]},
    (6, 1): {1: ["6수01-10", "6수01-11"], 2: ["6수03-05", "6수03-06"], 3: ["6수01-14", "6수01-15"],
             4: ["6수02-02", "6수02-03"], 5: ["4수04-01", "6수04-02", "6수04-03"], 6: ["6수03-17", "6수03-18", "6수03-19"]},
    (6, 2): {1: ["6수01-11"], 2: ["6수01-15"], 3: ["6수03-09", "6수03-10"], 4: ["6수02-04", "6수02-05"],
             5: ["6수03-15", "6수03-16"], 6: ["6수03-07", "6수03-08"]},
}
# 문항을 직접 보고 정했지만 교과서마다 다를 수 있는 것 (근거는 note 열)
MEDIUM = {(5, 1, "6수01-12"): "분수와 소수의 관계: 2015 교과서 5-1 '약분과 통분' 끝부분에서 다룸",
          (4, 1, "6수03-02"): "라벨은 선대칭(6수03-02)이나 실제 문항은 밀기·뒤집기 무늬 -> 평면도형의 이동",
          (5, 2, "6수01-15"): "라벨은 소수의 나눗셈이나 실제 문항은 소수 곱셈의 어림 -> 소수의 곱셈",
          (6, 1, "4수04-01"): "그림그래프 복습 문항 -> 여러 가지 그래프"}


def read_unit_names(path: Path = LIST_MD) -> dict[tuple[int, int], list[str]]:
    """'### 3학년 1학기' 아래 '1. 덧셈과 뺄셈' 형식 -> {(3,1): [6개]}. 괄호 보충 설명은 뗀다."""
    out: dict[tuple[int, int], list[str]] = {}
    cur = None
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^###\s*(\d)학년\s*(\d)학기", line.strip())
        if m:
            cur = (int(m.group(1)), int(m.group(2)))
            out[cur] = []
            continue
        m = re.match(r"^\d+\.\s*(.+?)\s*$", line.strip())
        if cur and m:
            out[cur].append(re.sub(r"\s*\(.*?\)\s*$", "", m.group(1)).strip())
    return out


def build_units(names: dict[tuple[int, int], list[str]]) -> list[dict]:
    units, n = [], 0
    for g in (3, 4, 5, 6):
        for s in (1, 2):
            lst = names[(g, s)]
            if len(lst) != 6:
                raise SystemExit(f"[오류] {g}학년 {s}학기 단원이 {len(lst)}개입니다 (6개여야 함).")
            for name in lst:
                n += 1
                units.append({"id": f"E{n:02d}", "name": f"{name} ({s}학기)", "grade": g, "semester": s})
    return units


def map_rows(units: list[dict], counts: Counter | None = None) -> list[dict]:
    by_pos = {(u["grade"], u["semester"], i % 6 + 1): u for i, u in enumerate(units)}
    rows, seen = [], set()
    for (g, s), table in RULES.items():
        for idx, codes in table.items():
            u = by_pos[(g, s, idx)]
            for code in codes:
                key = (g, s, code)
                if key in seen:
                    raise SystemExit(f"[오류] 대응표에 같은 열쇠가 두 번: {key}")
                seen.add(key)
                rows.append({"grade_code": f"e{g}", "semester": f"{s}학기", "code_2022": code,
                             "problem_count": (counts or {}).get(key, ""), "unit_id": u["id"], "unit_name": u["name"],
                             "confidence": "medium" if key in MEDIUM else "high", "note": MEDIUM.get(key, "")})
    return sorted(rows, key=lambda r: (r["grade_code"], r["semester"], r["code_2022"]))


def yaml_block(units: list[dict]) -> str:
    lines = [BEGIN]
    for u in units:
        lines += [f"  - id: {u['id']}", f'    name: "{u["name"]}"', "    level: elementary", "    pilot: true",
                  f"    areas: [e{u['grade']}]", "    prerequisites: []", "    keywords: []"]
    return "\n".join(lines + [END])


def write_yaml(units: list[dict], path: Path = YAML) -> None:
    text = path.read_text(encoding="utf-8")
    block = yaml_block(units)
    if BEGIN in text:
        text = re.sub(re.escape(BEGIN) + r".*?" + re.escape(END), lambda _: block, text, flags=re.S)
    else:
        text = text.rstrip("\n") + "\n" + block + "\n"
    path.write_text(text, encoding="utf-8")


def count_labels(raw: Path = RAW) -> Counter:
    c = Counter()
    for p in sorted(glob.glob(str(raw / "*" / "02.라벨링데이터" / "*초등학교_*"))):
        with zipfile.ZipFile(p) as z:
            for n in z.namelist():
                if not n.endswith(".json"):
                    continue
                d = json.loads(z.read(n).decode("utf-8-sig"))
                r, s = d["raw_data_info"], d["source_data_info"]
                g, sem = int(r["grade"][0]), int(r["semester"][0])
                for c22 in s.get("2022_achievement_standard") or []:
                    m = re.match(r"\[(\d수\d\d-\d\d)\]", c22.strip())
                    if m:
                        c[(g, sem, m.group(1))] += 1
                        break
    return c


def main() -> None:
    ap = argparse.ArgumentParser(description="초등 단원·대응표 생성")
    ap.add_argument("--count", action="store_true", help="AI Hub 초등 라벨을 읽어 문항 수와 빠진 코드를 확인")
    a = ap.parse_args()
    units = build_units(read_unit_names())
    counts = count_labels() if a.count else None
    rows = map_rows(units, counts)
    with MAP.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    write_yaml(units)
    print(f"단원 {len(units)}개 -> {YAML}")
    print(f"대응표 {len(rows)}줄 (medium {sum(r['confidence'] == 'medium' for r in rows)}) -> {MAP}")
    if counts:
        keys = {(int(r['grade_code'][1]), int(r['semester'][0]), r['code_2022']) for r in rows}
        miss = {k: v for k, v in counts.items() if k not in keys}
        print(f"라벨 문항 {sum(counts.values())}개, 대응표에 없는 (학년,학기,코드): {len(miss)}개")
        for k, v in sorted(miss.items()):
            print("   빠짐", k, v)


if __name__ == "__main__":
    main()
