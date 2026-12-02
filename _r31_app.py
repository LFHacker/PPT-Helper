import zipfile
P=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\template.pptx"
z=zipfile.ZipFile(P)
a=z.read("docProps/app.xml").decode("utf-8")
print(len(a))
print(a[:2500])
