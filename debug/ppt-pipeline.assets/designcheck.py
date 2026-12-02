#!/usr/bin/env python3
"""designcheck —— 用"标杆实测参数"检查设计执行（A 侧的判据）。

所有阈值都来自 `layoutkit.py stats` 对标杆稿（B，22 页）的实测，不是我编的经验值：
    满版图页      23%（5/22）    → 允许 10~35%
    装饰件        中位 2 个/页    → 全篇为 0 视为"没有母题"
    字号阶梯      12 级，相邻级差中位 1.12×（最大 1.83×）
    正文最小字号   14pt           → 低于它就是在硬塞

检查 4 件事：
    DC-01 字号断层：相邻字号级差 > 标杆最大级差 × 1.2 → 提示（大标题+小字的网页海报感）
    DC-02 正文过小：< 标杆正文最小字号 → error
    DC-03 零装饰：全篇装饰件为 0 → 提示（缺统一母题）
    DC-04 满版图节奏：比例不在 10~35% → 提示（要么没有节奏，要么全是大图）

用法：
    python designcheck.py check <deck.pptx> [--params design_params.json]
    python designcheck.py params                 # 打印当前参数来源
"""

from __future__ import annotations

import argparse
import re
import io
import json
import statistics
import sys
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER

HERE = Path(__file__).resolve().parent
PARAMS = HERE / "design_params.json"

DEFAULT_PARAMS = {
    "font_gap_median": 1.12,
    "font_gap_max": 1.83,
    "min_body_font_px": 14,
    "decor_median": 2,
    "full_bleed_ratio": 0.23,
    "content_chars_median": 130,
}


class DesignError(RuntimeError):
    """可预期失败"""


def load_params(path: Path | None = None) -> dict:
    file = Path(path) if path else PARAMS
    params = dict(DEFAULT_PARAMS)
    if file.is_file():
        params.update({k: v for k, v in json.loads(file.read_text(encoding="utf-8-sig")).items()
                       if not isinstance(v, (list, dict))})
    return params


CREDIT_PAT = re.compile(
    r"(图\s*[：:]|来源|摄影|作者|图片|素材|致谢|CC[\s-]?BY|©|\(c\)|Wikimedia|Flickr|Unsplash|Pexels"
    r"|第\s*\d+\s*页|页码|官网)", re.I)


def _is_credit(text: str) -> bool:
    """判断这段字是不是图注/署名/来源/页码这类辅助文字。

    为什么单独判：正文字号硬规矩（≥14pt）是为了"别把内容缩成小字硬塞"，
    但合规署名（CC BY-SA 4.0、作者名、来源）**本来就该是小字**，
    用正文规矩去卡它，只会逼着人把署名放大或者干脆不署 —— 那是把合规往反方向推。
    """
    txt = (text or "").strip()
    if not txt:
        return False
    return bool(CREDIT_PAT.search(txt))

def fill_type(shape) -> str:
    """返回干净的类型名（PICTURE / SOLID / NONE …）。

    ⚠ 以前是 `str(fill.type).split(".")[-1].upper()`，而 python-pptx 的枚举 str()
    是 `PICTURE (6)` 这种带值的，结果永远不 == "PICTURE" —— 于是「图片填充」的
    freeform 一直没被算进满版图（DC-04 也一起瞎了）。这里统一剥掉 " (6)"。
    """
    try:
        raw = shape.fill.type
        if raw is None:
            return "NONE"
        name = str(raw).split(".")[-1]
        return name.split(" (")[0].strip().upper()
    except Exception:  # noqa: BLE001
        return "NONE"


def _picture_shapes(shapes) -> list[dict]:
    """递归收集"图片填充"形状（含组合内的），连同文字框一起返回。

    为什么要递归：很多模板把照片做成 **freeform + 图片填充**，并且装在组里。
    只看 `shape_type == PICTURE` 或只看顶层，会一张都数不到（实测某稿 21 页
    照片全是 freeform，按 PICTURE 找得到 0 张）。
    """
    pics: list[dict] = []
    texts: list[dict] = []

    def walk(items):
        for sh in items:
            if sh.shape_type is not None and "GROUP" in str(sh.shape_type):
                walk(sh.shapes)
                continue
            if sh.left is None or sh.top is None or not sh.width or not sh.height:
                continue
            box = (sh.left, sh.top, sh.width, sh.height)
            if fill_type(sh) == "PICTURE" or sh.shape_type == MSO_SHAPE_TYPE.PICTURE:
                pics.append({"box": box, "name": sh.name})
            elif sh.has_text_frame and sh.text_frame.text.strip():
                texts.append({"box": box, "text": sh.text_frame.text.strip()[:20]})

    walk(shapes)
    return pics, texts


def _overlap(a, b) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    x, y = max(ax, bx), max(ay, by)
    x2, y2 = min(ax + aw, bx + bw), min(ay + ah, by + bh)
    return 0.0 if (x2 <= x or y2 <= y) else float((x2 - x) * (y2 - y))


DECOR_HINTS = ("飘带", "丝绸", "线稿", "花纹", "装饰", "底纹", "光效", "祥云",
               "边框", "角标", "背景", "丝带", "笔触", "墨迹")


def is_decorative(sh) -> bool:
    """装饰层判定：透明 PNG 或名字带装饰关键词。

    为什么必须区分：标杆封面是"教材照片 + 飘带 + 线稿"的**故意叠放**，
    和"四张照片堆成一团"在坐标上长得一样。只看重叠率会把标杆判成不合格。
    """
    name = (getattr(sh, "name", "") or "")
    if any(k in name for k in DECOR_HINTS):
        return True
    try:
        if str(getattr(sh.image, "content_type", "")).lower().endswith("png"):
            from PIL import Image  # noqa: PLC0415
            import io as _io  # noqa: PLC0415
            im = Image.open(_io.BytesIO(sh.image.blob))
            if im.mode in ("RGBA", "LA") or "transparency" in im.info:
                return True
    except Exception:  # noqa: BLE001
        return False
    return False


def image_geometry(deck: Path, emu_per_inch: float = 914400.0) -> list[dict]:
    """图片摆放体检：越界 / 卡片互叠 / 卡片压字。

    真事故：一本 21 页稿子的照片被摆得到处重叠、压住标题、还出血到画布外，
    而所有门禁都说"绿" —— 因为没人检查图片的**几何**。视觉复核本该拦住它，
    但那次的"视觉记录"是脚本写死的、比成稿还早 3 分钟（见 judge.py gate 的 sha 绑定）。
    """
    prs = Presentation(str(deck))
    W, H = prs.slide_width, prs.slide_height
    total = float(W * H)
    tolerance = 0.08 * emu_per_inch      # 8% 英寸以内的出血不算错（压边是常见手法）
    findings: list[dict] = []

    def on_slide(box) -> bool:
        return _overlap(box, (0, 0, W, H)) > 0.05 * (box[2] * box[3])

    for i, slide in enumerate(prs.slides, 1):
        pics, texts = _picture_shapes(slide.shapes)
        if not pics:
            continue
        # 「卡片」= 画布上的正常图片。三类不算卡片：
        #   · 面积 > 3 倍画布：装饰性大图层（标杆第 1 页就有一张 528in 宽的底图，
        #     那是她的惯用手法，不是摆错）
        #   · 完全在画布外：看不见的图层
        #   · 覆盖 ≥60% 画布：满版背景，本来就该压住文字
        cards = [p for p in pics
                 if (p["box"][2] * p["box"][3]) / total < 0.50
                 and (p["box"][2] * p["box"][3]) / total <= 3.0
                 and on_slide(p["box"])]
        for p in cards:
            l, t, w, h = p["box"]
            if (l < -tolerance or t < -tolerance
                    or l + w > W + tolerance or t + h > H + tolerance):
                findings.append({
                    "code": "DC-05", "level": "error", "page": i,
                    "message": f"图片「{p['name']}」出血到画布外（{l/emu_per_inch:.2f},{t/emu_per_inch:.2f} "
                               f"{w/emu_per_inch:.2f}×{h/emu_per_inch:.2f} in）",
                    "fix": "把图片拉回版心；要满版出血就让边框超出画布 >5%，不要差一点点悬在外面",
                })
        for a in range(len(cards)):
            for b in range(a + 1, len(cards)):
                ra, rb = cards[a]["box"], cards[b]["box"]
                small = min(ra[2] * ra[3], rb[2] * rb[3])
                if small and _overlap(ra, rb) / small > 0.25:
                    findings.append({
                        "code": "DC-06", "level": "warn", "page": i,
                        "message": f"两张照片叠在一起：「{cards[a]['name']}」与「{cards[b]['name']}」"
                                   f"重叠 {_overlap(ra, rb)/small:.0%}",
                        "fix": "一张图一页只放一个位置：并排 / 上下 / 一大一小，不要互相压",
                    })
        for p in cards:
            for tx in texts:
                area = tx["box"][2] * tx["box"][3]
                if area and _overlap(p["box"], tx["box"]) / area > 0.30:
                    findings.append({
                        "code": "DC-07", "level": "warn", "page": i,
                        "message": f"图片「{p['name']}」压住文字「{tx['text']}」",
                        "fix": "文字退到图外，或给图加蒙版后把文字放到暗区；压字=投影必糊",
                    })
    return findings


def scan(deck: Path) -> dict:
    prs = Presentation(str(deck))
    width, height = prs.slide_width, prs.slide_height
    total_area = width * height
    pages = []
    for i, slide in enumerate(prs.slides, 1):
        sizes: set[int] = set()
        chars = 0
        credits = 0
        decor = 0
        image_area = 0.0
        for shape in slide.shapes:
            area = (shape.width or 0) * (shape.height or 0)
            ratio = area / total_area if total_area else 0
            if ratio < 0.015:
                decor += 1
            if shape.shape_type == MSO_SHAPE_TYPE.PICTURE or fill_type(shape) == "PICTURE":
                image_area += ratio
            if shape.has_text_frame and shape.text_frame.text.strip():
                chars += len(shape.text_frame.text.strip())
                for paragraph in shape.text_frame.paragraphs:
                    for run in paragraph.runs:
                        if not run.font.size:
                            continue
                        # 图注/署名/来源/页码 属于"辅助文字"，不受正文字号硬规矩约束：
                        # 合规署名（CC BY-SA 4.0 之类）本来就只能是小字，
                        # 11pt 的署名顶掉 DC-02 等于逼着人把署名放大或干脆不署。
                        if _is_credit(run.text):
                            credits += 1
                            continue
                        sizes.add(round(run.font.size.pt))
        pages.append({"page": i, "sizes": sorted(sizes, reverse=True), "chars": chars,
                      "decor": decor, "credits": credits,
                      "image_ratio": round(image_area, 3)})
    return {"pages": pages, "count": len(pages)}


def _text_units(text: str) -> float:
    """按 em 估算一行字宽：中文/全角 1.0，拉丁字母 0.52，数字/空格 0.55/0.30。"""
    total = 0.0
    for ch in text:
        o = ord(ch)
        if o > 0x2E80:          # CJK / 全角标点
            total += 1.0
        elif ch in " Iijl.,'|!":
            total += 0.30
        elif ch.isdigit():
            total += 0.55
        elif ch.isupper():
            total += 0.62
        else:
            total += 0.52
    return total


def text_overflow(deck: Path) -> list[dict]:
    """DC-08（**实验性，未接入门禁**）：文字溢出版面格（撑出形状边界、压到下面的元素）。

    ⚠ 2026-11-25 实测校准失败：按字符宽度估算，在标杆 B 第 20 页误报 56%（实际 PowerPoint 排版没溢出）。
    违反本仓库「新判据上线前标杆必须 0 命中」的规矩，所以**先不接门禁**。
    正确做法见 fontembed.export_slides()：用 PowerPoint `TextRange.BoundWidth/BoundHeight`
    拿真实排版尺寸，那是精确值，不靠估算。


    为什么要这一条：我们原有判据只看字号、几何、图片位置，**不看"这段字装不装得下"**。
    ppt-master 的 `svg_quality_checker` 靠文本框尺寸估溢出，实测在它的成品上抓到过
    44.6% 的真溢出（我们自己肉眼漏掉的），所以把这条原理搬到 pptx 层。
    原理相同：**按字符宽度估行数 × 行高**，与可用内框比。
    阈值取 15%（低于此值是正常排版留白/估算误差，报了就是误报）。
    """
    from pptx import Presentation  # noqa: PLC0415

    prs = Presentation(str(deck))
    out: list[dict] = []

    def walk(shapes, page_no):
        for sh in shapes:
            if sh.shape_type is not None and "GROUP" in str(sh.shape_type):
                walk(sh.shapes, page_no)
                continue
            if not sh.has_text_frame or not sh.text_frame.text.strip():
                continue
            if not sh.width or not sh.height:
                continue
            tf = sh.text_frame
            ml = tf.margin_left or 0
            mr = tf.margin_right or 0
            mt = tf.margin_top or 0
            mb = tf.margin_bottom or 0
            avail_w = sh.width - ml - mr
            avail_h = sh.height - mt - mb
            # 自动高度/自动缩放/极窄条：形状本身跟着文字变，判"溢出"没意义
            auto = getattr(tf, "auto_size", None)
            if auto is not None and str(auto) not in ("None", "NONE (0)", "0"):
                continue
            if avail_w < 137160 or avail_h < 137160:  # < 0.15 in
                continue
            wrap = bool(tf.word_wrap) if tf.word_wrap is not None else True

            need_h = 0.0
            worst_w = 0.0
            for para in tf.paragraphs:
                runs = [r for r in para.runs if r.text]
                if not runs:
                    continue
                # 一个段落里可能有多种字号，按最大值保守估
                size = max((r.font.size.pt for r in runs if r.font.size), default=0) or 0
                if not size:
                    # 没写字号 → 继承主题，按形状高度反推不可靠，跳过（宁可漏报不误报）
                    continue
                text = "".join(r.text for r in runs)
                line_w = _text_units(text) * size * 12700      # EMU
                worst_w = max(worst_w, line_w)
                lines = max(1, int(-(-line_w // avail_w))) if wrap else 1
                spacing = 1.22 if para.line_spacing is None else (
                    para.line_spacing if isinstance(para.line_spacing, float) else 1.22)
                need_h += lines * size * spacing * 12700
            if need_h <= 0:
                continue
            ratio = need_h / avail_h - 1.0
            h_ratio = (worst_w / avail_w - 1.0) if not wrap else -1.0
            worst = max(ratio, h_ratio)
            if worst <= 0.15:
                continue
            out.append({
                "code": "DC-08", "level": "warn", "page": page_no,
                "message": f"第{page_no:02d}页文字溢出版面格 {worst:.0%}"
                           f"（{'撑出宽度' if h_ratio >= ratio else '撑出高度'}）："
                           f"「{tf.text.strip()[:16]}…」",
                "fix": "缩短文字 / 拆成两页 / 调小字号或行距；硬塞的排版在放映时会压住下面的元素",
            })

    for idx, slide in enumerate(prs.slides, 1):
        walk(slide.shapes, idx)
    return out


def text_image_layout(deck: Path, gap_in: float = 0.3) -> list[dict]:
    """DC-09b：图文分栏（左文右图 / 右文左图 / 上文下图 / 下文上图）。

    用户口述的排版习惯：**图占住一条边，字占对边**，不允许图文交错堆中间。

    判据（逐个图找"对边伙伴"，比"整页包围盒"稳）：
      · 满版底图（图 ≥50%）属背景型，归 DC-09c 管，这里跳过；
      · 每张图（≥2% 版面）在平行方向上，只要能在对侧找到一块**文字**——
        两盒沿某轴相隔 ≥0.3in、另一轴投影重叠 ≥40% —— 就算"分栏成立"；
      · 找不到这样的伙伴、且又压着字（重叠 ≥30% 的较小者）→ 图文交错 → 报。

    校准：标杆 B 必须 0 命中（上一版把横贯整页的大标题算进包围盒，误报 14 处）。
    """
    from pptx import Presentation  # noqa: PLC0415

    prs = Presentation(str(deck))
    W, H = prs.slide_width, prs.slide_height
    total = float(W * H)
    gap = gap_in * 914400
    findings = []

    def ov(a0, a1, b0, b1):
        return max(0.0, min(a1, b1) - max(a0, b0))

    for page, slide in enumerate(prs.slides, 1):
        pics, texts = [], []
        for sh in slide.shapes:
            if sh.shape_type is not None and "GROUP" in str(sh.shape_type):
                continue
            if not sh.width or sh.left is None:
                continue
            b = (sh.left, sh.top, sh.width, sh.height)
            is_pic = sh.shape_type == MSO_SHAPE_TYPE.PICTURE or fill_type(sh) == "PICTURE"
            if is_pic:
                pics.append(b)
            elif sh.has_text_frame and sh.text_frame.text.strip():
                texts.append(b)
        if not pics or not texts:
            continue
        if sum(w * h for _, _, w, h in pics) / total >= 0.5:
            continue

        def adjacent(p, q):
            """p=图，q=字：是否构成"对边分栏"。"""
            px, py, pw, ph = p
            qx, qy, qw, qh = q
            h_common = ov(py, py + ph, qy, qy + qh) / max(1.0, min(ph, qh))
            v_common = ov(px, px + pw, qx, qx + qw) / max(1.0, min(pw, qw))
            side = (px + pw + gap <= qx) or (qx + qw + gap <= px)
            stack = (py + ph + gap <= qy) or (qy + qh + gap <= py)
            return (side and h_common >= 0.40) or (stack and v_common >= 0.40)

        for p in pics:
            area_r = (p[2] * p[3]) / total
            if area_r < 0.02:
                continue
            if any(adjacent(p, q) for q in texts):
                continue
            ix = ov(p[0], p[0] + p[2], min(q[0] for q in texts), max(q[0] + q[2] for q in texts))
            worst = 0.0
            for q in texts:
                i2 = ov(p[0], p[0] + p[2], q[0], q[0] + q[2]) * ov(p[1], p[1] + p[3], q[1], q[1] + q[3])
                small = min(p[2] * p[3], q[2] * q[3])
                if small > 0:
                    worst = max(worst, i2 / small)
            if worst >= 0.30:
                findings.append({
                    "code": "DC-09b", "level": "warn", "page": page,
                    "message": f"第{page:02d}页图文交错（压住文字 {worst:.0%}，且找不到对边分栏）："
                               f"既不是左右分栏也不是上下分栏",
                    "fix": "把图挪到一条边、字放对边：左文右图 / 右文左图 / 上文下图 / 下文上图（间隙 ≥0.3in）",
                })
    return findings


def _wcag_lum(rgb):
    """WCAG 相对亮度（sRGB）。"""
    def ch(v):
        v = v / 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def _contrast(c1, c2) -> float:
    l1, l2 = _wcag_lum(c1), _wcag_lum(c2)
    if l1 < l2:
        l1, l2 = l2, l1
    return (l1 + 0.05) / (l2 + 0.05)


def background_contrast(deck: Path, min_ratio: float = 4.5) -> list[dict]:
    """DC-09c：满版图上压字，文字与底的对比度必须 ≥4.5:1（WCAG AA）。

    为什么单列一条：DC-07 只管"图有没有压字"，管不了"压上去还读不读得出"。
    实测教训：一本稿子的引文用了奶油色小字压在浅色照片上，肉眼几乎看不见，
    但所有几何门禁都是绿的。

    做法：从**原始图片**裁出文字覆盖区域（此时还没有文字，是纯背景），
    按文字颜色取"最不利"的亮度分位，算 WCAG 对比度。
    """
    from PIL import Image  # noqa: PLC0415
    from pptx import Presentation  # noqa: PLC0415

    prs = Presentation(str(deck))
    W, H = prs.slide_width, prs.slide_height
    total = float(W * H)
    findings = []
    for page, slide in enumerate(prs.slides, 1):
        bg_shape = None
        for sh in slide.shapes:
            if not sh.width or sh.left is None:
                continue
            is_pic = sh.shape_type == MSO_SHAPE_TYPE.PICTURE or fill_type(sh) == "PICTURE"
            if is_pic and (sh.width * sh.height) / total >= 0.5:
                bg_shape = sh
                break
        if bg_shape is None:
            continue
        try:
            blob = bg_shape.image.blob
            img = Image.open(io.BytesIO(blob)).convert("RGB")
        except Exception:  # noqa: BLE001
            continue
        bx, by, bw, bh = bg_shape.left, bg_shape.top, bg_shape.width, bg_shape.height
        iw, ih = img.size
        worst = (99.0, "", 0)
        for sh in slide.shapes:
            if sh is bg_shape or not sh.has_text_frame or not sh.text_frame.text.strip():
                continue
            if not sh.width or sh.left is None:
                continue
            # 文字框投到图片像素坐标
            x0 = max(0, int((sh.left - bx) / bw * iw))
            x1 = min(iw, int((sh.left + sh.width - bx) / bw * iw))
            y0 = max(0, int((sh.top - by) / bh * ih))
            y1 = min(ih, int((sh.top + sh.height - by) / bh * ih))
            if x1 - x0 < 8 or y1 - y0 < 8:
                continue
            crop = img.crop((x0, y0, x1, y1))
            # 文字颜色：取第一个有显式颜色的 run，没有就按背景明暗推断
            color = None
            for para in sh.text_frame.paragraphs:
                for run in para.runs:
                    try:
                        if run.font.color and run.font.color.rgb is not None:
                            color = tuple(int(str(run.font.color.rgb)[i:i + 2], 16) for i in (0, 2, 4))
                            break
                    except Exception:  # noqa: BLE001
                        continue
                if color:
                    break
            px = list(crop.getdata())
            lums = sorted(_wcag_lum(p) for p in px)
            # 保守取"最不利"的一侧：文字亮就看最亮的底，文字暗就看最暗的底
            if color is None:
                color = (255, 255, 255) if lums[len(lums) // 2] < 0.18 else (20, 20, 20)
            t_lum = _wcag_lum(color)
            idx = int(len(lums) * 0.9) if t_lum > 0.18 else int(len(lums) * 0.1)
            bg_lum = lums[max(0, min(len(lums) - 1, idx))]
            ratio = (max(t_lum, bg_lum) + 0.05) / (min(t_lum, bg_lum) + 0.05)
            if ratio < worst[0]:
                worst = (ratio, sh.text_frame.text.strip()[:14], len(px))
        if worst[0] < min_ratio:
            findings.append({
                "code": "DC-09c", "level": "error", "page": page,
                "message": f"第{page:02d}页背景图上的字对比度只有 {worst[0]:.1f}:1"
                           f"（要求 ≥{min_ratio}:1）：「{worst[1]}…」",
                "fix": "给图加洗白/压暗/局部蒙版，或换深色（浅底）/浅色（深底）文字",
            })
    return findings


def cmd_contrast(args: argparse.Namespace) -> int:
    """DC-09c 诊断（**不进门禁**）。"""
    findings = background_contrast(Path(args.deck))
    if not findings:
        print("✓ 没有满版图压字，或都达标")
        return 0
    print("⚠ 以下对比度是按 pptx 里的取色算的，**可能与渲染不符**（主题色/描边取不到），")
    print("   只作参考；要定论请看渲染图。")
    for f in findings:
        print("  · " + f["message"])
    return 0

def point_cards(deck: Path, min_points: int = 3) -> list[dict]:
    """DC-09a（诊断）：并列要点页里，每个点该配一张小图（用户："光文字太单调"）。

    "并列要点"的识别（保守，宁可漏也不误报）：
      · 文本块：有字、单块面积 ≥1% 版面、字数 ≤40（一句话，不是段落）；
      · 同一行（top 相差 ≤0.35in）或同一列（left 相差 ≤0.35in）有 ≥3 块；
      · 这些块的宽高彼此相差 ≤25%（尺寸一致才像"一条条并列"）。
    每个点算"配了图"的条件：存在一张非文字形状（图/图形），面积占版面 1%~15%，
    并且与这个文本块的距离 ≤0.35in（相邻或包住）。
    输出是 info 级，只报告不判错。
    """
    from pptx import Presentation  # noqa: PLC0415

    prs = Presentation(str(deck))
    W, H = prs.slide_width, prs.slide_height
    total = float(W * H)
    tol = int(0.35 * 914400)
    out = []
    for page, slide in enumerate(prs.slides, 1):
        texts, pics = [], []
        for sh in slide.shapes:
            if sh.shape_type is not None and "GROUP" in str(sh.shape_type):
                continue
            if not sh.width or sh.left is None:
                continue
            b = (sh.left, sh.top, sh.width, sh.height)
            is_pic = sh.shape_type == MSO_SHAPE_TYPE.PICTURE or fill_type(sh) == "PICTURE"
            if is_pic:
                pics.append(b)
                continue
            if sh.has_text_frame and sh.text_frame.text.strip():
                body = sh.text_frame.text.strip()
                if len(body) <= 40 and (b[2] * b[3]) / total >= 0.01:
                    texts.append((b, body))
        if len(texts) < min_points:
            continue

        def similar(a, b):
            return (abs(a[2] - b[2]) <= 0.25 * max(a[2], b[2]) and
                    abs(a[3] - b[3]) <= 0.35 * max(a[3], b[3]))

        groups = []
        # 按行聚
        row = []
        for item in sorted(texts, key=lambda x: (x[0][1], x[0][0])):
            if row and abs(item[0][1] - row[0][0][1]) <= tol and similar(item[0], row[0][0]):
                row.append(item)
            else:
                if len(row) >= min_points:
                    groups.append(row)
                row = [item]
        if len(row) >= min_points:
            groups.append(row)
        # 按列聚
        col = []
        for item in sorted(texts, key=lambda x: (x[0][0], x[0][1])):
            if col and abs(item[0][0] - col[0][0][0]) <= tol and similar(item[0], col[0][0]):
                col.append(item)
            else:
                if len(col) >= min_points:
                    groups.append(col)
                col = [item]
        if len(col) >= min_points:
            groups.append(col)

        if not groups:
            continue
        for g in groups:
            with_pic = 0
            for (b, _txt) in g:
                hit = False
                for p in pics:
                    if not (0.01 <= (p[2] * p[3]) / total <= 0.15):
                        continue
                    dx = max(0, max(b[0], p[0]) - min(b[0] + b[2], p[0] + p[2]))
                    dy = max(0, max(b[1], p[1]) - min(b[1] + b[3], p[1] + p[3]))
                    if dx <= tol and dy <= tol:
                        hit = True
                        break
                if hit:
                    with_pic += 1
            out.append({
                "code": "DC-09a", "level": "info", "page": page,
                "points": len(g),
                "with_image": with_pic,
                "message": f"第{page:02d}页有 {len(g)} 个并列要点，其中 {with_pic} 个配了小图"
                           f"（建议 ≥2/3，即 ≥{-(-2 * len(g) // 3)} 个）",
            })
    return out


def cmd_points(args: argparse.Namespace) -> int:
    """DC-09a 诊断（**不进门禁**）：只报告哪些页有并列要点、配了几个小图。"""
    rows = point_cards(Path(args.deck))
    if not rows:
        print("✓ 没有识别出并列要点页（或都还没配图需求）")
        return 0
    for r in rows:
        need = -(-2 * r["points"] // 3)
        flag = "✓" if r["with_image"] >= need else "·"
        print(f"  {flag} {r['message']}")
    short = [r for r in rows if r["with_image"] < -(-2 * r["points"] // 3)]
    print(f"\n共 {len(rows)} 组并列要点，其中 {len(short)} 组的配图不足（建议 ≥2/3 的点带小图）")
    return 0


CALLIGRAPHY = ("华文行楷", "华康行楷体 W5", "华康魏碑W7(P)", "华文新魏")


def font_tier_rules(deck: Path) -> list[dict]:
    """DC-14 / DC-13 / DC-12：字体分层、字号双峰、字数预算。

    来自标杆（26 页实测）：
      · 书法体只出现在 44~80pt（封面/章节/尾页），一次都没上过小字号；
      · 字号是双峰：标题 36~80，阅读 22~28，**29~35 完全空缺**；
      · 内容页均 76 字，最多 181 字。
    """
    from pptx import Presentation  # noqa: PLC0415

    prs = Presentation(str(deck))
    findings = []
    _seen: set = set()
    for page, slide in enumerate(prs.slides, 1):
        chars = 0
        for sh in slide.shapes:
            if not sh.has_text_frame or not sh.text_frame.text.strip():
                continue
            import re as _re
            chars += len(_re.sub(r"\s", "", sh.text_frame.text))
            for para in sh.text_frame.paragraphs:
                for run in para.runs:
                    size = run.font.size.pt if run.font.size else None
                    face = None
                    try:
                        face = run.font.name
                    except Exception:  # noqa: BLE001
                        face = None
                    if face and size:
                        key = (page, round(size), face)
                        if key in _seen:
                            continue
                        _seen.add(key)
                        if any(c in face for c in CALLIGRAPHY) and size < 22:
                            findings.append({
                                "code": "DC-14", "level": "error", "page": page,
                                "message": f"第{page:02d}页书法体「{face}」用在 {size:.0f}pt（<22pt 会发虚）："
                                           f"小字号请换黑体或方正楷体_GBK",
                                "fix": "书法体只做 ≥44pt 标题；正文/小标题换工整字体",
                            })
                        if 29 <= size <= 35:
                            findings.append({
                                "code": "DC-13", "level": "warn", "page": page,
                                "message": f"第{page:02d}页字号 {size:.0f}pt 落在 29~35 空档"
                                           f"（标杆此区间 0 处：要么抬到 ≥36 当标题，要么压到 ≤28 当正文）",
                                "fix": "按双峰调整：标题 ≥36pt，正文 22~28pt",
                            })
        if chars > 300:
            findings.append({
                "code": "DC-12", "level": "warn", "page": page,
                "message": f"第{page:02d}页 {chars} 字，超过 300 字（四本标杆实测 75~588，均 150~190）",
                "fix": "拆页或把句子改成短语标签；细节留给口头讲",
            })
    return findings


def palette_count(deck: Path, limit: int = 3) -> list[dict]:
    """DC-16：正文/标题颜色种类 >3 种 → warn（标杆只用 深红/近黑/白 三色）。"""
    from pptx import Presentation  # noqa: PLC0415

    prs = Presentation(str(deck))
    colors = {}
    for page, slide in enumerate(prs.slides, 1):
        for sh in slide.shapes:
            if not sh.has_text_frame or not sh.text_frame.text.strip():
                continue
            for para in sh.text_frame.paragraphs:
                for run in para.runs:
                    # 只统计**正文级**（<24pt）的彩色：标题/短标签上的金色强调是合法的，
                    # 全算进去会把"金色数字"也压掉（实测把一本稿的彩色从 10 压到 0，页面变素）
                    if run.font.size and run.font.size.pt >= 24:
                        continue
                    try:
                        rgb = run.font.color.rgb
                        key = str(rgb)
                    except Exception:  # noqa: BLE001
                        continue
                    colors.setdefault(key, set()).add(page)
    # 白/黑不算"主色"，只算有彩色系
    def is_neutral(k: str) -> bool:
        try:
            v = k.upper()
            r, g, b = int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16)
        except Exception:  # noqa: BLE001
            return True
        return max(r, g, b) - min(r, g, b) < 24 or max(r, g, b) > 235 or max(r, g, b) < 40

    chromatics = {k: v for k, v in colors.items() if not is_neutral(k)}
    if len(chromatics) > limit:
        top = "、".join(f"#{k}({len(v)}页)" for k, v in
                        sorted(chromatics.items(), key=lambda kv: -len(kv[1]))[:6])
        return [{
            "code": "DC-16", "level": "warn", "page": 0,
            "message": f"文字有彩色 {len(chromatics)} 种（建议 ≤{limit}）：{top}",
            "fix": "收敛到「深红标题 + 近黑正文 + 白（压色底）」，多余的色用图形而不是字",
        }]
    return []


# ── DC-19 / DC-20：标题位置不许放叙述句（2026-12-02 实测重写）
#
# 起因：用户报「AI 做的 PPT，材料里的内容直接放在标题位置」。
# 旧实现是 2026-12-01 加的 DC-17/DC-18（标题写成整句 / 标题与正文粘一段），
# 2026-12-02 在 3 份人类稿（明天汇报 31 页、标杆A 26 页、标杆B 22 页）上实测后全部废弃：
#
#   旧判据                 人类稿         AI 稿      结论
#   DC-17 句末标点          5 次           0 次      方向反了（人类引用原文会加句号）
#   DC-17 判断词白名单      3 次（全误报） 0 次      含「要」「是」的合格标题被误杀
#   DC-18 冒号后长内容      49 次（全误报）15 次     冒号小标题是标杆核心版式
#   新 DC-17 长度上限       40 字仍有案例   26 字     完全重叠，长度不可分
#
# 站得住的两条来自「加粗短块 = 标题层」这个实测规律
# （人类稿：加粗层是标题、正文条目不粗；AI 稿：把正文句塞进了加粗层）：
#
#   判据                          人类 552 条    AI 90 条
#   加粗块带完成体「了」            0 条           6 条（6.7%）
#   加粗块带口语推进连接            0 条           1 条
#
# 注意编号：DC-17 已被 leftovers.py（遗留模板文字）占用，
# DC-18 已被 tplfidelity.py（模板保真）占用，本模块过去占用这两个编号是冲突，一并改掉。
LE_INSIDE = ("为了", "除了", "了解", "了不起", "了结", "受不了", "罢了",
             "饿了么", "明了", "明了", "罢了", "为了")
# 口语推进连接：人类标题从不这么写，实测 0/552
CONNECT_WORDS = ("也随之", "于是", "就得", "也就", "反而", "才行", "才好")
# 候选上限：超过 30 字的块按正文处理——人类会把正文段落加粗（标杆A 有 33~40 字的加粗正文）
TITLE_CAND_MAX = 30
TITLE_PH_TYPES = {PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE,
                  PP_PLACEHOLDER.VERTICAL_TITLE}
TITLE_NAME_HINT = ("标题", "title")


def _walk_shapes(shapes):
    for sh in shapes:
        try:
            if sh.shape_type == MSO_SHAPE_TYPE.GROUP:
                yield from _walk_shapes(sh.shapes)
                continue
        except Exception:
            pass
        yield sh


def _para_text(para) -> str:
    return "".join(r.text for r in para.runs).strip()


def _norm_text(text: str) -> str:
    return "".join(ch for ch in text if ch.strip())


def _has_completion_le(text: str) -> bool:
    """带完成体「了」。排除「为了/了解/饿了么」这类词内的「了」。"""
    if "了" not in text:
        return False
    s = text
    for word in LE_INSIDE:
        s = s.replace(word, "")
    return "了" in s


def title_blocks(slide) -> list[tuple[str, str]]:
    """被当作标题层排版的短块，返回 [(净文本, 来源)]。

    三档来源，任一命中即算（顺序即优先级，用于报告来源）：
      1. 占位符角色 TITLE / CENTER_TITLE
      2. 形状名含「标题 / title」
      3. 段落加粗
    纯数字、单字、模板残留（「单击此处添加标题」这类）不算。
    """
    out: list[tuple[str, str]] = []
    for sh in _walk_shapes(slide.shapes):
        if not getattr(sh, "has_text_frame", False):
            continue
        try:
            by_ph = bool(sh.is_placeholder and sh.placeholder_format.type in TITLE_PH_TYPES)
        except Exception:
            by_ph = False
        by_name = any(h.lower() in str(sh.name or "").lower() for h in TITLE_NAME_HINT)
        for para in sh.text_frame.paragraphs:
            text = _norm_text(_para_text(para))
            if not text or len(text) > TITLE_CAND_MAX:
                continue
            if any(r in text for r in RESIDUE_HINTS):
                continue
            if _is_numberish(text):
                continue
            bold = any(r.font.bold for r in para.runs)
            if by_ph:
                out.append((text, "占位符"))
            elif by_name:
                out.append((text, "形状名"))
            elif bold:
                out.append((text, "加粗"))
    return out


# 模板自带的占位提示语，不算标题（实测明天汇报 P03 有「单机添加」「标题文本内容」）
RESIDUE_HINTS = ("单机添加", "标题文本内容", "单击此处", "点击此处", "在此输入", "Lorem")


def _is_numberish(text: str) -> bool:
    """纯数字 / 纯符号 / 单字标签不当标题。"""
    if len(text) <= 1:
        return True
    return all(not ch.isalnum() for ch in text) or text.isdigit()


def headline_rules(deck: Path) -> list[dict]:
    findings: list[dict] = []
    try:
        prs = Presentation(str(deck))
    except Exception:
        return findings
    for i, slide in enumerate(prs.slides, 1):
        for text, source in title_blocks(slide):
            if _has_completion_le(text):
                findings.append({
                    "code": "DC-19", "level": "warn", "page": i,
                    "message": f"标题位出现叙述句（{source}，带完成体「了」）：「{text[:24]}」",
                    "fix": ("标题只放概括（名词短语或动宾短语）；这句是叙述，移到正文第一句。"
                            "若整句是引文（如党史标准表述），保留并在此页备注说明来源"),
                })
            hits = [w for w in CONNECT_WORDS if w in text]
            if hits:
                findings.append({
                    "code": "DC-20", "level": "error", "page": i,
                    "message": f"标题位带口语推进连接（{source}，{hits[0]}）：「{text[:24]}」",
                    "fix": "材料原句被放到了标题位。把整句移到正文，标题重写成概括这页的短语",
                })
    return findings


def check(deck: Path, params: dict) -> list[dict]:
    data = scan(deck)
    pages = data["pages"]
    if not pages:
        raise DesignError("PPTX 里没有页面")
    findings: list[dict] = []

    allowed_gap = round(params["font_gap_max"] * 1.2, 2)
    for page in pages:
        sizes = page["sizes"]
        if len(sizes) >= 2:
            gaps = [round(a / b, 2) for a, b in zip(sizes, sizes[1:]) if b]
            worst = max(gaps) if gaps else 0
            if worst > allowed_gap:
                findings.append({
                    "code": "DC-01", "level": "warn", "page": page["page"],
                    "message": f"字号断层：相邻级差 {worst:.2f}× > {allowed_gap}×（标杆最大 {params['font_gap_max']}×）",
                    "fix": "补中间级（如 40/28/20/16），别用「大标题 + 小正文」的网页海报式对比",
                })
        if sizes and min(sizes) < params["min_body_font_px"]:
            findings.append({
                "code": "DC-02", "level": "error", "page": page["page"],
                "message": f"正文 {min(sizes)}pt < 标杆最小 {params['min_body_font_px']}pt",
                "fix": "字号提到 14pt 以上；放不下就减少字数或拆页，不要缩字",
            })

    decor_median = statistics.median([p["decor"] for p in pages])
    if decor_median < 1:
        findings.append({
            "code": "DC-03", "level": "warn", "page": 0,
            "message": f"全篇装饰件中位 {decor_median:.0f}（标杆 {params['decor_median']}）：没有统一母题",
            "fix": "加一个可复用的装饰母题（细线/笔触/角标），每页 1~3 处，位置固定",
        })

    full_bleed = sum(1 for p in pages if p["image_ratio"] >= 0.8) / len(pages)
    low, high = 0.10, 0.35
    if not low <= full_bleed <= high:
        findings.append({
            "code": "DC-04", "level": "warn", "page": 0,
            "message": f"满版图页 {full_bleed:.0%}（标杆 {params['full_bleed_ratio']:.0%}）："
                       f"应在 {low:.0%}~{high:.0%}",
            "fix": "每 4~5 页放一张满版图做节奏；一张都没有会变成纯文档，全是图又没有文字呼吸",
        })
    findings.extend(image_geometry(deck))
    findings.extend(text_image_layout(deck))
    findings.extend(font_tier_rules(deck))
    findings.extend(palette_count(deck))
    findings.extend(headline_rules(deck))
    # DC-09c 暂不接入门禁：取色不可靠（主题色/继承色取不到 → 退化成白字），
    # 在标杆 B 的 P2/P7/P12（洗白照片+橙字）上算出 1.3:1，与肉眼不符。
    # 诊断入口：designcheck.py contrast <deck>（只报告，不判错）
    # findings.extend(background_contrast(deck))
    # DC-08（文字溢出）暂不接入：估算器实测在标杆第 20 页误报（估 56%，实际没溢出），
    # 违反「新判据标杆必须 0 命中」。待接 PowerPoint COM 精确测量（见 fontembed.export_slides 的做法）再上线。
    # findings.extend(text_overflow(deck))
    return findings


def cmd_check(args: argparse.Namespace) -> int:
    deck = Path(args.deck)
    if not deck.is_file():
        raise DesignError(f"找不到文件：{deck}")
    params = load_params(Path(args.params) if args.params else None)
    findings = check(deck, params)
    errors = [f for f in findings if f["level"] == "error"]
    warns = [f for f in findings if f["level"] == "warn"]
    for f in warns:
        print(f"  · [{('第%02d页' % f['page']) if f['page'] else '全篇'}] {f['code']}：{f['message']}")
        print(f"      → {f['fix']}")
    if errors:
        print("设计执行未通过：")
        for f in errors:
            print(f"  ✗ [第{f['page']:02d}页] {f['code']}：{f['message']}")
            print(f"      → {f['fix']}")
    print(f"共 {len(findings)} 条（error {len(errors)} / 提示 {len(warns)}）；"
          f"阈值来自标杆实测：{params.get('source', '内置默认值')}")
    return 2 if errors else 0


def cmd_params(args: argparse.Namespace) -> int:
    params = load_params()
    print("当前设计参数（来源：layoutkit.py stats 对标杆稿的实测）")
    for key, value in params.items():
        print(f"  {key:<22}{value}")
    return 0


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        sys.stderr.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass

    parser = argparse.ArgumentParser(description="按标杆实测参数检查设计执行")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("contrast", help="DC-09c 诊断：满版图上文字对比度（仅供参考，取色不可靠）")
    p.add_argument("deck")
    p.set_defaults(func=cmd_contrast)
    p = sub.add_parser("points", help="DC-09a 诊断：并列要点页有没有给每个点配小图")
    p.add_argument("deck")
    p.set_defaults(func=cmd_points)

    p = sub.add_parser("check", help="检查一份 pptx")
    p.add_argument("deck")
    p.add_argument("--params")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("params", help="打印参数来源与取值")
    p.set_defaults(func=cmd_params)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except DesignError as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
