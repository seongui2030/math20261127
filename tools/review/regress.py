"""변환기(12·13) 수정 뒤 회귀 확인: h1·h2 를 data/ebsi/_rg/ 에 다시 만들고 현재 결과와 비교.
usage (프로젝트 루트): python tools/review/regress.py [--install]
  --install : h1 이 그대로일 때만 _rg 결과를 data/ebsi/{latex,solutions} 로 복사(이전본은 data/ebsi/_bak/<시각>/)."""
import json, glob, os, sys, re, shutil, subprocess, difflib, time
RG = "data/ebsi/_rg"


def run():
    shutil.rmtree(RG, ignore_errors=True)
    os.makedirs(f"{RG}/latex"); os.makedirs(f"{RG}/sol")
    for g in ("h1", "h2", "h3"):
        subprocess.run([sys.executable, "scripts/12_ebsi_latex.py", "--dir", f"data/ebsi/{g}", "--out", f"{RG}/latex"],
                       capture_output=True)
        subprocess.run([sys.executable, "scripts/13_ebsi_solution.py", "--dir", f"data/ebsi/{g}", "--out", f"{RG}/sol",
                        "--latex-dir", "data/ebsi/latex"], capture_output=True)


def diff(suf, show=40):
    cnt, lines = 0, []
    for kind, od, nd, key in (("stem", "data/ebsi/latex", f"{RG}/latex", "stem_latex"),
                              ("choi", "data/ebsi/latex", f"{RG}/latex", "choices"),
                              ("sol", "data/ebsi/solutions", f"{RG}/sol", "explanation_latex")):
        for f in sorted(glob.glob(f"{nd}/*_{suf}.jsonl")):
            name = os.path.basename(f)
            get = lambda r: json.dumps(r.get(key), ensure_ascii=False) if key == "choices" else r.get(key)
            a = {json.loads(l)["number"]: get(json.loads(l)) for l in open(f"{od}/{name}", encoding="utf-8")}
            b = {json.loads(l)["number"]: get(json.loads(l)) for l in open(f, encoding="utf-8")}
            for n in a:
                if a[n] != b.get(n):
                    cnt += 1
                    x, y = re.sub(r"\s+", "", a[n] or ""), re.sub(r"\s+", "", b.get(n) or "")
                    sm = difflib.SequenceMatcher(None, x, y, autojunk=False)
                    op = next((o for o in sm.get_opcodes() if o[0] != "equal"), None)
                    if op and len(lines) < show:
                        _, i1, i2, j1, j2 = op
                        lines.append(f"{kind} {name[:11]} {n} | {x[max(0,i1-30):i2+25]}  ->  {y[max(0,j1-30):j2+25]}")
    return cnt, lines


if __name__ == "__main__":
    run()
    c1, l1 = diff("hs1")
    c2, l2 = diff("hs2")
    c3, l3 = diff("hs3")
    print(f"h1 바뀐 문항 {c1}"); print("\n".join(l1[:15]))
    print(f"h2 바뀐 문항 {c2}"); print("\n".join(l2))
    print(f"h3 바뀐 문항 {c3}"); print("\n".join(l3))
    if "--install" in sys.argv:
        if c1:
            print("[설치 안 함] h1 이 바뀌었음 — 확인 후 직접 결정")
        else:
            bak = f"data/ebsi/_bak/{time.strftime('%Y%m%d_%H%M%S')}"
            os.makedirs(f"{bak}/latex"); os.makedirs(f"{bak}/sol")
            for f in glob.glob("data/ebsi/latex/*_hs2.jsonl"): shutil.copy(f, f"{bak}/latex/")
            for f in glob.glob("data/ebsi/solutions/*_hs2.jsonl"): shutil.copy(f, f"{bak}/sol/")
            for f in glob.glob(f"{RG}/latex/*_hs2.jsonl"): shutil.copy(f, "data/ebsi/latex/")
            for f in glob.glob(f"{RG}/sol/*_hs2.jsonl"): shutil.copy(f, "data/ebsi/solutions/")
            print(f"h2 설치 완료 (이전본 {bak})")
