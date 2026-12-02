import json
p=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\05-内容蓝图.json"
d=json.load(open(p,encoding="utf-8"))
S={s["no"]:s for s in d["slides"]}
S["02"]["notes"]="我的说课分四块。第一块教材与学情，先说这一框在教材里的位置，再说学生真实的起点；第二块目标与重难点，四个核心素养，一处重点、一道难点；第三块议题探究，也就是教学过程，用三个子议题把权力运行这条链走一遍；第四块辨析与收束，一个错误观点、四个关键词、一份板书。四块的顺序就是讲稿的顺序——屏幕上出现哪一块，我就在讲哪一块，不会出现「屏幕在讲后面、落讲在前面」的情况。"
S["12"]["bullets"]=["权力从哪来：人民通过民主选举产生各级人大代表","权力对谁负责：人大对人民负责、受人民监督","一句话：人大代表人民，人大行使国家权力"]
json.dump(d, open(p,"w",encoding="utf-8"), ensure_ascii=False, indent=2)
print("ok")
