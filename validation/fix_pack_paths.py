# -*- coding: utf-8 -*-
"""让打包脚本 README/注释里的路径也跟随 DSH_HOME，而不是写死 %USERPROFILE%\\.dsh。"""
import pathlib
import sys

sys.stdout.reconfigure(encoding='utf-8')

f = pathlib.Path(r'D:\0.computer\1.Python\ppt-helper\validation\build_skills_pack.py')
text = f.read_text(encoding='utf-8')
orig = text

pairs = [
    (r'%USERPROFILE%\.dsh', '%DSH_HOME%'),
    (r'$env:USERPROFILE\.dsh', '$env:DSH_HOME'),
    (r'$env:USERPROFILE ' + "'" + r'.dsh', '$env:DSH_HOME ' + "'" + r'.dsh'),
]
n = 0
for a, b in pairs:
    n += text.count(a)
    text = text.replace(a, b)

# README 里补一句 DSH_HOME 说明（若还没有）
anchor = '装完**新开会话**生效（技能目录会刷新）。'
note = ('> **路径记号**：`%DSH_HOME%` 默认是 `%USERPROFILE%\\.dsh`；若目标环境自定义了 `DSH_HOME`（如 `D:\\dsh-clean`），'
        '`Install.ps1` 会自动装到 `$env:DSH_HOME\\skills`，文档里的 `%DSH_HOME%` 也按此理解。\n\n')
if '路径记号' not in text:
    text = text.replace(anchor, anchor + '\n\n' + note.rstrip(), 1)

if text != orig:
    f.write_text(text, encoding='utf-8', newline='\n')
print(f'替换 {n} 处；已补 DSH_HOME 说明')
