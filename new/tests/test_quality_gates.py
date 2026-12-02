#!/usr/bin/env python3
"""三道新门禁的自检：环境关 / 图片几何 / 视觉记录指纹。

三件事各自对应一次真实事故：
  1. **环境关**（用户要求：不许跳过）：以前"第 1 步环境自检"只是文字，跑没跑没人知道。
  2. **图片几何**（DC-05/06/07）：一本 21 页稿子的照片叠成一团、压住标题、出血到画布外，
     而所有门禁都是绿的 —— 没人检查图片的**位置**。
  3. **视觉记录指纹**：那本稿子的 `vision_labels.jsonl` 是脚本写死的分数、比成稿早 3 分钟，
     却当作"已过视觉评审"交了。现在记录必须绑定成稿 sha256。

用法：python new/tests/test_quality_gates.py
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
ASSETS = REPO / "docs" / "skills" / "ppt-pipeline.assets"
ENVCHECK = ASSETS / "envcheck.py"
FLOWCHECK = ASSETS / "flowcheck.py"
DESIGNCHECK = ASSETS / "designcheck.py"
JUDGE = ASSETS / "judge.py"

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


def make_jpeg(path: Path, size: tuple[int, int] = (400, 300), color=(180, 60, 40)) -> None:
    from PIL import Image
    Image.new("RGB", size, color).save(path, "JPEG", quality=80)


def make_deck(path: Path, boxes: list[tuple], img: Path, texts: list[tuple] | None = None):
    """按给定英寸坐标摆图与文本框，用来构造"已知答案"的版面。"""
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    for left, top, w, h in boxes:
        slide.shapes.add_picture(str(img), Inches(left), Inches(top), Inches(w), Inches(h))
    for left, top, w, h, txt in texts or []:
        box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(w), Inches(h))
        box.text_frame.text = txt
    prs.save(str(path))
    return path


def main() -> int:
    m = load(DESIGNCHECK, "designcheck_qg")

    print("=" * 70)
    print("1. 环境关：没跑 / 没过 / 版本不符，都不许进第 2 步")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        proj = Path(tmp) / "p"
        proj.mkdir()
        r = run(FLOWCHECK, "check", str(proj), "--stage", "env")
        check("没有自检记录 → exit 2", r.returncode == 2, r.stdout + r.stderr)
        check("明确说「不允许跳过」", "不允许跳过" in (r.stdout + r.stderr), r.stdout)

        # --offline 保证测试不依赖网络（联网项会标"未探"且不是必需项）
        r = run(ENVCHECK, "--project", str(proj), "--offline")
        rec = proj / "00-环境自检.json"
        # 第 0 步也是硬门禁：项目里要有 00-自更新.json（否则环境关必挂）
        (proj / "00-自更新.json").write_text(json.dumps({
            "checked_at": "2026-11-29", "local_version": "2.9", "exit": 0,
            "status": "up-to-date", "remote_version": "2.9",
            "notes": "fixture",
        }, ensure_ascii=False), encoding="utf-8")
        check("envcheck 写出记录", rec.is_file(), r.stdout + r.stderr)
        data = json.loads(rec.read_text(encoding="utf-8"))
        check("记录里有 items / pass / 版本", {"items", "pass", "ppt_master_version"} <= set(data))
        check("每个检查项都有 ok/required/label",
              all({"ok", "required", "label"} <= set(i) for i in data["items"]))
        # 这台机器上 ppt-master 应该是装好的；记录值要与安装目录一致
        installed = ""
        pm = Path(os.environ.get("DSH_HOME") or (Path.home() / ".dsh")) / "skills" / "ppt-master" / "SKILL.md"
        if pm.is_file():
            import re
            mm = re.search(r'^\s*version:\s*"?([\d.]+)', pm.read_text(encoding="utf-8", errors="replace"), re.M)
            installed = mm.group(1) if mm else ""
        # 2026-11-29 起 ppt-master 开关配置化（pack-config.json，默认启用）
        import json as _json
        _cfg = Path(__file__).resolve().parents[2] / "docs/skills/ppt-pipeline.assets/pack-config.json"
        _want = True
        try:
            _want = bool(_json.loads(_cfg.read_text(encoding="utf-8-sig"))["ppt_master"]["enabled"])
        except Exception:
            pass
        check("记录里的 ppt-master 开关与配置一致",
              data.get("ppt_master_enabled") is _want,
              f"记录={data.get('ppt_master_enabled')} 配置={_want}")
        pm_items = [i for i in data["items"] if i.get("key", "").startswith("ppt_master")]
        if _want:
            check("启用时 ppt-master 是必需项", any(i["required"] for i in pm_items),
                  str([(i["key"], i["required"]) for i in pm_items]))
        else:
            check("停用后该项不阻断（required=false）", all(not i["required"] for i in pm_items),
                  str([(i["key"], i["required"]) for i in pm_items]))

        r = run(FLOWCHECK, "check", str(proj), "--stage", "env")
        ok_now = r.returncode == 0
        check("自检通过后环境关 exit 0（或只剩「不是最新版」这一项）", ok_now or "最新版" in (r.stdout + r.stderr),
              r.stdout + r.stderr)
        if _want:
            print("  [SKIP] 停用态提示（当前配置为启用）")
        else:
            check("停用状态下明确提示不再对账版本", "停用" in (r.stdout + r.stderr), r.stdout)

        # ① 启用状态（ppt_master_enabled=true）→ 篡改版本必须被对账抓出来（恢复后仍然有效）
        enabled = dict(data)
        enabled["ppt_master_enabled"] = True
        enabled["ppt_master_version"] = "6.5.0"
        rec.write_text(json.dumps(enabled, ensure_ascii=False), encoding="utf-8")
        r = run(FLOWCHECK, "check", str(proj), "--stage", "env")
        check("启用状态下记录版本与安装不符 → exit 2", r.returncode == 2, r.stdout + r.stderr)
        check("点明要重跑 envcheck", "重跑 envcheck" in (r.stdout + r.stderr), r.stdout)

        # ② 停用状态（缺省）→ 版本不符不再拦截（把开关放回缺省，避免影响后面的用例）
        data.pop("ppt_master_enabled", None)
        data["ppt_master_version"] = "6.5.0"
        rec.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        r = run(FLOWCHECK, "check", str(proj), "--stage", "env")
        check("停用状态下版本不符不拦（exit 0）", r.returncode == 0, r.stdout + r.stderr)

        # 必需项失败 → exit 2
        data["ppt_master_version"] = installed
        data["items"].append({"key": "fake", "label": "假检查项", "ok": False,
                              "detail": "故意失败", "required": True})
        data["pass"] = False
        rec.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        r = run(FLOWCHECK, "check", str(proj), "--stage", "env")
        check("必需项 ok=false → exit 2", r.returncode == 2, r.stdout + r.stderr)
        check("报出是哪一项", "假检查项" in (r.stdout + r.stderr), r.stdout)

    print()
    print("=" * 70)
    print("2. 图片几何（DC-05 出血 / DC-06 互叠 / DC-07 压字）")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        img = root / "a.jpg"
        make_jpeg(img)

        clean = root / "clean.pptx"
        make_deck(clean, [(0.5, 0.5, 3, 2)], img,
                  texts=[(4.0, 1.0, 4, 1.0, "右边是文字，图在左边")])
        got = m.image_geometry(clean)
        check("干净版面 → 0 命中", got == [], str(got))

        overlap = root / "overlap.pptx"
        make_deck(overlap, [(0.5, 0.5, 4, 3), (1.0, 1.0, 4, 3)], img)
        codes = {f["code"] for f in m.image_geometry(overlap)}
        check("两张图叠在一起 → DC-06", "DC-06" in codes, str(codes))

        oob = root / "oob.pptx"
        make_deck(oob, [(11.5, 5.5, 4, 3)], img)
        codes = {f["code"] for f in m.image_geometry(oob)}
        check("图片出血到画布外 → DC-05", "DC-05" in codes, str(codes))

        cover = root / "cover.pptx"
        make_deck(cover, [(0.5, 0.5, 5, 3)], img,
                  texts=[(1.0, 1.0, 4, 1.0, "标题被图压住")])
        codes = {f["code"] for f in m.image_geometry(cover)}
        check("图片压住文字 → DC-07", "DC-07" in codes, str(codes))

        deco = root / "deco.pptx"
        make_deck(deco, [(-2, -1, 30, 20)], img)
        check("超出画布 3 倍以上的装饰层不算卡片（不误报）", m.image_geometry(deco) == [],
              str(m.image_geometry(deco)))

        bg = root / "bg.pptx"
        make_deck(bg, [(0, 0, 13.333, 7.5)], img,
                  texts=[(1.0, 3.0, 8, 1.0, "满版背景上的标题")])
        codes = {f["code"] for f in m.image_geometry(bg)}
        check("满版背景压文字不报 DC-07（背景本来就该压）", "DC-07" not in codes, str(codes))

        check("fill_type 剥掉枚举值（PICTURE (6) → PICTURE）",
              m.fill_type(type("S", (), {"fill": type("F", (), {"type": "PICTURE (6)"})()})()) == "PICTURE")

    print()
    print("=" * 70)
    print("3. 视觉记录必须绑定成稿指纹（防拿旧记录过审）")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        img = root / "a.jpg"
        make_jpeg(img)
        deck = root / "d.pptx"
        make_deck(deck, [(0.5, 0.5, 3, 2)], img)
        labels = root / "labels.jsonl"

        r = run(JUDGE, "record", "--deck", str(deck), "--page", "01",
                "--scores", "5,5,4,4,5", "--evidence", "测试", "-o", str(labels))
        check("record 成功", r.returncode == 0, r.stdout + r.stderr)
        entry = json.loads(labels.read_text(encoding="utf-8").splitlines()[0])
        check("record 自动写入 deck_sha256", bool(entry.get("deck_sha256")), str(entry))

        r = run(JUDGE, "gate", "--deck", str(deck), "--labels", str(labels))
        check("指纹一致 + 全页覆盖 → 通过", r.returncode == 0, r.stdout + r.stderr)

        # 改稿 → 指纹变了 → 旧记录作废
        make_deck(deck, [(0.5, 0.5, 4, 2)], img)
        r = run(JUDGE, "gate", "--deck", str(deck), "--labels", str(labels))
        check("成稿改过 → exit 3（记录不是这一版）", r.returncode == 3, r.stdout + r.stderr)
        check("说明是指纹不符", "指纹" in (r.stdout + r.stderr), r.stdout)

        # 手写记录（无指纹）→ 同样不算通过
        hand = root / "hand.jsonl"
        hand.write_text(json.dumps({"deck": str(deck), "page": 1, "mean": 5.0,
                                    "scores": [5, 5, 5, 5, 5], "evidence": "手写",
                                    "issues": [], "reviewer": "x"}, ensure_ascii=False) + "\n",
                        encoding="utf-8")
        r = run(JUDGE, "gate", "--deck", str(deck), "--labels", str(hand))
        check("手写记录（无指纹）→ exit 3", r.returncode == 3, r.stdout + r.stderr)
        check("提示缺 deck_sha256", "deck_sha256" in (r.stdout + r.stderr), r.stdout)

    print()
    print("=" * 70)
    print(f"通过 {PASSED} / {PASSED + FAILED}，失败 {FAILED}")
    print("=" * 70)
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
