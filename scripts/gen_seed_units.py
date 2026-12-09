"""configs/curriculum_units.yaml -> db/002_seed_units.sql 생성기.

사용법 (저장소 루트에서):
    python scripts/gen_seed_units.py

PyYAML 이 필요합니다. 없다면 한 번만:  pip install pyyaml

생성 전에 YAML 의 정합성을 검사합니다.
  - 단원 125개 (고등 high 42 + 중학교 middle 35 + 초등 elementary 48), id/이름 중복 없음
  - level / areas / pilot 값이 올바른지
  - 선수단원 이름이 모두 실제 단원인지
  - 중학교 단원이 고등 단원을, 초등 단원이 중·고등 단원을 선수로 요구하지 않는지 (방향이 거꾸로 된 관계 방지)
  - 초등 단원은 학년 영역(e3~e6) 하나에만 속하는지
  - 선수단원 그래프에 순환이 없는지
"""
from __future__ import annotations

import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    raise SystemExit("[오류] PyYAML 이 설치되어 있지 않습니다. 먼저  pip install pyyaml  을 실행하세요.")

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "configs" / "curriculum_units.yaml"
OUT = ROOT / "db" / "002_seed_units.sql"
EXPECTED = {"high": 42, "middle": 35, "elementary": 48}
PREFIX = {"high": "U", "middle": "M", "elementary": "E"}
ELEM_AREAS = ("e3", "e4", "e5", "e6")
EXPECTED_TOTAL = sum(EXPECTED.values())
EXPECTED_STATS = 7  # 확률과 통계 영역 단원 수 (순열과 조합 포함)


def sql_str(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def sql_text_array(items: list[str]) -> str:
    if not items:
        return "'{}'::text[]"
    return "array[" + ", ".join(sql_str(x) for x in items) + "]::text[]"


def validate(data: dict) -> dict[str, dict]:
    units = data["units"]
    area_ids = {a["id"] for a in data["areas"]}

    ids = [u["id"] for u in units]
    names = [u["name"] for u in units]
    if len(set(ids)) != len(ids):
        raise SystemExit("[오류] 단원 id 가 중복됩니다.")
    if len(set(names)) != len(names):
        raise SystemExit("[오류] 단원 이름이 중복됩니다.")

    counts = {lv: 0 for lv in EXPECTED}
    for u in units:
        lv = u.get("level")
        if lv not in counts:
            raise SystemExit(f"[오류] {u['name']}: level 은 high, middle, elementary 중 하나여야 합니다 (현재: {lv!r}).")
        counts[lv] += 1
        if not isinstance(u.get("pilot"), bool):
            raise SystemExit(f"[오류] {u['name']}: pilot 은 true 또는 false 여야 합니다.")
        expected_prefix = PREFIX[lv]
        if not u["id"].startswith(expected_prefix):
            raise SystemExit(f"[오류] {u['id']}: {lv} 단원의 id 는 {expected_prefix} 로 시작해야 합니다.")
        for a in u["areas"]:
            if a not in area_ids:
                raise SystemExit(f"[오류] {u['name']}: 알 수 없는 영역 {a}")
        if lv == "middle" and u["areas"] != ["middle"]:
            raise SystemExit(f"[오류] {u['name']}: 중학교 단원의 영역은 [middle] 이어야 합니다.")
        if lv == "high" and "middle" in u["areas"]:
            raise SystemExit(f"[오류] {u['name']}: 고등 단원에 middle 영역을 넣을 수 없습니다.")
        if lv == "elementary" and (len(u["areas"]) != 1 or u["areas"][0] not in ELEM_AREAS):
            raise SystemExit(f"[오류] {u['name']}: 초등 단원의 영역은 e3~e6 중 하나여야 합니다.")
        if lv != "elementary" and any(a in ELEM_AREAS for a in u["areas"]):
            raise SystemExit(f"[오류] {u['name']}: 중·고등 단원에 초등 영역을 넣을 수 없습니다.")
    for lv, n in EXPECTED.items():
        if counts[lv] != n:
            raise SystemExit(f"[오류] {lv} 단원이 {counts[lv]}개입니다 (기대: {n}).")

    by_name = {u["name"]: u for u in units}
    for u in units:
        for p in u["prerequisites"]:
            if p not in by_name:
                raise SystemExit(f"[오류] {u['name']}: 선수단원 '{p}' 이(가) 단원 목록에 없습니다.")
            if u["level"] == "middle" and by_name[p]["level"] == "high":
                raise SystemExit(f"[오류] 중학교 단원 '{u['name']}' 이(가) 고등 단원 '{p}' 을(를) 선수로 요구합니다.")
            if u["level"] == "elementary" and by_name[p]["level"] != "elementary":
                raise SystemExit(f"[오류] 초등 단원 '{u['name']}' 이(가) 중·고등 단원 '{p}' 을(를) 선수로 요구합니다.")

    # 순환 검사 (DFS)
    state: dict[str, int] = {}

    def dfs(name: str, path: list[str]) -> None:
        if state.get(name) == 1:
            raise SystemExit("[오류] 선수단원 순환: " + " -> ".join(path + [name]))
        if state.get(name) == 2:
            return
        state[name] = 1
        for p in by_name[name]["prerequisites"]:
            dfs(p, path + [name])
        state[name] = 2

    for n in by_name:
        dfs(n, [])
    return by_name


def main() -> None:
    data = yaml.safe_load(SRC.read_text(encoding="utf-8"))
    by_name = validate(data)
    units = data["units"]

    out: list[str] = []
    out.append("-- 자동 생성 파일: scripts/gen_seed_units.py (원본: configs/curriculum_units.yaml)")
    out.append("-- 직접 고치지 말고 YAML 을 고친 뒤 다시 생성하세요. 여러 번 실행해도 안전합니다.")
    out.append("-- 실행 순서: 001_schema.sql -> 002_seed_units.sql")
    out.append("begin;")
    out.append("")
    out.append("-- 단원 level 에 초등(elementary) 허용 (이미 만든 DB 도 여러 번 실행해도 안전)")
    out.append("alter table units drop constraint if exists units_level_check;")
    out.append("alter table units add constraint units_level_check check (level in ('high', 'middle', 'elementary'));")
    out.append("")

    out.append("-- 영역")
    for a in data["areas"]:
        out.append(
            "insert into areas (area_id, name_ko, sort_order) values "
            f"({sql_str(a['id'])}, {sql_str(a['name'])}, {a['sort_order']}) "
            "on conflict (area_id) do update set name_ko = excluded.name_ko, sort_order = excluded.sort_order;"
        )
    out.append("")

    out.append("-- 단원 (level: high=고등, middle=중학교 복습용, elementary=초등 / pilot: 시범 운영 범위)")
    for i, u in enumerate(units, start=1):
        out.append(
            "insert into units (unit_id, name_ko, level, pilot, keywords, sort_order) values "
            f"({sql_str(u['id'])}, {sql_str(u['name'])}, {sql_str(u['level'])}, "
            f"{'true' if u['pilot'] else 'false'}, {sql_text_array(u['keywords'])}, {i}) "
            "on conflict (unit_id) do update set name_ko = excluded.name_ko, level = excluded.level, "
            "pilot = excluded.pilot, keywords = excluded.keywords, sort_order = excluded.sort_order;"
        )
    out.append("")

    out.append("-- 영역 소속 (순열과 조합은 공통수학과 확률과 통계 두 영역)")
    out.append("delete from unit_areas;")
    # 영역 안 표시 순서: YAML 선언 순서. 단, stats 는 '순열과 조합'이 맨 앞에 오도록 정렬
    counters: dict[str, int] = {}
    stats_units = [u for u in units if "stats" in u["areas"]]
    stats_units.sort(key=lambda u: (u["name"] != "순열과 조합", units.index(u)))
    stats_order = {u["id"]: k for k, u in enumerate(stats_units, start=1)}
    n_memberships = 0
    for u in units:
        for a in u["areas"]:
            if a == "stats":
                order = stats_order[u["id"]]
            else:
                counters[a] = counters.get(a, 0) + 1
                order = counters[a]
            n_memberships += 1
            out.append(
                "insert into unit_areas (unit_id, area_id, sort_order) values "
                f"({sql_str(u['id'])}, {sql_str(a)}, {order});"
            )
    out.append("")

    out.append("-- 선수단원 관계")
    out.append("delete from unit_prerequisites;")
    n_edges = 0
    for u in units:
        for p in u["prerequisites"]:
            n_edges += 1
            out.append(
                "insert into unit_prerequisites (unit_id, prerequisite_id) values "
                f"({sql_str(u['id'])}, {sql_str(by_name[p]['id'])});"
            )
    out.append("")

    out.append("-- 적재 결과 점검")
    out.append("do $$ begin")
    out.append(f"  if (select count(*) from units) <> {EXPECTED_TOTAL} then")
    out.append(f"    raise exception 'units 개수가 {EXPECTED_TOTAL}개가 아닙니다';")
    out.append("  end if;")
    out.append(f"  if (select count(*) from units where level = 'high') <> {EXPECTED['high']} then")
    out.append(f"    raise exception '고등 단원이 {EXPECTED['high']}개가 아닙니다';")
    out.append("  end if;")
    out.append(f"  if (select count(*) from units where level = 'middle') <> {EXPECTED['middle']} then")
    out.append(f"    raise exception '중학교 단원이 {EXPECTED['middle']}개가 아닙니다';")
    out.append("  end if;")
    out.append(f"  if (select count(*) from units where level = 'elementary') <> {EXPECTED['elementary']} then")
    out.append(f"    raise exception '초등 단원이 {EXPECTED['elementary']}개가 아닙니다';")
    out.append("  end if;")
    out.append(f"  if (select count(*) from unit_areas where area_id = 'stats') <> {EXPECTED_STATS} then")
    out.append(f"    raise exception '확률과 통계 단원이 {EXPECTED_STATS}개가 아닙니다';")
    out.append("  end if;")
    out.append("end $$;")
    out.append("")
    out.append("commit;")
    out.append("")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(out), encoding="utf-8")

    n_pilot = sum(1 for u in units if u["pilot"])
    n_hi_to_mid = sum(
        1 for u in units if u["level"] == "high" for p in u["prerequisites"] if by_name[p]["level"] == "middle"
    )
    print(f"[완료] {OUT.relative_to(ROOT)}")
    print(f"단원 {len(units)}개 (고등 {EXPECTED['high']} + 중학교 {EXPECTED['middle']} + 초등 {EXPECTED['elementary']}) | 시범 운영(pilot) {n_pilot}개")
    print(f"영역 소속 {n_memberships}건 | 선수 관계 {n_edges}건 (그중 고등->중학교 {n_hi_to_mid}건)")


if __name__ == "__main__":
    sys.exit(main())
