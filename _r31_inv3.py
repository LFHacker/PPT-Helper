import json
p=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\template_inventory.json"
d=json.load(open(p,encoding="utf-8"))
lines=[]
for s in d["pages"]:
    lines.append(f"===== P{s.get('tpl')} layout={s.get('layout')} shapes={len(s.get('shapes',[]))}")
    for e in s.get("shapes",[]):
        t=(e.get("text") or "").replace("\n"," ⏎ ")[:80]
        lines.append(f"  - {e.get('type')} key={e.get('key')!r} pt={e.get('max_pt')} txt={t!r}")
open(r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\_inv_all.txt","w",encoding="utf-8").write("\n".join(lines))
print("bytes",len("\n".join(lines)))
