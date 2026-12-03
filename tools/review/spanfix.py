"""구간 치환 기록기. usage: python tools/review/spanfix.py spans.py
spans.py 안에 SPANS = [(exam, n, note, [(START, END, NEW), ...])] 를 둔다(END=None 이면 끝까지).
현재 해설(override 우선)에서 START(포함)~END(제외)를 NEW 로 바꿔 14번 fix 로 기록. 목록 파일은 Write 도구로만 작성(백슬래시 보존)."""
import json, subprocess, sys, os, tempfile, runpy

SPANS = runpy.run_path(sys.argv[1])["SPANS"]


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


for exam, n, note, spans in SPANS:
    text = current(exam, n)
    for start, end, new in spans:
        i = text.find(start)
        if i < 0:
            sys.exit(f"START 없음: {exam} {n} {start!r}")
        j = len(text) if end is None else text.find(end, i)
        if j < 0:
            sys.exit(f"END 없음: {exam} {n} {end!r}")
        print(f"{exam} {n}: 교체 {j - i}자 -> {len(new)}자")
        text = text[:i] + new + text[j:]
    fd, tmp = tempfile.mkstemp(suffix=".txt"); os.close(fd)
    open(tmp, "w", encoding="utf-8").write(text)
    subprocess.run([sys.executable, "scripts/14_ebsi_review.py", "fix", exam, str(n), "--text-file", tmp, "--note", note], check=True)
