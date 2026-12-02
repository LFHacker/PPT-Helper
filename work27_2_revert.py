# -*- coding: utf-8 -*-
"""撤回 A/B 实验带进包里的"惊艳"规则：视觉冲击力硬指标、上限表、强页验收、§6.11 设为默认。

保留：新机缺陷修复（P1–P6）、envcheck 13 项、run.cmd/ensure_pwsh、pack-config 开关、会话内版本冻结。
"""
import io
import re
import sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
SK = Path(r"D:\0.computer\1.Python\ppt-helper\docs\skills\ppt-pipeline.SKILL.md")
t = SK.read_text(encoding="utf-8")
before_len = len(t)

# 1) 删「视觉冲击力硬指标」+「上限同样硬」整段（到"模板约束在两种路线下的边界"为止）
start = t.find("**视觉冲击力硬指标")
end = t.find("**模板约束在两种路线下的边界**")
assert start > 0 and end > start, "找不到要删的指标段"
removed = t[start:end]
t = t[:start] + t[end:]
print(f"① 删「视觉冲击力硬指标 / 上限」段：{len(removed)} 字符")

# 2) 删交付前总验收里的「强页密度够」
t2 = re.sub(r"- \[ \] \*\*强页密度够\*\*：[^\n]*\n\s+[^\n]*\n", "", t)
if t2 == t:
    t2 = re.sub(r"- \[ \] \*\*强页密度够\*\*：[^\n]*\n", "", t)
print(f"② 删「强页密度够」验收项：{'是' if t2 != t else '未找到'}")
t = t2

# 3) §6.11 恢复为"需要时才走"
old611 = "**默认就走这里**（§1.1）：不需要在方案里挑，也不必先问用户。\n只有一种情况不用它——用户明确要求「只换字与图、绝不改动设计」，那时走 §6.6。"
new611 = ("**什么时候走这里**：需要整页重排版式、模板页不够用，或用户点名要 ppt-master。\n"
          "只换字与图、要求严格不动设计时走 §6.6。两条都由执行者按任务判断，不必先问用户。")
assert old611 in t, "§6.11 开头已被改动"
t = t.replace(old611, new611, 1)
print("③ §6.11 恢复为条件式（不再声称是默认路线）")

# 4) 第 6 步提示恢复中立
old6 = ("> **制作走 §6.11 的 ppt-master 流程**；§6.6 是可选做法，只在需要\"只换字与图、严格不动设计\"时用。\n"
        "> 无论走哪种，交付前都要过 §6.7 的门禁。")
new6 = ("> **两条做法按任务选**：只换字与图 → §6.6（模板页基底编辑）；要重排版式 → §6.11（ppt-master）。\n"
        "> 无论走哪种，交付前都要过 §6.7 的门禁。")
if old6 in t:
    t = t.replace(old6, new6, 1)
    print("④ 第 6 步提示恢复中立")
else:
    print("④ 第 6 步提示：未匹配（可能已改过）")

# 5) §1.1 恢复中立（保留"默认启用 + 开关"，去掉"生产就走 ppt-master"的断言）
old11 = ("**生产就走 ppt-master**（§6.11）：建工程 → 写 SVG 页面 → 质量闸门 → 导出原生 PPTX。\n"
         "和以前一样，不需要在几条方案里挑。**`template_build.py` 是可选的核对工具**\n"
         "（想确认成品与模板是否同构时跑 `check`），不参与默认流程。")
new11 = ("本包**默认启用** ppt-master（开关在 `pack-config.json`），但**不规定唯一路线**：\n"
         "模板页能覆盖需求就按 §6.6 做；需要整页重排才走 §6.11。\n"
         "**`template_build.py`** 是模板路线的引擎，也可单独用来核对成品与模板是否同构。")
if old11 in t:
    t = t.replace(old11, new11, 1)
    print("⑤ §1.1 恢复为「启用但不规定唯一路线」")
else:
    print("⑤ §1.1：未匹配")

SK.write_text(t, encoding="utf-8")

c = SK.read_text(encoding="utf-8")
print(f"\n净变化：{len(c)-before_len} 字符")
print("复核（应为 False）：")
for k, needle in {
    "视觉冲击力硬指标": "视觉冲击力硬指标",
    "上限同样硬": "上限同样硬",
    "§6.11 默认就走": "**默认就走这里**",
    "生产就走 ppt-master": "生产就走 ppt-master",
    "强页密度够": "强页密度够",
}.items():
    print(f"  {k:<22} {'仍在' if needle in c else '已清除'}")