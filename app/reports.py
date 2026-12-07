"""문항 오류 신고 (db/008_question_reports.sql).

  학생·교사가 문제 풀기 / 반복 오답 다시 풀기 화면에서 '🚩 문제에 오류가 있어요'를 누르면
    1) question_issue_reports 에 한 줄 저장 (같은 사람·같은 문항·같은 날 1건, 학생은 하루 DAILY_MAX 건까지)
    2) 서로 다른 학생 AUTO_HIDE_STUDENTS 명 이상 또는 교사·관리자 1명이 신고하면 학생 출제에서 즉시 숨김 (question_flags)
    3) 그 문항의 첫 신고와 자동 숨김 순간에만 관리자 Gmail 로 알림 (Google Apps Script 웹 앱, scripts/gmail_notify.gs)

  알림 설정 (HF Settings > Secrets, 없으면 알림만 건너뜀):
    REPORT_NOTIFY_URL    Apps Script 웹 앱 주소 (https://script.google.com/macros/s/.../exec)
    REPORT_NOTIFY_TOKEN  아무 긴 문자열 (Apps Script 의 스크립트 속성 TOKEN 과 같은 값)
  메일에는 학생 이름·이메일을 넣지 않는다(문항 번호·단원·유형·신고 수만).
"""
from __future__ import annotations

import json
import os
import threading
import urllib.request

KINDS = {"stem": "📝 지문 오류", "figure": "🖼 그림 없음·깨짐", "answer": "✅ 정답·보기 불일치",
         "math": "🔣 수식 깨짐", "other": "💬 기타"}
STATUS = {"new": "접수", "checking": "확인 중", "fixed": "수정 완료", "no_issue": "문제 없음", "retire": "퇴역 예정"}
OPEN = ("new", "checking")                 # 아직 처리 중인 신고 (자동 숨김 판단에 셈)
NOTE_MAX = 300
DAILY_MAX = 10                             # 학생 1명이 하루에 보낼 수 있는 신고 수
AUTO_HIDE_STUDENTS = 2                     # 서로 다른 학생 몇 명이 신고하면 자동 숨김
LEVEL_KO = {"low": "하", "mid": "중", "high": "상"}


def clean_note(s) -> str:
    """메모: 줄바꿈·연속 공백을 한 칸으로, NOTE_MAX 자까지."""
    return " ".join(str(s or "").split())[:NOTE_MAX]


def should_hide(reports: list[dict]) -> bool:
    """처리 중인 신고가 서로 다른 학생 AUTO_HIDE_STUDENTS 명 이상이거나 교사·관리자 1건 이상이면 숨긴다."""
    live = [r for r in reports if r.get("status", "new") in OPEN]
    if any(r.get("reporter_role") in ("teacher", "admin") for r in live):
        return True
    return len({r.get("reporter_id") for r in live if r.get("reporter_role") == "student"}) >= AUTO_HIDE_STUDENTS


def mail_text(q: dict, kind: str, n_reporters: int, hidden: bool, base_url: str = "") -> tuple[str, str]:
    """(제목, 본문). 학생 이름·이메일은 넣지 않는다."""
    qid = str(q.get("id", ""))
    level = LEVEL_KO.get(q.get("difficulty"), "?")
    subject = f"[수학튜터 오류신고] {qid} ({q.get('unit_id', '?')}·{level}) {KINDS.get(kind, kind)}"
    body = "\n".join([
        "문항: " + qid,
        "단원: " + str(q.get("unit_id", "?")) + " · 난이도 " + level,
        "유형: " + KINDS.get(kind, kind),
        "신고 학생 수(처리 중): " + str(n_reporters),
        "자동 숨김: " + ("예 (출제에서 잠시 빠졌어요)" if hidden else "아니오"),
        "",
        "확인하기: " + (base_url or "").rstrip("/") + "/admin/reports?qid=" + urllib.request.quote(qid, safe=""),
    ])
    return subject, body


def _post(url: str, payload: bytes) -> int:
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=10) as resp:
        return resp.status


def notify(subject: str, body: str, url: str | None = None, token: str | None = None, post=None) -> bool:
    """관리자 Gmail 알림 (Apps Script 웹 앱으로 HTTPS POST). 설정이 없거나 실패해도 예외를 내지 않는다."""
    url = os.environ.get("REPORT_NOTIFY_URL", "") if url is None else url
    token = os.environ.get("REPORT_NOTIFY_TOKEN", "") if token is None else token
    if not url.startswith("https://") or not token:
        return False
    payload = json.dumps({"token": token, "subject": subject, "body": body}, ensure_ascii=False).encode("utf-8")
    try:
        ok = 200 <= (post or _post)(url, payload) < 400
    except Exception:                                    # 네트워크·주소 오류 등 — 신고 저장은 그대로 둔다
        ok = False
    if not ok:
        print("[알림 실패] 오류 신고 메일을 보내지 못했어요. REPORT_NOTIFY_URL·TOKEN 과 Apps Script 배포를 확인하세요.")
    return ok


def notify_async(subject: str, body: str) -> None:
    """화면이 기다리지 않게 메일은 뒤에서 보낸다."""
    threading.Thread(target=notify, args=(subject, body), daemon=True).start()


def submit_report(store, pool, user: dict, qid: str, kind, note="", screen: str = "quiz", snapshot: dict | None = None,
                  send=None, known=None) -> dict:
    """신고 한 건 처리 -> {'code': ok|dup|limit|bad|fail|off, 'hidden': 숨겨졌는지}.
    pool: 학생 출제 문항(숨김을 적용할 곳). known: 그 밖에 신고를 받을 문항 id(교사 시험 풀이의 초안 문항 등)."""
    from app.store import StoreError
    qid = str(qid or "")
    if kind not in KINDS or not (qid in pool.by_id or qid in (known or ())):
        return {"code": "bad", "hidden": False}
    uid, role = user.get("uid"), user.get("role", "student")
    try:
        if store is None or not store.reports_ready():
            return {"code": "off", "hidden": False}
        if role == "student" and store.reports_count_today(uid) >= DAILY_MAX:
            return {"code": "limit", "hidden": False}
        res = store.add_report({"qid": qid, "reporter_id": uid, "reporter_role": role, "kind": kind,
                                "note": clean_note(note), "screen": screen, "snapshot": snapshot or {}})
        if res == "dup":
            return {"code": "dup", "hidden": qid in pool.hidden}
        if res != "ok":
            return {"code": "fail", "hidden": False}
        live = [r for r in store.reports_for(qid) if r.get("status", "new") in OPEN]
        newly = False
        if qid not in pool.hidden and should_hide(live):
            store.set_hidden(qid, True, "auto", uid)
            pool.hide(qid)
            newly = True
    except StoreError:
        return {"code": "fail", "hidden": False}
    reporters = len({r.get("reporter_id") for r in live})
    if reporters <= 1 or newly:
        q = pool.by_id.get(qid) or {"id": qid}
        subject, body = mail_text(q, kind, reporters, qid in pool.hidden,
                                  getattr(getattr(store, "cfg", None), "base_url", ""))
        (send or notify_async)(subject, body)
    return {"code": "ok", "hidden": qid in pool.hidden}


def group_reports(rows: list[dict]) -> list[dict]:
    """관리자 목록: 문항별로 묶기. 처리 중인 문항 먼저, 그 안에서 최근 신고 순."""
    groups: dict[str, dict] = {}
    for r in rows:
        g = groups.setdefault(r["qid"], {"qid": r["qid"], "rows": [], "kinds": {}, "reporter_ids": set(), "last_at": ""})
        g["rows"].append(r)
        g["kinds"][r["kind"]] = g["kinds"].get(r["kind"], 0) + 1
        g["reporter_ids"].add(r.get("reporter_id"))
        g["last_at"] = max(g["last_at"], str(r.get("created_at") or ""))
    out = []
    for g in groups.values():
        sts = [r.get("status", "new") for r in g["rows"]]
        latest = max(g["rows"], key=lambda r: str(r.get("created_at") or ""))
        g["status"] = "checking" if "checking" in sts else "new" if "new" in sts else latest.get("status", "new")
        g["reporters"] = len(g.pop("reporter_ids"))
        out.append(g)
    return sorted(out, key=lambda g: (g["status"] not in OPEN, _neg(g["last_at"])))


def _neg(s: str) -> list[int]:
    return [-ord(ch) for ch in s]
