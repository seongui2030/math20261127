r"""신고 문항 조회 도구: 오류 신고 CSV -> 로컬 원본 문항(지문·보기·정답·허용 답·해설·그림)을 한 파일로 묶는다.
(DB 에 접속하지 않음. 로컬 적재 파일만 읽음. 결과는 GitHub 에 올라가지 않는 data/review/ 에 씀)

    python tools\review\report_lookup.py data\review\question_reports.csv
    python tools\review\report_lookup.py data\review\reports.csv --out data\review --date 20261208

입력 CSV (둘 다 됨, UTF-8/BOM)
  관리자 화면 /admin/reports.csv : qid,source,source_ref,unit_id,difficulty,status,hidden,reporters,kinds,notes,last_at
  Supabase SQL 결과(신고 한 줄씩) : qid,source,source_ref,...,kind,note,screen,status,created_at  -> 문항별로 묶음
찾는 곳 (app.data_source.DEFAULT_LOCAL 과 같음)
  data/aihub_normalized/aihub_A_fixed.jsonl, aihub_B_sel.jsonl, data/ebsi/load/ebsi_h1~h3.jsonl
결과
  data/review/report_bundle_YYYYMMDD.md   사람이 읽는 묶음 (정답·해설 포함 -> 개인 PC/data 안에서만)
  data/review/report_bundle_YYYYMMDD.json  같은 내용 (스킬 /report-triage 가 읽음)
화면에는 건수만 출력한다(지문·정답·메모는 출력하지 않음).
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
DEFAULT_OUT = ROOT / "data" / "review"

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def default_files() -> list[Path]:
    from app.data_source import DEFAULT_LOCAL
    return [Path(p) for p in DEFAULT_LOCAL.split(",") if p.strip()]


def default_fig_map() -> dict:
    from app.images import LOCAL_MAP
    return dict(LOCAL_MAP)


def route_of(file_name: str) -> str:
    """원본 파일 -> 고치는 방법."""
    n = file_name.lower()
    if n.startswith("aihub_a"):
        return ("AI Hub A: tools/review/aihub_ov_batchNN.py(손 보정, 다음 번호) -> python tools/review/aihub_ov_all.py -> "
                "python scripts/21_aihub_fix.py -> (사용자) 06_load_supabase.py --file data/aihub_normalized/aihub_A_fixed.jsonl "
                "--refresh --with-solution (제외했으면 07 퇴역, A·B 두 파일 함께) -> Space 재시작")
    if n.startswith("aihub_b"):
        return ("AI Hub B: tools/review/aihub_b_ov*.py(손 보정) -> python scripts/22_aihub_b_figures.py -> "
                "(사용자) 06_load_supabase.py --file data/aihub_normalized/aihub_B_sel.jsonl (그림은 Storage aihub/b/) "
                "-> 07 은 A·B 두 파일 함께 -> Space 재시작")
    if n.startswith("ebsi"):
        return "EBSi: 변환기·data/ebsi/review 수정 -> h1·h2·h3 회귀 확인 -> 적재 파일 재생성 -> (사용자) 적재 -> 사람 확인 필요"
    return "알 수 없는 파일: 사람 확인 필요"


def load_index(files) -> dict[str, tuple[dict, str]]:
    """source_ref·id -> (문항, 파일 이름). 뒤 파일이 앞 파일을 덮지 않는다(먼저 찾은 것 유지)."""
    index: dict[str, tuple[dict, str]] = {}
    for p in files:
        p = Path(p)
        if not p.exists():
            continue
        with p.open(encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                r = json.loads(line)
                for key in (r.get("source_ref"), r.get("id")):
                    if key and str(key) not in index:
                        index[str(key)] = (r, p.name)
    return index


def _kinds(text: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for part in (text or "").split(";"):
        if ":" in part:
            k, n = part.split(":", 1)
            try:
                out[k.strip()] = out.get(k.strip(), 0) + int(n)
            except ValueError:
                continue
        elif part.strip():
            out[part.strip()] = out.get(part.strip(), 0) + 1
    return out


def read_reports(path) -> list[dict]:
    """관리자 CSV(문항별 한 줄) 또는 SQL 결과(신고별 한 줄)를 문항별 목록으로."""
    text = Path(path).read_text(encoding="utf-8-sig")
    rows = list(csv.DictReader(io.StringIO(text)))
    groups: dict[str, dict] = {}
    for r in rows:
        r = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items()}
        qid = r.get("qid") or r.get("source_ref")
        if not qid:
            continue
        g = groups.setdefault(qid, {"qid": qid, "source": r.get("source", ""), "source_ref": r.get("source_ref", ""),
                                    "unit_id": r.get("unit_id", ""), "difficulty": r.get("difficulty", ""),
                                    "status": r.get("status", ""), "hidden": r.get("hidden", ""), "kinds": {},
                                    "notes": [], "screens": [], "reporters": 0, "last_at": ""})
        if "kinds" in r:                                        # 관리자 CSV
            for k, n in _kinds(r.get("kinds", "")).items():
                g["kinds"][k] = g["kinds"].get(k, 0) + n
            g["notes"] += [x.strip() for x in r.get("notes", "").split(" / ") if x.strip()]
            try:
                g["reporters"] += int(r.get("reporters") or 0)
            except ValueError:
                pass
            g["last_at"] = max(g["last_at"], r.get("last_at", ""))
        else:                                                   # SQL 결과: 신고 한 줄씩
            k = r.get("kind", "")
            if k:
                g["kinds"][k] = g["kinds"].get(k, 0) + 1
            if r.get("note"):
                g["notes"].append(r["note"])
            if r.get("screen") and r["screen"] not in g["screens"]:
                g["screens"].append(r["screen"])
            g["reporters"] += 1
            g["last_at"] = max(g["last_at"], r.get("created_at", ""))
        for key in ("source", "source_ref", "unit_id", "difficulty"):
            g[key] = g[key] or r.get(key, "")
    return list(groups.values())


def _figures(item: dict, fig_map: dict) -> list[dict]:
    paths = list(item.get("figure_paths") or ([item["figure_path"]] if item.get("figure_path") else []))
    if item.get("item_image_path"):
        paths.append(item["item_image_path"])
    out = []
    for p in paths:
        local = next((Path(base) / p[len(pre):] for pre, base in fig_map.items() if p.startswith(pre)), ROOT / p)
        out.append({"path": p, "exists": local.exists()})
    return out


def build_bundle(reports: list[dict], index: dict, fig_map: dict | None = None) -> list[dict]:
    fig_map = default_fig_map() if fig_map is None else fig_map
    out = []
    for g in reports:
        hit = index.get(g.get("source_ref") or "") or index.get(g["qid"])
        item, fname = (hit if hit else (None, ""))
        keep = None
        if item:
            keep = {k: item.get(k) for k in ("source", "source_ref", "unit_id", "difficulty", "qtype", "stem_md", "choices",
                                              "answer", "accepted_answers", "solution_md", "figure_description")}
        out.append({**g, "item": keep, "file": fname,
                    "figures": _figures(item, fig_map) if item else [],
                    "route": route_of(fname) if item else "로컬에 없음: 원본 파일에서 찾지 못함 (초안·EBSi 미적재·번호 확인) -> 사람 확인 필요"})
    return out


def _md_value(v) -> str:
    return "" if v is None else str(v)


def render_md(bundle: list[dict], source_name: str) -> str:
    lines = [f"# 신고 문항 묶음 ({source_name})", "",
             f"문항 {len(bundle)}개 · 로컬에서 찾음 {sum(1 for b in bundle if b['item'])}개 · 못 찾음 "
             f"{sum(1 for b in bundle if not b['item'])}개", "",
             "> 정답·해설이 들어 있습니다. GitHub 에 올리지 말고 data/ 안에서만 보관하세요.", ""]
    for i, b in enumerate(bundle, 1):
        it = b["item"] or {}
        lines += [f"## {i}. {b.get('source_ref') or b['qid']}", "",
                  f"- qid: `{b['qid']}` · 출처: {b.get('source') or it.get('source') or '?'} · 단원 {b.get('unit_id') or it.get('unit_id')}"
                  f" · 난이도 {b.get('difficulty') or it.get('difficulty')} · 상태 {b.get('status') or '-'} · 숨김 {b.get('hidden') or '-'}",
                  "- 신고: " + (", ".join(f"{k} {n}" for k, n in b["kinds"].items()) or "-") +
                  f" · 신고자 {b['reporters']}명 · 최근 {b.get('last_at') or '-'}" +
                  (f" · 화면 {', '.join(b['screens'])}" if b.get("screens") else ""),
                  "- 메모: " + (" / ".join(b["notes"]) or "-"),
                  f"- 원본 파일: {b['file'] or '-'}",
                  f"- 고치는 방법: {b['route']}", ""]
        if not b["item"]:
            continue
        lines += ["**지문**", "", _md_value(it.get("stem_md")), ""]
        if it.get("choices"):
            lines += ["**보기**", ""] + [f"- {c}" for c in it["choices"]] + [""]
        if it.get("figure_description"):
            lines += [f"**그림 설명**: {it['figure_description']}", ""]
        if b["figures"]:
            lines += ["**그림**", ""] + [f"- {f['path']} — {'✅ 있음' if f['exists'] else '❌ 없음'}" for f in b["figures"]] + [""]
        lines += [f"**정답**: {_md_value(it.get('answer'))}" +
                  (f" (허용: {', '.join(map(str, it['accepted_answers']))})" if it.get("accepted_answers") else ""), "",
                  "**해설**", "", _md_value(it.get("solution_md")) or "(없음)", "", "---", ""]
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="오류 신고 CSV -> 로컬 원본 문항 묶음")
    ap.add_argument("csv", type=Path)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--files", type=Path, nargs="*", default=None, help="원본 적재 파일 (기본: 앱과 같은 목록)")
    ap.add_argument("--date", default=date.today().strftime("%Y%m%d"))
    a = ap.parse_args(argv)
    if not a.csv.exists():
        print(f"[중단] CSV 파일이 없습니다: {a.csv}")
        return 1
    files = a.files if a.files is not None else default_files()
    bundle = build_bundle(read_reports(a.csv), load_index(files))
    a.out.mkdir(parents=True, exist_ok=True)
    md, js = a.out / f"report_bundle_{a.date}.md", a.out / f"report_bundle_{a.date}.json"
    md.write_text(render_md(bundle, a.csv.name), encoding="utf-8")
    js.write_text(json.dumps({"csv": a.csv.name, "items": bundle}, ensure_ascii=False, indent=1), encoding="utf-8")
    found = sum(1 for b in bundle if b["item"])
    print(f"신고 문항 {len(bundle)}개 · 찾음 {found}개 · 못 찾음 {len(bundle) - found}개")
    print(f"-> {md}")
    print(f"-> {js}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
