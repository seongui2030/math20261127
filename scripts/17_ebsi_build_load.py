r"""EBSi 고1 840문항 -> Supabase questions 적재용 JSONL (5단계 ③). DB 에는 쓰지 않습니다.

입력  data/ebsi/latex/*.jsonl (본문·보기·배점·그림 라벨), data/ebsi/solutions/*.jsonl (정답·해설),
      data/ebsi/figures/*.jsonl (문항·그림 이미지), data/ebsi/review/unit_tags.jsonl (단원), 16번 등급 규칙
출력  data/ebsi/load/ebsi_h1.jsonl      한 줄 = questions 한 행 (06_load_supabase.py 로 적재)
      data/ebsi/load/embed_cache.json   임베딩 캐시 (같은 글이면 다시 계산하지 않음)

규칙
  - source='ebsi', source_ref='<회차>_qNN', status='draft', rights_status='unreviewed' (학생 노출 금지 원칙)
  - difficulty = 배점(2 하, 3 중, 4 상) — source_meta.difficulty_source='배점 추정'
  - verified = true (정답표 840/840 + 해설 원본 화면 대조 840/840 + 정답↔해설 대조 불일치 0)
  - 이미지 경로는 Supabase Storage 기준 상대 경로: <storage-prefix>/<회차>/qNN.png, qNN_figK.png
    (data/ebsi/figures/<회차>/ 폴더를 Storage 버킷의 <storage-prefix>/ 아래에 그대로 올리면 됨 — 사용자가 직접)
  - embedding = BAAI/bge-m3 (1024차원, 정규화) 로 '[단원명] 검색용 평문' 을 벡터화. pgvector 형식 문자열 "[…]" 로 저장.

사용 예 (PowerShell)
    python scripts\17_ebsi_build_load.py                 # 임베딩 포함 (처음엔 모델 약 2.2GB 내려받음)
    python scripts\17_ebsi_build_load.py --no-embed      # 임베딩 없이 (글자 검색만)
    python scripts\06_load_supabase.py --file data\ebsi\load\ebsi_h1.jsonl --dry-run --batch 50
"""
from __future__ import annotations
import argparse, csv, hashlib, importlib.util, json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEVEL = {2: "low", 3: "mid", 4: "high"}
CIRCLED = "①②③④⑤"
MODEL = "BAAI/bge-m3"


def load_jsonl(p):
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()] if Path(p).exists() else []


def units16():
    spec = importlib.util.spec_from_file_location("u16", ROOT / "scripts/16_ebsi_units.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def plain(tex: str) -> str:
    """검색용 평문: LaTeX 기호를 걷어내되 숫자·문자는 남김"""
    s = tex or ""
    for _ in range(3):
        s = re.sub(r"\\frac\{([^{}]*)\}\{([^{}]*)\}", r"\1/\2", s)
        s = re.sub(r"\\sqrt\{([^{}]*)\}", r"√\1", s)
    s = re.sub(r"\\(?:begin|end)\{[a-z]+\}(\{[^{}]*\})?", " ", s)
    s = re.sub(r"\\overline\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"\\overset\{\\frown\}\{([^{}]*)\}", r"호 \1", s)
    rep = {r"\le": "≤", r"\ge": "≥", r"\ne": "≠", r"\times": "×", r"\div": "÷", r"\pi": "π", r"\pm": "±",
           r"\cdots": "…", r"\angle": "∠", r"\triangle": "△", r"\circ": "°", r"\alpha": "α", r"\beta": "β",
           r"\gamma": "γ", r"\square": "□", r"\hline": " ", r"\boxed": " "}
    for k, v in sorted(rep.items(), key=lambda kv: -len(kv[0])):
        s = s.replace(k, v)
    s = re.sub(r"\\[a-zA-Z]+", " ", s)
    s = s.replace("$", " ").replace("{", "").replace("}", "").replace("&", " ").replace("\\\\", " ").replace("\\", " ")
    s = s.replace("^", "").replace("_", "")
    return re.sub(r"\s+", " ", s).strip()


def intent_of(expl: str):
    m = re.search(r"\[출제의도\]\s*(.+?(?:하기|한다\.|구한다\.|해결한다\.|추론한다\.|계산한다\.|이해한다\.|푼다\.))", expl or "")
    return m.group(1).strip() if m else None


def embed(texts, model_name, batch, cache_path):
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
    keys = [hashlib.sha1((model_name + "\n" + t).encode("utf-8")).hexdigest() for t in texts]
    todo = [(k, t) for k, t in zip(keys, texts) if k not in cache]
    if todo:
        from sentence_transformers import SentenceTransformer
        print(f"임베딩 계산 {len(todo)}개 (캐시 {len(texts) - len(todo)}개) — 모델 {model_name}")
        m = SentenceTransformer(model_name)
        vecs = m.encode([t for _, t in todo], batch_size=batch, normalize_embeddings=True, show_progress_bar=True)
        for (k, _), v in zip(todo, vecs):
            cache[k] = [round(float(x), 6) for x in v]
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(cache), encoding="utf-8")
    return [cache[k] for k in keys]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--grade", type=int, default=1, choices=[1, 2, 3], help="학년 (회차 이름 _hsN)")
    ap.add_argument("--out", type=Path, help="기본 data/ebsi/load/ebsi_hN.jsonl")
    ap.add_argument("--storage-prefix", help="Supabase Storage 안 이미지 폴더 경로 (기본 ebsi/hN)")
    ap.add_argument("--no-embed", action="store_true")
    ap.add_argument("--model", default=MODEL)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--limit", type=int)
    a = ap.parse_args()
    a.out = a.out or ROOT / f"data/ebsi/load/ebsi_h{a.grade}.jsonl"
    a.storage_prefix = a.storage_prefix or f"ebsi/h{a.grade}"

    u = units16()
    tags = u.latest_tags()
    issues = u.open_stem_issues()
    rows = []
    for e in [x for x in u.exams() if x.endswith(f"_hs{a.grade}")]:
        figs = {r["number"]: r for r in load_jsonl(ROOT / f"data/ebsi/figures/{e}.jsonl")}
        sfigs = {r["number"]: r for r in load_jsonl(ROOT / f"data/ebsi/figures/{e}_solution.jsonl")}   # 18번 해설 그림
        sols = {int(r["number"]): r for r in load_jsonl(ROOT / f"data/ebsi/solutions/{e}.jsonl")}
        yy, mm = int(e[:4]), int(e[5:7])
        for q in load_jsonl(ROOT / f"data/ebsi/latex/{e}.jsonl"):
            n = q["number"]
            t, s, f = tags[(e, n)], sols[n], figs.get(n, {})
            mc = s.get("answer_kind") == "choice"      # 정답표 기준 (고3 은 16~22·29~30 이 단답형)
            tier = u.tier(q, f, issues.get((e, n)))
            fig_paths = [f"{a.storage_prefix}/{p}" for p in (x["path"] for x in f.get("figures", []))]
            item_img = f"{a.storage_prefix}/{f['item_image']}" if f.get("item_image") else None
            choices = [f"{CIRCLED[i]} {c}" for i, c in enumerate(q["choices"])] if mc else []
            stext = plain(" ".join([q["stem_latex"]] + q["choices"] + [q.get("figure_text") or ""]))
            rows.append({
                "source": "ebsi", "source_ref": f"{e}_q{n:02d}",
                "source_meta": {
                    "exam": e, "number": n, "points": q["points"], "difficulty_source": "배점 추정",
                    "tier": tier, "unit_confidence": t["confidence"], "sub_units": t["sub_units"],
                    "stem_source": q.get("stem_source", "auto"), "answer_source": s.get("answer_source"),
                    "explanation_source": s.get("explanation_source"), "visual_check": s.get("visual_check"),
                    "answer_check": s.get("answer_check"), "has_box": bool(f.get("boxes")),
                    "show_item_image": tier == "B",
                    "solution_figure_paths": [f"{a.storage_prefix}/{x['path']}"
                                              for x in sfigs.get(n, {}).get("figures", [])],
                },
                "rights_status": "unreviewed", "grade_code": f"h{a.grade}", "unit_id": t["unit_id"],
                "difficulty": LEVEL[q["points"]], "score": q["points"],
                "qtype": "multiple_choice" if mc else "short_answer",
                "stem_md": q["stem_latex"], "choices": choices,
                "figure_description": None, "figure_path": fig_paths[0] if fig_paths else None,
                "answer": str(s["answer"]), "accepted_answers": [],
                "solution_md": s["explanation_latex"], "intent": intent_of(s["explanation_latex"]),
                "verified": True,
                "verify_note": "정답표 판독 + 해설 원본 화면 대조 완료(2026-12-01), 단원은 Claude 태깅(확신도 source_meta)",
                "status": "draft",
                "exam_year": yy, "exam_month": mm, "exam_number": n,
                "search_text": f"{t['unit_name']} {stext}", "figure_text": q.get("figure_text") or None,
                "item_image_path": item_img, "figure_paths": fig_paths,
                "_embed_text": f"[{t['unit_name']}] {stext}",
            })
            if a.limit and len(rows) >= a.limit:
                break
        if a.limit and len(rows) >= a.limit:
            break

    if not a.no_embed:
        vecs = embed([r["_embed_text"] for r in rows], a.model, a.batch, a.out.parent / "embed_cache.json")
        for r, v in zip(rows, vecs):
            r["embedding"] = "[" + ",".join(f"{x:.6f}" for x in v) + "]"
            r["embedding_model"] = a.model
    for r in rows:
        r.pop("_embed_text")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as fo:
        for r in rows:
            fo.write(json.dumps(r, ensure_ascii=False) + "\n")
    from collections import Counter
    print(f"{len(rows)}행 -> {a.out}")
    print("  유형", dict(Counter(r["qtype"] for r in rows)), "난이도", dict(Counter(r["difficulty"] for r in rows)),
          "등급", dict(Counter(r["source_meta"]["tier"] for r in rows)))
    print("  그림 경로 있는 행", sum(bool(r["figure_paths"]) for r in rows),
          "| 출제의도 추출", sum(bool(r["intent"]) for r in rows),
          "| 임베딩", sum("embedding" in r for r in rows))


if __name__ == "__main__":
    main()
