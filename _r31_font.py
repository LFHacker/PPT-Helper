import json
p=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\10-字体方案.json"
d=json.load(open(p,encoding="utf-8"))
d["大标题"]="方正北魏楷书_GBK"
d["小标题"]="华文新魏"
d["正文"]="方正楷体_GBK"
d["理由"]=("大标题用方正北魏楷书_GBK：碑刻笔意、笔宽足，压得住党政红底与 96~220pt 的超大字号，"
          "全篇只此一款；小标题用华文新魏：同为魏碑一路，与标题同族不同级，做章节名与胶囊标签；"
          "正文用方正楷体_GBK：楷体在投影上比仿宋饱满，且属七款内的正文级字体。三款都在 FontGroup 内。")
d["_备注"]="族名已按 fonttool list 的真实 name 表书写（方正楷体_GBK 带下划线，不是 方正楷体GBK）"
json.dump(d, open(p,"w",encoding="utf-8"), ensure_ascii=False, indent=2)
print("ok")
