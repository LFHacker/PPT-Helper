import io,sys,json
from docx import Document
p=r"C:\Users\Administrator\Desktop\白衣秉丹心 祁连石榴红：从高金城事迹读懂烽火里的共同体力量.docx"
d=Document(p)
out=[]
for i,par in enumerate(d.paragraphs):
    t=par.text.strip()
    if t: out.append(f"[P{i:02d}][{par.style.name}] {t}")
print("paras total", len(d.paragraphs))
print("tables", len(d.tables))
for ti,tb in enumerate(d.tables):
    for ri,row in enumerate(tb.rows):
        out.append(f"[T{ti} R{ri}] " + " | ".join(c.text.strip() for c in row.cells))
print("inline_shapes", len(d.inline_shapes))
open(r"work28-gaojincheng-shiliu\_material.txt","w",encoding="utf-8").write("\n".join(out))
# dump styles summary
print("STYLES:", sorted({p.style.name for p in d.paragraphs}))
