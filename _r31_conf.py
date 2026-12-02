import json
p=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\02-需求规格.json"
d=json.load(open(p,encoding="utf-8"))
for r in d["requirements"]: r["confirmed"]=True
for a in d["assumptions"]: a["confirmed"]=True
json.dump(d, open(p,"w",encoding="utf-8"), ensure_ascii=False, indent=2)
print("ok")
