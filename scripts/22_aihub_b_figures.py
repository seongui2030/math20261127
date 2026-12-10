r"""AI Hub B 세트(그림이 꼭 필요한 문항) 중 카드가 비는 단원의 문항을 점검·그림을 잘라 적재 파일로 만든다.
(비용·외부 쓰기 없음. 원본 이미지 zip 을 읽기만 함)

    python scripts\22_aihub_b_figures.py                 # -> data/aihub_normalized/aihub_B_sel.jsonl + figures/
    python scripts\22_aihub_b_figures.py --units M17,M22  # 단원 바꾸기
    python scripts\22_aihub_b_figures.py --raw "<1.데이터 폴더>" --fig-dir <그림 폴더>   # 원천 위치·그림 위치 바꾸기

왜 따로 하나
    B 세트는 문제에 그림이 있어야 풀리는데(needs_figure) 그림 파일이 없어서 DB 에 넣지 않았던 문항이다.
    원본 문항 이미지(TS_/VS_*.zip 의 PNG)에서 라벨의 그림 상자('문항(이미지)' bbox)만 잘라 붙인다.
    원본 이미지 아래쪽에는 정답·해설이 함께 찍혀 있으므로 문항 이미지를 통째로 보여 주지 않는다.

빼는 문항 (사유는 aihub_B_sel_excluded.jsonl)
    보기가 그림(choices_are_figures)·보기 없음·답 여러 개·해설 없음/깨짐, 그림 상자가 '문항(이미지)'가 아닌 것(정답 쪽 그림),
    21_aihub_fix.py 규칙(R3 정답 못 맞춤, R4 소문항 답 묶음)에서 빠지는 것, 객관식 보기 5개가 아닌 것.
보정
    21_aihub_fix.py 와 같은 규칙 R1~R6 (원문자·정답 번호·보기 찌꺼기·문항 번호)
    + 손 보정 data/aihub_normalized/review/aihub_b_overrides.jsonl (생성: python tools/review/aihub_b_ov1.py)
      {"source_ref", "exclude"?, "stem_subs"?, "choice_set"?: [[번호, 새 보기]], "answer"?, "accepted_answers"?,
       "solution_md"?, "choices"?, "note"}
그림
    data/aihub_normalized/figures/<학년>_<번호>_<k>.png  ->  Storage `figures` 버킷의 aihub/b/ 아래에 올림(사용자)
    DB 의 figure_paths 는 'aihub/b/<파일>' (앱은 FIGURE_BASE_URL 이 없으면 로컬 figures/ 에서 읽음)
DB 반영 (사용자가 직접)
    ① Storage figures 버킷의 aihub/b/ 에 data/aihub_normalized/figures/*.png 업로드
    ② python scripts\06_load_supabase.py --file data\aihub_normalized\aihub_B_sel.jsonl --dry-run  (새 문항만 추가, 해설 포함. 확인 뒤 --dry-run 빼고)
    주의: 이후 07_retire_missing.py 는 A·B 두 파일을 쉼표로 함께 줄 것 (B 만 빠지면 B 문항이 모두 퇴역됨)
"""
from __future__ import annotations
import argparse, glob, importlib.util, io, json, re, zipfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data/aihub_normalized/aihub_B.jsonl"
OUT = ROOT / "data/aihub_normalized/aihub_B_sel.jsonl"
FIG_DIR = ROOT / "data/aihub_normalized/figures"
OV = ROOT / "data/aihub_normalized/review/aihub_b_overrides.jsonl"
RAW = Path("D:/AIHub_Data/download/30.수학_교과_문제_풀이과정_데이터/3.개방데이터/1.데이터")
UNITS = "M17,M22,M23,M24,M26,M33,U11,U19"
SKIP_FLAGS = {"choices_are_figures": "보기가 그림", "mc_without_choices": "객관식인데 보기 없음",
              "multi_answer": "답 여러 개", "solution_missing": "해설 없음", "solution_broken": "해설 깨짐"}

_spec = importlib.util.spec_from_file_location("fix21", ROOT / "scripts/21_aihub_fix.py")
fix21 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fix21)


def fig_name(r: dict, k: int) -> str:
    num = re.search(r"(\d+)$", r["source_ref"]).group(1)
    return f"{r['grade_code']}_{num}_{k}.png"


def open_zip(name: str, cache: dict):
    if name not in cache:
        split = "Training" if name.startswith("TS_") else "Validation"
        hits = glob.glob(str(RAW / split / "01.원천데이터" / f"{name}*"))
        cache[name] = zipfile.ZipFile(hits[0]) if hits else None
    return cache[name]


def apply_rules(r: dict, o: dict, cnt: Counter, strict: bool = False) -> str | None:
    """21_aihub_fix.py 와 같은 순서로 규칙을 적용. 빼야 하면 사유를 돌려준다.
    strict(초등): 21 --strict 와 같은 원본 번호 제거·R7 기호 정답·S1~S4 점검까지."""
    C = fix21.C
    conv = fix21.rule_sa_to_mc(r)
    if conv == "nomatch":
        return "R3 보기형 주관식인데 정답을 보기 번호로 맞추지 못함"
    if conv == "ok":
        cnt["R3_sa_to_mc"] += 1
    a = str(r.get("answer"))
    if r["qtype"] == "short_answer" and (len(re.findall(f"[{C}]", a)) >= 2 or re.search(r"\(1\).*\(2\)", a)):
        return "R4 소문항 여러 개의 답이 한 칸에 있음"
    lab = fix21.rule_answer_label(r)
    cnt["R2_answer_label"] += lab
    sub = False
    if not o.get("keep_circled") and conv != "ok":
        new = fix21.safe_sub_label(r["stem_md"])
        if new is not None:
            r["stem_md"], sub = new, True
            cnt["R1_sub_label"] += 1
    newc = fix21.rule_choices(r)
    if newc:
        r["choices"] = newc
        cnt["R5_choices"] += 1
    sol = r.get("solution_md") or ""
    if (sub or lab) and fix21.LABEL.match(sol) and len(re.findall(f"[{C}]", sol)) == 1:
        r["solution_md"] = fix21.LABEL.sub("", sol)
    for idx, text in o.get("choice_set", []):
        r["choices"][idx - 1] = text
        cnt["ov_choice_set"] += 1
    for old, new in o.get("stem_subs", []):
        if r["stem_md"].count(old) != 1:
            raise SystemExit(f"{r['source_ref']}: stem_subs '{old}' 가 {r['stem_md'].count(old)}곳")
        r["stem_md"] = r["stem_md"].replace(old, new)
    ns = fix21.STEM_NO.sub("", r["stem_md"], count=1)
    if ns != r["stem_md"] and "stem_md" not in o:
        r["stem_md"] = ns
        cnt["R6_stem_number"] += 1
    for k in ("stem_md", "choices", "answer", "accepted_answers", "solution_md"):
        if k in o:
            r[k] = o[k]
            cnt["ov_" + k] += 1
    if strict:
        if "stem_md" not in o:
            ns = fix21.STRICT_STEM_NO.sub("", r["stem_md"], count=1)
            if ns != r["stem_md"]:
                r["stem_md"] = ns
                cnt["R6b_stem_number"] += 1
        if "stem_md" not in o:
            cnt["R1b_leftover_number"] += fix21.rule_leftover_number(r)
        cnt["R7_symbol_answer"] += fix21.rule_symbol_answer(r)
        return fix21.strict_check(r)
    return None


def main():
    global SRC, OUT, OV, RAW, FIG_DIR
    ap = argparse.ArgumentParser()
    ap.add_argument("--units", default=UNITS, help="쉼표로 단원 id. 'all' 이면 단원 제한 없음 (초등은 all)")
    ap.add_argument("--no-figures", action="store_true", help="그림을 다시 자르지 않음(이미 있으면)")
    ap.add_argument("--src", type=Path, default=SRC, help="04 의 B 등급 (기본: 중·고등 aihub_B.jsonl)")
    ap.add_argument("--out", type=Path, default=OUT, help="결과 (제외 목록은 같은 폴더 aihub_B_sel_excluded.jsonl)")
    ap.add_argument("--ov", type=Path, default=OV, help="손 보정 덮어쓰기 파일")
    ap.add_argument("--strict", action="store_true", help="초등용 자동 점검(21 --strict 와 같음)")
    ap.add_argument("--raw", type=Path, default=RAW,
                    help="원천 이미지 zip 이 있는 '1.데이터' 폴더 (예: practice_data/aihub_sample/3.개방데이터/1.데이터)")
    ap.add_argument("--fig-dir", type=Path, default=FIG_DIR, help="잘라 낸 그림을 둘 폴더")
    a = ap.parse_args()
    SRC, OUT, OV, RAW, FIG_DIR = a.src, a.out, a.ov, a.raw, a.fig_dir
    units = None if a.units == "all" else set(a.units.split(","))
    ov = {}
    if OV.exists():
        for line in open(OV, encoding="utf-8"):
            if line.strip():
                o = json.loads(line)
                ov.setdefault(o["source_ref"], {}).update({k: v for k, v in o.items() if k != "source_ref"})
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    zips, out, excluded, cnt = {}, [], [], Counter()
    for line in open(SRC, encoding="utf-8"):
        r = json.loads(line)
        if units is not None and r.get("unit_id") not in units:
            continue
        m = r.get("source_meta") or {}
        o = ov.get(r["source_ref"], {})
        why = o.get("exclude")
        boxes = m.get("figure_boxes") or []
        if not why:
            # 초등(--strict)은 '보기 상자 없는 객관식'(정답이 ㉠·낱말인 고르기 문항)을 주관식으로 살린다. 대신 S1~S4 점검을 받음
            skip = {k: v for k, v in SKIP_FLAGS.items() if not (a.strict and k == "mc_without_choices")}
            why = next((skip[f] for f in m.get("flags", []) if f in skip), None)
        if not why and (not boxes or any(b.get("class") != "문항(이미지)" for b in boxes)):
            why = "그림 상자가 문제 쪽이 아님(정답·보기 그림)" if boxes else "그림 상자 없음"
        if not why and not o.get("include"):
            why = apply_rules(r, o, cnt, a.strict)
        if not why and r["qtype"] == "multiple_choice":
            ch = r.get("choices") or []
            ans = [x for x in str(r.get("answer")).split(",") if x.strip()]
            if len(ch) != 5 or [c.strip()[:1] for c in ch] != list(fix21.C[:5]):
                why = "객관식 보기가 ①~⑤ 다섯 개가 아님"
            elif not ans or any(not x.strip().isdigit() or not 1 <= int(x) <= 5 for x in ans):
                why = "객관식 정답 번호가 1~5 가 아님"
        if not why and not (r.get("solution_md") or "").strip():
            why = "해설 없음"
        if why:
            excluded.append({"source_ref": r["source_ref"], "unit_id": r["unit_id"], "reason": why})
            cnt["excluded"] += 1
            continue
        # 그림 자르기 (좌표가 이미지 밖·거꾸로·너무 작으면 뺌)
        from PIL import Image
        z = open_zip((m.get("zip") or "").replace("TL_", "TS_").replace("VL_", "VS_"), zips)
        if z is None:
            raise SystemExit(f"원본 zip 없음: {m.get('zip')}")
        im = Image.open(io.BytesIO(z.read((m.get("json") or "").replace(".json", ".png")))).convert("RGB")
        crops, pad = [], 4
        for b in boxes:
            x1, y1, x2, y2 = b["bbox"]
            box = (max(0, int(x1) - pad), max(0, int(y1) - pad), min(im.width, int(x2) + pad), min(im.height, int(y2) + pad))
            if box[2] - box[0] < 20 or box[3] - box[1] < 20:
                break
            crops.append(box)
        if len(crops) != len(boxes):
            excluded.append({"source_ref": r["source_ref"], "unit_id": r["unit_id"], "reason": "그림 상자 좌표 오류"})
            cnt["excluded"] += 1
            continue
        paths = []
        for k, box in enumerate(crops, 1):
            name = fig_name(r, k)
            if not (a.no_figures and (FIG_DIR / name).exists()):
                im.crop(box).save(FIG_DIR / name)
            paths.append(f"aihub/b/{name}")
        r["figure_paths"] = paths
        r["figure_path"] = paths[0]
        r["source_meta"] = {**m, "tier": "B", "figure_paths": paths, "fix_note": o.get("note", ""),
                            "show_item_image": False}
        out.append(r)
        cnt["kept"] += 1
    with open(OUT, "w", encoding="utf-8") as fo:
        for r in out:
            fo.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(OUT.with_name("aihub_B_sel_excluded.jsonl"), "w", encoding="utf-8") as fo:
        for e in excluded:
            fo.write(json.dumps(e, ensure_ascii=False) + "\n")
    per = Counter((r["unit_id"], r["difficulty"]) for r in out)
    print(f"남김 {len(out)} / 뺌 {len(excluded)} -> {OUT}")
    print("보정·제외:", dict(cnt))
    print("빠진 사유:", dict(Counter(e["reason"] for e in excluded)))
    for u in sorted(units if units is not None else {r["unit_id"] for r in out}):
        print(f"  {u}: 하 {per[(u, 'low')]} 중 {per[(u, 'mid')]} 상 {per[(u, 'high')]}")


if __name__ == "__main__":
    main()
