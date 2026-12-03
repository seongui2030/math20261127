r"""Supabase Storage 업로드 확인 (읽기 전용: 공개 주소로 파일이 열리는지만 본다. 아무것도 쓰지 않음).

로컬 data/ebsi/figures/<회차>_hsN/*.png 와 같은 경로가 버킷의 ebsi/hN/ 아래에 공개로 있는지 확인한다.

사용 예 (PowerShell, 06 적재 때 설정한 SUPABASE_URL 을 그대로 씀)
    python scripts\19_check_storage.py --grade 1
    python scripts\19_check_storage.py --grade 1 --bucket figures
"""
from __future__ import annotations
import argparse, os, sys, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def head(url: str) -> int:
    req = urllib.request.Request(url, method="HEAD")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return -1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--grade", type=int, required=True, choices=[1, 2, 3])
    ap.add_argument("--bucket", default="figures")
    ap.add_argument("--dir", type=Path, default=Path("data/ebsi/figures"))
    a = ap.parse_args()
    base_env = os.environ.get("FIGURE_BASE_URL", "").rstrip("/")
    url = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
    if base_env:
        base = base_env
    elif url:
        base = f"{url}/storage/v1/object/public/{a.bucket}"
    else:
        sys.exit("[중단] 환경변수 SUPABASE_URL (또는 FIGURE_BASE_URL) 을 먼저 설정하세요.")
    files = sorted(p for p in a.dir.glob(f"*_hs{a.grade}/*.png"))
    if not files:
        sys.exit(f"[중단] 로컬 그림이 없습니다: {a.dir}/*_hs{a.grade}/")
    rels = [f"ebsi/h{a.grade}/{p.parent.name}/{p.name}" for p in files]
    print(f"확인할 파일 {len(rels)}개 (회차 폴더 {len({p.parent.name for p in files})}개)")
    with ThreadPoolExecutor(max_workers=16) as ex:
        codes = list(ex.map(lambda r: head(f"{base}/{r}"), rels))
    bad = [(r, c) for r, c in zip(rels, codes) if c != 200]
    print(f"정상 {len(rels) - len(bad)}개 / 문제 {len(bad)}개")
    if bad:
        by_folder = {}
        for r, c in bad:
            by_folder.setdefault(r.split("/")[2], []).append((r, c))
        for k, v in sorted(by_folder.items()):
            print(f"  {k}: {len(v)}개 없음/열리지 않음 (예: {v[0][0]}, 응답 {v[0][1]})")
        print("  응답 400/404 = 파일이 없음(업로드 누락·경로 다름), 403 = 버킷이 Public 이 아님")
    else:
        print(f"모두 정상입니다. FIGURE_BASE_URL = {base}")


if __name__ == "__main__":
    main()
