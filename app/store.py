"""Supabase 에 풀이 기록을 저장하고, 대시보드용 숫자를 계산합니다.

- Store      : Supabase REST 를 부르는 얇은 층 (service_role 키는 서버에서만 사용)
- 아래 순수 함수들 : 네트워크 없이 시험할 수 있는 집계 (달력·연속일·반복 오답·학급 현황)
"""
from __future__ import annotations

import calendar
import urllib.parse
from datetime import date, datetime, timedelta, timezone

from app import auth

KST = timezone(timedelta(hours=9))
GOAL = 3                                        # 하루 최소 문제 수 (engine.Rules.min_problems 와 같게)
PAGE = 1000                                     # Supabase 는 한 번에 최대 1000행


def today_kst() -> date:
    return datetime.now(KST).date()


class StoreError(Exception):
    pass


class Store:
    def __init__(self, cfg: auth.Config, http=auth.http_json):
        self.cfg, self.http = cfg, http
        self._warned = False

    # ---------------------------------------------------------- 낮은 층
    def _url(self, path: str) -> str:
        return f"{self.cfg.supabase_url}/rest/v1/{path}"

    def _headers(self, **extra) -> dict:
        h = auth._key_headers(self.cfg.service_key)
        h.update(extra)
        return h

    def get(self, path: str) -> list:
        """한 번 조회(최대 1000행)."""
        status, data = self.http("GET", self._url(path), self._headers())
        if status != 200 or not isinstance(data, list):
            info = data if isinstance(data, dict) else {}
            print("[조회 실패] 표=%s 상태=%s 코드=%s 내용=%s" % (path.split("?")[0], status, info.get("code"), str(info.get("message"))[:120]))
            raise StoreError(f"조회 실패({status}): {path.split('?')[0]}")
        return data

    def get_all(self, path: str) -> list:
        """1000행씩 끊어 끝까지 가져온다. path 에 order 를 꼭 넣을 것(페이지가 섞이지 않게)."""
        out, offset = [], 0
        sep = "&" if "?" in path else "?"
        while True:
            chunk = self.get(f"{path}{sep}limit={PAGE}&offset={offset}")
            out.extend(chunk)
            if len(chunk) < PAGE:
                return out
            offset += PAGE

    def send(self, method: str, path: str, body, prefer: str = "return=minimal") -> bool:
        status, _ = self.http(method, self._url(path), self._headers(Prefer=prefer), body)
        return 200 <= status < 300

    # ---------------------------------------------------------- 풀이 기록
    def log_answer(self, uid: str, session_key: str, unit_id: str, qid: str, phase: str,
                   level: str, correct: bool, done: bool) -> bool:
        """한 번 제출 = 한 줄. 실패해도 풀이는 계속되게 False 만 돌려준다."""
        ok = self.send("POST", "answer_log", {
            "student_id": uid, "session_key": session_key, "unit_id": unit_id, "qid": qid,
            "phase": phase, "level": level, "correct": bool(correct), "done": bool(done)})
        if not ok and not self._warned:
            self._warned = True
            print("[기록 실패] answer_log 저장에 실패했어요. db/004_records.sql 을 실행했는지 확인하세요.")
        return ok

    def answers_of(self, uid: str, since: date) -> list:
        q = urllib.parse.quote
        return self.get_all(f"answer_log?student_id=eq.{q(uid)}&day=gte.{since.isoformat()}"
                            "&select=day,unit_id,qid,phase,level,correct,answered_at&order=answered_at.asc")

    def answers_of_many(self, uids: list[str], since: date) -> list:
        uids = [u for u in uids if not u.startswith("pending:")]
        if not uids:
            return []
        ids = ",".join(urllib.parse.quote(u) for u in uids)
        return self.get_all(f"answer_log?student_id=in.({ids})&day=gte.{since.isoformat()}"
                            "&select=student_id,day,unit_id,qid,phase,level,correct,answered_at&order=answered_at.asc")

    def answers_all(self, since: date) -> list:
        return self.get_all(f"answer_log?day=gte.{since.isoformat()}"
                            "&select=student_id,day,unit_id,phase,correct,answered_at&order=answered_at.asc")

    def exceptions(self) -> set[str]:
        """앱을 쓰지 않는 날. 'info'(표시만, db/011)는 수업하는 날이라 뺀다. 010 전(kind 열 없음)이면 모든 날."""
        try:
            rows = self.get_all("calendar_exceptions?select=exception_date&kind=neq.info&order=exception_date.asc")
        except StoreError:
            try:
                rows = self.get_all("calendar_exceptions?select=exception_date&order=exception_date.asc")
            except StoreError:
                return set()
        return {str(r["exception_date"])[:10] for r in rows}

    # ---------------------------------------------------------- 학사 일정 (db/010)
    #   학생이 앱을 쓰지 않는 날. kind: holiday(휴일) · vacation(방학) · exam(시험) · event(행사)
    #   + info(표시만, db/011): 달력에 이름만 보이고 앱 사용일 계산에서는 빼지 않는 날(나이스의 수업일 행사 등)
    def calendar_ready(self) -> bool:
        """010 SQL 을 실행했는지 (kind 열을 읽을 수 있는지)."""
        return self._try_get("calendar_exceptions?select=kind&limit=1", None) is not None

    def calendar_rows(self) -> list[dict]:
        """[{exception_date, title, kind}] 날짜순. 010 전(kind 열 없음)이면 모두 holiday 로 본다."""
        try:
            rows = self.get_all("calendar_exceptions?select=exception_date,title,kind&order=exception_date.asc")
        except StoreError:
            rows = self.get_all("calendar_exceptions?select=exception_date,title&order=exception_date.asc")
        return [{"exception_date": str(r["exception_date"])[:10], "title": r.get("title") or "",
                 "kind": r.get("kind") or "holiday"} for r in rows]

    def save_calendar(self, rows: list[dict], replace: bool = False, span: tuple | None = None) -> bool:
        """같은 날짜는 덮어쓴다. replace=True 면 기존 일정을 지운 뒤 넣는다: span=(시작, 끝)이면 그 기간만, 없으면 전부."""
        where = (f"exception_date=gte.{span[0]}&exception_date=lte.{span[1]}" if span else "exception_date=gte.1900-01-01")
        if replace and not self.send("DELETE", "calendar_exceptions?" + where, None):
            return False
        for i in range(0, len(rows), 200):
            if not self.send("POST", "calendar_exceptions?on_conflict=exception_date", rows[i:i + 200],
                             prefer="resolution=merge-duplicates,return=minimal"):
                return False
        return True

    # ---------------------------------------------------------- 교사 외부 접속 허락 (db/010)
    def remote_until(self, email: str) -> datetime | None:
        """그 교사의 '학교 밖 접속' 허락 기한. 없으면 None. 조회 실패(표 없음 포함)는 StoreError."""
        rows = self.get(f"remote_access?email=eq.{urllib.parse.quote((email or '').lower(), safe='')}&select=until&limit=1")
        return datetime.fromisoformat(str(rows[0]["until"]).replace("Z", "+00:00")) if rows else None

    def remote_grants(self) -> dict[str, datetime]:
        """{이메일: 기한} (지난 것 포함). 표가 없으면 빈 dict."""
        rows = self._try_get("remote_access?select=email,until&order=until.desc&limit=1000", [])
        return {r["email"]: datetime.fromisoformat(str(r["until"]).replace("Z", "+00:00")) for r in rows}

    def grant_remote(self, email: str, until: datetime, by: str) -> bool:
        return self.send("POST", "remote_access?on_conflict=email",
                         {"email": email.lower(), "until": until.isoformat(), "granted_by": by,
                          "granted_at": datetime.now(timezone.utc).isoformat()},
                         prefer="resolution=merge-duplicates,return=minimal")

    def revoke_remote(self, email: str) -> bool:
        return self.send("DELETE", "remote_access?email=eq." + urllib.parse.quote(email.lower(), safe=""), None)

    # ---------------------------------------------------------- 학급·학생 (허용 명단 기준)
    #   로그인한 적 없는 학생도 학급에 보이도록, 학급과 학생 목록은 allowed_users 로 만든다.
    #   학급 id 는 "학년-반" 글자(예: "1-10"). 학생 id 는 로그인한 적이 있으면 profiles.id, 없으면 "pending:이메일".
    def classes_for(self, user: dict) -> list[dict]:
        """교사는 자기 담임 학급, 관리자는 올해 모든 학급."""
        q = urllib.parse.quote
        if user["role"] == "admin":
            rows = self.get_all("allowed_users?role=eq.student&active=eq.true&select=school_year,grade,class_no"
                                "&order=school_year.desc,grade.asc,class_no.asc")
        else:
            rows = self.get(f"allowed_users?email=eq.{q((user.get('email') or '').lower())}&select=school_year,grade,class_no")
        rows = [r for r in rows if r.get("grade") and r.get("class_no")]
        if not rows:
            return []
        top = max(r["school_year"] for r in rows)
        seen, out = set(), []
        for r in sorted((r for r in rows if r["school_year"] == top), key=lambda r: (r["grade"], r["class_no"])):
            key = (r["grade"], r["class_no"])
            if key not in seen:
                seen.add(key)
                out.append({"id": f"{r['grade']}-{r['class_no']}", "school_year": top,
                            "grade": r["grade"], "class_no": r["class_no"]})
        return out

    def students_of(self, class_ids: list[str]) -> list[dict]:
        """[{id, name, email, class_id, student_no, pending}] 학급·번호순. pending=True 면 아직 로그인한 적 없음."""
        keys = []
        for c in class_ids:
            try:
                g, n = c.split("-")
                keys.append((int(g), int(n)))
            except ValueError:
                continue
        if not keys:
            return []
        grades = ",".join(str(g) for g in sorted({g for g, _ in keys}))
        rows = self.get_all(f"allowed_users?role=eq.student&active=eq.true&grade=in.({grades})"
                            "&select=email,name,grade,class_no,student_no&order=grade.asc,class_no.asc,student_no.asc")
        rows = [r for r in rows if (r["grade"], r["class_no"]) in keys]
        ids: dict[str, str] = {}
        for i in range(0, len(rows), 50):
            part = rows[i:i + 50]
            em = ",".join(urllib.parse.quote('"' + r["email"] + '"', safe="") for r in part)
            for p in self.get(f"profiles?email=in.({em})&select=id,email&limit=100"):
                ids[(p.get("email") or "").lower()] = p["id"]
        out = []
        for r in rows:
            uid = ids.get(r["email"])
            out.append({"id": uid or "pending:" + r["email"], "name": r.get("name") or r["email"].split("@")[0],
                        "email": r["email"], "class_id": f"{r['grade']}-{r['class_no']}",
                        "student_no": r.get("student_no") or 0, "pending": uid is None})
        return out

    # ---------------------------------------------------------- 상담 메모
    def add_note(self, student_id: str, teacher_id: str, reason: str, note: str, follow_up_on: str | None) -> bool:
        body = {"student_id": student_id, "teacher_id": teacher_id, "reason": reason, "note": note or None}
        if follow_up_on:
            body["follow_up_on"] = follow_up_on
        return self.send("POST", "counseling_notes", body)

    def notes_of(self, student_id: str, limit: int = 20) -> list:
        return self.get(f"counseling_notes?student_id=eq.{urllib.parse.quote(student_id)}"
                        f"&select=id,reason,note,follow_up_on,created_at,teacher_id&order=created_at.desc&limit={limit}")

    def followups_due(self, student_ids: list[str], on_or_before: date) -> list:
        student_ids = [s for s in student_ids if not s.startswith("pending:")]
        if not student_ids:
            return []
        ids = ",".join(urllib.parse.quote(s) for s in student_ids)
        return self.get(f"counseling_notes?student_id=in.({ids})&follow_up_on=lte.{on_or_before.isoformat()}"
                        "&select=student_id,reason,follow_up_on&order=follow_up_on.asc&limit=200")

    # ---------------------------------------------------------- 멘토 (db/007_mentoring.sql)
    #   표가 아직 없으면(SQL 실행 전) 조회는 '꺼짐/0' 으로, 쓰기는 False 로 돌려준다. 풀이·대시보드는 그대로 동작.
    def _try_get(self, path: str, default):
        try:
            return self.get(path)
        except StoreError:
            return default

    def mentor_optins(self, uids: list[str]) -> set[str]:
        uids = [u for u in uids if u and not u.startswith("pending:")]
        if not uids:
            return set()
        ids = ",".join(urllib.parse.quote(u) for u in uids)
        rows = self._try_get(f"mentor_optin?student_id=in.({ids})&opt_in=eq.true&select=student_id&limit=1000", [])
        return {r["student_id"] for r in rows}

    def set_mentor_optin(self, uid: str, on: bool) -> bool:
        return self.send("POST", "mentor_optin?on_conflict=student_id",
                         {"student_id": uid, "opt_in": bool(on), "updated_at": datetime.now(timezone.utc).isoformat()},
                         prefer="resolution=merge-duplicates,return=minimal")

    def class_mentoring_on(self, class_id: str) -> bool:
        """학급 멘토 연결이 켜져 있는지. 설정이 없거나 표가 없으면 켜짐(True), 표가 없으면 아래 mentoring_ready 가 False."""
        rows = self._try_get(f"class_settings?class_id=eq.{urllib.parse.quote(class_id)}&select=mentoring_on", [])
        return bool(rows[0]["mentoring_on"]) if rows else True

    # ---------------------------------------------------------- 학년도 전환 (db/009)
    def rpc(self, fn: str, body: dict):
        """DB 함수 실행. 실패하면 StoreError (함수 이름·상태만 기록)."""
        status, data = self.http("POST", self._url("rpc/" + fn), self._headers(), body)
        if not 200 <= status < 300:
            print("[실행 실패] 함수=%s 상태=%s" % (fn, status))
            raise StoreError(f"실행 실패({status}): {fn}")
        return data

    def school_settings(self) -> dict | None:
        """학교 이름·학년도·학기 시작일. 009 표가 없으면 None."""
        rows = self._try_get("school_settings?id=eq.1&select=school_name,school_year,term_start", None)
        return rows[0] if rows else None

    def save_school_settings(self, name: str, year: int, term_start: str | None, by: str) -> bool:
        return self.send("PATCH", "school_settings?id=eq.1",
                         {"school_name": name, "school_year": int(year), "term_start": term_start or None,
                          "updated_by": by, "updated_at": datetime.now(timezone.utc).isoformat()})

    def audit(self, actor: str, action: str, year: int | None, detail: dict) -> bool:
        """관리자 작업 기록 (세부 내용은 건수만)."""
        return self.send("POST", "admin_audit", {"actor_id": actor, "action": action, "school_year": year,
                                                 "detail": detail or {}})

    def audited(self, action: str, year: int) -> bool:
        rows = self._try_get(f"admin_audit?action=eq.{urllib.parse.quote(action)}&school_year=eq.{int(year)}"
                             "&select=id&limit=1", [])
        return bool(rows)

    def export_rows(self, path: str) -> list[dict]:
        """내보내기용 표 전체 (path 에 order 포함)."""
        return self.get_all(path)

    def upsert_roster(self, rows: list[dict]) -> bool:
        for i in range(0, len(rows), 100):
            if not self.send("POST", "allowed_users?on_conflict=email", rows[i:i + 100],
                             prefer="resolution=merge-duplicates,return=minimal"):
                return False
        return True

    def sync_roster(self) -> int:
        return int(self.rpc("sync_roster", {}) or 0)

    def rollover_preview(self, year: int) -> dict:
        return self.rpc("rollover_preview", {"p_year": int(year)}) or {}

    def rollover_archive(self, year: int) -> int:
        return int(self.rpc("rollover_archive", {"p_year": int(year)}) or 0)

    def rollover_purge(self, year: int, confirm: str) -> dict:
        return self.rpc("rollover_purge", {"p_year": int(year), "p_confirm": confirm}) or {}

    # ---------------------------------------------------------- 문항 오류 신고 (db/008)
    def reports_ready(self) -> bool:
        """008 SQL 을 실행했는지 (신고 표를 읽을 수 있는지)."""
        return self._try_get("question_issue_reports?select=id&limit=1", None) is not None

    def add_report(self, row: dict):
        """'ok' / 'dup'(같은 사람·문항·날 이미 있음) / False(실패)."""
        status, _ = self.http("POST", self._url("question_issue_reports"), self._headers(Prefer="return=minimal"), row)
        if status == 409:
            return "dup"
        return "ok" if 200 <= status < 300 else False

    def reports_count_today(self, uid: str) -> int:
        q = urllib.parse.quote
        return len(self.get(f"question_issue_reports?reporter_id=eq.{q(uid)}&day=eq.{today_kst().isoformat()}&select=id&limit=100"))

    def reports_for(self, qid: str) -> list[dict]:
        q = urllib.parse.quote
        return self.get(f"question_issue_reports?qid=eq.{q(qid, safe='')}&select=reporter_id,reporter_role,kind,status"
                        "&order=created_at.asc&limit=1000")

    def reports_all(self, limit: int = 1000) -> list[dict]:
        return self.get("question_issue_reports?select=id,qid,reporter_id,reporter_role,kind,note,screen,snapshot,status,"
                        f"admin_note,created_at&order=created_at.desc&limit={int(limit)}")

    def set_report_status(self, qid: str, status: str, note: str, by: str) -> bool:
        q = urllib.parse.quote
        body = {"status": status, "admin_note": (note or "")[:500], "resolved_by": by,
                "resolved_at": datetime.now(timezone.utc).isoformat() if status not in ("new", "checking") else None}
        return self.send("PATCH", f"question_issue_reports?qid=eq.{q(qid, safe='')}", body)

    def hidden_qids(self) -> set[str]:
        rows = self._try_get("question_flags?hidden=eq.true&select=qid&limit=10000", [])
        return {r["qid"] for r in rows}

    def set_hidden(self, qid: str, hidden: bool, reason: str, by: str) -> bool:
        return self.send("POST", "question_flags?on_conflict=qid",
                         {"qid": qid, "hidden": bool(hidden), "reason": reason, "updated_by": by,
                          "updated_at": datetime.now(timezone.utc).isoformat()},
                         prefer="resolution=merge-duplicates,return=minimal")

    def mentoring_ready(self) -> bool:
        """007 SQL 을 실행했는지 (멘토 표를 읽을 수 있는지)."""
        return self._try_get("mentoring_log?select=id&limit=1", None) is not None

    def set_class_mentoring(self, class_id: str, on: bool, by: str) -> bool:
        return self.send("POST", "class_settings?on_conflict=class_id",
                         {"class_id": class_id, "mentoring_on": bool(on), "updated_by": by,
                          "updated_at": datetime.now(timezone.utc).isoformat()},
                         prefer="resolution=merge-duplicates,return=minimal")

    def log_mentoring(self, mentor_id: str, mentee_id: str, unit_id: str, qid: str | None) -> bool:
        if not mentor_id or mentor_id == mentee_id:
            return False
        return self.send("POST", "mentoring_log", {"mentor_id": mentor_id, "mentee_id": mentee_id,
                                                   "unit_id": unit_id, "qid": qid})

    def taught_counts(self, uids: list[str]) -> dict[str, int]:
        """멘토로 가르친 횟수 {학생 id: 횟수}."""
        uids = [u for u in uids if u and not u.startswith("pending:")]
        if not uids:
            return {}
        ids = ",".join(urllib.parse.quote(u) for u in uids)
        rows = self._try_get(f"mentoring_log?mentor_id=in.({ids})&select=mentor_id&limit=10000", [])
        out: dict[str, int] = {}
        for r in rows:
            out[r["mentor_id"]] = out.get(r["mentor_id"], 0) + 1
        return out

    def mentoring_all(self) -> list[dict]:
        """관리자 통계용 멘토링 기록 전체 (표가 없으면 빈 목록)."""
        try:
            return self.get_all("mentoring_log?select=mentor_id,mentee_id,unit_id,day,created_at&order=created_at.asc")
        except StoreError:
            return []

    def learned_count(self, uid: str) -> int:
        rows = self._try_get(f"mentoring_log?mentee_id=eq.{urllib.parse.quote(uid)}&select=id&limit=10000", [])
        return len(rows)

    # ---------------------------------------------------------- 관리자: 명단
    def roster(self) -> list:
        return self.get_all("allowed_users?select=email,name,role,grade,class_no,student_no,subject,active,school_year"
                            "&order=role.asc,grade.asc,class_no.asc,student_no.asc,email.asc")

    def set_active(self, email: str, active: bool) -> bool:
        return self.send("PATCH", "allowed_users?email=eq." + urllib.parse.quote(email.lower()), {"active": bool(active)})

    def set_role(self, email: str, role: str) -> bool:
        """명단과 이미 가입한 계정(profiles) 둘 다 바꾼다. 로그인 중인 사람은 다음 로그인부터 적용."""
        e = urllib.parse.quote(email.lower())
        ok = self.send("PATCH", "allowed_users?email=eq." + e, {"role": role})
        if ok:
            self.send("PATCH", "profiles?email=eq." + e, {"role": role})
        return ok


# ====================================================================== 순수 집계
def daily_counts(rows: list[dict]) -> dict[str, dict]:
    """{'2026-11-29': {'answered': 풀이 문제 수(사다리), 'correct': 맞힌 수, 'retry': 다시 풀기 횟수}}"""
    out: dict[str, dict] = {}
    for r in rows:
        d = out.setdefault(str(r["day"]), {"answered": 0, "correct": 0, "retry": 0})
        if r.get("phase") == "retry":
            d["retry"] += 1
        else:
            d["answered"] += 1
            d["correct"] += 1 if r.get("correct") else 0
    return out


def is_school_day(d: date, exceptions: set[str]) -> bool:
    return d.weekday() < 5 and d.isoformat() not in exceptions


def streak(daily: dict, today: date, exceptions: set[str], goal: int = GOAL) -> int:
    """오늘까지 이어진 '하루 목표 달성' 연속 일수. 주말·행사일은 건너뛰고, 오늘 아직 못 채웠으면 어제부터 센다."""
    n, d = 0, today
    for _ in range(400):
        met = daily.get(d.isoformat(), {}).get("answered", 0) >= goal
        if met:
            n += 1                                   # 주말·행사일에 풀었어도 연속에 세어 준다
        elif is_school_day(d, exceptions) and d != today:
            break                                    # 지난 평일에 못 풀었으면 끊김 (쉬는 날·오늘은 건너뜀)
        d -= timedelta(days=1)
    return n


def month_cells(daily: dict, year: int, month: int, today: date, exceptions: set[str], goal: int = GOAL,
                titles: dict | None = None, since: date | None = None, belts: dict | None = None) -> list[list[dict]]:
    """달력 한 달: 주 단위 목록(일요일 시작). 칸은 {'day': 날짜번호 또는 0, 'state': 상태, 'n': 푼 수, 'belt'?: 오늘의 띠}
    state: empty(달 밖) / done(목표 달성) / some(조금 풀었음) / miss(지난 평일에 안 풂) / off(주말·행사) / future / today
    belts: {'2026-12-03': 'yellow'|'blue'|'black'} (app.belts.day_belts) — 있으면 칸에 'belt' 를 붙인다."""
    weeks = []
    for week in calendar.Calendar(firstweekday=6).monthdayscalendar(year, month):
        row = []
        for num in week:
            if num == 0:
                row.append({"day": 0, "state": "empty", "n": 0})
                continue
            d = date(year, month, num)
            n = daily.get(d.isoformat(), {}).get("answered", 0)
            if n >= goal:
                st = "done"
            elif not is_school_day(d, exceptions):
                st = "off" if n == 0 else "some"
            elif d > today:
                st = "future"
            elif since is not None and d < since:
                st = "off" if n == 0 else "some"        # 사용을 시작하기 전 날은 '못 푼 날'로 보지 않는다
            elif n > 0:
                st = "some"
            elif d == today:
                st = "today"
            else:
                st = "miss"
            cell = {"day": num, "state": st, "n": n}
            if titles and d.isoformat() in titles:
                t = titles[d.isoformat()]
                if isinstance(t, dict):                   # {'title', 'kind'} (학사 일정)
                    cell["title"], cell["kind"] = t.get("title") or "", t.get("kind")
                else:
                    cell["title"] = t
            if belts and d.isoformat() in belts:
                cell["belt"] = belts[d.isoformat()]
            row.append(cell)
        weeks.append(row)
    return weeks


def first_day(rows: list[dict]) -> date | None:
    days = [str(r["day"]) for r in rows]
    return date.fromisoformat(min(days)) if days else None


def stuck_items(rows: list[dict], min_wrong: int = 2, active: set | None = None) -> dict[tuple, int]:
    """(학생, 문항) 중 틀린 횟수가 min_wrong 이상이고, 마지막 제출이 오답인 것 -> 틀린 횟수. (맞힌 뒤에는 해결된 것으로 본다)
    active: 지금 학생에게 출제 중인 문항 id 모음. 주면 그 밖의(퇴역·비공개) 문항은 다시 풀 수 없으므로 뺀다. None 이면 거르지 않음."""
    wrong: dict[tuple, int] = {}
    last_ok: dict[tuple, bool] = {}
    for r in rows:                                           # answered_at 오름차순이어야 함
        if active is not None and r["qid"] not in active:
            continue
        k = (r.get("student_id"), r["qid"])
        last_ok[k] = bool(r["correct"])
        if not r["correct"]:
            wrong[k] = wrong.get(k, 0) + 1
    return {k: n for k, n in wrong.items() if n >= min_wrong and not last_ok[k]}


def class_today(students: list[dict], rows: list[dict], today: date, exceptions: set[str], goal: int = GOAL,
                idle_school_days: int = 3, active: set | None = None) -> list[dict]:
    """학생마다 오늘 푼 수·맞힌 수·목표 달성 여부·최근 연속 미접속(평일) 일수·반복 오답 문항 수를 계산한다.
    active: stuck_items 와 같음(출제에서 빠진 문항의 반복 오답은 세지 않음)."""
    by_student: dict[str, list[dict]] = {}
    for r in rows:
        by_student.setdefault(r["student_id"], []).append(r)
    stuck_by: dict[str, int] = {}
    for (sid, _q) in stuck_items(rows, active=active):
        stuck_by[sid] = stuck_by.get(sid, 0) + 1
    out = []
    for s in students:
        mine = by_student.get(s["id"], [])
        daily = daily_counts(mine)
        t = daily.get(today.isoformat(), {"answered": 0, "correct": 0, "retry": 0})
        idle, d = 0, today
        if t["answered"] == 0:                                # 오늘 안 했으면 직전 평일들을 거슬러 센다
            for _ in range(60):
                d -= timedelta(days=1)
                if not is_school_day(d, exceptions):
                    continue
                if daily.get(d.isoformat(), {}).get("answered", 0) > 0:
                    break
                idle += 1
        met_days = sum(1 for v in daily.values() if v["answered"] >= goal)
        pending = bool(s.get("pending"))
        if pending:
            idle = 0
        out.append({**s, "pending": pending, "answered": t["answered"], "correct": t["correct"], "met": t["answered"] >= goal,
                    "idle": idle, "alert": (not pending) and idle >= idle_school_days, "stuck": stuck_by.get(s["id"], 0),
                    "met_days": met_days})
    return out


def school_days_between(start: date, end: date, exceptions: set[str]) -> int:
    n, d = 0, start
    while d <= end:
        if is_school_day(d, exceptions):
            n += 1
        d += timedelta(days=1)
    return n
