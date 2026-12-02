import zipfile, os
SRC=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\template.pptx"
DST=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\_rezip_only.pptx"
zin=zipfile.ZipFile(SRC); names=zin.namelist()
if os.path.exists(DST): os.remove(DST)
with zipfile.ZipFile(DST,"w",zipfile.ZIP_DEFLATED) as z:
    for n in names: z.writestr(n, zin.read(n))
print("rezip size", os.path.getsize(DST))
