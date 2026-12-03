r"""EBSi 문항 단원·난이도 태깅과 단원 x 난이도 집계 (5단계 ① / API·비용 없음).

난이도 = 배점: 2점 low(하), 3점 mid(중), 4점 high(상)   (배점 추정이라는 표시를 함께 남김)
단원   = Claude 가 지문(본문·보기·그림 라벨, 필요하면 문항 이미지)을 읽고 정한 값을 기록 (키워드 추천은 참고만)
등급   = A: 글자로 완비(그림·선 상자 없음) / B: 그림 또는 표·조립제법·조건 등 선 상자 있음(문항 이미지 함께 표시)
         C: 2단계 본문 자동 검토 경고 남음 (집계 제외).  usable = A + B
         (사용자 결정 2026-12-01: 선 상자 문항은 B)

사용 예 (PowerShell)
    python scripts\16_ebsi_units.py show 2025_10 1 2 3        # 지문 + 키워드 추천 단원
    python scripts\16_ebsi_units.py tag 2025_10 1=U01 2=U15 3=U14/mid 4=U16+U15 --note "4: 평행 조건"
        N=단원[/확신도][+보조단원...]   확신도: high(기본) | mid | low
    python scripts\16_ebsi_units.py status
    python scripts\16_ebsi_units.py build                     # coverage_ebsi.csv 등 생성

파일
    data/ebsi/review/unit_tags.jsonl     태깅 기록 (같은 문항은 마지막 기록이 유효)
    data/ebsi/coverage_ebsi.csv          단원 x 난이도 (coverage_after.csv 와 같은 열)
    data/ebsi/ebsi_items_tagged.csv      문항별 표 (회차·번호·배점·난이도·단원·등급·확신도)
    data/ebsi/review/unit_tags_low.csv   확신도 low 문항 (선생님 확인용)
"""
from __future__ import annotations
import argparse, csv, datetime, json, re, sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LATEX = ROOT / "data/ebsi/latex"
FIGS = ROOT / "data/ebsi/figures"
TAGS = ROOT / "data/ebsi/review/unit_tags.jsonl"
UNITS_YAML = ROOT / "configs/curriculum_units.yaml"
LEVEL = {2: "low", 3: "mid", 4: "high"}


def units():
    import yaml
    d = yaml.safe_load(open(UNITS_YAML, encoding="utf-8"))
    return [(u["id"], u["name"], u.get("keywords") or []) for u in d["units"]]


def norm_exam(e):
    return e if re.search(r"_hs\d$", e) else e + "_hs1"


def load_jsonl(p):
    return [json.loads(l) for l in open(p, encoding="utf-8")] if p.exists() else []


def latest_tags():
    out = {}
    for r in load_jsonl(TAGS):
        out[(r["exam"], r["number"])] = r
    return out


def plain(s):
    s = re.sub(r"\\(frac|sqrt|overline|left|right|mathrm|text|boxed)", " ", s or "")
    return re.sub(r"[\\${}^_]", " ", s)


def suggest(text, us):
    t = plain(text)
    sc = []
    for uid, name, kws in us:
        hit = sum(t.count(k) for k in kws if len(k) >= 2) + 2 * t.count(name)
        if hit:
            sc.append((hit, uid))
    sc.sort(reverse=True)
    return [u for _, u in sc[:3]]


def cmd_show(a):
    exam = norm_exam(a.exam)
    us = units()
    tags = latest_tags()
    figs = {r["number"]: r for r in load_jsonl(FIGS / f"{exam}.jsonl")}
    for q in load_jsonl(LATEX / f"{exam}.jsonl"):
        n = q["number"]
        if a.numbers and n not in a.numbers:
            continue
        f = figs.get(n, {})
        mark = ("그림 " if f.get("has_figure") else "") + ("상자 " if f.get("boxes") else "")
        body = q["stem_latex"]
        if len(body) > a.width:
            body = body[:a.width] + " …"
        ch = " | ".join(c[:40] for c in q["choices"])
        sg = suggest(q["stem_latex"] + " " + " ".join(q["choices"]), us)
        t = tags.get((exam, n))
        done = f"  [태깅됨 {t['unit_id']}/{t['confidence']}]" if t else ""
        print(f"## {n}번 ({q['points']}점) {mark}추천:{','.join(sg) or '-'}{done}\n{body}")
        if ch:
            print(f"  보기: {ch}")
        if q.get("figure_text"):
            print(f"  그림라벨: {q['figure_text'][:80]}")


def cmd_tag(a):
    exam = norm_exam(a.exam)
    ids = {u[0]: u[1] for u in units()}
    nums = {q["number"] for q in load_jsonl(LATEX / f"{exam}.jsonl")}
    if not nums:
        sys.exit(f"{exam} 문항 파일이 없어요")
    rows = []
    for spec in a.specs:
        m = re.fullmatch(r"(\d+)=([UM]\d\d)(?:/(high|mid|low))?((?:\+[UM]\d\d)*)", spec)
        if not m:
            sys.exit(f"형식 오류: {spec}  (예: 7=U05, 8=U06/mid, 9=U07+U05)")
        n, uid, conf, subs = int(m.group(1)), m.group(2), m.group(3) or "high", m.group(4)
        if n not in nums:
            sys.exit(f"{exam} 에 {n}번이 없어요")
        bad = [u for u in [uid] + re.findall(r"[UM]\d\d", subs) if u not in ids]
        if bad:
            sys.exit(f"없는 단원: {bad}")
        rows.append({"exam": exam, "number": n, "unit_id": uid, "unit_name": ids[uid], "confidence": conf,
                     "sub_units": re.findall(r"[UM]\d\d", subs), "note": a.note,
                     "date": datetime.date.today().isoformat(), "by": "claude"})
    TAGS.parent.mkdir(parents=True, exist_ok=True)
    with open(TAGS, "a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"{exam} {len(rows)}문항 기록: " + " ".join(f"{r['number']}={r['unit_id']}" for r in rows))


def exams():
    return sorted(p.stem for p in LATEX.glob("*.jsonl"))


def cmd_status(a):
    tags = latest_tags()
    tot = done = 0
    for e in exams():
        qs = load_jsonl(LATEX / f"{e}.jsonl")
        d = sum((e, q["number"]) in tags for q in qs)
        tot += len(qs)
        done += d
        if d < len(qs):
            print(f"{e}: {d}/{len(qs)}")
    conf = Counter(t["confidence"] for t in tags.values())
    print(f"전체 {done}/{tot}  확신도 {dict(conf)}")


STEM_ISSUES = ROOT / "data/ebsi/review/stem_issues.jsonl"


def open_stem_issues():
    """본문 글이 깨진 문항(행렬·조립제법 등). 고치기 전까지는 문항 이미지를 함께 보여야 하므로 B"""
    return {(r["exam"], r["number"]): r["issue"] for r in load_jsonl(STEM_ISSUES) if r.get("status") == "open"}


def tier(q, f, issue=None):
    if q.get("needs_review"):
        return "C"
    if f.get("has_figure") or f.get("boxes") or issue:
        return "B"
    return "A"


def cmd_build(a):
    us = units()
    tags = latest_tags()
    issues = open_stem_issues()
    items, missing = [], []
    for e in exams():
        figs = {r["number"]: r for r in load_jsonl(FIGS / f"{e}.jsonl")}
        for q in load_jsonl(LATEX / f"{e}.jsonl"):
            t = tags.get((e, q["number"]))
            if not t:
                missing.append(f"{e} {q['number']}")
                continue
            f = figs.get(q["number"], {})
            iss = issues.get((e, q["number"]), "")
            items.append({"exam": e, "number": q["number"], "points": q["points"],
                          "difficulty": LEVEL.get(q["points"], ""), "unit_id": t["unit_id"], "unit_name": t["unit_name"],
                          "sub_units": "+".join(t["sub_units"]), "tier": tier(q, f, iss), "confidence": t["confidence"],
                          "has_figure": bool(f.get("has_figure")), "has_box": bool(f.get("boxes")),
                          "stem_issue": iss, "item_image": f.get("item_image") or ""})
    if missing and not a.allow_missing:
        sys.exit(f"태깅 안 된 문항 {len(missing)}개 (예: {missing[:5]}) — 다 끝낸 뒤 실행하거나 --allow-missing")
    def write_coverage(path, subset):
        cnt = defaultdict(Counter)
        for it in subset:
            if it["tier"] in ("A", "B") and it["difficulty"]:
                cnt[(it["unit_id"], it["difficulty"])][it["tier"]] += 1
        try:
            f = open(path, "w", encoding="utf-8-sig", newline="")
        except PermissionError:                            # Excel 등에서 열려 있으면 옆 파일로
            path = path.with_suffix(".new.csv")
            print(f"[알림] 원래 파일이 열려 있어 {path.name} 로 저장")
            f = open(path, "w", encoding="utf-8-sig", newline="")
        with f:
            w = csv.writer(f)
            w.writerow(["unit_id", "unit_name", "A_low", "A_mid", "A_high", "usable_low", "usable_mid", "usable_high"])
            for uid, name, _ in us:
                row = [uid, name]
                row += [cnt[(uid, d)]["A"] for d in ("low", "mid", "high")]
                row += [cnt[(uid, d)]["A"] + cnt[(uid, d)]["B"] for d in ("low", "mid", "high")]
                w.writerow(row)

    out = ROOT / "data/ebsi/coverage_ebsi.csv"            # EBSi 전체(학년 합계)
    write_coverage(out, items)
    grades = sorted({it["exam"].rsplit("_hs", 1)[-1] for it in items})
    for g in grades:                                       # 학년별: coverage_ebsi_h1.csv …
        write_coverage(ROOT / f"data/ebsi/coverage_ebsi_h{g}.csv", [it for it in items if it["exam"].endswith(f"_hs{g}")])
    cols = list(items[0].keys()) if items else []
    with open(ROOT / "data/ebsi/ebsi_items_tagged.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(items)
    low = [it for it in items if it["confidence"] == "low"]
    with open(ROOT / "data/ebsi/review/unit_tags_low.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(low)
    tc = Counter(it["tier"] for it in items)
    print(f"문항 {len(items)} (태깅 안 됨 {len(missing)}) | 등급 {dict(tc)} | 확신도 low {len(low)}")
    print(f"-> {out}")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("show"); s.add_argument("exam"); s.add_argument("numbers", nargs="*", type=int)
    s.add_argument("--width", type=int, default=600)
    t = sub.add_parser("tag"); t.add_argument("exam"); t.add_argument("specs", nargs="+"); t.add_argument("--note", default="")
    sub.add_parser("status")
    b = sub.add_parser("build"); b.add_argument("--allow-missing", action="store_true")
    a = ap.parse_args()
    {"show": cmd_show, "tag": cmd_tag, "status": cmd_status, "build": cmd_build}[a.cmd](a)


if __name__ == "__main__":
    main()
