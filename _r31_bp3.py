import json
for P,key in ((r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\05-内容蓝图.json","slides"),):
    d=json.load(open(P,encoding="utf-8"))
    for sl in d[key]:
        if sl["no"]=="02":
            sl["bullets"]=["教材与学情","目标与重难点","议题探究","辨析与收束"]
            sl["_note"]="目录页上屏只有四个章名（每框 5 字，模板框宽所限）；要点说明进 notes"
    json.dump(d, open(P,"w",encoding="utf-8"), ensure_ascii=False, indent=2)
print("ok")
