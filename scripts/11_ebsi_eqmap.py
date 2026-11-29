r"""수식 글꼴 전용 코드 -> LaTeX 1차 변환 (1단계: 글자 단위 치환).

거듭제곱·분수·근호·큰 중괄호처럼 '위치'가 필요한 구조는 2단계에서 처리하므로,
이 단계에서는 구조 기호(BAR, \sqrt, BRACE1~4, \dot, \frown)를 눈에 띄는 표시로만 남깁니다.

사용 예 (PowerShell)
    python scripts\11_ebsi_eqmap.py --chunks data\ebsi\chunks          # 변환표에 없는 코드가 있는지 점검
    python scripts\11_ebsi_eqmap.py --chunks data\ebsi\chunks --show 2022_09 5 22
"""
from __future__ import annotations
import argparse, collections, json
from pathlib import Path

MAP_PATH = Path(__file__).resolve().parent.parent / "configs" / "ebsi_eq_map.json"


def load_map(path: Path = MAP_PATH):
    m = json.loads(path.read_text(encoding="utf-8"))
    return m["pua"], m["unicode"]


def decode_basic(text: str, pua=None, uni=None):
    """returns (변환된 글, 변환표에 없는 코드 목록)"""
    if pua is None:
        pua, uni = load_map()
    out, unknown = [], []
    for ch in text:
        o = ord(ch)
        if 0xE000 <= o <= 0xF8FF:
            e = pua.get(f"{o:04X}")
            if e is None:
                unknown.append(f"{o:04X}")
                out.append(f"<?{o:04X}>")
            elif e["kind"] == "struct":
                out.append(f"⟦{e['latex']}⟧")
            else:
                out.append(e["latex"])
        else:
            out.append(uni.get(ch, ch))
    return "".join(out), unknown


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chunks", type=Path, required=True, help="10_ebsi_chunk.py 결과 폴더")
    ap.add_argument("--show", nargs="+", help="회차(예: 2022_09) 와 문항 번호들")
    a = ap.parse_args()
    pua, uni = load_map()
    miss = collections.Counter()
    total = 0
    for f in sorted(a.chunks.glob("*.jsonl")):
        for line in f.read_text(encoding="utf-8").splitlines():
            q = json.loads(line)
            total += 1
            _, unk = decode_basic(q["raw_text"], pua, uni)
            miss.update(unk)
            if a.show and q["exam"].startswith(a.show[0]) and str(q["number"]) in a.show[1:]:
                print(f"[{q['exam']} {q['number']}번]\n{decode_basic(q['raw_text'], pua, uni)[0]}\n")
    print(f"문항 {total}개 점검 / 변환표에 없는 코드: {dict(miss) if miss else '없음'}")


if __name__ == "__main__":
    main()
