# 参考案例图谱使用说明

本目录不是模板库，也不是把所有参考页混成一个平均色板。每条 `pages` 记录都代表一张真实参考页，记录其候选信息关系、视觉原型、证据密度和可观看的页面图。

## 制作新 PPT 时

1. 先完成新稿的 `page_blueprints.json`，确定本页的 `relation`、`page_goal`、节点和证据。
2. 在 `retrieval_index.json` 中找 `relation`、`page_role` 或 `visual_archetypes` 相近的 3–5 页。
3. 查看这些真实页面图片，归纳它们各自的主视觉、证据作用、文字退让方式、构图节奏和材料感。
4. 原创制作新页面：可以学习决策，不能复制参考页的文字、坐标、图片、色值组合或单页布局。

## 金标准边界

`heuristic_candidate` 是程序根据文本与元素结构得到的候选标签；`vision_candidate` 是本地视觉模型补充过的候选判断。两者都不是设计师意图。只有人工确认或视觉模型分析后再人工确认的页面，才可升级为 `reviewed_reference`。优先处理 `review_queue.json`，每确认一页都补充“为什么这页成立”的设计决策。
