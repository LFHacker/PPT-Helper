import json,io
d=json.load(open(r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\template_inventory.json",encoding="utf-8"))
print("TOP KEYS", list(d.keys()) if isinstance(d,dict) else type(d))
out=io.StringIO()
def w(*a): print(*a, file=out)
sl = d.get("slides") if isinstance(d,dict) else d
for s in sl[:3]:
    w(json.dumps(s, ensure_ascii=False, indent=1)[:3000])
open(r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\_inv_sample.txt","w",encoding="utf-8").write(out.getvalue())
print("slides", len(sl))
