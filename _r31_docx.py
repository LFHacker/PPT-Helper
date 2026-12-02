import docx, sys
p = r"D:\0.computer\1.Python\ppt-helper\《人民代表大会：我国的国家权力机关》精简教学设计 (1).docx"
d = docx.Document(p)
out=[]
for i,para in enumerate(d.paragraphs):
    t=para.text.strip()
    if not t: continue
    st=para.style.name if para.style else ""
    out.append(f"[{i}|{st}] {t}")
print("\n".join(out))
print("\n===TABLES===", len(d.tables))
for ti,tb in enumerate(d.tables):
    print(f"--table {ti}: {len(tb.rows)}x{len(tb.columns)}")
    for r in tb.rows:
        print(" | ".join(c.text.strip() for c in r.cells))
print("\n===IMAGES===")
import zipfile
z=zipfile.ZipFile(p)
for n in z.namelist():
    if n.startswith("word/media/"): print(n, z.getinfo(n).file_size)
