"""regress.py 로 만든 data/ebsi/_rg 의 h2·h3 결과를 data/ebsi/{latex,solutions} 로 복사 (이전본 백업). 다시 만들지 않음.
usage: python tools/review/install.py"""
import glob, shutil, os, time
bak = f"data/ebsi/_bak/{time.strftime('%Y%m%d_%H%M%S')}"
os.makedirs(bak + "/latex"); os.makedirs(bak + "/sol")
for f in glob.glob("data/ebsi/latex/*_hs[23].jsonl"): shutil.copy(f, bak + "/latex/")
for f in glob.glob("data/ebsi/solutions/*_hs[23].jsonl"): shutil.copy(f, bak + "/sol/")
for f in glob.glob("data/ebsi/_rg/latex/*_hs[23].jsonl"): shutil.copy(f, "data/ebsi/latex/")
for f in glob.glob("data/ebsi/_rg/sol/*_hs[23].jsonl"): shutil.copy(f, "data/ebsi/solutions/")
print("h2·h3 설치 완료, 이전본", bak)
