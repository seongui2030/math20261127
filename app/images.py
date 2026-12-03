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
import urllib.request
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCAL_MAP = {"ebsi/h1/": ROOT / "data" / "ebsi" / "figures",
             "aihub/b/": ROOT / "data" / "aihub_normalized" / "figures"}     # AI Hub B 그림 문항 (22_aihub_b_figures.py)


@lru_cache(maxsize=512)
def _load_one(path: str):
    from PIL import Image
    path = (path or "").strip().lstrip("/")
    if not path or ".." in path:
        return None
    base = os.environ.get("FIGURE_BASE_URL", "").rstrip("/")
    try:
        if base:
            with urllib.request.urlopen(f"{base}/{path}", timeout=15) as r:
                return Image.open(io.BytesIO(r.read())).convert("RGB")
        for prefix, folder in LOCAL_MAP.items():
            if path.startswith(prefix):
                f = folder / path[len(prefix):]
                if f.is_file():
                    return Image.open(f).convert("RGB")
    except Exception:
        return None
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
