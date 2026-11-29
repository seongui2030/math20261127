"""AI Hub zip 파일 안을 들여다보는 점검 도구 (원본 zip 은 수정하지 않습니다).

예시 (저장소 루트 또는 아무 곳에서나, python 3.11 기준):

  # 1) 라벨링 zip 안에 무엇이 들어 있는지 목록 보기
  python scripts/peek_aihub_zip.py --root "D:/수학" --pattern "VL_08*"

  # 2) 샘플 JSON 2개를 samples_aihub 폴더로 꺼내기 (채팅에 올릴 파일)
  python scripts/peek_aihub_zip.py --root "D:/수학" --pattern "VL_08*" --extract 2

  # 3) 파일 자체는 올리고 싶지 않을 때: 키(항목 이름)와 값 길이만 출력 -> 그 텍스트를 붙여넣기
  python scripts/peek_aihub_zip.py --root "D:/수학" --pattern "VL_08*" --schema
"""
from __future__ import annotations

import argparse
import json
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any


def find_zips(root: Path, pattern: str) -> list[Path]:
    return sorted(p for p in root.rglob(f"{pattern}.zip") if p.is_file())


def describe_value(v: Any, max_len: int = 30) -> str:
    """값 자체는 앞부분만 보여 줍니다. (원문 전체를 노출하지 않기 위함)"""
    if isinstance(v, str):
        head = v[:max_len].replace("\n", "\\n")
        return f'str(len={len(v)}) "{head}{"..." if len(v) > max_len else ""}"'
    if isinstance(v, (int, float, bool)) or v is None:
        return f"{type(v).__name__} {v!r}"
    if isinstance(v, list):
        return f"list(len={len(v)})"
    if isinstance(v, dict):
        return f"dict(keys={len(v)})"
    return type(v).__name__


def walk_schema(obj: Any, path: str = "$", depth: int = 0, max_depth: int = 6) -> list[str]:
    lines: list[str] = []
    if depth > max_depth:
        return lines
    if isinstance(obj, dict):
        for k, v in obj.items():
            lines.append(f"{path}.{k}: {describe_value(v)}")
            lines.extend(walk_schema(v, f"{path}.{k}", depth + 1, max_depth))
    elif isinstance(obj, list) and obj:
        lines.extend(walk_schema(obj[0], f"{path}[0]", depth + 1, max_depth))
    return lines


def read_json_member(zf: zipfile.ZipFile, info: zipfile.ZipInfo) -> Any:
    raw = zf.read(info)
    for enc in ("utf-8-sig", "utf-8", "cp949"):
        try:
            return json.loads(raw.decode(enc))
        except Exception:
            continue
    raise ValueError(f"JSON 해석 실패: {info.filename}")


def main() -> None:
    ap = argparse.ArgumentParser(description="AI Hub zip 점검 도구")
    ap.add_argument("--root", type=Path, required=True, help="zip 이 들어 있는 최상위 폴더 (예: D:/수학)")
    ap.add_argument("--pattern", type=str, required=True, help='파일명 패턴, 예: "VL_08*" (확장자 .zip 제외)')
    ap.add_argument("--extract", type=int, default=0, help="앞에서 N개의 파일을 꺼냄")
    ap.add_argument("--ext", type=str, default=".json", help="꺼낼 파일 확장자 (기본 .json)")
    ap.add_argument("--out", type=Path, default=Path("samples_aihub"), help="꺼낸 파일을 둘 폴더")
    ap.add_argument("--schema", action="store_true", help="첫 JSON 하나의 구조(키, 타입, 값 앞부분)를 출력")
    args = ap.parse_args()

    zips = find_zips(args.root, args.pattern)
    if not zips:
        print(f"[알림] 일치하는 zip 이 없습니다: root={args.root} pattern={args.pattern}.zip")
        return

    for zpath in zips:
        print("=" * 70)
        print(f"{zpath.name}  ({zpath.stat().st_size / 1024:.0f} KB)")
        with zipfile.ZipFile(zpath) as zf:
            members = [i for i in zf.infolist() if not i.is_dir()]
            ext_count = Counter(Path(i.filename).suffix.lower() or "(없음)" for i in members)
            print(f"  파일 {len(members)}개 | 확장자별: {dict(ext_count)}")
            for i in members[:5]:
                print(f"   - {i.filename}  ({i.file_size / 1024:.1f} KB)")
            if len(members) > 5:
                print(f"   ... 외 {len(members) - 5}개")

            targets = [i for i in members if i.filename.lower().endswith(args.ext.lower())]

            if args.schema and targets:
                data = read_json_member(zf, targets[0])
                print(f"\n  [구조] {targets[0].filename}")
                if isinstance(data, list):
                    print(f"  최상위: list(len={len(data)}) - 첫 항목 기준으로 표시")
                    data = data[0] if data else {}
                for line in walk_schema(data):
                    print("   ", line)

            if args.extract and targets:
                out_dir = args.out / zpath.stem
                out_dir.mkdir(parents=True, exist_ok=True)
                for i in targets[: args.extract]:
                    dest = out_dir / Path(i.filename).name
                    dest.write_bytes(zf.read(i))
                    print(f"  [추출] {dest}")

    print("\n[완료]")


if __name__ == "__main__":
    main()
