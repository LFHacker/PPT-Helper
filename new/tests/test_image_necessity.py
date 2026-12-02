#!/usr/bin/env python3
"""图片必要性判据自检：机器只硬判它判得准的部分，内容页强制表态。

三条事实（2026-11-25 实测，写进测试免得以后又被当成"试试就知道"）：
  1. 氛围页（封面/章节/结尾）靠 role 判定，实测标杆 22 页 **5/5 精确命中** —— 可以机检。
  2. 内容页用词表判**两头都错**：标杆逆向只命中 2/5、误报 5；换一本真稿又把 18/20 判成"要图"。
     所以词表只打印提示，**不进判据**；内容页要求 agent 写 necessity + 依据，机器只验自洽。
  3. 跑过 necessity 的计划（有 necessity_source）才强制逐页表态，否则老工程会集体变红。

用法：python new/tests/test_image_necessity.py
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
TOOL = REPO / "new" / "imagefind" / "imagefind.py"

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


def load():
    spec = importlib.util.spec_from_file_location("imf", TOOL)
    module = importlib.util.module_from_spec(spec)
    sys.modules["imf"] = module
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(TOOL), *args], capture_output=True,
                          text=True, encoding="utf-8", errors="replace")


def main() -> int:
    m = load()

    print("=" * 70)
    print("1. 氛围页：机器硬判（标杆 5/5 的那三类）")
    print("=" * 70)
    for role, name in (("cover", "封面"), ("section", "章节页"), ("ending", "结尾页"),
                       ("closing", "结尾页别名")):
        v = m.judge_necessity("任意标题", [], role)
        check(f"{name}（{role}）→ 必须配图", v["kind"] == "atmosphere" and v["needs_image"] is True,
              str(v))
    v = m.judge_necessity("随便写点什么", [], "content")
    check("内容页不做机判（kind 为空）", v["kind"] == "", str(v))
    check("内容页要求表态而不是给结论", "表态" in v["reason"], v["reason"])

    print()
    print("=" * 70)
    print("2. 内容页：词表只给提示，不给结论")
    print("=" * 70)
    v = m.judge_necessity("外卖骑手的算法困境", ["骑手", "路口"], "content")
    check("命中具象词 → 仍有提示", any("具象" in h for h in v["hints"]), str(v["hints"]))
    check("但不下结论（kind 仍为空）", v["kind"] == "", str(v))
    v = m.judge_necessity("价值观的形成与特点", ["关系", "特征", "意义"], "content")
    check("命中抽象词 → 有对应提示", any("抽象" in h for h in v["hints"]), str(v["hints"]))
    check("同样不下结论", v["kind"] == "", str(v))

    print()
    print("=" * 70)
    print("3. necessity 命令：氛围页直接置 needs_image，内容页留给 agent")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        blueprint = {
            "slides": [
                {"no": "01", "role": "cover", "title": "封面标题", "bullets": []},
                {"no": "02", "role": "section", "title": "第一章", "bullets": []},
                {"no": "03", "role": "content", "title": "外卖骑手的困境",
                 "bullets": ["骑手在路口等待"]},
                {"no": "04", "role": "content", "title": "概念关系", "bullets": ["关系与特征"]},
                {"no": "05", "role": "ending", "title": "谢谢", "bullets": []},
            ]
        }
        bp = root / "05-内容蓝图.json"
        bp.write_text(json.dumps(blueprint, ensure_ascii=False), encoding="utf-8")
        plan = root / "image_plan.json"
        plan.write_text(json.dumps({"items": [
            {"slide": "05", "needs_image": False, "exempt_reason": "结尾用大字标语收束"},
        ]}, ensure_ascii=False), encoding="utf-8")

        r = run("necessity", "--blueprint", str(bp), "--plan", str(plan), "--write-plan")
        check("necessity 跑通", r.returncode == 0, r.stdout + r.stderr)
        data = json.loads(plan.read_text(encoding="utf-8"))
        items = {str(i["slide"]): i for i in data["items"]}
        check("记下来源（供 check 判断是否已采纳）", bool(data.get("necessity_source")))
        check("封面自动置 needs_image", items["01"].get("needs_image") is True, str(items["01"]))
        check("章节页自动置 needs_image", items["02"].get("needs_image") is True, str(items["02"]))
        check("内容页不替它决定", items["03"].get("needs_image") is not True, str(items["03"]))
        check("内容页给出提示", bool(items["03"].get("necessity_advice_reason")), str(items["03"]))
        check("豁免页不被覆盖", items["05"].get("needs_image") is False
              and items["05"].get("exempt_reason"), str(items["05"]))
        check("结尾页豁免 → 不算硬缺失", "硬判据" not in r.stdout, r.stdout)

        r = run("necessity", "--blueprint", str(bp), "--plan", str(plan), "--strict")
        check("严格模式下氛围页已满足 → exit 0", r.returncode == 0, r.stdout + r.stderr)

        # 把封面的图去掉 → 硬判据必须报
        data["items"] = [i for i in data["items"] if str(i["slide"]) != "01"]
        plan.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        r = run("necessity", "--blueprint", str(bp), "--plan", str(plan), "--strict")
        check("封面没图 → 硬判据 exit 2", r.returncode == 2, r.stdout)
        check("点名封面页", "01" in r.stdout and "硬判据" in r.stdout, r.stdout)

    print()
    print("=" * 70)
    print("4. check 门禁：IMAGE-N0/N1/N2")
    print("=" * 70)

    def make_case(tmp: Path, items: list[dict], adopted: bool = True) -> tuple[Path, Path]:
        plan = {"items": items}
        if adopted:
            plan["necessity_source"] = "05-内容蓝图.json"
        (tmp / "image_plan.json").write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        (tmp / "images").mkdir(exist_ok=True)
        (tmp / "images" / "image_sources.json").write_text(json.dumps({"items": []}), encoding="utf-8")
        return tmp / "image_plan.json", tmp / "images"

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        plan, images = make_case(root, [
            {"slide": "01", "needs_image": True, "necessity": "atmosphere",
             "necessity_reason": "封面"},
            {"slide": "02", "needs_image": False, "necessity": "visual",
             "necessity_reason": "讲骑手，靠看见"},
        ])
        r = run("check", "--plan", str(plan), "--images", str(images))
        check("visual 声明了要图却 needs_image=false → error（N1）",
              r.returncode == 2 and "IMAGE-N1" in r.stdout + r.stderr,
              r.stdout + r.stderr)

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        plan, images = make_case(root, [
            {"slide": "01", "needs_image": True, "necessity": "atmosphere"},
            {"slide": "02", "needs_image": True, "necessity": "idea",
             "necessity_reason": "讲概念关系，用图形"},
        ])
        r = run("check", "--plan", str(plan), "--images", str(images))
        check("idea 却要配图 → warning（N2，不是 error）",
              "IMAGE-N2" in r.stdout + r.stderr, r.stdout + r.stderr)

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        plan, images = make_case(root, [
            {"slide": "01", "needs_image": True, "necessity": "atmosphere"},
            {"slide": "02", "needs_image": False},
        ])
        r = run("check", "--plan", str(plan), "--images", str(images))
        check("内容页没表态 → error（N0）",
              r.returncode == 2 and "IMAGE-N0" in r.stdout + r.stderr, r.stdout + r.stderr)

        # 豁免页不该被 N0 抓
        plan2 = json.loads(plan.read_text(encoding="utf-8"))
        plan2["items"][1]["exempt_reason"] = "本页用纯图形承重，不需要照片"
        plan.write_text(json.dumps(plan2, ensure_ascii=False), encoding="utf-8")
        r = run("check", "--plan", str(plan), "--images", str(images))
        check("写了豁免理由 → 不再报 N0", "IMAGE-N0" not in r.stdout + r.stderr,
              r.stdout + r.stderr)

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        plan, images = make_case(root, [
            {"slide": "01", "needs_image": False, "necessity_advice": "atmosphere"},
        ], adopted=False)
        r = run("check", "--plan", str(plan), "--images", str(images))
        check("没跑过 necessity 的老计划 → 不报 N0（向后兼容）",
              "IMAGE-N0" not in r.stdout + r.stderr, r.stdout + r.stderr)

    print()
    print("=" * 70)
    print(f"通过 {PASSED} / {PASSED + FAILED}，失败 {FAILED}")
    print("=" * 70)
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
