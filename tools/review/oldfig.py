r"""옛 판 해설 PDF(그림이 벡터라 18번이 못 찾음)에서 해설 그림을 손으로 잘라 붙이는 도구.

1) 격자 보기:  python tools/review/oldfig.py grid <pdf> <쪽(0부터)> <단 0|1> <출력.png>
   쪽을 배율 2 로 그려 왼쪽(0)/오른쪽(1) 단만 남기고 100px 격자·좌표를 그린다 (좌표는 단 이미지 기준).
2) 자르기:    python tools/review/oldfig.py crop <pdf> <쪽> <단> <x0> <y0> <x1> <y1> <exam> <번호> <k>
   단 이미지 좌표(배율 2) 그대로 잘라 data/ebsi/figures/<exam>/sNN_figK.png 로 저장(배율 3 으로 다시 그려 선명하게),
   data/ebsi/figures/<exam>_solution.jsonl 에 {"exam","number","figures":[...]} 를 추가·갱신한다.
"""
import json
import sys
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
S = 2


def column(pdf, page, col, scale):
    img = pdfium.PdfDocument(str(pdf))[page].render(scale=scale).to_pil().convert("RGB")
    w, h = img.size
    return img.crop((0, 0, w // 2, h)) if col == 0 else img.crop((w // 2, 0, w, h))


def grid(pdf, page, col, out):
    img = column(pdf, page, col, S)
    d = ImageDraw.Draw(img)
    for x in range(0, img.width, 100):
        d.line([(x, 0), (x, img.height)], fill=(255, 150, 150), width=1)
        d.text((x + 2, 2), str(x), fill=(255, 0, 0))
    for y in range(0, img.height, 100):
        d.line([(0, y), (img.width, y)], fill=(150, 150, 255), width=1)
        d.text((2, y + 2), str(y), fill=(0, 0, 255))
    img.save(out)
    print(out, img.size)


def crop(pdf, page, col, x0, y0, x1, y1, exam, n, k):
    big = column(pdf, page, col, 3)
    f = 3 / S
    img = big.crop((int(x0 * f), int(y0 * f), int(x1 * f), int(y1 * f)))
    rel = f"{exam}/s{n:02d}_fig{k}.png"
    (ROOT / "data/ebsi/figures" / exam).mkdir(parents=True, exist_ok=True)
    img.save(ROOT / "data/ebsi/figures" / rel)
    jl = ROOT / f"data/ebsi/figures/{exam}_solution.jsonl"
    rows = [json.loads(l) for l in open(jl, encoding="utf-8")] if jl.exists() and jl.stat().st_size else []
    by = {r["number"]: r for r in rows}
    r = by.setdefault(n, {"exam": exam, "number": n, "figures": []})
    r["figures"] = [x for x in r["figures"] if x["path"] != rel]
    r["figures"].append({"path": rel, "page": page + 1, "col": col, "box_scale2": [x0, y0, x1, y1],
                         "source": "old_solution_pdf_manual"})
    r["figures"].sort(key=lambda x: x["path"])
    with open(jl, "w", encoding="utf-8") as w:
        for num in sorted(by):
            w.write(json.dumps(by[num], ensure_ascii=False) + "\n")
    print("saved", rel, img.size)


if __name__ == "__main__":
    c = sys.argv[1]
    if c == "grid":
        grid(Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), sys.argv[5])
    elif c == "crop":
        a = sys.argv
        crop(Path(a[2]), int(a[3]), int(a[4]), *map(int, a[5:9]), a[9], int(a[10]), int(a[11]))
