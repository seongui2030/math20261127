"""AI Hub 라벨링 zip(TL_*, VL_*) 전체를 훑어 ETL 설계에 필요한 통계를 모읍니다.

원본 zip 은 수정하지 않고, 결과만 reports_aihub/ 폴더에 저장합니다.

사용법 (저장소 루트에서, PowerShell):
    python .\\scripts\\survey_aihub_labels.py --root "D:\\수학"

만들어지는 파일
  reports_aihub/survey_summary.txt   : 화면에 나온 요약과 같은 내용
  reports_aihub/achievement_standards.csv
        : 성취기준(2022/2015) 목록. 'unit_name' 열을 채우면 단원 매핑표가 됩니다.
  reports_aihub/suspect_samples.csv
        : 수식 깨짐 의심 문항 무작위 표본(최대 40개). 눈으로 확인해 오탐/미탐을 가늠하는 용도.

문제 등급(tier) 기준
  A 텍스트 완비 : 문항 텍스트 + 정답 + 해설이 있고, 그림이 없고, 깨짐 의심이 없음 (바로 적재 후보)
  B 그림 필요   : 그림/그래프가 있으나 나머지는 완비 (원천 이미지 오려 내기 후 적재)
  C 검수 필요   : 정답/해설 누락 또는 수식 깨짐 의심
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import re
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

PATTERNS = ("TL_*.zip", "VL_*.zip")  # 라벨링데이터(Training / Validation)

MATH_SPAN = re.compile(r"\$[^$]*\$|\\\[.*?\\\]", re.DOTALL)
HANGUL = re.compile(r"[가-힣]")
# 수식 직후에 숫자가 바로 붙은 경우: 예) "$h(4)$0" -> 수식 치환이 깨진 흔적
GLUED_DIGIT = re.compile(r"\$[^$\n]{1,80}\$\d")
# 문자 바로 뒤의 동그라미 숫자: 예) "f③", "h②" -> 괄호 숫자가 잘못 바뀐 흔적
LETTER_CIRCLED = re.compile(r"[A-Za-z]\s*[①②③④⑤⑥⑦⑧⑨⑩]")


def read_json(zf: zipfile.ZipFile, info: zipfile.ZipInfo) -> dict[str, Any] | None:
    raw = zf.read(info)
    for enc in ("utf-8-sig", "utf-8", "cp949"):
        try:
            return json.loads(raw.decode(enc))
        except Exception:
            continue
    return None


def is_pure_math(text: str) -> bool:
    """수식만 있는 상자인지(한글이 거의 없는지) 판단."""
    rest = MATH_SPAN.sub("", text)
    return len(HANGUL.findall(rest)) < 5


GRADE_CODE = {
    ("중학교", "1학년"): "m1", ("중학교", "2학년"): "m2", ("중학교", "3학년"): "m3",
    ("고등학교", "1학년"): "h1", ("고등학교", "2학년"): "h2", ("고등학교", "3학년"): "h3",
}
IMAGE_CLASSES = ("문항(이미지)", "정답(이미지)", "오답(이미지)", "해설(이미지)")


def collect(root: Path):
    counters: dict[str, Counter] = defaultdict(Counter)
    standards: dict[tuple[str, str], dict[str, Any]] = {}
    totals = Counter()
    suspects: list[dict[str, str]] = []
    zips: list[Path] = []
    for pat in PATTERNS:
        zips.extend(sorted(root.rglob(pat)))

    for zpath in zips:
        with zipfile.ZipFile(zpath) as zf:
            for info in zf.infolist():
                if info.is_dir() or not info.filename.lower().endswith(".json"):
                    continue
                data = read_json(zf, info)
                if not isinstance(data, dict):
                    totals["json_parse_fail"] += 1
                    continue
                totals["json_files"] += 1

                raw = data.get("raw_data_info", {}) or {}
                src = data.get("source_data_info", {}) or {}
                gcode = GRADE_CODE.get((raw.get("school"), raw.get("grade")), "?")
                diff = str(src.get("level_of_difficulty"))
                ptype = str(src.get("types_of_problems"))
                counters["school_grade"][f"{raw.get('school')}|{raw.get('grade')}"] += 1
                counters["semester"][str(raw.get("semester"))] += 1
                counters["publisher"][str(raw.get("publisher"))] += 1
                counters["revision_year"][str(raw.get("revision_year"))] += 1
                counters["difficulty"][diff] += 1
                counters["problem_type"][ptype] += 1
                counters[f"difficulty_{gcode}"][diff] += 1

                s2022 = " / ".join(x.strip() for x in src.get("2022_achievement_standard", []) if x.strip())
                s2015 = " / ".join(x.strip() for x in src.get("2015_achievement_standard", []) if x.strip())
                rec = standards.setdefault((s2022, s2015), {"count": 0, "samples": []})
                rec["count"] += 1
                if len(rec["samples"]) < 3:
                    rec["samples"].append(str(src.get("source_data_name")))

                classes: dict[str, list] = {}
                for block in data.get("learning_data_info", []) or []:
                    cname = str(block.get("class_name"))
                    counters["class_name"][cname] += 1
                    boxes = block.get("class_info_list", []) or []
                    classes.setdefault(cname, []).extend(boxes)
                    counters["class_num_equals_boxes"][str(block.get("class_num") == len(boxes))] += 1

                def has(*names: str) -> bool:
                    return any(classes.get(n) for n in names)

                has_stem = has("문항(텍스트)")
                has_answer = has("정답(텍스트)", "정답(이미지)")
                has_solution = has("해설(텍스트)", "해설(이미지)")
                answer_text_only = has("정답(텍스트)")
                if not has_answer:
                    totals["missing_answer_any"] += 1
                if not has_solution:
                    totals["missing_solution_any"] += 1
                if not has_stem:
                    totals["missing_stem_text"] += 1
                if has("정답(이미지)") and not has("정답(텍스트)"):
                    totals["answer_image_only"] += 1
                if has("해설(이미지)") and not has("해설(텍스트)"):
                    totals["solution_image_only"] += 1

                # 이미지 계열 상자: 수식인지, 그림/그래프 설명인지 (클래스별)
                needs_figure = False
                for cn in IMAGE_CLASSES:
                    for box in classes.get(cn, []):
                        text = str(box.get("text_description", ""))
                        kind = "formula" if is_pure_math(text) else "figure_description"
                        counters[f"image_kind[{cn}]"][kind] += 1
                        if kind == "figure_description":
                            needs_figure = True
                if needs_figure:
                    totals["problems_with_figure"] += 1

                # 수식 깨짐 의심 (문항/해설 본문만 검사)
                body = " ".join(
                    str(b.get("text_description", ""))
                    for cn in ("문항(텍스트)", "문항(이미지)", "해설(텍스트)", "해설(이미지)")
                    for b in classes.get(cn, [])
                )
                m = GLUED_DIGIT.search(body) or LETTER_CIRCLED.search(body)
                suspect = bool(m)
                if suspect:
                    totals["suspect_broken_math"] += 1
                    counters["suspect_by_type"][ptype] += 1
                    suspects.append({
                        "source_data_name": str(src.get("source_data_name")),
                        "grade": gcode, "difficulty": diff, "type": ptype,
                        "snippet": body[max(0, m.start() - 25): m.end() + 25].replace("\n", " "),
                    })

                # 등급 분류
                if not (has_stem and has_answer and has_solution) or suspect:
                    tier = "C"
                elif needs_figure or not answer_text_only:
                    tier = "B"
                else:
                    tier = "A"
                counters["tier"][tier] += 1
                counters[f"tier_{gcode}"][tier] += 1
                if tier in ("A", "B"):
                    counters["usable_grade_diff"][f"{gcode}|{diff}"] += 1

    return zips, totals, counters, standards, suspects


def main() -> None:
    ap = argparse.ArgumentParser(description="AI Hub 라벨링 zip 조사")
    ap.add_argument("--root", type=Path, required=True, help='zip 최상위 폴더 (예: "D:\\수학")')
    ap.add_argument("--out", type=Path, default=Path("reports_aihub"))
    args = ap.parse_args()

    zips, totals, counters, standards, suspects = collect(args.root)
    if not zips:
        print("[알림] TL_*/VL_* zip 을 찾지 못했습니다. --root 경로를 확인하세요.")
        return

    total = max(totals["json_files"], 1)
    pct = lambda n: f"{n} ({n / total:.1%})"
    lines: list[str] = []
    lines.append(f"라벨링 zip {len(zips)}개 / JSON {totals['json_files']}개 (해석 실패 {totals['json_parse_fail']}개)")
    lines.append(
        f"정답 없음(텍스트·이미지 모두) {pct(totals['missing_answer_any'])} | "
        f"해설 없음(텍스트·이미지 모두) {pct(totals['missing_solution_any'])} | "
        f"문항 텍스트 없음 {pct(totals['missing_stem_text'])}"
    )
    lines.append(
        f"정답이 이미지로만 있음 {pct(totals['answer_image_only'])} | "
        f"해설이 이미지로만 있음 {pct(totals['solution_image_only'])}"
    )
    lines.append(f"그림/그래프 설명이 있는 문제 {pct(totals['problems_with_figure'])}")
    lines.append(
        f"수식 깨짐 의심 {pct(totals['suspect_broken_math'])} - 유형별 {dict(counters['suspect_by_type'])}"
    )
    lines.append(
        f"[문제 등급] A(텍스트 완비) {pct(counters['tier']['A'])} | "
        f"B(그림 필요) {pct(counters['tier']['B'])} | C(검수 필요) {pct(counters['tier']['C'])}"
    )
    for g in ("m1", "m2", "m3", "h1"):
        t = counters[f"tier_{g}"]
        lines.append(f"  - {g}: A {t['A']} / B {t['B']} / C {t['C']}  | 난이도 {dict(counters[f'difficulty_{g}'].most_common())}")
    lines.append("[A+B 사용 가능 문항: 학년|난이도] " + str(dict(sorted(counters["usable_grade_diff"].items()))))
    for name in ("school_grade", "semester", "publisher", "revision_year", "difficulty",
                 "problem_type", "class_name", "class_num_equals_boxes"):
        lines.append(f"[{name}] {dict(counters[name].most_common())}")
    for cn in IMAGE_CLASSES:
        lines.append(f"[이미지 상자 종류 {cn}] {dict(counters[f'image_kind[{cn}]'].most_common())}")
    lines.append(f"성취기준 조합(2022, 2015) 종류: {len(standards)}개 -> achievement_standards.csv")

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "survey_summary.txt").write_text("\n".join(lines), encoding="utf-8")
    csv_path = args.out / "achievement_standards.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["standard_2022", "standard_2015", "problem_count", "sample_ids", "unit_name"])
        for (s22, s15), rec in sorted(standards.items(), key=lambda kv: -kv[1]["count"]):
            w.writerow([s22, s15, rec["count"], ";".join(rec["samples"]), ""])

    random.seed(7)
    sample = random.sample(suspects, min(40, len(suspects)))
    sus_path = args.out / "suspect_samples.csv"
    with sus_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["source_data_name", "grade", "difficulty", "type", "snippet", "reviewer_ok_or_broken"])
        w.writeheader()
        for row in sample:
            row["reviewer_ok_or_broken"] = ""
            w.writerow(row)

    print("\n".join(lines))
    print(f"\n[저장] {args.out / 'survey_summary.txt'}\n[저장] {csv_path}\n[저장] {sus_path}")


if __name__ == "__main__":
    main()
