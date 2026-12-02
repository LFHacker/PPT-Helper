# -*- coding: utf-8 -*-
"""把 skill 文档里写死的 %USERPROFILE%\\.dsh 换成 %DSH_HOME%（自定义 DSH_HOME 时才不会指错地方）。"""
import pathlib
import sys

sys.stdout.reconfigure(encoding='utf-8')

files = [
    pathlib.Path(r'D:\0.computer\1.Python\ppt-helper\docs\skills\ppt-pipeline.SKILL.md'),
    pathlib.Path(r'D:\0.computer\1.Python\ppt-helper\docs\skills\ppt-image-sourcing.SKILL.md'),
]

REPL = [
    ('%USERPROFILE%\\.dsh', '%DSH_HOME%'),
    ('$env:USERPROFILE\\.dsh', '$env:DSH_HOME'),
]

for f in files:
    text = f.read_text(encoding='utf-8')
    before = text
    n = 0
    for a, b in REPL:
        n += text.count(a)
        text = text.replace(a, b)
    if text != before:
        f.write_text(text, encoding='utf-8', newline='\n')
    print(f'{f.name}: 替换 {n} 处')

# 在 PPT 流程的依赖表后面补一段解释（只加一次）
p = files[0]
text = p.read_text(encoding='utf-8')
anchor = '**技能包取哪份（优先级规则，别纠结）**'
note = ('> **路径记号**：`%DSH_HOME%` 默认是 `%USERPROFILE%\\.dsh`，但用户可能自定义（例：本机测试环境用 `D:\\dsh-clean`）。\n'
        '> 一律以环境变量 `$env:DSH_HOME` 为准，**不要硬写 `%USERPROFILE%\\.dsh`**；本 skill 自身所在目录 = `$env:DSH_HOME\\skills\\ppt-pipeline`。\n'
        '> 判断当前环境实际用哪个 skills 目录，最可靠的办法是 `Test-Path` 两边各试一次，或直接看本会话工具清单里的 skill 是否出现。\n\n')
if '**路径记号**' not in text and anchor in text:
    text = text.replace(anchor, note + anchor, 1)
    p.write_text(text, encoding='utf-8', newline='\n')
    print('已插入「路径记号」说明')

print('\n剩余 USERPROFILE 引用：')
for f in files:
    for i, line in enumerate(f.read_text(encoding='utf-8').splitlines(), 1):
        if 'USERPROFILE' in line:
            print(f'  {f.name}:{i}  {line.strip()[:110]}')
