# Bug: 视觉风格 DNA 提取到主题字体占位符与超大装饰字号，污染字体体系/字号梯度

**日期**: 2026-09-01
**版本**: v0.1.0（视觉风格智能感知）
**优先级**: 中

## 现象

`src/parser/visual_dna.py` 的 `extract_visual_dna()` 提取张超模板 PPT 的字体体系
与字号梯度时，出现两类脏数据：
1. 字体体系中出现 `+mn-ea`、`+mn-lt` 等以 `+` 开头的「内部主题字体占位符」；
2. 字号梯度中出现 412.95pt 之类的超大装饰字号（如章节页「PART 01」巨型数字），
   导致「正文 20pt → 标题 32pt」的正常层级参考被极端值拉偏。

以上数据会被 `web_skill_md.py` 的 `render_visual_dna()` 写入 SKILL.md，
污染对 AI 的视觉复刻约束。

## 根因

1. python-pptx 在未显式指定字体名时，会返回主题字体占位符（如 `+mn-ea` =
   majorEastAsian、`+mn-lt` = majorLatin），它们不是真实字体名，不应参与统计；
2. 装饰性超大字号是版式设计的一部分，但不应进入「正文→标题」的层级梯度，
   否则会破坏字号比例的参考价值。

## 修复

在 `src/parser/visual_dna.py` 增加两道过滤：
1. 新增常量 `_THEME_FONT_PREFIX = "+"`，统计字体时跳过以 `+` 开头的占位符
   （`if name and not name.startswith(_THEME_FONT_PREFIX)`）；
2. 新增常量 `_FONT_SIZE_MAX = 96.0`（Pt），只统计
   `0 < font.size <= _FONT_SIZE_MAX` 的字号，超大装饰字不计入梯度。

## 验证

重新运行 `_test_visual_dna.py`，字体体系仅含真实字体（微软雅黑等），字号梯度
恢复为 20 / 24 / 28 / 32pt 的正常层级，SKILL.md 中「全局风格 DNA」章节输出
符合预期。
