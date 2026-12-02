# -*- coding: utf-8 -*-
"""四组统一跑门禁：每组用自己的技能包脚本，记录退出码与首条报错。"""
import io
import json
import subprocess
import sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
W = Path(r"D:\0.computer\1.Python\ppt-helper")
PY = sys.executable

PACKS = {
    "2.6": Path(r"C:\Users\Administrator\Desktop\ppt-skills\2.6-release\ppt-skills-pack\skills\ppt-pipeline\assets"),
    "2.9": Path(r"C:\Users\Administrator\Desktop\ppt-skills\2.9-release\ppt-skills-pack\skills\ppt-pipeline\assets"),
}
GROUPS = [("A·2.6", W / "cmpA26", "2.6"), ("A·2.9", W / "cmpA29", "2.9"),
          ("B·2.6", W / "cmpB26", "2.6"), ("B·2.9", W / "cmpB29", "2.9")]

GATES = [
    ("designcheck", ["designcheck.py", "check", "{deck}"]),
    ("elementcheck", ["elementcheck.py", "check", "{deck}"]),
    ("repeatcheck", ["repeatcheck.py", "check", "{deck}"]),
    ("ai_smell_report", ["ai_smell.py", "report", "{deck}"]),
    ("fonttool_checkdeck", ["fonts/fonttool.py", "check-deck", "{deck}"]),
    ("fontembed_check", ["fontembed.py", "check", "{deck}"]),
    ("score", ["score.py", "rate", "{deck}", "--renders", "{renders}"]),
]

results = {}
for tag, root, ver in GROUPS:
    deck = root / "out/deck.pptx"
    renders = root / "renders"
    row = {}
    for name, argv in GATES:
        script = PACKS[ver] / argv[0]
        if not script.is_file():
            row[name] = {"exit": None, "note": "脚本不存在"}
            continue
        args = [PY, str(script)] + [a.format(deck=deck, renders=renders) for a in argv[1:]]
        try:
            r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=300, cwd=str(root))
            out = (r.stdout or "") + (r.stderr or "")
            first = next((l.strip() for l in out.splitlines()
                          if l.strip() and ("error" in l.lower() or "✗" in l or "问题" in l)),
                         out.strip().splitlines()[-1][:120] if out.strip() else "")
            row[name] = {"exit": r.returncode, "first": first[:160]}
        except subprocess.TimeoutExpired:
            row[name] = {"exit": None, "first": "超时 300s"}
        print(f"  {tag:<8} {name:<20} exit={row[name]['exit']}")
    results[tag] = row

(W / "cmp_compare").mkdir(exist_ok=True)
(W / "cmp_compare/gates4.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
print("\n写入 cmp_compare/gates4.json")