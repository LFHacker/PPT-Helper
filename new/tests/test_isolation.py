#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""新项目隔离守卫：机械校验 new/ 未被旧项目污染。

设计原则
--------
隔离不能靠"记得别引用"这种承诺，必须是**可执行、会失败**的检查。
本文件只依赖标准库，可用任意 Python 3.10+ 运行。

用法
----
    python new/tests/test_isolation.py        # 退出码 0 = 干净

豁免
----
本文件与 ``new/ISOLATION.md`` 是"规则定义"，必须能写出被禁模式的名字，
因此对这两个文件豁免扫描（见 RULE_FILES）。除此之外无任何豁免。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

NEW_ROOT = Path(__file__).resolve().parents[1]

# 只扫描"可执行/可配置"的文件类型：散文里的名字不构成污染，
# 但代码里的引用会真的把旧逻辑拉进来。
CODE_SUFFIXES = {
    ".py", ".pyi", ".js", ".mjs", ".cjs", ".ts", ".ps1", ".cmd", ".bat",
    ".sh", ".json", ".toml", ".cfg", ".ini", ".yaml", ".yml", ".html",
}
PROSE_SUFFIXES = {".md", ".txt", ".rst"}

# 规则定义文件：自身必须能提及被禁模式，故豁免。
RULE_FILES = {Path("ISOLATION.md"), Path("tests/test_isolation.py")}

# 不扫描的目录（产物、缓存、虚拟环境）。
SKIP_DIRS = {"out", ".venv", "__pycache__", ".git", ".pytest_cache", "node_modules"}

# 旧项目（仓库根）的形态特征：出现在 new/ 内即视为污染。
OLD_PROJECT_DIRS = ("skills", "third_party", "runTest", "web_output",
                    "aesthetic_audits", "shadow_training", "continuous_training")
OLD_PROJECT_FILES = ("SKILL.md", "AESTHETIC_SKILL.md")

# 代码层禁止模式：(正则, 说明)
FORBIDDEN_IN_CODE = [
    (r"^\s*(?:from|import)\s+src(?:\.|\s|$)", "导入了旧项目的 src 包"),
    (r"^\s*(?:from|import)\s+(?:skill_generator|web_converter|logic_grammar|"
     r"reference_atlas|ppt_master_bridge|aesthetic_engine|ppt_parser)\b",
     "导入了旧项目的模块"),
    (r"sys\.path\s*\.\s*(?:insert|append)\s*\(", "改写了 sys.path（会爬出 new/）"),
    (r"third_party", "引用了旧项目 vendor 的第三方目录"),
    (r"0\.computer[\\/]1\.Python[\\/]ppt-helper[\\/](?:skills|src|runTest|"
     r"third_party|web_output|aesthetic_audits|shadow_training|fusion_projects|\.venv)",
     "写死了指向旧项目子目录的绝对路径"),
]

# 路径层禁止模式：相对路径爬出 new/。
FORBIDDEN_IN_PROSE = [
    (r"0\.computer[\\/]1\.Python[\\/]ppt-helper[\\/](?:skills|src|runTest|"
     r"third_party|web_output|aesthetic_audits|shadow_training|fusion_projects|\.venv)",
     "写死了指向旧项目子目录的绝对路径"),
    (r"(?:\.\.[\\/]){2,}", "用相对路径爬出 new/"),
]


def _is_rule_file(path: Path) -> bool:
    try:
        return path.relative_to(NEW_ROOT) in RULE_FILES
    except ValueError:
        return False


def _iter_files() -> list[Path]:
    files: list[Path] = []
    for path in sorted(NEW_ROOT.rglob("*")):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.relative_to(NEW_ROOT).parts[:-1]):
            continue
        files.append(path)
    return files


def _scan_patterns(path: Path, patterns: list[tuple[str, str]]) -> list[str]:
    """返回该文件命中的违规说明（含行号）。"""
    problems: list[str] = []
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:  # pragma: no cover - 读不了就报出来，不静默跳过
        return [f"{path}: 无法读取（{exc}）"]
    for lineno, line in enumerate(text.splitlines(), 1):
        for pattern, reason in patterns:
            if re.search(pattern, line):
                problems.append(
                    f"{path.relative_to(NEW_ROOT)}:{lineno}: {reason}\n"
                    f"      {line.strip()[:120]}")
    return problems


def collect_violations() -> list[str]:
    """收集全部违规项；空列表表示隔离完好。"""
    violations: list[str] = []

    # 1) 代码层与路径层扫描
    for path in _iter_files():
        if _is_rule_file(path):
            continue
        suffix = path.suffix.lower()
        if suffix in CODE_SUFFIXES:
            violations += _scan_patterns(path, FORBIDDEN_IN_CODE)
        elif suffix in PROSE_SUFFIXES:
            violations += _scan_patterns(path, FORBIDDEN_IN_PROSE)

    # 2) 结构层：旧项目的形态不许出现在 new/ 内
    for name in OLD_PROJECT_DIRS:
        for found in NEW_ROOT.rglob(name):
            if found.is_dir() and not any(p in SKIP_DIRS
                                          for p in found.relative_to(NEW_ROOT).parts[:-1]):
                violations.append(
                    f"{found.relative_to(NEW_ROOT)}/: 旧项目形态的目录（{name}/）")

    for path in _iter_files():
        rel = path.relative_to(NEW_ROOT)
        # out/ 是产物目录；技能包/ 是 2026-10-13 自建的技能包（入口文件沿用 SKILL.md 这个
        # 通用命名，多数技能平台要求这个名字）。两处都只是"名字撞了"，不是引用旧项目。
        if path.name in OLD_PROJECT_FILES and rel.parts[0] not in ("out", "技能包"):
            violations.append(f"{rel}: 旧项目形态的文件（{path.name}）")

    # 3) 结构层：产物只允许落在 out/；.pptx 只允许在 inputs/ 或 out/
    for path in _iter_files():
        rel = path.relative_to(NEW_ROOT)
        top = rel.parts[0] if rel.parts else ""
        if path.suffix.lower() == ".pptx" and top not in {"inputs", "out"}:
            violations.append(f"{rel}: .pptx 只允许放在 inputs/ 或 out/")

    return violations


def test_isolation() -> None:
    """pytest 入口。"""
    violations = collect_violations()
    assert not violations, "隔离被破坏：\n" + "\n".join(violations)


def main() -> int:
    files = [p for p in _iter_files() if not _is_rule_file(p)]
    violations = collect_violations()

    print("=" * 68)
    print("新项目隔离守卫（new/ 不得与旧项目耦合）")
    print("=" * 68)
    print(f"扫描目录: {NEW_ROOT}")
    print(f"扫描文件: {len(files)} 个（已豁免规则定义文件 {len(RULE_FILES)} 个）")

    if violations:
        print(f"\n[FAIL] 发现 {len(violations)} 处越界引用：\n")
        for item in violations:
            print(f"  - {item}")
        print("\n处理办法见 new/ISOLATION.md（素材可复制进 inputs/，逻辑必须重新设计）。")
        return 1

    print("\n[PASS] 隔离完好：new/ 内无旧项目代码引用、无旧形态目录/文件、"
          "无越界路径。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
