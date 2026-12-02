# -*- coding: utf-8 -*-
import docx, io
p = r"D:\0.computer\1.Python\ppt-helper\《人民代表大会：我国的国家权力机关》精简教学设计 (1).docx"
d = docx.Document(p)
lines=[]
for i,para in enumerate(d.paragraphs):
    t=para.text.strip()
    if not t: continue
    lines.append(f"[{i}] {t}")
open(r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\materials\材料原文.txt","w",encoding="utf-8").write("\n".join(lines))
print("chars", sum(len(x) for x in lines), "paras", len(d.paragraphs))
