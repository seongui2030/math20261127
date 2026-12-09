r"""AI Hub 정제 결과(aihub_A.jsonl)에 점검 보정을 적용해 DB 갱신용 파일을 만든다. (비용·외부 쓰기 없음)

    python scripts\21_aihub_fix.py            # -> data/aihub_normalized/aihub_A_fixed.jsonl + 요약
    python scripts\21_aihub_fix.py --list sub  # 규칙으로 고친 소문항 번호 목록 보기

입력
    data/aihub_normalized/aihub_A.jsonl                    04 정제 결과 (그대로 두고 읽기만 함)
    data/aihub_normalized/review/aihub_overrides.jsonl     문항별 손 보정 (나중 줄 우선, 필드별 덮어쓰기)
        {"source_ref", "stem_md"?, "choices"?, "answer"?, "accepted_answers"?, "solution_md"?,
         "stem_subs"?: [[old, new]], "choice_set"?: [[번호, 새 보기]],
         "solution_from_raw"?: true, "solution_subs"?: [[old, new]],
         "exclude"?: "사유", "keep_circled"?: true, "note"}
        덮어쓰기 파일은 python tools/review/aihub_ov_all.py 로 다시 만든다 (aihub_ov_batch*.py 순서대로).
규칙 (보정 전·후를 source_meta.fix 에 남김)
    R1 지문 끝 소문항 번호: 원본의 여러 소문항을 한 문항으로 쪼갤 때 남은 번호 하나
       ("다음을 계산하시오. ② $…$", "② $a=2$ 일 때 …") -> 번호만 지움. 지문에 원문자가 딱 하나이고
       지시문 바로 뒤나 맨 앞에 있을 때만. keep_circled 로 끌 수 있음.
    R2 주관식 정답 앞 소문항 번호 / R3 지문 속 ①~⑤ 보기형 주관식 -> 객관식 / R4 소문항 답 묶음 제외
    R5 보기의 $ 짝·표 조각 찌꺼기 / R6 지문 맨 앞 원본 문항 번호('03 다음 …')
출력
    data/aihub_normalized/aihub_A_fixed.jsonl   exclude 된 문항은 빠짐 -> 07 로 퇴역 처리
DB 반영 (사용자가 직접)
    python scripts\06_load_supabase.py --file data\aihub_normalized\aihub_A_fixed.jsonl --refresh --with-solution --dry-run
    python scripts\07_retire_missing.py --file data\aihub_normalized\aihub_A_fixed.jsonl          (미리보기 후 --apply)
"""
from __future__ import annotations
import argparse, json, re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data/aihub_normalized/aihub_A.jsonl"
OV = ROOT / "data/aihub_normalized/review/aihub_overrides.jsonl"
OUT = ROOT / "data/aihub_normalized/aihub_A_fixed.jsonl"
C = "①②③④⑤⑥⑦⑧⑨⑩"
INSTR = r"(?:시오|여라|하라|보자)\s*\.?|\?|\|\s|</table>"
R1_AFTER = re.compile(rf"({INSTR})\s*(\$?)\s*[{C}]\s*(?:\\;|\\,)?\s*")
R1_START = re.compile(rf"^\s*(\$?)\s*[{C}]\s*")
LABEL = re.compile(rf"^\s*[{C}]\s*")
# R6 지문 맨 앞의 원본 문항 번호 ('03 다음은 …', '3-1 다음 …', '$1-1$ 다음 …')
STEM_NO = re.compile(r"^\s*(?:\d{1,3}(?:-\d)?|\$\d-\d\$)\.?\s+(?=(?:다음|아래|위|오른쪽|왼쪽|그림|표)\S*)")


# ---- --strict (초등): 의심 문항은 고치지 않고 넉넉히 뺀다 (해설은 100% 정확해야 함) ----
SYMBOL_LABEL = re.compile(r"^\s*([㉠-㉧])\s+(\S.*)$")
STRICT_STEM_NO = re.compile(r"^\s*\d{1,3}\.\s+(?=[가-힣(\[$])")          # '46. 연우네 학교 …' 의 원본 번호
_UNIT_TAIL = re.compile(r"(?:\\mathrm\{~?[^}]*\}|개|명|cm|mm|km|m|mL|L|kg|g|t|°|\^\{\\circ\}|장|원|권|자루|시간|분|초"
                        r"|번|배|살|쪽|%|\s)+$")
_BROKEN_CHOICE = re.compile(r"^[①-⑤]\s*\}|\\\\\s*\\text\s*\{\s*$|\\end\{array\}\$?\s*$")
_MATH_SPAN = re.compile(r"\$[^$]+\$|\\\[.*?\\\]", re.S)
# S5 깨진 글자: ㄱ·ㄴ 이 \neg·\llcorner 로, ㉡ 이 Ⓛ 로 인식된 것 / 수식 안 HTML 기호 / 숫자 1 이 영문 I 로 인식된 것('I75개')
_BAD_GLYPH = re.compile(r"\\neg|\\llcorner|\\lrcorner|[Ⓐ-ⓩ]")
_LATIN_I_DIGIT = re.compile(r"(?<![A-Za-z\\])I\d")
_ENDS_WITH_OP = re.compile(r"(?:[-+=×÷]|\\div|\\times)\s*\$\s*$")


def _numbers(text: str) -> list[str]:
    return re.findall(r"\d+(?:\.\d+)?", text)


# ---- S9 해설 속 등식 검산: 'a = b = c' 를 분수로 계산해 서로 다르면 해설이 틀린 것 ----
_TOK = re.compile(r"\s*(\\frac|\\times|\\div|×|÷|\d+(?:\.\d+)?|[-+(){}])")


def eval_latex(expr: str):
    """초등 계산식(정수·소수·분수·대분수·+ - × ÷ 괄호)만 Fraction 으로 계산. 그 밖의 글자가 있으면 None."""
    from fractions import Fraction
    s = re.sub(r"\\left|\\right|\\,|\\;|\\!|\\quad", " ", expr).replace("−", "-").strip()
    toks, i = [], 0
    while i < len(s):
        if s[i].isspace():
            i += 1
            continue
        m = _TOK.match(s, i)
        if not m:
            return None
        toks.append(m.group(1))
        i = m.end()
    if not toks:
        return None
    pos = 0

    def peek():
        return toks[pos] if pos < len(toks) else None

    def take(t=None):
        nonlocal pos
        tok = peek()
        if tok is None or (t is not None and tok != t):
            raise ValueError
        pos += 1
        return tok

    def group():
        take("{")
        v = expr_()
        take("}")
        return v

    def atom():
        tok = peek()
        if tok == "\\frac":
            take()
            return group() / group()
        if tok == "(":
            take()
            v = expr_()
            take(")")
            return v
        if tok == "{":
            return group()
        if tok and re.fullmatch(r"\d+(?:\.\d+)?", tok):
            take()
            v = Fraction(tok)
            if peek() == "\\frac":                     # 대분수 '2 \frac{3}{7}'
                take()
                v += group() / group()
            return v
        raise ValueError

    def unary():
        if peek() == "-":
            take()
            return -unary()
        return atom()

    def term():
        v = unary()
        while peek() in ("\\times", "×", "\\div", "÷"):
            op = take()
            w = unary()
            v = v * w if op in ("\\times", "×") else v / w
        return v

    def expr_():
        v = term()
        while peek() in ("+", "-"):
            op = take()
            w = term()
            v = v + w if op == "+" else v - w
        return v

    try:
        v = expr_()
        return v if pos == len(toks) else None
    except (ValueError, ZeroDivisionError):
        return None


def wrong_equality(sol: str) -> str | None:
    """해설의 수식마다 '=' 로 이어진 칸을 계산해 값이 다른 칸이 있으면 그 수식을 돌려준다."""
    for m in _MATH_SPAN.findall(sol):
        body = m.strip("$").removeprefix("\\[").removesuffix("\\]")
        body = re.sub(r"\\(?:begin|end)\{[^}]*\}(?:\{[^}]*\})?", " ", body).replace("&", " ")
        # 줄(\\)마다 다른 식. 단 '= …' 로 시작하는 줄은 앞 줄 등식의 이어짐
        lines: list[str] = []
        for ln in body.split("\\\\"):
            if lines and ln.strip().startswith("="):
                lines[-1] += " " + ln
            else:
                lines.append(ln)
        for ln in lines:
            for chain in _CHAIN_SEP.split(ln):
                vals = [eval_latex(p) for p in chain.split("=")]
                for a, b in zip(vals, vals[1:]):          # 이웃한 두 칸이 모두 계산되는데 값이 다르면 오류
                    if a is not None and b is not None and a != b:
                        return chain.strip()
    return None


_CHAIN_SEP = re.compile(r",|;|\\Rightarrow|\\rightarrow|\\therefore|\\qquad|\\quad|\\lt|\\gt|\\leq?|\\geq?|\\neq|\\cdot(?!s)"
                        r"|[<>≠≤≥]|\\text\s*\{[^}]*\}")   # \cdots 는 나머지('15 \cdots 5')라 끊지 않음 -> 계산 불가로 건너뜀


def _strict_norm(s: str) -> str:
    """해설 속 정답 찾기용: 공백·$·중괄호·간격 명령·단위 글꼴 표기를 지워 '7 \\mathrm{~L}' 과 '7L' 을 같게 본다."""
    s = re.sub(r"\\(?:left|right|quad|qquad|,|;|!)", "", s or "")
    s = re.sub(r"\\mathrm\{~?([^}]*)\}", r"\1", s)
    s = s.replace("\\dfrac", "\\frac").replace("\\tfrac", "\\frac").replace("~", "")
    return re.sub(r"[\s${}]", "", s)


def strict_check(r: dict) -> str | None:
    """초등 자동 점검. 문제가 있으면 제외 사유(S1~S4), 없으면 None.
    S1 해설 없음 / S2 지문·보기·해설의 $ 짝이 안 맞음(화면에서 수식이 깨짐) /
    S3 주관식 정답이 해설에 나오지 않음(해설이 다른 소문항을 풀었거나, 틀렸거나, 답을 말하지 않음).
       숫자 정답은 단위 표기를 지운 값, 기호·낱말 정답('㉠, ㉤', '야구')은 쉼표로 나눈 조각이 모두 해설에 있어야 함 /
    S4 보기에 수식 찌꺼기"""
    sol = (r.get("solution_md") or "").strip()
    if not sol:
        return "S1 해설 없음"
    for name, text in [("지문", r.get("stem_md") or ""), ("해설", sol)] + [("보기", c) for c in r.get("choices") or []]:
        if text.replace("\\$", "").count("$") % 2:
            return f"S2 {name}의 $ 짝이 안 맞음"
    if "\\begin" in str(r.get("answer") or ""):
        return "S8 정답이 여러 줄 수식"
    if r.get("qtype") == "short_answer":
        ans = str(r.get("answer") or "")
        nsol = _strict_norm(sol)
        core = _strict_norm(_UNIT_TAIL.sub("", SYMBOL_LABEL.sub(r"\2", ans)))
        if re.search(r"\d", core):
            ok = core in nsol
        else:
            pieces = [_strict_norm(p) for p in re.split(r"[,，]", ans)]
            ok = all(p in nsol for p in pieces if p)
        if not ok:
            return "S3 정답이 해설에 나오지 않음"
    if any(_BROKEN_CHOICE.search(c) and "\\begin" not in c for c in r.get("choices") or []):
        return "S4 보기에 수식 찌꺼기"
    stem = r.get("stem_md") or ""
    texts = [stem, sol] + list(r.get("choices") or [])
    if any(_BAD_GLYPH.search(t) or _LATIN_I_DIGIT.search(t) for t in texts) \
            or any("&" in m for t in texts for m in _MATH_SPAN.findall(t)):
        return "S5 깨진 글자(인식 오류)"
    if _ENDS_WITH_OP.search(stem.rstrip()):
        return "S6 지문 수식이 연산자로 끝남(기호 빠짐)"
    stem_nums = [n for m in _MATH_SPAN.findall(stem) for n in _numbers(m)]
    big = [n for n in stem_nums if len(n) >= 2] or stem_nums
    sol_nums = set(_numbers(sol))
    if big and not any(n in sol_nums for n in big):
        return "S7 지문의 수가 해설에 하나도 없음(다른 문제의 해설)"
    needs_fig = bool((r.get("source_meta") or {}).get("needs_figure"))
    if (r.get("qtype") == "short_answer" and "다음" in stem and not needs_fig
            and not _MATH_SPAN.search(stem) and "|" not in stem and "<table" not in stem):
        return "S7 '다음 …' 문항인데 지문에 자료가 없음"
    if wrong_equality(sol):
        return "S9 해설 속 등식의 값이 서로 다름(계산 오류)"
    return None


_LEFT_SEP = re.compile(r"((?:요|오|라)\.\s*)(\d{1,2})\s+(\$\s*\d)")      # '계산해 보세요. 8 $678-353$'
_LEFT_GLUED = re.compile(r"((?:요|오|라)\.\s*\$\s*)(\d)(\d{2,})")       # '계산해 보세요. $8342+146$' (해설은 342)


def rule_leftover_number(r: dict) -> bool:
    """R1b (--strict) 원본의 소문항 번호가 지문 수식 앞에 남은 것을 지운다.
    ① 지시문 뒤 '8 $678-353$' 처럼 수식 앞에 따로 있는 1~2자리 수가 해설의 수에 없으면 번호로 보고 지움
    ② '$8342+146$' 처럼 수식 첫 수에서 앞 한 자리를 뗀 수(342)가 해설 첫 수와 같고, 붙은 채(8342)로는 해설에 없으면 지움"""
    stem, sol = r.get("stem_md") or "", r.get("solution_md") or ""
    nums = set(_numbers(sol))
    m = _LEFT_SEP.search(stem)
    if m and m.group(2) not in nums:
        r["stem_md"] = stem[:m.start()] + m.group(1) + m.group(3) + stem[m.end():]
        return True
    m = _LEFT_GLUED.search(stem)
    first = re.search(r"\d{2,}", sol)
    if m and first and first.group(0) == m.group(3) and (m.group(2) + m.group(3)) not in nums:
        r["stem_md"] = stem[:m.start()] + m.group(1) + m.group(3) + stem[m.end():]
        return True
    return False


def rule_symbol_answer(r: dict) -> bool:
    """R7 (--strict) 주관식 정답 정리.
    끝에 남은 쉼표('이등변삼각형,')를 지우고, '㉡ 11 \\frac{1}{3}' 처럼 기호와 값이 함께 있으면 기호만·값만 써도 맞게 허용 답에 더한다."""
    if r.get("qtype") != "short_answer":
        return False
    changed = False
    ans = str(r.get("answer") or "")
    if re.search(r"[,，]\s*$", ans):
        r["answer"] = re.sub(r"[,，]\s*$", "", ans)
        r["accepted_answers"] = list(dict.fromkeys([r["answer"], r["answer"].replace(" ", "")] +
                                                   [re.sub(r"[,，]\s*$", "", x) for x in r.get("accepted_answers") or []]))
        changed = True
    num = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([가-힣]{1,3}|%)\s*", str(r.get("answer") or ""))
    if num and num.group(1) not in (r.get("accepted_answers") or []):      # '36상자' -> '36' 도 정답 (단위 생략)
        r["accepted_answers"] = list(r.get("accepted_answers") or []) + [num.group(1)]
        changed = True
    m = SYMBOL_LABEL.match(str(r.get("answer") or ""))
    if not m:
        return changed
    acc = list(r.get("accepted_answers") or [])
    for extra in (m.group(1), m.group(2).strip(), m.group(2).replace(" ", "")):
        if extra and extra not in acc:
            acc.append(extra)
    r["accepted_answers"] = acc
    return True


def load_overrides():
    ov = {}
    if OV.exists():
        for line in open(OV, encoding="utf-8"):
            if line.strip():
                o = json.loads(line)
                ov.setdefault(o["source_ref"], {}).update({k: v for k, v in o.items() if k != "source_ref"})
    return ov


def rule_sub_label(stem: str) -> str | None:
    if len(re.findall(f"[{C}]", stem)) != 1:
        return None
    if R1_AFTER.search(stem):
        return R1_AFTER.sub(lambda m: m.group(1).rstrip() + " " + m.group(2), stem, count=1)
    if R1_START.match(stem):
        return R1_START.sub(lambda m: m.group(1), stem, count=1)
    # 원문자가 하나뿐이고 빈칸 '(\text{ ① })'·참조 '①에서/①의…'가 아니면 소문항 번호로 본다
    m = re.search(rf"[{C}]\s*", stem)
    if m and not re.search(rf"\\text\s*\{{\s*[{C}]", stem) and not re.match(r"(에서|의|과|와|을|를|번|\))", stem[m.end():]):
        return (stem[:m.start()].rstrip() + " " + stem[m.end():]).strip()
    return None


def safe_sub_label(stem: str) -> str | None:
    """rule_sub_label 결과가 수식 경계($ 짝)를 깨면 쓰지 않는다."""
    new = rule_sub_label(stem)
    if new is None or new.count("$") % 2 or new.count("$") != stem.count("$"):
        return None
    return new


def rule_answer_label(r) -> bool:
    """R2: 주관식 정답 앞의 소문항 번호 하나를 지운다 ('③ x^{6}' -> 'x^{6}'). 번호만 있는 답('⑤')은 그대로."""
    a = str(r.get("answer") or "")
    if r["qtype"] != "short_answer" or len(re.findall(f"[{C}]", a)) != 1 or not LABEL.match(a):
        return False
    rest = LABEL.sub("", a)
    if not rest.strip():
        return False
    r["answer"] = rest
    acc = [LABEL.sub("", x) for x in (r.get("accepted_answers") or [])]
    r["accepted_answers"] = [x for x in dict.fromkeys(acc) if x.strip()]
    return True


JUNK = re.compile(r"\\end\{array\}|\\text\s*\{|\\\\|(?<![a-zA-Z])\}|\\[ ;,]|\$")
SIMPLE = re.compile(r"^-?[\d.]+(?:\s*[a-zA-Z가-힣]{0,3})?$|^-?\\sqrt\{\d+\}$|^-?\d*\s*\\sqrt\{\d+\}$|^-?\\frac\{\d+\}\{\d+\}$"
                    r"|^[a-z](?:\s*[a-z])?$|^\d+\s*[+-]\s*\d+\s*i$|^[a-z]\s*[a-z]$")


def _choice_broken(c: str) -> bool:
    t = re.sub(r"\\[{}$]", "", c)
    return bool(t.count("$") % 2 or re.search(r"\$\s*\$|\\[ ;,]\s*[-\d]|\}\s*[-\d+]|\\text\s*\{\s*$", c))


def rule_choices(r) -> list[str] | None:
    """R5: 보기의 $ 짝·표 조각 찌꺼기를 걷어 낸다. 걷어 낸 내용이 단순한 수·식일 때만 바꾼다."""
    ch = r.get("choices") or []
    if r["qtype"] != "multiple_choice" or not any(_choice_broken(c) for c in ch):
        return None
    out = []
    for c in ch:
        if not _choice_broken(c):
            out.append(c)
            continue
        lab = c.strip()[0] if c.strip()[:1] in C else ""
        body = c.strip()[1:] if lab else c.strip()
        clean = re.sub(r"\s+", " ", JUNK.sub(" ", body)).strip().rstrip(".").strip()
        if not SIMPLE.match(clean):
            return None
        mu = re.fullmatch(r"(-?[\d.]+)\s*([가-힣]+)", clean)
        out.append(f"{lab} ${mu.group(1)}${mu.group(2)}" if mu else f"{lab} ${clean}$")
    return out


def _norm(t):
    t = re.sub(r"\$|\\left|\\right|\s", "", str(t))
    return t.replace("\\geq", "\\ge").replace("\\leq", "\\le")


def rule_sa_to_mc(r) -> str | None:
    """R3: 지문 안에 ① … ⑤ 보기가 들어 있는 '주관식'을 객관식으로. 정답을 번호로 맞추지 못하면 None(제외 대상)."""
    if r["qtype"] != "short_answer":
        return None
    s = r["stem_md"]
    pos = [s.find(ch) for ch in C[:5]]
    if any(p < 0 for p in pos) or pos != sorted(pos) or s.count("①") != 1:
        return None
    head, body = s[:pos[0]].rstrip(), s[pos[0]:]
    if not re.search(r"(것은|것을|것만을|것끼리|\?)\s*\??\s*(\(.*\))?\s*$", head):
        return None
    parts = re.split(f"(?=[{C[:5]}])", body)
    choices = [p.strip() for p in parts if p.strip()]
    if len(choices) != 5:
        return None
    a = str(r.get("answer") or "").strip()
    m = re.fullmatch(f"[{C[:5]}]", a)
    if m:
        idx = C.index(a) + 1
    else:
        hit = [i + 1 for i, ch in enumerate(choices) if _norm(LABEL.sub("", ch)) == _norm(a)]
        if len(hit) != 1:
            return "nomatch"
        idx = hit[0]
    r["stem_md"], r["choices"], r["qtype"] = head, choices, "multiple_choice"
    r["answer"], r["accepted_answers"] = str(idx), []
    return "ok"


def main():
    global SRC, OUT, OV
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", choices=["sub"])
    ap.add_argument("--src", type=Path, default=SRC, help="04 정제 결과 (기본: 중·고등 aihub_A.jsonl)")
    ap.add_argument("--out", type=Path, default=OUT, help="보정 결과 (제외 목록은 같은 폴더 aihub_excluded.jsonl)")
    ap.add_argument("--ov", type=Path, default=OV, help="손 보정 덮어쓰기 파일 (없으면 건너뜀)")
    ap.add_argument("--strict", action="store_true",
                    help="초등용: S1~S4 자동 점검에 걸리면 제외, R7 기호 정답 허용, 원본 번호('46. ') 제거")
    a = ap.parse_args()
    SRC, OUT, OV = a.src, a.out, a.ov
    ov = load_overrides()
    rows = [json.loads(l) for l in open(SRC, encoding="utf-8")]
    cnt, out, listed, excluded = Counter(), [], [], []
    for r in rows:
        o = ov.get(r["source_ref"], {})
        fix = []
        auto_ex = None
        conv = rule_sa_to_mc(r)
        if conv == "ok":
            fix.append("R3_sa_to_mc"); cnt["R3_sa_to_mc"] += 1
        elif conv == "nomatch":
            auto_ex = "R3 보기형 주관식인데 정답을 보기 번호로 맞추지 못함"
        if r["qtype"] == "short_answer" and (len(re.findall(f"[{C}]", str(r.get("answer")))) >= 2
                                             or re.search(r"\(1\).*\(2\)", str(r.get("answer")))):
            auto_ex = "R4 소문항 여러 개의 답이 한 칸에 있음"
        if rule_answer_label(r):
            fix.append("R2_answer_label"); cnt["R2_answer_label"] += 1
        if not o.get("keep_circled") and conv != "ok":
            new = safe_sub_label(r["stem_md"])
            if new is not None:
                listed.append((r["source_ref"], r["stem_md"][:90], new[:90]))
                r["stem_md"] = new
                fix.append("R1_sub_label")
                cnt["R1_sub_label"] += 1
        newc = rule_choices(r)
        if newc:
            r["choices"] = newc
            fix.append("R5_choices"); cnt["R5_choices"] += 1
        sol = r.get("solution_md") or ""
        if ("R1_sub_label" in fix or "R2_answer_label" in fix) and LABEL.match(sol) and len(re.findall(f"[{C}]", sol)) == 1:
            r["solution_md"] = LABEL.sub("", sol)
            fix.append("R2b_solution_label"); cnt["R2b_solution_label"] += 1
        for idx, text in o.get("choice_set", []):
            r["choices"][idx - 1] = text
            fix.append("ov_choice_set"); cnt["ov_choice_set"] += 1
        for old, new in o.get("stem_subs", []):
            if r["stem_md"].count(old) != 1:
                raise SystemExit(f"{r['source_ref']}: stem_subs '{old}' 가 {r['stem_md'].count(old)}곳 (1곳이어야 함)")
            r["stem_md"] = r["stem_md"].replace(old, new)
            fix.append("ov_stem_subs"); cnt["ov_stem_subs"] += 1
        new_stem = STEM_NO.sub("", r["stem_md"], count=1)
        if new_stem != r["stem_md"] and "stem_md" not in o:
            r["stem_md"] = new_stem
            fix.append("R6_stem_number"); cnt["R6_stem_number"] += 1
        if o.get("solution_from_raw"):
            raw = (r.get("source_meta") or {}).get("solution_raw_broken") or ""
            for old, new in o.get("solution_subs", []):
                if raw.count(old) < 1:
                    raise SystemExit(f"{r['source_ref']}: solution_subs '{old}' 없음")
                raw = raw.replace(old, new)
            r["solution_md"] = raw.strip()
            fix.append("ov_solution_from_raw"); cnt["ov_solution_from_raw"] += 1
        for k in ("stem_md", "choices", "answer", "accepted_answers", "solution_md"):
            if k in o:
                r[k] = o[k]
                fix.append("ov_" + k)
                cnt["ov_" + k] += 1
        if a.strict:
            if "stem_md" not in o:
                new_stem = STRICT_STEM_NO.sub("", r["stem_md"], count=1)
                if new_stem != r["stem_md"]:
                    r["stem_md"] = new_stem
                    fix.append("R6b_stem_number"); cnt["R6b_stem_number"] += 1
            if "stem_md" not in o and rule_leftover_number(r):
                fix.append("R1b_leftover_number"); cnt["R1b_leftover_number"] += 1
            if rule_symbol_answer(r):
                fix.append("R7_symbol_answer"); cnt["R7_symbol_answer"] += 1
            auto_ex = auto_ex or strict_check(r)
        if fix:
            r["source_meta"] = {**(r.get("source_meta") or {}), "fix": fix, "fix_note": o.get("note", "")}
        if o.get("include"):
            auto_ex = None
        if o.get("exclude") or auto_ex:
            cnt["excluded:" + (o.get("exclude") or auto_ex)[:2]] += 1
            excluded.append((r["source_ref"], o.get("exclude") or auto_ex))
            continue
        out.append(r)
    with open(OUT, "w", encoding="utf-8") as f:
        for r in out:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(OUT.with_name("aihub_excluded.jsonl"), "w", encoding="utf-8") as f:
        for ref, why in excluded:
            f.write(json.dumps({"source_ref": ref, "reason": why}, ensure_ascii=False) + "\n")
    nosol = sum(not (r.get("solution_md") or "").strip() for r in out)
    print(f"{len(rows)} -> {len(out)}행 {OUT}")
    print("보정:", dict(cnt), "| 해설 없음 남은 수:", nosol)
    if a.list == "sub":
        for s in listed:
            print(" | ".join(s))


if __name__ == "__main__":
    main()
