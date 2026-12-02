# Bug: python-pptx 1.0.2 渐变角度参数不兼容（FillFormat.gradient(angle=) TypeError）

**日期**: 2026-09-01
**版本**: v0.0.1F
**优先级**: 高

## 现象
运行 `runTest/ppt_refine_runTest.py` 自省精炼闭环，第 1 轮生成 PPTX 时崩溃：

```
File "src/pptx_builder/builder.py", line 152, in _apply_gradient
    fill.gradient(angle=angle)
TypeError: FillFormat.gradient() got an unexpected keyword argument 'angle'
```

## 根因
本机安装的 python-pptx 为 **1.0.2**。该版本 `FillFormat.gradient()` **不接受 `angle` 关键字参数**（角度参数是更高版本才引入的），而 builder.py 的 `_apply_gradient` 在 PoC 阶段按「新版 API」写法直接传了 `angle`。渐变角度在 OOXML 中实际由 `a:gradFill` 内的 `<a:lin ang="…"/>` 属性控制（单位 1/60000 度），python-pptx 1.0.2 的 gradient() 只会生成默认角度，不会暴露 angle 参数。

## 修复
修改 `src/pptx_builder/builder.py` 的 `_apply_gradient`：
1. 改为 `fill.gradient()`（不带参数）先创建 gradFill；
2. 通过 `fill._xPr`（spPr 父节点）找到 `a:gradFill`，在其内部查找/创建 `<a:lin>` 节点，手动写入 `ang` 与 `scaled` 属性；
3. 角度换算沿用 `ANGLE_SCALE = 60000`（1/60000 度单位）。

这样既兼容 python-pptx 1.0.2，又能确定性控制渐变方向。

## 验证
重新运行 `python runTest/ppt_refine_runTest.py`：
- 闭环第 1 轮正常生成 PPTX 并导出预览，无 TypeError；
- 查看 `web_output/ppt_refine_output/round1/preview/page_001.png`，封面通底渐变线为「深红→浅橙」从左至右渐变，角度方向正确；
- 三栏卡片渐变（90° 纵向红/蓝/绿）在 WPS 渲染中均正确呈现，`effect_pptx` 对照结论一致。
