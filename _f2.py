from fontTools.ttLib import TTFont
p=r"C:\Users\Administrator\AppData\Local\Microsoft\Windows\Fonts\仿宋_GB2312.ttf"
try:
    f=TTFont(p, fontNumber=0, lazy=True)
    names={n.nameID:n.toUnicode() for n in f['name'].names if n.platformID==3}
    print(names.get(1),'|',names.get(4),'|cmap',len(f.getBestCmap()))
except Exception as e: print('ERR',e)
