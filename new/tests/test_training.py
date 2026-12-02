#!/usr/bin/env python3
"""training 自检：三个角色 + 主脚本编排。

已知答案：
  · 打分官让标本自己 vs 自己 = 100（口径自证）
  · 明显更差的稿必须低于标本
  · 经验记录器：同 code 只留一条、hits 递增、消失后标 fixed
  · 制作器：轮次越高（经验越多）出稿的视觉承载不下降
  · 主脚本：跑得完、写 metrics/best、断点续跑不重复计分

用法：python new/tests/test_training.py
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TRAIN_DIR = HERE.parent / "training"
REPO = HERE.parent.parent
TRAIN = TRAIN_DIR / "train.py"
BENCH = REPO / "new" / "inputs" / "B-朋友做的-价值判断和价值选择.pptx"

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


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, TRAIN_DIR / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(TRAIN), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def tiny_blueprint(path: Path, pages: int = 6) -> None:
    items = [{"role": "cover", "title": "测试封面", "subtitle": "副标题"}]
    for i in range(1, pages - 1):
        items.append({"role": "content", "title": f"第 {i} 个要点",
                      "points": [f"要点甲{i}", f"要点乙{i}", f"要点丙{i}", f"要点丁{i}"],
                      "figure": "flow" if i % 2 else "list_figure"})
    items.append({"role": "ending", "title": "谢谢", "subtitle": "请指正"})
    path.write_text(json.dumps({"pages": items}, ensure_ascii=False), encoding="utf-8")


def main() -> int:
    judge_cmp = load("judge_cmp")
    maker = load("maker")
    lessons_mod = load("lessons")

    print("=" * 70)
    print("1. 打分官：口径自证 + 差稿必须低")
    print("=" * 70)
    if BENCH.is_file():
        same = judge_cmp.compare(BENCH, BENCH)
        check("标本自评 = 100", same["score"] == 100.0, str(same["score"]))
        with tempfile.TemporaryDirectory() as tmp:
            bp = Path(tmp) / "bp.json"
            tiny_blueprint(bp)
            blueprint = json.loads(bp.read_text(encoding="utf-8"))
            weak = maker.build(blueprint, {"background": False, "layouts": ["list"],
                                           "decor": 0, "body_pt": 18}, Path(tmp) / "weak.pptx")
            result = judge_cmp.compare(weak, BENCH)
            check("弱稿分数明显低于标本", result["score"] < 85, str(result["score"]))
            check("弱稿给出 issue 且带 fix", any(i.get("fix") for i in result["issues"]),
                  str(result["issues"][:2]))
            check("弱稿的底层维度得 0 分（无底层）", result["dims"]["bg"]["score"] == 0.0,
                  str(result["dims"]["bg"]))

    print()
    print("=" * 70)
    print("2. 经验记录器：去重 / 计数 / 修复标记")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        store = lessons_mod.Lessons(Path(tmp))
        r1 = {"issues": [{"code": "EC-01", "page": 3, "message": "构件不足", "fix": "加构件"}]}
        store.absorb(1, r1)
        check("首轮记 1 条", len(store.items) == 1, str(len(store.items)))
        store.absorb(2, r1)
        check("同 code 不重复，hits=2", store.items["EC-01"]["hits"] == 2,
              str(store.items["EC-01"]["hits"]))
        store.absorb(3, {"issues": []})
        check("消失后标记 fixed", store.items["EC-01"]["fixed"] is True)
        check("lessons.md 生成", (Path(tmp) / "lessons.md").is_file())
        check("active_rules 为空（已修复）", store.active_rules() == [], str(store.active_rules()))

    print()
    print("=" * 70)
    print("3. 制作器：经验越多，出稿视觉承载越高")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        bp = Path(tmp) / "bp.json"
        tiny_blueprint(bp)
        blueprint = json.loads(bp.read_text(encoding="utf-8"))
        p0 = maker.policy_from_lessons([], 1)
        p1 = maker.policy_from_lessons(["EC-01", "CMP-BG"], 3)
        check("无经验时不加底层", p0["background"] is False, str(p0))
        check("有经验时加底层 + 多版式", p1["background"] is True and len(p1["layouts"]) >= 5, str(p1))
        d0 = maker.build(blueprint, p0, Path(tmp) / "a.pptx")
        d1 = maker.build(blueprint, p1, Path(tmp) / "b.pptx")
        from pptx import Presentation
        n0 = len(Presentation(str(d0)).slides)
        n1 = len(Presentation(str(d1)).slides)
        check("页数一致", n0 == n1 == 6, f"{n0}/{n1}")

    print()
    print("=" * 70)
    print("4. 主脚本：跑满、写指标、续跑不重复")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        bp = Path(tmp) / "bp.json"
        tiny_blueprint(bp)
        work = Path(tmp) / "run"
        r = run("--benchmark", str(BENCH), "--materials", str(bp), "--rounds", "3",
                "--workdir", str(work), "--yes", "--no-email")
        check("训练跑通", r.returncode == 0, r.stdout[-300:] + r.stderr[-300:])
        check("metrics.jsonl 有 3 行",
              len((work / "metrics.jsonl").read_text(encoding="utf-8").splitlines()) == 3,
              (work / "metrics.jsonl").read_text(encoding="utf-8")[:200] if (work / "metrics.jsonl").is_file() else "无文件")
        check("best.pptx 存在", (work / "best.pptx").is_file())
        check("训练报告存在", (work / "训练报告.md").is_file())
        check("policy.best.json 存在", (work / "policy.best.json").is_file())
        first = json.loads((work / "metrics.jsonl").read_text(encoding="utf-8").splitlines()[0])
        check("首轮分数在 0~100", 0 <= first["score"] <= 100, str(first["score"]))

        r2 = run("--benchmark", str(BENCH), "--materials", str(bp), "--rounds", "3",
                 "--workdir", str(work), "--yes", "--no-email")
        check("续跑不报错", r2.returncode == 0, r2.stdout[-200:])
        check("续跑后仍是 3 行（不重复计分）",
              len((work / "metrics.jsonl").read_text(encoding="utf-8").splitlines()) == 3)

    print()
    print("=" * 70)
    print(f"通过 {PASSED} / {PASSED + FAILED}，失败 {FAILED}")
    print("=" * 70)
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
