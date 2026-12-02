import json
p=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\template_inventory.json"
d=json.load(open(p,encoding="utf-8"))
lines=[]
for s in d["pages"]:
    ts=[e for e in s["shapes"] if (e.get("text") or "").strip()]
    pics=[e for e in s["shapes"] if e["type"].startswith("PICTURE")]
    lines.append(f"===== P{s['tpl']}  {s['layout']}  shapes={len(s['shapes'])}  文字槽={len(ts)}  图片={len(pics)}")
    for e in ts:
        lines.append(f"   [{e['key']}] pt={e.get('max_pt')} :: {(e.get('text') or '')[:95]!r}")
    if pics:
        lines.append("   图片: " + ", ".join(e["key"] for e in pics))
open(r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\_inv_text.txt","w",encoding="utf-8").write("\n".join(lines))
print("ok")
