"""관리자 '📦 학년도 전환' (/admin/year) — 학교를 옮기거나 새 학년도를 시작할 때 (db/009_year_rollover.sql).

  ① 내보내기     : 지금 학년도 자료를 CSV 묶음(zip)으로 내려받기 (명단·풀이 기록·상담·멘토·오류 신고 등)
  ② 익명 통계    : 문항별 풀이 수·정답 수·푼 학생 수·신고 수를 학생 정보 없이 저장 (새 학교에서도 문항 관리에 씀)
  ③ 개인정보 파기: ①·② 를 한 뒤, 학교 이름을 똑같이 입력해야 실행. 관리자 계정·문항은 그대로
  ④ 새 학교      : 학교 이름·학년도·학기 시작일 저장, 학생·교사 CSV 업로드 (미리보기 -> 적용)

규칙: 관리자만. 모든 POST 는 같은 사이트 요청만. 업로드 파일은 저장하지 않고(메모리에서만 10분) 화면·로그·감사 기록에
      이메일을 쓰지 않는다.
"""
from __future__ import annotations

import csv
import io
import json
import secrets
import time
import zipfile
from datetime import date

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response

from app import auth
from app import roster as RO
from app.dashboards import esc, form_of, layout, same_site
from app.store import StoreError, today_kst

PENDING: dict[str, tuple[str, list[dict], float]] = {}     # 미리보기 표 -> (관리자 id, 명단 행, 만료 시각)
PENDING_TTL = 600

# (파일 이름, 조회 경로, 꼭 있어야 하는지)
EXPORTS = [
    ("allowed_users.csv", "allowed_users?select=*&order=email.asc", True),
    ("profiles.csv", "profiles?select=id,email,name,role,created_at&order=id.asc", True),
    ("classes.csv", "classes?select=*&order=school_year.asc,grade.asc,class_no.asc", True),
    ("class_members.csv", "class_members?select=*&order=class_id.asc,student_id.asc", True),
    ("answer_log.csv", "answer_log?select=*&order=answered_at.asc", True),
    ("counseling_notes.csv", "counseling_notes?select=*&order=created_at.asc", True),
    ("calendar_exceptions.csv", "calendar_exceptions?select=*&order=exception_date.asc", True),
    ("mentor_optin.csv", "mentor_optin?select=*&order=student_id.asc", False),
    ("mentoring_log.csv", "mentoring_log?select=*&order=created_at.asc", False),
    ("class_settings.csv", "class_settings?select=*&order=class_id.asc", False),
    ("question_issue_reports.csv", "question_issue_reports?select=*&order=created_at.asc", False),
    ("question_flags.csv", "question_flags?select=*&order=qid.asc", False),
]

YMSG = {"archive_ok": "📊 문항 익명 통계를 저장했어요.", "archive_fail": "통계를 저장하지 못했어요. 009 SQL 을 실행했는지 확인해 주세요.",
        "purge_order": "먼저 ① 내보내기와 ② 익명 통계 저장을 해 주세요.",
        "purge_confirm": "학교 이름이 설정과 달라요. 똑같이 입력해 주세요. (아무것도 지우지 않았어요)",
        "purge_ok": "🗑 개인정보를 파기했어요. 이제 ④ 에서 새 학교 정보와 명단을 올려 주세요.",
        "purge_fail": "파기하지 못했어요. 아무것도 지워지지 않았어요(전체 취소). 잠시 뒤 다시 해 주세요.",
        "settings_ok": "학교 정보를 저장했어요.", "settings_bad": "학교 이름·학년도(2020~2100)·학기 시작일(예: 2027-03-02)을 확인해 주세요.",
        "roster_ok": "👥 명단을 올렸어요. 이미 가입한 사람은 역할·학급을 명단대로 맞췄어요.",
        "roster_expired": "미리보기가 만료됐거나 찾을 수 없어요. 파일을 다시 올려 주세요.",
        "roster_fail": "명단을 저장하지 못했어요. 잠시 뒤 다시 해 주세요."}

KO_COUNTS = [("students", "학생 계정"), ("teachers", "교사 계정"), ("roster_rows", "명단 행(가입 전 포함)"),
             ("answers", "풀이 기록"), ("notes", "상담 메모"), ("mentoring", "멘토 기록"), ("reports", "오류 신고"),
             ("classes", "학급"), ("calendar", "학사 예외일")]


def _csv_bytes(rows: list[dict]) -> bytes:
    cols: list[str] = []
    for r in rows:
        cols += [k for k in r if k not in cols]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(cols)
    for r in rows:
        w.writerow([json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else ("" if v is None else v)
                    for v in (r.get(c) for c in cols)])
    return ("﻿" + buf.getvalue()).encode("utf-8")


def routes(cfg: auth.Config, store) -> list[tuple[str, object, list[str]]]:

    def admin_of(request: Request):
        """(사용자, 거절 응답). 관리자가 아니면 거절."""
        user = auth.user_from_cookies(request.cookies, cfg.secret)
        if not user:
            return None, RedirectResponse("/login", status_code=303)
        if user["role"] != "admin":
            return user, layout("권한 없음", user, '<div class="card"><h1>권한이 없어요</h1><p>이 화면은 볼 수 없어요.</p></div>', 403)
        return user, None

    def post_guard(request: Request):
        user, denied = admin_of(request)
        if denied is None and not same_site(request):
            denied = layout("권한 없음", user, '<div class="card"><h1>권한이 없어요</h1></div>', 403)
        return user, denied

    def go(key: str):
        return RedirectResponse("/admin/year?msg=" + key, status_code=303)

    def settings_or_none():
        try:
            return store.school_settings()
        except StoreError:
            return None

    # ------------------------------------------------------------------ 화면
    def page(request: Request, extra: str = ""):
        user, denied = admin_of(request)
        if denied:
            return denied
        s = settings_or_none()
        if s is None:
            return layout("학년도 전환", user, '<div class="card"><h1>📦 학년도 전환</h1><p>이 기능을 쓰려면 Supabase 에서 '
                          "<code>db/009_year_rollover.sql</code> 을 한 번 실행해 주세요.</p></div>")
        year = int(s["school_year"])
        try:
            roster = store.roster()
        except StoreError:
            roster = []
        n_stu = sum(1 for x in roster if x["role"] == "student" and x.get("school_year", year) == year)
        n_tea = sum(1 for x in roster if x["role"] == "teacher" and x.get("school_year", year) == year)
        exported, archived = store.audited("export", year), store.audited("archive", year)
        done = lambda ok: ' <span class="ok">✔ 했음</span>' if ok else ' <span class="muted">아직</span>'
        preview = ""
        if request.query_params.get("preview") == "1":
            try:
                counts = store.rollover_preview(year)
                preview = ('<table><tr><th>지워질 것</th><th>건수</th></tr>' +
                           "".join("<tr><td>" + k + "</td><td>" + format(int(counts.get(c, 0)), ",") + "</td></tr>"
                                   for c, k in KO_COUNTS) + "</table>"
                           '<p class="muted">관리자 계정, 문항·해설·단원, 숨김 문항, 익명 통계는 지우지 않아요.</p>')
            except StoreError:
                preview = '<p class="bad">건수를 계산하지 못했어요. 009 SQL 을 실행했는지 확인해 주세요.</p>'
        ready = exported and archived
        name = s.get("school_name") or ""
        body = ('<h1>📦 학년도 전환</h1><div class="card"><p>현재: <b>' + esc(name or "(학교 이름 없음)") + "</b> · <b>" +
                str(year) + "학년도</b> · 학기 시작 " + esc(str(s.get("term_start") or "-")) + " · 명단 학생 " + str(n_stu) +
                "명 · 교사 " + str(n_tea) + "명</p>"
                '<p class="muted">학교를 옮기거나 새 학년도를 시작할 때 ①→②→③→④ 순서로 진행하세요. '
                "학생 개인정보는 예전 학교에 인계(①)한 뒤 파기(③)하고, 문항·보정 자료만 이어서 씁니다.</p></div>"
                '<div class="card"><h2>① 내보내기' + done(exported) + "</h2>"
                '<form method="post" action="/admin/year/export"><button>📥 ' + str(year) + "학년도 자료 내려받기 (zip)</button></form>"
                '<p class="muted">명단·풀이 기록·상담 메모·멘토·오류 신고 등 CSV 묶음(엑셀에서 열림). 개인정보이니 학교 지침대로 인계한 뒤 '
                "내 PC 에서도 지워 주세요.</p></div>"
                '<div class="card"><h2>② 문항 익명 통계 저장' + done(archived) + "</h2>"
                '<form method="post" action="/admin/year/archive"><button>📊 익명 통계 저장</button></form>'
                '<p class="muted">문항별 풀이 수·정답 수·푼 학생 수·신고 수만 남겨요(학생 정보 없음). 다시 눌러도 덮어써요.</p></div>'
                '<div class="card"><h2>③ 개인정보 파기</h2>'
                '<p><a href="/admin/year?preview=1">🔍 지울 내용 미리보기</a></p>' + preview +
                '<form method="post" action="/admin/year/purge"><p>확인을 위해 학교 이름을 똑같이 입력: '
                '<input name="confirm" autocomplete="off" placeholder="' + esc(name) + '"></p>'
                '<button class="sub"' + ("" if ready else " disabled") + ">🗑 " + str(year) + "학년도 개인정보 파기</button></form>"
                '<p class="muted">' + ("되돌릴 수 없어요. 실제 학교 이동 때만 누르세요." if ready else "①·② 를 먼저 해야 눌러져요.") +
                "</p></div>"
                '<div class="card"><h2>④ 새 학교 정보와 명단</h2>'
                '<form method="post" action="/admin/year/settings"><p>학교 이름 <input name="school_name" maxlength="60" value="' +
                esc(name) + '"> 학년도 <input name="school_year" size="5" value="' + str(year) + '"> 학기 시작일 '
                '<input type="date" name="term_start" value="' + esc(str(s.get("term_start") or "")) + '"> <button>저장</button></p></form>'
                '<form method="post" action="/admin/year/roster" enctype="multipart/form-data"><p>학생 CSV '
                '<input type="file" name="students" accept=".csv"> 교사 CSV <input type="file" name="teachers" accept=".csv"> '
                "<button>미리보기</button></p></form>"
                '<p class="muted">열: 학생 <code>name,grade,class,number,email</code> / 교사 <code>name,grade,class,subject,email</code> '
                "(name 이 admin 이면 관리자). 학년도는 위 설정값으로 들어가요. 같은 이메일은 갱신돼요(학기 중 전입·반 이동에도 사용).</p>" +
                extra + "</div>")
        flash = request.query_params.get("msg")
        if flash in YMSG:
            body = '<div class="msg">' + YMSG[flash] + "</div>" + body
        return layout("학년도 전환", user, body)

    # ------------------------------------------------------------------ ① 내보내기
    async def export(request: Request):
        user, denied = post_guard(request)
        if denied:
            return denied
        s = settings_or_none() or {"school_year": today_kst().year}
        year = int(s["school_year"])

        def work():
            files, skipped, total = {}, [], 0
            for fname, path, required in EXPORTS:
                try:
                    rows = store.export_rows(path)
                except StoreError:
                    if required:
                        raise
                    skipped.append(fname[:-4])
                    continue
                files[fname] = _csv_bytes(rows)
                total += len(rows)
            return files, skipped, total
        try:
            files, skipped, total = await run_in_threadpool(work)
        except StoreError:
            return layout("오류", user, '<div class="card"><h1>앗!</h1><p>자료를 내보내지 못했어요. 잠시 뒤 다시 해 주세요.</p></div>', 503)
        readme = ("수학 AI 튜터 " + str(year) + "학년도 자료 (" + today_kst().isoformat() + " 내보냄)\n\n"
                  "개인정보가 들어 있습니다. 학교 지침에 따라 인계·보관하고, 개인 PC 에서는 지워 주세요.\n"
                  "CSV 는 UTF-8(BOM) 이라 엑셀에서 바로 열립니다.\n\n파일: " + ", ".join(sorted(files)) + "\n" +
                  ("없는 표(건너뜀): " + ", ".join(skipped) + "\n" if skipped else ""))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("README.txt", ("﻿" + readme).encode("utf-8"))
            for fname, data in files.items():
                z.writestr(fname, data)
        store.audit(user["uid"], "export", year, {"files": len(files), "rows": total, "skipped": skipped})
        return Response(buf.getvalue(), media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="tutor_{year}_export_{date.today():%Y%m%d}.zip"'})

    # ------------------------------------------------------------------ ② 익명 통계
    async def archive(request: Request):
        user, denied = post_guard(request)
        if denied:
            return denied
        s = settings_or_none()
        if s is None:
            return go("archive_fail")
        year = int(s["school_year"])
        try:
            n = await run_in_threadpool(store.rollover_archive, year)
        except StoreError:
            return go("archive_fail")
        store.audit(user["uid"], "archive", year, {"questions": n})
        return go("archive_ok")

    # ------------------------------------------------------------------ ③ 파기
    async def purge(request: Request):
        user, denied = post_guard(request)
        if denied:
            return denied
        f = await form_of(request)
        s = settings_or_none()
        if s is None:
            return go("purge_fail")
        year, name = int(s["school_year"]), (s.get("school_name") or "")
        if not (store.audited("export", year) and store.audited("archive", year)):
            return go("purge_order")
        confirm = (f.get("confirm") or "").strip()
        if not name or confirm != name:
            return go("purge_confirm")
        try:
            res = await run_in_threadpool(store.rollover_purge, year, confirm)
        except StoreError:
            return go("purge_fail")
        store.audit(user["uid"], "purge", year, {k: int(v) for k, v in (res or {}).items() if isinstance(v, (int, float))})
        return go("purge_ok")

    # ------------------------------------------------------------------ ④ 설정·명단
    async def settings(request: Request):
        user, denied = post_guard(request)
        if denied:
            return denied
        f = await form_of(request)
        name = " ".join((f.get("school_name") or "").split())[:60]
        term = (f.get("term_start") or "").strip()
        try:
            year = int((f.get("school_year") or "").strip())
            if term:
                date.fromisoformat(term)
        except ValueError:
            return go("settings_bad")
        if not name or not 2020 <= year <= 2100:
            return go("settings_bad")
        try:
            ok = await run_in_threadpool(store.save_school_settings, name, year, term or None, user["uid"])
        except StoreError:
            ok = False
        if not ok:
            return go("settings_bad")
        store.audit(user["uid"], "settings", year, {})
        return go("settings_ok")

    async def roster_upload(request: Request):
        user, denied = post_guard(request)
        if denied:
            return denied
        s = settings_or_none()
        if s is None:
            return page(request)
        year = int(s["school_year"])
        form = await request.form()
        texts, problems = {}, []
        for key, label in (("students", "학생"), ("teachers", "교사")):
            up = form.get(key)
            if up is None or isinstance(up, str) or not getattr(up, "filename", ""):
                continue
            data = await up.read(RO.MAX_BYTES + 1)
            if len(data) > RO.MAX_BYTES:
                problems.append(f"{label} CSV 파일이 너무 커요(1MB 까지).")
                continue
            try:
                texts[key] = RO.decode_csv(data)
            except ValueError as e:
                problems.append(f"{label} CSV: {e}")
        if not texts and not problems:
            return page(request, '<div class="msg">학생 CSV 나 교사 CSV 파일을 골라 주세요.</div>')
        rows, more = RO.build(RO.read_rows(texts.get("students", "")), RO.read_rows(texts.get("teachers", "")), year)
        problems += more
        if len(rows) > RO.MAX_ROWS:
            problems.append(f"한 번에 {RO.MAX_ROWS}명까지 올릴 수 있어요.")
        me = (user.get("email") or "").lower()
        kept_admin = False
        for r in rows:                                     # 관리자 본인이 교사로 바뀌어 잠기지 않게
            if r["email"] == me and r["role"] != "admin":
                r["role"], kept_admin = "admin", True
        sm = RO.summary(rows)
        cls = "".join("<tr><td>" + str(g) + "학년 " + str(c) + "반</td><td>" + str(n) + "명</td></tr>"
                      for (g, c), n in sm["classes"].items())
        out = ('<div class="card"><h2>미리보기 (' + str(year) + "학년도)</h2><p>학생 " + str(sm["roles"]["student"]) + "명 · 교사 " +
               str(sm["roles"]["teacher"]) + "명 · 관리자 " + str(sm["roles"]["admin"]) + "명</p>" +
               ('<p class="muted">관리자 본인 계정은 관리자로 유지해요.</p>' if kept_admin else "") +
               ('<div class="scroll"><table><tr><th>학급</th><th>학생</th></tr>' + cls + "</table></div>" if cls else ""))
        if problems:
            out += ('<p class="bad">고칠 곳이 있어 올리지 않았어요. CSV 를 고친 뒤 다시 올려 주세요.</p><ul>' +
                    "".join("<li>" + esc(p) + "</li>" for p in problems[:50]) + "</ul></div>")
            return page(request, out)
        now = time.time()
        for k in [k for k, v in PENDING.items() if v[2] < now]:
            PENDING.pop(k, None)
        token = secrets.token_urlsafe(16)
        PENDING[token] = (user["uid"], rows, now + PENDING_TTL)
        out += ('<form method="post" action="/admin/year/roster/apply"><input type="hidden" name="token" value="' + token + '">'
                "<button>✅ 이대로 명단 올리기</button></form>"
                '<p class="muted">10분 안에 눌러 주세요. 파일은 서버에 저장하지 않아요.</p></div>')
        return page(request, out)

    async def roster_apply(request: Request):
        user, denied = post_guard(request)
        if denied:
            return denied
        f = await form_of(request)
        item = PENDING.get(f.get("token") or "")
        if not item or item[0] != user["uid"] or item[2] < time.time():
            return go("roster_expired")
        PENDING.pop(f.get("token"), None)
        rows = item[1]

        def work():
            if not store.upsert_roster(rows):
                return None
            return store.sync_roster()
        try:
            synced = await run_in_threadpool(work)
        except StoreError:
            synced = None
        if synced is None:
            return go("roster_fail")
        sm = RO.summary(rows)
        store.audit(user["uid"], "roster_upload", rows[0]["school_year"] if rows else None,
                    {**sm["roles"], "classes": len(sm["classes"]), "synced": synced})
        return go("roster_ok")

    def page_get(request: Request):
        return page(request)

    return [("/admin/year", page_get, ["GET"]), ("/admin/year/export", export, ["POST"]),
            ("/admin/year/archive", archive, ["POST"]), ("/admin/year/purge", purge, ["POST"]),
            ("/admin/year/settings", settings, ["POST"]), ("/admin/year/roster", roster_upload, ["POST"]),
            ("/admin/year/roster/apply", roster_apply, ["POST"])]
