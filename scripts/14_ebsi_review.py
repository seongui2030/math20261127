r"""EBSi 해설 화면 대조 도구 (3단계 품질 검증)

원본 PDF 의 문항 해설 영역을 이미지로 잘라 현재 텍스트(data/ebsi/solutions)와 나란히 비교하고,
결과를 data/ebsi/review/ 에 기록한다. (data/ 는 GitHub 에 올리지 않음)

  solution_review.jsonl     : 문항별 대조 결과 {"exam","number","status":"verified"|"fixed","date","note"}
  solution_overrides.jsonl  : 사람이 고친 해설 {"exam","number","explanation_latex"}
                              -> 13_ebsi_solution.py 가 다시 돌아도 이 내용으로 덮어씀

사용 예 (PowerShell)
    python scripts\14_ebsi_review.py show 2020_03 1 2 3 --img-dir <폴더>     # 이미지 저장 + 현재 텍스트 출력
    python scripts\14_ebsi_review.py ok 2020_03 1 2 3                        # 원본과 같음 -> verified
    python scripts\14_ebsi_review.py fix 2020_03 5 --text-file 고친해설.txt --note "선분 기호"
    python scripts\14_ebsi_review.py status
그 다음 13_ebsi_solution.py 를 다시 돌리면 visual_check / explanation_source 가 반영된다.
"""
from __future__ import annotations
import argparse, datetime, importlib.util, json, sys
from pathlib import Path

import pdfplumber

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
EBSI = ROOT / "data" / "ebsi"
H1 = EBSI / "h1"


def grade_dir(exam: str) -> Path:
    """회차 이름 끝 _hsN 에서 학년 폴더(data/ebsi/hN)를 고른다."""
    return EBSI / ("h" + exam.rsplit("_hs", 1)[-1][:1])
SOL = ROOT / "data" / "ebsi" / "solutions"
REVIEW = ROOT / "data" / "ebsi" / "review"


def _load13():
    spec = importlib.util.spec_from_file_location("ebsi_solution", HERE / "13_ebsi_solution.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def exam_id(s: str) -> str:
    """'2025_10' -> '2025_10_hs1' (학년 생략 시 고1), '2025_10_hs2' 는 그대로"""
    import re
    return s if re.search(r"_hs\d$", s) else f"{s}_hs1"


def current(exam: str):
    f = SOL / f"{exam}.jsonl"
    return {json.loads(l)["number"]: json.loads(l) for l in open(f, encoding="utf-8")} if f.exists() else {}


def render(exam: str, numbers, img_dir: Path, dpi=150):
    """문항 해설이 놓인 (페이지, 단) 조각마다 글자 범위를 잘라 세로로 이어 붙인 PNG."""
    from PIL import Image
    m = _load13()
    img_dir.mkdir(parents=True, exist_ok=True)
    out = {}
    with pdfplumber.open(grade_dir(exam) / f"{exam}_solution.pdf") as pdf:
        sol, _ = m.split_solutions(pdf, drop_figure_labels=False, select=m.select_of(pdf, exam))   # 그림 범위까지 보이게
        lefts = m.column_lefts(m.find_starts(pdf))
        for n in numbers:
            segs = sol.get(n, {}).get("segs", {})
            pieces = []
            for (pi, col) in sorted(segs):
                cs = segs[(pi, col)]
                p = pdf.pages[pi]
                x0 = lefts[col] - 6
                x1 = (lefts[col + 1] - 6) if col + 1 < len(lefts) else p.width - 20
                top = max(0, min(c["top"] for c in cs) - 4)
                bot = min(p.height, max(c["bottom"] for c in cs) + 4)
                pieces.append(p.crop((x0, top, x1, bot)).to_image(resolution=dpi).original.convert("RGB"))
            if not pieces:
                continue
            w = max(i.width for i in pieces)
            h = sum(i.height for i in pieces) + 6 * (len(pieces) - 1)
            canvas = Image.new("RGB", (w, h), "white")
            y = 0
            for i in pieces:
                canvas.paste(i, (0, y))
                y += i.height + 6
            path = img_dir / f"{exam}_{n:02d}.png"
            canvas.save(path)
            out[n] = path
    return out


def sha(text: str) -> str:
    """화면 대조한 그 텍스트의 지문. 규칙이 바뀌어 텍스트가 달라지면 13번이 visual_check='stale' 로 되돌림."""
    import hashlib
    return hashlib.sha1(" ".join(text.split()).encode("utf-8")).hexdigest()[:12]


def append(fname: str, rows):
    REVIEW.mkdir(parents=True, exist_ok=True)
    with open(REVIEW / fname, "a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def latest(fname: str):
    f = REVIEW / fname
    out = {}
    if f.exists():
        for line in open(f, encoding="utf-8"):
            if line.strip():
                r = json.loads(line)
                out[(r["exam"], r["number"])] = r
    return out


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("show"); s.add_argument("exam"); s.add_argument("numbers", nargs="+", type=int)
    s.add_argument("--img-dir", type=Path, required=True)
    s.add_argument("--dpi", type=int, default=150)
    o = sub.add_parser("ok"); o.add_argument("exam"); o.add_argument("numbers", nargs="+", type=int)
    o.add_argument("--note", default="")
    x = sub.add_parser("fix"); x.add_argument("exam"); x.add_argument("number", type=int)
    x.add_argument("--text-file", type=Path, help="고친 해설 전체")
    x.add_argument("--replace", nargs=2, action="append", metavar=("OLD", "NEW"),
                   help="현재 해설에서 OLD(정확히 1번 나와야 함)를 NEW 로. 여러 번 줄 수 있음")
    x.add_argument("--note", default="")
    sub.add_parser("status")
    a = ap.parse_args()
    today = datetime.date.today().isoformat()

    if a.cmd == "show":
        exam = exam_id(a.exam)
        cur = current(exam)
        ov = latest("solution_overrides.jsonl")
        imgs = render(exam, a.numbers, a.img_dir, a.dpi)
        for n in a.numbers:
            text = ov.get((exam, n), {}).get("explanation_latex") or cur.get(n, {}).get("explanation_latex", "")
            print(f"=== {exam} {n}번  이미지: {imgs.get(n)}")
            print(text)
            print()
    elif a.cmd == "ok":
        exam = exam_id(a.exam)
        ov = latest("solution_overrides.jsonl")
        cur = current(exam)
        rows = []
        for n in a.numbers:
            text = ov.get((exam, n), {}).get("explanation_latex") or cur[n]["explanation_latex"]
            rows.append({"exam": exam, "number": n, "date": today, "note": a.note,
                         "status": "fixed" if (exam, n) in ov else "verified", "text_sha": sha(text)})
        append("solution_review.jsonl", rows)
        print(f"{exam} {a.numbers} 기록")
    elif a.cmd == "fix":
        exam = exam_id(a.exam)
        if a.text_file:
            text = a.text_file.read_text(encoding="utf-8").strip()
        elif a.replace:
            ov = latest("solution_overrides.jsonl")
            text = ov.get((exam, a.number), {}).get("explanation_latex") or current(exam)[a.number]["explanation_latex"]
            for old, new in a.replace:
                k = text.count(old)
                if k != 1:
                    sys.exit(f"'{old}' 가 {k}번 나옴 (정확히 1번이어야 함) — 기록하지 않음")
                text = text.replace(old, new)
            text = " ".join(text.split())
        else:
            sys.exit("--text-file 또는 --replace 가 필요")
        append("solution_overrides.jsonl", [{"exam": exam, "number": a.number, "explanation_latex": text}])
        append("solution_review.jsonl", [{"exam": exam, "number": a.number, "status": "fixed", "date": today,
                                          "note": a.note, "text_sha": sha(text)}])
        print(f"{exam} {a.number}번 수정 기록")
    elif a.cmd == "status":
        rv = latest("solution_review.jsonl")
        exams = sorted(p.name.replace("_solution.pdf", "") for d in ("h1", "h2", "h3")
                       for p in (EBSI / d).glob("*_solution.pdf")
                       if (SOL / (p.name.replace("_solution.pdf", "") + ".jsonl")).exists())
        done = 0
        for e in exams:
            k = sum((e, n) in rv for n in range(1, 31))
            fx = sum(rv.get((e, n), {}).get("status") == "fixed" for n in range(1, 31))
            done += k
            print(f"{e}: {k}/30 (수정 {fx})")
        print(f"전체 {done}/{len(exams) * 30}")


if __name__ == "__main__":
    sys.exit(main())
