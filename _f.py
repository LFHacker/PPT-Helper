from fontTools.ttLib import TTFont
for p in [r"C:\Users\Administrator\.dsh\skills\ppt-pipeline\assets\fonts\library\fangsong_gb2312.ttf", r"C:\Windows\Fonts\simfang.ttf"]:
    try:
        f=TTFont(p, fontNumber=0, lazy=True)
        names={n.nameID:n.toUnicode() for n in f['name'].names if n.platformID==3}
        print(p, '|', names.get(1), '|', names.get(4), '|', len(f.getBestCmap()))
    except Exception as e: print(p,'ERR',e)
