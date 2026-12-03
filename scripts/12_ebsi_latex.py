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
import argparse, importlib.util, json, os, re, statistics, sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
EQ_FONTS = ("HyhwpEQ", "HancomEQN")
BAR, SQRT, DOT, ARC, SIGMA = "E06D", "E05C", "E05F", "E065", "E067"
BRACES = {"E078", "E079", "E07A", "E07B"}
# 여러 줄 높이 큰 괄호 조각: E100 '[' 위 / E101 가운데 / E103 아래, E102 ']' 위 / E105 가운데 / E104 아래, E07C~E081 큰 소괄호
BIG_PIECES = {"E100", "E101", "E102", "E103", "E104", "E105", "E07C", "E07D", "E07E", "E07F", "E080", "E081"}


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


# 글꼴 이름이 익명(CIDFont+F5 등)인 PDF 의 수식 글꼴. 수식 글꼴은 이름으로 못 알아보므로
# 'PUA 수식 기호가 있고 한글은 없는 글꼴'로 판정한다 (2020_06_hs2·2026_05_hs3 해설: log·sin 이 본문 글자로
# 처리되어 log_4 2 가 'log$42', sin^2 이 'sin$2' 로 깨졌음). PDF 를 열 때마다 set_eq_fonts(pdf) 로 갱신.
EXTRA_EQ: set[str] = set()


def set_eq_fonts(pdf) -> set[str]:
    pua, han = set(), set()
    for p in pdf.pages:
        for c in p.chars:
            o = ord(c["text"][0]) if c["text"] else 0
            if 0xE000 <= o <= 0xF8FF:
                pua.add(font_base(c.get("fontname", "")))
            elif 0xAC00 <= o <= 0xD7A3:
                han.add(font_base(c.get("fontname", "")))
    EXTRA_EQ.clear()
    EXTRA_EQ.update(f for f in pua - han if not f.startswith(EQ_FONTS))
    return set(EXTRA_EQ)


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
    eq = base.startswith(EQ_FONTS) or base in EXTRA_EQ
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


def bar_gap(b) -> float:
    r"""가로선 중심에서 분자로 보는 최소 높이 차. 보통 4pt. 아주 작은 판(가로선 글자 4.3pt, 2020_06_hs2 해설의
    지수 속 \frac{1}{2})에서는 분자 중심이 정확히 4.0pt 위라 분모로 빠져 \overline{21} 이 되었음 -> 크기에 비례."""
    return min(4.0, b.size * 0.9) if b.size else 4.0


def in_span(t, b, pad=1.0):
    return b.x0 - pad <= t.cx <= b.x1 + pad


def build(toks: list[Tok], ctx: Ctx) -> list[Tok]:
    """구조(중괄호, 근호, 분수, 줄 위 선, 호, 점)를 덩어리 Tok 으로 바꿔 돌려준다."""
    toks = list(toks)
    # 큰 '[' 의 가운데 조각(E101, 글자 '|')은 윗조각(E100)과 같은 x 에 겹쳐 있으면 버린다 ('[|3x^4' 처럼 나오던 것).
    # E101 이 홀로 쓰이면 절댓값 기호 '|' 그대로 (∫|f(x)-g(x)|dx).
    _ltop = [t for t in toks if t.code == "E100"]
    toks = [t for t in toks if not (t.code == "E101" and any(abs(t.x0 - u.x0) < 2 and t.top < u.bot + 3 and t.bot > u.top
                                                             for u in _ltop))]
    # 큰 괄호의 글자 없는 아래·가운데 조각(E103·E104·E105)은 버린다: 줄 나누기에서 따로 한 줄을 만들어
    # 정적분 아래끝이 '…]^{2}$ $_{0}$' 처럼 다음 줄로 떨어졌음
    toks = [t for t in toks if t.code not in ("E103", "E104", "E105")]

    # --- 큰 중괄호: 조각들을 묶고, 오른쪽의 줄들을 cases 로
    # 여러 줄 높이의 큰 '{' 한 글자(E04B, 21pt 이상; 보통 글자는 9~11pt)도 같은 방식으로 처리.
    # (연립방정식 '{ 36+6a=0 ⋯㉠ / 32-4a+4b=0 ⋯㉡' 이 한 줄로 풀리던 문제: 해설·문제 88곳)
    # 단, 오른쪽에 짝이 되는 '}' 가 있으면 묶음 괄호({i^n+(1/i)^{2n}}^m)이므로 그대로 둔다.
    # 크기 기준: 15pt 초과 또는 주변 글자 중앙값의 1.35배 초과 (A4 판은 본문 8~9pt 라 두 줄 중괄호가 12.8pt:
    # 2021_03 해설 13번)
    _sizes = [t.size for t in toks if t.size and t.code != "E04B"]
    _med = statistics.median(_sizes) if _sizes else 0
    for t in toks:
        if t.code == "E04B" and t.size and (t.size > 15 or (_med and t.size > _med * 1.35)):
            closed = any(u.code == "E04C" and u.x0 > t.x1 and t.top <= u.cy <= t.bot for u in toks)
            if not closed:
                t.code = "E078"     # 큰 중괄호 조각으로 취급
                t.tex = ""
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
            # 첫 글자 상자가 큰 '{' 상자와 1pt 넘게 겹칠 수 있음 (2023_03 문제 23번: 겹침 1.1pt 로 x, 2 가 빠짐)
            # -> 겹침은 3pt 까지, 글자 중심은 괄호 오른쪽.
            # 같은 높이 오른쪽에 다른 큰 '{' 가 있으면 거기까지만 ('{x=1, y=1 또는 {x=7, y=5': 2021_06 해설 13번)
            right = min([min(x.x0 for x in o) for o in clusters if o is not cl and min(x.x0 for x in o) > x1
                         and min(x.top for x in o) < bot and max(x.bot for x in o) > top], default=1e9)
            members = [t for t in toks if t.code not in BRACES and t.x0 >= x1 - 3 and t.cx > x1 and t.cx < right
                       and top - 3 <= t.cy <= bot + 3]
            # 연립식 오른쪽의 글('…의 해를 x=α, y=β라 할 때')은 두 식 줄 사이 높이에 놓임 -> 어느 식 줄과도
            # 높이가 맞지 않는 한글이 처음 나오는 x 에서 연립식 범위를 끊는다 (2021_06 문제 13번 줄 뒤엉킴)
            # 단, 같은 높이(±4.5pt) 앞쪽에 닫히지 않은 '(' 가 있으면 식 줄 안의 글이다
            # ('f(x)(x<α 또는 x>β)' 의 '또는' 이 2.7pt 아래: 2021_11 해설 30번)
            def open_paren(t, same_row):
                same = [u for u in members if not u.hangul and same_row(u) and u.x1 <= t.x0 + 0.5]
                return sum((u.tex or "").count("(") - (u.tex or "").count(")") for u in same) > 0
            math_cys = [t.cy for t in members if not t.hangul]
            cut = None
            for t in sorted(members, key=lambda t: t.x0):
                if (t.hangul and not any(abs(t.cy - c) < 2 for c in math_cys)
                        and not open_paren(t, lambda u, t=t: abs(u.cy - t.cy) < 4.5)):
                    cut = t.x0
                    break
            if cut is not None:
                members = [t for t in members if t.x0 < cut - 0.5]
            # 줄 나누기: 보통 크기의 글자(첨자·분수 조각 제외)로 줄 중심을 잡고, 나머지는 가장 가까운 줄에 붙인다.
            # (사슬식으로 묶으면 두 줄 사이의 지수·첨자가 두 줄을 이어 'x x^{22} - - 46 x x y' 처럼 섞였음)
            # 분수(가로선 + 바짝 붙은 분자·분모)는 가로선의 줄에 통째로 넣고, 줄 중심 계산에서도 뺀다.
            # (가까운 줄 중심 기준만 쓰면 cases 안 frac{1}{a} 의 1 은 윗줄, a 는 아랫줄로 갈라지거나
            #  분자·분모가 제 줄을 따로 만들어 'y = 2x-5 // 3' 이 됨: 2021_06 해설 21번, 2026_03 17번 등)
            # 판정 기준은 tight_fraction 과 같음 (가로선 글자 상자는 분모와 겹치므로 아래쪽 하한 없음).
            frac_bar: dict[int, Tok] = {}
            for b in [t for t in members if t.code == BAR]:
                for t in members:
                    if t is b or t.code == BAR or not in_span(t, b):
                        continue
                    if ((b.cy - 16 < t.cy < b.cy - 1 and b.top - t.bot <= 1.25)
                            or (b.cy < t.cy < b.cy + 9 and t.top - b.bot <= 1.25)):
                        frac_bar.setdefault(id(t), b)
            msz = statistics.median([t.size for t in members if t.size]) if members else 0
            basic = sorted([t for t in members if not t.hangul and t.size and t.size >= msz * 0.9 and t.code != BAR
                            and id(t) not in frac_bar], key=lambda t: t.cy)
            centers: list[list[float]] = []
            for t in basic:
                if centers and abs(statistics.mean(centers[-1]) - t.cy) < 4:
                    centers[-1].append(t.cy)
                else:
                    centers.append([t.cy])
            rc = [statistics.mean(c) for c in centers] or [statistics.mean(t.cy for t in members)] if members else []
            # 연립식 밖의 글: 다른 식 줄들이 모두 끝난 x 보다 오른쪽에서 시작하는 한글 ('…=0 의 해를 x=α')
            if len(rc) >= 2:
                def row_of(t):
                    return min(range(len(rc)), key=lambda i: abs(rc[i] - t.cy))
                ends = {}
                for t in members:
                    if not t.hangul:
                        ends[row_of(t)] = max(ends.get(row_of(t), 0), t.x1)
                for t in sorted(members, key=lambda t: t.x0):
                    if t.hangul:
                        others = [e for i, e in ends.items() if i != row_of(t)]
                        if (others and t.x0 >= max(others) - 1     # ('2m-2(m<t<… 또는 t>…)': 2023_11 해설 30번)
                                and not open_paren(t, lambda u, t=t: row_of(u) == row_of(t))):
                            members = [u for u in members if u.x0 < t.x0 - 0.5]
                            break
            rows: list[list[Tok]] = [[] for _ in rc]
            for t in members:
                if not rc:
                    break
                # 첨자·지수는 자기 줄 중심보다 위/아래로 치우치므로 가장 가까운 줄 중심에 붙인다
                ref = frac_bar.get(id(t), t)
                i = min(range(len(rc)), key=lambda i: abs(rc[i] - ref.cy))
                rows[i].append(t)
            rows = [r for r in rows if r]
            if not members:
                ctx.flag("중괄호 안의 식을 못 찾음")
                continue
            texrows = [line_math(r, ctx) for r in rows]
            # 행이 하나뿐이면 cases 가 아니라 여러 줄에 걸친 큰 여는 중괄호 '{' (닫는 '}' 는 다음 줄)
            # (2022_09_hs2 해설 10번 '\frac{1}{3}\{(1-\frac14)+ … \}')
            body = (r"\{ " + texrows[0]) if len(texrows) == 1 else (r"\begin{cases} " + r" \\ ".join(texrows) + r" \end{cases}")
            node = Tok(cl[0].x0, max(t.x1 for t in members), top, bot, cl[0].size, True, body)
            used.update(id(t) for t in members)
            used.update(id(t) for t in cl)
            toks = [t for t in toks if id(t) not in used] + [node]

    # --- 시그마(Σ, 고2~): 바로 아래·위의 작은 글자를 한계로 묶는다 (아래 k=1 이 Σ 좌우로 흩어져
    #     'k ?E067_{=}^{n}_{1}' 처럼 되던 문제: 2020_09_hs2 문제 11번). 아래 = Σ 아랫변 근처, 위 = 윗변 근처.
    # 한계 글자는 본문 글자(중앙값)보다도 작아야 한다: 작은 판(본문 6.4pt, Σ 11.4pt)에서 윗줄·아랫줄 본문이
    # 'Σ 의 0.7배 미만'에 걸려 한계로 빨려 들어갔음 (2020_11_hs2 해설 17·19·26번: '\sum_{k}^{따_{10} 라}')
    _body = statistics.median([t.size for t in toks if t.size and t.code != SIGMA] or [0])
    for s in [t for t in toks if t.code == SIGMA]:
        w = (s.x1 - s.x0)
        near = lambda t: (t is not s and t.code != SIGMA and t.size and t.size < s.size * 0.7
                          and not t.hangul and (not _body or t.size < _body * 0.85)
                          and s.x0 - w * 0.6 <= t.cx <= s.x1 + w * 0.6)
        # 위·아래 범위는 Σ 크기에 비례 (작은 판에서 ±12pt 는 윗줄·아랫줄 Σ 의 한계까지 닿아
        # '\sum_{k = 110}^{9}' 가 되었음: 2022_11_hs2 해설 12·14·26번)
        reach = min(12, max(4, s.size * 0.45)) if s.size else 12
        low = [t for t in toks if near(t) and t.top >= s.bot - 4 and t.cy <= s.bot + reach]
        up = [t for t in toks if near(t) and t.bot <= s.top + 4 and t.cy >= s.top - reach]
        # 위 한계가 없고 아래에 '=' 도 없으면 한계가 아님: 머리글 '기호 Σ의 뜻' 의 Σ 가 다음 줄 Σ 의 위 한계를
        # 가져가 '\sum_{5}' 가 되었음 (2021_09·2023_09·2025_09_hs2 해설 머리글)
        if low and not up and not any(t.tex == "=" for t in low):
            low = []
        tex = r"\sum"
        if low:
            tex += "_{" + seq_math(low, ctx) + "}"
        if up:
            tex += "^{" + seq_math(up, ctx) + "}"
        allx = [s] + low + up
        # 덩어리 크기 = 본문 크기 (Σ 글자 크기 그대로면 뒤 본문 글자가 전부 첨자로 판정됨: '\sum_{k=1}^{20}_{a2k-}')
        node = Tok(min(t.x0 for t in allx), max(t.x1 for t in allx), s.top, s.bot,
                   min(s.size, _body) if _body else s.size, True, tex)
        node.cy = s.cy
        drop = {id(t) for t in allx}
        toks = [t for t in toks if id(t) not in drop] + [node]

    # --- 극한(lim, 고2~): 수식 글꼴의 l·i·m 세 글자 + 바로 아래 작은 글자(x→a)를 \lim_{x \to a} 로.
    #     ('l_{t} i_{\to} m_{1}' 처럼 아래 글자가 l·i·m 의 첨자로 흩어지던 문제: 고2 64문항 177곳)
    for l_ in [t for t in toks if t.tex == "l" and t.eq]:
        i_ = next((t for t in toks if t.tex == "i" and t.eq and -1 <= t.x0 - l_.x1 < 2 and abs(t.cy - l_.cy) < 1), None)
        m_ = next((t for t in toks if i_ and t.tex == "m" and t.eq and -1 <= t.x0 - i_.x1 < 2 and abs(t.cy - l_.cy) < 1), None)
        if not (i_ and m_):
            continue
        # 아래 범위: 글자 크기에 비례 (작은 판에서 +12pt 는 다음 줄 a² 의 지수 2 까지 닿아 '\lim_{x \to 21 -}',
        # '(a - 3a + 2)' 가 되었음: 2020_11_hs2 해설 29번)
        sub = sorted([t for t in toks if t.size and t.size <= l_.size * 0.75 and t.top >= l_.bot - 3
                      and t.cy <= l_.bot + min(12, max(4, l_.size * 0.9)) and l_.x0 - 10 <= t.cx <= m_.x1 + 30],
                     key=lambda t: t.x0)
        chain, last_x = [], None
        for t in sub:                                   # 아래 글자는 왼쪽부터 이어진 것만 (멀리 떨어진 다른 첨자 제외)
            if last_x is not None and t.x0 - last_x > 4:
                break
            chain.append(t)
            last_x = t.x1
        tex = r"\lim" + ("_{" + seq_math(chain, ctx) + "}" if chain else "")
        allx = [l_, i_, m_] + chain
        node = Tok(min(t.x0 for t in allx), max(t.x1 for t in allx), l_.top, l_.bot, l_.size / 1.2, True, tex)
        node.cy = l_.cy
        drop = {id(t) for t in allx}
        toks = [t for t in toks if id(t) not in drop] + [node]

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

    # --- 중첩 분수: 바깥 분수의 분자/분모에 안쪽 분수 전체를 포함시킨다
    def tight_fraction(B2):
        """B2 가 '붙어 있는 분자 + 바로 아래 분모' 를 가진 분수선이면 (분자, 분모) 토큰 목록, 아니면 None."""
        # 분자·분모 = 가로선에 바짝 붙은 글자(간격 ≤1.25pt)만. 고정 pt 범위(위 16pt)는 글꼴 상자가 작은 시험에서
        # 윗줄 분모까지 닿았음 (2021_03 해설 1번: 윗줄 \frac{1}{4} 의 4 를 다음 줄 분수의 분자로 봄)
        num = [t for t in toks if t is not B2 and t.code != BAR and in_span(t, B2) and B2.cy - 16 < t.cy < B2.cy - 1
               and B2.top - t.bot <= 1.25]
        den = [t for t in toks if t is not B2 and t.code != BAR and in_span(t, B2) and B2.cy < t.cy < B2.cy + 9
               and t.top - B2.bot <= 1.25]
        if not num or not den:
            return None
        return num, den

    def absorb_inner_fractions(b, above, below):
        """바깥 분자/분모에 안쪽 분수의 분자나 분모가 들어와 있으면 그 분수(가로선·분자·분모)를 통째로 넣고,
        일부만 들어온 줄은 같은 높이 글자로 채운다.
        (2020_09 해설 21번 분자 '2×(18/13)+1×0' 의 18·+ 누락, 19번 분모 't/2 − 0' 의 안쪽 가로선 누락)"""
        above, below = list(above), list(below)
        # 기준(anchor): 바깥 가로선에 바짝 붙은 글자(간격 ≤1.25pt)와 같은 줄의 글자. 안쪽 분수는 그 분모(분자 쪽)/
        # 분자(분모 쪽)가 기준에 있을 때만 흡수 — 줄 간격이 좁은 시험에서 다음 줄 분수를 끌어오지 않도록.
        tight_rows = ({round(t.cy) for t in above if t.code != BAR and b.top - t.bot <= 1.25}
                      | {round(t.cy) for t in below if t.code != BAR and t.top - b.bot <= 1.25})
        anchor = {id(t) for t in above + below if round(t.cy) in tight_rows}
        changed = True
        while changed:
            changed = False
            mem = {id(t) for t in above + below}
            for B2 in toks:
                if B2.code != BAR or B2 is b or not in_span(B2, b, 1.0) or abs(B2.cy - b.cy) > 30:
                    continue
                r = tight_fraction(B2)
                if not r or all(id(t) in mem for t in [B2] + r[0] + r[1]):
                    continue    # (안쪽 가로선만 먼저 들어와 있어도 분자·분모가 빠졌으면 흡수: 2020_09 해설 21번의 18)
                link = r[1] if B2.cy < b.cy else r[0]      # 분자 쪽 안쪽 분수는 분모가, 분모 쪽은 분자가 기준에 닿아야
                if not any(id(t) in anchor for t in link):
                    continue
                side = above if B2.cy < b.cy else below
                for t in [B2] + r[0] + r[1]:
                    if id(t) not in mem:
                        side.append(t)
                        mem.add(id(t))
                    anchor.add(id(t))
                changed = True
            for side in (above, below):          # 줄 채우기 (기준 글자의 줄 ±1pt, 흡수한 안쪽 가로선의 본줄 ±4pt)
                rows = {(round(t.cy, 1), 1.0 if t.code != BAR else 4.0) for t in side if id(t) in anchor}
                for r_cy, tol in rows:
                    for u in toks:
                        if (id(u) not in mem and u is not b and u.code != BAR and not u.hangul
                                and in_span(u, b) and abs(u.cy - r_cy) < tol and (u.cy < b.cy) == (side is above)):
                            side.append(u)
                            mem.add(id(u))
                            anchor.add(id(u))
                            changed = True
        return above, below

    # --- 구조 후보(근호, 가로선, 호)를 모아 '바깥 것부터' 처리
    def groups():
        gs = []
        bars = [t for t in toks if t.code == BAR]
        sqs = [t for t in toks if t.code == SQRT]
        paired = {}
        for s in sqs:
            # 뚜껑 가로선은 근호 기호의 위끝 높이에 있음. 큰 근호(분수를 품은 26pt 기호)는 중심과 9pt 넘게 차이 나서
            # 중심 기준(8pt)만으로는 짝을 못 찾았음 -> 위끝 기준도 허용.
            cands = [b for b in bars if -4 <= b.x0 - s.x1 <= 3 and (abs(b.cy - s.cy) < 8 or abs(b.cy - s.top) < 4)]
            if cands:
                # 뚜껑 = 근호 위끝에 가장 가까운 가로선 (근호 안 분수선이 가로로 0.1pt 더 가까워도 뚜껑이 아님)
                b = min(cands, key=lambda b: (round(abs(b.cy - s.top)), abs(b.x0 - s.x1)))
                paired[id(b)] = s
        for b in bars:
            if id(b) in paired:
                s = paired[id(b)]
                # 근호 안 = 뚜껑 아래 ~ 근호 기호 아래끝. (큰 근호 안의 분수 분모까지 포함)
                lo = max(b.cy + 9, s.bot - 1)
                # 근호 기호 아래끝보다 아래에서 시작하는 글자(가로선 포함)는 근호 밖. A4 판(5.6pt 글꼴)에서는 +9pt 가
                # 아래 분수선까지 닿아 √15/5 의 가로선이 근호 안으로 들어갔음 (2021_03 해설 17·20번)
                mem = [t for t in toks if t is not b and t is not s and in_span(t, b) and b.cy - 4 <= t.cy <= lo
                       and t.top < s.bot - 0.5]
                gs.append(("sqrt", b, s, mem))
            else:
                is_math_tok = lambda t: (t.eq or t.code is not None or (t.text.isascii() and t.text.isalnum())) and not t.hangul
                above = [t for t in toks if t is not b and in_span(t, b) and b.cy - 16 < t.cy < b.cy - bar_gap(b) and (t.eq or t.code is not None) and not t.hangul]
                # 윗줄 글자는 분자가 아님. 진짜 분자는 가로선에 붙어 있음(아래끝~가로선 간격 ≤ 1.0pt, 대부분 -1~0.5),
                # 한 줄 위 글자는 줄 간격이 좁은 시험(6월)에서도 2pt 이상 떨어짐 (28회 시험별 분포로 확인).
                # (선분 기호 \overline{BM} 이 윗줄 '대각선 AC와 BD' 의 AC 를, D̅C̅ 가 윗줄 'OD' 를 분자로 훔치던 문제)
                # '윗줄에 한글이 있으면 제외' 기준은 쓰지 않음: cases 안 \frac{1}{a} 같은 진짜 분수를 깨뜨림.
                if above and b.top - max(t.bot for t in above) > 1.25:
                    above = []
                # 분자 범위 = 가로선에 붙은 글자들의 윗끝 - 1pt 아래 (지수는 그 안에 있음). 줄 간격이 좁은 A4 판에서
                # 윗줄 √(80/3) 의 분모 3 이 다음 줄 4√15/3 의 분자로 들어갔음 (2021_03 해설 21번).
                # 분자 쪽 안쪽 분수는 absorb_inner_fractions 가 따로 넣는다.
                if above:
                    tight = [t for t in above if b.top - t.bot <= 1.25]
                    lim = min(t.top for t in tight) - 1
                    above = [t for t in above if t.cy >= lim]
                # 줄 간격이 좁으면 윗줄 글자가 1.25pt 안에 들어올 수 있음(2026_06 9번 'a²+4b' 의 4).
                # 진짜 분자는 그 높이에서 홀로 떨어진 덩어리 -> 가로선 범위 경계 4pt 안에 같은 줄 글자가 이어지면 제외.
                def continues_outside(t):
                    for u in toks:
                        if u is b or u is t or u.code == BAR or abs(u.cy - t.cy) >= 1.5 or in_span(u, b, 1.0):
                            continue
                        # 무시: 구조 기호/큰 괄호 조각(tex 없음·변환표 밖), 후보보다 작은 글자(지수)
                        # ((\frac{\sqrt2}{1+i})^2 의 지수 2, 큰 괄호 E07C/E102 옆의 \frac{1}{4}).
                        # 같은 크기 이웃은 그대로 셈: S_1 : S_2 의 아래첨자 1 과 2.
                        if not u.tex or u.tex.startswith("?") or (u.size and t.size and u.size < t.size * 0.85):
                            continue
                        # 큰 괄호 조각(E100~E105 대괄호, E07C~E081 괄호)은 이웃 글자가 아님: 정적분 계산
                        # [\frac{3}{4}x^4 …]_0^2 의 분자 3 이 왼쪽 '[' 윗조각 때문에 빠져 \overline{4} 가 되었음(고3 128곳)
                        if u.code in BIG_PIECES:
                            continue
                        # 후보보다 훨씬 큰 이웃(밑 글자)도 무시: 지수·첨자 속 작은 분수 k^{1/3}, 3^{1/2} 의 분자 1 이
                        # 밑 k·3 과 높이가 같아 분자에서 빠졌음 (2025_09_hs2 해설 13번, 2024_10_hs2 해설 22번)
                        if u.size and t.size and t.size < 5 and u.size > t.size * 1.2:
                            continue
                        # 사이에 큰 괄호가 있으면 괄호 밖 지수: (3^{1/2})^{x-2} 의 x 가 분자 1 과 높이가 같았음
                        # (2024_10_hs2 해설 22번)
                        lo_x, hi_x = (b.x1, u.x0) if u.x0 >= b.x1 else (u.x1, b.x0)
                        if any(w.tex in ("(", ")", "[", "]", "|") and w.size and t.size and w.size > t.size * 1.5
                               and lo_x - 0.5 <= w.cx <= hi_x + 0.5 for w in toks):
                            continue
                        if max(b.x0 - u.x1, u.x0 - b.x1) < 4:
                            return True
                    return False
                if above:
                    row_cys = {round(t.cy) for t in above}
                    bad = {cy for cy in row_cys if any(continues_outside(t) for t in above if round(t.cy) == cy)}
                    above = [t for t in above if round(t.cy) not in bad]
                below = [t for t in toks if t is not b and in_span(t, b) and b.cy - bar_gap(b) <= t.cy < b.cy + 14 and is_math_tok(t) and (t.cy < b.cy + 9 or t.code not in (BAR, SQRT))]
                if above or below:
                    # 흡수는 가로선에 붙은 핵심 영역에서만 시작 (분모는 +9pt 안). +14pt 까지 보면 다음 줄 분수의
                    # 분자가 들어와 그 분수까지 분모로 빨려 들어갔음 (2021_03 해설 1번 \frac{1}{\frac{415}{2}})
                    core_below = [t for t in below if t.cy < b.cy + 9]
                    deep = any(t.code in (BAR, SQRT) and t.cy > b.cy + 4 for t in below)
                    above, absorbed = absorb_inner_fractions(b, above, core_below)
                    if any(t.code == BAR for t in absorbed if t not in core_below):
                        extra = [t for t in below if deep and t not in absorbed]
                        below = absorbed + extra
                # 근호는 짝이 되는 가로선과 같은 쪽에 있어야 한다
                inv = {id(bb): ss for bb, ss in [(bb, paired[id(bb)]) for bb in bars if id(bb) in paired]}
                for side, other in ((above, below), (below, above)):
                    for t in list(other):
                        if t.code == SQRT:
                            mate = [bb for bb in bars if id(bb) in paired and paired[id(bb)] is t]
                            if mate and any(mate[0] is x for x in side):
                                other.remove(t)
                                side.append(t)
                # 분모 안에 중첩 구조(가로선·근호)가 없으면 분모는 가로선 바로 아래 한 줄뿐.
                # (넓은 범위 그대로 두면 다음 줄 '따라서 k=5' 가 분모로 빨려 들어감: 2024_10 해설 13번)
                if not any(t.code in (BAR, SQRT) and t.cy > b.cy + 4 for t in below):
                    below = [t for t in below if t.cy < b.cy + 9]
                if above and below:
                    gs.append(("frac", b, None, above + below))
                elif below:
                    below = [t for t in below if t.cy < b.cy + 9]
                    gs.append(("over", b, None, below))
                else:
                    gs.append(("bar?", b, None, []))
        for a in [t for t in toks if t.code == ARC]:
            # 여유 0.5pt: 2pt 로는 호 오른쪽의 '=' 까지 호 안으로 들어갔음 (\overset{\frown}{BF =})
            mem = [t for t in toks if t is not a and in_span(t, a, 0.5) and a.cy - 2 <= t.cy < a.cy + 16]
            gs.append(("arc", a, None, mem))
        for s in sqs:
            if not any(g[0] == "sqrt" and g[2] is s for g in gs):
                # 뚜껑 가로선이 글자로 없는 근호(선으로 그려짐, 2020_03 해설 21번 (√3+1)(√3-1)):
                # 바로 오른쪽에 붙은 숫자·문자 덩어리를 근호 안으로 본다.
                row = sorted([t for t in toks if t is not s and abs(t.cy - s.cy) < 3 and t.x0 >= s.x1 - 1.5],
                             key=lambda t: t.x0)
                mem, last = [], s.x1
                for t in row:
                    if t.x0 - last > 1.5 or not re.fullmatch(r"[0-9A-Za-z]", t.tex or ""):
                        break
                    mem.append(t)
                    last = t.x1
                gs.append(("sqrt~" if mem else "sqrt?", s, None, mem))
        return gs

    def root_index(s, consumed):
        r"""거듭제곱근 지표: 근호 기호 왼쪽 위에 붙은 작은 숫자·문자 (∛27 -> \sqrt[3]{27}).
        예전에는 지표가 근호 뒤 지수로 붙어 \sqrt{27}^{3} 이 되었음 (고2 수학Ⅰ 해설 44곳, 고1 은 없음).
        찾은 글자는 consumed 에 넣어 함께 소비한다."""
        idx = sorted([t for t in toks if t is not s and id(t) not in consumed and t.size and s.size
                      and t.size < s.size * 0.8 and re.fullmatch(r"[0-9a-z+\-]", t.tex or "")
                      and s.x0 - 3 <= t.x1 <= max(s.x0 + 3.5, s.x0 + 0.6 * (s.x1 - s.x0))
                      and t.bot <= s.cy + 1 and t.top >= s.top - 4],
                     key=lambda t: t.x0)
        if not idx:
            return ""
        # 여러 글자 지표(n+1)는 왼쪽·오른쪽으로 이어 붙은 같은 높이의 작은 글자까지 (문제지는 n 이 범위 밖이었음)
        grew = True
        while grew:
            grew = False
            for t in toks:
                if t is s or t in idx or id(t) in consumed or not t.size or t.size >= s.size * 0.8 \
                        or not re.fullmatch(r"[0-9a-z+\-]", t.tex or ""):
                    continue
                if any(abs(t.cy - u.cy) < 1.5 and (0 <= u.x0 - t.x1 < 1.5 or 0 <= t.x0 - u.x1 < 1.5) for u in idx) \
                        and t.x0 < s.x1:
                    idx.append(t)
                    grew = True
            idx.sort(key=lambda t: t.x0)
        for t in idx:
            consumed.add(id(t))
        return "[" + "".join(t.tex for t in idx) + "]"

    for _ in range(len(toks) + 5):    # 묶음마다 가로선/근호가 하나 이상 소비되므로 반드시 끝남 (60회 제한은 긴 해설에서 모자랐음)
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
            above = [t for t in mem if t.cy < b.cy - bar_gap(b)]
            below = [t for t in mem if t.cy >= b.cy - bar_gap(b)]
            tex = r"\frac{" + line_math(above, ctx) + "}{" + line_math(below, ctx) + "}"
            if any(t.code in (BAR, SQRT) for t in mem) and False:
                pass
            ref = above + below
        elif kind == "sqrt":
            tex = r"\sqrt" + root_index(s, consumed) + "{" + line_math(mem, ctx) + "}"
            if any(t.code == BAR and abs(t.cy - b.cy) < 14 and t is not b for t in toks if id(t) not in consumed and in_span(t, b, 0)):
                ctx.flag("근호 안에 분수가 있을 수 있음")
            ref = mem
        elif kind == "sqrt~":
            tex = r"\sqrt" + root_index(b, consumed) + "{" + line_math(mem, ctx) + "}"
            ctx.flag("뚜껑 없는 근호(오른쪽 글자로 추정)")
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
        if kind in ("over", "arc") and ref:
            # 선분/호 덩어리의 높이 = 글자 줄의 높이. (가로선 높이로 두면 뒤의 지수 AB̅² 가 아래첨자로 판정됨)
            node.cy = statistics.mean(t.cy for t in ref)
        toks = [t for t in toks if id(t) not in consumed] + [node]
    return toks


def seq_math(toks: list[Tok], ctx: Ctx) -> str:
    """한 줄의 수식 토큰들(x 순) -> LaTeX. 거듭제곱/아래첨자 처리."""
    toks = sorted(toks, key=lambda t: t.x0)
    if not toks:
        return ""
    # 첨자 판정 기준 크기: 괄호류는 뺀다. 큰 괄호(약 12pt)가 기준이 되면 보통 글자(8pt)가 전부 첨자로
    # 판정되어 줄이 '_{...}' 로 뒤엉켰음 (2020_03 해설 20번 'CP:(-1+√5)=(2-CP):2').
    # 적분 기호 ∫ 도 기준에서 뺀다: 기호가 커서 기준이 되면 적분 안의 식 전체가 ∫ 의 아래첨자로 들어갔음
    # ('\int_{0}^{2}_{|f(x)-g(x)|dx}': 고3 수학Ⅱ)
    DELIM = {"(", ")", "[", "]", r"\{", r"\}", "|", "{", "}", r"\int"}
    sizes = [round(t.size) for t in toks if t.size and t.size < 16 and t.tex not in DELIM]
    if not sizes:
        sizes = [round(t.size) for t in toks if t.size and t.size < 16]
    ref = max(sizes) if sizes else 11
    for t in toks:
        t.small = bool(t.size) and t.size < ref * 0.82 and t.tex != ""
    parts: list[str] = []
    prev_base = None
    i = 0
    while i < len(toks):
        t = toks[i]
        # 조합·순열의 왼쪽 아래첨자 ₅C₂, ₄P₃: 작은 숫자 바로 뒤에 큰 C/P 가 붙어 있고 숫자가 그보다 낮음
        # 단, 바로 왼쪽에 영문 글자가 붙어 있으면 그 글자의 아래첨자 (A₁C₁, O₁C: 2022_09 해설 26번)
        left = toks[i - 1] if i > 0 else None
        glued = (left is not None and len(left.tex) == 1 and left.tex.isascii() and left.tex.isalpha()
                 and not left.small and t.x0 - left.x1 < 1.5)
        # 고3 확률과 통계: 중복조합 ₃H₆, 중복순열 ₄Π₂, 첨자에 식 ₃₊₆₋₁C₆ 도 같은 방식
        if t.small and (t.tex.isdigit() or t.tex in ("n", "r")) and not glued:
            j = i
            while j < len(toks) and toks[j].small and (toks[j].tex.isdigit() or toks[j].tex in ("+", "-", "n", "r")):
                j += 1
            nxt = toks[j] if j < len(toks) else None
            if (nxt is not None and nxt.tex in ("C", "P", "H", "∏", r"\Pi", r"\prod") and not nxt.small
                    and nxt.x0 - toks[j - 1].x1 < 2.0 and t.cy > nxt.cy):
                base = r"\Pi" if nxt.tex in ("∏", r"\prod") else nxt.tex
                sub = " ".join(x.tex for x in toks[i:j]) if any(x.tex in "+-" for x in toks[i:j]) else "".join(x.tex for x in toks[i:j])
                parts.append("\x00{}_{" + sub + "}" + base)
                prev_base = nxt
                i = j + 1
                continue
        # 정적분 기호 ∫ 와 큰 대괄호 ']' 뒤 위·아래끝: 이어진 작은 글자들을 높이 차가 가장 큰 곳에서 위/아래로 나눈다.
        # (아래끝 '-3' 의 부호가 위끝 2 보다 왼쪽이라 '\int_{-}^{2}_{3}', ']' 윗조각 기준으로 위끝까지 '_' 가 되던 문제)
        if t.small and prev_base is not None and (prev_base.tex == r"\int" or prev_base.code == "E102"):
            j = i
            while j < len(toks) and toks[j].small:
                j += 1
            grp = toks[i:j]
            cys = sorted(g.cy for g in grp)
            gaps = [(cys[k + 1] - cys[k], k) for k in range(len(cys) - 1)]
            if gaps and max(gaps)[0] > 3:
                cut = cys[max(gaps)[1]]
                up = [g for g in grp if g.cy <= cut]
                lo = [g for g in grp if g.cy > cut]
                parts.append("_{" + seq_math(lo, ctx) + "}^{" + seq_math(up, ctx) + "}")
                i = j
                continue
        if t.small and prev_base is not None:
            kind = "^" if t.cy < prev_base.cy - 1.5 else "_"
            grp = [t]
            j = i + 1
            # 같은 쪽(위/아래) 글자, 또는 첨자 안의 더 작은 글자(지수 속 log 의 밑 ₂ 처럼 낮게 앉은 것)까지 한 묶음
            while j < len(toks) and toks[j].small and (("^" if toks[j].cy < prev_base.cy - 1.5 else "_") == kind
                                                        or (t.size and toks[j].size and toks[j].size < t.size * 0.82)):
                grp.append(toks[j])
                j += 1
            # 첨자 안에 더 작은 글자(지수 속 지수·첨자)가 있으면 한 번 더 조립: 2^{-2x^{2}}, 3^{\log_{3} b}
            # (예전: 그대로 이어 붙여 '2^{-2x2}', '3^{log3b}': 고2 수학Ⅰ). 크기 차이가 없으면 예전과 같이 붙인다.
            gs = [g.size for g in grp if g.size]
            if len(grp) > 1 and gs and min(gs) < max(gs) * 0.82:
                inner = TRIG.sub(lambda g: "\\" + g.group(1).replace(" ", "") + " ", seq_math(grp, ctx))
                parts.append(kind + "{" + inner + "}")
            else:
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


# l o g: 수학Ⅰ(고2) 해설·문제에 1178곳 ('l o g_{4} 2' -> '\log _{4} 2')
TRIG = re.compile(r"(?<![A-Za-z\\])(c o s|s i n|t a n|l o g)(?![A-Za-z])")


COND = re.compile(r"<|>|\\le|\\ge|=|\\ne|\\text|\\in|\\notin")


def _cases_row(row: str) -> str:
    """cases 한 행 'f(x)(x < k)' -> 'f(x) & (x < k)': 행 끝의 괄호 묶음이 조건(부등호·등호·글)일 때만."""
    r = row.rstrip()
    if "&" in r or not r.endswith(")"):
        return row
    depth = 0
    for i in range(len(r) - 1, -1, -1):
        if r[i] == ")":
            depth += 1
        elif r[i] == "(":
            depth -= 1
            if depth == 0:
                head, cond = r[:i].rstrip(), r[i:]
                if head and COND.search(cond) and not head.endswith(("\\left", "^", "_")):
                    return head + " & " + cond
                return row
    return row


def align_cases(m: str) -> str:
    r"""\begin{cases} 안의 각 행에 조건 정렬 '&' 를 넣는다 (2020_06·2020_09·2021_09_hs2 등 cases 다수)."""
    def fix(g):
        rows = re.split(r"\\\\", g.group(1))
        return r"\begin{cases} " + r" \\ ".join(_cases_row(x).strip() for x in rows) + r" \end{cases}"
    return re.sub(r"\\begin\{cases\}(.*?)\\end\{cases\}", fix, m)


def tidy(m: str) -> str:
    """수식 문자열의 군더더기 공백 정리 (렌더링 결과는 같음) + 삼각함수 이름 (c o s -> \\cos)"""
    m = align_cases(m)
    m = TRIG.sub(lambda g: "\\" + g.group(1).replace(" ", "") + " ", m)
    m = re.sub(r"\s*([()\[\],|])\s*", r"\1", m)
    m = re.sub(r"(^|[(\[,=<>])- ", r"\1-", m)
    m = re.sub(r"(?<=[A-Za-z0-9}]) ?\\,? ?(?=$)", "", m)
    # 숫자 뒤 단위: '170 c m' -> '170 \mathrm{cm}' (수식 끝, 지수 앞, 관계 기호 앞에서만; 24곳)
    m = re.sub(r"(\d) ([ckm]) ([mg])(?=$|\^| ?[=<>+\-,)])",
               lambda g: g.group(1) + r" \mathrm{" + g.group(2) + g.group(3) + "}"
               if (g.group(2) + g.group(3)) in ("cm", "km", "mm", "kg") else g.group(0), m)
    # 괄호 안 단위: '(c m^{2})' -> '(\mathrm{cm}^{2})' (2024_03 해설 18번 등 7곳)
    m = re.sub(r"\(c m(\^\{\d\})?\)", lambda g: r"(\mathrm{cm}" + (g.group(1) or "") + ")", m)
    # 한컴 글꼴 F000 은 선분 사이에선 평행(∥), 삼각형 사이에선 닮음(∽) — 같은 코드라 문맥으로 구분
    # (2021_03 해설 30번 △ADC∽△BEC, 2024_06 해설 ∆AMO∽∆ADB)
    m = re.sub(r"(\\triangle(?: ?[A-Z]){3}) ?\\parallel ?(?=\\triangle)", r"\1 \\sim ", m)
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
LINE_BREAK = "⁣"   # 단어 중간일 수도 있는 줄바꿈 자리 (mark_breaks=True 일 때만, 나중에 공백/붙임으로 바꿈)


def render_question(chars, ctx: Ctx, mark_breaks: bool = False) -> str:
    """mark_breaks=True: 앞 줄이 단 오른쪽 끝까지 차 있고 경계 양쪽이 한글이면 공백 대신 LINE_BREAK.
    (HWP 가 글자 단위로 줄을 나눠 '계산한|다.' 처럼 단어 중간에서 끊기는 곳)"""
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
                # 앞 글자 = 첨자보다 왼쪽에서 시작하는 글자. (오른쪽 끝 기준 +2pt 로는 S₁ 처럼 첨자가 글자 상자와
                # 2pt 넘게 겹칠 때 S 가 빠져, 첨자가 엉뚱한 줄로 갔음: 2020_06 해설 27번 'α_{11}')
                if x.x0 < s.x0:
                    d = abs(x.cy - s.cy) + max(0.0, s.x0 - x.x1) * 0.2
                    if d < bd and abs(x.cy - s.cy) < 12:
                        best, bd = ln, d
        # 같은 줄(높이 차 4pt 안)에 앞 글자가 없으면, 바로 오른쪽에 붙은 글자의 줄로 (줄 맨 앞 ₃C₁ 의 왼쪽 첨자
        # 3 이 아랫줄 한글 사이로 들어가 '$C = 3$ 위$3$의$1$각' 이 되던 문제: 2020_03_hs2 29번, 2021_03_hs2 18·21번)
        if best is None or bd >= 4:
            right = [(x, ln) for ln in lines for x in ln
                     if -0.5 <= x.x0 - s.x1 < 3 and abs(x.cy - s.cy) < 6 and not x.hangul]
            if right:
                best = min(right, key=lambda p: p[0].x0)[1]
        if best is None:    # 앞 글자가 없으면 높이가 가장 가까운 줄 (예전: 무조건 첫 줄)
            best = min(lines, key=lambda ln: min(abs(x.cy - s.cy) for x in ln))
        best.append(s)
    lines.sort(key=lambda ln: statistics.mean(x.cy for x in ln))
    # 단(왼/오른)이 섞인 줄은 이미 1단계에서 문항별로 나뉘어 있으므로 x 순서만 본다
    out_lines = []
    for ln in lines:
        ln.sort(key=lambda t: t.x0)
        out_lines.append(render_line(ln, ctx))
    if not mark_breaks:
        return " ".join(x for x in out_lines if x).strip()
    right = max(t.x1 for ln in lines for t in ln)
    res, prev = "", None
    for ln, s in zip(lines, out_lines):
        if not s:
            continue
        if res:
            # 꽉 찬 줄: 단 오른쪽 끝에서 한 글자(약 12pt) 안. 4pt 로는 굵은 머리줄 등이 빠졌음.
            full = max(t.x1 for t in prev) >= right - 12
            # 앞 줄 끝이 한글 또는 수식($), 다음 줄 시작이 한글 ('∠BAC|를' 처럼 수식 뒤 조사가 넘어간 경우 포함)
            hang = res[-1:] and ("가" <= res[-1] <= "힣" or res[-1] == "$") and "가" <= s[0] <= "힣"
            res += LINE_BREAK if (full and hang) else " "
        res += s
        prev = ln
    return res.strip()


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


def parse_item(number: int, tex: str, mc: bool | None = None):
    pts = None
    tex = re.split(r"[＊*※]\s*확인\s*사항", tex)[0].strip()   # 마지막 문항 뒤 '※ 확인 사항' 안내문 (11월·10월 회차)
    # 21번 옆 단 위의 '단답형' 머리말 상자 글자가 본문에 섞임 (28회 모두) -> 제거
    tex = re.sub(r"\s*단\s*답\s*형\s*", " ", tex).strip()
    # 빈칸 상자 '(가)' 의 괄호가 수식 경계와 섞임 -> \boxed{(가)}  (예: '$3 \times($가)' , '$=($가$)+ 1$', '(나$)\times')
    tex = re.sub(r"\(\$([가나다라마])\$\)", r"\\boxed{(\1)}", tex)
    tex = re.sub(r"\(\$([가나다라마])\)", r"\\boxed{(\1)}$", tex)
    tex = re.sub(r"\(([가나다라마])\$\)", r"$\\boxed{(\1)}", tex)
    m = re.search(r"\[\s*\$?\s*(\d)\s*\$?\s*점\s*\]", tex)
    if m:
        pts = int(m.group(1))
        tex = (tex[:m.start()] + tex[m.end():]).strip()
    choices = []
    stem = tex
    marks = list(CHOICE.finditer(tex))
    if (number <= 21 if mc is None else mc) and len(marks) == 5:
        stem = tex[:marks[0].start()].strip()
        for i, mk in enumerate(marks):
            end = marks[i + 1].start() if i + 1 < len(marks) else len(tex)
            choices.append(tex[mk.end():end].strip())
    return stem, choices, pts


STEM_OVERRIDES = Path(__file__).resolve().parents[1] / "data/ebsi/review/stem_overrides.jsonl"


def load_stem_overrides():
    """원본과 화면 대조로 고친 문제 본문·보기 (행렬·조립제법 등 글자 좌표로 복원이 안 되는 것). 같은 문항은 마지막 기록이 유효."""
    out = {}
    if STEM_OVERRIDES.exists():
        for l in open(STEM_OVERRIDES, encoding="utf-8"):
            if l.strip():
                r = json.loads(l)
                out[(r["exam"], r["number"])] = r
    return out


def process_pdf(pdf: Path):
    ck = _load_chunker()
    overrides = load_stem_overrides()
    # 그림(삽입 이미지) 위 라벨 글자는 본문에서 뺀다 (4단계: 15_ebsi_figures.py 가 그림 조각과 함께 따로 저장)
    qs = ck.assign_chars(pdf, drop_figure_labels=True)
    exam = ck.exam_name(pdf)
    import pdfplumber
    with pdfplumber.open(str(pdf)) as doc:
        set_eq_fonts(doc)             # 익명 글꼴(CIDFont+Fn) PDF 의 수식 글꼴 판정
    out = []
    for n in sorted(qs):
        ctx = Ctx()
        tex = render_question(qs[n]["chars"], ctx)
        stem, choices, pts = parse_item(n, tex, ck.is_mc(exam, n))
        reasons = list(ctx.reasons)
        if ck.is_mc(exam, n) and len(choices) != 5:
            reasons.append("객관식 보기 5개를 못 나눔")
        if re.search(r"\?[0-9A-F]{4}", tex):
            reasons.append("변환표에 없는 코드")
        if "$$" in tex:
            reasons.append("빈 수식")
        # 본문에서 뺀 그림 라벨(꼭짓점 이름·축·식 등)도 검색·참고용으로 LaTeX 로 남긴다(배치 순서는 보장 안 됨)
        labels = qs[n].get("figure_labels") or []
        fig_text = render_question(labels, Ctx()) if labels else ""
        ov = overrides.get((exam, n))
        src = "auto"
        if ov:
            stem = ov.get("stem_latex", stem)
            choices = ov.get("choices", choices)
            src = "manual"
            # 수동 기록은 원본 문항 이미지와 대조해 확정한 것이므로 자동 경고를 지움 (보기 개수만 다시 확인)
            reasons = [] if len(choices) == 5 or not ck.is_mc(exam, n) else ["객관식 보기 5개를 못 나눔"]
        out.append({"exam": exam, "number": n, "points": pts, "stem_latex": stem, "choices": choices,
                    "figure_text": fig_text, "stem_source": src,
                    "pages": sorted(qs[n]["pages"]), "needs_review": bool(reasons), "review_reasons": reasons})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", type=Path)
    ap.add_argument("--dir", type=Path)
    ap.add_argument("--out", type=Path, default=Path("data/ebsi/latex"))
    ap.add_argument("--show", nargs="*", type=int, help="화면에 보여 줄 문항 번호(--pdf 와 함께)")
    a = ap.parse_args()
    pdfs = [a.pdf] if a.pdf else _load_chunker().problem_pdfs(a.dir) if a.dir else []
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
