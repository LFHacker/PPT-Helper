#!/usr/bin/env python3
"""把成品压成「邮件版」：只重编码 ppt/media 里的图片，其余条目原样搬。

为什么需要：阿里云 DirectMail 对单封邮件约 8MB 上限（实测 11.58MB 被 557 拒收、
5.45MB 通过），而原稿 9.88MB 里 9.91MB 全是图片，没有嵌入字体可拆。

策略：
  · JPEG → 质量 72、去掉 EXIF、渐进式
  · PNG 带 alpha（毛笔字标题图）→ optimize + 调色板量化到 ≤128 色，保住透明
  · PNG 不带 alpha 且较大 → 转 JPEG 质量 78
  · SVG 与其它条目一字不动
压缩后回读校验：页数、媒体条目数、能否被 python-pptx 正常打开。
"""
from __future__ import annotations

import io
import shutil
import sys
import zipfile
from pathlib import Path

from PIL import Image

JPEG_Q = 72
PNG_COLORS = 128


def reencode(name: str, data: bytes) -> tuple[bytes, str | None]:
    """返回 (新数据, 说明)。说明为 None 表示原样保留。"""
    low = name.lower()
    if low.endswith((".svg", ".xml", ".emf", ".wmf")):
        return data, None
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
    except Exception:
        return data, None

    orig = len(data)
    out = io.BytesIO()

    if low.endswith((".jpg", ".jpeg")):
        im.convert("RGB").save(out, "JPEG", quality=JPEG_Q, optimize=True,
                               progressive=True)
        new = out.getvalue()
        if len(new) >= orig:
            return data, None
        return new, f"jpeg q{JPEG_Q} {orig//1024}→{len(new)//1024}KB"

    if low.endswith(".png"):
        has_alpha = im.mode in ("RGBA", "LA", "P") and (
            im.mode != "P" or "transparency" in im.info)
        if has_alpha:
            # 保透明：调色板量化（毛笔字是单色 + 抗锯齿，量化损失不可见）
            rgba = im.convert("RGBA")
            q = rgba.convert("RGB").quantize(colors=PNG_COLORS, method=Image.MEDIANCUT)
            alpha = rgba.getchannel("A")
            q = q.convert("RGBA")
            q.putalpha(alpha)
            q.save(out, "PNG", optimize=True)
            new = out.getvalue()
            if len(new) >= orig:
                # 量化没收益就退回原图
                return data, None
            return new, f"png+q{PNG_COLORS} {orig//1024}→{len(new)//1024}KB"
        # 不透明大图转 JPEG
        if orig > 200 * 1024:
            im.convert("RGB").save(out, "JPEG", quality=78, optimize=True)
            new = out.getvalue()
            if len(new) < orig:
                return new, f"png→jpeg {orig//1024}→{len(new)//1024}KB"
        im.save(out, "PNG", optimize=True)
        new = out.getvalue()
        if len(new) >= orig:
            return data, None
        return new, f"png opt {orig//1024}→{len(new)//1024}KB"

    return data, None


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) < 3:
        print("用法: python shrink_for_email.py <源.pptx> <目标.pptx>")
        return 1
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    if not src.is_file():
        print(f"找不到 {src}")
        return 1

    before = src.stat().st_size
    changes = []
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename.startswith("ppt/media/"):
                new, note = reencode(item.filename, data)
                if note:
                    changes.append((item.filename.split("/")[-1], note))
                data = new
            zout.writestr(item, data)

    after = dst.stat().st_size
    print(f"原稿 {before/1024/1024:.2f} MB → 邮件版 {after/1024/1024:.2f} MB"
          f"（省 {(before-after)/1024/1024:.2f} MB）")
    print(f"重编码 {len(changes)} 个媒体文件：")
    for name, note in changes[:14]:
        print(f"  {name:<16} {note}")

    # 回读校验
    from pptx import Presentation
    a = Presentation(str(src))
    b = Presentation(str(dst))
    print(f"\n校验：页数 {len(a.slides)} → {len(b.slides)}"
          f"　{'一致' if len(a.slides) == len(b.slides) else '★不一致'}")
    with zipfile.ZipFile(dst) as z:
        names_a = {i.filename for i in zipfile.ZipFile(src).infolist()}
        names_b = {i.filename for i in z.infolist()}
    print(f"校验：条目 {len(names_a)} → {len(names_b)}　"
          f"{'一致' if names_a == names_b else '★不一致：' + str(names_a ^ names_b)[:120]}")

    ok = after < 8 * 1024 * 1024 and len(a.slides) == len(b.slides) and names_a == names_b
    print(f"\n{'可以发邮件（<8MB 且结构一致）' if ok else '★不建议直接发：见上面校验'}")
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())