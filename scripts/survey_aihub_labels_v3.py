"""AI Hub 라벨링 zip(TL_*, VL_*) 조사 도구 3.2판.

3.2판에서 달라진 점 (3.1판이 만든 표본 59개를 직접 읽고 판정한 결과)
  a) circled_after_symbol: 표본 12개 중 진짜 6개, 오탐 5개(①-②, ①+② 같은 연립방정식 번호), 판단 불가 1개.
     '+' '-' 앞은 검사하지 않고, 바로 뒤가 end{...} 줄인 경우도 제외합니다. (진짜 6개는 모두 유지됨)
  b) delimiter_anomaly('다$. $이'): 표본 11개 모두 화면상 문제 없는 사소한 표기 -> 검수 대상(C)에서 제외하고,
     ETL 정리 대상으로만 집계합니다. 소수점 뒤 공백('0. 9455')도 같은 방식으로 집계합니다.
  c) HTML: 일반 텍스트 상자의 HTML 은 12개 중 10개가 <div>/<span> 포장일 뿐이었습니다 -> C 에서 제외(정리 대상).
     표(table)가 들어 있으면 '표 포함'으로 보고 B 로 분류합니다. 이미지 상자의 HTML 은 표인지 전체 페이지인지 구분해 집계합니다.
  d) 표만 있어 원천 이미지 없이 HTML 표로 대체할 수 있는 문제 수(table_only)를 새로 셉니다.
  e) 정답/오답 텍스트도 깨짐 검사 대상에 포함합니다. (선택지도 학생에게 보이는 글이므로)
  f) 깨짐 의심 중 '해설에서만 깨진 문제' 수를 셉니다. (문항·정답이 정상이면 해설만 다시 만들어 쓸 수 있음)

3.1판에서 달라진 점 (3판 실행 결과를 보고 고친 것)
  a) 단원 목록을 PyYAML 없이 읽습니다. 3판은 PyYAML 이 없으면 조용히 건너뛰어, 문제가 0개인
     고등 단원 23개가 재고표에서 빠졌습니다. 이제 42개 단원이 모두 표시됩니다.
  b) 동그라미 숫자 규칙을 둘로 나눠 집계합니다(circled_after_letter / circled_after_symbol).
     3판에서 규칙을 넓힌 뒤 건수가 76 -> 95로 늘어, 어느 쪽이 늘었는지 확인하기 위함입니다.
  c) 일반 텍스트 상자(문항/정답/오답/해설 텍스트)에 HTML 태그가 섞인 문제는 C(검수 필요)로 분류합니다.
     이미지 상자 속 HTML(표를 HTML 로 옮긴 것)은 그림 필요(B)로 두고 건수만 셉니다.
  d) suspect_samples.csv 는 원인별로 최대 12개씩 뽑습니다(원인마다 정확도를 따로 확인).
     html_samples.csv 를 새로 만듭니다(텍스트 상자 20개 + 이미지 상자 20개).
  e) --min-cell(기본 10): 단원 x 난이도 칸에 최소 필요한 문제 수. 부족한 칸은 숫자 뒤에 * 표시.

2판과 달라진 점
  1) 수식 깨짐 판정 규칙 정밀화: 40개 표본 검토에서 옛 규칙의 약 90%가 오탐이었습니다.
     - 닫는 $ 가 영문/숫자/닫는괄호 뒤에 오고 곧바로 숫자가 붙는 경우만 '숫자 붙음'으로 판정
     - 한글 바로 뒤의 '$.' '$,' 같은 구분자 이탈을 별도 항목으로 집계 ('$a$, $b$' 같은 정상 표기는 제외)
     - 학생에게 실제로 보여 줄 글(문항·해설 텍스트, 수식 상자)만 검사합니다.
       그림 설명(figure_description)은 어차피 원천 이미지로 대체하므로 검사에서 제외합니다.
  2) 그림 위치 구분: 문제 본문 / 선택지·정답 / 해설
  3) 문제 등급 기준 수정: 정답이 '수식 이미지'인 것은 텍스트와 같이 쓸 수 있으므로 그림 필요로 보지 않음
  4) 단원 × 난이도 문제 재고표(coverage_matrix.csv): 성취기준 -> 단원 매핑표를 읽어 계산

사용법 (저장소 루트에서, PowerShell):
    python .\\scripts\\survey_aihub_labels_v3.py --root "D:\\수학"

만들어지는 파일 (reports_aihub/)
    survey_summary.txt, achievement_standards.csv, suspect_samples.csv, html_samples.csv, coverage_matrix.csv

문제 등급
    A 텍스트 완비 : 문항+정답+해설이 있고, 본문/선택지에 그림이 없고, 깨짐 의심이 없음
    B 그림 필요   : 문항+정답+해설이 있고, 본문/선택지에 그림이 있음 (원천 이미지 오려 내기 필요)
    C 검수 필요   : 정답/해설 누락, 수식 깨짐 의심, 일반 텍스트에 HTML 태그 섞임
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
REPO_ROOT = Path(__file__).resolve().parents[1]

MATH_SPAN = re.compile(r"\$[^$]*\$|\\\[.*?\\\]", re.DOTALL)
HANGUL = re.compile(r"[가-힣]")
CODE_RE = re.compile(r"\[([^\]]+)\]")
# 태그 이름 바로 뒤가 공백·>·/ 인 경우만 HTML 로 봅니다. (수식 속 "q<p$" 같은 부등호를 태그로 오인하지 않기 위함)
HTML_TAG = re.compile(r"</?(?:table|tr|td|th|span|div|br|p|html|head|body|style)(?=[\s>/])", re.IGNORECASE)
HTML_TABLE = re.compile(r"<table\b|table_tabular|<tr\b|<td\b", re.IGNORECASE)
HTML_PAGE = re.compile(r"<html\b|<body\b|<style\b|<head\b", re.IGNORECASE)
DECIMAL_SPACE = re.compile(r"(?<=\d)\. (?=\d)")  # 소수점 뒤 공백: "0. 9455"

# (a) 닫는 $ 가 영문/숫자/닫는괄호 뒤에 오고 곧바로 숫자가 붙음: 예) "$A$0", "$h(4)$0"
GLUED_DIGIT = re.compile(r"(?<=[A-Za-z0-9)\]}])\$\d")
# (b1) 변수 글자 바로 뒤의 동그라미 숫자: f(2) 가 "f②" 로 바뀐 경우. 예) "f②", "-i④"
#      LaTeX 명령 끝 글자(\cdot①, \Rightarrow④)는 수식 번호/순서 표기라 정상이므로 제외합니다.
CIRCLED_AFTER_LETTER = re.compile(r"(?<![\\A-Za-z])[A-Za-z][①②③④⑤⑥⑦⑧⑨⑩]")
# (b2) 숫자·닫는괄호·등호·연산자 바로 뒤의 동그라미 숫자. 예) "=⑨0", "g^{-1}⑤"
#      3.2판: 연립방정식 번호(①-②, ①+②)가 오탐이라 +, - 는 뺐고, 바로 뒤가 \end 인 경우도 뺐습니다.
CIRCLED_AFTER_SYMBOL = re.compile(r"[0-9)\]}=^][①②③④⑤⑥⑦⑧⑨⑩](?!\s*\\end)")
# (c) 구분자 이탈: 한글 바로 뒤의 "$." "$," (예: "있습니다$. A$점")
#     주의: "$a$, $b$" 처럼 수식 사이의 쉼표는 정상이므로 "$ , $" 형태는 검사하지 않습니다.
DELIM_ANOMALY = re.compile(r"[가-힣]\$[.,]")
CHECKS = (("glued_digit", GLUED_DIGIT), ("circled_after_letter", CIRCLED_AFTER_LETTER),
          ("circled_after_symbol", CIRCLED_AFTER_SYMBOL))   # delimiter_anomaly 는 사소한 표기라 C 판정에서 제외
REASON_ORDER = ("glued_digit", "circled_after_letter", "circled_after_symbol")

GRADE_CODE = {
    ("중학교", "1학년"): "m1", ("중학교", "2학년"): "m2", ("중학교", "3학년"): "m3",
    ("고등학교", "1학년"): "h1", ("고등학교", "2학년"): "h2", ("고등학교", "3학년"): "h3",
}
IMAGE_CLASSES = ("문항(이미지)", "정답(이미지)", "오답(이미지)", "해설(이미지)")
DIFFS = ("하", "중", "상")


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


def load_unit_map(path: Path) -> dict[str, tuple[str, str, str]]:
    """code_2015_primary -> (unit_id, unit_name, scope)"""
    if not path.exists():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        return {
            r["code_2015_primary"]: (r["unit_id"], r["unit_name"], r["scope"])
            for r in csv.DictReader(f)
        }


def collect(root: Path, unit_map: dict[str, tuple[str, str, str]]):
    counters: dict[str, Counter] = defaultdict(Counter)
    standards: dict[tuple[str, str], dict[str, Any]] = {}
    totals = Counter()
    suspects: list[dict[str, str]] = []
    matrix: dict[tuple[str, str, str], dict[str, Counter]] = defaultdict(lambda: defaultdict(Counter))
    html_pool: dict[str, list[dict[str, str]]] = {"text": [], "image": []}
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
                codes = CODE_RE.findall(s2015)
                primary_code = codes[0] if codes else ""

                classes: dict[str, list] = {}
                for block in data.get("learning_data_info", []) or []:
                    cname = str(block.get("class_name"))
                    counters["class_name"][cname] += 1
                    boxes = block.get("class_info_list", []) or []
                    classes.setdefault(cname, []).extend(boxes)
                    counters["class_num_equals_boxes"][str(block.get("class_num") == len(boxes))] += 1

                def has(*names: str) -> bool:
                    return any(classes.get(n) for n in names)

                def text_of(box: dict) -> str:
                    return str(box.get("text_description", ""))

                # 상자 본문에 HTML 태그(표 등)가 섞여 있는지
                html_hit = False
                text_table_locs: set[str] = set()
                html_wrapper_text = False
                text_loc_of = {"문항(텍스트)": "stem", "정답(텍스트)": "choice", "오답(텍스트)": "choice", "해설(텍스트)": "solution"}
                for cn_, boxes_ in classes.items():
                    for b_ in boxes_:
                        t_ = text_of(b_)
                        mh = HTML_TAG.search(t_)
                        if not mh:
                            continue
                        counters["html_in_class"][cn_] += 1
                        html_hit = True
                        is_table = bool(HTML_TABLE.search(t_))
                        kind_ = "text" if cn_.endswith("(텍스트)") else "image"
                        snip_ = t_[max(0, mh.start() - 30): mh.end() + 60].replace("\n", " ")
                        html_pool[kind_].append({"source_data_name": str(src.get("source_data_name")), "grade": gcode,
                                                 "class": cn_, "has_table": str(is_table), "snippet": snip_})
                        if kind_ == "text":
                            if is_table:
                                text_table_locs.add(text_loc_of.get(cn_, "stem"))
                            else:
                                html_wrapper_text = True
                        else:
                            counters["html_image_kind"]["page" if HTML_PAGE.search(t_) else ("table" if is_table else "other")] += 1
                if html_hit:
                    totals["problems_with_html"] += 1
                if text_table_locs:
                    totals["problems_with_table_in_text"] += 1
                if html_wrapper_text:
                    totals["problems_html_wrapper_text"] += 1

                has_stem = has("문항(텍스트)")
                has_answer = has("정답(텍스트)", "정답(이미지)")
                has_solution = has("해설(텍스트)", "해설(이미지)")
                complete = has_stem and has_answer and has_solution
                if not has_answer:
                    totals["missing_answer_any"] += 1
                if not has_solution:
                    totals["missing_solution_any"] += 1
                if not has_stem:
                    totals["missing_stem_text"] += 1

                # 그림 위치: 문제 본문 / 선택지·정답 / 해설
                fig = {"stem": False, "choice": False, "solution": False}
                loc_of = {"문항(이미지)": "stem", "정답(이미지)": "choice", "오답(이미지)": "choice", "해설(이미지)": "solution"}
                shown: list[tuple[str, str]] = []  # (class, text) 학생에게 보여 줄 글
                for cn in ("문항(텍스트)", "정답(텍스트)", "오답(텍스트)", "해설(텍스트)"):
                    shown += [(cn, text_of(b)) for b in classes.get(cn, [])]
                fig_total = fig_table = 0
                for cn in IMAGE_CLASSES:
                    for b in classes.get(cn, []):
                        t = text_of(b)
                        pure = is_pure_math(t)
                        counters[f"image_kind[{cn}]"]["formula" if pure else "figure_description"] += 1
                        if pure:
                            shown.append((cn, t))
                        else:
                            fig[loc_of[cn]] = True
                            fig_total += 1
                            if HTML_TABLE.search(t) and not HTML_PAGE.search(t):
                                fig_table += 1
                for loc_ in text_table_locs:      # 일반 텍스트 상자 안의 표도 '그림 필요'와 같이 취급
                    fig[loc_] = True
                has_table_fig = fig_table > 0 or bool(text_table_locs)
                table_only = has_table_fig and (fig_total - fig_table) == 0
                for k, v in fig.items():
                    if v:
                        counters["figure_location"][k] += 1
                if any(fig.values()):
                    totals["problems_with_figure_any"] += 1

                # 수식 깨짐 의심: 학생에게 보여 줄 글만 검사
                reasons: set[str] = set()
                hits: dict[str, tuple[str, str]] = {}
                cos_delim = cos_dec = False
                for cn, t in shown:
                    if DELIM_ANOMALY.search(t):
                        cos_delim = True
                    if DECIMAL_SPACE.search(t):
                        cos_dec = True
                    for rname, rx in CHECKS:
                        m = rx.search(t)
                        if m:
                            reasons.add(rname)
                            hits.setdefault(rname, (cn, t[max(0, m.start() - 25): m.end() + 25].replace("\n", " ")))
                if cos_delim:
                    totals["cosmetic_delimiter"] += 1
                if cos_dec:
                    totals["cosmetic_decimal_space"] += 1
                suspect = bool(reasons)
                if suspect:
                    totals["suspect_broken_math"] += 1
                    for r_ in reasons:
                        counters["suspect_reason"][r_] += 1
                    counters["suspect_by_type"][ptype] += 1
                    solution_only = all(h[0].startswith("해설") for h in hits.values())
                    if solution_only:
                        totals["suspect_solution_only"] += 1
                    suspects.append({
                        "source_data_name": str(src.get("source_data_name")),
                        "grade": gcode, "difficulty": diff, "type": ptype, "hits": hits,
                    })

                # 등급
                if not complete or suspect:
                    tier = "C"
                elif fig["stem"] or fig["choice"]:
                    tier = "B"
                else:
                    tier = "A"
                if tier in ("A", "B") and fig["solution"]:
                    totals["usable_with_solution_figure"] += 1
                if table_only:
                    totals["table_only_problems"] += 1
                    if tier == "B":
                        totals["b_table_only"] += 1
                counters["tier"][tier] += 1
                counters[f"tier_{gcode}"][tier] += 1
                if tier in ("A", "B"):
                    counters["usable_grade_diff"][f"{gcode}|{diff}"] += 1

                # 단원 x 난이도 재고
                if unit_map:
                    um = unit_map.get(primary_code)
                    key = um if um else ("?", f"(매핑 없음) {primary_code}", "?")
                    matrix[key][diff][tier] += 1

    return zips, totals, counters, standards, suspects, matrix, html_pool


def load_all_units(path: Path) -> list[tuple[str, str, str]]:
    """curriculum_units.yaml 에서 (unit_id, name, level) 목록. PyYAML 없이 정규식으로 읽습니다.

    id 는 U01~U42(고등), M01~M35(중학교). level 줄이 없으면 id 첫 글자로 정합니다 (U=high, M=middle).
    초등(E01~E48)은 이 조사 도구의 범위 밖이라 건너뜁니다. id 와 바로 다음 name 줄을 한 단원씩 짝지어 읽으므로
    초등 단원이 섞여 있어도 이름이 밀리지 않습니다.
    """
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8")
    pairs = re.findall(r'^\s*-\s*id:\s*([UME]\d+)[ \t]*(?:#[^\n]*)?\n\s*name:\s*"([^"]+)"', text, re.M)
    return [(i, n, "middle" if i.startswith("M") else "high") for i, n in pairs if not i.startswith("E")]


def main() -> None:
    ap = argparse.ArgumentParser(description="AI Hub 라벨링 zip 조사 (3.2판)")
    ap.add_argument("--root", type=Path, required=True, help='zip 최상위 폴더 (예: "D:\\수학")')
    ap.add_argument("--out", type=Path, default=Path("reports_aihub"))
    ap.add_argument("--unit-map", type=Path, default=REPO_ROOT / "configs" / "standard_unit_map.csv")
    ap.add_argument("--units-yaml", type=Path, default=REPO_ROOT / "configs" / "curriculum_units.yaml")
    ap.add_argument("--min-cell", type=int, default=10, help="단원 x 난이도 칸에 최소로 필요한 문제 수 (부족 표시 기준)")
    args = ap.parse_args()

    unit_map = load_unit_map(args.unit_map)
    zips, totals, counters, standards, suspects, matrix, html_pool = collect(args.root, unit_map)
    if not zips:
        print("[알림] TL_*/VL_* zip 을 찾지 못했습니다. --root 경로를 확인하세요.")
        return

    total = max(totals["json_files"], 1)
    pct = lambda n: f"{n} ({n / total:.1%})"
    L: list[str] = []
    L.append(f"라벨링 zip {len(zips)}개 / JSON {totals['json_files']}개 (해석 실패 {totals['json_parse_fail']}개)")
    L.append(
        f"정답 없음 {pct(totals['missing_answer_any'])} | 해설 없음 {pct(totals['missing_solution_any'])} | "
        f"문항 텍스트 없음 {pct(totals['missing_stem_text'])}"
    )
    L.append(f"그림 설명이 있는 문제(어디든) {pct(totals['problems_with_figure_any'])} | 위치별 {dict(counters['figure_location'])}")
    L.append(f"HTML 태그가 섞인 문제 {pct(totals['problems_with_html'])} | 위치별 {dict(counters['html_in_class'])}")
    L.append(
        f"  - 일반 텍스트 상자: <div>/<span> 포장만 있음 {totals['problems_html_wrapper_text']}문제(정리하면 됨), "
        f"표 포함 {totals['problems_with_table_in_text']}문제(B 로 분류) | 이미지 상자: {dict(counters['html_image_kind'])}"
    )
    L.append(
        f"  - 표만 있어 원천 이미지 없이 HTML 표로 대체할 수 있는 문제 {totals['table_only_problems']}개 "
        f"(그중 B 등급 {totals['b_table_only']}개)"
    )
    L.append(
        f"[정리 대상(사소한 표기, C 아님)] '$. $' 구분자 {totals['cosmetic_delimiter']}문제 | "
        f"소수점 뒤 공백('0. 9455') {totals['cosmetic_decimal_space']}문제"
    )
    L.append(
        f"수식 깨짐 의심 {pct(totals['suspect_broken_math'])} | 원인별 {dict(counters['suspect_reason'])} | 유형별 {dict(counters['suspect_by_type'])}"
    )
    L.append(f"  - 깨짐 의심 중 해설에서만 깨진 문제 {totals['suspect_solution_only']}개 (문항·정답·선택지는 정상 -> 해설만 다시 만들면 사용 가능)")
    L.append(
        f"[문제 등급] A(텍스트 완비) {pct(counters['tier']['A'])} | B(그림 필요) {pct(counters['tier']['B'])} | "
        f"C(검수 필요) {pct(counters['tier']['C'])} | A+B 중 해설에 그림 있음 {totals['usable_with_solution_figure']}"
    )
    for g in ("m1", "m2", "m3", "h1"):
        t = counters[f"tier_{g}"]
        L.append(f"  - {g}: A {t['A']} / B {t['B']} / C {t['C']} | 난이도 {dict(counters[f'difficulty_{g}'].most_common())}")
    L.append("[A+B 사용 가능 문항: 학년|난이도] " + str(dict(sorted(counters["usable_grade_diff"].items()))))
    for name in ("school_grade", "difficulty", "problem_type", "publisher", "class_num_equals_boxes"):
        L.append(f"[{name}] {dict(counters[name].most_common())}")
    for cn in IMAGE_CLASSES:
        L.append(f"[이미지 상자 {cn}] {dict(counters[f'image_kind[{cn}]'].most_common())}")
    L.append(f"성취기준 조합(2022, 2015) 종류: {len(standards)}개")

    args.out.mkdir(parents=True, exist_ok=True)

    # 성취기준 목록
    with (args.out / "achievement_standards.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["standard_2022", "standard_2015", "problem_count", "sample_ids", "unit_name"])
        for (s22, s15), rec in sorted(standards.items(), key=lambda kv: -kv[1]["count"]):
            w.writerow([s22, s15, rec["count"], ";".join(rec["samples"]), ""])

    # 깨짐 의심 표본: 원인별로 최대 12개씩 (원인마다 정확도를 따로 확인하기 위함)
    random.seed(7)
    sus_rows: list[dict[str, str]] = []
    for rname in REASON_ORDER:
        pool = [x for x in suspects if rname in x["hits"]]
        for x in random.sample(pool, min(12, len(pool))):
            cn_, snip_ = x["hits"][rname]
            sus_rows.append({"source_data_name": x["source_data_name"], "grade": x["grade"], "difficulty": x["difficulty"],
                             "type": x["type"], "reason": rname, "class": cn_, "snippet": snip_, "reviewer_ok_or_broken": ""})
    with (args.out / "suspect_samples.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["source_data_name", "grade", "difficulty", "type", "reason", "class", "snippet", "reviewer_ok_or_broken"])
        w.writeheader()
        w.writerows(sus_rows)

    # HTML 표본: 텍스트 상자 20개 + 이미지 상자 20개
    with (args.out / "html_samples.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["kind", "source_data_name", "grade", "class", "has_table", "snippet"])
        w.writeheader()
        for kind in ("text", "image"):
            pool = html_pool[kind]
            for x in random.sample(pool, min(20, len(pool))):
                w.writerow({"kind": kind, **x})

    # 단원 x 난이도 재고표
    if unit_map:
        all_units = load_all_units(args.units_yaml)
        rows_out = []
        seen_ids = set()
        for (uid, uname, scope), by_diff in sorted(matrix.items(), key=lambda kv: (kv[0][2] != "high", kv[0][0])):
            seen_ids.add(uid)
            row = {"unit_id": uid, "unit_name": uname, "scope": scope}
            total_n = usable_n = 0
            for d in DIFFS:
                c = by_diff.get(d, Counter())
                row[f"usable_{d}"] = c["A"] + c["B"]
                row[f"textready_{d}"] = c["A"]
                total_n += sum(c.values())
                usable_n += c["A"] + c["B"]
            row["total"] = total_n
            row["usable_total"] = usable_n
            rows_out.append(row)
        for uid, uname, level in all_units:  # 데이터가 하나도 없는 단원도 0 으로 표시
            if uid not in seen_ids:
                rows_out.append({"unit_id": uid, "unit_name": uname, "scope": level, "usable_하": 0, "usable_중": 0,
                                 "usable_상": 0, "textready_하": 0, "textready_중": 0, "textready_상": 0,
                                 "total": 0, "usable_total": 0})
        fields = ["unit_id", "unit_name", "scope", "total", "usable_total",
                  "usable_하", "usable_중", "usable_상", "textready_하", "textready_중", "textready_상"]
        with (args.out / "coverage_matrix.csv").open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows_out)

        high_rows = sorted((r for r in rows_out if r["scope"] == "high"), key=lambda r: r["unit_id"])
        mc = args.min_cell
        thin = sum(1 for r in high_rows for d in DIFFS if r[f"usable_{d}"] < mc)
        zero_units = sum(1 for r in high_rows if r["usable_total"] == 0)
        L.append("")
        if not all_units:
            L.append(f"[알림] {args.units_yaml} 를 읽지 못했습니다. 문제가 0개인 단원은 아래 표에 나오지 않습니다.")
        L.append(f"[고등 단원 재고: 사용가능(A+B) 하/중/상] 단원 {len(high_rows)}개 x 3 = {len(high_rows) * 3}칸 중 "
                 f"{mc}개 미만인 칸 {thin}개 (* 표시), 문제가 0개인 단원 {zero_units}개")
        for r in high_rows:
            cells = " / ".join(f"{r[f'usable_{d}']}{'*' if r[f'usable_{d}'] < mc else ''}" for d in DIFFS)
            L.append(f"  {r['unit_id']} {r['unit_name']}: {cells}" + ("  <- 데이터 없음" if r["usable_total"] == 0 else ""))
        mid_rows = [r for r in rows_out if r["scope"] == "middle"]
        L.append(f"[중학교 단원(초안) {len(mid_rows)}개] 사용가능 합계 {sum(r['usable_total'] for r in mid_rows)}개, "
                 f"상 난이도 {mc}개 미만인 단원 {sum(1 for r in mid_rows if r['usable_상'] < mc)}개")
        unmapped = [r for r in rows_out if r["scope"] == "?"]
        if unmapped:
            L.append(f"[경고] 매핑표에 없는 성취기준 코드 {len(unmapped)}종: " + ", ".join(r["unit_name"] for r in unmapped))
    else:
        L.append(f"[알림] 매핑표를 찾지 못해 재고표(coverage_matrix.csv)를 만들지 않았습니다: {args.unit_map}")
        L.append("       standard_unit_map.csv 를 위 경로(configs 폴더)에 복사한 뒤 다시 실행하세요.")

    (args.out / "survey_summary.txt").write_text("\n".join(L), encoding="utf-8")
    print("\n".join(L))
    written = [p_.name for p_ in sorted(args.out.glob("*")) if p_.suffix in (".txt", ".csv")]
    print(f"\n[저장] {args.out} 폴더: " + ", ".join(written))


if __name__ == "__main__":
    main()
