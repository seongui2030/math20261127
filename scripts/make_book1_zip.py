r"""「수학 비서 1권」 따라 하기용 소스코드 압축파일을 만든다: 압축을 풀면 math-ai-tutor-book1/ 폴더 하나.
(비용·외부 쓰기 없음. 만들기만 하고 어디에도 올리지 않는다)

    python scripts\make_book1_zip.py                  # -> dist\math-ai-tutor-book1.zip

2권 실습 압축파일(make_practice_zip.py)과 같은 규칙을 쓰고, 1권만 다루는 파일을 더 넣는다.
    더 넣는 것   .claude/agents/ (16장 작업자), tools/review 의 점검 도구(ebsi_add_check·ops_state·regress·install),
                 tools/ 의 계획서·프롬프트 4개(16장), 1권 장별 파일 지도가 든 README.md
    그대로       app/ · scripts/ · db/ · configs/ · tests/ · assets/ · .claude/skills/, 예시 데이터 practice_data/,
                 .env.example, docs/연수_Supabase_구글_설정.md
    빼는 것      data/(실제 문항: AI Hub 원문·EBSi 는 재배포 금지), 학교 운영 문서, 손 보정 묶음,
                 압축파일을 만드는 도구와 그 테스트(만드는 사람용)
검사는 make_practice_zip 의 비밀 키·토큰·개인 식별 글자 검사를 그대로 쓴다. 하나라도 걸리면 만들지 않는다.
"""
from __future__ import annotations

import argparse
import importlib.util
import re
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_practice():
    spec = importlib.util.spec_from_file_location("make_practice_zip", ROOT / "scripts" / "make_practice_zip.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("make_practice_zip", mod)
    spec.loader.exec_module(mod)
    return mod


PZ = _load_practice()
NAME = "math-ai-tutor-book1"
EXTRA_PREFIX = (".claude/agents/",)
EXTRA_EXACT = {"tools/review/ebsi_add_check.py", "tools/review/ops_state.py", "tools/review/regress.py",
               "tools/review/install.py", "tools/ebsi_add_skill_plan.md", "tools/ops_orchestration_plan.md",
               "tools/choice_figure_fix_plan.md", "tools/favicon_app_icon_prompt.md",
               "docs/초등_단원목록_2022.md"}       # 23_elementary_units.py 가 읽는 교육과정 단원 목록 (1권 07-2)
AUTHOR_ONLY = set(PZ.AUTHOR_ONLY) | {"scripts/make_book1_zip.py", "tests/test_book1_zip.py"}
OVERLAY_KEEP = (".env.example", "docs/연수_Supabase_구글_설정.md")      # practice/ 에서 가져올 것 (README 는 1권용으로)
SKIP_ASSETS = {"assets/QR.png"}                                         # QR 원본 (책 15-9 에 이미 실림)

README = """# 수학 비서 1권 따라 하기 소스코드 (math-ai-tutor-book1)

위키독스 전자책 「수학 비서 1권」의 본문이 설명하는 **앱 저장소 소스코드**입니다. 책의 각 장에서 발췌한 코드를 이 폴더에서 처음부터 끝까지 읽고, 실행하고, 테스트할 수 있습니다.

> 들어 있지 않은 것: 실제 문항 데이터(`data/`). AI Hub 원문과 EBSi 모의고사는 다시 나눠 줄 수 없으므로, 책 03장(AI Hub)·14-1(EBSi)을 따라 직접 내려받습니다. 대신 AI Hub 와 구조가 같은 **예시 데이터**(`practice_data/`)와 가상 학교가 들어 있어, 받자마자 앱을 띄우고 테스트를 돌릴 수 있습니다.

## 1. 처음 시작하기

준비물: Python 3.11 또는 3.12, Git, VS Code.

```powershell
Expand-Archive "$env:USERPROFILE\\Downloads\\math-ai-tutor-book1.zip" -DestinationPath D:\\book1
cd D:\\book1\\math-ai-tutor-book1
python -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
$env:PYTHONIOENCODING = "utf-8"
python -m unittest
```

마지막 줄의 결과가 `OK` 이면 준비가 끝났습니다(테스트 수는 아래 4절).

체험 모드(로그인·Supabase 없이 가상 학교로 학생·교사·관리자 화면 보기):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\\demo.ps1
```

브라우저에서 `http://127.0.0.1:7860` 을 엽니다. 운영 환경(Supabase·Hugging Face Space)으로 갈 때는 `.env.example` 과 `docs/연수_Supabase_구글_설정.md` 를 봅니다(책 12장).

## 2. 장별 파일 지도

| 장 | 제목 | 이 폴더에서 볼 파일 |
|---|---|---|
| 01 | 책 소개와 준비물 | `requirements.txt`, `AGENTS.md` |
| 02 | 전체 구조 한눈에 보기 | `app/`, `scripts/`, `db/`, `configs/` |
| 03 | AI Hub 데이터 받기와 구조 살펴보기 | `scripts/peek_aihub_zip.py`, `scripts/survey_aihub_labels*.py` |
| 04 | 정규화: 라벨 JSON 을 문항 JSONL 로 | `scripts/04_normalize_aihub.py` |
| 05 | 품질 보정과 그림 문항 | `scripts/21_aihub_fix.py`, `scripts/22_aihub_b_figures.py`, `tools/review/aihub_ov_all.py` |
| 06 | 단원·난이도 체계 | `configs/curriculum_units.yaml`, `configs/standard_unit_map.csv`, `scripts/gen_seed_units.py` |
| 07 | 초등 3~6학년 추가하기 | `scripts/23_elementary_units.py`, `configs/elementary_unit_map.csv` |
| 08 | 채점 엔진: 결정형 채점과 학습 사다리 | `app/engine.py`, `app/tutor.py`, `app/belts.py` |
| 09 | 화면 만들기: Gradio 풀이 화면과 대시보드 | `app/main.py`, `app/dashboards.py`, `app/images.py`, `app/intent.py` |
| 10 | 로그인과 명단 | `app/auth.py`, `app/server.py`, `app/roster.py`, `scripts/08_import_roster.py` |
| 11 | test 환경: 로컬 PC 에서 실행하고 테스트하기 | `app/demo.py`, `scripts/demo.ps1`, `tests/` |
| 12 | production 환경: Supabase 와 Hugging Face Space | `db/001~011_*.sql`, `scripts/06_load_supabase.py`, `scripts/07_retire_missing.py`, `scripts/19_check_storage.py`, `scripts/deploy_hf.ps1`, `Dockerfile` |
| 13 | 운영: 오류 신고 처리와 학년도 전환 | `app/reports.py`, `app/admin_year.py`, `app/school_calendar.py`, `app/network.py`, `.claude/skills/report-triage/`, `tools/review/report_lookup.py`, `scripts/gmail_notify.gs` |
| 14 | 확장: EBSi 모의고사 문항 추가하기 | `scripts/rename_ebsi_pdfs.py`, `scripts/10~18_ebsi_*.py`, `scripts/ebsi_tables.py`, `configs/ebsi_eq_map.json`, `tools/review/regress.py`, `tools/review/install.py` |
| 15 | 부록: 실제 문제 해결 사례 | 사례마다 해당 파일(15-7 `app/meal.py`, 15-8 `app/neis_schedule.py`) |
| 16 | 확장: 멀티 에이전트 오케스트레이션 | `.claude/skills/ebsi-add/`, `.claude/skills/ops/`, `.claude/agents/`, `tools/review/ebsi_add_check.py`, `tools/review/ops_state.py`, `tools/*_plan.md` |

## 3. 책과 다른 점

- 책은 실제 데이터(`data/`)로 실행한 결과를 싣습니다. 이 폴더에는 `data/` 가 없으므로, 데이터를 읽는 명령(예: 14장 스크립트, `ebsi_add_check.py new`)은 직접 내려받은 PDF·JSON 을 `data/` 에 둔 뒤에 같은 결과가 나옵니다.
- 앱은 `data/` 가 없으면 `practice_data/` 의 예시 문항으로 돌아갑니다(책 11-1).
- 학교 운영 문서(`docs/` 의 운영 기록, `DEPLOY.md`, `PROJECT_STATUS.md`)와 문항 글이 든 손 보정 묶음은 넣지 않았습니다. `docs/` 에는 연수용 설정 안내와 초등 단원 목록(07장 `23_elementary_units.py` 가 읽음)만 들어 있습니다.

## 4. 테스트

`python -m unittest` 로 모든 자체 테스트를 돌립니다. 데이터 없이 임시 파일만 쓰므로 받자마자 통과해야 합니다. 테스트 하나를 골라 돌릴 때는 이렇게 합니다.

```powershell
python -m unittest tests.test_question_picture -v
python -m unittest tests.test_ebsi_add_check tests.test_ops_state -v
```

## 5. 안전

- 비밀 키·토큰·개인 이메일은 들어 있지 않습니다(만들 때 자동 검사).
- 자기 Supabase 키는 `.env` 나 PowerShell 창에서만 쓰고, 파일·채팅·GitHub 에 올리지 않습니다(책 12장).
"""


def select(files: list[str]) -> list[str]:
    """저장소 파일 목록에서 1권 압축파일에 넣을 것만 고른다."""
    out = set(PZ.select([f for f in files if f.replace("\\", "/") not in AUTHOR_ONLY]))
    for f in files:
        f = f.replace("\\", "/")
        if f in AUTHOR_ONLY:
            continue
        if (f in EXTRA_EXACT or f.startswith(EXTRA_PREFIX)
                or f in PZ.BOOK1_ONLY or f.startswith(PZ.BOOK1_ONLY_PREFIX)):
            out.add(f)
    return sorted(out - SKIP_ASSETS)



def readme_bytes() -> bytes:
    """압축에 넣을 README: Space 설정 머리말 + 1권 안내 본문 (압축 폴더에서 배포해도 Space 가 설정을 읽게, 1권 12-4)."""
    return PZ.with_space_header(README).encode("utf-8")

def build(name: str, out_dir: Path) -> Path:
    files = PZ._git("ls-files", "--cached", "--others", "--exclude-standard", "-z")
    listing = [f for f in files.split("\0") if f] if files else []
    if not listing:
        raise SystemExit("git 저장소에서 실행하세요 (git ls-files 가 비어 있음).")
    tokens = PZ.personal_tokens()
    members: dict[str, bytes] = {}
    for f in select(listing):
        p = ROOT / f
        if not p.is_file():
            continue
        data = p.read_bytes()
        if PZ._is_text(f):
            data = PZ.scrub(data.decode("utf-8"), tokens).encode("utf-8")
        members[f] = data
    for rel in OVERLAY_KEEP:
        p = PZ.OVERLAY / rel
        if p.is_file():
            members[rel] = p.read_bytes()
    members["README.md"] = readme_bytes()
    with tempfile.TemporaryDirectory() as t:
        pd = PZ._practice_data(Path(t))
        for p in sorted(pd.rglob("*")):
            if p.is_file():
                members["practice_data/" + p.relative_to(pd).as_posix()] = p.read_bytes()
    texts = {k: v.decode("utf-8", errors="replace") for k, v in members.items() if PZ._is_text(k)}
    probs = PZ.find_problems(texts, tokens)
    if probs:
        lines = "\n".join(f"  - {n}: {why}" for n, why in probs)
        raise SystemExit("[중단] 압축파일에 넣으면 안 되는 내용이 있습니다. 고친 뒤 다시 실행하세요.\n" + lines)
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"{name}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        for k in sorted(members):
            info = zipfile.ZipInfo(f"{name}/{k}", PZ.ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, members[k])
    return target


def main() -> None:
    ap = argparse.ArgumentParser(description="1권 따라 하기용 소스코드 압축파일 만들기")
    ap.add_argument("--name", default=NAME)
    ap.add_argument("--out", type=Path, default=ROOT / "dist")
    a = ap.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9._-]+", a.name):
        raise SystemExit("이름은 영문·숫자·. _ - 만 쓰세요.")
    z = build(a.name, a.out)
    with zipfile.ZipFile(z) as zf:
        n = len(zf.namelist())
    print(f"만듦: {z}  ({z.stat().st_size / 1024 / 1024:.1f} MB, 파일 {n}개)")
    print(f"검사 통과: 비밀 키·토큰·개인 식별 글자 없음. 압축을 풀면 {a.name}\\ 폴더 하나가 나옵니다.")


if __name__ == "__main__":
    main()
