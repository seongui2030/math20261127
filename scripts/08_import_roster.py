"""학생·교사 CSV 를 허용 명단(allowed_users)으로 올립니다. (먼저 db/003_roster.sql 을 Supabase 에서 실행하세요)

    python scripts\\08_import_roster.py --students data\\roster\\grade_1.csv --teachers data\\roster\\teacher.csv --dry-run
    python scripts\\08_import_roster.py --students data\\roster\\grade_1.csv --teachers data\\roster\\teacher.csv

CSV 열
  학생 : name,grade,class,number,email      (학생 이메일은 gmail.com 이어야 함)
  교사 : name,grade,class,subject,email     (name 이 admin 인 행은 관리자, 나머지는 교사. 관리자는 grade/class 비워도 됨)
환경변수: SUPABASE_URL, SUPABASE_SERVICE_KEY (서버용 secret 키. 채팅·코드·GitHub 에 쓰지 마세요)
같은 이메일을 다시 올리면 내용이 갱신됩니다(중복 행이 생기지 않음). 화면에는 이메일을 출력하지 않습니다.
"""
import argparse
import csv
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

EMAIL_RE = re.compile(r"^[a-z0-9._%+\-]+@[a-z0-9\-]+(\.[a-z0-9\-]+)+$")


def read_csv(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def to_int(v):
    v = (v or "").strip()
    return int(v) if v else None


def build(students, teachers, year):
    out, problems = [], []
    for i, r in enumerate(students, 2):
        email = (r.get("email") or "").strip().lower()
        name = (r.get("name") or "").strip()
        if not EMAIL_RE.match(email) or not email.endswith("@gmail.com"):
            problems.append(f"학생 {i}행({name}): 이메일 형식 이상")
            continue
        try:
            out.append({"email": email, "name": name, "role": "student", "school_year": year,
                        "grade": to_int(r.get("grade")), "class_no": to_int(r.get("class")),
                        "student_no": to_int(r.get("number")), "subject": None})
        except ValueError:
            problems.append(f"학생 {i}행({name}): 학년·반·번호가 숫자가 아님")
    for i, r in enumerate(teachers, 2):
        email = (r.get("email") or "").strip().lower()
        name = (r.get("name") or "").strip()
        if not EMAIL_RE.match(email):
            problems.append(f"교사 {i}행({name}): 이메일 형식 이상")
            continue
        role = "admin" if name.lower() == "admin" else "teacher"
        try:
            out.append({"email": email, "name": name, "role": role, "school_year": year,
                        "grade": to_int(r.get("grade")), "class_no": to_int(r.get("class")),
                        "student_no": None, "subject": (r.get("subject") or "").strip() or None})
        except ValueError:
            problems.append(f"교사 {i}행({name}): 학년·반이 숫자가 아님")
    seen, dup = set(), []
    for r in out:
        if r["email"] in seen:
            dup.append(r["name"])
        seen.add(r["email"])
    if dup:
        problems.append(f"이메일이 겹치는 사람: {', '.join(dup)}")
    return out, problems


def call(method, url, key, body=None, extra=None):
    h = {"apikey": key, "Content-Type": "application/json", **(extra or {})}
    if key.count(".") == 2:
        h["Authorization"] = "Bearer " + key
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8") if body is not None else None,
                                 headers=h, method=method)
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read().decode("utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--students", type=Path, nargs="*", default=[])
    ap.add_argument("--teachers", type=Path, nargs="*", default=[])
    ap.add_argument("--year", type=int, default=2026, help="학년도 (기본 2026)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    students = [r for p in a.students for r in read_csv(p)]
    teachers = [r for p in a.teachers for r in read_csv(p)]
    rows, problems = build(students, teachers, a.year)
    roles = {k: sum(1 for r in rows if r["role"] == k) for k in ("student", "teacher", "admin")}
    classes = sorted({(r["grade"], r["class_no"]) for r in rows if r["role"] == "student"})
    print(f"읽음: 학생 {roles['student']}명, 교사 {roles['teacher']}명, 관리자 {roles['admin']}명 / 학급 {len(classes)}개")
    if problems:
        print("[문제]")
        for p in problems:
            print("  -", p)
        sys.exit("문제를 고친 뒤 다시 실행하세요. (아무것도 올리지 않았습니다)")
    if roles["admin"] < 1:
        sys.exit("관리자(name 이 admin 인 행)가 없습니다. 올리지 않았습니다.")
    if a.dry_run:
        print("(미리보기: 검사만 했고 올리지 않았습니다)")
        return
    url, key = os.environ.get("SUPABASE_URL", "").strip().rstrip("/"), os.environ.get("SUPABASE_SERVICE_KEY", "").strip()
    if not url or not key:
        sys.exit("SUPABASE_URL 과 SUPABASE_SERVICE_KEY 환경변수가 필요합니다.")
    if key.startswith("sb_publishable_"):
        sys.exit("publishable 키입니다. Secret key 또는 service_role 키가 필요합니다.")
    base = url + "/rest/v1"
    for i in range(0, len(rows), 100):
        call("POST", base + "/allowed_users?on_conflict=email", key, rows[i:i + 100],
             {"Prefer": "resolution=merge-duplicates,return=minimal"})
    n = call("POST", base + "/rpc/sync_roster", key, {})
    print(f"명단 {len(rows)}명 올림. 이미 가입한 사람 중 {n.strip()}명의 역할·학급을 명단대로 맞췄습니다.")


if __name__ == "__main__":
    main()
