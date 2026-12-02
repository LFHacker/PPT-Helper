import json
p=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\image_plan.json"
d=json.load(open(p,encoding="utf-8"))
IDEA={
 "02":"目录页是导航，靠四个章节名就行，没有可拍的实物",
 "04":"教材位置是「承上/本框/启下」的关系判断，属靠想通；配照片只会是装饰",
 "05":"学生卡点是认知描述，没有对应实物；对策是流程图，不是照片",
 "07":"四条素养是并列关系，四宫格本身承担图形，不需要照片",
 "09":"教法与学法是方法清单，属关系与做法，用标签条表达",
 "11":"导入靠的是两个问号，问题本身就是钩子；模板左下已有的课堂线稿足够交代情境",
 "13":"权力链条是因果/流程关系，必须用编号链条，照片不能替代",
 "15":"四项职权是分类关系，四宫格+问法即可说清；会场照片已在第14页用过，不重复",
 "16":"代表的权利义务是条文清单，靠归类；代表通道照片未核实授权，不发",
 "17":"辨析是观点对观点，两栏对照即可，无需照片",
 "19":"小结是四个关键词，属收束，用左圆+四条最清楚",
 "20":"板书是结构图，本身就是要展示的图形",
 "21":"反思是自评，属判断，不配图"
}
VISUAL={
 "08":"人民大会堂是这堂课的议事场所，学生要看见国徽与柱廊，才明白「最高国家权力机关」不是一句抽象话",
 "12":"万人大礼堂就是近3000名代表开会的地方，看见满场座位才理解「人民选出的代表坐在这里」",
 "14":"全国人大会议会场：国徽、主席台、代表席一次看见，议程上的四项职权才有落脚处"
}
for it in d["items"]:
    no=str(it["slide"])
    if no in VISUAL:
        it["recipe"]="split_side"; it["needs_image"]=True; it["image_slots"]=1; it["size_range"]="25%~45%"
        it["necessity"]="visual"; it["necessity_reason"]=VISUAL[no]
    elif no in IDEA:
        it["recipe"]="no_photo"; it["needs_image"]=False; it["image_slots"]=0; it["size_range"]="-"
        it["necessity"]="idea"; it["necessity_reason"]=IDEA[no]
    else:
        it["necessity"]="atmosphere"
        it.setdefault("necessity_reason","氛围页：模板自带满版红色底纹（template_keep）")
d["necessity_source"]="D:\\0.computer\\1.Python\\ppt-helper\\work31-renmin-daibiao\\05-内容蓝图.json"
d["necessity_note"]="necessity 由 agent 逐页表态；necessity_advice 只是词表建议（内容页精确率约 29%，不作判据）"
json.dump(d, open(p,"w",encoding="utf-8"), ensure_ascii=False, indent=2)
print("ok")
