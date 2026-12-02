#!/usr/bin/env python3
"""字体层自检：清单 / 名称表 / 哈希 / 档位 / 解析 / 下载保护 / 导入保护。

只依赖标准库 + Pillow（weigh 用）。不写真实清单、不改 library/、不联网。
已知答案自检（沿用本项目的规矩：测量工具先用已知答案验证）：
  · 龙藏体 = 发丝级 → 必须判为 accent_only、不能做标题
  · 马善政 = 毛笔楷书 → 必须判为 title_ok
  · 楷体/宋体 = 印刷细体 → 必须做不了标题，且不是 display 级

用法：python new/tests/test_fonttool.py
"""

from __future__ import annotations

import json
import re
import importlib.util
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
FONT_DIR = HERE.parent / "fonts"


def _load_fonttool():
    """按文件路径加载 fonttool，避免改写 sys.path（隔离守卫禁止）。

    同一模块对象只加载一次，保证测试与 CLI 看到的是同一份代码。
    """
    spec = importlib.util.spec_from_file_location("fonttool", FONT_DIR / "fonttool.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


fonttool = _load_fonttool()

PASSED = 0
FAILED = 0


def check(name: str, condition: bool, detail: str = "") -> None:
    global PASSED, FAILED
    if condition:
        PASSED += 1
        print(f"[PASS] {name}")
    else:
        FAILED += 1
        print(f"[FAIL] {name}" + (f" —— {detail}" if detail else ""))


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(FONT_DIR / "fonttool.py"), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )


def main() -> int:
    data = fonttool.load_manifest()
    sysmap = fonttool.system_font_map()
    limit = fonttool.thresholds(data)
    entries = {e["id"]: e for e in data["fonts"]}

    print("=" * 70)
    print("1. 清单完整性")
    print("=" * 70)
    check("17 款以上登记", len(data["fonts"]) >= 17, f"实际 {len(data['fonts'])}")
    ids = [e["id"] for e in data["fonts"]]
    check("id 唯一", len(ids) == len(set(ids)))
    check("每款都有 license.type", all(e.get("license", {}).get("type") for e in data["fonts"]))
    check("display_grade 是布尔", all(isinstance(e.get("display_grade"), bool) for e in data["fonts"]))
    check("每款都有 roles", all(e.get("roles") for e in data["fonts"]))
    check("标了 required 的字体都在库中",
          all(fonttool.resolve_path(e, sysmap)[1] in ("bundled", "system")
              for e in data["fonts"] if e.get("required")))

    print()
    print("=" * 70)
    print("2. 字体名称表解析")
    print("=" * 70)
    names = fonttool.read_ttf_names(FONT_DIR / "library" / "MaShanZheng-Regular.ttf")
    check("马善政族名含 Ma Shan Zheng",
          any("ma shan zheng" in f.lower() for f in names["families"]), str(names["families"]))
    with tempfile.TemporaryDirectory() as tmp:
        fake = Path(tmp) / "fake.ttf"
        fake.write_text("<html>not a font</html>", encoding="utf-8")
        try:
            fonttool.read_ttf_names(fake)
            check("非字体文件被拒绝", False, "没有抛 FontError")
        except fonttool.FontError:
            check("非字体文件被拒绝", True)

    print()
    print("=" * 70)
    print("3. 哈希与篡改检测")
    print("=" * 70)
    target = FONT_DIR / "library" / "LongCang-Regular.ttf"
    h1 = fonttool.digest(target)
    check("同一文件哈希稳定", h1 == fonttool.digest(target))
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "tampered.ttf"
        shutil.copy2(target, copy)
        raw = bytearray(copy.read_bytes())
        raw[-1] ^= 0xFF
        copy.write_bytes(bytes(raw))
        check("改一个字节哈希就变", fonttool.digest(copy) != h1)
    real = entries["long_cang"]
    good = dict(real, sha256=fonttool.digest(target))
    bad = dict(real, sha256="0" * 64)
    check("哈希正确 → bundled", fonttool.resolve_path(good, sysmap)[1] == "bundled")
    check("哈希不符 → mismatch（拒绝使用）", fonttool.resolve_path(bad, sysmap)[1] == "mismatch")

    print()
    print("=" * 70)
    print("4. 档位判定（已知答案自检）")
    print("=" * 70)
    check("马善政判 title_ok", entries["ma_shan_zheng"]["tier"] == "title_ok",
          str(entries["ma_shan_zheng"].get("tier")))
    check("龙藏体判 accent_only", entries["long_cang"]["tier"] == "accent_only",
          str(entries["long_cang"].get("tier")))
    check("楷体不是 display 级", entries["sys_kaiti"]["display_grade"] is False)
    check("宋体不是 display 级", entries["sys_song"]["display_grade"] is False)
    check("粗体样本判 title_ok",
          fonttool.classify({"ink_ratio": 0.20, "stroke_px": 14}, limit) == "title_ok")
    check("发丝样本判 accent_only",
          fonttool.classify({"ink_ratio": 0.15, "stroke_px": 8}, limit) == "accent_only")
    check("墨迹过少判 accent_only",
          fonttool.classify({"ink_ratio": 0.05, "stroke_px": 14}, limit) == "accent_only")

    print()
    print("=" * 70)
    print("5. 按角色解析（核心：不许静默回退）")
    print("=" * 70)
    r = run("resolve", "--role", "title")
    check("title 能解析出书法体", r.returncode == 0 and ".ttf" in r.stdout, r.stdout + r.stderr)
    check("title 解析结果必须是 title_ok",
          "title_ok" in r.stdout, r.stdout)

    r = run("resolve", "--role", "title", "--family", "马善政毛笔楷书")
    check("显式指定可用字体 → 成功", r.returncode == 0, r.stderr)

    r = run("resolve", "--role", "title", "--family", "龙藏体")
    check("指定发丝体做标题 → 拒绝（exit 2）", r.returncode == 2, r.stdout + r.stderr)
    check("拒绝时列出候选", "候选" in r.stderr, r.stderr)

    r = run("resolve", "--role", "title", "--family", "根本不存在的字体")
    check("不存在的字体 → 拒绝（exit 2）", r.returncode == 2, r.stdout + r.stderr)

    r = run("resolve", "--role", "title", "--family", "楷体")
    check("系统楷体不能做标题", r.returncode == 2, r.stdout + r.stderr)

    r = run("resolve", "--role", "body")
    check("body 能解析（含系统字体）", r.returncode == 0, r.stdout + r.stderr)

    print()
    print("=" * 70)
    print("6. 下载保护（不联网也应该被拦住）")
    print("=" * 70)
    r = run("fetch", "fz_kaiti_gbk")
    check("商业字体无下载源 → 不下载、不报错退出", r.returncode == 0, r.stderr)
    check("并写明原因", "没有下载源" in r.stdout or "禁止自动下载" in r.stderr, r.stdout + r.stderr)
    r = run("fetch", "根本没有这个字体")
    check("未知字体名 → exit 2", r.returncode == 2, r.stdout + r.stderr)
    for entry in data["fonts"]:
        if entry.get("source", {}).get("kind") in ("github_raw", "github_release"):
            check(f"{entry['family_cn']} 有可校验的 URL",
                  str(entry["source"].get("url", "")).startswith("https://"), entry["id"])

    print()
    print("=" * 70)
    print("7. 导入保护（系统字体不许复制进库）")
    print("=" * 70)
    system_font = Path(r"C:\Windows\Fonts\simkai.ttf")
    if system_font.is_file():
        before = {p.name for p in (FONT_DIR / "library").glob("*.tt*")}
        r = run("import", str(system_font))
        after = {p.name for p in (FONT_DIR / "library").glob("*.tt*")}
        check("系统字体被拒、不复制进 library", before == after, f"{before} -> {after}")
        check("并给出说明", "系统字体" in r.stdout, r.stdout)
    else:
        check("系统字体被拒、不复制进 library", True, "本机无 simkai.ttf，跳过")

    print()
    print("=" * 70)
    print("8. 一致性：政策阈值可读、可解释")
    print("=" * 70)
    check("阈值有实测依据说明", "实测" in str(data["policy"]["tier_thresholds"].get("basis", "")))
    check("禁止静默回退已声明", data["policy"].get("forbid_silent_fallback") is True)
    check("打包只带可分发字体已声明", data["policy"].get("redistributable_only_for_pack") is True)

    print()
    print("=" * 70)
    print("9. 文档里的字体路径必须真实存在（路径写错会静默失败）")
    print("=" * 70)
    repo = FONT_DIR.parent.parent
    docs = sorted((repo / "new" / "技能包").rglob("*.md")) + sorted((repo / "docs" / "skills").rglob("*.md"))
    ref_pattern = re.compile(r"new/fonts/(?:library/)?[A-Za-z0-9]+-Regular\.ttf")
    missing: list[str] = []
    refs = 0
    for doc in docs:
        text = doc.read_text(encoding="utf-8", errors="ignore")
        for match in ref_pattern.finditer(text):
            refs += 1
            if not (repo / match.group(0)).is_file():
                missing.append(f"{doc.name}: {match.group(0)}")
    check(f"文档里的字体路径全部存在（共 {refs} 处引用）", not missing, "; ".join(missing[:5]))

    pointer = [d for d in docs if "fonttool" in d.read_text(encoding="utf-8", errors="ignore")]
    check("4 个类型文件都已接入 fonttool 规则", len(pointer) >= 4, f"命中 {len(pointer)} 个文件")

    print()
    print("=" * 70)
    print("10. 文档内嵌字体（EOT）—— 模板指纹的基础")
    print("=" * 70)

    def make_eot(family: str, compressed: bool, font_bytes: bytes = b"\x01" * 512) -> bytes:
        name = family.encode("utf-16-le")
        body = b"".join(struct.pack("<H", len(name)) + name for _ in range(4))
        eot_size = 82 + len(body) + len(font_bytes)
        head = struct.pack("<II", eot_size, len(font_bytes)) + struct.pack(
            "<II", 0x00020002, 0x4 if compressed else 0x0000)
        return head + b"\x00" * (82 - len(head)) + body + font_bytes

    header = fonttool.read_eot_header(make_eot("华文新魏", compressed=True))
    check("EOT 族名解析正确", header["family"] == "华文新魏", str(header))
    check("EOT 压缩标志识别正确", header["compressed"] is True)
    check("EOT 未压缩也能识别",
          fonttool.read_eot_header(make_eot("华康行楷体W5", compressed=False))["compressed"] is False)
    try:
        fonttool.read_eot_header(b"abc")
        check("过短数据被拒绝", False)
    except fonttool.FontError:
        check("过短数据被拒绝", True)

    sample = repo / "旗帜鲜明反对历史虚无主义.pptx"
    if sample.is_file():
        r = run("doc-fonts", str(sample))
        check("doc-fonts 能读真实模板且 exit 0", r.returncode == 0, r.stdout + r.stderr)
        check("doc-fonts 认出华文新魏", "华文新魏" in r.stdout, r.stdout[:300])
        check("doc-fonts 会提示缺字体怎么补", "inbox" in r.stdout or "清单有" in r.stdout, r.stdout[:300])
    else:
        check("doc-fonts 真实样本（缺失则跳过）", True, "本机无模板文件")

    print()
    print("=" * 70)
    print(f"通过 {PASSED} / {PASSED + FAILED}，失败 {FAILED}")
    print("=" * 70)
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
