r"""/ebsi-add 스킬의 기계 점검 도구. 새 모의고사 회차를 넣을 때 사람이 놓치기 쉬운 것을 대신 센다.
DB·Storage 에는 아무것도 쓰지 않는다. 쓰는 곳은 --out 으로 준 파일·폴더뿐.

사용 예 (PowerShell, 프로젝트 폴더에서)
    python tools\review\ebsi_add_check.py new --grade 1
        data\ebsi\h1 의 PDF 중 아직 적재 파일에 없는 회차(문제지·해설 짝)를 찾는다.
    python tools\review\ebsi_add_check.py items 2026_03_hs1
        번호 1~30, 정답, 대조 상태, 단원 태그, 두 조각 문항 이미지를 보고한다(멈추지 않음).
    python tools\review\ebsi_add_check.py ready 2026_03_hs1
        17 을 돌리기 전 관문. 막을 것이 하나라도 있으면 종료 코드 1.
    python tools\review\ebsi_add_check.py split --old data\ebsi\load\ebsi_h1.jsonl --new <17 결과> --exams 2026_03_hs1 --out <새 회차만>
        기존 회차 행이 한 글자도 안 바뀌었는지 보고, 새 회차 행만 뽑는다.
    python tools\review\ebsi_add_check.py upload --add <새 회차만> --out data\ebsi\_upload_<날짜>
        적재 파일이 가리키는 그림을 Storage 와 같은 경로로 복사하고 빠진 것을 보고한다.
"""
import argparse
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EBSI = ROOT / "data" / "ebsi"
EXAM = re.compile(r"^(\d{4})_(\d{2})_hs([123])$")          # 예: 2026_03_hs1
PDF = re.compile(r"^(.+)_(problem|solution)\.pdf$")
IGNORE = ("embedding",)                                     # 임베딩은 계산 오차가 있을 수 있어 비교에서 뺌
N_ITEMS = 30


# ------------------------------------------------------------------ 파일 읽기·쓰기
def read_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def write_jsonl(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def exam_of(r):
    """적재 행의 회차 이름. source_ref '2026_03_hs1_q07' -> '2026_03_hs1'"""
    return r["source_ref"].rsplit("_q", 1)[0]


# ------------------------------------------------------------------ 0단계: 새 회차 찾기
def find_new_exams(pdf_dir, loaded):
    """pdf_dir 안의 *_problem.pdf / *_solution.pdf 짝을 보고 (새 회차 목록, 문제 목록)을 돌려준다."""
    kinds, problems = {}, []
    for p in sorted(Path(pdf_dir).glob("*.pdf")):
        if p.name[:11] in loaded:                            # 적재된 회차의 보조 파일(예: 11월 _problem_odd.pdf)
            continue
        m = PDF.match(p.name)
        if not m or not EXAM.match(m.group(1)):
            problems.append(f"{p.name}: 이름 규칙(YYYY_MM_hsN_problem.pdf / _solution.pdf)과 다름")
            continue
        kinds.setdefault(m.group(1), set()).add(m.group(2))
    new = []
    for exam, have in sorted(kinds.items()):
        if have != {"problem", "solution"}:
            missing = "해설(_solution.pdf)" if "solution" not in have else "문제지(_problem.pdf)"
            problems.append(f"{exam}: {missing} 이 없음")
            continue
        new.append(exam)
    return new, problems


# ------------------------------------------------------------------ 1~8단계: 문항 점검
def check_numbers(rows, expect=N_ITEMS):
    """번호가 1~expect 를 빠짐·중복 없이 채우는지."""
    nums = [int(r["number"]) for r in rows]
    problems = []
    missing = [n for n in range(1, expect + 1) if n not in nums]
    if missing:
        problems.append(f"빠진 번호: {missing}")
    dup = sorted({n for n in nums if nums.count(n) > 1})
    if dup:
        problems.append(f"중복 번호: {dup}")
    extra = sorted(n for n in set(nums) if not 1 <= n <= expect)
    if extra:
        problems.append(f"범위 밖 번호: {extra}")
    return problems


def not_verified(sol_rows):
    """원본 화면 대조가 끝나지 않은 해설 번호(verified·fixed 가 아닌 것)."""
    return [int(r["number"]) for r in sol_rows if r.get("visual_check") not in ("verified", "fixed")]


def multi_piece(fig_rows):
    """문항 이미지가 두 조각 이상인 문항 -> [(번호, [쪽...])]. 둘째 조각이 머리글·쪽 번호인지 눈으로 볼 대상."""
    return [(int(r["number"]), [s["page"] for s in r["item_segments"]])
            for r in fig_rows if len(r.get("item_segments") or []) > 1]


def latest_tags(tag_rows, exam):
    """unit_tags.jsonl 에서 그 회차의 번호별 마지막 기록."""
    out = {}
    for t in tag_rows:
        if t["exam"] == exam:
            out[int(t["number"])] = t
    return out


def item_report(exam, ebsi=EBSI):
    """회차 하나의 중간 파일을 보고 (막을 문제 목록, 참고 목록)을 돌려준다."""
    block, info = [], []
    files = {"latex": ebsi / "latex" / f"{exam}.jsonl", "solutions": ebsi / "solutions" / f"{exam}.jsonl",
             "figures": ebsi / "figures" / f"{exam}.jsonl"}
    rows = {}
    for name, p in files.items():
        if p.exists():
            rows[name] = read_jsonl(p)
        else:
            block.append(f"{name}: {p.name} 없음 (앞 단계 스크립트를 먼저 실행)")
    if "latex" in rows:
        block += [f"본문 {x}" for x in check_numbers(rows["latex"])]
        nr = [int(r["number"]) for r in rows["latex"] if r.get("needs_review")]
        if nr:
            info.append(f"본문 자동 검토 경고(needs_review): {nr} -> 원본과 대조")
        pic = [int(r["number"]) for r in rows["latex"]
               if r.get("choices") and all(not str(c or "").strip() for c in r["choices"])]
        if pic:                                              # 앱은 이런 문항에 원본 문항 이미지를 보여 줌 (app/images.py)
            info.append(f"보기가 그림인 문항(보기 글자 없음): {pic} -> 원본 문항 이미지 qNN.png 에 번호 ①~⑤ 와 보기 그림이 모두 들어 있는지 확인")
    if "solutions" in rows:
        sol = rows["solutions"]
        block += [f"정답 {x}" for x in check_numbers(sol)]
        empty = [int(r["number"]) for r in sol if str(r.get("answer") or "").strip() == ""]
        if empty:
            block.append(f"정답 빈칸: {empty}")
        mis = [int(r["number"]) for r in sol if r.get("answer_check") == "mismatch"]
        if mis:                                              # 참고용 신호: 해설 끝 [보충 설명] 때문에 생기기도 함
            info.append(f"정답표와 해설 마지막 값이 다름(answer_check=mismatch): {mis} -> 대조 때 정답표 값과 해설 결론을 꼭 비교")
        nv = not_verified(sol)
        if nv:
            block.append(f"원본 대조 안 끝남(visual_check): {nv}")
    if "figures" in rows:
        mp = multi_piece(rows["figures"])
        if mp:
            info.append("두 조각 문항 이미지(둘째 조각이 머리글·쪽 번호인지 확인): " +
                        ", ".join(f"{n}번 쪽{pages}" for n, pages in mp))
    tag_file = ebsi / "review" / "unit_tags.jsonl"
    tags = latest_tags(read_jsonl(tag_file), exam) if tag_file.exists() else {}
    untagged = [n for n in range(1, N_ITEMS + 1) if n not in tags]
    if untagged:
        block.append(f"단원 태그 없음: {untagged}")
    low = sorted(n for n, t in tags.items() if t.get("confidence") == "low")
    if low:
        info.append(f"단원 확신도 low(선생님 확인): {low}")
    return block, info


# ------------------------------------------------------------------ 9단계: 기존 행 비교와 새 회차 뽑기
def _diff_keys(a, b, ignore=IGNORE):
    """두 행에서 값이 다른 열 이름 목록(ignore 제외)."""
    keys = (set(a) | set(b)) - set(ignore)
    return sorted(k for k in keys if a.get(k) != b.get(k))


def split_rows(old_rows, new_rows, new_exams, expect=N_ITEMS):
    """17 이 다시 만든 new_rows 를 old_rows 와 비교한다.
    돌려주는 것: (새 회차 행만, 문제 목록). 문제 목록이 비어 있어야 적재해도 안전하다."""
    problems = []
    old = {r["source_ref"]: r for r in old_rows}
    new = {r["source_ref"]: r for r in new_rows}
    for ref, r in old.items():                                   # ① 기존 행은 그대로여야 함
        if ref not in new:
            problems.append(f"{ref}: 기존 행이 새 파일에서 사라짐")
            continue
        diff = _diff_keys(r, new[ref])
        if diff:
            problems.append(f"{ref}: 기존 행이 바뀜 ({', '.join(diff)})")
    add = [r for ref, r in new.items() if ref not in old]
    for exam in sorted({exam_of(r) for r in add} - set(new_exams)):  # ② 생각지 않은 회차가 끼면 막음
        problems.append(f"{exam}: 이번에 넣기로 한 회차가 아님")
    add = [r for r in add if exam_of(r) in new_exams]
    for exam in new_exams:                                       # ③ 새 회차는 꼭 30행
        n = sum(1 for r in add if exam_of(r) == exam)
        if n != expect:
            problems.append(f"{exam}: 새 행 {n}개 ({expect}개여야 함)")
    stale = [r["source_ref"] for r in add
             if (r.get("source_meta") or {}).get("visual_check") not in ("verified", "fixed")]
    if stale:                                                    # ④ 17 은 stale 이어도 만들므로 여기서 막음
        problems.append(f"원본 대조 안 끝난 행: {stale}")
    return add, problems


# ------------------------------------------------------------------ 10단계: 업로드 폴더
def image_paths(r):
    """한 행이 가리키는 Storage 그림 경로 전부(중복 없이, 나온 순서대로)."""
    meta = r.get("source_meta") or {}
    cand = [r.get("item_image_path"), r.get("figure_path"), *(r.get("figure_paths") or []),
            *(meta.get("solution_figure_paths") or [])]
    out = []
    for p in cand:
        if p and p not in out:
            out.append(p)
    return out


def _local(storage_path, figures_dir):
    """'ebsi/h1/2026_03_hs1/q01.png' -> figures_dir/2026_03_hs1/q01.png"""
    return Path(figures_dir) / Path(*Path(storage_path).parts[2:])


def missing_uploads(rows, root):
    """업로드 폴더(root)에 없는 Storage 경로 목록."""
    return [p for r in rows for p in image_paths(r) if not (Path(root) / p).exists()]


def copy_uploads(rows, figures_dir, root):
    """그림을 root/<Storage 경로> 로 복사. (복사한 수, 원본이 없어 못 한 경로)"""
    copied, missing = 0, []
    for r in rows:
        for p in image_paths(r):
            src = _local(p, figures_dir)
            if not src.exists():
                missing.append(p)
                continue
            dst = Path(root) / p
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            copied += 1
    return copied, missing


# ------------------------------------------------------------------ 명령
def _show(title, items):
    print(f"[{title}]")
    for x in items or ["없음"]:
        print("  -", x)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("new"); s.add_argument("--grade", type=int, required=True, choices=[1, 2, 3])
    s = sub.add_parser("items"); s.add_argument("exam")
    s = sub.add_parser("ready"); s.add_argument("exam")
    s = sub.add_parser("split")
    s.add_argument("--old", type=Path, required=True); s.add_argument("--new", type=Path, required=True)
    s.add_argument("--exams", nargs="+", required=True); s.add_argument("--out", type=Path, required=True)
    s = sub.add_parser("upload")
    s.add_argument("--add", type=Path, required=True); s.add_argument("--out", type=Path, required=True)
    s.add_argument("--figures", type=Path, default=EBSI / "figures")
    a = ap.parse_args(argv)

    if a.cmd == "new":
        load = EBSI / "load" / f"ebsi_h{a.grade}.jsonl"
        loaded = {exam_of(r) for r in read_jsonl(load)} if load.exists() else set()
        new, problems = find_new_exams(EBSI / f"h{a.grade}", loaded)
        print(f"적재된 회차 {len(loaded)}개 ({load.name})")
        _show("새 회차", new)
        _show("확인할 것", problems)
        return 0
    if a.cmd in ("items", "ready"):
        if not EXAM.match(a.exam):
            print(f"회차 이름이 규칙과 다름: {a.exam}")
            return 1
        block, info = item_report(a.exam)
        _show(f"{a.exam} 막는 문제", block)
        _show(f"{a.exam} 참고", info)
        if a.cmd == "ready":
            print("통과: 17 을 돌려도 됩니다." if not block else "멈춤: 위 문제를 먼저 해결하세요.")
            return 1 if block else 0
        return 0
    if a.cmd == "split":
        add, problems = split_rows(read_jsonl(a.old), read_jsonl(a.new), a.exams)
        _show("문제", problems)
        if problems:
            print("멈춤: 새 회차 파일을 만들지 않았습니다.")
            return 1
        write_jsonl(a.out, add)
        print(f"통과: 기존 행 그대로, 새 행 {len(add)}개 -> {a.out}")
        return 0
    if a.cmd == "upload":
        rows = read_jsonl(a.add)
        copied, missing = copy_uploads(rows, a.figures, a.out)
        left = missing_uploads(rows, a.out)
        print(f"복사 {copied}장 -> {a.out}")
        _show("원본 그림이 없음", missing)
        _show("업로드 폴더에 없음", left)
        return 1 if (missing or left) else 0


if __name__ == "__main__":
    sys.exit(main())
