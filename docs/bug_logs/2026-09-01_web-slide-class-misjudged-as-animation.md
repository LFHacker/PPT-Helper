# Bug: 网页版 PPT 自检将 .slide 容器 class 误判为动画 class

**日期**: 2026-09-01
**版本**: v0.1.0（网页为桥 · 程序转 PPT 新方案）
**优先级**: 中

## 现象

对 `web_output/贯彻新发展理念_web` 网页版 PPT 运行自检（浏览器端 `validator.py`
扫描 / Skill 内 `scripts/validate_web.py`）时，每一个 `.slide` 容器 div 都触发
`warn` 级「疑似非白名单动画 class」告警，共产生 17 条与动画无关的噪音警告，
干扰了对真正非法动画 class 的甄别。

## 根因

自检脚本用正则 `animate|fade|fly|zoom|...|slide|transition` 探测「疑似动画 class」，
而 `.slide` 恰好包含子串 `slide`，且它是**页面容器约定**（dom-to-pptx 以 `.slide`
作为「一页幻灯片」的切分单位），并非动画 class，因此被正则误命中。

影响点有两处：
1. 浏览器端 `src/web_converter/validator.py` 的动画 class 检查逻辑；
2. Skill 生成脚本 `src/skill_generator/scripts.py` 内 `build_validate_web_script()`
   生成的 `scripts/validate_web.py` 中 `_cls_ok()` 函数。

## 修复

两处均增加对 `slide` class 的显式放行判断：

1. `src/web_converter/validator.py`：在动画 class 白名单检查前增加
   `if (cls === 'slide') continue;`，直接跳过。
2. `src/skill_generator/scripts.py` 的 `_cls_ok()`：增加
   `if c == "slide": return True`，并同步更新 `validate_web.py` 模板源码。

核心原则：**页面容器约定 class（.slide）不属于动画 class，应在动画探测逻辑中
先行排除**，否则会产生系统性误报。

## 验证

重新运行浏览器端扫描与 `validate_web.py` 自检，`.slide` 容器不再产生任何
动画相关告警；真正的非法动画 class（若有）仍能被准确报告。转换结果页数正确
（19 页），与 `.slide` 数量一致。
