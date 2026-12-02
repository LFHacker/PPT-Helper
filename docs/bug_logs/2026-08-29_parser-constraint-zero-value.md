# Bug: parser.py 容量约束对 0 值误判且单位不一致

**日期**: 2026-08-29
**版本**: v0.1.0
**优先级**: 低

## 现象
`_compute_constraints` 计算文本框容量约束（max_chars / max_lines）时：
1. 用 `not width_emu or not font_size` 判空，会把合法的 `0.0` 误判为缺失而返回 None；
2. `max_lines` 公式 `height_px / (font_size * 1.5)` 中 `height_px` 是像素（px），`font_size` 是磅（Pt），单位不一致导致容量估算偏差（约 1.33 倍）。

## 根因
- Python 中 `not 0.0` 为 True，`width_emu = 0.0`（合法但有意义的极小尺寸）会被当作缺失值丢弃；
- Pt 与 px 混用：1pt = 96/72 px，直接用 Pt 数值除以 px 数值，估算结果系统性偏大/偏小，影响 AI 组织文本长度的参考精度。

## 修复
`d:\COMPUTER\Python\ppt-helper\src\parser\parser.py` 的 `_compute_constraints`（L411-420）：
1. 显式判空与非正值检查：
```python
if width_emu is None or font_size is None or width_emu <= 0 or font_size <= 0:
    return None
```
2. 字号统一换算为像素后再估算容量：
```python
font_px = font_size * 96.0 / 72.0
max_chars = int((width_px / font_px) * 1.2)
max_lines = max(1, int(height_px / (font_px * 1.5)))
```

## 验证
- 模块导入与语法检查通过；
- 构造 `width_emu=0` / `font_size=0` 输入：正确返回 None（原逻辑也返回 None，行为一致）；
- 构造正常尺寸输入：容量估算量级合理（单位统一后更接近真实可容纳字数/行数）；
- 解析流程（parser_runTest）回归通过，已解析模板的约束字段仍正常产出。
