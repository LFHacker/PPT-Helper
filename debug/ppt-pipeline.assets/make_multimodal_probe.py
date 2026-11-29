# -*- coding: utf-8 -*-
"""多模态自检探针：生成一张带随机验证码与图形的图，用来实测"模型能不能看图"。

用法：
    python make_multimodal_probe.py
输出：图路径 + 期望答案（验证码 / 图形）。随后用 read_image 打开该图：
    - 能读出 4 位验证码 + 图形颜色  → 多模态可用
    - 读不出 / read_image 不可用     → 多模态不可用（图片视觉复核做不了，要提醒用户）
"""
import pathlib

# Windows 系统目录一律走环境变量（不写死盘符；2026-11-29 换机修复）
def _sys_dir(name: str, env: str = "WINDIR") -> Path:
    """Windows 系统目录：一律从环境变量取，拿不到才用 %SystemDrive% 拼。"""
    root = os.environ.get(env) or os.environ.get("SystemRoot")
    if not root:
        root = str(os.environ.get("SystemDrive", "C:")) + "\\Windows"
    return Path(root) / name
import random
import os
import sys
import tempfile

from PIL import Image, ImageDraw, ImageFont

sys.stdout.reconfigure(encoding='utf-8')

out = pathlib.Path(tempfile.gettempdir()) / 'ds_multimodal_probe.png'

random.seed()
code = ''.join(random.choice('ABCDEFGHJKLMNPQRSTUVWXYZ23456789') for _ in range(4))
shape = random.choice(['red circle', 'blue triangle', 'green square'])

W, H = 640, 360
im = Image.new('RGB', (W, H), (246, 245, 244))
d = ImageDraw.Draw(im)


def load_font(size, bold=True):
    cands = ([str(_sys_dir("Fonts") / 'msyhbd.ttc'), str(_sys_dir("Fonts") / 'arialbd.ttf')] if bold
             else [str(_sys_dir("Fonts") / 'msyh.ttc'), str(_sys_dir("Fonts") / 'arial.ttf')])
    for c in cands:
        try:
            return ImageFont.truetype(c, size)
        except Exception:
            continue
    return ImageFont.load_default()


d.text((60, 90), code, fill=(171, 99, 43), font=load_font(96))

if shape == 'red circle':
    d.ellipse([430, 150, 570, 290], fill=(160, 47, 31))
elif shape == 'blue triangle':
    d.polygon([(500, 150), (580, 290), (420, 290)], fill=(40, 80, 160))
else:
    d.rectangle([430, 150, 570, 290], fill=(40, 120, 70))

d.text((60, 260), 'multimodal self-test', fill=(120, 110, 100), font=load_font(28, bold=False))
im.save(out)

print(f'probe  -> {out}')
print(f'expect -> code={code}  shape={shape}')
