#!/usr/bin/env python3
"""flowcheck 自检：需求关 / 材料关。

要守住的三件事：
  · 必填项没填 → 卡住（不能靠"我记得问过"）
  · 有阻塞问题没问或没答 → 卡住（这就是"不许猜"）
  · 假设没经用户批准 → 卡住（不许把默认值当事实）

用法：python new/tests/test_flowcheck.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL = HERE.parent / "flowcheck" / "flowcheck.py"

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


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(TOOL), *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def write_spec(root: Path, **overrides) -> None:
    spec = json.loads((root / "02-需求规格.json").read_text(encoding="utf-8"))
    spec.update(overrides)
    (root / "02-需求规格.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    print("=" * 70)
    print("1. init 建骨架")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "proj"
        r = run("init", str(root), "--name", "测试项目")
        check("init 成功", r.returncode == 0, r.stdout + r.stderr)
        for name in ("01-输入盘点.md", "02-需求规格.json", "03-需求确认单.md", "04-材料清单.json"):
            check(f"生成 {name}", (root / name).is_file())
        check("生成 images 目录", (root / "images").is_dir())
        spec = json.loads((root / "02-需求规格.json").read_text(encoding="utf-8"))
        check("规格里带项目名", spec["project"] == "测试项目")
        r = run("init", str(root))
        check("重复 init 默认拒绝", r.returncode == 2, r.stdout)

    print()
    print("=" * 70)
    print("2. 需求关：必填项 / 待确认问题 / 假设")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "proj"
        run("init", str(root))

        r = run("check", str(root), "--stage", "requirement")
        check("空规格 → 卡住", r.returncode == 2, r.stdout)
        check("报出缺 topic", "topic" in r.stdout, r.stdout)
        check("报出缺时控与页数", "duration_min" in r.stdout, r.stdout)

        write_spec(root, context={
            "topic": "从严治党宣讲", "subject": "思政", "audience": "中小学教师",
            "occasion": "宣讲", "duration_min": 45, "pages_target": 27, "deck_type": "宣讲",
            "language": "zh-CN",
        })
        r = run("check", str(root), "--stage", "requirement")
        check("填齐上下文后可过（无问题无假设）", r.returncode == 0, r.stdout + r.stderr)

        write_spec(root, open_questions=[{"id": "Q1", "question": "要不要四页签导航", "blocking": True,
                                          "asked": False, "answer": ""}])
        r = run("check", str(root), "--stage", "requirement")
        check("有阻塞问题但没问 → 卡住", r.returncode == 2, r.stdout)
        check("说明是没问用户", "还没问用户" in r.stdout, r.stdout)

        write_spec(root, open_questions=[{"id": "Q1", "question": "要不要四页签导航", "blocking": True,
                                          "asked": True, "answer": ""}])
        r = run("check", str(root), "--stage", "requirement")
        check("问了但没答案 → 卡住", r.returncode == 2, r.stdout)
        check("说明是没答案", "没答案" in r.stdout, r.stdout)

        write_spec(root, open_questions=[{"id": "Q1", "question": "要不要四页签导航", "blocking": True,
                                          "asked": True, "answer": "保留"}])
        r = run("check", str(root), "--stage", "requirement")
        check("问了且有答案 → 通过", r.returncode == 0, r.stdout + r.stderr)

        write_spec(root, open_questions=[{"id": "Q2", "question": "次要问题", "blocking": False,
                                          "asked": False, "answer": ""}])
        r = run("check", str(root), "--stage", "requirement")
        check("非阻塞问题不挡流程", r.returncode == 0, r.stdout)

        write_spec(root, open_questions=[], assumptions=[
            {"id": "A1", "text": "按默认暖色", "basis": "技能包默认", "confirmed": False}])
        r = run("check", str(root), "--stage", "requirement")
        check("假设未获批 → 卡住", r.returncode == 2, r.stdout)
        check("提示不许把假设当事实", "假设未经用户批准" in r.stdout, r.stdout)

        write_spec(root, assumptions=[
            {"id": "A1", "text": "按默认暖色", "basis": "技能包默认", "confirmed": True}])
        r = run("check", str(root), "--stage", "requirement")
        check("假设获批 → 通过", r.returncode == 0, r.stdout)

        write_spec(root, requirements=[{"id": "R1", "text": "必须含四个落实", "source": "用户原话",
                                        "confirmed": False}])
        r = run("check", str(root), "--stage", "requirement")
        check("需求未确认 → 卡住", r.returncode == 2, r.stdout)

        write_spec(root, requirements=[{"id": "R1", "text": "必须含四个落实", "source": "用户原话",
                                        "confirmed": True}])
        r = run("check", str(root), "--stage", "requirement")
        check("需求已确认 → 通过", r.returncode == 0, r.stdout)

    print()
    print("=" * 70)
    print("3. 材料关：清单 / 图片")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "proj"
        run("init", str(root))
        write_spec(root, context={"topic": "t", "audience": "a", "occasion": "o", "duration_min": 30,
                                  "pages_target": 15}, requirements=[], assumptions=[], open_questions=[])

        (root / "04-材料清单.json").write_text(json.dumps({"items": [
            {"kind": "text", "source": "原文", "purpose": "第一部分"}
        ]}, ensure_ascii=False), encoding="utf-8")
        r = run("check", str(root), "--stage", "materials")
        check("材料齐全（不含图）→ 通过", r.returncode == 0, r.stdout + r.stderr)

        (root / "04-材料清单.json").write_text(json.dumps({"items": [
            {"kind": "text", "source": "", "purpose": "第一部分"}
        ]}, ensure_ascii=False), encoding="utf-8")
        r = run("check", str(root), "--stage", "materials")
        check("材料缺来源 → 卡住", r.returncode == 2, r.stdout)

        write_spec(root, needs_images=True)
        (root / "04-材料清单.json").write_text(json.dumps({"items": [
            {"kind": "text", "source": "原文", "purpose": "第一部分"}
        ]}, ensure_ascii=False), encoding="utf-8")
        r = run("check", str(root), "--stage", "materials")
        check("声明要配图但没清单 → 卡住", r.returncode == 2, r.stdout)

        (root / "images" / "a.jpg").write_bytes(b"x" * 10)
        (root / "images" / "image_sources.json").write_text(json.dumps({"items": [
            {"filename": "a.jpg", "slide": "01", "license_name": "x", "license_tier": "manual"}
        ]}), encoding="utf-8")
        r = run("check", str(root), "--stage", "materials")
        check("配图与清单都就位 → 通过", r.returncode == 0, r.stdout + r.stderr)

        (root / "images" / "image_sources.json").write_text(json.dumps({"items": [
            {"filename": "b.jpg", "slide": "01", "license_name": "x", "license_tier": "manual"}
        ]}), encoding="utf-8")
        r = run("check", str(root), "--stage", "materials")
        check("清单指向不存在的图 → 卡住", r.returncode == 2, r.stdout)
        check("报出缺失文件名", "b.jpg" in r.stdout, r.stdout)

    print()
    print("=" * 70)
    print("4. status 汇总")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "proj"
        run("init", str(root))
        r = run("status", str(root))
        check("status 成功", r.returncode == 0, r.stdout + r.stderr)
        check("status 显示需求关阻塞", "阻塞" in r.stdout, r.stdout)

    print()
    print("=" * 70)
    print(f"通过 {PASSED} / {PASSED + FAILED}，失败 {FAILED}")
    print("=" * 70)
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
