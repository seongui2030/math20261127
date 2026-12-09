"""새 aihub_A.jsonl 에 더 이상 없는 aihub 문항(등급이 A -> B/C 로 바뀐 것)을 DB 에서 status='retired' 로 바꿉니다.
삭제하지 않고 '퇴역' 표시만 하므로 풀이 기록은 그대로 남고, 학생·교사 화면에는 나오지 않습니다 (화면은 draft/published 만 읽음).

    python scripts\\07_retire_missing.py --file data\\aihub_normalized\\aihub_A.jsonl            # 미리보기(변경 없음)
    python scripts\\07_retire_missing.py --file data\\aihub_normalized\\aihub_A.jsonl --apply    # 실제 반영
B 그림 문항(aihub_B_sel.jsonl)을 DB 에 넣은 뒤에는 반드시 두 파일을 함께 준다 (안 그러면 B 문항이 모두 퇴역됨):
    python scripts\\07_retire_missing.py --file data\\aihub_normalized\\aihub_A_fixed.jsonl,data\\aihub_normalized\\aihub_B_sel.jsonl
초등(aihub_elementary)을 넣은 뒤에도 안전하도록, 퇴역 대상은 '주어진 파일에 들어 있는 학년'의 문항으로만 좁힌다.
    예: A·B 두 파일(중1~고1)만 주면 초등(e3~e6) 문항은 건드리지 않는다. 초등을 정리하려면 초등 파일을 함께 준다.
환경변수: SUPABASE_URL, SUPABASE_SERVICE_KEY  (06_load_supabase.py 와 같음)
"""
import argparse
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def req(method, url, key, body=None, extra=None):
    h = {"apikey": key, "Content-Type": "application/json", **(extra or {})}
    if key.count(".") == 2:
        h["Authorization"] = f"Bearer {key}"
    r = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None, headers=h, method=method)
    with urllib.request.urlopen(r, timeout=60) as resp:
        return resp.read().decode("utf-8")


def retire_targets(db_rows: list[dict], keep_refs: set[str], keep_grades: set[str]) -> list[str]:
    """DB 문항 중 퇴역시킬 source_ref: 주어진 파일의 학년(grade_code)에 속하면서 파일에는 없는 것."""
    return sorted(r["source_ref"] for r in db_rows
                  if r.get("grade_code") in keep_grades and r["source_ref"] not in keep_refs)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", required=True,
                    help="적재 파일. 여러 개면 쉼표로 (예: aihub_A_fixed.jsonl,aihub_B_sel.jsonl) — "
                         "DB 에 있는 AI Hub 문항 파일을 모두 주지 않으면 빠진 파일의 문항이 퇴역됨")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    url, key = os.environ.get("SUPABASE_URL", "").strip().rstrip("/"), os.environ.get("SUPABASE_SERVICE_KEY", "").strip()
    if not url or not key:
        sys.exit("SUPABASE_URL 과 SUPABASE_SERVICE_KEY 환경변수가 필요합니다.")
    keep, grades = set(), set()
    for one in [s.strip() for s in a.file.split(",") if s.strip()]:
        for line in Path(one).open(encoding="utf-8"):
            if line.strip():
                r = json.loads(line)
                keep.add(r["source_ref"])
                grades.add(r.get("grade_code"))
    base = url + "/rest/v1/questions"
    db, start = [], 0
    while True:
        q = f"{base}?select=source_ref,grade_code&source=eq.aihub&status=in.(draft,review)&order=source_ref"
        part = json.loads(req("GET", q, key, extra={"Range-Unit": "items", "Range": f"{start}-{start + 999}"}))
        db += part
        if len(part) < 1000:
            break
        start += 1000
    gone = retire_targets(db, keep, grades)
    in_scope = sum(1 for r in db if r.get("grade_code") in grades)
    print(f"파일 학년 {sorted(g for g in grades if g)} | DB 의 aihub draft/review {len(db)}개 중 이 학년 {in_scope}개, "
          f"새 파일 {len(keep)}개 -> 퇴역 대상 {len(gone)}개 (다른 학년 {len(db) - in_scope}개는 건드리지 않음)")
    for g in gone[:20]:
        print("  ", g)
    if not a.apply:
        print("(미리보기입니다. 반영하려면 --apply 를 붙이세요)")
        return
    for i in range(0, len(gone), 50):
        chunk = gone[i:i + 50]
        refs = ",".join('"' + c + '"' for c in chunk)
        quoted = urllib.parse.quote(refs, safe=',"')
        req("PATCH", base + "?source=eq.aihub&source_ref=in.(" + quoted + ")", key,
            {"status": "retired"}, {"Prefer": "return=minimal"})
    print("반영 완료")


if __name__ == "__main__":
    main()
