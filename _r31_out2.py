import json
P=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\build-plan.json"
d=json.load(open(P,encoding="utf-8"))
d["out"]=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\out\deck_v2.pptx"
json.dump(d, open(P,"w",encoding="utf-8"), ensure_ascii=False, indent=2)
print("out ->", d["out"])
