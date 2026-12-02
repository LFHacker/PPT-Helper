# -*- coding: utf-8 -*-
"""守门测试：技能包脚本里不许写死「别人电脑上不成立」的路径。

允许（所有 Windows 都有，或用环境变量取）：
    WINDIR/Fonts、ProgramData、LOCALAPPDATA、USERPROFILE、sys.executable、__file__

禁止：
    写死具体用户名的路径（如 C:/Users/<某人>/...）；
    写死盘符路径（如 D:/work/...）；
    python.exe 的绝对路径。

2026-11-29 由换机事故触发：包装到别人电脑上，Install.ps1 在 DSH_HOME 未设置时
把目标目录解析成相对路径，直接装进了当前目录。
"""
import io
import re
import sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

ROOT = Path(r"D:\0.computer\1.Python\ppt-helper")
SCAN = [
    ROOT / "docs/skills/ppt-pipeline.assets",
    ROOT / "docs/skills/ppt-image-sourcing.assets",
]
SKIP_PARTS = ("skill-package/methods/origin", "skill-package/示范库", "references")

# 该行若包含这些「合法来源」，就不算写死
ALLOW = re.compile(
    r"(C:[\\/]Windows|C:[\\/]ProgramData|WINDIR|ProgramData|LOCALAPPDATA|"
    r"USERPROFILE|USERNAME|HOMEDRIVE|sys\.executable|__file__|"
    r"os\.environ|Path\.home|D:[\\/]fonts|D:[\\/]somewhere)"
)
BAD_USER = re.compile(r"C:[\\/]Users[\\/][A-Za-z][A-Za-z0-9_.\-]{2,}")
BAD_DRIVE = re.compile(r"(?<![A-Za-z0-9_.])[A-Za-z]:[\\/]")
BAD_PYEXE = re.compile(r"[A-Za-z]:[\\/][^\n\"']*python[0-9]*\.exe", re.I)


def code_lines(text: str):
    """跳过注释与文档字符串，只留代码行（带行号）。"""
    in_doc = False
    for i, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        for q in ('"""', "'''"):
            if s.count(q) == 1:
                in_doc = not in_doc
                break
        if in_doc or s.startswith("#") or s.startswith("//"):
            continue
        yield i, line


problems = []
scanned = 0
for base in SCAN:
    if not base.is_dir():
        continue
    for f in sorted(base.rglob("*")):
        if not f.is_file() or f.suffix.lower() not in (".py", ".ps1", ".cmd", ".bat"):
            continue
        rel = f.as_posix()
        if any(p in rel for p in SKIP_PARTS):
            continue
        scanned += 1
        for ln, line in code_lines(f.read_text(encoding="utf-8", errors="replace")):
            if ALLOW.search(line):
                continue
            if BAD_USER.search(line):
                problems.append((f.name, ln, "写死用户名", line.strip()[:110]))
            elif BAD_PYEXE.search(line):
                problems.append((f.name, ln, "写死 python.exe", line.strip()[:110]))
            elif BAD_DRIVE.search(line):
                problems.append((f.name, ln, "写死盘符路径", line.strip()[:110]))

print(f"扫描 {scanned} 个脚本（.py/.ps1/.cmd）")
if problems:
    print("\nFAIL：下列位置写死了别人电脑上不一定存在的路径")
    for name, ln, why, txt in problems:
        print(f"  - {name}:{ln} [{why}] {txt}")
    raise SystemExit(1)
print("\nPASS：没有写死的用户名 / 盘符 / python.exe 路径")
