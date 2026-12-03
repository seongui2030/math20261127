"""한 시험 해설 대조 준비: 14 show 로 문항 이미지·텍스트를 만들고, 이미지를 높이 ~LIMIT px 쪽으로 묶는다.
usage (프로젝트 루트): python tools/review/prep.py 2022_03_hs2 [LIMIT]
출력: data/ebsi/review/_img/<exam>_N.png, pk_<exam>_K.png, data/ebsi/review/_img/t_<exam>.txt"""
import sys, glob, os, re, subprocess
from PIL import Image, ImageDraw
exam = sys.argv[1]
LIMIT = int(sys.argv[2]) if len(sys.argv) > 2 else 1300
IMG = "data/ebsi/review/_img"
os.makedirs(IMG, exist_ok=True)
for f in glob.glob(f"{IMG}/{exam}_*.png") + glob.glob(f"{IMG}/pk_{exam}_*.png"):
    os.remove(f)
out = subprocess.run([sys.executable, "scripts/14_ebsi_review.py", "show", exam, *map(str, range(1, 31)), "--img-dir", IMG],
                     capture_output=True, text=True, encoding="utf-8")
open(f"{IMG}/t_{exam}.txt", "w", encoding="utf-8").write(out.stdout)
files = sorted(glob.glob(f"{IMG}/{exam}_*.png"), key=lambda f: int(re.search(r"_(\d+)\.png$", f).group(1)))
pieces = []
for f in files:
    n = int(re.search(r"_(\d+)\.png$", f).group(1))
    im = Image.open(f).convert("RGB")
    y = 0
    while y < im.height:
        pieces.append((n, im.crop((0, y, im.width, min(y + LIMIT, im.height)))))
        y += LIMIT - 30
pages, cur, h = [], [], 0
for p in pieces:
    if cur and h + p[1].height > LIMIT:
        pages.append(cur); cur, h = [], 0
    cur.append(p); h += p[1].height + 6
if cur:
    pages.append(cur)
for k, pg in enumerate(pages):
    w = max(i.width for _, i in pg); hh = sum(i.height + 6 for _, i in pg)
    c = Image.new("RGB", (w, hh), "white"); d = ImageDraw.Draw(c); y = 0
    for _, i in pg:
        c.paste(i, (0, y)); y += i.height
        d.rectangle([0, y, w, y + 5], fill=(255, 0, 0)); y += 6
    c.save(f"{IMG}/pk_{exam}_{k}.png")
    print(k, sorted({n for n, _ in pg}), c.size)
