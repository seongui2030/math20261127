"""학습 엔진: 문항 선택(하→중→상 사다리, 오답 재도전)과 채점.

이 모듈은 DB·네트워크·LLM 을 전혀 쓰지 않는 '결정형' 규칙입니다. 같은 입력이면 항상 같은 결과가 나오고,
정답 판정은 문항의 정답표(answer, accepted_answers)와의 비교로만 이루어집니다. (LLM 은 판정에 관여하지 않음)
문항 목록(pool)은 호출하는 쪽(Gradio 앱)이 DB 에서 가져와 넘깁니다. 어떤 문항을 pool 에 넣을지(draft 포함 여부)도 호출하는 쪽이 정합니다.

규칙 (모든 숫자는 Rules 에서 바꿀 수 있음)
  1. 학생이 단원과 시작 난이도(하/중/상)를 고른다.
  2. 사다리: 맞히면 한 단계 위 난이도로, 틀리면 같은 난이도에 머문다. 같은 난이도에서 2번 연속 틀리면 한 단계 내려간다.
  3. 얇은 칸: 단원 전체 문항이 min_pool(기본 10)개 미만이면 열리지 않는다(오류 신고로 숨긴 문항도 합계에는 셈).
     단원 전체가 min_pool 개 이상이면 문항이 1개 이상 있는 난이도는 모두 선택·출제할 수 있고,
     진행 중 그 난이도 문항이 떨어지면 가장 가까운 난이도로 이어진다. (문항이 없는 난이도는 thin:<난이도> 로 표시)
  4. 오답 재도전: 처음 틀린 문제는 다른 문제를 retry_gap(기본 2)개 푼 뒤 다시 낸다. 다시 맞히면 해결,
     max_retry_attempts(기본 2)번 다 틀리면 '반복 오답(stuck)'으로 교사에게 표시하고 더 내지 않는다.
  5. 종료: 오늘 푼 문제가 min_problems(기본 3)개 이상이고 남은 재도전이 없으면 끝. max_problems(기본 8)개면 무조건 끝.
  6. 학생에게는 public_view() 만 보낸다. 정답·해설은 채점이 끝난 뒤 reveal() 로만 내보낸다.
"""
from __future__ import annotations

import random
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any, Iterable, Sequence

LEVELS = ("low", "mid", "high")
LEVEL_KO = {"low": "하", "mid": "중", "high": "상"}
CIRCLED = "①②③④⑤"


@dataclass(frozen=True)
class Rules:
    min_problems: int = 3
    max_problems: int = 8
    min_pool: int = 10
    retry_gap: int = 2
    max_retry_attempts: int = 2
    down_after_wrongs: int = 2


# ================================================================ 채점
def parse_choice_set(resp: Any) -> set[int] | None:
    """학생의 객관식 응답 -> 번호 집합. 형식이 이상하면 None.
    받는 형식: 3 / "3" / "①" / "1,5" / "1 5" / [1, 5] / {"①","⑤"}"""
    if resp is None:
        return None
    if isinstance(resp, (list, tuple, set, frozenset)):
        tokens = [str(x) for x in resp]
    else:
        tokens = re.findall(r"\d+|[①②③④⑤]", str(resp))
    out: set[int] = set()
    for t in tokens:
        if t in CIRCLED:
            out.add(CIRCLED.index(t) + 1)
        elif t.isdigit() and 1 <= int(t) <= 5:
            out.add(int(t))
        else:
            return None
    return out or None


_STRIP_CMDS = re.compile(r"\\(?:left|right|displaystyle|,|;|!|:|quad|qquad| \s*)")
_TEXT_CMD = re.compile(r"\\(?:text|mathrm|mathbf)\s*\{([^{}]*)\}")


def normalize_answer(s: Any) -> str:
    """단답형 비교용 표준형. 공백·$·단위 감싸기·전각 문자·마이너스 기호 차이를 지운다."""
    t = unicodedata.normalize("NFKC", str(s if s is not None else ""))
    t = t.replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")
    t = _TEXT_CMD.sub(r"\1", t).replace("$", "")
    t = t.replace("\\dfrac", "\\frac").replace("\\tfrac", "\\frac")
    t = _STRIP_CMDS.sub("", t)
    # 같은 부등호의 여러 표기를 하나로: \geq·>=·≥ -> \ge, \leq·<=·≤ -> \le, \neq -> \ne, \gt -> >, \lt -> <
    t = re.sub(r"\\geq?(?![a-zA-Z])|>=", r"\\ge ", t)
    t = re.sub(r"\\leq?(?![a-zA-Z])|<=", r"\\le ", t)
    t = re.sub(r"\\neq?(?![a-zA-Z])", r"\\ne ", t)
    t = re.sub(r"\\gt(?![a-zA-Z])", ">", t)
    t = re.sub(r"\\lt(?![a-zA-Z])", "<", t)
    t = re.sub(r"\s+", "", t)
    t = re.sub(r"^[A-Za-z]=", "", t)              # "x=3" 과 "3" 을 같게 본다
    t = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", t)  # 1,000 -> 1000 (쉼표로 나열한 답 "3,7" 은 그대로 둔다)
    return t.rstrip(".")


def _as_fraction(t: str) -> Fraction | None:
    """정수·소수·분수(\\frac{a}{b}, a/b)를 정확한 분수로. 아니면 None."""
    try:
        m = re.fullmatch(r"(-?)\\frac\{(-?\d+)\}\{(\d+)\}", t)
        if m:
            f = Fraction(int(m.group(2)), int(m.group(3)))
            return -f if m.group(1) else f
        m = re.fullmatch(r"(-?\d+)/(\d+)", t)
        if m:
            return Fraction(int(m.group(1)), int(m.group(2)))
        if re.fullmatch(r"-?\d+(\.\d+)?", t):
            return Fraction(t)
    except ZeroDivisionError:
        return None
    return None


# ---------------------------------------------------------------- 학생이 친 수식 -> LaTeX
_SUPERSCRIPT = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-")
_SYMBOLS = (("π", r"\pi "), ("≤", r"\le "), ("≥", r"\ge "), ("≠", r"\ne "), ("×", r"\times "),
            ("·", r"\cdot "), ("÷", r"\div "), ("±", r"\pm "), ("∞", r"\infty "),
            ("°C", r"^{\circ}\mathrm{C}"), ("°", r"^{\circ}"), ("∠", r"\angle "), ("α", r"\alpha "),
            ("β", r"\beta "), ("γ", r"\gamma "), ("Δ", r"\Delta "), ("△", r"\triangle "), ("≡", r"\equiv "),
            ("∽", r"\sim "), ("∫", r"\int "))
_OVERLINE = "̅"      # 앞 글자 위 줄(선분):  A̅B̅ -> \overline{AB}
_DOTABOVE = "̇"      # 앞 숫자 위 점(순환소수): 0.1̇ -> 0.\dot{1}


def _group(s: str, i: int) -> tuple[str, int]:
    """s[i] 에서 시작하는 '덩어리' 하나를 떼어 낸다: (괄호…), {중괄호…}, \\명령{…}, 숫자(소수), 글자 하나.
    반환: (덩어리 글자, 다음 위치). 덩어리가 없으면 ("", i)."""
    if i >= len(s):
        return "", i
    ch = s[i]
    if ch in "({":
        close = ")" if ch == "(" else "}"
        depth, j = 0, i
        while j < len(s):
            if s[j] == ch:
                depth += 1
            elif s[j] == close:
                depth -= 1
                if depth == 0:
                    inner = s[i + 1:j]
                    return (inner if ch == "(" else inner), j + 1
            j += 1
        return s[i + 1:], len(s)
    if ch == "\\":
        m = re.match(r"\\[a-zA-Z]+", s[i:])
        if m:
            j = i + len(m.group(0))
            while j < len(s) and s[j] == "{":           # \sqrt{..}, \frac{..}{..} 처럼 인자까지
                _, j = _group(s, j)
            return s[i:j], j
    m = re.match(r"\d+(?:\.\d+)?", s[i:])
    if m:
        return m.group(0), i + len(m.group(0))
    if ch.isalpha():
        return ch, i + 1
    return "", i


def to_latex(s: Any) -> str:
    """학생이 키보드·기호 버튼으로 친 수식을 LaTeX 로 바꾼다. (채점 전에 정답과 같은 모양으로 맞추기 위함)
    예: 2√3 -> 2\\sqrt{3},  √(x+1) -> \\sqrt{x+1},  3/4 -> \\frac{3}{4},  x² -> x^{2},  x^(n+1) -> x^{n+1},
        π -> \\pi,  ≤ -> \\le,  ∛8 -> \\sqrt[3]{8}.  이미 LaTeX 인 입력(\\frac, \\sqrt)은 그대로 둔다."""
    t = str(s if s is not None else "").strip()
    if not t:
        return ""
    # 위첨자 숫자(x², 10⁻³)는 NFKC 가 그냥 숫자로 바꿔 버리므로 먼저 ^{…} 로
    t = re.sub(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁻]+", lambda m: "^{" + m.group(0).translate(_SUPERSCRIPT) + "}", t)
    # \uc120\ubd84 \ud45c\uc2dc(\uc55e \uae00\uc790\ub9c8\ub2e4 \ubd99\uc740 \uc717\uc904)\u00b7\uc21c\ud658\uc18c\uc218 \uc810(\uc55e \uc22b\uc790 \uc704 \uc810) \u2014 NFKC \uc804\uc5d0 \ucc98\ub9ac
    t = re.sub(rf"((?:[A-Za-z]{_OVERLINE})+)", lambda m: r"\overline{" + m.group(1).replace(_OVERLINE, "") + "}", t)
    t = re.sub(rf"(\d){_DOTABOVE}", r"\\dot{\1}", t)
    t = unicodedata.normalize("NFKC", t)               # \u2103 -> \u00b0C \ub3c4 \uc5ec\uae30\uc11c
    t = t.replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-").replace("$", "")
    t = t.replace("\\dfrac", "\\frac").replace("\\tfrac", "\\frac")
    for a, b in _SYMBOLS:
        t = t.replace(a, b)
    t = re.sub(r"(?<![a-zA-Z\\])lim(?![a-zA-Z])", r"\\lim ", t)
    t = re.sub(r"sqrt\s*\(", "√(", t)
    out, i = [], 0
    while i < len(t):                                   # √, ∛, ^ 처리 (뒤 덩어리를 인자로)
        ch = t[i]
        if ch in "√∛":
            j = i + 1
            while j < len(t) and t[j] == " ":
                j += 1
            g, j2 = _group(t, j)
            if g:
                out.append((r"\sqrt[3]{" if ch == "∛" else r"\sqrt{") + to_latex(g) + "}")
                i = j2
                continue
        if ch == "^" and i + 1 < len(t) and t[i + 1] != "{":
            g, j2 = _group(t, i + 1)
            if g:
                out.append("^{" + g + "}")
                i = j2
                continue
        out.append(ch)
        i += 1
    t = "".join(out)
    # a/b -> \frac{a}{b} (양쪽이 덩어리 하나일 때만: 숫자, 글자, \sqrt{..}, \pi, 괄호)
    atom = r"(?:\d+(?:\.\d+)?|[a-zA-Z]|\\pi|\\sqrt(?:\[\d+\])?\{[^{}]*\}|\([^()]*\))"
    def frac(m):
        a, b = m.group(1), m.group(2)
        strip = lambda x: x[1:-1] if x.startswith("(") and x.endswith(")") else x
        return r"\frac{" + strip(a) + "}{" + strip(b) + "}"
    prev = None
    while prev != t:
        prev = t
        t = re.sub(rf"(?<![\w\\}}])((?:{atom})+?)\s*/\s*({atom}(?:\^\{{[^{{}}]*\}})?)", frac, t, count=1)
    return re.sub(r"\s+", " ", t).strip()


# ---------------------------------------------------------------- LaTeX -> 값 비교 (sympy, 정확한 계산)
_SYM_OK = re.compile(r"[0-9a-z+\-*/().,^ ]+")


def _latex_to_expr(t: str) -> str | None:
    """정답·답안의 LaTeX 를 sympy 가 읽을 수 있는 식 글자로. 허용하지 않는 글자가 있으면 None (안전장치)."""
    s = normalize_answer(t)
    if not s or len(s) > 80 or any(x in s for x in ("=", "<", ">", "\\le", "\\ge", "\\ne", ",")):
        return None                                      # 등식·부등식·나열형 답은 값 비교 대상이 아님
    s = s.replace("\\times", "*").replace("\\cdot", "*").replace("\\div", "/").replace("\\pi", "(pi)")
    for _ in range(10):                                  # 안쪽부터 \frac, \sqrt 풀기
        n = re.sub(r"\\frac\{([^{}]*)\}\{([^{}]*)\}", r"((\1)/(\2))", s)
        n = re.sub(r"\\sqrt\[(\d+)\]\{([^{}]*)\}", r"((\2)**(1/(\1)))", n)
        n = re.sub(r"\\sqrt\{([^{}]*)\}", r"(sqrt(\1))", n)
        n = re.sub(r"\^\{([^{}]*)\}", r"**(\1)", n)
        if n == s:
            break
        s = n
    s = s.replace("^", "**")
    check = s.replace("sqrt", "").replace("pi", "")
    if "\\" in s or "{" in s or "}" in s or not _SYM_OK.fullmatch(check.replace("**", "^")):
        return None
    if re.search(r"\*\*\(?\d{3,}", s):                     # 거대한 거듭제곱은 계산하지 않음
        return None
    if re.search(r"(?<!\d)\.|\.(?!\d)", s):                 # 점은 소수점(숫자.숫자)만 허용 — a.subs(...) 같은 속성 접근 차단
        return None
    if re.search(r"[a-z]{2,}\(", s.replace("sqrt(", "")):     # sqrt 외의 함수 호출 모양 차단
        return None
    return s


def _sym_equal(a: str, b: str) -> bool:
    """두 답이 값(식)으로 같은지 sympy 로 정확히 비교. sympy 가 없거나 해석이 안 되면 False (기존 비교만 사용)."""
    ea, eb = _latex_to_expr(a), _latex_to_expr(b)
    if ea is None or eb is None:
        return False
    try:
        import sympy
        from sympy.parsing.sympy_parser import (implicit_multiplication_application, parse_expr, rationalize,
                                                standard_transformations)
    except ImportError:
        return False
    tr = standard_transformations + (implicit_multiplication_application, rationalize)
    names = {c: sympy.Symbol(c) for c in "abcdefghjklmnopqrstuvwxyz" if c not in "e"}
    names.update({"pi": sympy.pi, "sqrt": sympy.sqrt, "e": sympy.Symbol("e")})
    try:
        xa = parse_expr(ea, local_dict=names, transformations=tr, evaluate=True)
        xb = parse_expr(eb, local_dict=names, transformations=tr, evaluate=True)
        if xa.has(sympy.zoo, sympy.nan) or xb.has(sympy.zoo, sympy.nan):
            return False
        return sympy.simplify(xa - xb) == 0
    except Exception:                                     # 해석·계산 실패는 '다름'으로 본다 (채점이 멈추지 않게)
        return False


_UNITS = (r"(?:[mck]?m(?:\^\{[23]\})?|[mk]?g|m?L|개|명|원|점|권|회|번|분|초|시간|일|장|가지|마리|살|배|쪽|자루|송이"
          r"|cm|km|mm|kg|cm\^\{2\}|cm\^\{3\}|m\^\{2\}|m\^\{3\})")


def _unitless(t: str) -> str:
    """끝에 붙은 단위는 비교에서 뺀다: 50° = 50, 7℃ = 7, 12cm = 12, 5개 = 5 (숫자·} 뒤에 붙은 단위만)"""
    t = re.sub(r"\^\{\\circ\}(?:\\mathrm\{C\}|C)?$", "", t)
    return re.sub(rf"(?<=[\d}}]){_UNITS}$", "", t)


def grade(q: dict, response: Any) -> bool:
    """정답이면 True. 객관식은 번호 집합 비교(복수 정답 포함).
    단답형: ① 학생 입력을 LaTeX 로 바꾸고(to_latex) ② 표준형 글자 비교 ③ 분수·소수 수치 비교
            ④ 근호·π·문자식은 sympy 로 값(식)이 같은지 정확히 비교 (예: 2\\sqrt{3} = \\sqrt{12}). LLM 은 쓰지 않음."""
    if q.get("qtype") == "multiple_choice":
        want = {int(x) for x in str(q.get("answer", "")).split(",") if x.strip().isdigit()}
        got = parse_choice_set(response)
        return bool(want) and got is not None and got == want
    r = normalize_answer(to_latex(response))
    if not r:
        return False
    rf = _as_fraction(r) or _as_fraction(_unitless(r))
    for cand in [q.get("answer", "")] + list(q.get("accepted_answers") or []):
        c = normalize_answer(to_latex(cand))
        if not c:
            continue
        if r == c or _unitless(r) == _unitless(c):
            return True
        cf = _as_fraction(c)
        if rf is not None and cf is not None and rf == cf:
            return True
        if _sym_equal(r, c):
            return True
    return False


# ================================================================ 학생에게 보이는 정보
PUBLIC_FIELDS = ("id", "qtype", "stem_md", "choices", "figure_description", "figure_path",
                 "figure_paths", "item_image_path", "show_item_image")     # 문제 그림·문항 이미지(정답 없음)


def public_view(q: dict) -> dict:
    """학생 화면용: 정답·해설·출처·검수 정보는 빼고 보낸다. multi=True 면 복수 선택 문제."""
    v = {k: q.get(k) for k in PUBLIC_FIELDS}
    v["multi"] = q.get("qtype") == "multiple_choice" and "," in str(q.get("answer", ""))
    return v


def reveal(q: dict) -> dict:
    """채점이 끝난 뒤에만 내보내는 정보."""
    return {"answer": q.get("answer"), "answer_display": q.get("answer_display"),
            "solution_md": q.get("solution_md") or None,
            "solution_ready": bool(q.get("solution_md")),
            "solution_figure_paths": list(q.get("solution_figure_paths") or [])}   # 해설 그림은 채점 뒤에만


# ================================================================ 문항 묶음
class Pool:
    """문항 목록을 단원·난이도로 찾기 쉽게 묶는다. 문항은 dict (questions 표의 열 이름)."""

    def __init__(self, questions: Iterable[dict]):
        self.by_id: dict[str, dict] = {}
        self.hidden: set[str] = set()          # 오류 신고로 잠시 숨긴 문항(출제·반복 오답에서 빠짐, 원본은 by_id 에 남김)
        self._cell: dict[tuple[str, str], list[dict]] = defaultdict(list)
        for q in questions:
            qid = str(q.get("id") or q.get("source_ref"))
            q = dict(q, id=qid)
            if qid in self.by_id or q.get("difficulty") not in LEVELS or not q.get("unit_id"):
                continue
            self.by_id[qid] = q
            self._cell[(q["unit_id"], q["difficulty"])].append(q)

    def cell(self, unit_id: str, level: str) -> list[dict]:
        cs = self._cell.get((unit_id, level), [])
        return [q for q in cs if q["id"] not in self.hidden] if self.hidden else cs

    def hide(self, qid: str) -> None:
        self.hidden.add(str(qid))

    def unhide(self, qid: str) -> None:
        self.hidden.discard(str(qid))

    def active_ids(self) -> set[str]:
        """지금 출제 중인 문항 id (숨긴 문항 제외)."""
        return set(self.by_id) - self.hidden

    def counts(self, unit_id: str) -> dict[str, int]:
        return {lv: len(self.cell(unit_id, lv)) for lv in LEVELS}

    def usable_levels(self, unit_id: str, rules: Rules = Rules()) -> list[str]:
        """풀 수 있는 난이도. 단원 전체 문항이 min_pool 개 이상이면 문항이 1개 이상 있는 난이도를 모두 쓴다.
        단원 합계에는 오류 신고로 숨긴 문항도 센다(신고 몇 건으로 단원 카드가 사라지지 않게). 난이도는 숨기지 않은 문항이 있어야 쓴다."""
        total = sum(len(self._cell.get((unit_id, lv), [])) for lv in LEVELS)
        if total < rules.min_pool:
            return []
        c = self.counts(unit_id)
        return [lv for lv in LEVELS if c[lv] > 0]


def _nearest_usable(pool: Pool, unit_id: str, level: str, rules: Rules) -> str | None:
    """요청한 난이도가 얇으면 가장 가까운 사용 가능 난이도 (아래쪽 우선)."""
    usable = pool.usable_levels(unit_id, rules)
    if not usable:
        return None
    i = LEVELS.index(level)
    for d in range(0, 3):
        for cand in (i - d, i + d):
            if 0 <= cand < 3 and LEVELS[cand] in usable:
                return LEVELS[cand]
    return None


# ================================================================ 세션
@dataclass
class Session:
    unit_id: str
    requested_level: str
    level: str
    rules: Rules
    asked: list[str] = field(default_factory=list)
    log: list[dict] = field(default_factory=list)
    retry: list[dict] = field(default_factory=list)      # {"qid", "attempts", "since"}
    stuck: list[str] = field(default_factory=list)       # 반복 오답
    recovered: list[str] = field(default_factory=list)   # 재도전으로 해결
    flags: set[str] = field(default_factory=set)         # thin:high 같은 교사용 표시
    streak_wrong: int = 0
    finished: bool = False
    pending: str | None = None                            # 지금 풀고 있는 문항 id


def start_session(pool: Pool, unit_id: str, level: str, rules: Rules = Rules()) -> Session:
    if level not in LEVELS:
        raise ValueError(f"난이도는 {LEVELS} 중 하나여야 합니다: {level!r}")
    flags: set[str] = set()
    for lv, n in pool.counts(unit_id).items():
        if n < rules.min_pool:
            flags.add(f"thin:{lv}")
    eff = _nearest_usable(pool, unit_id, level, rules)
    s = Session(unit_id, level, eff or level, rules, flags=flags)
    if eff is None:
        s.finished = True
        s.flags.add("no_usable_level")
    elif eff != level:
        s.flags.add(f"start_moved:{level}->{eff}")
    return s


def _due_retry(s: Session) -> dict | None:
    for r in s.retry:
        if r["since"] >= s.rules.retry_gap:
            return r
    return None


def next_question(s: Session, pool: Pool, seen: Iterable[str] = (), rng: random.Random | None = None):
    """다음 문제를 (문항, 'ladder' | 'retry') 로 돌려준다. 더 낼 문제가 없으면 None 이고 세션은 끝난 것으로 표시된다."""
    rng = rng or random.Random()
    if s.finished:
        return None
    seen = set(seen)
    if pool.hidden:                                       # 풀던 중에 숨긴 문항(오류 신고)은 내지 않는다
        if s.pending in pool.hidden:
            s.asked.append(s.pending) if s.pending not in s.asked else None
            s.pending = None
        s.retry = [r for r in s.retry if r["qid"] not in pool.hidden]
    if s.pending:                                         # 아직 안 푼 문제가 있으면 그대로 다시 보여 줌
        q = pool.by_id[s.pending]
        return q, ("retry" if any(r["qid"] == s.pending for r in s.retry) else "ladder")

    r = _due_retry(s)
    if r is None and s.retry and not _ladder_candidates(s, pool):   # 낼 새 문제가 없으면 남은 재도전을 앞당긴다
        r = s.retry[0]
    if r is not None:
        s.pending = r["qid"]
        return pool.by_id[r["qid"]], "retry"

    cands = _ladder_candidates(s, pool)
    if not cands:
        s.finished = True
        s.flags.add("pool_exhausted")
        return None
    fresh = [q for q in cands if q["id"] not in seen] or cands          # 예전에 푼 적 없는 문제를 우선
    q = rng.choice(fresh)
    s.pending = q["id"]
    return q, "ladder"


def skip_question(s: Session, pool: Pool) -> str | None:
    """풀던 문제를 기록 없이 건너뛴다(오류 신고한 문제). 다시 내지 않고, 재도전 대기열에서도 뺀다."""
    qid = s.pending
    if not qid:
        return None
    s.pending = None
    s.asked.append(qid) if qid not in s.asked else None
    s.retry = [r for r in s.retry if r["qid"] != qid]
    s.flags.add(f"skipped:{qid}")
    return qid


def _ladder_candidates(s: Session, pool: Pool) -> list[dict]:
    """현재 난이도(없으면 가까운 난이도)의 아직 안 낸 문항들."""
    i = LEVELS.index(s.level)
    for d in range(0, 3):
        for cand in (i - d, i + d):
            if 0 <= cand < 3:
                cs = [q for q in pool.cell(s.unit_id, LEVELS[cand]) if q["id"] not in s.asked]
                if cs:
                    if LEVELS[cand] != s.level:
                        s.flags.add(f"level_fallback:{s.level}->{LEVELS[cand]}")
                        s.level = LEVELS[cand]
                    return cs
    return []


def record_answer(s: Session, pool: Pool, response: Any) -> dict:
    """현재 문제에 대한 응답을 채점하고 사다리·재도전 상태를 갱신한다. 정답·해설은 결과에 담겨 나간다."""
    if not s.pending:
        raise RuntimeError("풀고 있는 문제가 없습니다. next_question() 을 먼저 부르세요.")
    q = pool.by_id[s.pending]
    qid = s.pending
    s.pending = None
    ok = grade(q, response)
    entry = next((r for r in s.retry if r["qid"] == qid), None)
    phase = "retry" if entry else "ladder"
    before = s.level
    s.asked.append(qid) if qid not in s.asked else None

    for r in s.retry:                                      # 다른 문제를 하나 푼 것으로 센다
        if r is not entry:
            r["since"] += 1

    if phase == "ladder":
        if ok:
            s.streak_wrong = 0
            i = LEVELS.index(s.level)
            if i < 2:
                nxt = LEVELS[i + 1]
                if nxt in pool.usable_levels(s.unit_id, s.rules):
                    s.level = nxt
                else:
                    s.flags.add(f"thin:{nxt}")
        else:
            s.streak_wrong += 1
            s.retry.append({"qid": qid, "attempts": 0, "since": 0})
            if s.streak_wrong >= s.rules.down_after_wrongs and LEVELS.index(s.level) > 0:
                s.level = LEVELS[LEVELS.index(s.level) - 1]
                s.streak_wrong = 0
    else:
        if ok:
            s.retry.remove(entry)
            s.recovered.append(qid)
        else:
            entry["attempts"] += 1
            entry["since"] = 0
            if entry["attempts"] >= s.rules.max_retry_attempts:
                s.retry.remove(entry)
                s.stuck.append(qid)

    s.log.append({"qid": qid, "phase": phase, "level": before, "correct": ok})
    total = len(s.log)
    if total >= s.rules.max_problems or (total >= s.rules.min_problems and not s.retry):
        s.finished = True
    return {"correct": ok, "phase": phase, "level_before": before, "level_after": s.level,
            "done": s.finished, "reveal": reveal(q)}


def summary(s: Session) -> dict:
    """교사·학생 요약용. 정답이나 문제 본문은 담지 않는다."""
    return {
        "unit_id": s.unit_id, "requested_level": s.requested_level, "final_level": s.level,
        "answered": len(s.log), "correct": sum(1 for x in s.log if x["correct"]),
        "recovered": list(s.recovered), "stuck": list(s.stuck),
        "pending_retry": [r["qid"] for r in s.retry], "flags": sorted(s.flags), "log": list(s.log),
    }


def daily_goal_met(distinct_answered_today: int, goal: int = 3) -> bool:
    return distinct_answered_today >= goal
