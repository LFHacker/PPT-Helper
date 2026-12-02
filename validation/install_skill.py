# -*- coding: utf-8 -*-
"""把 docs/skills/*.SKILL.md 逐字安装为 DSH skill（可选带 assets）。

约定：
  - docs/skills/<name>.SKILL.md 的 frontmatter 必须已是 DSH 规范格式
    （name / description / metadata.version），安装时原样复制，不改内容。
  - 若存在同名资产目录 docs/skills/<name>.assets/，一并复制到目标 <dst>/assets/。
  - 目标：%USERPROFILE%\\.dsh\\skills\\<name>\\SKILL.md
用法：
  python install_skill.py                 # 安装全部
  python install_skill.py ppt-pipeline    # 只装某一个
"""
import os
import pathlib
import re
import shutil


def _dev_only_names(assets_src):
    """读 assets 下的 .dev-only：这些文件只进 git，不进生产包。"""
    note = assets_src / '.dev-only'
    if not note.is_file():
        return set()
    return {line.strip() for line in note.read_text(encoding='utf-8').splitlines()
            if line.strip() and not line.startswith('#')}
import sys

sys.stdout.reconfigure(encoding='utf-8')

SRC_DIR = pathlib.Path(r'D:\0.computer\1.Python\ppt-helper\docs\skills')
# 优先用 DSH_HOME（支持多套隔离环境），否则退回默认 ~/.dsh
_home = os.environ.get('DSH_HOME') or os.path.expanduser(r'~\.dsh')
DST_ROOT = pathlib.Path(_home) / 'skills'
print(f'目标 skills 目录: {DST_ROOT}')

want = sys.argv[1:] if len(sys.argv) > 1 else None
installed = []

for src in sorted(SRC_DIR.glob('*.SKILL.md')):
    text = src.read_text(encoding='utf-8')
    m = re.match(r'^---\r?\n(.*?)\r?\n---\r?\n', text, flags=re.S)
    if not m:
        print(f'SKIP {src.name}: 没有 frontmatter')
        continue
    nm = re.search(r'^name:\s*(\S+)', m.group(1), flags=re.M)
    if not nm:
        print(f'SKIP {src.name}: frontmatter 缺 name')
        continue
    name = nm.group(1).strip()
    if want and name not in want:
        continue

    dst_dir = DST_ROOT / name
    dst_dir.mkdir(parents=True, exist_ok=True)
    dst = dst_dir / 'SKILL.md'
    shutil.copyfile(src, dst)

    assets_src = SRC_DIR / f'{name}.assets'
    n_assets = 0
    if assets_src.is_dir():
        assets_dst = dst_dir / 'assets'
        if assets_dst.exists():
            shutil.rmtree(assets_dst)
        dev_only = _dev_only_names(assets_src)
        shutil.copytree(assets_src, assets_dst,
                        ignore=shutil.ignore_patterns(*dev_only) if dev_only else None)
        if dev_only:
            print(f'     跳过研发专用：{", ".join(sorted(dev_only))}')
        n_assets = sum(1 for _ in assets_dst.rglob('*') if _.is_file())

    print(f'OK   {name:22s} {len(text):>6d} bytes {len(text.splitlines()):>4d} lines'
          f'  assets={n_assets}  -> {dst}')
    installed.append(name)

print(f'\ninstalled {len(installed)}: {", ".join(installed) if installed else "(none)"}')
