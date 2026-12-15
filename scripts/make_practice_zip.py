r"""교사 연수용 실습 압축파일을 만든다: 압축을 풀면 저장소 이름 폴더 하나(math-ai-tutor-2022/)가 나온다.
(비용·외부 쓰기 없음. 만들기만 하고 어디에도 올리지 않는다)

    python scripts\make_practice_zip.py                         # -> dist\math-ai-tutor-2022.zip
    python scripts\make_practice_zip.py --name math-ai-tutor-2022 --out dist

넣는 것
    앱 코드 app/ · scripts/ · db/ · configs/ · tests/ · assets/, Dockerfile, requirements.txt, AGENTS.md, .gitignore 등
    practice/ 의 연수생용 파일(README.md, PROJECT_STATUS.md, .env.example, docs/연수_Supabase_구글_설정.md)을 맨 위 위치로
    practice_data/ : 예시 데이터(AI Hub 와 같은 구조)·정규화·보정 결과·그림·가상 학교(make_demo_school.py 로 새로 만듦)
빼는 것
    data/(실제 문항), 손 보정 묶음(tools/review 의 문항 글이 든 파일), 학교 운영 문서(docs/, PROJECT_STATUS.md, DEPLOY.md),
    사진·안내물, 이 스크립트와 그 테스트(만드는 사람용 도구)
검사 (하나라도 걸리면 압축파일을 만들지 않음)
    Supabase secret·publishable 키, JWT, Hugging Face 토큰, 실제 Supabase 프로젝트 주소 모양,
    이 PC 의 git 이름·이메일, GitHub·Space 원격 주소의 아이디 (스크립트에 적지 않고 실행할 때 읽음)
    테스트 파일 속 '아이디@gmail.com' 은 압축파일 안에서만 admin.example@gmail.com 으로 바꿔 넣는다(원본은 그대로).
"""
from __future__ import annotations

import argparse
import importlib.util
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INCLUDE_PREFIX = ("app/", "scripts/", "db/", "configs/", "tests/", "assets/", ".claude/skills/")
INCLUDE_EXACT = {".gitignore", ".dockerignore", "Dockerfile", "requirements.txt", "AGENTS.md",
                 "tools/review/aihub_ov_all.py", "tools/review/report_lookup.py"}
AUTHOR_ONLY = {"scripts/make_practice_zip.py", "tests/test_practice_zip.py",
               "scripts/make_book1_zip.py", "tests/test_book1_zip.py"}
# 1권 16장(운영 비서·새 회차 추가) 전용: 쓰는 tools/review 모듈이 2권 압축에는 없으므로 1권 압축에만 넣는다
BOOK1_ONLY_PREFIX = (".claude/skills/ops/", ".claude/skills/ebsi-add/")
BOOK1_ONLY = {"tests/test_ops_state.py", "tests/test_ebsi_add_check.py", "tests/test_survey_labels.py"}
OVERLAY = ROOT / "practice"
TEXT_EXT = (".py", ".md", ".txt", ".sql", ".yaml", ".yml", ".csv", ".json", ".jsonl", ".ps1", ".gs", ".html",
            ".example", ".toml", ".cfg", ".ini")
TEXT_NAMES = ("Dockerfile", ".gitignore", ".dockerignore")
SAFE_EMAIL = "admin.example@gmail.com"
ZIP_TIME = (2026, 12, 9, 0, 0, 0)
SECRET_PATTERNS = [
    ("Supabase secret 키", re.compile(r"sb_secret_[A-Za-z0-9_-]{10,}")),
    ("Supabase publishable 키", re.compile(r"sb_publishable_[A-Za-z0-9_-]{10,}")),
    ("JWT(옛 Supabase 키 모양)", re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.")),
    ("Hugging Face 토큰", re.compile(r"\bhf_[A-Za-z0-9]{20,}")),
    ("실제 Supabase 프로젝트 주소", re.compile(r"https://[a-z0-9]{20}\.supabase\.co")),
]


def select(files: list[str]) -> list[str]:
    """저장소 파일 목록에서 압축파일에 넣을 것만 고른다."""
    out = []
    for f in files:
        f = f.replace("\\", "/")
        if f in AUTHOR_ONLY or f in BOOK1_ONLY or f.startswith(BOOK1_ONLY_PREFIX):
            continue
        if f in INCLUDE_EXACT or f.startswith(INCLUDE_PREFIX):
            out.append(f)
    return sorted(out)


def _git(*args) -> str:
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    return r.stdout.strip() if r.returncode == 0 else ""


def personal_tokens(root: Path = ROOT) -> list[str]:
    """이 PC·저장소의 개인 식별 글자 (git 이름·이메일, 원격 주소의 아이디). 압축파일 안에 있으면 안 된다."""
    toks: set[str] = set()
    for key in ("user.email", "user.name"):
        v = _git("config", key)
        if len(v) >= 5:
            toks.add(v)
            if "@" in v and len(v.split("@")[0]) >= 5:
                toks.add(v.split("@")[0])
    for remote in ("origin", "space"):
        m = re.search(r"(?:github\.com|huggingface\.co/spaces)/([^/]+)/([^/\s]+?)(?:\.git)?$", _git("remote", "get-url", remote))
        if m:
            if len(m.group(1)) >= 4:
                toks.add(m.group(1))
            toks.add(f"{m.group(1)}/{m.group(2)}")
    return sorted(toks)


def scrub(text: str, tokens: list[str]) -> str:
    """'아이디@gmail.com' 을 안전한 예시 주소로 (테스트의 관리자 계정 등)."""
    for t in tokens:
        if "@" not in t:
            text = re.sub(re.escape(t) + r"@gmail\.com", SAFE_EMAIL, text, flags=re.IGNORECASE)
    return text


def find_problems(texts: dict[str, str], tokens: list[str]) -> list[tuple[str, str]]:
    probs = []
    for name, text in texts.items():
        for why, rx in SECRET_PATTERNS:
            if rx.search(text):
                probs.append((name, why))
        low = text.lower()
        for t in tokens:
            if t and t.lower() in low:
                probs.append((name, "개인 식별 글자(git 이름·이메일·원격 아이디)"))
                break
    return probs


def _is_text(name: str) -> bool:
    return name.endswith(TEXT_EXT) or name.split("/")[-1] in TEXT_NAMES


def _practice_data(tmp: Path) -> Path:
    spec = importlib.util.spec_from_file_location("demo_school", ROOT / "scripts" / "make_demo_school.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["demo_school"] = mod
    spec.loader.exec_module(mod)
    out = tmp / "practice_data"
    mod.build(out)
    return out


def space_header() -> str:
    """저장소 README.md 맨 위의 Hugging Face Space 설정 머리말('---' 부터 '---' 까지, 줄바꿈 포함).
    압축 폴더에서 deploy_hf.ps1 로 배포하면 압축의 README 가 Space 의 README 가 되므로, 같은 머리말을 붙여야
    Space 가 sdk: docker·app_port 를 읽는다 (1권 12-4 1-1). 원본은 저장소 README 하나뿐."""
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    m = re.match(r"---\n.*?\n---\n", text, re.S)
    if not m:
        raise SystemExit("저장소 README.md 맨 위에 Space 설정 머리말(---)이 없습니다.")
    return m.group(0)


def with_space_header(text: str) -> str:
    """README 글 앞에 Space 머리말을 한 번만 붙인다."""
    h = space_header()
    return text if text.startswith(h) else h + "\n" + text


def build(name: str, out_dir: Path) -> Path:
    files = _git("ls-files", "--cached", "--others", "--exclude-standard", "-z")
    listing = [f for f in files.split("\0") if f] if files else []
    if not listing:
        raise SystemExit("git 저장소에서 실행하세요 (git ls-files 가 비어 있음).")
    tokens = personal_tokens()
    members: dict[str, bytes] = {}
    for f in select(listing):
        p = ROOT / f
        if not p.is_file():
            continue
        data = p.read_bytes()
        if _is_text(f):
            data = scrub(data.decode("utf-8"), tokens).encode("utf-8")
        members[f] = data
    for p in sorted(OVERLAY.rglob("*")):
        if p.is_file():
            members[p.relative_to(OVERLAY).as_posix()] = p.read_bytes()
    members["README.md"] = with_space_header(members["README.md"].decode("utf-8")).encode("utf-8")
    with tempfile.TemporaryDirectory() as t:
        pd = _practice_data(Path(t))
        for p in sorted(pd.rglob("*")):
            if p.is_file():
                members["practice_data/" + p.relative_to(pd).as_posix()] = p.read_bytes()
    texts = {k: v.decode("utf-8", errors="replace") for k, v in members.items() if _is_text(k)}
    probs = find_problems(texts, tokens)
    if probs:
        lines = "\n".join(f"  - {n}: {why}" for n, why in probs)
        raise SystemExit("[중단] 압축파일에 넣으면 안 되는 내용이 있습니다. 고친 뒤 다시 실행하세요.\n" + lines)
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"{name}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        for k in sorted(members):
            info = zipfile.ZipInfo(f"{name}/{k}", ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, members[k])
    return target


def main() -> None:
    ap = argparse.ArgumentParser(description="연수용 실습 압축파일 만들기")
    ap.add_argument("--name", default="math-ai-tutor-2022", help="압축파일·폴더·저장소 이름")
    ap.add_argument("--out", type=Path, default=ROOT / "dist")
    a = ap.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9._-]+", a.name):
        raise SystemExit("이름은 영문·숫자·. _ - 만 쓰세요 (GitHub 저장소 이름 규칙).")
    z = build(a.name, a.out)
    with zipfile.ZipFile(z) as zf:
        n = len(zf.namelist())
    print(f"만듦: {z}  ({z.stat().st_size / 1024 / 1024:.1f} MB, 파일 {n}개)")
    print(f"검사 통과: 비밀 키·토큰·개인 식별 글자 없음. 압축을 풀면 {a.name}\\ 폴더 하나가 나옵니다.")


if __name__ == "__main__":
    main()
