# Bug: Skill 生成后 validate.py 形状匹配误判（图片/文本框重叠）

**日期**: 2026-08-29
**版本**: v0.0.1F
**优先级**: 中

## 现象
运行 `runTest/skill_generator_runTest.py` 时，个别模板（如「扶悦佳 公正司法pptx」）生成 Skill 后，
其配套 `scripts/validate.py` 校验骨架 PPTX 失败，报错：

- `[ERROR] 页 12 元素 shape_4 附近未找到图片素材`
- 修复该问题后继续报 `[ERROR] 页 12 元素 shape_7 附近未找到文本框`

但实际上骨架中对应位置确实存在 PICTURE / TEXT_BOX 形状。

## 根因
`validate.py` 的 `_nearest()` 匹配逻辑存在两个缺陷：

1. **未按形状类型过滤**：图片元素校验时，`_nearest()` 在所有形状中找“距离最近且在容差内”的任意形状，
   再事后判断 `shape_type != PICTURE`。当同一位置既有文本框又有图片时（例如解析出的部分元素几何
   极小、相互重叠），排在列表前面的文本框会先命中，导致“未找到图片素材”误判。

2. **文本校验同样被同位置图片干扰**：文本框校验时 `_nearest()` 未过滤类型，返回了同位置的 PICTURE，
   而 PICTURE 没有 `text_frame`，导致“未找到文本框”误判。

本质上：`_nearest()` 应在“找最近形状”时就限定目标类型，而不是事后判断。

## 修复
修改 `src/skill_generator/scripts.py` 中生成 `validate.py` 的源码模板：

1. `_nearest()` 增加 `predicate` 参数，可在寻找最近形状时按条件过滤；比较条件由 `<` 改为 `<=`，
   保证同距离时取列表中靠后的（更稳定）。
2. 图片校验改为：`_nearest(..., predicate=lambda s: s.shape_type == MSO_SHAPE_TYPE.PICTURE)`，
   只匹配 PICTURE 形状。
3. 文本校验改为：`_nearest(..., predicate=lambda s: s.has_text_frame)`，只匹配文本框形状。

同时修正 `runTest/skill_generator_runTest.py`：
- `generate_skill()` 调用时传入解析产物目录（`ppt-parser/<模板名>`），使素材实体与分析报告
  能被复制进 Skill（此前未传导致 `analysis_report.md` 与 assets 实体缺失，结构完整性为 False）。
- 删除旧 render.py 流程遗留的死代码 `_fit_to_constraints` / `_build_sample_content`。

## 验证
重新运行 `python runTest/skill_generator_runTest.py`：

- 5 份可解析模板全部 `[OK]`：结构完整 True、脚本可运行 True；
- 1 份损坏模板（实为改名 PDF）按预期跳过；
- 生成的 Skill 包含 `references/layout_spec.json`、`references/analysis_report.md`、
  `assets/` 实体素材与 `assets/asset_map.json`，SKILL.md 明确告知 AI 分析结论与素材位置映射。
