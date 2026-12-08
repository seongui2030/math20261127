"""화면과 엔진 사이의 얇은 연결층 (Gradio 를 몰라도 시험할 수 있음).

한 학생의 한 번 풀이 = state(dict) 하나. state 안에 Session, 지금 문항 id, 시작 시각이 들어 있다.
학생에게 가는 값은 public_view() 로 걸러진 것뿐이고, 정답·해설은 submit() 결과의 reveal 에만 담긴다.
"""
from __future__ import annotations

import json
import random
import uuid
import re
import time
from dataclasses import dataclass
from pathlib import Path

from app.engine import (LEVEL_KO, LEVELS, Pool, Rules, next_question, public_view,
                        record_answer, skip_question, start_session, summary)

ROOT = Path(__file__).resolve().parents[1]
LOG_DIR = ROOT / "data" / "sessions"
CIRCLED = "①②③④⑤"
_DISPLAY = re.compile(r"\\\[(.+?)\\\]", re.S)
_INLINE = re.compile(r"\\\((.+?)\\\)", re.S)


def fix_math(md: str | None) -> str:
    r"""\[ ... \] -> $$ ... $$,  \( ... \) -> $ ... $ .
    마크다운이 \[ 의 역슬래시를 먹어 버려 수식이 '[ \frac... ]' 로 깨져 보이는 문제를 화면 단계에서 막는다. (DB 는 그대로)"""
    if not md:
        return ""
    md = _DISPLAY.sub(lambda m: "\n\n$$" + m.group(1).strip() + "$$\n\n", md)
    return _INLINE.sub(lambda m: "$" + m.group(1).strip() + "$", md)


LEVEL_FROM_KO = {v: k for k, v in LEVEL_KO.items()}


@dataclass
class Tutor:
    pool: Pool
    units: list[dict]
    rules: Rules = Rules()

    # ---- 선택지 만들기 -------------------------------------------------
    def unit_choices(self) -> list[tuple[str, str]]:
        """(화면 글자, 단원 id). 문항이 하나도 없는 단원은 뺀다."""
        out = []
        for u in self.units:
            c = self.pool.counts(u["id"])
            if not self.pool.usable_levels(u["id"], self.rules):
                continue
            tag = "중학교" if u["level"] == "middle" else "고등"
            out.append((f"[{tag}] {u['name']}  (하 {c['low']}·중 {c['mid']}·상 {c['high']})", u["id"]))
        return out

    # ---- 흐름 ----------------------------------------------------------
    def start(self, unit_id: str, level_ko: str, seed: int | None = None) -> dict:
        s = start_session(self.pool, unit_id, LEVEL_FROM_KO[level_ko], self.rules)
        return {"session": s, "rng": random.Random(seed), "t0": time.time(), "saved": False,
                "sid": uuid.uuid4().hex[:8]}

    def current(self, st: dict) -> dict | None:
        """지금 풀 문제의 학생용 화면 정보. 끝났으면 None."""
        got = next_question(st["session"], self.pool, rng=st["rng"])
        if got is None:
            return None
        q, phase = got
        v = public_view(q)
        n = len(st["session"].log) + 1
        return {
            "view": v, "phase": phase, "number": n,
            "level_ko": LEVEL_KO[q["difficulty"]],
            "stem": fix_math(v["stem_md"]), "choices": [fix_math(c) for c in (v["choices"] or [])],
            "multi": v["multi"], "is_mc": v["qtype"] == "multiple_choice",
            "header": f"{n}번째 문제 · 난이도 {LEVEL_KO[q['difficulty']]}" + (" · 다시 풀어 보기" if phase == "retry" else ""),
        }

    def submit(self, st: dict, response) -> dict:
        return record_answer(st["session"], self.pool, response)

    def skip(self, st: dict) -> str | None:
        """풀던 문제를 기록 없이 건너뛴다(오류 신고한 문제)."""
        return skip_question(st["session"], self.pool)

    def log_answer(self, st: dict, res: dict, who: str = "teacher") -> None:
        """제출할 때마다 한 줄씩 남긴다(도중에 닫아도 풀이가 남도록). 정답·본문은 넣지 않는다."""
        try:
            LOG_DIR.mkdir(parents=True, exist_ok=True)
            e = st["session"].log[-1]
            row = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "sid": st.get("sid"), "who": who,
                   "unit_id": st["session"].unit_id, "qid": e["qid"], "phase": e["phase"],
                   "level": e["level"], "correct": e["correct"], "done": res["done"]}
            p = LOG_DIR / (time.strftime("%Y-%m-%d") + ".answers.jsonl")
            with p.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        except OSError:
            pass                                          # 기록 실패가 풀이를 막지 않게 한다

    def finish_summary(self, st: dict) -> dict:
        return summary(st["session"])

    def save_log(self, st: dict, who: str = "teacher") -> Path | None:
        """교사가 나중에 볼 수 있게 요약(정답·본문 없음)을 파일에 한 줄 남긴다. 한 세션당 1번만."""
        if st.get("saved"):
            return None
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        row = dict(self.finish_summary(st), who=who, seconds=int(time.time() - st["t0"]),
                   at=time.strftime("%Y-%m-%d %H:%M:%S"))
        p = LOG_DIR / f"{time.strftime('%Y-%m-%d')}.jsonl"
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        st["saved"] = True
        return p


def choice_to_response(selected, multi: bool):
    """화면에서 고른 ①~⑤ 글자를 엔진이 받는 응답으로 바꾼다."""
    if selected is None or selected == [] or selected == "":
        return None
    return selected


_MATH_SPLIT = re.compile(r"(\$\$.+?\$\$|\$[^$]+\$)", re.S)
_SENT_END = re.compile(r"(?<=[가-힣)\]])\.\s+(?=\S)")
# <보기> 항목 'ㄱ. ', 'ㄴ. ' … (한글 호환 자모 ㄱ~ㅇ 과 옛한글 자모 ᄀ~ᄋ 둘 다. 원본에 섞여 있음)
_BOGI_FIRST = re.compile(r"(?:^|(?<=[\s|(]))[ㄱᄀ]\.\s")
_BOGI_ITEM = re.compile(r"[ \t]+(?=[ㄱ-ㅇᄀ-ᄋ]\.\s)")
_BOGI_BOX = re.compile(r"\|\s*보\s*기\s*\|\s*(?=[ㄱᄀ]\.)")


def break_bogi(md: str | None) -> str:
    """보기 'ㄱ. … ㄴ. … ㄷ. …' 가 한 줄로 붙어 있으면 항목마다 줄을 바꾼다(화면용, DB 는 그대로).
    'ㄱ.' 항목이 있는 글에서만 바꾸고, 수식($…$) 안·'① ㄱ, ㄴ' 같은 보기 답(마침표 없음)은 건드리지 않는다.
    '|보기| ㄱ. …' 처럼 표 칸 모양으로 붙은 머리말은 '보기' 한 줄로 바꾼다(한 줄짜리 표로 깨지지 않게)."""
    if not md:
        return ""
    parts = _MATH_SPLIT.split(md)
    if not any(_BOGI_FIRST.search(parts[i]) for i in range(0, len(parts), 2)):
        return md
    for i in range(0, len(parts), 2):            # 짝수 칸 = 수식 밖 글
        p = _BOGI_BOX.sub("보기 ", parts[i])
        parts[i] = _BOGI_ITEM.sub("  \n", p)
    return "".join(parts)


def break_sentences(md: str | None) -> str:
    """문장 끝 마침표 뒤에서 줄을 바꾼다(화면용). 수식($…$) 안과 '20. [출제의도]'·'0.5' 같은 숫자 뒤 점은 건드리지 않음.
    보기 'ㄱ. ㄴ. ㄷ.' 항목도 줄을 바꾼다(break_bogi)."""
    if not md:
        return ""
    parts = _MATH_SPLIT.split(break_bogi(md))
    for i in range(0, len(parts), 2):            # 짝수 칸 = 수식 밖 글
        parts[i] = _SENT_END.sub(".  \n", parts[i])
    return "".join(parts)


def format_question_md(info: dict) -> str:
    md = break_sentences(info["stem"])
    if info["is_mc"] and info["choices"]:
        md += "\n\n" + "\n\n".join(info["choices"])
    if info["multi"]:
        md += "\n\n*정답이 여러 개입니다. 모두 고르세요.*"
    return md


def format_result_md(res: dict) -> str:
    rv = res["reveal"]
    head = "✅ **정답입니다!**" if res["correct"] else "❌ **오답입니다.**"
    ans = fix_math(rv.get("answer_display") or rv.get("answer"))
    body = f"{head}\n\n정답: {ans}"
    if rv.get("solution_ready"):
        body += f"\n\n**해설**\n\n{break_sentences(fix_math(rv['solution_md']))}"
    else:
        body += "\n\n*(이 문제는 해설을 준비 중입니다.)*"
    if res["level_after"] != res["level_before"]:
        a, b = LEVEL_KO[res["level_before"]], LEVEL_KO[res["level_after"]]
        body += f"\n\n난이도가 {a} → {b} 로 바뀝니다."
    return body


def format_summary_md(sm: dict, teacher: bool = True) -> str:
    n, c = sm["answered"], sm["correct"]
    if n == 0:
        return "이 단원은 아직 문제가 충분하지 않아요. 다른 단원을 골라 주세요."
    lines = [f"## 오늘 풀이 결과", f"- 푼 문제: **{n}개**, 맞힌 문제: **{c}개**",
             f"- 시작 난이도 {LEVEL_KO[sm['requested_level']]} → 마지막 난이도 {LEVEL_KO[sm['final_level']]}"]
    if sm["recovered"]:
        lines.append(f"- 다시 풀어서 맞힌 문제: {len(sm['recovered'])}개 👏")
    if sm["stuck"]:
        lines.append(f"- 아직 어려운 문제: {len(sm['stuck'])}개 (선생님과 같이 보세요)")
    if teacher:
        nice = {"thin": "문항 부족", "start_moved": "시작 난이도 이동", "no_usable_level": "쓸 수 있는 난이도 없음"}
        fl = []
        for f in sm["flags"]:
            k, _, v = f.partition(":")
            v = LEVEL_KO.get(v, v)
            fl.append(f"{nice.get(k, k)}({v})" if v else nice.get(k, k))
        if fl:
            lines.append(f"- 교사용 표시: {', '.join(fl)}")
        if sm["stuck"]:
            lines.append(f"- 반복 오답 문항 id: {', '.join(sm['stuck'])}")
    return "\n".join(lines)
