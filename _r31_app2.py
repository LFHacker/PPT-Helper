import zipfile,re
P=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\template.pptx"
z=zipfile.ZipFile(P)
a=z.read("docProps/app.xml").decode("utf-8")
open(r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\_app_xml.txt","w",encoding="utf-8").write(a)
print("Slides tag:", re.findall(r'<Slides>\d+</Slides>', a))
print("TitlesOfParts count:", len(re.findall(r'<vt:lpstr>', a)))
print("headingpairs:", re.findall(r'<vt:lpstr>([^<]*)</vt:lpstr>', a)[:6])
