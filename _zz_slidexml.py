# -*- coding: utf-8 -*-
"""Dump one slide's XML from a built pptx (pretty) for inspection."""
import sys, io, zipfile
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
from lxml import etree

P = r"D:\0.computer\1.Python\ppt-helper\work26-baiyi-qilian\out\_test.pptx"
idx = int(sys.argv[1]) if len(sys.argv) > 1 else 1
z = zipfile.ZipFile(P)
import re
slides = sorted([n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)],
                key=lambda n: int(re.findall(r"\d+", n)[-1]))
root = etree.fromstring(z.read(slides[idx - 1]))
print("###", slides[idx - 1])
print(etree.tostring(root, pretty_print=True, encoding="unicode"))
