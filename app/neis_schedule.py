"""나이스(NEIS) 교육정보 개방포털 학사일정(SchoolSchedule) 불러오기 — 관리자 '📅 학사 일정'의 [나이스에서 불러오기].

  설정: NEIS_SCHOOL = 시도교육청코드:학교코드 (없으면 MEAL_SCHOOL), NEIS_KEY = 인증키(필수: 키가 없으면 5건만 옴)

분류(2026-12-11 사용자 결정, 추천안)
  공휴일                         -> holiday  (앱을 쓰지 않는 날)
  휴업일 + 이름에 '방학'          -> vacation (앱을 쓰지 않는 날)
  휴업일(재량휴업 등)             -> holiday  (토요휴업일은 원래 주말이라 넣지 않음)
  해당없음 + '방학'(방학식 제외)   -> vacation
  해당없음 + 고사·시험·평가        -> exam     (12-10 결정: 시험 기간도 앱을 쓰지 않는 날)
  해당없음 + 그 밖의 행사          -> info     (표시만: 수업하는 날이라 목표 계산에 넣음)
  일부 학년만 + 고사·시험·평가      -> exam     (12-11 사용자 결정: 일부 학년만의 시험도 시험)
  일부 학년만 해당(그 밖)          -> info     (지금 앱은 학교 전체 기준이라 표시만)
한 날짜에 일정이 여러 개면 강한 구분 하나(방학 > 휴일 > 시험 > 행사 > 표시만)와 이름 모음으로 한 줄.
"""
from __future__ import annotations

import calendar
import json
import os
import urllib.parse
import urllib.request
from datetime import date

from app.meal import school_of

API = "https://open.neis.go.kr/hub/SchoolSchedule"
PAGE = 1000
TIMEOUT = 10
MAX_PAGES = 5
EXAM_WORDS = ("고사", "시험", "평가")
RANK = {"vacation": 5, "holiday": 4, "exam": 3, "event": 2, "info": 1}
GRADE_FLAGS = ("ONE_GRADE_EVENT_YN", "TW_GRADE_EVENT_YN", "THREE_GRADE_EVENT_YN",
               "FR_GRADE_EVENT_YN", "FIV_GRADE_EVENT_YN", "SIX_GRADE_EVENT_YN")


class NeisError(Exception):
    """화면에 그대로 보여 줄 수 있는 안내 (인증키는 담지 않는다)."""


def school_code() -> tuple[str, str] | None:
    return school_of(os.environ.get("NEIS_SCHOOL")) or school_of(os.environ.get("MEAL_SCHOOL"))


def school_year(today: date) -> int:
    """3월~다음 해 2월이 한 학년도."""
    return today.year if today.month >= 3 else today.year - 1


def year_range(year: int) -> tuple[date, date]:
    return date(year, 3, 1), date(year + 1, 2, calendar.monthrange(year + 1, 2)[1])


def api_url(school, start: date, end: date, key: str, page: int = 1) -> str:
    q = {"Type": "json", "pIndex": page, "pSize": PAGE, "ATPT_OFCDC_SC_CODE": school[0], "SD_SCHUL_CODE": school[1],
         "AA_FROM_YMD": start.strftime("%Y%m%d"), "AA_TO_YMD": end.strftime("%Y%m%d")}
    if key:
        q["KEY"] = key
    return API + "?" + urllib.parse.urlencode(q)


def fetch_json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "math-tutor-schedule/1.0"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8"))


def fetch_all(school, start: date, end: date, key: str, fetch=None) -> list[dict]:
    """모든 쪽을 받아 행 목록으로. 일정이 없으면 []. 실패는 NeisError."""
    if not key:
        raise NeisError("나이스 인증키(NEIS_KEY)가 없어요. 키가 없으면 5건만 받아져서 불러올 수 없어요.")
    fetch = fetch or fetch_json
    rows: list[dict] = []
    for page in range(1, MAX_PAGES + 1):
        try:
            data = fetch(api_url(school, start, end, key, page))
        except Exception as e:                            # 주소(키 포함)는 메시지에 넣지 않는다
            raise NeisError(f"나이스에 연결하지 못했어요({type(e).__name__}). 잠시 뒤 다시 해 주세요.") from None
        if not isinstance(data, dict):
            raise NeisError("나이스 응답 형식이 달라요.")
        if "RESULT" in data:
            code = str((data.get("RESULT") or {}).get("CODE", ""))
            if code == "INFO-200":
                return rows
            raise NeisError(f"나이스가 오류를 돌려줬어요: {code} {str(data['RESULT'].get('MESSAGE', ''))[:80]}")
        parts = data.get("SchoolSchedule")
        if not isinstance(parts, list):
            raise NeisError("나이스 응답 형식이 달라요.")
        total = 0
        for p in parts:
            for h in (p.get("head") or []) if isinstance(p, dict) else []:
                if isinstance(h, dict) and "list_total_count" in h:
                    total = int(h["list_total_count"] or 0)
            if isinstance(p, dict) and isinstance(p.get("row"), list):
                rows += p["row"]
        if len(rows) >= total or not total:
            return rows
    return rows


def _grades(r: dict) -> int:
    return 6 if "초등" in str(r.get("SCHUL_CRSE_SC_NM") or "") else 3


def all_grades(r: dict) -> bool:
    flags = [str(r.get(f) or "").upper() for f in GRADE_FLAGS[:_grades(r)]]
    if not any(v == "Y" for v in flags):                 # 학년 표시를 안 한 학교 -> 전체로 봄
        return True
    return all(v == "Y" for v in flags)


def classify(r: dict) -> str | None:
    name = " ".join(str(r.get("EVENT_NM") or "").split())
    sb = str(r.get("SBTR_DD_SC_NM") or "")
    if not name or "토요휴업" in name:
        return None
    if not all_grades(r):                                # 일부 학년: 시험만 시험, 나머지는 표시만
        return "exam" if any(w in name for w in EXAM_WORDS) else "info"
    vacation = "방학" in name and "방학식" not in name.replace(" ", "")
    if sb == "공휴일":
        return "holiday"
    if sb == "휴업일":
        return "vacation" if vacation else "holiday"
    if vacation:
        return "vacation"
    if any(w in name for w in EXAM_WORDS):
        return "exam"
    return "info"


def _ymd(s) -> str | None:
    s = str(s or "").strip()
    try:
        return date(int(s[:4]), int(s[4:6]), int(s[6:8])).isoformat() if len(s) == 8 and s.isdigit() else None
    except ValueError:
        return None


def merge(rows: list[dict]) -> list[dict]:
    """나이스 행 -> [{exception_date, kind, title}] 날짜순, 하루 한 줄."""
    by: dict[str, dict] = {}
    for r in rows:
        k, d = classify(r), _ymd(r.get("AA_YMD"))
        if k is None or d is None:
            continue
        name = " ".join(str(r.get("EVENT_NM")).split())
        cur = by.setdefault(d, {"kind": k, "names": []})
        if RANK[k] > RANK[cur["kind"]]:
            cur["kind"] = k
        if name not in cur["names"]:
            cur["names"].append(name)
    return [{"exception_date": d, "kind": v["kind"], "title": " · ".join(v["names"])[:60]} for d, v in sorted(by.items())]


def diff(new: list[dict], saved: list[dict], start: date, end: date) -> dict:
    """미리보기용 비교: 새로 생김 / 바뀜(구분·이름) / 없어짐(이 학년도 안에서 나이스에 없는 저장분) / 같음 개수."""
    lo, hi = start.isoformat(), end.isoformat()
    old = {r["exception_date"]: r for r in saved if lo <= r["exception_date"] <= hi}
    nd = {r["exception_date"]: r for r in new}
    added = [r for d, r in sorted(nd.items()) if d not in old]
    changed = [(old[d], r) for d, r in sorted(nd.items()) if d in old and (old[d]["kind"], old[d]["title"]) != (r["kind"], r["title"])]
    removed = [r for d, r in sorted(old.items()) if d not in nd]
    return {"added": added, "changed": changed, "removed": removed, "same": len(nd) - len(added) - len(changed)}
