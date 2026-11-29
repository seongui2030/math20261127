"""문항·단원 불러오기. 두 가지 방식을 지원합니다.

  local     : data/aihub_normalized/aihub_A.jsonl 파일에서 읽음 (기본값, 키·인터넷 불필요)
  supabase  : questions 표에서 읽음 (환경변수 SUPABASE_URL, SUPABASE_SERVICE_KEY 필요, 서버에서만 사용)

어느 쪽이든 '어떤 문항을 학생에게 보여 줄지'는 여기서 정합니다.
  teacher 모드 : status 가 draft 또는 published 인 문항 모두
  student 모드 : status 가 published 이고 rights_status 가 cleared 인 문항만
"""
from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LOCAL = ROOT / "data" / "aihub_normalized" / "aihub_A.jsonl"
UNITS_YAML = ROOT / "configs" / "curriculum_units.yaml"

COLUMNS = ("id,source,source_ref,grade_code,unit_id,difficulty,qtype,stem_md,choices,"
           "figure_description,figure_path,answer,accepted_answers,solution_md,status,rights_status,source_meta")


def _finish(row: dict) -> dict:
    """엔진이 쓰는 형태로 맞춘다 (answer_display 는 source_meta 에 들어 있음)."""
    row = dict(row)
    row["id"] = str(row.get("id") or row.get("source_ref"))
    meta = row.get("source_meta") or {}
    if isinstance(meta, str):
        try:
            meta = json.loads(meta)
        except ValueError:
            meta = {}
    row["answer_display"] = meta.get("answer_display_md") or row.get("answer")
    if isinstance(row.get("choices"), str):
        row["choices"] = json.loads(row["choices"])
    return row


def _visible(row: dict, mode: str) -> bool:
    status = row.get("status", "draft")
    if mode == "teacher":
        return status in ("draft", "published")
    return status == "published" and row.get("rights_status") == "cleared"


visible_for = _visible          # 외부에서 쓰는 이름: visible_for(row, "teacher"|"student")


def load_local(path: Path | None = None, mode: str = "teacher") -> list[dict]:
    path = Path(path or os.environ.get("LOCAL_QUESTIONS") or DEFAULT_LOCAL)
    if not path.exists():
        raise FileNotFoundError(f"문항 파일이 없습니다: {path}")
    out = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                r = _finish(json.loads(line))
                if _visible(r, mode):
                    out.append(r)
    return out


def load_supabase(mode: str = "teacher", page: int = 1000) -> list[dict]:
    url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    key = os.environ.get("SUPABASE_SERVICE_KEY", "")
    if not url or not key:
        raise RuntimeError("SUPABASE_URL 과 SUPABASE_SERVICE_KEY 환경변수가 필요합니다.")
    headers = {"apikey": key}
    if key.startswith("eyJ"):                       # 예전 방식(JWT) 키만 Authorization 도 필요
        headers["Authorization"] = f"Bearer {key}"
    if mode == "teacher":
        flt = "status=in.(draft,published)"
    else:
        flt = "status=eq.published&rights_status=eq.cleared"
    rows, start = [], 0
    while True:
        q = f"{url}/rest/v1/questions?select={urllib.parse.quote(COLUMNS, safe=',')}&{flt}&order=id"
        req = urllib.request.Request(q, headers=dict(headers, Range=f"{start}-{start + page - 1}",
                                                     **{"Range-Unit": "items"}))
        with urllib.request.urlopen(req, timeout=60) as resp:
            batch = json.loads(resp.read().decode("utf-8"))
        rows += [_finish(r) for r in batch]
        if len(batch) < page:
            return rows
        start += page


def load_questions(mode: str = "teacher", source: str | None = None) -> list[dict]:
    source = source or os.environ.get("DATA_SOURCE", "local")
    return load_supabase(mode) if source == "supabase" else load_local(mode=mode)


def _yaml() -> dict:
    import yaml
    return yaml.safe_load(UNITS_YAML.read_text(encoding="utf-8"))


def load_units() -> list[dict]:
    """pilot 단원만. [{'id','name','level','areas'}...]"""
    return [{"id": u["id"], "name": u["name"], "level": u["level"], "areas": list(u.get("areas") or [])}
            for u in _yaml()["units"] if u.get("pilot")]


def load_areas() -> list[dict]:
    """영역 카드용. [{'id','name'}...] (sort_order 순)"""
    return [{"id": a["id"], "name": a["name"]} for a in sorted(_yaml()["areas"], key=lambda a: a["sort_order"])]
