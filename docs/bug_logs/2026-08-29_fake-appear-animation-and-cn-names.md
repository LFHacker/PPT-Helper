# Bug: 每个动画组多出虚假“出现”动画 + 效果名/触发名仅有英文

**日期**: 2026-08-29
**版本**: v0.0.1F
**优先级**: 高

## 现象

用户比对《扶悦佳 公正司法pptx.pptx》分析报告与源 PPT 时发现两个问题：

1. **虚假 appear**：每一个动画组的第一个动画都是 `appear`（出现，时长 1ms），
   但制作者并没有手动添加“出现”动画，疑似某种默认参数配置；
2. **只有英文名**：动画效果（如 `wipe_in` / `wipe_out`）与触发方式
   （如 `on_click`）只显示英文，需要中英双语，且中文必须是 WPS 中的
   对应中文动画名与触发名。

## 根因

`src/parser/xml_extractor.py` 对 `p:timing` 动画树的解析存在两个问题：

1. **虚假 appear（主因）**：
   PowerPoint/WPS 的每个预设动画组 `<p:par>` 内，除了真实动画节点外，
   总是自动附带一个 `<p:set>` 节点（将目标元素 `style.visibility` 置为
   `visible`，时长 1ms），用于“播放动画前先让元素可见”的初始化。
   该 `<p:set>` 被 `_walk_timing_tree()` 当作独立叶子动画解析，
   经 `_infer_semantic()` 推断为 `appear`，于是每个动画组都多出一条
   虚假的“出现”动画。

2. **效果名/触发名仅有英文**：
   `AnimationRecord` 只存英文 `effect` / `trigger`，报告直接展示英文；
   缺少 WPS 中文名称的映射关系。

## 修复

修改 `src/parser/xml_extractor.py`、`src/parser/blueprint.py`、
`src/parser/reporter.py` 三个文件：

1. **`_walk_timing_tree()`**：新增 `skip_set` 参数。遍历到 `par` 节点时，
   判断其动画组内是否存在非 `set` 的真实动画节点：
   - 若存在 → 组内 `set` 是自动可见性初始化，置 `skip_set=True` 跳过；
   - 若组内只有 `set` 节点（真·“出现/消失”动画）→ 保留为独立动画记录。

2. **`blueprint.py`**：`AnimationRecord` 新增 `effect_cn` / `trigger_cn`
   两个字段，存放 WPS 中文名。

3. **`xml_extractor.py`**：
   - 新增 `_EFFECT_CN` 映射表（效果英文名 → WPS 中文名，覆盖入场/退场/
     强调/媒体/语义推断全量），并新增 `_effect_cn()` 辅助函数（支持
     `_in/_out` 后缀兜底派生，如 `wipe_in` → 擦除）；
   - 新增 `_TRIGGER_CN_MAP`（on_click → 单击时、with_previous →
     与上一动画同时、after_previous → 上一动画之后）；
   - `_parse_effect()` / `_parse_media_node()` 构造记录时回填 `effect_cn`
     与 `trigger_cn`。

4. **`reporter.py`**：`_fmt_animation()` 效果名与触发方式改为
   “中文（英文）”双语展示。

## 验证

重新运行 `python runTest\parser_runTest.py`：

* 全部 5 份模板解析成功，JSON 读回校验通过；
* 总动画数 735 → 567（扶悦佳 229→146、张超 497→329、钟佳怡 126→83、
  数学 15→9），虚假 `appear` 记录清零；
* 全量 567 条动画效果均映射到中文（如 擦除（wipe_in）、淡入（fade_in）、
  飞入（fly_in）、劈裂（barn_in）、播放视频（media_video））；
* 报告展示示例：
  `效果:擦除（wipe_in），触发:单击时（on_click），方向:up`。
