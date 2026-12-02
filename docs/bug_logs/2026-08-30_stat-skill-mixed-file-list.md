# Bug: _stat_skill 统计误判导致旧版 Skill 结构完整性全部 False

**日期**: 2026-08-30
**版本**: v0.1.0（网页为桥 · 程序转 PPT 新方案）
**优先级**: 中

## 现象

新增 `generate_web_skill`（网页版 Skill 生成）后，运行
`runTest/skill_generator_runTest.py`：

- 旧版（`generate_skill`）生成的 Skill 全部显示 `结构完整: False`；
- 受控弹性（动态改版式）验证环节全部 `Skill 生成失败`。

但手动检查 Skill 目录，文件实际都存在。

## 根因

`src/skill_generator/generator.py` 的 `_stat_skill()` 用于统计 Skill
产物完整性（`all_ok`）。为适配网页版 Skill，第一次修改时把
`validate_web.py` **无条件**加入了待校验文件清单：

```python
files = {
    "SKILL.md": ...,
    "validate_web.py": skill_dir / "scripts" / "validate_web.py",  # 无条件加入
    ...
}
```

而旧版 Skill 根本不含 `validate_web.py`（只有 `build_pptx.py` /
`validate.py`），导致 `all_ok = all(p.exists() and ...)` 恒为 False，
连带 `_generate_expand_skill` 判定生成失败。

## 修复

`_stat_skill()` 增加 `web_skill: bool` 参数，按 Skill 类型分别组装
待校验文件清单：

- `web_skill=True`（网页版）：校验 `validate_web.py` + `html_template.html`；
- `web_skill=False`（旧版）：校验 `build_pptx.py` + `validate.py`；
- 公共部分（SKILL.md / template.pptx / asset_map.json / layout_spec.json /
  analysis_report.md）两者一致。

`generate_web_skill()` 调用处传入 `web_skill=True`，旧版 `generate_skill()`
保持默认 `False` 不变。

## 验证

重新运行 `python runTest/skill_generator_runTest.py`：

- 旧版 Skill 全部 `结构完整: True | 脚本可运行: True`；
- 动态改版式验证 5/5 通过；
- 网页版验证 5/5 通过。

三阶段全部 OK，汇总退出码 0。
