r"""EBSi 문제지 -> 문항별 LaTeX 복원 (2단계: 분수·거듭제곱·근호·큰 중괄호, 좌표 기반, 무료)

1단계(10_ebsi_chunk.py)가 문항 단위로 나눈 '글자'의 좌표(x, 높이, 크기)를 이용해
  - 작은 글자 + 위쪽  -> 거듭제곱  x^{2}
  - 작은 글자 + 아래  -> 아래첨자  a_{1}
  - 가로선 위·아래 글자  -> 분수  \frac{..}{..}
  - 근호 기호 + 가로선  -> \sqrt{..}
  - 글자 위의 가로선(위에 글자 없음) -> \overline{..}
  - 큰 중괄호 조각 + 오른쪽 줄들 -> \begin{cases} .. \end{cases}
  - 호 기호, 순환소수 점 -> \overset{\frown}{..}, \dot{..}
로 바꿉니다. 모르는 구조가 나오면 needs_review=true 와 이유를 남깁니다(추측해서 고치지 않음).

사용 예 (PowerShell)
    pip install pdfplumber
    python scripts\12_ebsi_latex.py --dir data\ebsi\h1 --out data\ebsi\latex
    python scripts\12_ebsi_latex.py --pdf data\ebsi\h1\2022_09_hs1_problem.pdf --show 5 10 22
"""
from __future__ import annotations
import argparse, importlib.util, json, re, statistics, sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
EQ_FONTS = ("HyhwpEQ", "HancomEQN")
BAR, SQRT, DOT, ARC = "E06D", "E05C", "E05F", "E065"
BRACES = {"E078", "E079", "E07A", "E07B"}


def _load_chunker():
    spec = importlib.util.spec_from_file_location("ebsi_chunk", HERE / "10_ebsi_chunk.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def load_map():
    m = json.loads((HERE.parent / "configs" / "ebsi_eq_map.json").read_text(encoding="utf-8"))
    return m["pua"], m["unicode"]


PUA_MAP, UNI_MAP = load_map()


# ------------------------------------------------------------------ 글자 준비
class Tok:
    """한 글자 또는 이미 조립된 덩어리(분수 등)"""
    __slots__ = ("x0", "x1", "top", "bot", "cy", "cx", "size", "eq", "tex", "text", "code", "small", "line", "hangul")

    def __init__(self, x0, x1, top, bot, size, eq, tex, text="", code=None):
        self.x0, self.x1, self.top, self.bot, self.size = x0, x1, top, bot, size
        self.cy, self.cx = (top + bot) / 2, (x0 + x1) / 2
        self.eq, self.tex, self.text, self.code = eq, tex, text or tex, code
        self.small = False
        self.line = 0
        self.hangul = False


def font_base(name: str) -> str:
    return re.sub(r"^[A-Z]{6}\+", "", name or "")


def from_char(c) -> Tok | None:
    t = c["text"]
    if not t.strip():
        return None
    base = font_base(c.get("fontname", ""))
    o = ord(t[0])
    code = None
    if 0xE000 <= o <= 0xF8FF:
        code = f"{o:04X}"
        e = PUA_MAP.get(code)
        tex = e["latex"] if e else f"?{code}"
        tk = Tok(c["x0"], c["x1"], c["top"], c["bottom"], c["size"], True, tex, t, code)
        if e and e["kind"] == "struct" or code in BRACES:
            tk.tex = ""      # 구조 기호는 따로 처리
        return tk
    if t in UNI_MAP:
        return Tok(c["x0"], c["x1"], c["top"], c["bottom"], c["size"], True, UNI_MAP[t], t)
    eq = base.startswith(EQ_FONTS)
    tk = Tok(c["x0"], c["x1"], c["top"], c["bottom"], c["size"], eq, t, t)
    tk.hangul = 0xAC00 <= o <= 0xD7A3
    return tk


# ------------------------------------------------------------------ 조립
class Ctx:
    def __init__(self):
        self.reasons: list[str] = []

    def flag(self, why):
        if why not in self.reasons:
            self.reasons.append(why)


def in_span(t, b, pad=1.0):
    return b.x0 - pad <= t.cx <= b.x1 + pad


def build(toks: list[Tok], ctx: Ctx) -> list[Tok]:
    """구조(중괄호, 근호, 분수, 줄 위 선, 호, 점)를 덩어리 Tok 으로 바꿔 돌려준다."""
    toks = list(toks)

    # --- 큰 중괄호: 조각들을 묶고, 오른쪽의 줄들을 cases 로
    br = [t for t in toks if t.code in BRACES]
    if br:
        used = set()
        br.sort(key=lambda t: (t.x0, t.top))
        clusters = []
        for t in br:
            for cl in clusters:
                if abs(cl[0].x0 - t.x0) < 6 and t.top <= max(x.bot for x in cl) + 4:
                    cl.append(t)
                    break
            else:
                clusters.append([t])
        for cl in clusters:
            top, bot, x1 = min(x.top for x in cl), max(x.bot for x in cl), max(x.x1 for x in cl)
            members = [t for t in toks if t.code not in BRACES and t.x0 >= x1 - 1 and top - 3 <= t.cy <= bot + 3]
            # 같은 줄(세로 중심이 비슷한 것)끼리 행으로
            rows: list[list[Tok]] = []
            for t in sorted(members, key=lambda t: t.cy):
                if rows and abs(rows[-1][-1].cy - t.cy) < 7 or (rows and abs(statistics.mean(r.cy for r in rows[-1]) - t.cy) < 7):
                    rows[-1].append(t)
                else:
                    rows.append([t])
            if not members:
                ctx.flag("중괄호 안의 식을 못 찾음")
                continue
            texrows = [line_math(r, ctx) for r in rows]
            node = Tok(cl[0].x0, max(t.x1 for t in members), top, bot, cl[0].size, True,
                       r"\begin{cases} " + r" \\ ".join(texrows) + r" \end{cases}")
            used.update(id(t) for t in members)
            used.update(id(t) for t in cl)
            toks = [t for t in toks if id(t) not in used] + [node]

    # --- 순환소수 점: 아래쪽에서 가장 가까운 숫자에 붙임
    for d in [t for t in toks if t.code == DOT]:
        cand = [t for t in toks if t is not d and t.code not in (DOT, BAR, SQRT, ARC) and abs(t.cx - d.cx) < 4 and 0 < t.cy - d.cy < 16]
        if cand:
            tgt = min(cand, key=lambda t: abs(t.cx - d.cx))
            tgt.tex = r"\dot{" + tgt.tex + "}"
            toks.remove(d)
        else:
            ctx.flag("순환소수 점의 짝을 못 찾음")
            toks.remove(d)

    # --- 구조 후보(근호, 가로선, 호)를 모아 '바깥 것부터' 처리
    def groups():
        gs = []
        bars = [t for t in toks if t.code == BAR]
        sqs = [t for t in toks if t.code == SQRT]
        paired = {}
        for s in sqs:
            cands = [b for b in bars if -4 <= b.x0 - s.x1 <= 3 and abs(b.cy - s.cy) < 8]
            if cands:
                b = min(cands, key=lambda b: abs(b.x0 - s.x1))
                paired[id(b)] = s
        for b in bars:
            if id(b) in paired:
                s = paired[id(b)]
                mem = [t for t in toks if t is not b and t is not s and in_span(t, b) and b.cy - 4 <= t.cy <= b.cy + 9]
                gs.append(("sqrt", b, s, mem))
            else:
                is_math_tok = lambda t: (t.eq or t.code is not None or (t.text.isascii() and t.text.isalnum())) and not t.hangul
                above = [t for t in toks if t is not b and in_span(t, b) and b.cy - 16 < t.cy < b.cy - 4 and (t.eq or t.code is not None) and not t.hangul]
                below = [t for t in toks if t is not b and in_span(t, b) and b.cy - 4 <= t.cy < b.cy + 14 and is_math_tok(t) and (t.cy < b.cy + 9 or t.code not in (BAR, SQRT))]
                # 근호는 짝이 되는 가로선과 같은 쪽에 있어야 한다
                inv = {id(bb): ss for bb, ss in [(bb, paired[id(bb)]) for bb in bars if id(bb) in paired]}
                for side, other in ((above, below), (below, above)):
                    for t in list(other):
                        if t.code == SQRT:
                            mate = [bb for bb in bars if id(bb) in paired and paired[id(bb)] is t]
                            if mate and any(mate[0] is x for x in side):
                                other.remove(t)
                                side.append(t)
                if above and below:
                    gs.append(("frac", b, None, above + below))
                elif below:
                    below = [t for t in below if t.cy < b.cy + 9]
                    gs.append(("over", b, None, below))
                else:
                    gs.append(("bar?", b, None, []))
        for a in [t for t in toks if t.code == ARC]:
            mem = [t for t in toks if t is not a and in_span(t, a, 2.0) and a.cy - 2 <= t.cy < a.cy + 16]
            gs.append(("arc", a, None, mem))
        for s in sqs:
            if not any(g[0] == "sqrt" and g[2] is s for g in gs):
                gs.append(("sqrt?", s, None, []))
        return gs

    for _ in range(60):
        gs = groups()
        if not gs:
            break
        # 다른 묶음의 구성원이 아닌 것만(바깥) 처리
        inner = set()
        for kind, b, s, mem in gs:
            for t in mem:
                inner.add(id(t))
        todo = [g for g in gs if id(g[1]) not in inner and (g[2] is None or id(g[2]) not in inner)]
        if not todo:
            todo = gs[:1]
        kind, b, s, mem = todo[0]
        consumed = set(id(t) for t in mem) | {id(b)} | ({id(s)} if s else set())
        if kind == "frac":
            above = [t for t in mem if t.cy < b.cy - 4]
            below = [t for t in mem if t.cy >= b.cy - 4]
            tex = r"\frac{" + line_math(above, ctx) + "}{" + line_math(below, ctx) + "}"
            if any(t.code in (BAR, SQRT) for t in mem) and False:
                pass
            ref = above + below
        elif kind == "sqrt":
            tex = r"\sqrt{" + line_math(mem, ctx) + "}"
            if any(t.code == BAR and abs(t.cy - b.cy) < 14 and t is not b for t in toks if id(t) not in consumed and in_span(t, b, 0)):
                ctx.flag("근호 안에 분수가 있을 수 있음")
            ref = mem
        elif kind == "over":
            tex = r"\overline{" + line_math(mem, ctx) + "}"
            ref = mem
        elif kind == "arc":
            tex = r"\overset{\frown}{" + line_math(mem, ctx) + "}"
            ref = mem
        elif kind == "bar?":
            ctx.flag("짝을 못 찾은 가로선")
            tex, ref = "", []
        else:
            ctx.flag("짝을 못 찾은 근호")
            tex, ref = "", []
        allx = [b] + ref + ([s] if s else [])
        node = Tok(min(t.x0 for t in allx), max(t.x1 for t in allx), min(t.top for t in allx), max(t.bot for t in allx),
                   b.size, True, tex)
        node.cy = b.cy if kind != "sqrt" else s.cy
        toks = [t for t in toks if id(t) not in consumed] + [node]
    return toks


def seq_math(toks: list[Tok], ctx: Ctx) -> str:
    """한 줄의 수식 토큰들(x 순) -> LaTeX. 거듭제곱/아래첨자 처리."""
    toks = sorted(toks, key=lambda t: t.x0)
    if not toks:
        return ""
    sizes = [round(t.size) for t in toks if t.size and t.size < 16]
    ref = max(sizes) if sizes else 11
    for t in toks:
        t.small = bool(t.size) and t.size < ref * 0.82 and t.tex != ""
    parts: list[str] = []
    prev_base = None
    i = 0
    while i < len(toks):
        t = toks[i]
        if t.small and prev_base is not None:
            kind = "^" if t.cy < prev_base.cy - 1.5 else "_"
            grp = [t]
            j = i + 1
            while j < len(toks) and toks[j].small and (("^" if toks[j].cy < prev_base.cy - 1.5 else "_") == kind):
                grp.append(toks[j])
                j += 1
            parts.append(kind + "{" + "".join(g.tex for g in grp) + "}")
            i = j
            continue
        parts.append(("\x00" + t.tex) if t.tex else "")
        prev_base = t
        i += 1
    # 토큰 사이 공백 규칙: 숫자-숫자, 숫자-소수점은 붙이고 나머지는 한 칸
    out = ""
    last = ""
    for p in parts:
        if not p:
            continue
        if p.startswith(("^", "_")):
            out += p
            last = p
            continue
        tex = p[1:]
        if out and not (last[-1:].isdigit() and (tex[:1].isdigit() or tex[:1] == ".")) and not (last[-1:] == "." and tex[:1].isdigit()):
            out += " "
        out += tex
        last = tex
    return out.strip()


def tidy(m: str) -> str:
    """수식 문자열의 군더더기 공백 정리 (렌더링 결과는 같음)"""
    m = re.sub(r"\s*([()\[\],|])\s*", r"\1", m)
    m = re.sub(r"(^|[(\[,=<>])- ", r"\1-", m)
    m = re.sub(r"(?<=[A-Za-z0-9}]) ?\\,? ?(?=$)", "", m)
    return m.strip()


def line_math(toks: list[Tok], ctx: Ctx) -> str:
    """분수의 분자/분모, 근호 안, cases 행처럼 '수식 안'에서 쓰는 문자열(글자는 \\text 로)"""
    toks = build(toks, ctx)
    toks = sorted(toks, key=lambda t: t.x0)
    out, buf, word, last = [], [], [], None
    def flush_word():
        nonlocal word
        if word:
            out.append(r"\text{" + "".join(w.text for w in word) + "}")
            word = []
    for t in toks:
        if t.hangul or (not t.eq and not t.text.isascii()):
            if buf:
                out.append(seq_math(buf, ctx))
                buf = []
            if word and t.x0 - word[-1].x1 > 3:
                flush_word()
            word.append(t)
        else:
            flush_word()
            buf.append(t)
    flush_word()
    if buf:
        out.append(seq_math(buf, ctx))
    return " ".join(x for x in out if x)


# ------------------------------------------------------------------ 문항 전체
def render_question(chars, ctx: Ctx) -> str:
    toks = [t for t in (from_char(c) for c in chars) if t]
    toks = build(toks, ctx)
    if not toks:
        return ""
    # 줄 나누기: 큰 글자로 줄 기준을 잡고 작은 글자는 가장 가까운 앞 글자의 줄에 붙인다
    sizes = [t.size for t in toks if t.size]
    ref = statistics.median(sizes) if sizes else 11
    base = sorted([t for t in toks if not (t.size and t.size < ref * 0.82 and t.eq and t.tex != "")], key=lambda t: (t.cy, t.x0))
    lines: list[list[Tok]] = []
    for t in base:
        placed = False
        for ln in lines:
            if abs(statistics.mean(x.cy for x in ln) - t.cy) < 6 and abs(t.x0 - max(x.x1 for x in ln)) < 400:
                ln.append(t)
                placed = True
                break
        if not placed:
            lines.append([t])
    smalls = [t for t in toks if t not in base]
    for s in smalls:
        best, bd = None, 1e9
        for ln in lines:
            for x in ln:
                if x.x1 <= s.x0 + 2:
                    d = abs(x.cy - s.cy) + (s.x0 - x.x1) * 0.2
                    if d < bd and abs(x.cy - s.cy) < 12:
                        best, bd = ln, d
        (best if best is not None else lines[0]).append(s)
    lines.sort(key=lambda ln: statistics.mean(x.cy for x in ln))
    # 단(왼/오른)이 섞인 줄은 이미 1단계에서 문항별로 나뉘어 있으므로 x 순서만 본다
    out_lines = []
    for ln in lines:
        ln.sort(key=lambda t: t.x0)
        out_lines.append(render_line(ln, ctx))
    return " ".join(x for x in out_lines if x).strip()


def render_line(ln: list[Tok], ctx: Ctx) -> str:
    """한 줄: 글 + $수식$ 이 섞인 문자열"""
    segs: list[tuple[str, list[Tok]]] = []   # ("math"|"text", tokens)
    prev = None
    for t in ln:
        is_math = (t.eq or t.tex.startswith("\\") or t.code is not None) and not t.hangul
        # 수식 글자와 붙어 있는 영문/숫자(글 글꼴)는 수식으로 합침
        if not is_math and t.text.isascii() and t.text.isalnum() and prev is not None and prev[0] == "math" and t.x0 - prev[1].x1 < 1.5:
            is_math = True
        kind = "math" if is_math else "text"
        if segs and segs[-1][0] == kind:
            segs[-1][1].append(t)
        else:
            segs.append((kind, [t]))
        prev = (kind, t)
    # 괄호·쉼표·마침표만 있는 수식 조각은 글로 돌린다 (예: "( 단, …)" 의 바깥 괄호)
    fixed = []
    for kind, ts in segs:
        if kind == "math" and all(t.tex in ("(", ")", "[", "]", ",", ".", ":", ";") for t in ts):
            kind = "text"
        if fixed and fixed[-1][0] == kind:
            fixed[-1][1].extend(ts)
        else:
            fixed.append((kind, list(ts)))
    segs = fixed
    out = ""
    prev_tok = None
    for kind, ts in segs:
        if kind == "math":
            s = tidy(seq_math(ts, ctx))
            # 앞쪽에 붙은 영문이 수식 뒤에 합쳐질 수 있어 한 번 더 점검 없음
            piece = "$" + s + "$" if s else ""
        else:
            piece = ""
            for t in ts:
                if piece and prev_tok is not None and t.x0 - prev_tok.x1 > 1.5:
                    piece += " "
                piece += (t.tex if (t.code is not None and not t.tex.startswith("\\")) else t.text)
                prev_tok = t
        if piece:
            if out and prev_tok is not None and ts[0].x0 - (prev_tok.x1 if prev_tok else 0) > 1.5:
                out += " "
            out += piece
        prev_tok = ts[-1]
    # 글 사이의 공백이 이중으로 들어간 곳 정리
    return re.sub(r"\s+", " ", out).strip()


# ------------------------------------------------------------------ 문항 -> 구조(본문/보기/배점)
CHOICE = re.compile(r"[①②③④⑤]")


def parse_item(number: int, tex: str):
    pts = None
    tex = re.split(r"[＊*]\s*확인\s*사항", tex)[0].strip()
    m = re.search(r"\[\s*\$?\s*(\d)\s*\$?\s*점\s*\]", tex)
    if m:
        pts = int(m.group(1))
        tex = (tex[:m.start()] + tex[m.end():]).strip()
    choices = []
    stem = tex
    marks = list(CHOICE.finditer(tex))
    if number <= 21 and len(marks) == 5:
        stem = tex[:marks[0].start()].strip()
        for i, mk in enumerate(marks):
            end = marks[i + 1].start() if i + 1 < len(marks) else len(tex)
            choices.append(tex[mk.end():end].strip())
    return stem, choices, pts


def process_pdf(pdf: Path):
    ck = _load_chunker()
    qs = ck.assign_chars(pdf)
    exam = pdf.name.replace("_problem.pdf", "")
    out = []
    for n in sorted(qs):
        ctx = Ctx()
        tex = render_question(qs[n]["chars"], ctx)
        stem, choices, pts = parse_item(n, tex)
        reasons = list(ctx.reasons)
        if n <= 21 and len(choices) != 5:
            reasons.append("객관식 보기 5개를 못 나눔")
        if re.search(r"\?[0-9A-F]{4}", tex):
            reasons.append("변환표에 없는 코드")
        if "$$" in tex:
            reasons.append("빈 수식")
        out.append({"exam": exam, "number": n, "points": pts, "stem_latex": stem, "choices": choices,
                    "pages": sorted(qs[n]["pages"]), "needs_review": bool(reasons), "review_reasons": reasons})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", type=Path)
    ap.add_argument("--dir", type=Path)
    ap.add_argument("--out", type=Path, default=Path("data/ebsi/latex"))
    ap.add_argument("--show", nargs="*", type=int, help="화면에 보여 줄 문항 번호(--pdf 와 함께)")
    a = ap.parse_args()
    pdfs = [a.pdf] if a.pdf else sorted(a.dir.glob("*_problem.pdf")) if a.dir else []
    if not pdfs:
        sys.exit("처리할 PDF 가 없어요 (--pdf 또는 --dir)")
    a.out.mkdir(parents=True, exist_ok=True)
    tot = rev = 0
    why = Counter()
    for pdf in pdfs:
        items = process_pdf(pdf)
        exam = items[0]["exam"] if items else pdf.stem
        with open(a.out / f"{exam}.jsonl", "w", encoding="utf-8") as f:
            for q in items:
                f.write(json.dumps(q, ensure_ascii=False) + "\n")
        r = sum(q["needs_review"] for q in items)
        tot += len(items)
        rev += r
        for q in items:
            why.update(q["review_reasons"])
        print(f"{exam}: 문항 {len(items)}개, 검토 필요 {r}개")
        if a.show:
            for q in items:
                if q["number"] in a.show:
                    print(f"\n[{exam} {q['number']}번] 배점 {q['points']}\n{q['stem_latex']}")
                    for i, c in enumerate(q["choices"], 1):
                        print(f"  {i}) {c}")
                    if q["review_reasons"]:
                        print("  ⚠", q["review_reasons"])
    print(f"\n전체 {tot}문항 중 검토 필요 {rev}문항")
    for k, v in why.most_common():
        print(f"  - {k}: {v}")


if __name__ == "__main__":
    main()
