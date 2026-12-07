"""관리자 '📦 학년도 전환' (/admin/year): 내보내기 -> 익명 통계 -> 개인정보 파기 -> 새 학교 설정·명단 업로드.
가짜 저장소만 쓴다(실제 DB 는 지우지 않음)."""
import io
import unittest
import zipfile

from app import admin_year as AY
from app.store import StoreError
from tests.test_dashboards import CFG, FakeStore, call, cookie_for, make_app, run

STU = "name,grade,class,number,email\n김하나,1,1,1,hana@gmail.com\n이둘,1,2,3,dul@gmail.com\n"
TEA = "name,grade,class,subject,email\n홍선생,1,1,수학,t@school.kr\n"


class YearStore(FakeStore):
    def __init__(self):
        super().__init__()
        self.settings = {"school_name": "가나고등학교", "school_year": 2026, "term_start": "2026-03-02"}
        self.audits, self.calls, self.upserted, self.synced, self.saved = [], [], [], 0, None
        self.missing = set()

    def school_settings(self): return dict(self.settings) if self.settings is not None else None

    def save_school_settings(self, name, year, term_start, by):
        self.saved = (name, year, term_start, by)
        self.settings = {"school_name": name, "school_year": year, "term_start": term_start}
        return True

    def audit(self, actor, action, year, detail): self.audits.append((actor, action, year, detail)); return True
    def audited(self, action, year): return any(a[1] == action and a[2] == year for a in self.audits)

    def export_rows(self, path):
        table = path.split("?")[0]
        if table in self.missing:
            raise StoreError("없는 표")
        if table == "answer_log":
            return [{"student_id": "s1", "qid": "Q1", "correct": True, "meta": {"a": 1}}]
        return [{"id": table + "-1", "name": "김하나"}]

    def rollover_preview(self, year):
        self.calls.append(("preview", year))
        return {"students": 312, "teachers": 18, "roster_rows": 330, "answers": 41230, "notes": 57, "classes": 10, "calendar": 4}

    def rollover_archive(self, year): self.calls.append(("archive", year)); return 1234
    def rollover_purge(self, year, confirm): self.calls.append(("purge", year, confirm)); return {"students": 312}
    def upsert_roster(self, rows): self.upserted.extend(rows); return True
    def sync_roster(self): self.synced += 1; return 3


def multipart(fields: dict, files: dict) -> tuple[bytes, str]:
    b = "----testboundary7MA4YWxk"
    out = io.BytesIO()
    for k, v in fields.items():
        out.write(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    for k, (fname, data) in files.items():
        out.write(f'--{b}\r\nContent-Disposition: form-data; name="{k}"; filename="{fname}"\r\nContent-Type: text/csv\r\n\r\n'.encode())
        out.write(data + b"\r\n")
    out.write(f"--{b}--\r\n".encode())
    return out.getvalue(), b


async def call_multipart(app, path, cookies, fields, files, origin=None):
    body, b = multipart(fields, files)
    headers = [(b"host", b"localhost:7860"), (b"content-type", f"multipart/form-data; boundary={b}".encode()),
               (b"cookie", "; ".join(f"{k}={v}" for k, v in cookies.items()).encode())]
    if origin:
        headers.append((b"origin", origin.encode()))
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "http",
             "path": path, "raw_path": path.encode(), "query_string": b"", "headers": headers,
             "server": ("localhost", 7860), "client": ("c", 1), "root_path": ""}
    out = {"status": None, "headers": [], "body": b""}
    sent = False

    async def receive():
        nonlocal sent
        if sent:
            return {"type": "http.disconnect"}
        sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(m):
        if m["type"] == "http.response.start":
            out["status"], out["headers"] = m["status"], m["headers"]
        elif m["type"] == "http.response.body":
            out["body"] += m.get("body", b"")
    await app(scope, receive, send)
    out["text"] = out["body"].decode("utf-8", "replace")
    out["loc"] = next((v.decode() for k, v in out["headers"] if k == b"location"), None)
    return out


class YearBase(unittest.TestCase):
    def setUp(self):
        AY.PENDING.clear()
        self.store = YearStore()
        self.app = make_app(self.store)
        self.adm = cookie_for("a1", "admin", "seongui2030@gmail.com")
        self.tea, self.stu = cookie_for("t1", "teacher"), cookie_for("s1", "student")

    def get(self, query="", cookies=None):
        return run(call(self.app, "/admin/year", cookies=cookies or self.adm, query=query))

    def post(self, path, form=None, cookies=None, origin=None):
        return run(call(self.app, path, "POST", cookies or self.adm, form or {}, origin=origin))

    def upload(self, stu=STU, tea=TEA, cookies=None, origin=None, enc="utf-8-sig"):
        files = {}
        if stu is not None:
            files["students"] = ("s.csv", stu.encode(enc))
        if tea is not None:
            files["teachers"] = ("t.csv", tea.encode(enc))
        return run(call_multipart(self.app, "/admin/year/roster", cookies or self.adm, {}, files, origin))


class TestAccess(YearBase):
    def test_admin_only(self):
        for ck in (self.tea, self.stu):
            self.assertEqual(self.get(cookies=ck)["status"], 403)
            for p in ("/admin/year/export", "/admin/year/archive", "/admin/year/purge", "/admin/year/settings",
                      "/admin/year/roster/apply"):
                self.assertEqual(self.post(p, {"confirm": "가나고등학교"}, cookies=ck)["status"], 403, p)
            self.assertEqual(self.upload(cookies=ck)["status"], 403)
        self.assertEqual(self.store.calls, [])
        self.assertEqual(self.store.upserted, [])

    def test_cross_site_rejected(self):
        for p in ("/admin/year/export", "/admin/year/archive", "/admin/year/purge", "/admin/year/settings"):
            self.assertEqual(self.post(p, {"confirm": "가나고등학교"}, origin="https://evil.example")["status"], 403, p)
        self.assertEqual(self.upload(origin="https://evil.example")["status"], 403)

    def test_login_required(self):
        self.assertEqual(run(call(self.app, "/admin/year"))["loc"], "/login")

    def test_admin_nav_link(self):
        t = run(call(self.app, "/admin", cookies=self.adm))["text"]
        self.assertIn('href="/admin/year"', t)
        self.assertNotIn('href="/admin/year"', run(call(self.app, "/me", cookies=self.stu))["text"])

    def test_without_009_tables(self):
        self.store.settings = None
        t = self.get()["text"]
        self.assertIn("009_year_rollover.sql", t)


class TestPage(YearBase):
    def test_status_and_steps(self):
        t = self.get()["text"]
        self.assertIn("가나고등학교", t)
        self.assertIn("2026학년도", t)
        for step in ("① ", "② ", "③ ", "④ "):
            self.assertIn(step, t)
        self.assertIn('action="/admin/year/export"', t)
        self.assertIn("disabled", t.split('action="/admin/year/purge"')[1].split("</form>")[0])   # ①·② 전에는 파기 버튼 꺼짐

    def test_preview_counts(self):
        t = self.get("preview=1")["text"]
        self.assertIn(("preview", 2026), self.store.calls)
        self.assertIn("312", t)
        self.assertIn("41,230", t)


class TestExportArchive(YearBase):
    def test_export_zip(self):
        r = self.post("/admin/year/export")
        self.assertEqual(r["status"], 200)
        ctype = next(v.decode() for k, v in r["headers"] if k == b"content-type")
        self.assertIn("application/zip", ctype)
        z = zipfile.ZipFile(io.BytesIO(r["body"]))
        names = set(z.namelist())
        for n in ("README.txt", "allowed_users.csv", "profiles.csv", "answer_log.csv", "counseling_notes.csv",
                  "calendar_exceptions.csv"):
            self.assertIn(n, names)
        data = z.read("answer_log.csv")
        self.assertTrue(data.startswith("﻿".encode("utf-8")))           # 엑셀에서 한글이 깨지지 않게
        self.assertIn('"{""a"": 1}"', data.decode("utf-8-sig"))              # json 열은 글자로
        self.assertEqual(self.store.audits[-1][:3], ("a1", "export", 2026))
        self.assertNotIn("@", str(self.store.audits[-1][3]))

    def test_optional_table_missing_is_listed(self):
        self.store.missing = {"mentoring_log"}
        z = zipfile.ZipFile(io.BytesIO(self.post("/admin/year/export")["body"]))
        self.assertNotIn("mentoring_log.csv", z.namelist())
        self.assertIn("mentoring_log", z.read("README.txt").decode("utf-8-sig"))

    def test_required_table_failure(self):
        self.store.missing = {"answer_log"}
        r = self.post("/admin/year/export")
        self.assertEqual(r["status"], 503)
        self.assertFalse(any(a[1] == "export" for a in self.store.audits))

    def test_archive(self):
        r = self.post("/admin/year/archive")
        self.assertEqual(r["loc"], "/admin/year?msg=archive_ok")
        self.assertIn(("archive", 2026), self.store.calls)
        self.assertEqual(self.store.audits[-1][1:3], ("archive", 2026))


class TestPurge(YearBase):
    def purge(self, confirm="가나고등학교"):
        return self.post("/admin/year/purge", {"confirm": confirm})

    def test_requires_export_and_archive_first(self):
        self.assertEqual(self.purge()["loc"], "/admin/year?msg=purge_order")
        self.post("/admin/year/export")
        self.assertEqual(self.purge()["loc"], "/admin/year?msg=purge_order")
        self.assertFalse(any(c[0] == "purge" for c in self.store.calls))

    def test_wrong_confirm(self):
        self.post("/admin/year/export")
        self.post("/admin/year/archive")
        for bad in ("", "가나고", "가나고등학교 "[:-2]):
            self.assertEqual(self.purge(bad)["loc"], "/admin/year?msg=purge_confirm", bad)
        self.assertFalse(any(c[0] == "purge" for c in self.store.calls))

    def test_purge_runs(self):
        self.post("/admin/year/export")
        self.post("/admin/year/archive")
        r = self.purge(" 가나고등학교 ")
        self.assertEqual(r["loc"], "/admin/year?msg=purge_ok")
        self.assertIn(("purge", 2026, "가나고등학교"), self.store.calls)
        self.assertEqual(self.store.audits[-1][1:3], ("purge", 2026))

    def test_purge_failure(self):
        self.post("/admin/year/export")
        self.post("/admin/year/archive")

        def boom(year, confirm):
            raise StoreError("x")
        self.store.rollover_purge = boom
        self.assertEqual(self.purge()["loc"], "/admin/year?msg=purge_fail")
        self.assertFalse(any(a[1] == "purge" for a in self.store.audits))


class TestSettings(YearBase):
    def test_save(self):
        r = self.post("/admin/year/settings", {"school_name": " 다라고등학교 ", "school_year": "2027", "term_start": "2027-03-02"})
        self.assertEqual(r["loc"], "/admin/year?msg=settings_ok")
        self.assertEqual(self.store.saved, ("다라고등학교", 2027, "2027-03-02", "a1"))
        self.assertEqual(self.store.audits[-1][1:3], ("settings", 2027))

    def test_invalid(self):
        for f in ({"school_name": "", "school_year": "2027"}, {"school_name": "가", "school_year": "20x7"},
                  {"school_name": "가", "school_year": "1999"}, {"school_name": "가", "school_year": "2027", "term_start": "3월"}):
            self.assertEqual(self.post("/admin/year/settings", f)["loc"], "/admin/year?msg=settings_bad", f)
        self.assertIsNone(self.store.saved)


class TestRosterUpload(YearBase):
    def test_preview_then_apply(self):
        r = self.upload()
        self.assertEqual(r["status"], 200)
        t = r["text"]
        self.assertIn("학생 2명", t)
        self.assertIn("교사 1명", t)
        self.assertIn("1학년 1반", t)
        self.assertNotIn("hana@gmail.com", t)                       # 화면에 이메일을 보이지 않음
        self.assertNotIn("t@school.kr", t)
        self.assertEqual(self.store.upserted, [])                   # 미리보기에서는 올리지 않음
        token = t.split('name="token" value="')[1].split('"')[0]
        r = self.post("/admin/year/roster/apply", {"token": token})
        self.assertEqual(r["loc"], "/admin/year?msg=roster_ok")
        self.assertEqual(len(self.store.upserted), 3)
        self.assertTrue(all(x["school_year"] == 2026 for x in self.store.upserted))
        self.assertEqual(self.store.synced, 1)
        self.assertEqual(self.store.audits[-1][1], "roster_upload")
        self.assertNotIn("@", str(self.store.audits[-1][3]))
        self.assertEqual(self.post("/admin/year/roster/apply", {"token": token})["loc"], "/admin/year?msg=roster_expired")

    def test_problems_block_apply(self):
        bad = STU + "다,1,1,4,not-an-email\n"
        t = self.upload(stu=bad)["text"]
        self.assertIn("4행(다)", t)
        self.assertNotIn('name="token"', t)
        self.assertEqual(AY.PENDING, {})

    def test_admin_self_stays_admin(self):
        tea = TEA + "관리자선생,,,정보,seongui2030@gmail.com\n"
        t = self.upload(tea=tea)["text"]
        token = t.split('name="token" value="')[1].split('"')[0]
        self.post("/admin/year/roster/apply", {"token": token})
        me = next(x for x in self.store.upserted if x["email"] == "seongui2030@gmail.com")
        self.assertEqual(me["role"], "admin")

    def test_cp949_csv(self):
        t = self.upload(enc="cp949")["text"]
        self.assertIn("학생 2명", t)

    def test_no_files_or_too_big(self):
        self.assertIn("파일을 골라", self.upload(stu=None, tea=None)["text"])
        big = "name,grade,class,number,email\n" + "가,1,1,1,a@gmail.com\n" * 60000
        self.assertIn("너무 커요", self.upload(stu=big)["text"])

    def test_token_belongs_to_uploader_and_expires(self):
        t = self.upload()["text"]
        token = t.split('name="token" value="')[1].split('"')[0]
        other = cookie_for("a2", "admin", "other@gmail.com")
        self.assertEqual(self.post("/admin/year/roster/apply", {"token": token}, cookies=other)["loc"],
                         "/admin/year?msg=roster_expired")
        AY.PENDING[token] = (AY.PENDING[token][0], AY.PENDING[token][1], 0)        # 만료
        self.assertEqual(self.post("/admin/year/roster/apply", {"token": token})["loc"], "/admin/year?msg=roster_expired")
        self.assertEqual(self.store.upserted, [])

    def test_save_failure(self):
        t = self.upload()["text"]
        token = t.split('name="token" value="')[1].split('"')[0]
        self.store.upsert_roster = lambda rows: False
        self.assertEqual(self.post("/admin/year/roster/apply", {"token": token})["loc"], "/admin/year?msg=roster_fail")


if __name__ == "__main__":
    unittest.main()
