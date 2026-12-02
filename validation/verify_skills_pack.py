# -*- coding: utf-8 -*-
"""验证 skills zip 包：完整性 / 解压 / 实装到临时目录 / frontmatter 一致性。"""
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

sys.stdout.reconfigure(encoding='utf-8')

ZIP = pathlib.Path(r'D:\0.computer\1.Python\ppt-helper\release\ppt-skills-pack_v1.5_20261019.zip')
tmp = pathlib.Path(tempfile.mkdtemp(prefix='packtest_'))

with zipfile.ZipFile(ZIP) as z:
    bad = z.testzip()
    print('zip integrity:', 'OK' if bad is None else f'CORRUPT at {bad}')
    z.extractall(tmp)

root = tmp / 'ppt-skills-pack'
print('extracted to:', root)

# Install.ps1 必须是 UTF-8 BOM，否则 PS5.1 会把中文按 GBK 解
raw = (root / 'Install.ps1').read_bytes()
print('Install.ps1 BOM:', 'yes' if raw.startswith(b'\xef\xbb\xbf') else 'NO -> PS5.1 会报语法错')

target = tmp / 'skills_out'
r = subprocess.run(['powershell', '-ExecutionPolicy', 'Bypass', '-File', str(root / 'Install.ps1'),
                    '-Target', str(target)],
                   capture_output=True, text=True, encoding='utf-8', errors='replace')
print('--- Install.ps1 output ---')
print(r.stdout.strip())
if r.returncode != 0:
    print('STDERR:', r.stderr[-800:])

# 校验安装结果 + frontmatter 与目录名一致
ok = True
for d in sorted((root / 'skills').iterdir()):
    dst = target / d.name
    skill = dst / 'SKILL.md'
    exists = skill.exists()
    name_ok = False
    if exists:
        txt = skill.read_text(encoding='utf-8')
        m = re.search(r'^name:\s*(\S+)', txt, flags=re.M)
        name_ok = bool(m) and m.group(1) == d.name
    extra = sorted(p.name for p in dst.rglob('*') if p.is_file()) if dst.exists() else []
    print(f'  {d.name:22s} SKILL.md={exists}  name匹配={name_ok}  文件={extra}')
    ok = ok and exists and name_ok

# 探针脚本能否真的跑起来
probe = target / 'ppt-pipeline' / 'assets' / 'make_multimodal_probe.py'
if probe.exists():
    p = subprocess.run([sys.executable, str(probe)], capture_output=True, text=True, encoding='utf-8')
    print('--- probe run ---')
    print((p.stdout or p.stderr).strip()[:300])
    ok = ok and p.returncode == 0

print('\nRESULT:', 'PASS' if ok else 'FAIL')
shutil.rmtree(tmp, ignore_errors=True)



