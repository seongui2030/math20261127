"""문제·해설 그림 불러오기. DB 에는 Storage 기준 상대 경로(예: ebsi/h1/2025_10_hs1/q29_fig1.png)만 들어 있다.

어디서 읽는지 (환경변수)
    FIGURE_BASE_URL     설정하면 이 주소 + 경로로 내려받음.
                        예: https://<프로젝트>.supabase.co/storage/v1/object/public/<버킷>
    (설정 안 하면)      내 PC: 'ebsi/h1/' 는 data/ebsi/figures/, 'aihub/b/' 는 data/aihub_normalized/figures/ 에서 찾음 (개발·시험용)
여러 장이면 세로로 이어 붙인 그림 한 장으로 돌려준다(화면에 Image 하나로 보이게). 못 읽으면 None — 그림이 없어도 풀이는 계속됨.
"""
from __future__ import annotations

import io
import os
import urllib.error
import urllib.request
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCAL_MAP = {"ebsi/h1/": ROOT / "data" / "ebsi" / "figures",
             "aihub/b/": ROOT / "data" / "aihub_normalized" / "figures"}     # AI Hub B 그림 문항 (22_aihub_b_figures.py)


UA = {"User-Agent": "math-tutor/1.0"}      # 기본 'Python-urllib' 은 CDN 이 막는 경우가 있어 이름을 붙임


def _base_url() -> str:
    """FIGURE_BASE_URL (Space 변수에 붙여 넣을 때 섞이는 앞뒤 공백·줄바꿈·끝의 / 는 지움. 공백이 남으면 Storage 가 400)"""
    return os.environ.get("FIGURE_BASE_URL", "").strip().rstrip("/")


@lru_cache(maxsize=512)
def _fetch(path: str):
    """그림 한 장. 못 읽으면 예외를 던진다 -> lru_cache 는 예외를 기억하지 않으므로 실패는 다음에 다시 시도된다.
    (전에는 실패한 None 까지 기억해서, Storage 업로드 전이나 일시 오류 때 한 번 실패한 그림이 Space 재시작 전까지 안 보였음)"""
    from PIL import Image
    base = _base_url()
    if base:
        req = urllib.request.Request(f"{base}/{path}", headers=UA)
        with urllib.request.urlopen(req, timeout=15) as r:
            return Image.open(io.BytesIO(r.read())).convert("RGB")
    for prefix, folder in LOCAL_MAP.items():
        if path.startswith(prefix):
            f = folder / path[len(prefix):]
            if f.is_file():
                return Image.open(f).convert("RGB")
    raise FileNotFoundError(path)


def _load_one(path: str):
    path = (path or "").strip().lstrip("/")
    if not path or ".." in path:
        return None
    try:
        return _fetch(path)
    except Exception as e:
        # HF Logs 에서 원인 확인용. 공개 주소(키·토큰 없음)와 Storage 가 돌려준 이유(본문 앞부분)를 함께 남긴다.
        # Supabase Storage 는 파일·버킷이 없을 때 404 가 아니라 400 + {"error":"not_found"} 를 돌려준다.
        why = ""
        if isinstance(e, urllib.error.HTTPError):
            try:
                why = " | " + e.read(300).decode("utf-8", "replace").replace("\n", " ")
            except Exception:
                pass
        base = _base_url()
        url = f" | 주소 {base}/{path}" if base else ""
        print(f"[그림 실패] {path}: {type(e).__name__} {e}{why}{url}")
        return None


def load_stack(paths) -> object | None:
    """경로 목록 -> 세로로 이어 붙인 PIL 이미지 하나 (없으면 None)"""
    from PIL import Image
    ims = [im for im in (_load_one(p) for p in (paths or [])) if im is not None]
    if not ims:
        return None
    if len(ims) == 1:
        return ims[0]
    w = max(i.width for i in ims)
    h = sum(i.height for i in ims) + 16 * (len(ims) - 1)
    out = Image.new("RGB", (w, h), "white")
    y = 0
    for i in ims:
        out.paste(i, (0, y))
        y += i.height + 16
    return out
