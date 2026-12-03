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


def assign_chars(pdf: Path, drop_figure_labels: bool = False):
    """문항 번호 -> {'number', 'chars'(글자 dict 목록), 'pages', 'regions'}  (2단계 수식 복원이 이 글자들의 좌표를 씁니다)
    regions: [(쪽, 단, 단x0, 단x1, y0, y1)] — 단 안에서 이 문항이 차지하는 세로 구간(다음 문항 시작 직전까지).
    drop_figure_labels=True 이면 그림(삽입 이미지) 위의 라벨 글자를 chars 에서 빼고 'figure_labels' 에 둔다."""
    qs = _assign(pdf)
    if drop_figure_labels:
        figs = find_figures(pdf, qs)
        drop = set().union(*(f["label_keys"] for f in figs.values())) if figs else set()
        for n, q in qs.items():
            q["figure_labels"] = [c for c in q["chars"] if char_key(c) in drop]
            q["chars"] = [c for c in q["chars"] if char_key(c) not in drop]
    return qs


def page_number_idx(w: float, h: float, chars) -> set[int]:
    """쪽 번호 글자의 번호들: 아래쪽 12% 안, 가운데 근처, 같은 높이(±3pt)에 숫자만 있는 줄.
    (A4 판(높이 840pt)은 쪽 번호 '1 12' 가 본문 아래 경계(0.915h) 안에 들어와 문항 끝에 붙었음: 2025_03_hs2)"""
    out = set()
    for i, c in enumerate(chars):
        t = c["text"].strip()
        if not (t.isdigit() and c["top"] > h * 0.88 and abs((c["x0"] + c["x1"]) / 2 - w / 2) < w * 0.12):
            continue
        cy = (c["top"] + c["bottom"]) / 2
        if all(d["text"].strip().isdigit() for d in chars if d["text"].strip() and abs((d["top"] + d["bottom"]) / 2 - cy) < 3):
            out.add(i)
    return out


def _assign(pdf: Path):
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
    # 단 경계: 보통 쪽 절반(w/2). 단, 오른쪽 단 문항 번호가 w/2 보다 왼쪽에서 시작하는 판(A4 2025_03_hs2: 폭 593pt,
    # 번호 x=291)은 오른쪽 단 번호 x - 3pt 를 경계로 쓴다. (h1 은 오른쪽 번호가 x≈440 > 420 이라 영향 없음)
    rnum = [t[0] for (w0, _h, _c), ws in zip(pages, pw) for t in ws if NUM.match(t[4]) and t[0] > w0 * 0.4]
    W0 = pages[0][0] if pages else 0
    mid_override = (min(rnum) - 3) if rnum and min(rnum) < W0 / 2 else None

    qs: dict[int, dict] = {}
    last = 0
    cur = None
    for pno, (w, h, chars) in enumerate(pages, 1):
        mid = mid_override if mid_override is not None else w / 2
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
                    starts.append(((top + bot) / 2, last, top))
                    number_chars.update(idxs)
                    qs.setdefault(last, {"number": last, "chars": [], "pages": set(), "regions": []})
            starts.sort()
            # 문항별 세로 구간 (그림·이미지 조각용). 앞 단에서 이어진 문항은 단 위쪽부터 첫 시작점 전까지.
            cx0, cx1 = (0.0, mid) if col == 0 else (mid, w)
            ys = [body_top] + [s[2] - 6 for s in starts] + [body_bot]
            for k, o in enumerate([cur] + [s[1] for s in starts]):
                if o is not None and ys[k + 1] - ys[k] > 5:
                    qs[o]["regions"].append((pno, col, cx0, cx1, ys[k], ys[k + 1]))
            starts = [(sy, n) for sy, n, _ in starts]
            # 2) 글자 하나하나를 위치로 배정 (글자 세로 중심이 시작점 중심보다 아래면 그 문항, 분수 오차 6pt 허용)
            pn_idx = page_number_idx(w, h, chars)
            for i, c in enumerate(chars):
                if i in number_chars or i in pn_idx or not in_col(c["x0"]):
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


def char_key(c):
    return (c["page_number"], round(c["x0"], 2), round(c["top"], 2), c["text"])


LABEL_MARGIN = 12     # 그림 상자 밖으로 이만큼(pt)까지 글자 중심이 있으면 라벨 후보
IGNORE_BOX = ("단답형", "확인 사항", "확인사항")


def _clusters(objs, gap=4.0):
    boxes = [[o["x0"], o["top"], o["x1"], o["bottom"], [o]] for o in objs]
    merged = True
    while merged:
        merged = False
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                a, b = boxes[i], boxes[j]
                if a[0] - gap <= b[2] and b[0] - gap <= a[2] and a[1] - gap <= b[3] and b[1] - gap <= a[3]:
                    boxes[i] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]), a[4] + b[4]]
                    del boxes[j]
                    merged = True
                    break
            if merged:
                break
    return boxes


LABEL_FAR = 60        # 라벨 덩어리가 그림 옆으로 삐져나와도 되는 한도(pt)


def _units(cs):
    """붙어 있는 글자 덩어리(지수·분수 포함). 가로 간격 2.5pt 이하이고 세로로 겹치면 같은 덩어리."""
    parent = list(range(len(cs)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i, a in enumerate(cs):
        for j in range(i + 1, len(cs)):
            b = cs[j]
            hgap = max(a["x0"], b["x0"]) - min(a["x1"], b["x1"])
            vov = min(a["bottom"], b["bottom"]) - max(a["top"], b["top"])
            if hgap <= 2.5 and vov >= -1.5:
                parent[find(i)] = find(j)
    groups = {}
    for i, c in enumerate(cs):
        groups.setdefault(find(i), []).append(c)
    return list(groups.values())


def _figure_labels(cs, bx0, bt, bx1, bb):
    """그림 상자 (bx0,bt,bx1,bb) 의 라벨 글자. 덩어리 단위로 통째 판정(일부만 빠져 수식이 깨지지 않게).
    라벨 = 덩어리 글자 중 하나라도 상자 +8pt 안 + 덩어리와 같은 높이의 글자(줄)에 한글이 없고
           줄 전체가 상자 옆 60pt·위아래 8pt 안."""
    E, F = LABEL_MARGIN, LABEL_FAR
    near = lambda c: (bx0 - E <= (c["x0"] + c["x1"]) / 2 <= bx1 + E and bt - E <= (c["top"] + c["bottom"]) / 2 <= bb + E)
    # 세로는 글자 상자가 겹치는지로 판정(지수처럼 위로 올라간 글자 때문에 줄 전체가 탈락하지 않게)
    zone = lambda c: (bx0 - F <= c["x0"] and c["x1"] <= bx1 + F and c["bottom"] >= bt - E and c["top"] <= bb + E)
    labs = []
    for u in _units(cs):
        if not any(near(c) for c in u):
            continue
        ut, ub = min(c["top"] for c in u), max(c["bottom"] for c in u)
        line = [d for d in cs if ut <= (d["top"] + d["bottom"]) / 2 <= ub]
        if any(d["text"] in "①②③④⑤" for d in line):
            continue          # 보기 줄은 절대 라벨이 아님
        if re.search(r"\[[^\]]{0,4}점\s*\]", "".join(d["text"] for d in sorted(line, key=lambda d: d["x0"]))):
            continue          # 배점 표시 '[4점]' 줄도 라벨이 아님
        if any("가" <= d["text"] <= "힣" for d in line):
            # 한글 줄: 줄 전체가 상자 +8pt 안일 때만(말풍선 등은 뒤에서 labels_kept 로 되살림)
            if all(near(d) for d in line):
                labs += u
            continue
        # 한글 없는 줄: 덩어리에서 가로 15pt 이내로 이어지는 글자들(구절)만 본다
        run = list(u)
        rest = [d for d in line if d not in u]
        grown = True
        while grown:
            grown = False
            lo, hi = min(c["x0"] for c in run), max(c["x1"] for c in run)
            for d in rest:
                if d["x0"] - hi <= 15 and lo - d["x1"] <= 15:
                    run.append(d)
                    rest.remove(d)
                    grown = True
                    break
        if all(zone(d) for d in run):
            labs += u
    return labs


def find_figures(pdf: Path, qs: dict):
    """문항별 그림과 상자.
    - 그림(figure) = 문항 구간 안의 삽입 이미지(12pt 이상). 곁에 붙은 선·곡선도 같은 그림으로 묶음.
      (선·곡선만으로 그린 것은 조사 결과 모두 조건 상자·<보기>·표·조립제법·빈칸 상자였음 -> 'box')
    - 라벨 = 그림 상자 +8pt 안에 중심이 있는 글자 중, 같은 줄 글자가 모두 그 범위 안인 것(본문 줄은 제외).
      그림 안 글자에 한글이 5자 이상이면 말풍선·표처럼 내용 글이므로 라벨로 빼지 않음(labels_kept).
    반환: {번호: {'figures': [...], 'boxes': [...], 'label_keys': set(char_key)}}"""
    import pdfplumber
    out = {}
    with pdfplumber.open(str(pdf)) as doc:
        for n, q in qs.items():
            res = out.setdefault(n, {"figures": [], "boxes": [], "label_keys": set()})
            for (pno, col, cx0, cx1, y0, y1) in q.get("regions", []):
                page = doc.pages[pno - 1]
                inside = lambda o: (o["x0"] >= cx0 - 1 and o["x1"] <= cx1 + 1 and o["top"] >= y0 and o["bottom"] <= y1)
                objs = [dict(o, kind="image") for o in page.images
                        if inside(o) and o["x1"] - o["x0"] > 12 and o["bottom"] - o["top"] > 12]
                for t in ("curves", "lines", "rects"):
                    for o in getattr(page, t):
                        if not inside(o):
                            continue
                        if t == "lines" and abs(o["x1"] - o["x0"]) < 1.2 and o["bottom"] - o["top"] > 300:
                            continue          # 단 구분선
                        objs.append(dict(o, kind=t))
                cs = [c for c in page.chars if c["text"].strip() and cx0 <= c["x0"] < cx1
                      and y0 <= c["top"] and c["bottom"] <= y1]
                cls = _clusters(objs)
                # 나란히 놓인 이미지(카드 여러 장 등)는 하나의 그림으로: 이미지 묶음끼리 16pt 안이면 합침
                img_cl = [c for c in cls if any(o["kind"] == "image" for o in c[4])]
                other = [c for c in cls if c not in img_cl]
                if len(img_cl) > 1:
                    img_cl = _clusters([{"x0": c[0], "top": c[1], "x1": c[2], "bottom": c[3], "kind": "group", "m": c[4]}
                                        for c in img_cl], gap=16)
                    img_cl = [[c[0], c[1], c[2], c[3], [o for g in c[4] for o in g["m"]]] for c in img_cl]
                for cl in img_cl + other:
                    bx0, bt, bx1, bb, members = cl
                    inner = "".join(c["text"] for c in cs if bx0 <= c["x0"] and c["x1"] <= bx1 and bt <= c["top"] and c["bottom"] <= bb)
                    if any(k in inner.replace(" ", "") or k in inner for k in IGNORE_BOX):
                        continue
                    bbox = [round(v, 2) for v in (bx0, bt, bx1, bb)]
                    if not any(o["kind"] == "image" for o in members):
                        if bx1 - bx0 > 2 and bb - bt > 2:
                            res["boxes"].append({"page": pno, "bbox": bbox})
                        continue
                    labs = _figure_labels(cs, bx0, bt, bx1, bb)
                    hangul = sum("가" <= c["text"] <= "힣" for c in labs)
                    kept = hangul >= 5
                    fig = {"page": pno, "bbox": bbox, "labels_kept": kept,
                           "labels": "".join(c["text"] for c in sorted(labs, key=lambda c: (round(c["top"] / 4), c["x0"]))),
                           "label_bbox": ([round(min(c["x0"] for c in labs), 2), round(min(c["top"] for c in labs), 2),
                                           round(max(c["x1"] for c in labs), 2), round(max(c["bottom"] for c in labs), 2)]
                                          if labs else None)}
                    res["figures"].append(fig)
                    if not kept:
                        res["label_keys"].update(char_key(c) for c in labs)
    return out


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


def grade_of(exam: str) -> int:
    """회차 이름 끝 _hsN 의 N (없으면 1)"""
    m = re.search(r"_hs(\d)", exam or "")
    return int(m.group(1)) if m else 1


def problem_pdfs(folder: Path) -> list[Path]:
    """폴더 안 문제지 PDF. 11월 수능형은 '<회차>_problem_odd.pdf'(홀수형)를 쓰고 짝수형은 쓰지 않음(대조용)."""
    out = {exam_name(p): p for p in folder.glob("*_problem_odd.pdf")}
    out.update({exam_name(p): p for p in folder.glob("*_problem.pdf")})   # 일반 문제지가 있으면 그것을 우선
    return [out[k] for k in sorted(out)]


def exam_name(pdf: Path) -> str:
    """'2021_11_hs3_problem_odd.pdf' -> '2021_11_hs3'"""
    return re.sub(r"_problem(_odd|_even)?\.pdf$", "", pdf.name)


def is_mc(exam: str, number: int) -> bool:
    """객관식 번호. 고1·고2: 1~21. 고3(공통 22 + 선택 8): 1~15, 23~28 (16~22, 29~30 은 단답형)"""
    if grade_of(exam) == 3:
        return number <= 15 or 23 <= number <= 28
    return number <= 21


def validate(items, exam: str = ""):
    probs = []
    nums = [q["number"] for q in items]
    if nums != list(range(1, 31)):
        missing = sorted(set(range(1, 31)) - set(nums))
        probs.append(f"문항 번호 이상(발견 {len(nums)}개, 빠진 번호 {missing})")
    for q in items:
        if is_mc(exam, q["number"]):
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
    pdfs = [a.pdf] if a.pdf else problem_pdfs(a.dir) if a.dir else []
    if not pdfs:
        sys.exit("처리할 PDF 가 없어요 (--pdf 또는 --dir)")
    a.out.mkdir(parents=True, exist_ok=True)
    codes = Counter()
    for pdf in pdfs:
        exam = exam_name(pdf)
        items = chunk(pdf)
        probs = validate(items, exam)
        for q in items:
            codes.update(q["pua_codes"])
        with open(a.out / f"{exam}.jsonl", "w", encoding="utf-8") as f:
            for q in items:
                f.write(json.dumps({"exam": exam, **q}, ensure_ascii=False) + "\n")
        print(f"{exam}: 문항 {len(items)}개 " + ("OK" if not probs else "문제 -> " + "; ".join(probs[:3])))
    print(f"\n수식 전용 코드 종류(전체): {len(codes)}개")


if __name__ == "__main__":
    main()
