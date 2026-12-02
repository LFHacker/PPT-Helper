import json
from pptx import Presentation
from pptx.util import Emu
src = r'C:\Users\Administrator\Desktop\PPT\2025.11.29坚守底线 不越红线（28页）.pptx'
p = Presentation(src)
out = []
for i, s in enumerate(p.slides, 1):
    shapes = []
    for sh in s.shapes:
        d = {"name": sh.name, "type": str(sh.shape_type),
             "x": round(Emu(sh.left).inches,2), "y": round(Emu(sh.top).inches,2),
             "w": round(Emu(sh.width).inches,2), "h": round(Emu(sh.height).inches,2)}
        if sh.has_text_frame:
            d["text"] = sh.text_frame.text
            sizes = set()
            fonts = set()
            for para in sh.text_frame.paragraphs:
                for r in para.runs:
                    if r.font.size: sizes.add(r.font.size.pt)
                    if r.font.name: fonts.add(r.font.name)
            d["sizes"] = sorted(sizes)
            d["fonts"] = sorted(fonts)
        if sh.shape_type == 13:
            d["image"] = sh.image.filename or sh.image.blob[:0]
            d["img_size"] = len(sh.image.blob)
        shapes.append(d)
    out.append({"slide": i, "layout": s.slide_layout.name, "shapes": shapes})
json.dump(out, open('template_dump.json','w',encoding='utf-8'), ensure_ascii=False, indent=1)
print("ok", len(out))
