"""configs/ebsi_eq_map.json 의 unicode 표에 항목 추가. usage: python tools/review/add_uni.py"""
import json
ADD = {"⊄": r"\not\subset", "⊅": r"\not\supset"}
f = "configs/ebsi_eq_map.json"
m = json.load(open(f, encoding="utf-8"))
for k, v in ADD.items():
    m["unicode"].setdefault(k, v)
json.dump(m, open(f, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print({k: m["unicode"][k] for k in ADD})
