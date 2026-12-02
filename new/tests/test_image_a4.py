#!/usr/bin/env python3
"""A4 配图底线自检：封面/章节页/结尾页不许「悄悄不放图」。

背景（真踩过）：一本 20 页的稿子，`image_plan.json` 只声明了 3 页要图，
封面 + 4 个章节页全是纯文字，而 `imagefind.py check` 照样 exit 0 ——
因为**"该有图"是 agent 自己填的，少声明就等于没有要求**。

这条测试钉死两头：
  · 工具端 `imagefind.py plan --blueprint` 按 role 自动置位，豁免必须写理由；
  · 门禁端 `flowcheck.py --stage materials` 发现「封面/章节页无图且无理由」就 error。

用法：python new/tests/test_image_a4.py
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
IMAGEFIND = REPO / "new" / "imagefind" / "imagefind.py"
ASSETS = REPO / "docs" / "skills" / "ppt-pipeline.assets"
FLOWCHECK = ASSETS / "flowcheck.py"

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


def load(path: Path, alias: str):
    spec = importlib.util.spec_from_file_location(alias, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[alias] = module
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def run(tool: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(tool), *args], capture_output=True,
                          text=True, encoding="utf-8", errors="replace")


def make_project(root: Path, roles: dict[str, str], *, plan_cmd: list[str] | None = None,
                 needs_images: bool = False) -> None:
    """造一个最小工程：材料清单 + 内容蓝图 + （可选）配图计划。"""
    root.mkdir(parents=True, exist_ok=True)
    (root / "01-输入盘点.md").write_text("# 输入盘点\n", encoding="utf-8")
    (root / "02-需求规格.json").write_text(json.dumps({
        "project": "t", "context": {"topic": "t", "audience": "a", "occasion": "宣讲",
                                    "pages_target": len(roles)},
        "needs_images": needs_images,
    }, ensure_ascii=False), encoding="utf-8")
    (root / "03-需求确认单.md").write_text("# 确认单\n", encoding="utf-8")
    (root / "04-材料清单.json").write_text(json.dumps({
        "items": [{"kind": "text", "source": "讲稿", "purpose": "全篇"}],
    }, ensure_ascii=False), encoding="utf-8")
    (root / "05-内容蓝图.json").write_text(json.dumps({
        "slides": [{"no": no, "role": role, "title": f"p{no}"} for no, role in roles.items()],
    }, ensure_ascii=False), encoding="utf-8")
    if plan_cmd is not None:
        r = run(IMAGEFIND, *plan_cmd)
        if r.returncode != 0:
            raise AssertionError(f"plan 失败：{r.stdout}{r.stderr}")


def main() -> int:
    m = load(IMAGEFIND, "imagefind_a4")
    f = load(FLOWCHECK, "flowcheck_a4")

    print("=" * 70)
    print("1. 两条规则只有一个来源（不许两处各写一份漂掉）")
    print("=" * 70)
    check("imagefind 与 flowcheck 的 A4 角色表一致",
          m.IMAGE_REQUIRED_ROLES == f.IMAGE_REQUIRED_ROLES,
          f"{m.IMAGE_REQUIRED_ROLES} vs {f.IMAGE_REQUIRED_ROLES}")
    check("三类角色都在（封面/章节/结尾）",
          {"cover", "section"} <= set(m.IMAGE_REQUIRED_ROLES), str(m.IMAGE_REQUIRED_ROLES))

    print()
    print("=" * 70)
    print("2. plan：按蓝图 role 自动置位（不再靠 agent 手填）")
    print("=" * 70)
    roles = {"01": "cover", "02": "content", "03": "section", "04": "content", "05": "ending"}
    with tempfile.TemporaryDirectory() as tmp:
        proj = Path(tmp) / "proj"
        make_project(proj, roles, plan_cmd=[
            "plan", "--pages", "5", "--out", str(proj / "image_plan.json"),
            "--blueprint", str(proj / "05-内容蓝图.json")])
        plan = json.loads((proj / "image_plan.json").read_text(encoding="utf-8"))
        by = {i["slide"]: i for i in plan["items"]}
        check("封面自动要图", by["01"]["needs_image"] is True, str(by["01"]))
        check("章节页自动要图", by["03"]["needs_image"] is True, str(by["03"]))
        check("结尾页自动要图", by["05"]["needs_image"] is True, str(by["05"]))
        check("内容页不自动要图", by["02"]["needs_image"] is False, str(by["02"]))
        check("计划里记下 role（供门禁与人工核对）", by["01"].get("role") == "cover", str(by["01"]))
        check("计划里记下蓝图来源", plan.get("source_blueprint", "").endswith("05-内容蓝图.json"),
              str(plan.get("source_blueprint")))

    print()
    print("=" * 70)
    print("3. plan：豁免必须写理由（写不出理由 = 不许豁免）")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        proj = Path(tmp) / "proj"
        make_project(proj, roles)
        r = run(IMAGEFIND, "plan", "--pages", "5", "--out", str(proj / "image_plan.json"),
                "--blueprint", str(proj / "05-内容蓝图.json"), "--exempt", "1")
        check("豁免但不给理由 → exit 2", r.returncode == 2, r.stdout + r.stderr)
        check("给出可执行的提示", "exempt-reason" in (r.stdout + r.stderr), r.stdout + r.stderr)

        r = run(IMAGEFIND, "plan", "--pages", "5", "--out", str(proj / "image_plan.json"),
                "--blueprint", str(proj / "05-内容蓝图.json"),
                "--exempt", "1", "--exempt-reason", "模板封面已满版装饰，加图会重复")
        check("豁免 + 理由 → exit 0", r.returncode == 0, r.stdout + r.stderr)
        by = {i["slide"]: i for i in
              json.loads((proj / "image_plan.json").read_text(encoding="utf-8"))["items"]}
        check("被豁免页 needs_image=False", by["01"]["needs_image"] is False)
        check("理由落进计划文件", "满版装饰" in by["01"].get("exempt_reason", ""),
              str(by["01"].get("exempt_reason")))

    print()
    print("=" * 70)
    print("4. flowcheck 材料关：拦「封面/章节页悄悄不放图」")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        proj = Path(tmp) / "proj"
        # 只用 --need 声明内容页，封面/章节页漏掉 —— 这就是本次事故的复刻
        make_project(proj, roles, plan_cmd=[
            "plan", "--pages", "5", "--need", "2", "--out", str(proj / "image_plan.json")])
        r = run(FLOWCHECK, "check", str(proj), "--stage", "materials")
        check("漏声明封面/章节页 → exit 2", r.returncode == 2, r.stdout + r.stderr)
        check("报出 A4 而不是含糊的“配图不足”",
              "A4" in (r.stdout + r.stderr) or "章节页" in (r.stdout + r.stderr), r.stdout)
        check("点名了具体的页（P01 封面 / P03 章节页）",
              "P01" in (r.stdout + r.stderr) and "P03" in (r.stdout + r.stderr), r.stdout)

    with tempfile.TemporaryDirectory() as tmp:
        proj = Path(tmp) / "proj"
        make_project(proj, roles, plan_cmd=[
            "plan", "--pages", "5", "--out", str(proj / "image_plan.json"),
            "--blueprint", str(proj / "05-内容蓝图.json"),
            "--exempt", "1,3,5", "--exempt-reason", "本稿封面与章节页由模板底纹承担，无可用实拍"])
        r = run(FLOWCHECK, "check", str(proj), "--stage", "materials")
        check("写了豁免理由 → 材料关通过（不拦合理设计，只拦沉默）",
              r.returncode == 0, r.stdout + r.stderr)

    print()
    print("=" * 70)
    print("5. flowcheck：计划缺页 / 根本没计划，都要报")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        proj = Path(tmp) / "proj"
        make_project(proj, roles, plan_cmd=[
            "plan", "--pages", "3", "--out", str(proj / "image_plan.json"),
            "--blueprint", str(proj / "05-内容蓝图.json")])   # 只覆盖 3 页，蓝图有 5 页
        r = run(FLOWCHECK, "check", str(proj), "--stage", "materials")
        check("计划没覆盖全部页 → exit 2", r.returncode == 2, r.stdout + r.stderr)
        check("报“没覆盖”", "没覆盖" in (r.stdout + r.stderr), r.stdout)

    with tempfile.TemporaryDirectory() as tmp:
        proj = Path(tmp) / "proj"
        make_project(proj, roles)   # 完全没有 image_plan.json
        r = run(FLOWCHECK, "check", str(proj), "--stage", "materials")
        check("有章节页却没有配图计划 → exit 2", r.returncode == 2, r.stdout + r.stderr)
        check("提示怎么补", "imagefind.py plan" in (r.stdout + r.stderr), r.stdout)

    print()
    print("=" * 70)
    print("6. 没有蓝图时不许假装通过")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        proj = Path(tmp) / "proj"
        make_project(proj, roles)
        (proj / "05-内容蓝图.json").unlink()
        r = run(FLOWCHECK, "check", str(proj), "--stage", "materials")
        out = r.stdout + r.stderr
        check("无蓝图 → 不报 error（不猜页型）", r.returncode == 0 and "材料关通过" in out, out)
        check("但必须说清「没查 ≠ 通过」", "不算通过" in out or "跳过" in out, out)

    print()
    print("=" * 70)
    print(f"通过 {PASSED} / {PASSED + FAILED}，失败 {FAILED}")
    print("=" * 70)
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
