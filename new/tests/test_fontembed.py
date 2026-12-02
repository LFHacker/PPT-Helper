#!/usr/bin/env python3
"""fontembed 自检：族名核对 / 嵌入 / 文字转图。

三条事实（2026-11-25 实测，写进测试免得以后又被当成"试试就知道"）：
  1. 中文族名藏在 name 表 `lang=0x0804` 里，可能带空格或 `(P)` ——
     写错 PowerPoint **静默回退**，屏幕上看着像对的，换机器就露馅。
  2. fsType 0x0004（Preview&Print）**不阻止**嵌入，PowerPoint 照样嵌。
  3. `TextRange.Bound*` 是**幻灯片绝对坐标**；当成长度算会把裁切框算到画布外，
     文字转图后大一圈且错位。

用法：python new/tests/test_fontembed.py
（embed / flatten 两项需要本机 PowerPoint，缺失会自动跳过并记为跳过项）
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
TOOL = REPO / "docs" / "skills" / "ppt-pipeline.assets" / "fontembed.py"
FONT_DIR = Path(r"C:\Users\Administrator\Desktop\字体")

PASSED = 0
FAILED = 0
SKIPPED = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASSED, FAILED
    if ok:
        PASSED += 1
        print(f"[PASS] {name}")
    else:
        FAILED += 1
        print(f"[FAIL] {name}" + (f" —— {detail}" if detail else ""))


def skip(name: str, why: str) -> None:
    global SKIPPED
    SKIPPED += 1
    print(f"[SKIP] {name} —— {why}")


def load():
    spec = importlib.util.spec_from_file_location("fontembed", TOOL)
    module = importlib.util.module_from_spec(spec)
    sys.modules["fontembed"] = module
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(TOOL), *args], capture_output=True,
                          text=True, encoding="utf-8", errors="replace")


def has_powerpoint() -> bool:
    try:
        import winreg
        winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "PowerPoint.Application").Close()
        return True
    except Exception:  # noqa: BLE001
        return False


def make_deck(path: Path, spec: list[tuple[str, int]]) -> Path:
    from pptx import Presentation
    from pptx.util import Inches, Pt
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    for i, (family, size) in enumerate(spec):
        box = slide.shapes.add_textbox(Inches(0.5), Inches(0.4 + i * 1.2), Inches(10), Inches(1.0))
        r = box.text_frame.paragraphs[0].add_run()
        r.text = f"{family} 打样 永恒之舟"
        r.font.name = family
        r.font.size = Pt(size)
    prs.save(str(path))
    return path


def main() -> int:
    m = load()
    print("=" * 70)
    print("1. 字体文件解析：族名（含中文名）与 fsType")
    print("=" * 70)
    fz = FONT_DIR / "方正北魏楷书_GBK.ttf"
    st = FONT_DIR / "华文新魏.ttf"
    if fz.is_file():
        fams = m.font_families(fz)
        check("能读到中文族名（不只有英文名）",
              any("方正北魏楷书" in f for f in fams), str(fams))
        check("fsType 读出 0x0004（Preview&Print）", m.font_fs_type(fz) == 0x0004,
              hex(m.font_fs_type(fz) or 0))
        check("0x0004 的说明是「可嵌但只读」", "Preview&Print" in m.fs_type_meaning(0x0004))
    else:
        skip("解析方正北魏", "桌面字体目录不存在")
    if st.is_file():
        check("华文新魏 fsType = 0x0008（可嵌可编辑）", m.font_fs_type(st) == 0x0008,
              hex(m.font_fs_type(st) or 0))
    dtw = FONT_DIR / "华康魏碑W7.ttf"
    if dtw.is_file():
        fams = m.font_families(dtw)
        check("华康魏碑的真实族名带 (P)", any("(P)" in f for f in fams), str(fams))
    ttc = Path(r"C:\Windows\Fonts\msyh.ttc")
    if ttc.is_file():
        fams = m.font_families(ttc)
        check("能解析 .ttc（一个文件多个面）", len(m._face_bases(ttc.read_bytes())) >= 2,
              str(fams))
        check(".ttc 里的中文族名读得到", "微软雅黑" in fams, str(fams))
        inst = m.installed_fonts()
        check("已装清单包含微软雅黑（不认 ttcf 会漏）", "微软雅黑" in inst,
              f"共 {len(inst)} 个族")
    bad = FONT_DIR / "仿宋GB2312.ttf"
    if bad.is_file():
        try:
            m.font_families(bad)
            check("残缺字体应当读不了", False, "居然读成功了")
        except Exception:
            check("残缺字体读不了（已知坏文件，不静默通过）", True)

    print()
    print("=" * 70)
    print("2. check：族名对不上必须报，且要给出正确写法")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        wrong = make_deck(root / "wrong.pptx", [("华康魏碑W7", 40)])
        r = run("check", str(wrong))
        check("错误族名 → exit 2", r.returncode == 2, r.stdout)
        check("提示真实族名带 (P)", "(P)" in r.stdout, r.stdout)
        check("说明会静默回退", "静默回退" in r.stdout, r.stdout)

        good = make_deck(root / "good.pptx", [("方正北魏楷书_GBK", 54), ("华文新魏", 32)])
        r = run("check", str(good))
        check("正确族名 → exit 0", r.returncode == 0, r.stdout + r.stderr)
        check("列出 fsType 说明", "Editable" in r.stdout or "可嵌" in r.stdout, r.stdout)

    print()
    print("=" * 70)
    print("3. embed / verify（需要 PowerPoint）")
    print("=" * 70)
    if not has_powerpoint():
        skip("embed / verify", "本机没有 PowerPoint COM")
    else:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            good = make_deck(root / "good.pptx", [("方正北魏楷书_GBK", 54), ("华文新魏", 32)])
            out = root / "emb.pptx"
            r = run("embed", str(good), "-o", str(out))
            check("embed → exit 0", r.returncode == 0, r.stdout + r.stderr)
            check("产出文件存在", out.is_file())
            if out.is_file():
                faces, n = m.embedded_typefaces(out)
                check("真有 fntdata", n > 0, f"{n} 个")
                check("embeddedFontLst 覆盖设计字体",
                      any("方正北魏" in f for f in faces), str(faces))
                r = run("verify", str(out))
                check("verify → exit 0", r.returncode == 0, r.stdout + r.stderr)
            r = run("verify", str(good))
            check("未嵌入的稿子 verify → exit 2", r.returncode == 2, r.stdout)
            r = run("audit", str(good))
            check("audit：未嵌入 → exit 2", r.returncode == 2, r.stdout)
            check("audit 报出「没嵌入」", "没嵌入" in r.stdout, r.stdout)
            r = run("audit", str(out))
            check("audit：嵌入版 → exit 0（无继承字体、全部嵌入）", r.returncode == 0, r.stdout)
            check("audit 报出 run 统计", "文字 run" in r.stdout, r.stdout)
            r = run("embed", str(good), "-o", str(good))
            check("不允许覆盖原文件 → exit 2", r.returncode == 2, r.stdout + r.stderr)

    print()
    print("=" * 70)
    print("4. flatten（文字转图，需要 PowerPoint）")
    print("=" * 70)
    if not has_powerpoint():
        skip("flatten", "本机没有 PowerPoint COM")
    else:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = make_deck(root / "flat_src.pptx", [("方正北魏楷书_GBK", 40), ("华文新魏", 32)])
            out = root / "flat_out.pptx"
            r = run("flatten", str(src), "-o", str(out))
            check("flatten → exit 0", r.returncode == 0, r.stdout + r.stderr)
            if out.is_file():
                from pptx import Presentation
                prs = Presentation(str(out))
                texts = [s for s in prs.slides[0].shapes
                         if s.has_text_frame and s.text_frame.text.strip()]
                pics = [s for s in prs.slides[0].shapes
                        if s.shape_type is not None and "PICTURE" in str(s.shape_type)]
                check("文字形状已清空", len(texts) == 0, f"还剩 {len(texts)} 个")
                check("换成了图片", len(pics) >= 2, f"{len(pics)} 张")
            r = run("flatten", str(src), "-o", str(src))
            check("不允许覆盖原文件 → exit 2", r.returncode == 2, r.stdout + r.stderr)

    print()
    print("=" * 70)
    print(f"通过 {PASSED} / {PASSED + FAILED}，失败 {FAILED}，跳过 {SKIPPED}")
    print("=" * 70)
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
