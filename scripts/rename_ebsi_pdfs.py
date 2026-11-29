"""EBSi 에서 받은 모의고사 PDF 이름 정리 도구.

EBSi 에서 내려받은 PDF 는 `mathA_mun_ER8UB6CG.pdf` 처럼 이름만 봐서는 어느 시험인지 알 수 없습니다.
이 도구는 PDF 첫 쪽의 제목("2026학년도 9월 고2 전국연합학력평가 문제지" 등)을 읽어서
    2026_09_hs2_problem.pdf      (문제지)
    2026_09_hs2_solution.pdf     (정답 및 해설)
    2025_11_hs3_problem_odd.pdf  (수능 홀수형 문제지, 짝수형은 _even)
처럼 바꿔 줍니다. 원본은 건드리지 않고 --out 폴더에 복사합니다.

사용법 (저장소 루트에서)
    pip install pypdf
    python scripts/rename_ebsi_pdfs.py --src D:\\ebsi_raw --out D:\\ebsi_named --dry-run   # 먼저 미리보기
    python scripts/rename_ebsi_pdfs.py --src D:\\ebsi_raw --out D:\\ebsi_named             # 실제 복사

이름 규칙
  - 연도_월 은 '시행된 해와 달' 입니다. 학평은 제목의 학년도 그대로,
    모의평가·수능은 학년도 - 1 (예: 2026학년도 9월 모의평가 -> 2025_09, 2026학년도 수능 -> 2025_11).
    단 2021학년도 수능은 2020년 12월 시행이라 2020_12 로 합니다.
  - 내용이 똑같은 파일("... (1).pdf" 같은 중복 내려받기)은 하나만 복사하고 보고서에 적습니다.

제목이 없는 해설 PDF
  일부 학평 해설 PDF 는 첫 쪽에 시험 제목이 아예 없습니다. 이 경우 같은 폴더의 '짝이 없는 문제지'와
  본문 단어가 얼마나 겹치는지 비교해 짝을 '추정'하고, 보고서에 '추정' 으로 표시합니다.
  추정이 틀릴 수 있으니 보고서의 '확신' 열이 '낮음'인 것은 눈으로 확인하세요.
  끄려면 --no-match. 추정 방식의 정확도는 --selftest 로 직접 시험해 볼 수 있습니다.

못 알아낸 파일은 --out/_unresolved 폴더에 원래 이름으로 복사되고, 보고서에 나옵니다.
보고서의 '새이름' 칸을 직접 채운 CSV(열: 원본,새이름)를 만들어 --map 으로 주면 그대로 적용합니다.

출력: --out/rename_report.csv (원본, 새이름, 종류, 시험, 판정방법, 확신, 비고)
"""
from __future__ import annotations

import argparse
import contextlib
import csv
import hashlib
import io
import logging
import math
import re
import shutil
import subprocess
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

try:
    from pypdf import PdfReader
except ImportError:  # pdftotext 가 있으면 그것으로 대신 읽습니다
    PdfReader = None

logging.getLogger("pypdf").setLevel(logging.ERROR)  # 'Advanced encoding ... not implemented' 경고 숨김

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

RE_BAEBI = re.compile(r"대비\s*(\d{4})\s*학년도\s*(\d{1,2})\s*월")
RE_HAKPYEONG = re.compile(r"(\d{4})\s*학년도\s*(\d{1,2})\s*월\s*(?:고\s*[123]\s*)?전국\s*연합\s*학력\s*평가")
RE_MOPYEONG = re.compile(r"(\d{4})\s*학년도\s*대학\s*수학\s*능력\s*시험\s*(\d{1,2})\s*월\s*모의\s*평가")
RE_SUNEUNG = re.compile(r"(\d{4})\s*학년도\s*대학\s*수학\s*능력\s*시험(?!\s*대비)(?!\s*\d)")
RE_SCRAMBLED = re.compile(r"학년도\s*대학\s*수학\s*능력\s*시험\s*(?:(\d{1,2})\s*월\s*모의\s*평가\s*)?(20\d\d)")
RE_GRADE = re.compile(r"고\s*([123])\s*(?:전국|\s)")
RE_SOLUTION = re.compile(r"정\s*답\s*(?:및|과)\s*(?:해\s*설|풀\s*이)")
RE_PROBLEM = re.compile(r"문제\s*지")
RE_FORM = re.compile(r"(홀수|짝수)\s*형")
RE_WORD = re.compile(r"[가-힣]{2,}")

MIN_SIM = 0.10          # 이보다 비슷하지 않으면 짝을 추정하지 않음
CONF_RATIO = 1.25       # 1등과 2등의 유사도 비율이 이 이상이면 '높음'


@dataclass
class Info:
    path: Path
    sha: str
    kind: str | None = None          # problem / solution
    year: int | None = None
    month: int | None = None
    etype: str | None = None         # 학평 / 모평 / 수능
    grade: str | None = None         # 1 / 2 / 3
    form: str | None = None          # odd / even
    how: str = ""
    conf: str = ""
    note: str = ""
    new_name: str | None = None

    @property
    def exam(self):
        return (self.grade, self.year, self.month) if self.year else None


# ---------------------------------------------------------------- PDF 읽기
def read_pages(path: Path, max_pages: int | None = None) -> list[str]:
    pages: list[str] = []
    if PdfReader is not None:
        # pypdf 가 글꼴 경고를 화면에 잔뜩 쏟아내므로 읽는 동안만 stderr 를 버립니다
        with contextlib.redirect_stderr(io.StringIO()):
            try:
                r = PdfReader(str(path))
                if r.is_encrypted:
                    r.decrypt("")
                n = len(r.pages) if max_pages is None else min(max_pages, len(r.pages))
                for i in range(n):
                    try:
                        pages.append(r.pages[i].extract_text() or "")
                    except Exception:
                        pages.append("")
            except Exception:
                pages = []
    hangul = len(re.findall(r"[가-힣]", "".join(pages)))
    if hangul < 10 and shutil.which("pdftotext"):
        cmd = ["pdftotext", "-q"] + (["-l", str(max_pages)] if max_pages else []) + [str(path), "-"]
        out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
        pages = out.split("\f")
    return pages


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def sha8(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------- 제목 해석
def parse(path: Path, default_grade: str | None) -> Info:
    info = Info(path=path, sha=sha8(path))
    pages = read_pages(path, max_pages=3)
    text = flat(" ".join(pages))
    name = path.name.lower()
    text_for_kind = re.sub(r"문제지는\s*EBSi", "", text)

    if RE_SOLUTION.search(text):
        info.kind = "solution"
    elif "출제의도" in text:  # 제목이 없는 해설 PDF 도 문항마다 [출제의도] 가 있음
        info.kind, info.note = "solution", "제목은 없지만 [출제의도] 가 있어 해설로 판정"
    elif RE_PROBLEM.search(text_for_kind[:300]):
        info.kind = "problem"
    elif "_hsj_" in name or "해설" in name:
        info.kind, info.note = "solution", "제목에서 종류를 못 찾아 파일 이름으로 판정"
    elif "_mun_" in name or "문제" in name:
        info.kind, info.note = "problem", "제목에서 종류를 못 찾아 파일 이름으로 판정"
    elif RE_PROBLEM.search(text_for_kind):
        info.kind = "problem"

    for etype, rx in (("학평", RE_BAEBI), ("학평", RE_HAKPYEONG), ("모평", RE_MOPYEONG)):
        m = rx.search(text)
        if m:
            info.etype, info.year, info.month = etype, int(m.group(1)), int(m.group(2))
            if etype == "모평":
                info.year -= 1
            break
    else:
        m = RE_SUNEUNG.search(text)
        if m:
            y = int(m.group(1))
            info.etype = "수능"
            info.year, info.month = (2020, 12) if y == 2021 else (y - 1, 11)
        else:  # 일부 PDF 는 연도 숫자가 뒤로 밀려 추출됩니다: "학년도 대학수학능력시험 2022 수학영역 ..."
            m = RE_SCRAMBLED.search(text)
            if m:
                y = int(m.group(2))
                if m.group(1):
                    info.etype, info.year, info.month = "모평", y - 1, int(m.group(1))
                else:
                    info.etype = "수능"
                    info.year, info.month = (2020, 12) if y == 2021 else (y - 1, 11)
                info.note = "연도 글자 순서가 뒤섞여 있어 보정해서 읽음"

    if info.etype in ("모평", "수능"):
        info.grade = "3"
    elif info.etype == "학평":
        g = RE_GRADE.search(text[:600]) or RE_GRADE.search(text)
        info.grade = g.group(1) if g else default_grade
        if not g and default_grade:
            info.note = (info.note + " 학년 표시가 없어 --default-grade 적용").strip()

    if info.kind == "problem":
        f = RE_FORM.search(text[:300])
        info.form = {"홀수": "odd", "짝수": "even"}[f.group(1)] if f else None

    if info.year:
        info.how, info.conf = "제목", "높음"
    return info


def target_name(i: Info) -> str:
    g = i.grade or "X"
    base = f"{i.year}_{i.month:02d}_hs{g}_{i.kind}"
    if i.kind == "problem" and i.form:
        base += f"_{i.form}"
    return base + ".pdf"


# ---------------------------------------------------------------- 본문 유사도로 짝 추정
def tokens(path: Path) -> Counter:
    return Counter(RE_WORD.findall(" ".join(read_pages(path))))


def tfidf(docs: dict[str, Counter]) -> dict[str, dict[str, float]]:
    n = len(docs)
    df = Counter(w for c in docs.values() for w in c)
    out = {}
    for k, c in docs.items():
        v = {w: (1 + math.log(t)) * (math.log((n + 1) / (df[w] + 1)) + 1) for w, t in c.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        out[k] = {w: x / norm for w, x in v.items()}
    return out


def cosine(a: dict[str, float], b: dict[str, float]) -> float:
    if len(a) > len(b):
        a, b = b, a
    return sum(x * b.get(w, 0.0) for w, x in a.items())


def sim_table(sols: list[Info], probs: list[Info]):
    docs = {str(i.path): tokens(i.path) for i in sols + probs}
    vec = tfidf(docs)
    return {(str(s.path), str(p.path)): cosine(vec[str(s.path)], vec[str(p.path)]) for s in sols for p in probs}


def match_solutions(unknown: list[Info], problems: list[Info]) -> None:
    """제목 없는 해설을 짝 없는 문제지와 한 쌍씩 맺어 줍니다(욕심쟁이 일대일 배정)."""
    if not unknown or not problems:
        return
    sims = sim_table(unknown, problems)
    ranked: dict[str, list[float]] = {}
    for s in unknown:
        ranked[str(s.path)] = sorted((sims[(str(s.path), str(p.path))] for p in problems), reverse=True)
    pairs = sorted(((v, s, p) for s in unknown for p in problems
                    for v in [sims[(str(s.path), str(p.path))]]), key=lambda x: -x[0])
    used_s, used_p = set(), set()
    for v, s, p in pairs:
        if id(s) in used_s or id(p) in used_p or v < MIN_SIM:
            continue
        r = ranked[str(s.path)]
        second = r[1] if len(r) > 1 else 0.0
        ratio = v / second if second > 0 else 99.0
        s.kind, s.year, s.month, s.grade, s.etype = "solution", p.year, p.month, p.grade, p.etype
        s.how = "본문 유사도 추정"
        s.conf = "높음" if ratio >= CONF_RATIO else "낮음"
        s.note = f"유사도 {v:.2f} (2등의 {ratio:.1f}배) -> {p.path.name}"
        used_s.add(id(s))
        used_p.add(id(p))


def selftest(infos: list[Info]) -> None:
    """제목으로 이미 알 수 있는 해설을 숨기고, 본문 유사도만으로 짝을 맞히는지 시험합니다."""
    sols = [i for i in infos if i.kind == "solution" and i.exam]
    probs = [i for i in infos if i.kind == "problem" and i.exam]
    if len(sols) < 3 or len(probs) < 3:
        print("[자체시험] 제목으로 확인된 해설/문제지가 3개 미만이라 시험할 수 없습니다.")
        return
    sims = sim_table(sols, probs)
    ok = high = high_ok = 0
    for s in sols:
        best = sorted(probs, key=lambda p: -sims[(str(s.path), str(p.path))])
        v = [sims[(str(s.path), str(p.path))] for p in best]
        good = best[0].exam == s.exam
        ok += good
        if v[0] / (v[1] or 1e-9) >= CONF_RATIO:
            high += 1
            high_ok += good
    print(f"[자체시험] 해설 {len(sols)}개를 모든 문제지({len(probs)}개) 중에서 맞히기: 1등이 정답 {ok}개 ({ok / len(sols):.0%})")
    print(f"           확신 '높음'으로 판정된 {high}개 중 정답 {high_ok}개")


# ---------------------------------------------------------------- 실행
def load_map(path: Path | None) -> dict[str, str]:
    if not path:
        return {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        return {r["원본"].strip(): r["새이름"].strip() for r in csv.DictReader(f) if r.get("새이름", "").strip()}


def main() -> None:
    ap = argparse.ArgumentParser(description="EBSi 모의고사 PDF 이름 정리")
    ap.add_argument("--src", type=Path, required=True, help="내려받은 PDF 가 있는 폴더 (하위 폴더 포함)")
    ap.add_argument("--out", type=Path, help="이름을 바꿔 복사할 폴더 (--dry-run 이면 생략 가능)")
    ap.add_argument("--dry-run", action="store_true", help="복사하지 않고 결과만 보여 줌")
    ap.add_argument("--no-match", action="store_true", help="제목 없는 해설의 짝 추정을 하지 않음")
    ap.add_argument("--default-grade", choices=["1", "2", "3"], help="제목에 학년이 없을 때 쓸 학년")
    ap.add_argument("--map", type=Path, help="수동 지정 CSV (열: 원본,새이름)")
    ap.add_argument("--selftest", action="store_true", help="짝 추정의 정확도를 시험하고 끝냄")
    a = ap.parse_args()

    if PdfReader is None and not shutil.which("pdftotext"):
        raise SystemExit("[오류] PDF 를 읽을 도구가 없습니다. 먼저  pip install pypdf  를 실행하세요.")
    pdfs = sorted(p for p in a.src.rglob("*.pdf") if p.is_file())
    if not pdfs:
        raise SystemExit(f"[오류] {a.src} 에 PDF 가 없습니다.")
    if not a.dry_run and not a.selftest and not a.out:
        raise SystemExit("[오류] --out 폴더를 지정하거나 --dry-run 을 쓰세요.")

    infos, seen, dups = [], {}, []
    for p in pdfs:
        i = parse(p, a.default_grade)
        if i.sha in seen:
            dups.append((p, seen[i.sha]))
            continue
        seen[i.sha] = p
        infos.append(i)
    print(f"PDF {len(pdfs)}개 | 내용이 같은 중복 {len(dups)}개 제외 | 검사 대상 {len(infos)}개")

    if a.selftest:
        selftest(infos)
        return

    manual = load_map(a.map)
    for i in infos:
        if i.path.name in manual:
            i.new_name, i.how, i.conf = manual[i.path.name], "수동 지정", "높음"

    unknown_sol = [i for i in infos if not i.new_name and i.kind == "solution" and not i.exam]
    solved = {i.exam for i in infos if i.kind == "solution" and i.exam}
    lonely_probs = []
    seen_exam = set()
    for i in infos:
        if i.kind == "problem" and i.exam and i.exam not in solved and i.exam not in seen_exam:
            seen_exam.add(i.exam)
            lonely_probs.append(i)
    if not a.no_match:
        match_solutions(unknown_sol, lonely_probs)

    taken: dict[str, Info] = {}
    unresolved = []
    for i in infos:
        if not i.new_name and i.year and i.kind and i.grade:
            i.new_name = target_name(i)
        if not i.new_name:
            unresolved.append(i)
            continue
        if i.new_name in taken:
            base = i.new_name[:-4]
            n = 2
            while f"{base}_{n}.pdf" in taken:
                n += 1
            i.note = (i.note + f" 같은 이름이 이미 있어 _{n} 을 붙임").strip()
            i.new_name = f"{base}_{n}.pdf"
        taken[i.new_name] = i

    # 요약
    by_kind = Counter(i.kind for i in infos if i.new_name)
    print(f"이름 확정 {len(taken)}개 (문제지 {by_kind['problem']}, 해설 {by_kind['solution']}) | 못 알아냄 {len(unresolved)}개")
    est = [i for i in infos if i.how == "본문 유사도 추정"]
    if est:
        print(f"  - 본문 유사도로 추정한 해설 {len(est)}개 (확신 낮음 {sum(1 for i in est if i.conf == '낮음')}개) -> 보고서 확인")
    exams = defaultdict(set)
    for i in taken.values():
        exams[i.exam].add(i.kind)
    no_sol = sorted(e for e, k in exams.items() if "solution" not in k)
    no_prob = sorted(e for e, k in exams.items() if "problem" not in k)
    fmt = lambda e: f"{e[1]}_{e[2]:02d}_hs{e[0]}"
    if no_sol:
        print("  - 문제지만 있고 해설이 없는 시험:", ", ".join(fmt(e) for e in no_sol))
    if no_prob:
        print("  - 해설만 있고 문제지가 없는 시험:", ", ".join(fmt(e) for e in no_prob))
    years = sorted({e[1] for e in exams})
    if years:
        print(f"  - 시험 {len(exams)}회, 시행 연도 {years[0]}~{years[-1]}")
    for i in unresolved:
        print(f"  ? 못 알아냄: {i.path.name} (종류 {i.kind or '?'})")
    for p, q in dups:
        print(f"  = 중복 제외: {p.name} (= {q.name})")

    # 복사와 보고서
    if not a.dry_run:
        a.out.mkdir(parents=True, exist_ok=True)
        for i in taken.values():
            shutil.copy2(i.path, a.out / i.new_name)
        if unresolved:
            (a.out / "_unresolved").mkdir(exist_ok=True)
            for i in unresolved:
                shutil.copy2(i.path, a.out / "_unresolved" / i.path.name)
        rep = a.out / "rename_report.csv"
        with rep.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["원본", "새이름", "종류", "시험", "판정방법", "확신", "비고"])
            for i in infos:
                ex = f"{i.year}-{i.month:02d} {i.etype} 고{i.grade}" if i.year else ""
                w.writerow([i.path.name, i.new_name or "", i.kind or "", ex, i.how, i.conf, i.note])
            for p, q in dups:
                w.writerow([p.name, "", "", "", "중복 제외", "", f"{q.name} 과 내용 동일"])
        print(f"[완료] {a.out} 에 복사했습니다. 보고서: {rep}")
    else:
        print("[미리보기] 복사하지 않았습니다. 예시:")
        for i in list(taken.values())[:8]:
            print(f"  {i.path.name}  ->  {i.new_name}  ({i.how})")


if __name__ == "__main__":
    main()
