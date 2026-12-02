# -*- coding: utf-8 -*-
"""生成一张带已知文字的多模态自检图：能读出验证码 = 模型支持看图。"""
import pathlib
import random
import sys

from PIL import Image, ImageDraw, ImageFont

sys.stdout.reconfigure(encoding='utf-8')

out = pathlib.Path(r'D:\0.computer\1.Python\ppt-helper\validation\multimodal_probe.png')
out.parent.mkdir(parents=True, exist_ok=True)

random.seed(20261019)
code = ''.join(random.choice('ABCDEFGHJKLMNPQRSTUVWXYZ23456789') for _ in range(4))
shape = random.choice(['red circle', 'blue triangle', 'green square'])

W, H = 640, 360
im = Image.new('RGB', (W, H), (246, 245, 244))
d = ImageDraw.Draw(im)
font = None
for c in [r'C:\Windows\Fonts\msyhbd.ttc', r'C:\Windows\Fonts\arialbd.ttf']:
    try:
        font = ImageFont.truetype(c, 96)
        break
    except Exception:
        pass
d.text((60, 90), code, fill=(171, 99, 43), font=font)

# 画个几何图形作为第二重校验
if shape == 'red circle':
    d.ellipse([430, 150, 570, 290], fill=(160, 47, 31))
elif shape == 'blue triangle':
    d.polygon([(500, 150), (580, 290), (420, 290)], fill=(40, 80, 160))
else:
    d.rectangle([430, 150, 570, 290], fill=(40, 120, 70))

d.text((60, 260), 'multimodal self-test', fill=(120, 110, 100), font=ImageFont.truetype(r'C:\Windows\Fonts\msyh.ttc', 28))
im.save(out)
print(f'probe -> {out}')
print(f'expected code={code} shape={shape}')
