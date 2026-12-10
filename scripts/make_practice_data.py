r"""실습용 예시 데이터를 만든다: AI Hub '수학 교과 문제 풀이과정 데이터'와 같은 폴더·파일 이름·JSON 구조.
(비용·외부 쓰기 없음. 원본 AI Hub 글은 한 줄도 쓰지 않고, 단원별 틀에 숫자를 바꿔 문항을 만든다. 정답은 계산으로 정한다.)

    python scripts\make_practice_data.py                      # -> practice_data/aihub_sample/3.개방데이터/1.데이터/...
    python scripts\make_practice_data.py --out D:\연습\practice_data

만드는 것
    practice_data/aihub_sample/3.개방데이터/1.데이터/{Training,Validation}/
        01.원천데이터/TS_05.중학교_1학년_01.객관식.zip  ...   문항 이미지(PNG, 아래쪽에 정답·풀이가 찍혀 있음)
        02.라벨링데이터/TL_05.중학교_1학년_01.객관식.zip ...   라벨 JSON (raw_data_info / source_data_info / learning_data_info)
    단원 8개 x 20문항 = 160문항: 초3 E01, 초5 E25, 중1 M04·M10·M17·M22, 고1 U04·U12
    M17·M22 의 절반은 그림 문항(B): 좌표평면·평행선 그림을 그려 넣고 라벨에 그림 상자 좌표를 적는다.

연습용 결함 (책의 4·5·7장 규칙을 직접 확인하도록 정해진 자리에 일부러 넣음)
    문항 번호 i 를 10으로 나눈 나머지로 정한다.
    1 소문항 번호(중·고 '하시오. ② $..$', 초등 '보세요. 8 $..$')   2 정답 상자의 번호 빠짐(객관식)
    3 주관식 정답 앞 번호('③ $7$')   4 소수점 뒤 띄어쓰기(M04 '1. 5')   5 HTML 껍데기(U12 는 HTML 표)
    6 오답 상자 하나 빠짐 -> C        7 원본 문항 번호('03 다음 …', 초등 '46. …')
    8 해설 없음 (그림 문항은 3 자리도 해설 없음 -> 22번이 뺌)     9 수식 밖으로 밀린 숫자('$12+3$4') -> C
"""
from __future__ import annotations

import argparse
import io
import json
import random
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = Path("aihub_sample") / "3.개방데이터" / "1.데이터"
CIRCLED = "①②③④⑤"
DIFF = ["하", "하", "중", "중", "상"]
ZIP_TIME = (2024, 11, 14, 0, 0, 0)          # zip 안 파일 시각을 고정해 몇 번 만들어도 같은 바이트가 나오게
W = 900

# (단원, 학교, 학년, 학년 번호, 학교 약칭, 2022 코드·성취기준, 2015 코드)
UNITS = [
    ("E01", "초등학교", "3학년", "01", "초등", "[4수01-03] 세 자리 수의 덧셈과 뺄셈의 계산 원리를 이해하고 그 계산을 할 수 있다.", "[4수01-04]"),
    ("E25", "초등학교", "5학년", "03", "초등", "[6수01-01] 덧셈, 뺄셈, 곱셈, 나눗셈의 혼합 계산에서 계산하는 순서를 알고, 혼합 계산을 할 수 있다.", "[6수01-01]"),
    ("M04", "중학교", "1학년", "05", "중등", "[9수01-05] 정수와 유리수의 사칙계산의 원리를 이해하고, 그 계산을 할 수 있다.", "[9수01-05]"),
    ("M10", "중학교", "1학년", "05", "중등", "[9수02-04] 일차방정식을 풀 수 있고, 이를 활용하여 문제를 해결할 수 있다.", "[9수02-05]"),
    ("M17", "중학교", "1학년", "05", "중등", "[9수02-05] 순서쌍과 좌표를 이해하고, 그 편리함을 인식할 수 있다.", "[9수03-01]"),
    ("M22", "중학교", "1학년", "05", "중등", "[9수03-02] 평행선에서 동위각과 엇각의 성질을 이해하고 설명할 수 있다.", "[9수04-02]"),
    ("U04", "고등학교", "1학년", "08", "고등", "[10공수1-02-01] 복소수의 뜻과 성질을 설명하고, 사칙연산을 수행할 수 있다.", "[10수학01-05]"),
    ("U12", "고등학교", "1학년", "08", "고등", "[10공수2-03-01] 함수의 개념을 설명하고, 그 그래프를 이해한다.", "[10수학04-01]"),
]


# ================================================================ 문항 틀 (정답은 계산)
def cx(re_: int, im: int) -> str:
    """복소수 a+bi 를 정답 글자로: 5-2i, 3+i, -2i, 4"""
    if im == 0:
        return str(re_)
    i = "i" if abs(im) == 1 else f"{abs(im)}i"
    if re_ == 0:
        return ("-" if im < 0 else "") + i
    return f"{re_}{'-' if im < 0 else '+'}{i}"


def distinct(rng: random.Random, right, cands) -> list:
    """정답 + 서로 다른 오답 4개"""
    out = [right]
    for c in cands:
        if c not in out:
            out.append(c)
        if len(out) == 5:
            return out
    k = 1
    while len(out) < 5:
        v = (right if isinstance(right, int) else 0) + 10 * k
        if v not in out:
            out.append(v)
        k += 1
    return out


def q_e01(rng, d):
    a, b = rng.randint(120, 480), rng.randint(110, 399)
    if d == "하":
        a, b = 100 * rng.randint(1, 4) + 10 * rng.randint(1, 4) + rng.randint(1, 4), 100 * rng.randint(1, 4) + 10 * rng.randint(1, 4) + rng.randint(1, 4)
    if d == "중" or (d == "상" and rng.random() < 0.5):
        a, b = max(a, b) + 200, min(a, b)
        v, expr = a - b, f"{a}-{b}"
    else:
        v, expr = a + b, f"{a}+{b}"
    return "계산해 보세요.", expr, v, f"${expr}={v}$ 이므로 답은 ${v}$ 입니다.", [v + 10, v - 10, v + 100, v - 1]


def q_e25(rng, d):
    a, b, c = rng.randint(2, 30), rng.randint(2, 9), rng.randint(2, 9)
    if d == "하":
        v, expr = a + b * c, f"{a}+{b} \\times {c}"
        sol = f"곱셈을 먼저 하면 ${b} \\times {c}={b * c}$ 이므로 ${a}+{b * c}={v}$ 입니다."
    elif d == "중":
        e = rng.randint(1, (a + b) * c - 1)
        v, expr = (a + b) * c - e, f"({a}+{b}) \\times {c}-{e}"
        sol = f"괄호 안을 먼저 하면 ${a}+{b}={a + b}$, ${a + b} \\times {c}={(a + b) * c}$ 이므로 ${(a + b) * c}-{e}={v}$ 입니다."
    else:
        p = b * c * rng.randint(2, 6)
        v, expr = p // c + a, f"{p} \\div {c}+{a}"
        sol = f"나눗셈을 먼저 하면 ${p} \\div {c}={p // c}$ 이므로 ${p // c}+{a}={v}$ 입니다."
    return "계산해 보세요.", expr, v, sol, [v + 1, v - 2, v + 10, v * 2]


def q_m04(rng, d, decimal=False):
    if decimal:
        a, b = rng.randint(11, 29), rng.randint(5, 39)
        v = (b - a) / 10
        expr = f"(-{a // 10}.{a % 10})+{b // 10}.{b % 10}"
        vs = f"{v:g}"
        return ("다음을 계산하시오.", expr, vs, f"${expr}={vs}$", [f"{-v:g}", f"{v + 1:g}", f"{v - 1:g}", f"{(a + b) / 10:g}"])
    a, b, c = rng.randint(2, 12), rng.randint(2, 9), rng.randint(1, 15)
    if d == "하":
        v, expr = -a + c, f"(-{a})+{c}"
        sol = f"${expr}={v}$"
    elif d == "중":
        v, expr = a * b - c, f"(-{a}) \\times (-{b})-{c}"
        sol = f"$(-{a}) \\times (-{b})={a * b}$ 이므로 ${a * b}-{c}={v}$"
    else:
        e = b * rng.randint(2, 5)
        v, expr = -a * b + e // b, f"(-{a}) \\times {b}+{e} \\div {b}"
        sol = f"$(-{a}) \\times {b}=-{a * b}$, ${e} \\div {b}={e // b}$ 이므로 $-{a * b}+{e // b}={v}$"
    return "다음을 계산하시오.", expr, v, sol, [-v, v + 2, v - 2, v + 10]


def q_m10(rng, d):
    x = rng.randint(-6, 9) or 2
    if d == "하":
        a, b = rng.randint(2, 6), rng.randint(1, 15)
        expr, sol = f"{a}x+{b}={a * x + b}", f"${a}x={a * x + b}-{b}={a * x}$ 이므로 $x={x}$"
    elif d == "중":
        a, b = rng.randint(2, 7), rng.randint(1, 9)
        expr, sol = f"{a}x-{b}={a * x - b}", f"${a}x={a * x - b}+{b}={a * x}$ 이므로 $x={x}$"
    else:
        a, b, c = rng.randint(2, 5), rng.randint(1, 6), rng.randint(1, 3)
        r = a * (x - b) - c * x
        expr = f"{a}(x-{b})={c}x+{r}" if r >= 0 else f"{a}(x-{b})={c}x-{-r}"
        sol = f"괄호를 풀면 ${a}x-{a * b}={c}x{'+' if r >= 0 else '-'}{abs(r)}$, ${a - c}x={r + a * b}$ 이므로 $x={x}$"
    return "다음 일차방정식을 푸시오.", expr, f"x={x}", sol, [f"x={-x}", f"x={x + 1}", f"x={x - 1}", f"x={x + 2}"]


def q_m17_text(rng, d):
    a, b = rng.choice([-1, 1]) * rng.randint(1, 7), rng.choice([-1, 1]) * rng.randint(1, 7)
    names = ["제1사분면", "제2사분면", "제3사분면", "제4사분면", "어느 사분면에도 속하지 않는다"]
    k = 0 if a > 0 and b > 0 else 1 if a < 0 < b else 2 if a < 0 and b < 0 else 3
    sol = f"$x$ 좌표가 {'양수' if a > 0 else '음수'}, $y$ 좌표가 {'양수' if b > 0 else '음수'}이므로 {names[k]} 위의 점이다."
    return "다음 점은 몇 사분면 위의 점인가?", f"({a}, {b})", names[k], sol, [n for n in names if n != names[k]]


def q_m17_fig(rng, d):
    a, b = rng.choice([-1, 1]) * rng.randint(1, 4), rng.choice([-1, 1]) * rng.randint(1, 4)
    while abs(a) == abs(b):
        b = rng.choice([-1, 1]) * rng.randint(1, 4)
    v = f"({a}, {b})"
    sol = f"점 P 에서 $x$ 축에 내린 수선이 만나는 점의 눈금은 ${a}$, $y$ 축에 내린 수선이 만나는 점의 눈금은 ${b}$ 이므로 $P{v}$ 이다."
    return ("다음 좌표평면 위의 점 P 의 좌표는?", None, v, sol, [f"({b}, {a})", f"({-a}, {b})", f"({a}, {-b})", f"({-a}, {-b})"],
            {"kind": "coord", "p": (a, b)})


def q_m22_text(rng, d):
    t = rng.randint(30, 150)
    while t == 90:
        t = rng.randint(30, 150)
    sol = f"맞꼭지각의 크기는 서로 같으므로 ${t}^{{\\circ}}$ 이다."
    return (f"두 직선이 한 점에서 만날 때 생기는 한 각의 크기가 ${t}^{{\\circ}}$ 이다. 이 각의 맞꼭지각의 크기는?", None,
            f"{t}^{{\\circ}}", sol, [f"{180 - t}^{{\\circ}}", f"{t + 10}^{{\\circ}}", f"{t - 10}^{{\\circ}}", f"{abs(90 - t) + 5}^{{\\circ}}"])


def q_m22_fig(rng, d):
    t = rng.randint(40, 140)
    while t == 90:
        t = rng.randint(40, 140)
    same = rng.random() < 0.5
    v = t if same else 180 - t
    sol = (f"평행한 두 직선이 다른 한 직선과 만날 때 동위각의 크기는 같으므로 $\\angle x={t}^{{\\circ}}$ 이다." if same else
           f"동위각의 크기가 ${t}^{{\\circ}}$ 이고 한 직선이 이루는 각은 $180^{{\\circ}}$ 이므로 $\\angle x=180^{{\\circ}}-{t}^{{\\circ}}={v}^{{\\circ}}$ 이다.")
    return ("다음 그림에서 $l /\\!/ m$ 일 때, $\\angle x$ 의 크기는?", None, f"{v}^{{\\circ}}", sol,
            [f"{180 - v}^{{\\circ}}", f"{v + 10}^{{\\circ}}", f"{v - 10}^{{\\circ}}", f"{abs(90 - v) + 15}^{{\\circ}}"],
            {"kind": "parallel", "t": t, "same": same})


def q_u04(rng, d):
    a, b, c, e = rng.randint(1, 6), rng.randint(1, 6), rng.randint(1, 6), rng.randint(1, 6)
    if d == "하":
        re_, im = a + c, b - e
        expr = f"({a}+{b}i)+({c}-{e}i)"
        sol = f"실수부분끼리, 허수부분끼리 더하면 $({a}+{c})+({b}-{e})i={cx(re_, im)}$"
    elif d == "중":
        re_, im = a * c + b * e, b * c - a * e
        expr = f"({a}+{b}i)({c}-{e}i)"
        sol = f"전개하면 ${a * c}-{a * e}i+{b * c}i-{b * e}i^{{2}}$ 이고 $i^{{2}}=-1$ 이므로 ${cx(re_, im)}$"
    else:
        n, m = rng.randint(5, 20), rng.randint(5, 20)
        powers = [(1, 0), (0, 1), (-1, 0), (0, -1)]
        p, q = powers[n % 4], powers[m % 4]
        re_, im = p[0] + q[0], p[1] + q[1]
        expr = f"i^{{{n}}}+i^{{{m}}}"
        sol = f"$i^{{4}}=1$ 이므로 $i^{{{n}}}={cx(*p)}$, $i^{{{m}}}={cx(*q)}$ 이고 합은 ${cx(re_, im)}$"
    v = cx(re_, im)
    return "다음을 계산하시오.", expr, v, sol, [cx(re_, -im), cx(-re_, im), cx(re_ + 1, im), cx(re_, im + 1)]


def q_u12(rng, d, table=False):
    a, b = rng.randint(2, 6), rng.randint(-5, 9)
    fb = f"{a}x+{b}" if b >= 0 else f"{a}x-{-b}"
    if table:
        ys = [a * x + b for x in (1, 2, 3)]
        tab = ("<table><tr><td>$x$</td><td>1</td><td>2</td><td>3</td></tr>"
               f"<tr><td>$f(x)$</td><td>{ys[0]}</td><td>{ys[1]}</td><td>{ys[2]}</td></tr></table>")
        v = ys[1] + ys[2]
        return ("다음 표는 함수 $f$ 의 대응을 나타낸 것이다." + tab + " $f(2)+f(3)$ 의 값을 구하시오.", None, v,
                f"표에서 $f(2)={ys[1]}$, $f(3)={ys[2]}$ 이므로 ${ys[1]}+{ys[2]}={v}$", [v + 1, v - 1, ys[0] + ys[1], v + a])
    k = rng.randint(-3, 5)
    if d in ("하", "중"):
        v = a * k + b
        return (f"함수 $f(x)={fb}$ 에 대하여 $f({k})$ 의 값을 구하시오.", None, v,
                f"$f({k})={a} \\times ({k}){'+' if b >= 0 else '-'}{abs(b)}={v}$", [v + a, v - a, -v, v + 1])
    c, e = rng.randint(2, 4), rng.randint(1, 5)
    fk = a * k + b
    v = c * fk + e
    return (f"두 함수 $f(x)={fb}$, $g(x)={c}x+{e}$ 에 대하여 $(g \\circ f)({k})$ 의 값을 구하시오.", None, v,
            f"$f({k})={fk}$ 이므로 $(g \\circ f)({k})=g({fk})={c} \\times ({fk})+{e}={v}$", [v + c, fk, c * k + e, v - 1])


# ================================================================ 문항 160개
def make_questions(seed: int) -> list[dict]:
    rng = random.Random(seed)
    qs = []
    serial = {}
    for unit, school, grade, gno, short, std22, std15 in UNITS:
        for i in range(20):
            d = DIFF[i % 5]
            mc = i % 2 == 0 or unit in ("M17", "M22")
            fig = None
            if unit == "E01":
                instr, expr, v, sol, wrong = q_e01(rng, d)
            elif unit == "E25":
                instr, expr, v, sol, wrong = q_e25(rng, d)
            elif unit == "M04":
                instr, expr, v, sol, wrong = q_m04(rng, d, decimal=(i % 10 == 4))
            elif unit == "M10":
                instr, expr, v, sol, wrong = q_m10(rng, d)
            elif unit == "M17":
                instr, expr, v, sol, wrong, *f = (q_m17_fig if i % 2 else q_m17_text)(rng, d)
                fig = f[0] if f else None
            elif unit == "M22":
                instr, expr, v, sol, wrong, *f = (q_m22_fig if i % 2 else q_m22_text)(rng, d)
                fig = f[0] if f else None
            elif unit == "U04":
                instr, expr, v, sol, wrong = q_u04(rng, d)
            else:
                instr, expr, v, sol, wrong = q_u12(rng, d, table=(i % 10 == 5))
            serial[short, grade] = serial.get((short, grade), 0) + 1
            ref = f"EX_{short}_{grade[0]}_{serial[short, grade]:06d}"
            choices = [str(x) for x in distinct(rng, v, wrong)] if mc else None
            idx = None
            if mc:
                right = choices[0]
                rest = choices[1:]
                rng.shuffle(rest)
                idx = rng.randint(1, 5)
                choices = rest[:idx - 1] + [right] + rest[idx - 1:]
            qs.append({"ref": ref, "unit": unit, "school": school, "grade": grade, "gno": gno, "short": short,
                       "std22": std22, "std15": std15, "diff": d, "mc": mc, "instr": instr, "expr": expr,
                       "answer": str(v), "choices": choices, "index": idx, "solution": sol, "figure": fig,
                       "defect": i % 10, "split": "V" if i % 5 == 4 else "T"})
    return qs


def money(s: str) -> str:
    """보기·정답 글자: 수식이면 $..$ 로 감싸고, 이미 $ 가 있거나 한글 낱말('제1사분면')이면 그대로"""
    return s if ("$" in s or any("가" <= ch <= "힣" for ch in s)) else f"${s}$"


# ================================================================ 라벨 JSON + 원천 PNG
def stem_text(q: dict) -> str:
    instr, expr, k = q["instr"], q["expr"], q["defect"]
    elem = q["school"] == "초등학교"
    body = f"{instr} ${expr}$" if expr else instr
    if k == 1 and expr:                                 # 소문항 번호
        body = f"{instr} 8 ${expr}$" if elem else f"{instr} ② ${expr}$"
    elif k == 4 and q["unit"] == "M04":                 # 소수점 뒤 띄어쓰기
        body = body.replace(".", ". ").replace("시오. ", "시오.")
    elif k == 5 and q["unit"] != "U12":                 # HTML 껍데기
        body = f"<div>{body}</div>"
    elif k == 7:                                        # 원본 문항 번호
        body = ("46. " if elem else "03 ") + body if (elem or body.startswith("다음")) else body
    elif k == 9 and expr:                               # 수식 밖으로 밀린 숫자
        body = f"{instr} ${expr}$4"
    return body


def fonts():
    from PIL import ImageFont
    for f in ("C:/Windows/Fonts/malgun.ttf", "/usr/share/fonts/truetype/nanum/NanumGothic.ttf"):
        if Path(f).exists():
            return ImageFont.truetype(f, 22), ImageFont.truetype(f, 18)
    d = ImageFont.load_default()
    return d, d


def draw_figure(dr, fig: dict, x0: int, y0: int, font) -> None:
    S = 300
    if fig["kind"] == "coord":
        u = S // 10
        cxp, cyp = x0 + S // 2, y0 + S // 2
        for k in range(-5, 6):
            dr.line([(cxp + k * u, y0), (cxp + k * u, y0 + S)], fill=(220, 220, 220))
            dr.line([(x0, cyp + k * u), (x0 + S, cyp + k * u)], fill=(220, 220, 220))
        dr.line([(x0, cyp), (x0 + S, cyp)], fill=(0, 0, 0), width=2)
        dr.line([(cxp, y0), (cxp, y0 + S)], fill=(0, 0, 0), width=2)
        dr.text((x0 + S - 14, cyp + 4), "x", fill=(0, 0, 0), font=font)
        dr.text((cxp + 6, y0), "y", fill=(0, 0, 0), font=font)
        dr.text((cxp + 4, cyp + 2), "O", fill=(0, 0, 0), font=font)
        a, b = fig["p"]
        px, py = cxp + a * u, cyp - b * u
        dr.ellipse([px - 5, py - 5, px + 5, py + 5], fill=(200, 0, 0))
        dr.text((px + 7, py - 24), "P", fill=(200, 0, 0), font=font)
    else:
        t, same = fig["t"], fig["same"]
        for yy, name in ((y0 + 80, "l"), (y0 + 220, "m")):
            dr.line([(x0, yy), (x0 + S, yy)], fill=(0, 0, 0), width=2)
            dr.text((x0 + S - 18, yy - 26), name, fill=(0, 0, 0), font=font)
        dr.line([(x0 + 80, y0 + S - 10), (x0 + 220, y0 + 10)], fill=(0, 0, 0), width=2)
        dr.text((x0 + 172, y0 + 50), f"{t}°", fill=(0, 0, 160), font=font)
        dr.text((x0 + (152 if same else 96), y0 + (188 if same else 228)), "x", fill=(200, 0, 0), font=font)


def plain(s: str) -> str:
    """이미지에 찍을 글자: LaTeX 명령을 기호로 ('63^{\\circ}' -> '63°', '\\times' -> '×')"""
    for a, b in (("^{\\circ}", "°"), ("\\times", "×"), ("\\div", "÷"), ("\\angle ", "∠"), ("\\angle", "∠"),
                 ("/\\!/", "//"), ("\\circ", "∘"), ("^{2}", "²"), ("$", ""), ("<table>", " "), ("</table>", " ")):
        s = s.replace(a, b)
    s = s.replace("</td><td>", " | ").replace("<tr><td>", "[").replace("</td></tr>", "] ")
    return s.replace("{", "").replace("}", "")


def render(q: dict, stem: str, boxes: dict) -> bytes:
    """원천 이미지: 위에서부터 지문, 그림, 보기, 그리고 맨 아래 정답·풀이. boxes 에 각 부분의 좌표를 채운다."""
    from PIL import Image, ImageDraw
    big, small = fonts()
    H = 260 + (320 if q["figure"] else 0) + (60 if q["mc"] else 0)
    im = Image.new("RGB", (W, H), "white")
    dr = ImageDraw.Draw(im)
    y = 16
    dr.text((20, y), plain(stem)[:70], fill=(0, 0, 0), font=big)
    boxes["stem"] = [10.0, float(y - 6), float(W - 10), float(y + 40)]
    y += 56
    if q["figure"]:
        draw_figure(dr, q["figure"], 40, y, small)
        boxes["figure"] = [40.0, float(y), 340.0, float(y + 300)]
        y += 320
    if q["mc"]:
        cw = (W - 40) // 5
        boxes["choices"] = []
        for k, c in enumerate(q["choices"]):
            dr.text((20 + k * cw, y), f"{CIRCLED[k]} {plain(c)}"[:22], fill=(0, 0, 0), font=small)
            boxes["choices"].append([float(16 + k * cw), float(y - 4), float(16 + (k + 1) * cw - 8), float(y + 30)])
        y += 60
    dr.line([(10, y), (W - 10, y)], fill=(160, 160, 160))
    y += 14
    ans = CIRCLED[q["index"] - 1] if q["mc"] else q["answer"]
    dr.text((20, y), f"정답 {plain(ans)}", fill=(200, 0, 0), font=big)
    boxes["answer"] = [10.0, float(y - 4), 400.0, float(y + 36)]
    y += 50
    dr.text((20, y), ("풀이 " + plain(q["solution"]))[:80], fill=(60, 60, 60), font=small)
    boxes["solution"] = [10.0, float(y - 4), float(W - 10), float(y + 60)]
    buf = io.BytesIO()
    im.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def label(q: dict, boxes: dict) -> dict:
    k = q["defect"]

    def box(text: str, bb: list) -> dict:
        return {"Type": "Bounding_Box", "Type_value": [bb], "text_description": text}

    blocks = [{"class_num": 1, "class_name": "문항(텍스트)", "class_info_list": [box(stem_text(q), boxes["stem"])]}]
    if q["figure"]:
        desc = ("좌표평면 위에 눈금이 그려져 있고 한 점 P 가 표시된 그림" if q["figure"]["kind"] == "coord"
                else "평행한 두 직선 l, m 과 이 두 직선을 가로지르는 한 직선이 만드는 각을 나타낸 그림")
        blocks.append({"class_num": 1, "class_name": "문항(이미지)", "class_info_list": [box(desc, boxes["figure"])]})
    if q["mc"]:
        r = q["index"] - 1
        right_text = f"{CIRCLED[r]} {money(q['choices'][r])}"
        if k == 2:                                      # 정답 상자에 번호가 빠짐
            right_text = money(q["choices"][r])
        wrong = [(j, f"{CIRCLED[j]} {money(c)}") for j, c in enumerate(q["choices"]) if j != r]
        if k == 6:                                      # 오답 상자 하나 빠짐
            wrong = wrong[:-1]
        pairs = [wrong[i:i + 2] for i in range(0, len(wrong), 2)]
        wboxes = [box(" ".join(t for _, t in p), [boxes["choices"][p[0][0]][0], boxes["choices"][p[0][0]][1],
                                                     boxes["choices"][p[-1][0]][2], boxes["choices"][p[-1][0]][3]]) for p in pairs]
        blocks.append({"class_num": 1, "class_name": "정답(텍스트)", "class_info_list": [box(right_text, boxes["choices"][r])]})
        blocks.append({"class_num": len(wboxes), "class_name": "오답(텍스트)", "class_info_list": wboxes})
    else:
        a = money(q["answer"])
        blocks.append({"class_num": 1, "class_name": "정답(텍스트)",
                       "class_info_list": [box(("③ " + a) if k == 3 else a, boxes["answer"])]})
    if k != 8 and not (k == 3 and q["figure"]):         # 해설 없음 (그림 문항은 3번 자리도: 22번이 빼는 연습)
        blocks.append({"class_num": 1, "class_name": "해설(텍스트)", "class_info_list": [box(q["solution"], boxes["solution"])]})
    return {
        "raw_data_info": {"raw_data_name": f"example-{q['ref']}", "date": "2024-11-14", "publisher": "예시 데이터(실습용)",
                          "publication_year": "2026-12-09", "school": q["school"], "grade": q["grade"], "semester": "1학기",
                          "subject": "수학", "revision_year": "2015"},
        "source_data_info": {"source_data_name": q["ref"], "2009_achievement_standard": [" "],
                             "2015_achievement_standard": [q["std15"] + " (예시)"],
                             "2022_achievement_standard": [q["std22"]],
                             "level_of_difficulty": q["diff"], "types_of_problems": "객관식" if q["mc"] else "주관식"},
        "learning_data_info": blocks,
    }


def zip_name(q: dict, kind: str) -> str:
    t = "01.객관식" if q["mc"] else "02.주관식"
    return f"{q['split']}{kind}_{q['gno']}.{q['school']}_{q['grade']}_{t}.zip"


def write_zip(path: Path, members: list[tuple[str, bytes]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in sorted(members):
            info = zipfile.ZipInfo(name, ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, data)


def build(out: Path, seed: int = 2022) -> dict:
    """예시 데이터를 out 아래에 만들고 {source_ref: {"index": 객관식 정답 번호, "answer": 정답}} 을 돌려준다."""
    labels: dict[Path, list] = {}
    raws: dict[Path, list] = {}
    key = {}
    for q in make_questions(seed):
        boxes: dict = {}
        clean = f"{q['instr']} ${q['expr']}$" if q["expr"] else q["instr"]     # 원천 이미지는 결함 없는 지문
        png = render(q, clean, boxes)
        lab = label(q, boxes)
        split = "Training" if q["split"] == "T" else "Validation"
        base = out / DATA / split
        labels.setdefault(base / "02.라벨링데이터" / zip_name(q, "L"), []).append(
            (q["ref"] + ".json", json.dumps(lab, ensure_ascii=False, indent=1).encode("utf-8")))
        raws.setdefault(base / "01.원천데이터" / zip_name(q, "S"), []).append((q["ref"] + ".png", png))
        key[q["ref"]] = {"index": q["index"], "answer": q["answer"], "unit": q["unit"], "defect": q["defect"]}
    for p, m in {**labels, **raws}.items():
        write_zip(p, m)
    return key


def main() -> None:
    ap = argparse.ArgumentParser(description="실습용 예시 데이터(AI Hub 구조) 만들기")
    ap.add_argument("--out", type=Path, default=ROOT / "practice_data")
    ap.add_argument("--seed", type=int, default=2022)
    a = ap.parse_args()
    key = build(a.out, a.seed)
    n = len(list((a.out / DATA).rglob("*.zip")))
    print(f"예시 문항 {len(key)}개, zip {n}개 -> {a.out / DATA}")


if __name__ == "__main__":
    main()
