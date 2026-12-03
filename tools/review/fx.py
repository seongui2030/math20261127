"""치환 목록 실행기. usage: python tools/review/fx.py fixes.py
fixes.py 안에 FIXES = [(exam, n, note, [(OLD, NEW), ...])] 를 둔다(Write 도구로만 작성: 백슬래시 보존)."""
import subprocess, sys, runpy, os
HERE = os.path.dirname(os.path.abspath(__file__))
FIXES = runpy.run_path(sys.argv[1])["FIXES"]
for exam, n, note, pairs in FIXES:
    args = [sys.executable, os.path.join(HERE, "fixsub.py"), exam, str(n), note]
    for a, b in pairs:
        args += [a, b]
    subprocess.run(args, check=True)
