import zipfile,re
P=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\template.pptx"
z=zipfile.ZipFile(P)
for n in ["ppt/slides/_rels/slide5.xml.rels","ppt/slides/_rels/slide16.xml.rels","ppt/slides/_rels/slide6.xml.rels"]:
    r=z.read(n).decode("utf-8")
    print("==",n)
    for m in re.findall(r'<Relationship[^>]*/>', r):
        print("  ", re.sub(r'Type="[^"]*/(\w+)"', r'Type=\1', m))
