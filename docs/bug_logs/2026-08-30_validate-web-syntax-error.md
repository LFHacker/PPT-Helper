# Bug: validate_web.py 生成脚本正则跨行导致语法错误

**日期**: 2026-08-30
**版本**: v0.1.0（网页为桥 · 程序转 PPT 新方案）
**优先级**: 高

## 现象

运行 `runTest/skill_generator_runTest.py` 网页版 Skill 验证环节时，调用
`scripts/validate_web.py` 对安全模板自检，脚本报 `SyntaxError` 直接崩溃，
导致网页版验证全部 FAIL。

首次报错：
```
line 58
    if re.search(r"animate|fade|fly|zoom|bounce|appear|disappear|wipe|split|
                 ^
SyntaxError: unterminated string literal
```

修复第一处后又暴露第二处：
```
line 126
    if tm and re.search(r"translate|scale|skew|matrix", tm.group(1), re.I)
                                                                          ^
SyntaxError: expected ':'
```

## 根因

`src/skill_generator/scripts.py` 的 `build_validate_web_script()` 采用
「lines 列表逐行拼装源码文本」的方式生成 `validate_web.py`。其中两处
多行 Python 语句被拆成了列表中的两个独立元素（每条单独一行字符串），
`"\n".join(lines)` 拼接后，生成的脚本中这些语句就变成了「一行写完首行、
下一行续写」的非法多行写法：

1. `_cls_ok()` 中用于探测「疑似动画 class」的 `re.search` 调用，正则
   被拆成两行字符串，第二行失去了行首续行上下文，首行以未闭合的
   `split|` 结尾 → `unterminated string literal`。
2. `_check_style()` 中 `if tm and re.search(...) and not re.search(...) :`
   的 `if` 条件跨行，`and` 续行放在独立行，Python 解析器在首行末尾
   期望 `:` → `expected ':'`。

## 修复

修改 `src/skill_generator/scripts.py`：

1. 将 `_cls_ok()` 的正则改为单行完整字符串：
   `r"animate|fade|fly|zoom|bounce|appear|disappear|wipe|split|wheel|checker|random|letter|paragraph|slide|transition"`
   （去掉跨行的两个 `r"..."` 拼接）。
2. 将 `_check_style()` 的 `if` 条件合并为单行：
   `if tm and re.search(r"translate|scale|skew|matrix", tm.group(1), re.I) and not re.search(r"^\s*rotate", tm.group(1), re.I):`

核心原则：**生成脚本的每一行字符串必须保证是一条完整、独立的 Python
逻辑行**，不得把一条语句拆成列表中的多行。

## 验证

重新运行 `python runTest/skill_generator_runTest.py`，网页版 Skill 验证
全部通过：

```
[OK ] 张超-成就出彩人生，用工匠精神打磨青春 网页版：结构完整 + validate_web.py 自检通过 | 原稿写入: True | 动画白名单: True
[OK ] 扶悦佳 公正司法pptx 网页版：结构完整 + validate_web.py 自检通过 | 原稿写入: True | 动画白名单: True
...（5 份模板全部通过）
网页版验证 5 份全部通过。
```

同时直接运行生成的 `validate_web.py` 对安全模板自检，退出码为 0，
`[PASS] 网页满足 dom-to-pptx 转换约束`。
