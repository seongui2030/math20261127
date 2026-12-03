"""옛 판 해설 PDF(글자 층 깨짐, 화면은 정상)를 단 조각 그림으로 그린다 — 손 전사용.

사용: python tools/review/render_old.py data/ebsi/h3/2023_11_hs3_solution_.pdf <출력폴더>
출력: pXX_CR.png (XX=쪽 0부터, C=0 왼쪽/1 오른쪽 단, R=0 위/1 아래). 배율 2, 세로 8~52%·50~95%.
"""
import sys
from pathlib import Path

import pypdfium2 as pdfium


def main():
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    pdf = pdfium.PdfDocument(str(src))
    for i in range(len(pdf)):
        img = pdf[i].render(scale=2).to_pil()
        w, h = img.size
        for c in (0, 1):
            x0, x1 = (0, w // 2) if c == 0 else (w // 2, w)
            for r, (y0, y1) in enumerate(((0.08, 0.52), (0.50, 0.95))):
                img.crop((x0, int(h * y0), x1, int(h * y1))).save(out / f"p{i:02d}_{c}{r}.png")
    print(len(pdf), "쪽 ->", out)


if __name__ == "__main__":
    main()
