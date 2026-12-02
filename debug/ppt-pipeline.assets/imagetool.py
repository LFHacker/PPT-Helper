#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""imagetool.py —— PPT 图片处理工具集

设计：**A + C 组合**
  A 层（单一 action）：每个动作只干一件事，参数明确、结果可断言，方便被门禁调用。
  C 层（配方 recipe）：把多个 action 串成"一张图从原片到能落版"的完整流水，
                       配方名对应 image_plan 的 role（cover / section / content / ending）。

位置：C:\\0.Computer\\ppt-helper\\imagelab\\   （开发沙盒，**不进技能包**）

铁律
  1. **绝不覆盖原图**。默认输出到 <原图目录>\\_processed\\；若 --out 指向原图则拒绝执行。
  2. 每个动作都回一份 JSON（含输出路径、尺寸、以及可断言的 facts），便于自动测试。
  3. 处理不了的（如没装 rembg 的 AI 抠图）**明确报错**，不静默降级。

用法
  python imagetool.py actions                 # 列出全部动作
  python imagetool.py <action> --src a.jpg [--out b.png] [--参数 ...]
  python imagetool.py recipe full_bleed --src a.jpg
"""
from __future__ import annotations

import argparse
import json
import math
import sys

# control-console encoding guard: Windows default is GBK, printing checked-mark/Chinese
# raises UnicodeEncodeError and kills the gate even on a pass. Keep ASCII-safe fallback.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from pathlib import Path

try:
    import cv2
except ImportError:                      # 缺依赖时给一句能照做的提示，而不是堆栈
    raise SystemExit("imagetool 需要 opencv-python：python -m pip install opencv-python")
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

VERSION = "0.2.0"
MIN_DIM, MAX_DIM = 64, 4096      # 输出尺寸硬边界（护栏一）
MAX_UPSCALE = 1.2                 # 通用放大上限（护栏二）
# 铺满/适配类属于"排版需要"，天然会放大一点，给更大的口子；但仍要记录倍数
UPSCALE_BY_ACTION = {"cover": 1.5, "contain": 1.5, "framefit": 1.5}

# 这些动作"烤像素"只能算备胎：PPT 里有原生形状效果，写进 pptx 才是对的
# （2026-12-01 用户实测："这不是发光，是一个重叠的矩形框" —— 他说得对）
NATIVE_HINT = {
    "glow":       "effects.py apply --effect glow",
    "shadow":     "effects.py apply --effect shadow",
    "shadowlong": "effects.py apply --effect shadow（长投影用大 dist 近似）",
    "reflection": "effects.py apply --effect reflection",
    "card3d":     "effects.py apply --effect threeD（或 3D 旋转 + shadow 组合）",
}
RESAMPLE = {"nearest": Image.NEAREST, "bilinear": Image.BILINEAR,
            "bicubic": Image.BICUBIC, "lanczos": Image.LANCZOS}
PROCESSED = "_processed"


# ---------------------------------------------------------------- 基础设施
class ToolError(RuntimeError):
    pass


def load(src: Path) -> Image.Image:
    if not src.is_file():
        raise ToolError(f"找不到图：{src}")
    im = Image.open(src)
    return ImageOps.exif_transpose(im)


def luma(im: Image.Image) -> float:
    g = np.asarray(im.convert("L"), dtype=np.float32)
    return float(g.mean())


def to_np(im: Image.Image) -> np.ndarray:
    return np.asarray(im)


def from_np(a: np.ndarray) -> Image.Image:
    a = np.clip(a, 0, 255).astype(np.uint8)
    return Image.fromarray(a)


def ensure_alpha(im: Image.Image) -> Image.Image:
    return im.convert("RGBA") if im.mode != "RGBA" else im


def alpha_bbox(im: Image.Image):
    if im.mode != "RGBA":
        return None
    a = np.asarray(im)[:, :, 3]
    ys, xs = np.where(a > 8)
    if len(xs) == 0:
        return None
    return [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]


def out_path(src: Path, out: str | None, action: str, suffix: str = ".png") -> Path:
    if out:
        p = Path(out)
    else:
        d = src.parent / PROCESSED
        d.mkdir(parents=True, exist_ok=True)
        p = d / f"{src.stem}__{action}{suffix}"
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.resolve() == src.resolve():
        raise ToolError("输出路径等于原图路径 —— 拒绝覆盖原图（铁律 1）")
    return p


def save(im: Image.Image, p: Path, quality: int = 92) -> Path:
    ext = p.suffix.lower()
    if ext in (".jpg", ".jpeg"):
        im.convert("RGB").save(p, "JPEG", quality=quality, subsampling=1)
    elif ext == ".webp":
        im.save(p, "WEBP", quality=quality)
    else:
        im.save(p, "PNG")
    return p


def guard_size(action: str, w, h, src_im: Image.Image | None = None) -> float:
    """护栏：尺寸越界或要求放大，一律拒绝出图。

    来历：调用方给 --width 20 就产出 20×1080；给 2680 就把 1151px 的窗口放大到 2680。
    工具不能因为参数离谱就照做 —— 离谱本身就是错。
    """
    for v, name in ((w, "宽"), (h, "高")):
        if v is None:
            continue
        v = int(v)
        if v < MIN_DIM or v > MAX_DIM:
            raise ToolError(f"{action}：输出{name} {v}px 超出允许范围 {MIN_DIM}~{MAX_DIM}px，拒绝产出")
    if src_im is None:
        return 1.0
    allow = UPSCALE_BY_ACTION.get(action, MAX_UPSCALE)
    factor = max(int(w or 0) / src_im.width, int(h or 0) / src_im.height)
    if factor > allow:
        raise ToolError(
            f"{action}：会把图放大到 {w}×{h}（源图 {src_im.width}×{src_im.height}，"
            f"放大 {factor:.2f} 倍，上限 {allow} 倍）—— 拒绝放大；"
            f"要放大请显式用 todpi / 先换高清原图")
    return factor


def result(action: str, src: Path, p: Path, im: Image.Image, facts: dict | None = None,
           effected: bool = True, reason: str = "") -> dict:
    """统一返回。effected=False 表示"这次没产生该动作应有的效果"，并给出 reason。

    来历：去纯色边在正常照片上什么都没裁，却照样返回 ok —— 调用方以为处理过了。
    这和 3.5 那条"没跑 ≠ 通过"是同一个病。
    """
    d = {"ok": True, "action": action, "src": str(src), "out": str(p),
         "effected": effected, "reason": reason,
         "src_size": list(Image.open(src).size) if src.is_file() else None,
         "out_size": list(im.size), "mode": im.mode,
         "bytes": p.stat().st_size if p.is_file() else None,
         "luma": round(luma(im), 2), "alpha_bbox": alpha_bbox(im)}
    if facts:
        d["facts"] = facts
    if action in NATIVE_HINT:
        # 像素版只是备胎：告诉调用方"这个效果应该写进 pptx，而不是烤进图里"
        d["pixel_backup_only"] = True
        d["native_effect"] = NATIVE_HINT[action]
    return d


def rgb(hexs: str):
    hexs = hexs.lstrip("#")
    return tuple(int(hexs[i:i + 2], 16) for i in (0, 2, 4))


# ---------------------------------------------------------------- 一、取材核查
def act_probe(a, src, im):
    exif = Image.open(src).getexif()
    orient = exif.get(274) if exif else None
    return {"ok": True, "action": "probe", "src": str(src), "size": list(im.size),
            "mode": im.mode, "format": Image.open(src).format,
            "bytes": src.stat().st_size,
            "has_alpha": im.mode in ("RGBA", "LA", "P"),
            "exif_orientation": orient,
            "aspect": round(im.size[0] / im.size[1], 4),
            "luma": round(luma(im), 2),
            "luma_std": round(float(np.asarray(im.convert("L"), dtype=np.float32).std()), 2),
            "megapixels": round(im.size[0] * im.size[1] / 1e6, 2)}


def _dhash(im: Image.Image, size: int = 8) -> int:
    g = im.convert("L").resize((size + 1, size), Image.LANCZOS)
    a = np.asarray(g, dtype=np.int16)
    bits = (a[:, 1:] > a[:, :-1]).flatten()
    v = 0
    for b in bits:
        v = (v << 1) | int(b)
    return v


def _phash(im: Image.Image, size: int = 8) -> int:
    g = im.convert("L").resize((32, 32), Image.LANCZOS)
    a = np.asarray(g, dtype=np.float32)
    dct = cv2.dct(a)
    low = dct[:size, :size].flatten()
    med = np.median(low[1:])
    bits = (low > med).astype(int)
    v = 0
    for b in bits:
        v = (v << 1) | int(b)
    return v


def act_phash(a, src, im):
    return {"ok": True, "action": "phash", "src": str(src), "dhash": f"{_dhash(im):016x}",
            "phash": f"{_phash(im):016x}", "size": list(im.size)}


def act_subject(a, src, im):
    """粗判主体重心：灰度梯度能量加权重心（不需要模型）。"""
    g = np.asarray(im.convert("L").resize((320, 320)), dtype=np.float32)
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)
    e = np.sqrt(gx * gx + gy * gy)
    e = cv2.GaussianBlur(e, (0, 0), 9)
    tot = float(e.sum()) or 1.0
    ys, xs = np.mgrid[0:e.shape[0], 0:e.shape[1]]
    cx = float((e * xs).sum() / tot) / e.shape[1]
    cy = float((e * ys).sum() / tot) / e.shape[0]
    return {"ok": True, "action": "subject", "src": str(src), "cx": round(cx, 3), "cy": round(cy, 3),
            "where": ("中" if 0.33 < cx < 0.67 else ("左" if cx <= 0.33 else "右")) +
                     ("中" if 0.33 < cy < 0.67 else ("上" if cy <= 0.33 else "下"))}


# ---------------------------------------------------------------- 二、几何
def _resize_to(im, w=None, h=None, percent=None, resample="lanczos"):
    rs = RESAMPLE[resample]
    if percent:
        return im.resize((max(1, int(im.width * percent / 100)),
                          max(1, int(im.height * percent / 100))), rs)
    if w and h:
        return im.resize((w, h), rs)
    if w:
        return im.resize((w, max(1, round(im.height * w / im.width))), rs)
    if h:
        return im.resize((max(1, round(im.width * h / im.height)), h), rs)
    raise ToolError("scale 需要 --width / --height / --percent 之一")


def act_scale(a, src, im):
    if a.percent:
        tw, th = int(im.width * a.percent / 100), int(im.height * a.percent / 100)
    elif a.width and a.height:
        tw, th = a.width, a.height
    elif a.width:
        tw, th = a.width, round(im.height * a.width / im.width)
    elif a.height:
        tw, th = round(im.width * a.height / im.height), a.height
    else:
        tw = th = None
    if tw:
        guard_size("scale", tw, th, im)
    out = _resize_to(im, a.width, a.height, a.percent, a.resample)
    p = save(out, out_path(src, a.out, "scale", Path(src).suffix or ".png"))
    return result("scale", src, p, out, {"factor": round(out.width / im.width, 4)})


def _cover_crop(im, w, h, anchor="center"):
    target = w / h
    cur = im.width / im.height
    if cur > target:
        nw = int(im.height * target)
        if anchor in ("left",):
            x0 = 0
        elif anchor in ("right",):
            x0 = im.width - nw
        else:
            x0 = (im.width - nw) // 2
        box = (x0, 0, x0 + nw, im.height)
    else:
        nh = int(im.width / target)
        if anchor == "top":
            y0 = 0
        elif anchor == "bottom":
            y0 = im.height - nh
        else:
            y0 = (im.height - nh) // 2
        box = (0, y0, im.width, y0 + nh)
    return im.crop(box).resize((w, h), Image.LANCZOS), box


def act_cover(a, src, im):
    up = guard_size("cover", a.width, a.height, im)
    out, box = _cover_crop(im, a.width, a.height, a.anchor)
    p = save(out, out_path(src, a.out, "cover", ".png"))
    return result("cover", src, p, out,
                  {"crop_box": list(box), "upscale": round(up, 3),
                   "cropped_ratio": round(1 - (box[2] - box[0]) * (box[3] - box[1]) / (im.width * im.height), 4)},
                  effected=True,
                  reason=(f"源图偏小，放大了 {up:.2f} 倍" if up > 1.0 else ""))

    


def act_contain(a, src, im):
    up = guard_size("contain", a.width, a.height, im)
    canvas = Image.new("RGBA", (a.width, a.height), rgb(a.bg) + (255,))
    k = min(a.width / im.width, a.height / im.height)
    nw, nh = max(1, int(im.width * k)), max(1, int(im.height * k))
    small = im.resize((nw, nh), Image.LANCZOS).convert("RGBA")
    canvas.alpha_composite(small, ((a.width - nw) // 2, (a.height - nh) // 2))
    p = save(canvas, out_path(src, a.out, "contain", ".png"))
    return result("contain", src, p, canvas, {"scale": round(k, 4)})


def act_facecrop(a, src, im):
    guard_size("facecrop", a.width, a.height, im)
    g = cv2.cvtColor(np.asarray(im.convert("RGB")), cv2.COLOR_RGB2GRAY)
    cas = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    faces = cas.detectMultiScale(g, 1.1, 5, minSize=(max(24, im.width // 20),) * 2)
    found = len(faces) > 0
    if found:
        x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
        m = int(max(w, h) * a.margin)
        cx, cy = x + w // 2, y + h // 2
    else:
        cx, cy = im.width // 2, im.height // 2
    side = int(min(im.width, im.height) * a.zoom)
    left = max(0, min(im.width - side, cx - side // 2))
    top = max(0, min(im.height - side, cy - side // 2))
    out = im.crop((left, top, left + side, top + side)).resize((a.width, a.height), Image.LANCZOS)
    p = save(out, out_path(src, a.out, "facecrop", ".png"))
    return result("facecrop", src, p, out,
                  {"faces": int(len(faces)), "found": found,
                   "box": [int(left), int(top), int(side)], "upscaled": side < a.width},
                  effected=found,
                  reason="" if found else "未检出人脸：已按中心裁切（不是人像裁切）")


def act_rotate(a, src, im):
    out = ensure_alpha(im).rotate(a.angle, expand=True, resample=Image.BICUBIC)
    p = save(out, out_path(src, a.out, "rotate", ".png"))
    return result("rotate", src, p, out, {"angle": a.angle})


def act_trim(a, src, im):
    """去掉四周纯色边（截图、扫描件）。"""
    a_np = np.asarray(im.convert("RGB")).astype(np.int16)
    corner = a_np[0:5, 0:5].reshape(-1, 3).mean(0)
    diff = np.abs(a_np - corner).max(2)
    mask = diff > a.tolerance
    ys, xs = np.where(mask)
    if len(xs) == 0:
        raise ToolError("整张图都是纯色，无法裁边")
    box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
    out = im.crop(box)
    removed = [im.width - out.width, im.height - out.height]
    p = save(out, out_path(src, a.out, "trim", Path(src).suffix or ".png"))
    return result("trim", src, p, out, {"removed": removed},
                  effected=(removed[0] > 0 or removed[1] > 0),
                  reason="" if (removed[0] or removed[1]) else "四边没有可识别的纯色区，未裁切")


def act_unskew(a, src, im):
    pts = [float(x) for x in a.points.split(",")]
    if len(pts) != 8:
        raise ToolError("--points 需要 8 个数：x1,y1,x2,y2,x3,y3,x4,y4（左上、右上、右下、左下）")
    srcp = np.float32(np.array(pts).reshape(4, 2))
    w, h = (a.width, a.height) if a.width and a.height else (
        int(max(np.linalg.norm(srcp[1] - srcp[0]), np.linalg.norm(srcp[2] - srcp[3]))),
        int(max(np.linalg.norm(srcp[3] - srcp[0]), np.linalg.norm(srcp[2] - srcp[1]))))
    dst = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    M = cv2.getPerspectiveTransform(srcp, dst)
    out = Image.fromarray(cv2.warpPerspective(np.asarray(im.convert("RGB")), M, (w, h)))
    p = save(out, out_path(src, a.out, "unskew", ".png"))
    return result("unskew", src, p, out, {"matrix": M.flatten()[:6].tolist()})


def act_skew(a, src, im):
    """把矩形做成"斜放着的一张卡片"（透视 + 轻微旋转）。透明图保留透明。"""
    rgba = ensure_alpha(im)
    w, h = rgba.size
    k = a.amount
    srcp = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    dst = np.float32([[w * k, 0], [w * (1 - k), h * 0.04],
                      [w * (1 - k * 0.4), h], [w * k * 0.4, h * 0.96]])
    M = cv2.getPerspectiveTransform(srcp, dst)
    warped = cv2.warpPerspective(np.asarray(rgba), M, (w, h),
                                 borderMode=cv2.BORDER_CONSTANT,
                                 borderValue=(*rgb(a.bg), 0))
    out = Image.fromarray(warped, "RGBA").rotate(a.rotate, expand=True, resample=Image.BICUBIC,
                                                 fillcolor=(*rgb(a.bg), 0))
    p = save(out, out_path(src, a.out, "skew", ".png"))
    return result("skew", src, p, out, {"amount": k, "rotate": a.rotate})


# ---------------------------------------------------------------- 三、调色
def act_adjust(a, src, im):
    out = im.convert("RGB")
    if a.brightness != 1.0:
        out = ImageEnhance.Brightness(out).enhance(a.brightness)
    if a.contrast != 1.0:
        out = ImageEnhance.Contrast(out).enhance(a.contrast)
    if a.saturation != 1.0:
        out = ImageEnhance.Color(out).enhance(a.saturation)
    if a.sharpness != 1.0:
        out = ImageEnhance.Sharpness(out).enhance(a.sharpness)
    p = save(out, out_path(src, a.out, "adjust", ".png"))
    return result("adjust", src, p, out, {"luma_before": round(luma(im), 2)})


def act_whitebalance(a, src, im):
    arr = np.asarray(im.convert("RGB"), dtype=np.float32)
    means = arr.reshape(-1, 3).mean(0)
    gain = means.mean() / np.maximum(means, 1e-6)
    out = from_np(arr * gain)
    p = save(out, out_path(src, a.out, "whitebalance", ".png"))
    return result("whitebalance", src, p, out, {"gain": [round(float(g), 3) for g in gain]})


def act_autocontrast(a, src, im):
    arr = np.asarray(im.convert("RGB"), dtype=np.float32)
    lo, hi = np.percentile(arr, a.low), np.percentile(arr, a.high)
    if hi - lo < 1e-6:
        raise ToolError("对比度已到极限，无法再拉伸")
    out = from_np((arr - lo) * 255.0 / (hi - lo))
    p = save(out, out_path(src, a.out, "autocontrast", ".png"))
    return result("autocontrast", src, p, out, {"lo": round(float(lo), 1), "hi": round(float(hi), 1)})


def act_clahe(a, src, im):
    """局部对比增强：只在 LAB 的 L 通道上做，色相饱和度原样保留。

    旧实现直接转灰度再转回 RGB —— 等于把照片变成黑白，用户一眼就该看出不对。
    """
    lab = cv2.cvtColor(np.asarray(im.convert("RGB")), cv2.COLOR_RGB2LAB)
    l, aa, bb = cv2.split(lab)
    l2 = cv2.createCLAHE(clipLimit=a.clip, tileGridSize=(a.tile, a.tile)).apply(l)
    out = Image.fromarray(cv2.cvtColor(cv2.merge([l2, aa, bb]), cv2.COLOR_LAB2RGB))
    p = save(out, out_path(src, a.out, "clahe", ".png"))
    return result("clahe", src, p, out, {"clip": a.clip, "channel": "LAB-L"})


def act_curve(a, src, im):
    lut = np.array([((i / 255.0) ** (1.0 / a.gamma)) * 255 for i in range(256)]).astype(np.uint8)
    out = Image.fromarray(cv2.LUT(np.asarray(im.convert("RGB")), lut))
    p = save(out, out_path(src, a.out, "curve", ".png"))
    return result("curve", src, p, out, {"gamma": a.gamma})


def act_duotone(a, src, im):
    dark, light = np.array(rgb(a.dark), np.float32), np.array(rgb(a.light), np.float32)
    g = np.asarray(im.convert("L"), dtype=np.float32) / 255.0
    arr = dark[None, None, :] * (1 - g[:, :, None]) + light[None, None, :] * g[:, :, None]
    out = from_np(arr)
    p = save(out, out_path(src, a.out, "duotone", ".png"))
    return result("duotone", src, p, out, {"dark": a.dark, "light": a.light})


def act_mono(a, src, im):
    tint = np.array(rgb(a.tint), np.float32) / 255.0
    tint = tint / max(tint.max(), 1e-6)          # 归一化：只染色相，不压亮度
    g = np.asarray(im.convert("L"), dtype=np.float32) / 255.0
    arr = np.stack([g * tint[0], g * tint[1], g * tint[2]], -1) * 255.0
    out = from_np(arr)
    p = save(out, out_path(src, a.out, "mono", ".png"))
    return result("mono", src, p, out, {"tint": a.tint})


def act_vignette(a, src, im):
    arr = np.asarray(im.convert("RGB"), dtype=np.float32)
    h, w = arr.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    cx, cy = w / 2, h / 2
    r = np.sqrt(((xx - cx) / cx) ** 2 + ((yy - cy) / cy) ** 2)
    m = np.clip(1 - a.strength * np.clip((r - a.start) / max(1e-6, (1.42 - a.start)), 0, 1), 0, 1)
    out = from_np(arr * m[:, :, None])
    p = save(out, out_path(src, a.out, "vignette", ".png"))
    return result("vignette", src, p, out, {"strength": a.strength})


def act_colormatch(a, src, im):
    ref = np.asarray(load(Path(a.ref).resolve()).convert("RGB").resize(im.size), dtype=np.float32)
    tgt = np.asarray(im.convert("RGB"), dtype=np.float32)
    for c in range(3):
        rs, rt = ref[:, :, c].std(), tgt[:, :, c].std()
        ms, mt = ref[:, :, c].mean(), tgt[:, :, c].mean()
        if rt > 1e-6:
            tgt[:, :, c] = (tgt[:, :, c] - mt) * (rs / rt) + ms
    out = from_np(tgt)
    p = save(out, out_path(src, a.out, "colormatch", ".png"))
    return result("colormatch", src, p, out, {"ref": a.ref})


def act_dodge(a, src, im):
    """局部提亮/压暗：给一个矩形（或 --bottom 整条底部）。"""
    arr = np.asarray(im.convert("RGB"), dtype=np.float32)
    h, w = arr.shape[:2]
    m = np.zeros((h, w), np.float32)
    if a.region:
        x, y, rw, rh = [int(v) for v in a.region.split(",")]
        m[max(0, y):min(h, y + rh), max(0, x):min(w, x + rw)] = 1.0
    elif a.bottom > 0:
        m[h - int(h * a.bottom):, :] = 1.0
    else:
        m[:] = 1.0
    factor = max(0.0, 1.0 + a.factor)
    arr = arr * (1 - m[:, :, None]) + arr * factor * m[:, :, None]
    out = from_np(arr)
    p = save(out, out_path(src, a.out, "dodge", ".png"))
    return result("dodge", src, p, out, {"factor": a.factor, "luma_before": round(luma(im), 2)})


# ---------------------------------------------------------------- 四、去背与蒙版
def act_chromakey(a, src, im):
    arr = np.asarray(im.convert("RGB"))
    hsv = cv2.cvtColor(arr, cv2.COLOR_RGB2HSV)
    target = cv2.cvtColor(np.uint8([[rgb(a.color)]]), cv2.COLOR_RGB2HSV)[0, 0]
    dh = np.minimum(np.abs(hsv[:, :, 0].astype(int) - int(target[0])), 180 - np.abs(hsv[:, :, 0].astype(int) - int(target[0])))
    mask = (dh <= a.tol) & (np.abs(hsv[:, :, 1].astype(int) - int(target[1])) <= 80) & \
           (np.abs(hsv[:, :, 2].astype(int) - int(target[2])) <= 90)
    alpha = np.where(mask, 0, 255).astype(np.uint8)
    if a.edge > 0:
        # 抠白底必留一圈浅色毛边：按 --edge 像素向内收一点
        alpha = cv2.erode(alpha, np.ones((a.edge * 2 + 1, a.edge * 2 + 1), np.uint8))
    rgba = np.dstack([arr, alpha])
    out = Image.fromarray(rgba, "RGBA")
    p = save(out, out_path(src, a.out, "chromakey", ".png"))
    keep = float((alpha > 0).mean())
    ok = 0.005 < keep < 0.995
    return result("chromakey", src, p, out, {"kept_ratio": round(keep, 4)}, effected=ok,
                  reason="" if ok else ("整张都被当成背景" if keep <= 0.005 else "几乎没抠掉任何背景"))


def act_grabcut(a, src, im):
    arr = np.asarray(im.convert("RGB"))
    rect = [int(v) for v in a.rect.split(",")] if a.rect else None
    if not rect or len(rect) != 4:
        raise ToolError("grabcut 需要 --rect x,y,w,h（框住主体）")
    mask = np.zeros(arr.shape[:2], np.uint8)
    bgd, fgd = np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64)
    cv2.grabCut(arr, mask, tuple(rect), bgd, fgd, a.iters, cv2.GC_INIT_WITH_RECT)
    keep = np.isin(mask, [cv2.GC_FGD, cv2.GC_PR_FGD]).astype(np.uint8) * 255
    # GrabCut 对"大面积纯色背景"经常把背景判成前景（实测白底图抠完还是白底），
    # 这里再用四角颜色兜一刀：与角落颜色接近的像素一律当背景。
    corner = arr[0:6, 0:6].reshape(-1, 3).mean(0)
    dist = np.abs(arr.astype(np.float32) - corner).max(2)
    keep[dist < a.bg_tol] = 0
    out = Image.fromarray(np.dstack([arr, keep]), "RGBA")
    p = save(out, out_path(src, a.out, "grabcut", ".png"))
    return result("grabcut", src, p, out, {"kept_ratio": round(float((keep > 0).mean()), 4)})


def act_feather(a, src, im):
    rgba = ensure_alpha(im)
    alpha = np.asarray(rgba)[:, :, 3]
    k = max(1, int(a.radius))
    alpha = cv2.GaussianBlur(alpha, (k * 2 + 1, k * 2 + 1), a.radius / 2)
    arr = np.asarray(rgba).copy()
    arr[:, :, 3] = alpha
    out = Image.fromarray(arr, "RGBA")
    p = save(out, out_path(src, a.out, "feather", ".png"))
    return result("feather", src, p, out, {"radius": a.radius})


def _apply_alpha(im: Image.Image, alpha: np.ndarray) -> Image.Image:
    rgba = ensure_alpha(im).copy()
    arr = np.asarray(rgba).copy()
    arr[:, :, 3] = np.clip(alpha * 255, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


def act_maskgrad(a, src, im):
    h, w = im.height, im.width
    # 语义：--direction 指"哪一端是 a_from"，另一端是 a_to
    if a.direction in ("top", "bottom"):
        t = np.linspace(0, 1, h)[:, None]
        if a.direction == "top":
            t = 1 - t
        t = np.clip(t, 0, 1) ** a.power
        alpha = np.repeat(a.a_from + (a.a_to - a.a_from) * t, w, 1)
    else:
        t = np.linspace(0, 1, w)[None, :]
        if a.direction == "left":
            t = 1 - t
        t = np.clip(t, 0, 1) ** a.power
        alpha = np.repeat(a.a_from + (a.a_to - a.a_from) * t, h, 0)
    out = _apply_alpha(im, alpha)
    p = save(out, out_path(src, a.out, "maskgrad", ".png"))
    return result("maskgrad", src, p, out, {"direction": a.direction, "a_from": a.a_from, "a_to": a.a_to})


def act_maskradial(a, src, im):
    h, w = im.height, im.width
    yy, xx = np.mgrid[0:h, 0:w]
    cx, cy = a.cx * w, a.cy * h
    r = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / (min(w, h) * a.radius)
    alpha = np.clip(1 - (r - 1) / max(1e-6, a.soft), 0, 1)
    out = _apply_alpha(im, alpha)
    p = save(out, out_path(src, a.out, "maskradial", ".png"))
    return result("maskradial", src, p, out, {"radius": a.radius})


def act_maskshape(a, src, im):
    m = Image.new("L", im.size, 0)
    d = ImageDraw.Draw(m)
    if a.shape == "circle":
        d.ellipse([0, 0, im.width - 1, im.height - 1], fill=255)
    elif a.shape == "rounded":
        d.rounded_rectangle([0, 0, im.width - 1, im.height - 1], radius=int(a.radius), fill=255)
    else:
        d.rectangle([0, 0, im.width - 1, im.height - 1], fill=255)
    src_a = np.asarray(ensure_alpha(im).getchannel("A"), np.float32) / 255.0
    out = _apply_alpha(im, src_a * (np.asarray(m, np.float32) / 255))
    p = save(out, out_path(src, a.out, "maskshape", ".png"))
    return result("maskshape", src, p, out, {"shape": a.shape})


# ---------------------------------------------------------------- 五、文字可读性
def _region_arr(im, region):
    arr = np.asarray(im.convert("RGB"), dtype=np.float32)
    if region:
        x, y, w, h = [int(v) for v in region.split(",")]
        arr = arr[y:y + h, x:x + w]
    return arr


def _rel_lum(rgbv):
    c = np.array(rgbv, np.float32) / 255.0
    c = np.where(c <= 0.03928, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return float(0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2])


def _contrast(c1, c2):
    l1, l2 = _rel_lum(c1), _rel_lum(c2)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def act_contrastcheck(a, src, im):
    arr = _region_arr(im, a.region)
    bg = arr.reshape(-1, 3).mean(0)
    ratio = _contrast(rgb(a.text), bg)
    need = a.large and 3.0 or 4.5
    return {"ok": True, "action": "contrastcheck", "src": str(src), "bg_rgb": [int(v) for v in bg],
            "text": a.text, "ratio": round(ratio, 2), "need": need, "ok": ratio >= need}


def act_scrim(a, src, im):
    arr = np.asarray(im.convert("RGB"), dtype=np.float32)
    col = np.array(rgb(a.color), np.float32)
    out = from_np(arr * (1 - a.alpha) + col * a.alpha)
    p = save(out, out_path(src, a.out, "scrim", ".png"))
    return result("scrim", src, p, out, {"alpha": a.alpha, "luma_before": round(luma(im), 2)})


def act_scrimgrad(a, src, im):
    arr = np.asarray(im.convert("RGB"), dtype=np.float32)
    h, w = arr.shape[:2]
    if a.direction in ("top", "bottom"):
        t = np.linspace(0, 1, h)[:, None]
        if a.direction == "top":
            t = 1 - t
        t = np.clip(t, 0, 1) ** a.power
        m = np.repeat(a.a_from + (a.a_to - a.a_from) * t, w, 1)
    else:
        t = np.linspace(0, 1, w)[None, :]
        if a.direction == "left":
            t = 1 - t
        t = np.clip(t, 0, 1) ** a.power
        m = np.repeat(a.a_from + (a.a_to - a.a_from) * t, h, 0)
    col = np.array(rgb(a.color), np.float32)
    out = from_np(arr * (1 - m[:, :, None]) + col * m[:, :, None])
    p = save(out, out_path(src, a.out, "scrimgrad", ".png"))
    return result("scrimgrad", src, p, out, {"a_from": a.a_from, "a_to": a.a_to,
                                             "luma_before": round(luma(im), 2)})


def act_scrimauto(a, src, im):
    """按 WCAG 反推"该压多黑"：给定文字颜色与文字所在区域，二分求最小 alpha。"""
    arr = np.asarray(im.convert("RGB"), dtype=np.float32)
    region = _region_arr(im, a.region)
    bg = region.reshape(-1, 3).mean(0)
    col = np.array(rgb(a.color), np.float32)
    need = 3.0 if a.large else 4.5
    lo, hi = 0.0, 1.0
    for _ in range(24):
        mid = (lo + hi) / 2
        if _contrast(rgb(a.text), bg * (1 - mid) + col * mid) >= need:
            hi = mid
        else:
            lo = mid
    alpha = hi
    if a.region:
        # 只在该区域压暗，边缘羽化 —— 整页压暗会把画面糊成灰
        x, y, w, h = [int(v) for v in a.region.split(",")]
        m = np.zeros(arr.shape[:2], np.float32)
        m[max(0, y):y + h, max(0, x):x + w] = 1.0
        feather = max(4, int(min(w, h) * 0.15))
        m = cv2.GaussianBlur(m, (0, 0), feather)
        mm = m[:, :, None]
        out = from_np(arr * (1 - alpha * mm) + col * alpha * mm)
    else:
        out = from_np(arr * (1 - alpha) + col * alpha)
    p = save(out, out_path(src, a.out, "scrimauto", ".png"))
    ratio = _contrast(rgb(a.text), bg * (1 - alpha) + col * alpha)
    return result("scrimauto", src, p, out, {"alpha": round(alpha, 4), "ratio": round(ratio, 2),
                                             "need": need, "text": a.text})


def act_blurundertext(a, src, im):
    arr = np.asarray(im.convert("RGB"), dtype=np.float32)
    blurred = np.asarray(im.filter(ImageFilter.GaussianBlur(a.radius)).convert("RGB"), dtype=np.float32)
    if a.region:
        x, y, w, h = [int(v) for v in a.region.split(",")]
        arr[y:y + h, x:x + w] = blurred[y:y + h, x:x + w]
    else:
        arr = blurred
    out = from_np(arr)
    p = save(out, out_path(src, a.out, "blurundertext", ".png"))
    return result("blurundertext", src, p, out, {"radius": a.radius})


# ---------------------------------------------------------------- 六、装饰质感
def _shadow_of(alpha: Image.Image, offset, blur, color, opacity):
    w, h = alpha.size
    canvas = Image.new("L", (w + abs(offset[0]) * 2 + blur * 6, h + abs(offset[1]) * 2 + blur * 6), 0)
    canvas.paste(alpha, (abs(offset[0]) + blur * 3 + offset[0], abs(offset[1]) + blur * 3 + offset[1]))
    canvas = canvas.filter(ImageFilter.GaussianBlur(blur))
    layer = Image.new("RGBA", canvas.size, rgb(color) + (0,))
    layer.putalpha(canvas.point(lambda v: int(v * opacity)))
    return layer


def act_shadow(a, src, im):
    rgba = ensure_alpha(im)
    sh = _shadow_of(rgba.getchannel("A"), (a.dx, a.dy), a.blur, a.color, a.opacity)
    pad = (sh.width - rgba.width) // 2
    base = Image.new("RGBA", sh.size, (0, 0, 0, 0))
    base.alpha_composite(sh, (0, 0))
    base.alpha_composite(rgba, (pad, pad))
    p = save(base, out_path(src, a.out, "shadow", ".png"))
    return result("shadow", src, p, base, {"blur": a.blur, "opacity": a.opacity})


def act_shadowlong(a, src, im):
    """长投影：沿 45° 方向把 alpha 逐级平移累加（取并集后再上色）。

    旧写法每一步都往画布贴一层彩色，结果是一块实心色块 —— 现已改成先累加蒙版、最后只上色一次。
    """
    from PIL import ImageChops
    rgba = ensure_alpha(im)
    w, h = rgba.size
    pad = max(8, int(max(w, h) * a.length))
    base = Image.new("RGBA", (w + pad, h + pad), (0, 0, 0, 0))
    alpha = rgba.getchannel("A")
    acc = Image.new("L", base.size, 0)
    steps = max(4, int(pad / 3))
    for k in range(1, steps + 1):
        off = int(pad * k / steps)
        fade = int(255 * a.opacity * (1 - k / steps))
        m = Image.new("L", base.size, 0)
        m.paste(alpha.point(lambda v, f=fade: int(v * f / 255)), (off, off))
        acc = ImageChops.lighter(acc, m)
    shadow = Image.new("RGBA", base.size, rgb(a.color) + (0,))
    shadow.putalpha(acc)
    base.alpha_composite(shadow)
    base.alpha_composite(rgba, (0, 0))
    p = save(base, out_path(src, a.out, "shadowlong", ".png"))
    return result("shadowlong", src, p, base, {"length": a.length, "steps": steps})


def act_glow(a, src, im):
    rgba = ensure_alpha(im)
    w, h = rgba.size
    pad = int(a.radius * 4)
    base = Image.new("RGBA", (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    small = rgba.getchannel("A").filter(ImageFilter.GaussianBlur(a.radius))
    big_a = Image.new("L", base.size, 0)
    big_a.paste(small, (pad, pad))
    glow = Image.new("RGBA", base.size, rgb(a.color) + (0,))
    glow.putalpha(big_a.point(lambda v: int(v * a.strength)))
    base.alpha_composite(glow, (pad, pad))
    base.alpha_composite(rgba, (pad, pad))
    p = save(base, out_path(src, a.out, "glow", ".png"))
    return result("glow", src, p, base, {"radius": a.radius, "strength": a.strength})


def act_reflection(a, src, im):
    rgba = ensure_alpha(im)
    w, h = rgba.size
    frac = a.fraction
    ref = rgba.transpose(Image.FLIP_TOP_BOTTOM).crop((0, h - int(h * frac), w, h))
    alpha = np.asarray(ref.getchannel("A"), np.float32) * np.linspace(1, 0, ref.height)[:, None] * a.opacity
    ref = _apply_alpha(ref, alpha / 255.0)
    base = Image.new("RGBA", (w, h + ref.height + a.gap), (0, 0, 0, 0))
    base.alpha_composite(rgba, (0, 0))
    base.alpha_composite(ref, (0, h + a.gap))
    p = save(base, out_path(src, a.out, "reflection", ".png"))
    return result("reflection", src, p, base, {"fraction": frac})


def act_rounded(a, src, im):
    m = Image.new("L", im.size, 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, im.width - 1, im.height - 1], radius=int(a.radius), fill=255)
    out = ensure_alpha(im).copy()
    out.putalpha(m)
    p = save(out, out_path(src, a.out, "rounded", ".png"))
    return result("rounded", src, p, out, {"radius": a.radius})


def act_border(a, src, im):
    out = ensure_alpha(im).copy()
    d = ImageDraw.Draw(out)
    d.rectangle([0, 0, im.width - 1, im.height - 1], outline=rgb(a.color) + (255,), width=int(a.width))
    p = save(out, out_path(src, a.out, "border", ".png"))
    return result("border", src, p, out, {"width": a.width})


def act_grain(a, src, im):
    arr = np.asarray(im.convert("RGB"), dtype=np.float32)
    noise = np.random.default_rng(a.seed).normal(0, a.amount, arr.shape[:2])[:, :, None]
    out = from_np(arr + noise)
    p = save(out, out_path(src, a.out, "grain", ".png"))
    return result("grain", src, p, out, {"amount": a.amount})


def act_halftone(a, src, im):
    """半调网点：每个网格取平均色，按亮度决定圆点半径（可彩色/单色）。"""
    rgb_arr = np.asarray(im.convert("RGB"), dtype=np.float32)
    g = np.asarray(im.convert("L"), dtype=np.float32) / 255.0
    h, w = g.shape
    cell = int(a.cell) if a.cell else max(4, min(w, h) // 150)
    cell = max(3, cell)
    # 每格的平均亮度与平均颜色
    gh, gw = h // cell, w // cell
    luma_cell = g[:gh * cell, :gw * cell].reshape(gh, cell, gw, cell).mean(axis=(1, 3))
    color_cell = rgb_arr[:gh * cell, :gw * cell].reshape(gh, cell, gw, cell, 3).mean(axis=(1, 3))
    canvas = np.full((gh * cell, gw * cell, 3), 255, np.float32)
    yy, xx = np.mgrid[0:cell, 0:cell]
    cx = cy = (cell - 1) / 2
    dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / (cell / 2)
    for iy in range(gh):
        for ix in range(gw):
            r = (1 - luma_cell[iy, ix]) * 1.05          # 越暗点越大
            if r <= 0.02:
                continue
            m = dist <= r
            col = color_cell[iy, ix] if a.color else np.array([0, 0, 0], np.float32)
            block = canvas[iy * cell:(iy + 1) * cell, ix * cell:(ix + 1) * cell]
            block[m] = col
    out = Image.fromarray(np.clip(canvas, 0, 255).astype(np.uint8))
    p = save(out, out_path(src, a.out, "halftone", ".png"))
    return result("halftone", src, p, out, {"cell": cell, "color": bool(a.color)})


def act_despeckle(a, src, im):
    out = im.filter(ImageFilter.MedianFilter(size=int(a.size)))
    p = save(out, out_path(src, a.out, "despeckle", ".png"))
    return result("despeckle", src, p, out, {"size": a.size})


def act_card3d(a, src, im):
    """卡片浮起：透视 + 投影 + 圆角，一步到位。"""
    tilted = act_skew(argparse.Namespace(amount=a.amount, rotate=a.rotate, bg="000000", out=None),
                      src, im)
    tmp = load(Path(tilted["out"]))
    from PIL import ImageChops
    tmp_rgba = tmp.convert("RGBA")
    m = Image.new("L", tmp.size, 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, tmp.width - 1, tmp.height - 1],
                                        radius=int(a.radius), fill=255)
    # 关键：源图自己的 alpha 必须和圆角蒙版相乘，直接 paste(mask) 会把透明区当白底贴上来
    tmp_rgba.putalpha(ImageChops.multiply(tmp_rgba.getchannel("A"), m))
    rounded = Image.new("RGBA", tmp.size, (0, 0, 0, 0))
    rounded.alpha_composite(tmp_rgba)
    sh = _shadow_of(rounded.getchannel("A"), (a.dx, a.dy), a.blur, "000000", a.opacity)
    pad = (sh.width - rounded.width) // 2
    base = Image.new("RGBA", sh.size, (0, 0, 0, 0))
    base.alpha_composite(sh)
    base.alpha_composite(rounded, (pad, pad))
    p = save(base, out_path(src, a.out, "card3d", ".png"))
    Path(tilted["out"]).unlink(missing_ok=True)
    return result("card3d", src, p, base, {"amount": a.amount, "radius": a.radius})


# ---------------------------------------------------------------- 七、合成拼版
def act_composite(a, src, im):
    base = im.convert("RGBA")
    top = load(Path(a.over).resolve()).convert("RGBA")
    if a.fit:
        top = ImageOps.contain(top, (base.width, base.height), Image.LANCZOS)
    x, y = int(a.x), int(a.y)
    if a.anchor == "center":
        x, y = (base.width - top.width) // 2, (base.height - top.height) // 2
    base.alpha_composite(top, (x, y))
    p = save(base, out_path(src, a.out, "composite", ".png"))
    return result("composite", src, p, base, {"over": a.over, "pos": [x, y]})


def act_seamless(a, src, im):
    """把叠加图融进底图。

    两种模式：
      blend（默认）—— alpha 融合 + 按底图局部均值做一次轻度调色适配。**结果可预测**。
      clone        —— OpenCV seamlessClone（梯度域）。对羽化蒙版容易出怪色块，
                      实测在羽化边缘会糊出紫绿斑，所以不做默认。
    """
    base = np.asarray(im.convert("RGB")).copy()
    over = load(Path(a.over).resolve())
    if a.scale != 1.0:
        over = over.resize((max(1, int(over.width * a.scale)), max(1, int(over.height * a.scale))),
                           Image.LANCZOS)
    obj_rgba = over.convert("RGBA")
    obj = np.asarray(obj_rgba.convert("RGB")).astype(np.float32)
    alpha = np.asarray(obj_rgba.getchannel("A")).astype(np.float32) / 255.0
    if float((alpha > 0).mean()) > 0.98:
        c = obj[0:6, 0:6].reshape(-1, 3).mean(0)
        mask = (np.abs(obj - c).max(2) > a.bg_tol).astype(np.uint8) * 255
        alpha = mask.astype(np.float32) / 255.0
    if float((alpha > 0.2).mean()) < 0.005:
        raise ToolError("取不到主体：给带透明通道的 PNG，或调大 --bg-tol")

    cx, cy = int(a.cx), int(a.cy)
    h, w = obj.shape[:2]
    x0, y0 = cx - w // 2, cy - h // 2
    H, W = base.shape[:2]
    px0, py0 = max(0, x0), max(0, y0)
    px1, py1 = min(W, x0 + w), min(H, y0 + h)
    if px1 <= px0 or py1 <= py0:
        raise ToolError("叠加位置完全在画布外")
    region = base[py0:py1, px0:px1].astype(np.float32)
    oy0, ox0 = py0 - y0, px0 - x0
    sub_obj = obj[oy0:oy0 + (py1 - py0), ox0:ox0 + (px1 - px0)]
    sub_a = alpha[oy0:oy0 + (py1 - py0), ox0:ox0 + (px1 - px0)][:, :, None]

    if a.mode == "clone":
        mask = (sub_a[:, :, 0] > 0.5).astype(np.uint8) * 255
        mask = cv2.erode(mask, np.ones((3, 3), np.uint8))
        filled = np.where(sub_a > 0.5, sub_obj, region).astype(np.uint8)
        cxy = (cx, cy)
        base = cv2.seamlessClone(filled, base, mask, cxy, cv2.NORMAL_CLONE)
        how = "clone"
    else:
        # 调色适配：把主体的均值往底图局部均值挪一小步（不做就是硬贴）
        vis = sub_a[:, :, 0] > 0.5
        if vis.sum() > 50:
            om = sub_obj[vis].mean(0)
            bm = region[vis].mean(0)
            shift = (bm - om) * a.match
            sub_obj = np.clip(sub_obj + shift[None, None, :], 0, 255)
        blended = sub_obj * sub_a + region * (1 - sub_a)
        base[py0:py1, px0:px1] = blended.astype(np.uint8)
        how = "blend"
    o = Image.fromarray(base)
    p = save(o, out_path(src, a.out, "seamless", ".png"))
    return result("seamless", src, p, o, {"center": [cx, cy], "mode": how,
                                          "match": a.match, "region": [px0, py0, px1 - px0, py1 - py0]})


def act_hstack(a, src, im):
    other = load(Path(a.with_).resolve())
    hh = a.height or min(im.height, other.height)
    i1 = im.resize((int(im.width * hh / im.height), hh), Image.LANCZOS).convert("RGBA")
    i2 = other.resize((int(other.width * hh / other.height), hh), Image.LANCZOS).convert("RGBA")
    canvas = Image.new("RGBA", (i1.width + i2.width + a.gap, hh), rgb(a.bg) + (255,))
    canvas.alpha_composite(i1, (0, 0))
    canvas.alpha_composite(i2, (i1.width + a.gap, 0))
    p = save(canvas, out_path(src, a.out, "hstack", ".png"))
    return result("hstack", src, p, canvas, {"width": canvas.width})


def act_ab(a, src, im):
    other = load(Path(a.with_).resolve())
    h = a.height or min(im.height, other.height)
    i1 = im.resize((int(im.width * h / im.height), h), Image.LANCZOS).convert("RGBA")
    i2 = other.resize((int(other.width * h / other.height), h), Image.LANCZOS).convert("RGBA")
    canvas = Image.new("RGBA", (i1.width + i2.width + a.line, h), rgb(a.bg) + (255,))
    canvas.alpha_composite(i1, (0, 0))
    canvas.alpha_composite(i2, (i1.width + a.line, 0))
    d = ImageDraw.Draw(canvas)
    x = i1.width
    d.rectangle([x, 0, x + a.line, h], fill=rgb(a.line_color) + (255,))
    p = save(canvas, out_path(src, a.out, "ab", ".png"))
    return result("ab", src, p, canvas, {"width": canvas.width})


def act_previewtext(a, src, im):
    out = im.convert("RGBA").copy()
    d = ImageDraw.Draw(out)
    size = int(a.size)
    font = None
    if a.font and Path(a.font).is_file():
        font = ImageFont.truetype(a.font, size)
    if font is None:
        for cand in (r"C:\Windows\Fonts\simkai.ttf", r"C:\Windows\Fonts\msyh.ttc",
                     r"C:\Windows\Fonts\simhei.ttf"):
            if Path(cand).is_file():
                font = ImageFont.truetype(cand, size)
                break
    if font is None:
        raise ToolError("找不到可用字体")
    x, y = int(a.x), int(a.y)
    d.text((x, y), a.text, font=font, fill=rgb(a.color) + (255,))
    p = save(out, out_path(src, a.out, "previewtext", ".png"))
    return result("previewtext", src, p, out, {"text": a.text, "size": size})


def act_framefit(a, src, im):
    guard_size("framefit", a.width, a.height, im)
    out = ImageOps.fit(im.convert("RGB"), (a.width, a.height), Image.LANCZOS, centering=(a.cx, a.cy))
    if a.radius:
        m = Image.new("L", out.size, 0)
        ImageDraw.Draw(m).rounded_rectangle([0, 0, out.width - 1, out.height - 1],
                                            radius=int(a.radius), fill=255)
        o = out.convert("RGBA")
        o.putalpha(m)
    else:
        o = out
    p = save(o, out_path(src, a.out, "framefit", ".png"))
    return result("framefit", src, p, o, {"centering": [a.cx, a.cy]})


# ---------------------------------------------------------------- 八、修复
def act_sharpen(a, src, im):
    out = im.filter(ImageFilter.UnsharpMask(radius=a.radius, percent=int(a.percent), threshold=a.threshold))
    p = save(out, out_path(src, a.out, "sharpen", ".png"))
    return result("sharpen", src, p, out, {"percent": a.percent})


def act_denoise(a, src, im):
    arr = np.asarray(im.convert("RGB"))
    out = Image.fromarray(cv2.fastNlMeansDenoisingColored(arr, None, a.strength, a.strength, 7, 21))
    p = save(out, out_path(src, a.out, "denoise", ".png"))
    return result("denoise", src, p, out, {"strength": a.strength})


def act_inpaint(a, src, im):
    if not a.rect:
        raise ToolError("inpaint 需要 --rect x,y,w,h（要抹掉的区域）")
    arr = np.asarray(im.convert("RGB"))
    x, y, w, h = [int(v) for v in a.rect.split(",")]
    mask = np.zeros(arr.shape[:2], np.uint8)
    mask[y:y + h, x:x + w] = 255
    method = cv2.INPAINT_NS if a.method == "ns" else cv2.INPAINT_TELEA
    out = Image.fromarray(cv2.inpaint(arr, mask, a.radius, method))
    p = save(out, out_path(src, a.out, "inpaint", ".png"))
    return result("inpaint", src, p, out, {"rect": [x, y, w, h]})


# ---------------------------------------------------------------- 九、导出压缩
def act_convert(a, src, im):
    p = out_path(src, a.out, "convert", "." + a.format)
    save(im, p, a.quality)
    return {"ok": True, "action": "convert", "src": str(src), "out": str(p),
            "bytes": p.stat().st_size, "format": a.format}


def act_compress(a, src, im):
    p = out_path(src, a.out, "compress", ".jpg")
    target = a.target_kb * 1024
    lo, hi = 30, 96
    best = None
    for _ in range(8):
        q = (lo + hi) // 2
        save(im.convert("RGB"), p, q)
        size = p.stat().st_size
        best = (q, size)
        if size > target:
            hi = q - 1
        else:
            lo = q + 1
    save(im.convert("RGB"), p, best[0])
    return {"ok": True, "action": "compress", "src": str(src), "out": str(p),
            "quality": best[0], "bytes": p.stat().st_size, "target_kb": a.target_kb,
            "ratio": round(p.stat().st_size / src.stat().st_size, 3)}


def act_todpi(a, src, im):
    px = int(a.width_in * a.dpi)
    out = _resize_to(im, w=px)
    p = save(out, out_path(src, a.out, "todpi", ".png"))
    return result("todpi", src, p, out, {"px": px, "dpi": a.dpi})


def act_stripmeta(a, src, im):
    p = out_path(src, a.out, "stripmeta", Path(src).suffix or ".png")
    save(im, p, a.quality)
    return {"ok": True, "action": "stripmeta", "src": str(src), "out": str(p),
            "bytes_before": src.stat().st_size, "bytes": p.stat().st_size}


# ---------------------------------------------------------------- 十、检查
def act_check(a, src, im):
    issues, warns = [], []
    d = {"action": "check", "src": str(src), "size": list(im.size), "mode": im.mode}
    if a.min_width and im.width < a.min_width:
        issues.append(f"RES_LOW：宽 {im.width} < 要求 {a.min_width}")
    if a.placed_ratio and im.width / im.height > 0:
        dev = abs((im.width / im.height) / a.placed_ratio - 1)
        if dev > 0.08:
            issues.append(f"STRETCH：原比例 {im.width / im.height:.3f} 与摆放比例 {a.placed_ratio:.3f} 偏差 {dev * 100:.0f}%")
    if a.text_color:
        region = _region_arr(im, a.region)
        bg = region.reshape(-1, 3).mean(0)
        ratio = _contrast(rgb(a.text_color), bg)
        need = 3.0 if a.large else 4.5
        d["contrast"] = round(ratio, 2)
        if ratio < need:
            issues.append(f"CONTRAST：{ratio:.2f}:1 < {need}:1")
    if a.blank:
        g = np.asarray(im.convert("L"), np.float32)
        e = np.abs(np.gradient(g)[0]) + np.abs(np.gradient(g)[1])
        ratio = float((e > 6).mean())
        d["detail_ratio"] = round(ratio, 4)
        if ratio < a.blank:
            warns.append(f"BLANK：细节占比 {ratio:.3f} < {a.blank}，可能是空图或纯色")
    if a.dup_dir:
        me = _phash(im)
        for f in Path(a.dup_dir).glob("*"):
            if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp") and f.resolve() != src.resolve():
                hd = bin(me ^ _phash(load(f))).count("1")
                if hd <= a.dup_threshold:
                    warns.append(f"DUP：与 {f.name} 感知哈希距离 {hd}")
    d.update({"issues": issues, "warnings": warns, "ok": not issues})
    return d


# ---------------------------------------------------------------- 十一、配方（C 层）
def act_recipe(a, src, im):
    """配方 = 多个 action 串起来，输出直接能落版。"""
    name = a.name
    chain = []
    cur = im
    if name == "full_bleed":          # 满版图：cover + 渐变压暗（底部）+ 锐化 + 压缩
        cur = _cover_crop(cur, a.width, a.height)[0]; chain.append("cover")
        out = _scrimgrad_on(cur, "bottom", 0.0, a.scrim, "14100E"); chain.append("scrimgrad")
        out = out.filter(ImageFilter.UnsharpMask(radius=1.2, percent=60, threshold=3)); chain.append("sharpen")
        p = out_path(src, a.out, f"recipe_{name}", ".jpg")
        save(out, p, a.quality)
    elif name == "side":              # 侧图：cover + 圆角
        cur = _cover_crop(cur, a.width, a.height)[0]; chain.append("cover")
        from PIL import ImageChops as _IC
        m = Image.new("L", cur.size, 0)
        ImageDraw.Draw(m).rounded_rectangle([0, 0, cur.width - 1, cur.height - 1],
                                            radius=int(a.radius), fill=255)
        out = cur.convert("RGBA"); out.putalpha(_IC.multiply(out.getchannel("A"), m))
        chain.append("rounded")
        p = out_path(src, a.out, f"recipe_{name}", ".png")
        save(out, p)
    elif name == "point_card":        # 点位小图：平方裁切 + 圆角 + 投影
        side = min(im.width, im.height)
        cur = _cover_crop(cur, side, side)[0]; chain.append("cover_square")
        cur = cur.resize((a.size, a.size), Image.LANCZOS); chain.append("scale")
        from PIL import ImageChops as _IC
        m = Image.new("L", cur.size, 0)
        ImageDraw.Draw(m).rounded_rectangle([0, 0, cur.width - 1, cur.height - 1],
                                            radius=int(a.radius), fill=255)
        r = cur.convert("RGBA")
        r.putalpha(_IC.multiply(r.getchannel("A"), m))
        sh = _shadow_of(r.getchannel("A"), (0, 6), 8, "000000", 0.45)
        base = Image.new("RGBA", sh.size, (0, 0, 0, 0))
        base.alpha_composite(sh); base.alpha_composite(r, ((sh.width - r.width) // 2,) * 2)
        out = base; chain += ["rounded", "shadow"]
        p = out_path(src, a.out, f"recipe_{name}", ".png")
        save(out, p)
    elif name == "thumb":             # 联系表用：等比缩到固定高度
        cur = _resize_to(cur, h=a.height); chain.append("scale")
        out = cur
        p = out_path(src, a.out, f"recipe_{name}", ".jpg")
        save(out.convert("RGB"), p, a.quality)
    else:
        raise ToolError(f"未知配方 {name}（可用：full_bleed / side / point_card / thumb）")
    return {"ok": True, "action": "recipe", "recipe": name, "src": str(src), "out": str(p),
            "chain": chain, "out_size": list(out.size),
            "bytes": p.stat().st_size, "luma": round(luma(out), 2)}


def _scrimgrad_on(im, direction, a_from, a_to, color_hex, power=1.0):
    arr = np.asarray(im.convert("RGB"), np.float32)
    h, w = arr.shape[:2]
    if direction in ("top", "bottom"):
        t = np.linspace(0, 1, h)[:, None]
        if direction == "top":
            t = 1 - t
        t = np.clip(t, 0, 1) ** power
        m = np.repeat(a_from + (a_to - a_from) * t, w, 1)
    else:
        t = np.linspace(0, 1, w)[None, :]
        if direction == "left":
            t = 1 - t
        t = np.clip(t, 0, 1) ** power
        m = np.repeat(a_from + (a_to - a_from) * t, h, 0)
    col = np.array(rgb(color_hex), np.float32)
    return from_np(arr * (1 - m[:, :, None]) + col * m[:, :, None])


# ---------------------------------------------------------------- 动作注册表
# (函数, [(参数名, 类型, 默认值, 说明)])
P = lambda *a: list(a)
def _quad_warp(rgba, ry_deg=0.0, rx_deg=0.0, depth=None, margin=0.06):
    """把矩形图做真·射影变换（不是斜切），输出带 alpha 的斜置图。

    为什么必须用射影而不是仿射：仿切只做平行四边形，近大远小出不来，
    看着就像"斜着的矩形"而不是"立体卡片"。
    """
    import math
    import numpy as np
    from PIL import Image as _I

    w, h = rgba.size
    if depth is None:
        depth = max(w, h) * 1.6

    # 卡片四个角（以中心为原点，z=0 平面）
    hw, hh = w / 2.0, h / 2.0
    corners = np.array([[-hw, -hh, 0], [hw, -hh, 0], [hw, hh, 0], [-hw, hh, 0]], dtype=np.float64)

    cy, sy = math.cos(math.radians(ry_deg)), math.sin(math.radians(ry_deg))
    cx, sx = math.cos(math.radians(rx_deg)), math.sin(math.radians(rx_deg))
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    Rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    R = Rx @ Ry
    pts3 = corners @ R.T
    pts3[:, 2] += depth                       # 推到相机前
    proj = np.zeros((4, 2))
    proj[:, 0] = pts3[:, 0] * depth / pts3[:, 2]
    proj[:, 1] = pts3[:, 1] * depth / pts3[:, 2]

    # 平移到正象限，留 margin
    minx, miny = proj[:, 0].min(), proj[:, 1].min()
    maxx, maxy = proj[:, 0].max(), proj[:, 1].max()
    bw, bh = maxx - minx, maxy - miny
    pad = max(4, int(max(bw, bh) * margin))
    out_w, out_h = int(bw) + pad * 2, int(bh) + pad * 2
    proj[:, 0] += -minx + pad
    proj[:, 1] += -miny + pad

    src = np.array([[0, 0], [w, 0], [w, h], [0, h]], dtype=np.float32)
    H = cv2.getPerspectiveTransform(src, proj.astype(np.float32))
    arr = np.array(rgba)
    # 预乘后 warp，避免透明边发黑
    rgb = arr[:, :, :3].astype(np.float32) * (arr[:, :, 3:4].astype(np.float32) / 255.0)
    prem = np.dstack([rgb, arr[:, :, 3].astype(np.float32)])
    out = cv2.warpPerspective(prem, H, (out_w, out_h), flags=cv2.INTER_LANCZOS4,
                              borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
    a = out[:, :, 3:4]
    rgb_out = np.where(a > 1, out[:, :, :3] / np.maximum(a / 255.0, 1e-3), 0)
    res = np.dstack([np.clip(rgb_out, 0, 255), a]).astype(np.uint8)
    return _I.fromarray(res, "RGBA"), {"ry": ry_deg, "rx": rx_deg, "depth": depth}


def act_perspective(a, src, im):
    """立体透视：把图按相机投影斜置（近大远小），输出 RGBA。"""
    rgba = ensure_alpha(im)
    out, facts = _quad_warp(rgba, a.ry, a.rx, a.depth, a.margin)
    p = save(out, out_path(src, a.out, "persp", ".png"))
    facts.update({"kind": "perspective", "note": "真射影变换；PPT 里放平即可，WPS 也认"})
    return result("perspective", src, p, out, facts, effected=abs(a.ry) + abs(a.rx) > 0.1,
                  reason="" if abs(a.ry) + abs(a.rx) > 0.1 else "角度为 0，等于没变形")


def act_tilt(a, src, im):
    """立体倾斜：单轴倾斜的快捷写法（等价 perspective 只给一个轴）。"""
    rgba = ensure_alpha(im)
    out, facts = _quad_warp(rgba, a.angle if a.axis == "y" else 0.0,
                            a.angle if a.axis == "x" else 0.0, a.depth, a.margin)
    p = save(out, out_path(src, a.out, "tilt", ".png"))
    facts.update({"kind": "tilt", "axis": a.axis, "angle": a.angle})
    return result("tilt", src, p, out, facts, effected=abs(a.angle) > 0.1,
                  reason="" if abs(a.angle) > 0.1 else "角度为 0，等于没倾斜")


ACTIONS = {
    # 一 取材核查
    "probe": (act_probe, P()),
    "phash": (act_phash, P()),
    "subject": (act_subject, P()),
    # 二 几何
    "scale": (act_scale, P(("--width", int), ("--height", int), ("--percent", float),
                           ("--resample", str, "lanczos"))),
    "cover": (act_cover, P(("--width", int, 1920), ("--height", int, 1080), ("--anchor", str, "center"))),
    "contain": (act_contain, P(("--width", int, 1920), ("--height", int, 1080), ("--bg", str, "ffffff"))),
    "facecrop": (act_facecrop, P(("--width", int, 1080), ("--height", int, 1080),
                                 ("--margin", float, 1.6), ("--zoom", float, 0.9))),
    "rotate": (act_rotate, P(("--angle", float, 3.0))),
    "trim": (act_trim, P(("--tolerance", int, 12))),
    "unskew": (act_unskew, P(("--points", str, ""), ("--width", int), ("--height", int))),
    "skew": (act_skew, P(("--amount", float, 0.06), ("--rotate", float, 0.0), ("--bg", str, "ffffff"))),
    "perspective": (act_perspective, P(("--ry", float, 18.0), ("--rx", float, 0.0),
                                        ("--depth", float, None), ("--margin", float, 0.06))),
    "tilt": (act_tilt, P(("--angle", float, 15.0), ("--axis", str, "y"),
                          ("--depth", float, None), ("--margin", float, 0.06))),
    # 三 调色
    "adjust": (act_adjust, P(("--brightness", float, 1.0), ("--contrast", float, 1.0),
                             ("--saturation", float, 1.0), ("--sharpness", float, 1.0))),
    "whitebalance": (act_whitebalance, P()),
    "autocontrast": (act_autocontrast, P(("--low", float, 1.0), ("--high", float, 99.0))),
    "clahe": (act_clahe, P(("--clip", float, 2.0), ("--tile", int, 8))),
    "curve": (act_curve, P(("--gamma", float, 1.2))),
    "duotone": (act_duotone, P(("--dark", str, "6E0B14"), ("--light", str, "F3E7CE"))),
    "mono": (act_mono, P(("--tint", str, "6E0B14"))),
    "vignette": (act_vignette, P(("--strength", float, 0.7), ("--start", float, 0.45))),
    "colormatch": (act_colormatch, P(("--ref", str, ""),)),
    "dodge": (act_dodge, P(("--factor", float, -0.35), ("--region", str, ""), ("--bottom", float, 0.0))),
    # 四 去背蒙版
    "chromakey": (act_chromakey, P(("--color", str, "ffffff"), ("--tol", int, 18),
                                   ("--edge", int, 1))),
    "grabcut": (act_grabcut, P(("--rect", str, ""), ("--iters", int, 4), ("--bg-tol", int, 26))),
    "feather": (act_feather, P(("--radius", float, 6.0))),
    "maskgrad": (act_maskgrad, P(("--direction", str, "bottom"), ("--a_from", float, 1.0),
                                 ("--a_to", float, 0.0), ("--power", float, 1.0))),
    "maskradial": (act_maskradial, P(("--cx", float, 0.5), ("--cy", float, 0.5),
                                     ("--radius", float, 1.0), ("--soft", float, 0.5))),
    "maskshape": (act_maskshape, P(("--shape", str, "rounded"), ("--radius", int, 40))),
    # 五 文字可读性
    "contrastcheck": (act_contrastcheck, P(("--text", str, "FFFFFF"), ("--region", str, ""), ("--large", int, 0))),
    "scrim": (act_scrim, P(("--color", str, "14100E"), ("--alpha", float, 0.5))),
    "scrimgrad": (act_scrimgrad, P(("--direction", str, "bottom"), ("--a_from", float, 0.0),
                                   ("--a_to", float, 0.82), ("--color", str, "14100E"), ("--power", float, 1.0))),
    "scrimauto": (act_scrimauto, P(("--text", str, "F3E7CE"), ("--color", str, "14100E"),
                                   ("--region", str, ""), ("--large", int, 0))),
    "blurundertext": (act_blurundertext, P(("--radius", float, 12.0), ("--region", str, ""))),
    # 六 装饰质感
    "shadow": (act_shadow, P(("--dx", int, 0), ("--dy", int, 10), ("--blur", int, 10),
                             ("--color", str, "000000"), ("--opacity", float, 0.45))),
    "shadowlong": (act_shadowlong, P(("--length", float, 0.35), ("--color", str, "6E0B14"),
                                     ("--opacity", float, 0.7))),
    "glow": (act_glow, P(("--radius", float, 14.0), ("--color", str, "C9A227"), ("--strength", float, 0.8))),
    "reflection": (act_reflection, P(("--fraction", float, 0.35), ("--gap", int, 0), ("--opacity", float, 0.6))),
    "rounded": (act_rounded, P(("--radius", int, 80))),
    "border": (act_border, P(("--color", str, "C9A227"), ("--width", int, 4))),
    "grain": (act_grain, P(("--amount", float, 8.0), ("--seed", int, 7))),
    "halftone": (act_halftone, P(("--cell", int, 0), ("--color", int, 1))),
    "despeckle": (act_despeckle, P(("--size", int, 3))),
    "card3d": (act_card3d, P(("--amount", float, 0.05), ("--rotate", float, -3.0),
                             ("--radius", int, 28), ("--dx", int, 0), ("--dy", int, 14),
                             ("--blur", int, 14), ("--opacity", float, 0.45))),
    # 七 合成拼版
    "composite": (act_composite, P(("--over", str, ""), ("--x", int, 0), ("--y", int, 0),
                                   ("--anchor", str, "center"), ("--fit", int, 1))),
    "seamless": (act_seamless, P(("--over", str, ""), ("--cx", int, 960), ("--cy", int, 540),
                                 ("--scale", float, 1.0), ("--bg-tol", int, 26),
                                 ("--mode", str, "blend"), ("--match", float, 0.25))),
    "hstack": (act_hstack, P(("--with", str, ""), ("--height", int), ("--gap", int, 12), ("--bg", str, "ffffff"))),
    "ab": (act_ab, P(("--with", str, ""), ("--height", int), ("--line", int, 6),
                     ("--line-color", str, "C9A227"), ("--bg", str, "ffffff"))),
    "previewtext": (act_previewtext, P(("--text", str, "白衣秉丹心"), ("--size", int, 96),
                                       ("--x", int, 80), ("--y", int, 80),
                                       ("--color", str, "F3E7CE"), ("--font", str, ""))),
    "framefit": (act_framefit, P(("--width", int, 800), ("--height", int, 600),
                                 ("--cx", float, 0.5), ("--cy", float, 0.5), ("--radius", int, 0))),
    # 八 修复
    "sharpen": (act_sharpen, P(("--radius", float, 1.2), ("--percent", float, 80), ("--threshold", int, 3))),
    "denoise": (act_denoise, P(("--strength", float, 6.0))),
    "inpaint": (act_inpaint, P(("--rect", str, ""), ("--radius", float, 6.0),
                              ("--method", str, "ns"))),
    # 九 导出
    "convert": (act_convert, P(("--format", str, "webp"), ("--quality", int, 90))),
    "compress": (act_compress, P(("--target-kb", int, 300))),
    "todpi": (act_todpi, P(("--width-in", float, 13.333), ("--dpi", int, 150))),
    "stripmeta": (act_stripmeta, P(("--quality", int, 92))),
    # 十 检查
    "check": (act_check, P(("--min-width", int, 0), ("--placed-ratio", float, 0.0),
                           ("--text-color", str, ""), ("--region", str, ""), ("--large", int, 0),
                           ("--blank", float, 0.0), ("--dup-dir", str, ""), ("--dup-threshold", int, 6))),
    # 十一 配方
    "recipe": (act_recipe, P()),   # name 位置参数单独处理
}

CATEGORIES = {
    "一 取材核查": ["probe", "phash", "subject"],
    "二 几何": ["scale", "cover", "contain", "facecrop", "rotate", "trim", "unskew", "skew"],
    "三 调色": ["adjust", "whitebalance", "autocontrast", "clahe", "curve", "duotone",
              "mono", "vignette", "colormatch", "dodge"],
    "四 去背蒙版": ["chromakey", "grabcut", "feather", "maskgrad", "maskradial", "maskshape"],
    "五 文字可读性": ["contrastcheck", "scrim", "scrimgrad", "scrimauto", "blurundertext"],
    "六 装饰质感": ["shadow", "shadowlong", "glow", "reflection", "rounded", "border",
                "grain", "halftone", "despeckle", "card3d"],
    "七 合成拼版": ["composite", "seamless", "hstack", "ab", "previewtext", "framefit"],
    "八 修复": ["sharpen", "denoise", "inpaint"],
    "九 导出压缩": ["convert", "compress", "todpi", "stripmeta"],
    "十 检查": ["check"],
    "十一 配方": ["recipe"],
}


def build_parser():
    ap = argparse.ArgumentParser(prog="imagetool", description="PPT 图片处理工具集（A+C）")
    ap.add_argument("--version", action="version", version=f"imagetool {VERSION}")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("actions", help="列出全部动作")
    for name, (fn, spec) in ACTIONS.items():
        doc = (fn.__doc__ or "").strip().splitlines()
        sp = sub.add_parser(name, help=(doc[0][:60] if doc else name))
        sp.add_argument("--src", required=True)
        sp.add_argument("--out", default=None)
        if name == "recipe":
            sp.add_argument("name", choices=["full_bleed", "side", "point_card", "thumb"])
            sp.add_argument("--width", type=int, default=1920)
            sp.add_argument("--height", type=int, default=1080)
            sp.add_argument("--scrim", type=float, default=0.82)
            sp.add_argument("--radius", type=int, default=28)
            sp.add_argument("--size", type=int, default=520)
            sp.add_argument("--quality", type=int, default=92)
            continue
        for item in spec:
            flag, typ = item[0], item[1]
            default = item[2] if len(item) > 2 else None
            dest = flag.lstrip("-").replace("-", "_")
            if dest == "with":
                dest = "with_"          # with 是 Python 保留字
            sp.add_argument(flag, dest=dest, type=typ, default=default)
    return ap


def main(argv=None) -> int:
    ap = build_parser()
    a = ap.parse_args(argv)
    if not a.cmd or a.cmd == "actions":
        print(f"imagetool {VERSION} —— {len(ACTIONS)} 个动作")
        for cat, names in CATEGORIES.items():
            print(f"\n{cat}")
            for n in names:
                doc = (ACTIONS[n][0].__doc__ or "").strip().splitlines()
                print(f"  {n:<15} {doc[0] if doc else ''}")
        return 0
    src = Path(a.src).resolve()
    try:
        im = load(src)
        fn = ACTIONS[a.cmd][0]
        res = fn(a, src, im)
    except ToolError as e:
        print(json.dumps({"ok": False, "action": a.cmd, "error": str(e)}, ensure_ascii=False, indent=2))
        return 2
    except Exception as e:
        print(json.dumps({"ok": False, "action": a.cmd,
                          "error": f"{type(e).__name__}: {e}"}, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())