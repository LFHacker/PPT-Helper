# -*- coding: utf-8 -*-
"""从 build-plan 生成逐页讲稿 notes/NN.md + notes/total.md（与 pptx 备注同源）。"""
import json, os
P=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\build-plan.json"
d=json.load(open(P,encoding="utf-8"))
out=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\notes"
os.makedirs(out, exist_ok=True)
total=[]; lines_all=[]
for i,p in enumerate(d["pages"],1):
    t=p.get("text",{})
    # 取该页上屏文字（去掉空白槽）
    scr=[]
    for k,v in t.items():
        for para in v.get("p",[]):
            if para.strip(): scr.append(para.strip())
    notes=p.get("notes","").strip()
    md=[f"# 第{i:02d}页", "", "**上屏**", ""]
    md += [f"- {x}" for x in scr] or ["- （氛围页，仅标题与副标题）"]
    md += ["", "**口播**", "", notes, ""]
    body="\n".join(md)
    open(os.path.join(out,f"{i:02d}.md"),"w",encoding="utf-8").write(body)
    total.append(body)
    lines_all.append(f"## 第 {i:02d} 页\n\n**上屏**\n\n" + ("\n".join(f"- {x}" for x in scr) if scr else "- （氛围页）") + f"\n\n**口播**\n\n{notes}\n")
open(os.path.join(out,"total.md"),"w",encoding="utf-8").write(
 "# 《人民代表大会：我国的国家权力机关》说课 · 讲稿（22 页全）\n\n> 与 pptx 每页备注同源；上屏是概括，口播是展开。\n\n" + "\n".join(lines_all))
scr_chars=sum(len(x) for p in d["pages"] for v in p.get("text",{}).values() for x in v.get("p",[]) if x.strip())
note_chars=sum(len(p.get("notes","")) for p in d["pages"])
print("页数", len(d["pages"]), "上屏字数", scr_chars, "口播字数", note_chars, "比值", round(note_chars/scr_chars,2))
