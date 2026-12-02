import re
a=open(r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\_app_xml.txt",encoding="utf-8").read()
# show structural skeleton only: tags without text
i=a.find("<TitlesOfParts>"); j=a.find("</TitlesOfParts>")
seg=a[i:j+16]
seg2=re.sub(r'>[^<]*<', '><', seg)
print(seg2[:1500])
print("\nvarsize:", re.findall(r'<vt:vector size="(\d+)" baseType="lpstr">', a))
