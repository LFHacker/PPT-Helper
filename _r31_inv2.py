import json
p=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\template_inventory.json"
d=json.load(open(p,encoding="utf-8"))
pg=d["pages"]
lines=[]
for s in pg:
    lines.append(f"===== P{s.get('index')} layout={s.get('layout')} elements={s.get('element_count')}")
    for e in s.get("elements",[]):
        t=(e.get("text") or "").replace("\n"," / ")[:70]
        lines.append(f"   - [{e.get('type')}] name={e.get('name')!r} id={e.get('shape_id')} txt={t!r}")
open(r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\_inv_all.txt","w",encoding="utf-8").write("\n".join(lines))
print("pages",len(pg),"chars",sum(len(x) for x in lines))
print(json.dumps(pg[0], ensure_ascii=False)[:600])
