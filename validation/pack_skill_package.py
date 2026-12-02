# -*- coding: utf-8 -*-
"""把用户的 PPT 技能包（除 模板/原件 外的全部内容）复制进 skills 资产目录。

包含：规范文本(md) + 类型文件 + 总览图 + 分页图
排除：模板/**/原件/（成品 pptx/pdf，约 450 MB，不适合随包分发）
"""
import os
import pathlib
import shutil
import sys

sys.stdout.reconfigure(encoding='utf-8')

SRC = pathlib.Path(r'C:\Users\Administrator\Desktop\cache\交付包\2-有模板（原件）技能包\PPT技能包-带模板')
DST = pathlib.Path(r'D:\0.computer\1.Python\ppt-helper\docs\skills\ppt-pipeline.assets\skill-package\PPT技能包-带模板')

if not SRC.is_dir():
    raise SystemExit(f'源目录不存在: {SRC}')

if DST.exists():
    shutil.rmtree(DST)

copied, skipped, total = 0, 0, 0
for root, dirs, files in os.walk(SRC):
    rel = pathlib.Path(root).relative_to(SRC)
    # 跳过 原件 目录（内含成品 pptx/pdf）
    dirs[:] = [d for d in dirs if d != '原件']
    for name in files:
        src = pathlib.Path(root) / name
        if '原件' in src.relative_to(SRC).parts:
            skipped += 1
            continue
        dst = DST / rel / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        copied += 1
        total += src.stat().st_size

# 保留被排除目录的占位说明，避免"以为漏了"
note = DST / '模板' / '_原件未随包分发.md'
note.parent.mkdir(parents=True, exist_ok=True)
note.write_text(
    '# 说明：原件未随技能包分发\n\n'
    '各类型 `模板/原件/` 下的成品 PPTX/PDF（合计约 450 MB）没有打进 skills 包，因为体积过大。\n\n'
    '需要时从本机原始位置取：\n\n'
    '```\n'
    'C:\\Users\\Administrator\\Desktop\\cache\\交付包\\2-有模板（原件）技能包\\PPT技能包-带模板\\\n'
    '  ├─ 讲课比赛型\\模板\\原件\\  （A/B/C1/C2 四份成品）\n'
    '  ├─ 答辩型\\模板\\原件\\      （C7/C8 两份成品）\n'
    '  ├─ 讲课型（纯授课）\\模板\\原件\\ （C5 一份成品）\n'
    '  └─ 课堂作业·汇报型\\模板\\原件\\ （C3/C4 两份成品）\n'
    '```\n\n'
    '分页预览图（`模板/<样例名>/page-*.jpg`）与总览图都已随包附上，足够判断版式。\n',
    encoding='utf-8', newline='\n')

print(f'复制 {copied} 个文件，跳过（原件）{skipped} 个')
print(f'总大小 {round(total/1024/1024, 1)} MB -> {DST}')

# 校验：不得有任何 pptx/pdf 混入
bad = [p for p in DST.rglob('*') if p.suffix.lower() in ('.pptx', '.pdf')]
print('混入的 pptx/pdf:', bad if bad else '无')

print('\n顶层结构:')
for p in sorted(DST.iterdir()):
    kind = 'DIR ' if p.is_dir() else 'FILE'
    n = sum(1 for _ in p.rglob('*') if _.is_file()) if p.is_dir() else 1
    print(f'  {kind} {p.name:32s} {n:>4} 个文件')
