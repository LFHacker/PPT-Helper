# -*- coding: utf-8 -*-
"""给「视觉冲击力硬指标」加**上限**：防止把"每页≥1处装饰"做成"堆装饰"。

依据（A·2.9 实测超标）：装饰件 18/页（标杆 2.0）、形状 25.8/页（标杆 12.0）、留白 0.0%（标杆 54.6%）、
强彩 35.7% / 饱和 79.9（标杆 62）。score 分项 ornament 0.00、color 0.35 → 总分被压。
"""
import io
import sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
SK = Path(r"D:\0.computer\1.Python\ppt-helper\docs\skills\ppt-pipeline.SKILL.md")
t = SK.read_text(encoding="utf-8")

OLD_ROW = "| 装饰 | 每页 **≥1 处非文字装饰**（线/色块/图形），**允许出血**，但不得压字 | `designcheck.py` DC-07 = 0 |"
assert OLD_ROW in t, "找不到装饰行"
NEW_ROW = ("| 装饰 | 每页 **1~3 处**非文字装饰（线/色块/图形），允许出血但不得压字；"
           "**≥5 处视为堆装饰** | `designcheck.py` DC-07 = 0 + `score.py` 的 ornament |")
t = t.replace(OLD_ROW, NEW_ROW, 1)

ANCHOR = "> 为什么单列这一节：ppt-master 只保证\"能导出\"，不保证\"好看\"。"
assert ANCHOR in t, "找不到说明段"
UPPER = """**上限同样硬（防止把"要惊艳"做成"堆满"）**

下限只说"不能太素"，但只给下限会被做成"满屏装饰"。下表是上限，全部取自标杆实测：

| 项 | 上限 | 标杆实测 | 超标怎么判 |
| --- | --- | --- | --- |
| 装饰件 | **≤3 个/页**（≥5 判堆装饰） | 中位 2.0 | `score.py rate` 的 `ornament` 分项（0.00 = 严重超） |
| 形状总数 | **≤16 个/页**（12 ± 30%） | 12.0 | `score.py` 的 `layout` 分项 + 目检 |
| 留白 | **≥25%**（0% 直接打回） | 54.6% | `score.py` 的 `color` 分项（留白） |
| 强彩 / 饱和度 | 强彩 **≤35%**、饱和 **≤70** | 彩色 42.2 / 饱和 62 | `score.py` 的 `color` 分项 |
| 文字面积 | **≤25%**（超过就是"文字墙"） | 18% | `elementcheck.py` + `score.py` |

> **两条一起用才有效**：下限管"别太素"（构件 ≥2 层、每 5 页 ≥1 强页），
> 上限管"别堆满"（装饰 ≤3、形状 ≤16、留白 ≥25%）。
> 实测反例：A·2.9 那版装饰件中位 **18 个/页**、形状 **25.8 个/页**、留白 **0.0%** ——
> 设计门禁全绿（0 error），可 score 的 ornament/color 两项直接 0.00，总分被压。
> **"惊艳"是密度对、不是密度高**。

"""
t = t.replace(ANCHOR, UPPER + ANCHOR, 1)
SK.write_text(t, encoding="utf-8")

c = SK.read_text(encoding="utf-8")
print("校验：")
print("  装饰上限行:", "1~3 处" in c and "≥5 处视为堆装饰" in c)
print("  上限表:", "上限同样硬" in c and "≤16 个/页" in c and "留白 | **≥25%" in c)