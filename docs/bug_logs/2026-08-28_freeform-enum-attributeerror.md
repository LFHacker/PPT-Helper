# Bug: python-pptx 形状枚举名误写导致自选图形(FREEFORM)全部丢弃

**日期**: 2026-08-28
**版本**: v0.0.1F
**优先级**: 高

## 现象
运行 `runTest/parser_runTest.py` 解析 PPT 模板时，日志持续输出大量警告：
`解析第 X 页元素失败：矩形 8（FREE_FORM）`、`解析第 X 页元素失败：文本框 12（FREE_FORM）` 等，
同一模板解析出的元素数量明显偏少（如《钟佳怡 202430501251》仅解析出 92 个元素），
大量矩形、文本框、箭头等自选图形从蓝图中丢失，将导致后续 PPT 复刻严重缺元素。

## 根因
`src/parser/parser.py` 的 `_classify_shape()` 中判断自由曲线形状时使用了：
```python
if st == MSO_SHAPE_TYPE.FREE_FORM:
```
python-pptx 1.0.2 的 `MSO_SHAPE_TYPE` 枚举成员名实际为 `FREEFORM`（不带下划线），
并不存在 `FREE_FORM` 成员。访问不存在的枚举成员会触发 `enum.__getattr__`
抛出 `AttributeError('FREE_FORM')`。

由于该判断位于形状分类逻辑的最前面，任何被 python-pptx 归类为 FREEFORM 的
自选图形（含大量文本框、矩形、箭头）都会在 `_classify_shape()` 抛出异常，
被 `parse_pptx()` 的 `try/except` 捕获后整体丢弃，仅记录一条 warning。

## 修复
修改 `src/parser/parser.py` 的 `_classify_shape()`：
- 将 `MSO_SHAPE_TYPE.FREE_FORM` 更正为 `MSO_SHAPE_TYPE.FREEFORM`（与枚举定义一致）。

## 验证
重新运行 `python runTest\parser_runTest.py`：
- 元素数量显著回升（《张超-成就出彩人生》91 → 547，《钟佳怡 202430501251》92 → 2638）；
- 不再出现 `FREE_FORM` 解析失败警告；
- 5 份有效模板全部解析成功，JSON 读回校验通过。
