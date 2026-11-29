r"""EBSi 문제지 PDF -> 문항번호 기준 청킹 (무료, API 불필요, poppler 불필요).

문제지는 2단 편집입니다. 각 쪽의 왼쪽 단 -> 오른쪽 단 순서로 보면서
"번호." 로 시작하는 글자(단의 맨 왼쪽 위치)를 만나면 새 문항으로 자릅니다.
글자는 '글자 하나하나'의 위치로 문항에 배정합니다(분수의 분자·분모가 줄 위로 튀어나와도 같은 문항).
수식은 한글 수식 글꼴의 전용 코드(U+E000~U+F8FF)로 들어 있어, 이 단계에서는 코드를 그대로 보존합니다.

사용 예 (PowerShell)
    pip install pdfplumber
    python scripts\10_ebsi_chunk.py --pdf data\ebsi\h1\2022_09_hs1_problem.pdf
    python scripts\10_ebsi_chunk.py --dir data\ebsi\h1 --out data\ebsi\chunks
"""
from __future__ import annotations
import argparse, json, re, sys
from collections import Counter
from pathlib import Path

NUM = re.compile(r"^(\d{1,2})\.$")
PUA = re.compile(r"[-]")


def page_chars(pdf: Path):
    """쪽마다 (폭, 높이, [글자...]) . 글자는 pdfplumber 의 dict (text, x0, x1, top, bottom, ...)"""
    import pdfplumber
    with pdfplumber.open(str(pdf)) as doc:
        for page in doc.pages:
            yield float(page.width), float(page.height), [c for c in page.chars]


def words_of(chars):
    """글자 목록 -> [(x0, top, x1, bottom, 글자, 글자번호목록)]. '번호.' 는 뒤 글자와 붙어 있어도 따로 뗀다."""
    words, cur = [], []

    def flush():
        nonlocal cur
        if cur:
            cs = [c for _, c in cur]
            words.append((min(c["x0"] for c in cs), min(c["top"] for c in cs), max(c["x1"] for c in cs),
                          max(c["bottom"] for c in cs), "".join(c["text"] for c in cs), [i for i, _ in cur]))
            cur = []

    for i, c in enumerate(chars):
        t = c["text"]
        if not t.strip():
            flush()
            continue
        if cur and (c["x0"] - cur[-1][1]["x1"] > 1.5 or c["x0"] < cur[-1][1]["x0"] - 2):
            flush()
        if t == "." and cur and len(cur) <= 2 and all(x["text"].isdigit() for _, x in cur):
            cur.append((i, c))
            flush()
            continue
        cur.append((i, c))
    flush()
    return words


def join_chars(chars):
    """글자들을 읽는 순서대로 이어 붙임. 간격이 벌어지거나 줄이 바뀌면 공백 하나."""
    out, prev = [], None
    for c in chars:
        t = c["text"]
        if not t.strip():
            if out and out[-1] != " ":
                out.append(" ")
            prev = None
            continue
        if prev is not None and (c["x0"] - prev["x1"] > 1.5 or c["x0"] < prev["x0"] - 2):
            if out and out[-1] != " ":
                out.append(" ")
        out.append(t)
        prev = c
    return "".join(out).strip()


def assign_chars(pdf: Path):
    """문항 번호 -> {'number', 'chars'(글자 dict 목록), 'pages'}  (2단계 수식 복원이 이 글자들의 좌표를 씁니다)"""
    pages = list(page_chars(pdf))
    pw = []     # 쪽별 낱말
    tops = []
    for pno, (w, h, chars) in enumerate(pages, 1):
        ws = words_of(chars)
        pw.append(ws)
        if pno >= 2:
            ys = [t[1] for t in ws if NUM.match(t[4])]
            if ys:
                tops.append(min(ys))
    body_top_default = (min(tops) - 8) if tops else 130.0

    qs: dict[int, dict] = {}
    last = 0
    cur = None
    for pno, (w, h, chars) in enumerate(pages, 1):
        mid = w / 2
        ws = pw[pno - 1]
        if pno == 1:
            ys1 = [t[1] for t in ws if NUM.match(t[4])]
            body_top = (min(ys1) - 8) if ys1 else 0.0
        else:
            body_top = body_top_default
        body_bot = h * 0.915
        for col in (0, 1):
            in_col = lambda x0: (x0 < mid) == (col == 0)
            cand = [t[0] for t in ws if in_col(t[0]) and NUM.match(t[4])]
            left_x = min(cand) if cand else None
            # 1) 이 단의 문항 시작점 (번호가 1씩 커지는 것만)
            starts, number_chars = [], set()
            for x0, top, x1, bot, txt, idxs in sorted((t for t in ws if in_col(t[0]) and body_top <= t[1] and t[3] <= body_bot), key=lambda t: t[1]):
                m = NUM.match(txt)
                if m and left_x is not None and abs(x0 - left_x) < 4 and int(m.group(1)) == last + 1:
                    last = int(m.group(1))
                    starts.append(((top + bot) / 2, last))
                    number_chars.update(idxs)
                    qs.setdefault(last, {"number": last, "chars": [], "pages": set()})
            starts.sort()
            # 2) 글자 하나하나를 위치로 배정 (글자 세로 중심이 시작점 중심보다 아래면 그 문항, 분수 오차 6pt 허용)
            for i, c in enumerate(chars):
                if i in number_chars or not in_col(c["x0"]):
                    continue
                if c["top"] < body_top or c["bottom"] > body_bot:
                    continue
                cy = (c["top"] + c["bottom"]) / 2
                owner = cur
                # 수식 글자는 분수 분자가 문항 번호보다 위로 올라올 수 있어 허용 오차를 크게 둔다
                is_eq = (c.get("fontname", "").split("+")[-1].startswith(("HyhwpEQ", "HancomEQN")))
                tol = 18 if is_eq else 6
                for sy, n in starts:
                    if sy <= cy + tol:
                        owner = n
                if owner is None:
                    continue
                qs[owner]["chars"].append(c)
                qs[owner]["pages"].add(pno)
            if starts:
                cur = starts[-1][1]

    return qs


def chunk(pdf: Path):
    qs = assign_chars(pdf)
    out = []
    for n in sorted(qs):
        q = qs[n]
        text = join_chars(q["chars"])
        if n == max(qs):
            for stop in ("※ 확인 사항", "* 확인 사항", "확인 사항", "◦"):   # 마지막 문항 뒤의 안내문 제거
                if stop in text:
                    text = text.split(stop)[0].strip()
        out.append({"number": n, "raw_text": text, "pages": sorted(q["pages"]),
                    "pua_codes": sorted({f"{ord(c):04X}" for c in PUA.findall(text)})})
    return out


def validate(items):
    probs = []
    nums = [q["number"] for q in items]
    if nums != list(range(1, 31)):
        missing = sorted(set(range(1, 31)) - set(nums))
        probs.append(f"문항 번호 이상(발견 {len(nums)}개, 빠진 번호 {missing})")
    for q in items:
        if q["number"] <= 21:
            n = len(re.findall(r"[①②③④⑤]", q["raw_text"]))
            if n != 5:
                probs.append(f"{q['number']}번 객관식 보기 기호 {n}개")
    return probs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", type=Path)
    ap.add_argument("--dir", type=Path, help="폴더 안의 *_problem.pdf 전부")
    ap.add_argument("--out", type=Path, default=Path("data/ebsi/chunks"))
    a = ap.parse_args()
    pdfs = [a.pdf] if a.pdf else sorted(a.dir.glob("*_problem.pdf")) if a.dir else []
    if not pdfs:
        sys.exit("처리할 PDF 가 없어요 (--pdf 또는 --dir)")
    a.out.mkdir(parents=True, exist_ok=True)
    codes = Counter()
    for pdf in pdfs:
        exam = pdf.name.replace("_problem.pdf", "")
        items = chunk(pdf)
        probs = validate(items)
        for q in items:
            codes.update(q["pua_codes"])
        with open(a.out / f"{exam}.jsonl", "w", encoding="utf-8") as f:
            for q in items:
                f.write(json.dumps({"exam": exam, **q}, ensure_ascii=False) + "\n")
        print(f"{exam}: 문항 {len(items)}개 " + ("OK" if not probs else "문제 -> " + "; ".join(probs[:3])))
    print(f"\n수식 전용 코드 종류(전체): {len(codes)}개")


if __name__ == "__main__":
    main()
