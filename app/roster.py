"""학생·교사 명단 CSV 읽기·검증 (scripts/08_import_roster.py 와 관리자 '학년도 전환' 화면이 함께 씀).

CSV 열
  학생 : name,grade,class,number,email      (학생 이메일은 gmail.com 이어야 함)
  교사 : name,grade,class,subject,email     (name 이 admin 인 행은 관리자, 나머지는 교사. 관리자는 grade/class 비워도 됨)
문제 목록에는 행 번호와 이름만 쓰고 이메일은 쓰지 않는다.
"""
from __future__ import annotations

import csv
import io
import re

EMAIL_RE = re.compile(r"^[a-z0-9._%+\-]+@[a-z0-9\-]+(\.[a-z0-9\-]+)+$")
MAX_BYTES = 1_000_000          # 파일 하나 크기 (화면 업로드)
MAX_ROWS = 3000                # 학생 + 교사 행 수 (화면 업로드)


def decode_csv(data: bytes) -> str:
    """UTF-8(BOM 포함) 또는 엑셀 기본 저장(CP949). 둘 다 아니면 ValueError."""
    for enc in ("utf-8-sig", "cp949"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ValueError("CSV 글자 형식을 읽을 수 없어요. UTF-8 또는 엑셀 CSV 로 저장해 주세요.")


def read_rows(text: str) -> list[dict]:
    """머리글은 앞뒤 공백을 지우고 소문자로 맞춘다."""
    reader = csv.reader(io.StringIO(text.lstrip("﻿")))
    rows = list(reader)
    if not rows:
        return []
    head = [h.strip().lower() for h in rows[0]]
    return [{head[i]: (v or "").strip() for i, v in enumerate(r) if i < len(head)}
            for r in rows[1:] if any((v or "").strip() for v in r)]


def to_int(v):
    v = (v or "").strip()
    return int(v) if v else None


def build(students, teachers, year):
    """CSV 행 -> allowed_users 행 목록, 문제 목록."""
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


def summary(rows: list[dict]) -> dict:
    """{'roles': {student, teacher, admin}, 'classes': {(학년, 반): 학생 수}}"""
    roles = {k: sum(1 for r in rows if r["role"] == k) for k in ("student", "teacher", "admin")}
    classes: dict[tuple, int] = {}
    for r in rows:
        if r["role"] == "student" and r.get("grade") and r.get("class_no"):
            k = (r["grade"], r["class_no"])
            classes[k] = classes.get(k, 0) + 1
    return {"roles": roles, "classes": dict(sorted(classes.items()))}
