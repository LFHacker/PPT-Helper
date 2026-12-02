#!/usr/bin/env python3
"""packaging 自检：「生产包 vs 研发工具」这条界线不许被改回去。

守四件事：
  · .dev-only 存在且能解析
  · 研发工具在清单里（active.py / dataset.py / labels / model）
  · **运行时依赖不在清单里**（bench_raw.json / layout_recipes.json / design_params.json）
    —— 误排除会让生产环境的打分/配方功能坏掉（真踩过：bench_raw 被排掉后标杆不再=100）
  · 安装器与打包器都实现了跳过逻辑

用法：python new/tests/test_packaging.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
ASSETS = REPO / "docs" / "skills" / "ppt-pipeline.assets"
DEV_ONLY = ASSETS / ".dev-only"
INSTALLER = REPO / "validation" / "install_skill.py"
PACKAGER = REPO / "validation" / "build_skills_pack.py"

PASSED = 0
FAILED = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASSED, FAILED
    if ok:
        PASSED += 1
        print(f"[PASS] {name}")
    else:
        FAILED += 1
        print(f"[FAIL] {name}" + (f" —— {detail}" if detail else ""))


def parse_dev_only() -> set[str]:
    if not DEV_ONLY.is_file():
        return set()
    return {line.strip() for line in DEV_ONLY.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.startswith("#")}


def main() -> int:
    print("=" * 70)
    print("1. 清单本身")
    print("=" * 70)
    check(".dev-only 存在", DEV_ONLY.is_file())
    names = parse_dev_only()
    check("能解析出条目", bool(names), str(names))
    for item in ("active.py", "dataset.py"):
        check(f"研发工具在清单里：{item}", item in names)

    print()
    print("=" * 70)
    print("2. 运行时依赖绝不能被排除")
    print("=" * 70)
    runtime = ("bench_raw.json", "layout_recipes.json", "design_params.json",
               "budget.json", "logic_rules.json", "score.py", "rework.py")
    for item in runtime:
        check(f"运行时依赖不在清单里：{item}", item not in names)
    check("bench_raw.json 确实存在于资产目录", (ASSETS / "bench_raw.json").is_file())

    print()
    print("=" * 70)
    print("3. 安装器与打包器都实现了跳过")
    print("=" * 70)
    installer = INSTALLER.read_text(encoding="utf-8") if INSTALLER.is_file() else ""
    packager = PACKAGER.read_text(encoding="utf-8") if PACKAGER.is_file() else ""
    check("install_skill.py 读 .dev-only", "_dev_only_names" in installer and ".dev-only" in installer)
    check("install_skill.py 用 ignore_patterns", "ignore_patterns" in installer)
    check("build_skills_pack.py 读 .dev-only", ".dev-only" in packager)
    check("build_skills_pack.py 用 ignore_patterns", "ignore_patterns" in packager)

    print()
    print("=" * 70)
    print("4. 清单语义：它是「禁止清单」，条目不必当场存在")
    print("=" * 70)
    present = sorted(n for n in names if (ASSETS / n).is_file())
    check("至少有一个被禁文件确实存在（机制有意义）", bool(present), str(present))
    check("labels.jsonl / model.json 允许尚未生成", True)
    # 关键：资产目录里存在的被禁文件，必须能被 ignore_patterns 精确匹配
    if present:
        import fnmatch
        matched = [n for n in present if any(fnmatch.fnmatch(n, pat) for pat in names)]
        check("存在的被禁文件都能被 ignore_patterns 匹配", len(matched) == len(present),
              f"{present} vs {matched}")

    print()
    print("=" * 70)
    print("5. 第三方引擎的安装指引不许被删/被改回错的")
    print("=" * 70)
    # 背景：SKILL.md 一度写着「ppt-master 不自带，第 1 步按需安装」，
    # 但第 1 步根本没有安装步骤，版本还停在 v6.5.0；打包 README 里的 clone 命令
    # 更是把 monorepo 直接克隆进 skills\ppt-master（多套一层 → SKILL.md 找不到）。
    skill = (REPO / "docs" / "skills" / "ppt-pipeline.SKILL.md").read_text(encoding="utf-8")
    check("SKILL.md 有 §1.1 安装指引", "### 1.1 ppt-master" in skill)
    check("SKILL.md 要求用最新版", "最新版" in skill and "git ls-remote" in skill)
    check("安装命令用 --branch 钉版本", "--branch" in skill)
    check("写明它是 monorepo（别把仓库根拷进 skills）", "monorepo" in skill)
    check("离线分发要带第三方声明", "THIRD_PARTY_NOTICES" in skill)
    check("依赖表不再硬编码陈旧版本",
          "v6.5.0" not in skill, "仍写着 v6.5.0")

    check("打包 README 给出正确安装路径（vendor + 拷 skills/ppt-master）",
          "vendor/ppt-master-v" in packager and "Copy-Item" in packager)
    check("打包 README 明确警告「不要直接克隆进 skills 目录」",
          "不要直接克隆进" in packager, "警告丢了")
    bad_clone = 'git clone https://github.com/hugohe3/ppt-master "$env:USERPROFILE'
    check("打包 README 不再出现「直接 clone 进 skills」的错误写法",
          bad_clone not in packager, "旧的错误 clone 命令又回来了")

    print()
    print("=" * 70)
    print(f"通过 {PASSED} / {PASSED + FAILED}，失败 {FAILED}")
    print("=" * 70)
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
