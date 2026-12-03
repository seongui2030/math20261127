"""현재 해설(override 우선)에 문자열 치환(모든 곳)을 적용해 14번 fix --text-file 로 기록.
usage (프로젝트 루트에서): python tools/review/fixsub.py exam number note OLD1 NEW1 [OLD2 NEW2 ...]
각 OLD 는 1번 이상 나와야 함. 백슬래시가 든 문자열은 셸 인자 대신 fx.py(FIXES 목록)로 넘길 것."""
import json, subprocess, sys, os, tempfile, re
exam, n, note = sys.argv[1], int(sys.argv[2]), sys.argv[3]
pairs = sys.argv[4:]
assert len(pairs) % 2 == 0
if not re.search(r"_hs\d$", exam):
    exam += "_hs1"


def current(exam, n):
    text = None
    for l in open("data/ebsi/review/solution_overrides.jsonl", encoding="utf-8"):
        r = json.loads(l)
        if r["exam"] == exam and r["number"] == n:
            text = r["explanation_latex"]
    if text is None:
        for l in open(f"data/ebsi/solutions/{exam}.jsonl", encoding="utf-8"):
            r = json.loads(l)
            if r["number"] == n:
                text = r["explanation_latex"]
    return text


text = current(exam, n)
for i in range(0, len(pairs), 2):
    old, new = pairs[i], pairs[i + 1]
    k = text.count(old)
    if k == 0:
        sys.exit(f"없음: {old!r}")
    text = text.replace(old, new)
    print(f"{k}곳: {old!r} -> {new!r}")
fd, tmp = tempfile.mkstemp(suffix=".txt"); os.close(fd)
open(tmp, "w", encoding="utf-8").write(text)
subprocess.run([sys.executable, "scripts/14_ebsi_review.py", "fix", exam, str(n), "--text-file", tmp, "--note", note], check=True)
