from fontTools.ttLib import TTFont
base=r"C:\Users\Administrator\AppData\Local\Microsoft\Windows\Fonts"
for fn in ['fz_weibei_gbk.ttf','st_xinwei.ttf','fz_kaiti_gbk.ttf','仿宋_GB2312.ttf']:
    try:
        f=TTFont(base+'\\'+fn, fontNumber=0, lazy=True)
        print('==',fn)
        for n in f['name'].names:
            if n.nameID in (1,4,6) and n.platformID==3:
                print('  ',n.nameID, n.langID, n.toUnicode())
        print('   cmap',len(f.getBestCmap()))
    except Exception as e: print(fn,'ERR',e)
