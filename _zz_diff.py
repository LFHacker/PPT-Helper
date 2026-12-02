# -*- coding: utf-8 -*-
"""Compare two render folders page by page (mean abs diff)."""
import sys, io, os, glob
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
from PIL import Image, ImageChops
import numpy as np

A = sys.argv[1]
B = sys.argv[2]


def pages(d):
    out = {}
    for f in glob.glob(os.path.join(d, "*.PNG")):
        n = ''.join(c for c in os.path.basename(f) if c.isdigit())
        if n:
            out[int(n)] = f
    return out


pa, pb = pages(A), pages(B)
for n in sorted(set(pa) & set(pb)):
    a = Image.open(pa[n]).convert("RGB")
    b = Image.open(pb[n]).convert("RGB").resize(a.size)
    d = np.asarray(ImageChops.difference(a, b), dtype=np.int16)
    print(f"P{n:02d}  mean={d.mean():6.2f}  max={d.max():3d}")
