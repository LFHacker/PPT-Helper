# -*- coding: utf-8 -*-
import json
P=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\build-plan.json"
d=json.load(open(P,encoding="utf-8")); pages=d["pages"]
def settext(no,key,paras,pt=None):
    it={"p":paras}
    if pt: it["pt"]=pt
    pages[no-1].setdefault("text",{})[key]=it
# P05 学情：三个框各补一行，填掉框内大片空白
settext(5,"矩形 25",["已有基础：初中接触过国家机构，日常关注两会新闻","也知道「人民选代表、代表开会」这条常识"],17)
settext(5,"矩形 42",["卡点一：分不清全国人大与它的常委会","卡点二：分不清人大与「一府一委两院」"],17)
settext(5,"矩形 48",["对策：以真实议程为载体","用流程图把权力链条画出来，用归类活动把四项职权落地"],17)
# P09 教学法：虚线框内补到 4 条，填掉中段空白
settext(9,"文本框 9",[
 "总议题：一切权力属于人民，人大如何把「人民」二字落到实处",
 "子议题一 权力之源 · 子议题二 权力之枢 · 子议题三 权力之托",
 "学生活动：补全流程图、分组解读大会议程、模拟撰写代表建议、辨析反思",
 "教法配套：情境教学、案例探究、图表分析，为三个子议题服务"
],18)
d["out"]=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\out\deck_v4.pptx"
json.dump(d, open(P,"w",encoding="utf-8"), ensure_ascii=False, indent=2)
print("patched")
