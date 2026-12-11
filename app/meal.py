"""오늘의 급식(중식) 카드 — 나이스(NEIS) 교육정보 개방포털 급식식단정보 API.

  설정(Space Variables/Secrets):
    NEIS_SCHOOL = 시도교육청코드:행정표준코드   예) X00:0000000   (학사일정 불러오기와 함께 씀)
    MEAL_SCHOOL = 위와 같은 형식 (NEIS_SCHOOL 이 없을 때만 읽음. 둘 다 비우면 카드를 띄우지 않음)
    NEIS_KEY    = 개방포털 인증키 (선택, Secret 권장. 없어도 하루 한 끼는 받을 수 있음)

  - 하루에 한 번만 받아 서버 메모리에 기억합니다(학생 수와 관계없이 API 호출은 하루 1번 남짓).
  - 급식이 없는 날(주말·방학·휴일)은 '없음'으로 기억해 카드를 숨깁니다.
  - API 가 실패하면 카드를 숨기고 RETRY_SECONDS 뒤에 다시 시도합니다. 실패해도 화면은 그대로 열립니다.
  - 학생 정보는 보내지 않습니다. 보내는 것은 학교 코드·날짜뿐입니다.
"""
from __future__ import annotations

import html
import json
import os
import re
import threading
import time
import urllib.parse
import urllib.request
from datetime import date

API = "https://open.neis.go.kr/hub/mealServiceDietInfo"
LUNCH = "2"                 # 1 조식 · 2 중식 · 3 석식
TIMEOUT = 3                 # 초. 느리면 기다리지 않고 카드를 숨김
RETRY_SECONDS = 600         # 실패 뒤 10분 동안은 다시 부르지 않음

# 식품의약품안전처 고시 알레르기 유발 식품 번호 (나이스 급식 표기)
ALLERGENS = {1: "난류", 2: "우유", 3: "메밀", 4: "땅콩", 5: "대두", 6: "밀", 7: "고등어", 8: "게", 9: "새우",
             10: "돼지고기", 11: "복숭아", 12: "토마토", 13: "아황산류", 14: "호두", 15: "닭고기", 16: "쇠고기",
             17: "오징어", 18: "조개류(굴·전복·홍합 포함)", 19: "잣"}
WEEKDAY_KO = "월화수목금토일"

_BR = re.compile(r"<br\s*/?>", re.I)
_PAREN_NUMS = re.compile(r"\s*\(([\d.\s]*)\)\s*$")                 # 떡국 (1.5.6) · 샐러드 ()
_BARE_NUMS = re.compile(r"(?<=[가-힣)a-zA-Z*#])((?:\d{1,2}\.)+\d{0,2})$")  # 옛 형식: 돈까스*5.6.10.
_MARK = re.compile(r"(?:(?<=[가-힣)])[a-z]|[*#★☆]+)$")           # 학교가 붙인 표시: 쌀밥m · 무침s · 국*
_SCHOOL = re.compile(r"^([A-Z]\d{2}):(\d{7})$")


def school_of(value) -> tuple[str, str] | None:
    """'X00:0000000' -> ('X00', '0000000'). 형식이 다르면 None(카드 끔)."""
    m = _SCHOOL.match(re.sub(r"\s+", "", str(value or "")).upper())
    return (m.group(1), m.group(2)) if m else None


def api_url(school: tuple[str, str], day: date, key: str = "") -> str:
    q = {"Type": "json", "pIndex": 1, "pSize": 5, "ATPT_OFCDC_SC_CODE": school[0], "SD_SCHUL_CODE": school[1],
         "MLSV_YMD": day.strftime("%Y%m%d"), "MMEAL_SC_CODE": LUNCH}
    if key:
        q["KEY"] = key
    return API + "?" + urllib.parse.urlencode(q)


def parse_dish(raw: str) -> dict:
    """'떡국m (1.5.6.13.16)' -> {'name': '떡국', 'allergens': [1, 5, 6, 13, 16]}"""
    s = html.unescape(raw or "").strip()
    nums = ""
    m = _PAREN_NUMS.search(s)
    if m and (m.group(1).strip() == "" or re.fullmatch(r"[\d.\s]+", m.group(1))):
        nums, s = m.group(1), s[:m.start()].strip()
    else:
        m = _BARE_NUMS.search(s)
        if m:
            nums, s = m.group(1), s[:m.start()].strip()
    for _ in range(2):                                   # 'm*' 처럼 두 개 붙은 경우까지
        s = _MARK.sub("", s).strip()
    allergens = []
    for n in re.findall(r"\d+", nums):
        k = int(n)
        if k in ALLERGENS and k not in allergens:
            allergens.append(k)
    return {"name": s, "allergens": allergens}


def parse_meal(data) -> dict | None:
    """API JSON -> {'dishes': [...], 'kcal': '813.4 Kcal'} · 급식 없는 날 None · 오류 응답은 ValueError."""
    if not isinstance(data, dict):
        raise ValueError("응답 형식이 아님")
    if "RESULT" in data:
        code = str((data.get("RESULT") or {}).get("CODE", ""))
        if code == "INFO-200":                            # 해당하는 데이터가 없습니다
            return None
        raise ValueError("급식 API 오류 " + code)
    parts = data.get("mealServiceDietInfo")
    if not isinstance(parts, list):
        raise ValueError("응답 형식이 아님")
    rows = next((p["row"] for p in parts if isinstance(p, dict) and isinstance(p.get("row"), list)), [])
    row = next((r for r in rows if str(r.get("MMEAL_SC_CODE", LUNCH)) == LUNCH), None)
    if not row:
        return None
    dishes = [d for d in (parse_dish(x) for x in _BR.split(row.get("DDISH_NM") or "")) if d["name"]]
    if not dishes:
        return None
    return {"dishes": dishes, "kcal": str(row.get("CAL_INFO") or "").strip()}


def allergen_names(nums) -> str:
    return "·".join(ALLERGENS[n] for n in nums if n in ALLERGENS)


def fetch_json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "math-tutor-meal/1.0"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8"))


class MealCache:
    """(학교, 날짜) 마다 한 번만 받는다. 실패는 RETRY_SECONDS 동안만 기억한다."""

    def __init__(self):
        self._lock = threading.Lock()
        self._data: dict = {}                             # key -> (meal 또는 None, 실패면 다시 시도할 시각 아니면 None)

    def get(self, school, day: date, key: str, fetch, now: float | None = None):
        now = time.monotonic() if now is None else now
        k = (school, day.isoformat())
        with self._lock:                                  # 동시에 여러 학생이 열어도 한 번만 부름
            hit = self._data.get(k)
            if hit is not None and (hit[1] is None or now < hit[1]):
                return hit[0]
            try:
                meal, retry_at = parse_meal(fetch(api_url(school, day, key))), None
            except Exception as e:                        # 네트워크·인증키·형식 오류: 카드만 숨김
                print("[급식 실패]", type(e).__name__, str(e)[:120], flush=True)
                meal, retry_at = None, now + RETRY_SECONDS
            self._data = {kk: v for kk, v in self._data.items() if kk[1] == k[1]}   # 지난 날짜는 버림
            self._data[k] = (meal, retry_at)
            return meal


CACHE = MealCache()


def card_html(meal: dict, day: date) -> str:
    esc = html.escape
    when = f"{day.month}월 {day.day}일 ({WEEKDAY_KO[day.weekday()]})"
    names = " · ".join(esc(d["name"]) for d in meal["dishes"])
    out = ('<div class="card meal"><h2>🍱 오늘 점심 <span class="muted">' + when + "</span></h2><p>" + names + "</p>")
    if meal.get("kcal"):
        out += '<p class="muted">열량 ' + esc(meal["kcal"]) + "</p>"
    items = [d for d in meal["dishes"] if d["allergens"]]
    if items:
        out += ('<details><summary>알레르기 정보</summary><ul>' +
                "".join("<li>" + esc(d["name"]) + " — " + esc(allergen_names(d["allergens"])) + "</li>" for d in items) +
                '</ul><p class="muted">번호: ' + esc(", ".join(f"{k} {v}" for k, v in ALLERGENS.items())) + "</p></details>")
    return out + "</div>"


def today_card(day: date, fetch=None, cache: MealCache | None = None) -> str:
    """설정이 없거나, 급식이 없거나, 실패하면 빈 문자열. 절대 예외를 내지 않는다."""
    try:
        school = school_of(os.environ.get("NEIS_SCHOOL")) or school_of(os.environ.get("MEAL_SCHOOL"))
        if not school:
            return ""
        meal = (cache or CACHE).get(school, day, os.environ.get("NEIS_KEY", "").strip(), fetch or fetch_json)
        return card_html(meal, day) if meal else ""
    except Exception as e:
        print("[급식 실패]", type(e).__name__, str(e)[:120], flush=True)
        return ""
