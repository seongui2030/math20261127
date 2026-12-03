r"""EBSi 문제지 PDF -> 문항별 이미지 조각 (4단계, 무료·API 불필요).

만드는 것 (data/ 는 GitHub 에 올리지 않음)
  data/ebsi/figures/<시험>/q07.png         문항 전체(번호·본문·그림·보기) 조각. 단·쪽을 넘으면 세로로 이어 붙임
  data/ebsi/figures/<시험>/q07_fig1.png    그림(삽입 이미지 + 라벨) 조각
  data/ebsi/figures/<시험>.jsonl           문항별 메타: 이미지 경로, 쪽·좌표, 그림 목록, 상자(조건·표 등) 목록

그림 판정과 라벨은 10_ebsi_chunk.find_figures 와 같은 규칙을 씁니다(2단계 본문에서 라벨을 뺀 것과 일치).
  - 그림 = 문항 구간 안의 삽입 이미지. 선·곡선만으로 그린 것(조건 상자·<보기>·표·조립제법·빈칸)은 'boxes'.
  - 문항 전체 조각은 표·조립제법처럼 글로 옮기기 어려운 내용을 화면에 보여 줄 때 씁니다.

사용 예 (PowerShell)
    python scripts\15_ebsi_figures.py --dir data\ebsi\h1
    python scripts\15_ebsi_figures.py --pdf data\ebsi\h1\2025_10_hs1_problem.pdf --dpi 200
"""
from __future__ import annotations
import argparse, importlib.util, json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PAD = 4.0         # 조각 둘레 여백(pt)
GAP_PX = 14       # 이어 붙일 때 조각 사이 여백(px)


def _load_chunker():
    spec = importlib.util.spec_from_file_location("ebsi_chunk", HERE / "10_ebsi_chunk.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _lines(chars):
    """세로 중심 3pt 안의 글자끼리 한 줄"""
    rows = []
    for c in sorted(chars, key=lambda c: (c["top"] + c["bottom"]) / 2):
        cy = (c["top"] + c["bottom"]) / 2
        if rows and abs(rows[-1][0] - cy) < 3:
            rows[-1][1].append(c)
        else:
            rows.append([cy, [c]])
    return [r[1] for r in rows]


def is_page_number(page, c) -> bool:
    """쪽 번호: 아래쪽 12% 안, 가운데 근처의 큰(12pt 이상) 숫자. (A4 판은 쪽 번호 상자가 본문 아래 경계 안에 들어와
    조각이 쪽 바닥까지 길어졌음: 2025_03_hs2)"""
    if not (c["text"].strip().isdigit() and c["top"] > page.height * 0.88
            and abs((c["x0"] + c["x1"]) / 2 - page.width / 2) < page.width * 0.12):
        return False
    # 같은 높이(±3pt)에 숫자 말고 다른 글자가 있으면 본문 줄('④ 12' 등)이므로 쪽 번호가 아님
    cy = (c["top"] + c["bottom"]) / 2
    return all(d["text"].strip().isdigit() for d in page.chars
               if d["text"].strip() and abs((d["top"] + d["bottom"]) / 2 - cy) < 3)


def segment_bbox(page, reg, figs, boxes, item_chars=()):
    """문항 구간(reg) 안의 실제 내용 범위. '단답형' 머리, '※ 확인 사항' 상자(및 그 아래), 쪽 번호는 뺀다.
    item_chars: 이 문항에 배정된 글자(1단계). 구간 위쪽으로 삐져나온 Σ 위 한계·분자 등도 조각에 넣기 위해 함께 본다."""
    pno, col, cx0, cx1, y0, y1 = reg
    cs = [c for c in page.chars if c["text"].strip() and cx0 <= c["x0"] < cx1 and y0 <= c["top"] and c["bottom"] <= y1
          and not is_page_number(page, c)]
    keys = {(round(c["x0"], 2), round(c["top"], 2)) for c in cs}
    cs += [c for c in item_chars if c.get("page_number") == pno and cx0 <= c["x0"] < cx1
           and y0 - 24 <= c["top"] < y0 and (round(c["x0"], 2), round(c["top"], 2)) not in keys]
    keep, cut = [], None
    for ln in _lines(cs):
        txt = "".join(c["text"] for c in sorted(ln, key=lambda c: c["x0"])).replace(" ", "")
        if "단답형" in txt:
            continue
        if "확인사항" in txt:
            cut = min(c["top"] for c in ln) - 2
            continue
        keep += ln
    if cut is not None:
        keep = [c for c in keep if c["bottom"] <= cut]
    rects = [(c["x0"], c["top"], c["x1"], c["bottom"]) for c in keep]
    for f in figs:
        if f["page"] == pno and cx0 - 1 <= f["bbox"][0] and f["bbox"][2] <= cx1 + 1 and y0 <= f["bbox"][1] <= y1:
            rects.append(tuple(f["bbox"]))
            if f.get("label_bbox"):
                rects.append(tuple(f["label_bbox"]))
    for b in boxes:
        bx = b["bbox"]
        if b["page"] == pno and cx0 - 1 <= bx[0] and bx[2] <= cx1 + 1 and y0 <= bx[1] <= y1 and (cut is None or bx[3] <= cut):
            rects.append(tuple(bx))
    if not rects:
        return None
    x0 = max(cx0, min(r[0] for r in rects) - PAD)
    x1 = min(cx1, max(r[2] for r in rects) + PAD)
    t = max(0.0, min(r[1] for r in rects) - PAD)
    b = min(float(page.height), max(r[3] for r in rects) + PAD)
    return [round(x0, 2), round(t, 2), round(x1, 2), round(b, 2)]


def crop(img, bbox, scale):
    x0, t, x1, b = bbox
    return img.crop((int(x0 * scale), int(t * scale), int(x1 * scale + 0.999), int(b * scale + 0.999)))


def stack(ims):
    from PIL import Image
    w = max(i.width for i in ims)
    h = sum(i.height for i in ims) + GAP_PX * (len(ims) - 1)
    out = Image.new("RGB", (w, h), "white")
    y = 0
    for i in ims:
        out.paste(i, (0, y))
        y += i.height + GAP_PX
    return out


def process_pdf(pdf: Path, out_root: Path, dpi: int):
    import pdfplumber
    ck = _load_chunker()
    exam = ck.exam_name(pdf)
    qs = ck.assign_chars(pdf)                 # 라벨 포함 원래 글자 (조각 범위 계산용)
    figs = ck.find_figures(pdf, qs)
    odir = out_root / exam
    odir.mkdir(parents=True, exist_ok=True)
    scale = dpi / 72.0
    rows = []
    with pdfplumber.open(str(pdf)) as doc:
        cache = {}

        def page_img(pno):
            if pno not in cache:
                cache.clear()                     # 쪽 이미지 하나만 메모리에
                cache[pno] = doc.pages[pno - 1].to_image(resolution=dpi).original.convert("RGB")
            return cache[pno]

        for n in sorted(qs):
            fr = figs.get(n, {"figures": [], "boxes": []})
            segs, ims = [], []
            for reg in qs[n]["regions"]:
                page = doc.pages[reg[0] - 1]
                bb = segment_bbox(page, reg, fr["figures"], fr["boxes"], qs[n]["chars"])
                if bb is None or bb[3] - bb[1] < 6:
                    continue
                segs.append({"page": reg[0], "bbox": bb})
                ims.append(crop(page_img(reg[0]), bb, scale))
            item_path = odir / f"q{n:02d}.png"
            if ims:
                stack(ims).save(item_path, optimize=True)
            fig_rows = []
            for k, f in enumerate(fr["figures"], 1):
                bx = list(f["bbox"])
                if f.get("label_bbox"):
                    lb = f["label_bbox"]
                    bx = [min(bx[0], lb[0]), min(bx[1], lb[1]), max(bx[2], lb[2]), max(bx[3], lb[3])]
                page = doc.pages[f["page"] - 1]
                cb = [round(max(0.0, bx[0] - PAD), 2), round(max(0.0, bx[1] - PAD), 2),
                      round(min(float(page.width), bx[2] + PAD), 2), round(min(float(page.height), bx[3] + PAD), 2)]
                fp = odir / f"q{n:02d}_fig{k}.png"
                crop(page_img(f["page"]), cb, scale).save(fp, optimize=True)
                fig_rows.append({"path": fp.relative_to(out_root).as_posix(), "page": f["page"], "bbox": f["bbox"],
                                 "crop_bbox": cb, "labels_kept_in_text": f["labels_kept"]})
            rows.append({"exam": exam, "number": n,
                         "item_image": item_path.relative_to(out_root).as_posix() if ims else None,
                         "item_segments": segs, "dpi": dpi,
                         "has_figure": bool(fig_rows), "figures": fig_rows,
                         "boxes": [{"page": b["page"], "bbox": b["bbox"]} for b in fr["boxes"]]})
    with open(out_root / f"{exam}.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", type=Path)
    ap.add_argument("--dir", type=Path, help="폴더 안의 *_problem.pdf 전부")
    ap.add_argument("--out", type=Path, default=Path("data/ebsi/figures"))
    ap.add_argument("--dpi", type=int, default=200)
    a = ap.parse_args()
    pdfs = [a.pdf] if a.pdf else _load_chunker().problem_pdfs(a.dir) if a.dir else []
    if not pdfs:
        sys.exit("처리할 PDF 가 없어요 (--pdf 또는 --dir)")
    a.out.mkdir(parents=True, exist_ok=True)
    tot = nfig = nitem_fig = nbox = missing = 0
    for pdf in pdfs:
        rows = process_pdf(pdf, a.out, a.dpi)
        f = sum(len(r["figures"]) for r in rows)
        fi = sum(r["has_figure"] for r in rows)
        miss = [r["number"] for r in rows if not r["item_image"]]
        tot += len(rows); nfig += f; nitem_fig += fi; missing += len(miss)
        nbox += sum(bool(r["boxes"]) for r in rows)
        print(f"{rows[0]['exam'] if rows else pdf.stem}: 문항 {len(rows)}, 그림 있는 문항 {fi} (그림 {f}개)"
              + (f", 조각 없음 {miss}" if miss else ""))
    print(f"\n전체 {tot}문항: 그림 있는 문항 {nitem_fig} (그림 {nfig}개), 상자(조건·표 등) 있는 문항 {nbox}, 조각 없음 {missing}")


if __name__ == "__main__":
    main()
