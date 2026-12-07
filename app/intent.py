"""자연어 학습 요청을 기존 단원·난이도·문항 풀로 연결하는 가벼운 검색기.

외부 API/LLM 없이 단원명과 공개 문항의 본문·보기만 대상으로 검색합니다.
"""
from __future__ import annotations

import re
import unicodedata

_TOKEN = re.compile(r"[가-힣]{2,}|[a-zA-Z]{2,}|\d+")
_STOP = {"문제", "풀고", "싶어", "싶어요", "주세요", "풀어", "풀래", "풀기", "단계", "부터", "쉬운", "어려운", "난이도", "시작", "하고", "싶은", "관련", "대한", "중에서", "중", "좀", "나는", "제가", "저는", "알고", "싶다", "어떻게", "위해", "매달"}
_PARTICLES = ("으로", "에서", "에게", "까지", "부터", "처럼", "보다", "은", "는", "이", "가", "을", "를", "의", "에", "도", "만", "와", "과", "로")


def terms(text: str) -> list[str]:
    """검색어에서 조사·요청 표현을 줄여 핵심 단어를 돌려줍니다."""
    text = unicodedata.normalize("NFKC", str(text or "")).lower()
    out = []
    for raw in _TOKEN.findall(text):
        word = raw
        for suffix in _PARTICLES:
            if word.endswith(suffix) and len(word) - len(suffix) >= 2:
                word = word[:-len(suffix)]
                break
        if len(word) >= 2 and word not in _STOP and word not in out:
            out.append(word)
    return out


def level_from_text(text: str) -> str | None:
    """요청에 명시된 하/중/상 난이도를 찾습니다."""
    q = unicodedata.normalize("NFKC", str(text or "")).lower()
    if re.search(r"(?:난이도\s*)?하(?:\s*단계|부터|부터\s*시작)?", q) or "기초부터" in q or "쉬운 문제" in q:
        return "low"
    if re.search(r"(?:난이도\s*)?중(?:\s*단계|부터|부터\s*시작)", q) or "중간 난이도" in q:
        return "mid"
    if re.search(r"(?:난이도\s*)?상(?:\s*단계|부터|부터\s*시작)", q) or "어려운 문제" in q or "도전 문제" in q:
        return "high"
    return None


def rank_units(text: str, units: list[dict], limit: int = 3) -> list[tuple[float, dict]]:
    """단원명·학교급 표현이 질의에 나온 경우 관련 단원을 점수순으로 찾습니다."""
    q = unicodedata.normalize("NFKC", str(text or "")).lower()
    qterms = terms(q)
    found = []
    for unit in units:
        name = unicodedata.normalize("NFKC", unit.get("name", "")).lower()
        score = 0.0
        if name and name in q:
            score += 100.0 + len(name)
        elif name and any(t in name for t in qterms):
            score += 10.0 * sum(1 for t in qterms if t in name)
        if unit.get("level") == "middle" and any(x in q for x in ("중학교", "중학", "중등", "복습")):
            score += 40.0
        if unit.get("level") == "high" and any(x in q for x in ("고등", "고1", "고2", "고3", "수학1", "수학2", "대수", "미적분")):
            score += 40.0
        if score:
            found.append((score, unit))
    return sorted(found, key=lambda x: (-x[0], x[1].get("id", "")))[:limit]


def rank_questions(text: str, questions: list[dict], limit: int = 5) -> list[tuple[float, dict]]:
    """본문·보기에서 핵심어가 겹치는 문항 검색. 정답·해설은 검색 대상에서 제외합니다."""
    query_terms = terms(text)
    if not query_terms:
        return []
    ranked = []
    for q in questions:
        body = " ".join(str(q.get(k) or "") for k in ("stem_md", "figure_description"))
        choices = q.get("choices") or []
        if isinstance(choices, list):
            body += " " + " ".join(str(c) for c in choices)
        body = unicodedata.normalize("NFKC", body).lower()
        body_terms = terms(body)
        score = 0.0
        for term in query_terms:
            if term in body:
                score += 2.0
            elif any(len(term) >= 3 and (term.startswith(w) or w.startswith(term)) for w in body_terms):
                score += 1.0
        if score:
            ranked.append((score, q))
    return sorted(ranked, key=lambda x: (-x[0], str(x[1].get("id", ""))))[:limit]
