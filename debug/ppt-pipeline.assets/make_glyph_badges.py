#!/usr/bin/env python3
"""make_glyph_badges —— 生成"单字徽标"作为点卡片的图标回退。

为什么需要它：`point_cards` 配方要求每个点都有画面（小图或图标）。
实拍常常不够（银针、药箱、悬赏令这类根本搜不到），若无图标回退，
agent 只能二选一：留空（变成"光文字"）或拿错图（比留空更糟）。

单字徽标是中文设计里本来的做法（印章 / 圆徽），不是"凑合画个图标"：
一个红圈 + 一个楷体字（密 / 山 / 马 / 火 …），与红金模板同语言，2%~12% 版面刚好。

产出：透明背景 PNG（每字一张）+ 一张样张 JPG 供人眼验收。
约定：接进 `image_sources.json` 时 provider 写 `icon/glyph`，
门禁认它"落实了图位"但**不计入照片使用率**（见 图片用法配方.md §四）。

用法：
    python make_glyph_badges.py --chars 密山马火针药刀书门碑路 --out <dir> [--size 256] [--color 8C1C13]
"""

from __future__ import annotations

import argparse

def _sys_dir(name: str, env: str = "WINDIR") -> Path:
    """Windows 系统目录：一律从环境变量取，拿不到才用 %SystemDrive% 拼。"""
    root = os.environ.get(env) or os.environ.get("SystemRoot")
    if not root:
        root = str(os.environ.get("SystemDrive", "C:")) + "\\Windows"
    return Path(root) / name
import os
import sys
from pathlib import Path

FONT_CANDIDATES = [
    _sys_dir("Fonts") / "simkai.ttf",                    # 楷体（系统）
    _sys_dir("Fonts") / "FZKTK--GBK1-0.ttf",             # 方正楷体 GBK（若已装到 fonts 目录）
    Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData/Local")))
         / "Microsoft/Windows/Fonts/fz_kaiti_gbk.ttf",
    _sys_dir("Fonts") / "simfang.ttf",                   # 兜底：仿宋
]


def pick_font() -> Path | None:
    for p in FONT_CANDIDATES:
        if p.is_file():
            return p
    return None


def make_badge(ch: str, size: int, color: tuple[int, int, int], font_path: Path) -> "object":
    from PIL import Image, ImageDraw, ImageFont

    ss = 4                                   # 超采样，边缘才干净
    W = size * ss
    img = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    pad = int(W * 0.06)
    ring = max(2 * ss, int(W * 0.018))
    d.ellipse((pad, pad, W - pad, W - pad), outline=color + (255,), width=ring)
    # 内圈细线（中医/印章感），只画一半透明度
    inner = pad + int(W * 0.055)
    d.ellipse((inner, inner, W - inner, W - inner), outline=color + (110,), width=max(ss, ring // 2))
    # 字
    fsize = int(W * 0.46)
    try:
        font = ImageFont.truetype(str(font_path), fsize)
    except Exception:
        font = ImageFont.load_default()
    bbox = d.textbbox((0, 0), ch, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    d.text(((W - tw) / 2 - bbox[0], (W - th) / 2 - bbox[1]), ch, font=font, fill=color + (255,))
    return img.resize((size, size), Image.LANCZOS)


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser(description="生成单字徽标（图标回退）")
    ap.add_argument("--chars", required=True, help="要生成的字，如 密山马火针药刀书")
    ap.add_argument("--out", required=True)
    ap.add_argument("--size", type=int, default=256)
    ap.add_argument("--color", default="8C1C13", help="徽标颜色（hex，默认庄重红）")
    a = ap.parse_args(argv)

    font = pick_font()
    if font is None:
        print("✗ 找不到可用的中文字体（试过系统楷体/仿宋/方正楷体）", file=sys.stderr)
        return 3
    color = tuple(int(a.color[i:i + 2], 16) for i in (0, 2, 4))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    chars = [c for c in a.chars if not c.isspace()]
    made = []
    for ch in chars:
        img = make_badge(ch, a.size, color, font)
        p = out / f"glyph_{ch}.png"
        img.save(p)
        made.append((ch, p))
    print(f"用字体：{font.name}  生成 {len(made)} 个徽标 → {out}")

    # 样张（人眼验收）
    from PIL import Image
    cols = min(6, len(made)) or 1
    rows = (len(made) + cols - 1) // cols
    cell = a.size + 24
    sheet = Image.new("RGB", (cols * cell, rows * cell), (250, 247, 242))
    for idx, (_ch, p) in enumerate(made):
        im = Image.open(p).convert("RGBA")
        sheet.paste(im, ((idx % cols) * cell + 12, (idx // cols) * cell + 12), im)
    sheet_path = out / "徽标样张.jpg"
    sheet.convert("RGB").save(sheet_path, quality=92)
    print(f"样张：{sheet_path}（自己看一眼：字是否居中、圈是否匀、2%~12% 版面时是否还认得）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
