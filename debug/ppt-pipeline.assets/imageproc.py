#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""imageproc.py —— 图片处理门禁（把"流程"写成 if/else，不许 AI 自由发挥）

强制链（少一步就不放行）：
    搜到图 → 视觉核对是否贴合本页 → 判断要不要处理 → 选工具并读该工具说明
          → 处理 → 过 check → 才允许进 PPT

检查依据：项目根目录的 images_plan.json（每张图一条记录）。
每个动作都要有人在记录里写明"为什么"，而不是让 AI 心里想一下就算。

用法：
    python imageproc.py "<项目目录>"              # 检查，exit 0=通过 / 2=不通过 / 3=没跑
    python imageproc.py "<项目目录>" --init       # 生成一份待填模板
    python imageproc.py "<项目目录>" --json       # 机器可读输出
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys

try:
    from pptx import Presentation
    from pptx.oxml.ns import qn
except ImportError:                   # 没装 python-pptx 时文字类检查仍要能跑
    Presentation = None               # type: ignore[assignment]

    def qn(tag):                      # type: ignore[misc]
        return tag


# control-console encoding guard: Windows default is GBK, printing checked-mark/Chinese
# raises UnicodeEncodeError and kills the gate even on a pass. Keep ASCII-safe fallback.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL_DOCS = HERE / '图片工具说明'
PLAN_NAME = 'images_plan.json'

# 美化类工具：不在"标杆常用三样"里的，必须逐条给理由
# 页角色 → 图应占版面的区间（这是"图该多大"的唯一判据，与模板留了多大的框无关）
# 依据：标杆 6 本 206 张可见图，满版 12.6% / 大图 11.7% / 中图 43.7% / 点位 18% / 小图 14%
ROLE_BANDS = {
    'background': (0.70, 1.00),   # 封面/章节/结尾：满版
    'case':       (0.25, 0.60),   # 案例/现场/实物/人物：半版大图（下限 25%，低于它就要说"图太小"）
    'evidence':   (0.02, 0.15),   # 证据/证件/成组陈列：小图、等高等宽
    'icon':       (0.00, 0.02),   # 图标
}

BEAUTY_COMMON = {'shadow', 'border', 'rounded'}          # 标杆 20.9% / 8.3% / 2.4%
BEAUTY_RARE = {'glow', 'softedge', 'reflection', 'blur', 'effect:glow',
               'effect:softedge', 'effect:reflection', 'threeD', 'effect:threeD',
               'duotone', 'shadowlong', 'card3d', 'grain', 'halftone'}
NEED_TOOLS = {'cover', 'contain', 'scale', 'framefit', 'facecrop', 'todpi'}


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open('rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def known_tools() -> set[str]:
    """工具注册表：imagetool 的动作 + effects 的效果 + 配方。"""
    names: set[str] = set()
    try:
        sys.path.insert(0, str(HERE))
        import imagetool                                        # noqa: WPS433
        names |= set(imagetool.ACTIONS)
        names |= {'recipe:' + r for r in ('full_bleed', 'side', 'point_card', 'thumb')}
    except Exception:                                           # noqa: BLE001
        names |= {'probe', 'check', 'cover', 'scale'}
    names |= {'effect:' + e for e in ('glow', 'shadow', 'softedge', 'reflection', 'threeD')}
    return names


def check(root: Path, deck_hint: bool = False) -> tuple[list[str], list[str], int]:
    """返回 (hard_errors, warnings, items_checked)。"""
    err: list[str] = []
    warn: list[str] = []
    plan_p = root / PLAN_NAME
    # 纯文字稿（没有 images/ 也没有 images_plan.json，且没传成品）不该被图片关卡住
    if not plan_p.is_file() and not (root / "images").is_dir() and not deck_hint:
        return [], [], 0
    if not plan_p.is_file():
        return [f'IMG-01 缺少 {PLAN_NAME}：任何一张图进 PPT 之前都必须先有处理记录'], [], 0
    try:
        plan = json.loads(plan_p.read_text(encoding='utf-8'))
    except json.JSONDecodeError as e:
        return [f'IMG-01 {PLAN_NAME} 不是合法 JSON：{e}'], [], 0

    items = plan.get('items') or []
    if not items:
        return ['IMG-01 items 为空：等于什么都没判断'], [], 0

    tools_known = known_tools()
    seen: dict[str, list[int]] = {}

    for i, it in enumerate(items, 1):
        tag = f'第 {it.get("page", "?")} 页/{it.get("slot", "?")}'

        # ── IMG-02 必须写清"这页要什么图" + 来源
        if not str(it.get('need') or '').strip():
            err.append(f'IMG-02 {tag}：没写 need（这一页到底要什么图）')
        collect = it.get('collect') or {}
        src_p = collect.get('path')
        if not src_p:
            err.append(f'IMG-02 {tag}：没写 collect.path（图从哪来）')
        else:
            sp = (root / src_p) if not Path(src_p).is_absolute() else Path(src_p)
            if not sp.is_file():
                err.append(f'IMG-02 {tag}：collect.path 不存在 → {src_p}')

        # ── IMG-03 视觉核对（这一步是整条链的核心，不许跳过）
        vc = it.get('visual_check') or {}
        if vc.get('done') is not True:
            err.append(f'IMG-03 {tag}：没做视觉核对（visual_check.done 必须为 true）')
        elif vc.get('fits') is not True:
            err.append(f'IMG-03 {tag}：视觉核对结论是不贴合（fits=false）—— 换图，不许凑')
        elif not str(vc.get('reason') or '').strip():
            err.append(f'IMG-03 {tag}：视觉核对没写理由（凭什么说它贴合）')

        # ── IMG-04 处理决策必须显式写
        tr = it.get('treatment') or {}
        if 'needed' not in tr:
            err.append(f'IMG-04 {tag}：没写 treatment.needed（要不要处理，必须明说）')
            continue
        used = tr.get('tools') or []

        if tr.get('needed') is False:
            if used:
                err.append(f'IMG-04 {tag}：needed=false 却列了工具 {used}')
            if not str(tr.get('why') or '').strip():
                err.append(f'IMG-04 {tag}：决定不处理，必须写 why（为什么原图就能用）')
            continue

        # ── IMG-05 选了工具就要能对上注册表
        if not used:
            err.append(f'IMG-05 {tag}：needed=true 但没列 tools')
        for t in used:
            if t not in tools_known:
                err.append(f'IMG-05 {tag}：工具 {t} 不在注册表里（拼错或不存在）')
            # ── IMG-06 必须有这份工具的说明文档（强制"先读文档"）
            doc = TOOL_DOCS / (str(t).replace(':', '_') + '.md')
            if not doc.is_file():
                err.append(f'IMG-06 {tag}：工具 {t} 没有说明文档，禁止使用')

        # ── IMG-09 非常用美化：真的用了就必须 why_rare（rejected 里的理由不算 —— 那是"不用"的理由）
        for t in used:
            if t in BEAUTY_RARE and not str(tr.get('why_rare') or '').strip():
                err.append(f'IMG-09 {tag}：{t} 是标杆里几乎不用的美化手段，'
                           f'必须写 treatment.why_rare 说明为什么本页非它不可')

        # ── IMG-12 同一条记录里，一个工具不能既"用了"又"拒绝"（自相矛盾）
        rej_tools = {str((x or {}).get('tool')) for x in (tr.get('rejected') or [])}
        both = set(used) & rej_tools
        if both:
            err.append(f'IMG-12 {tag}：工具 {sorted(both)} 同时出现在 tools 和 rejected 里')

        # ── IMG-07 产物必须真的存在，且确实变过
        out = it.get('output') or {}
        op = out.get('path')
        if not op:
            err.append(f'IMG-07 {tag}：needed=true 但没写 output.path')
            continue
        opath = (root / op) if not Path(op).is_absolute() else Path(op)
        if not opath.is_file():
            err.append(f'IMG-07 {tag}：output.path 不存在 → {op}')
            continue
        if src_p:
            sp = (root / src_p) if not Path(src_p).is_absolute() else Path(src_p)
            if sp.is_file() and sha256(sp) == sha256(opath):
                err.append(f'IMG-07 {tag}：输出与原图字节相同 —— 声称处理过，其实没处理')

        # ── IMG-08 必须过图片检查
        ck = out.get('check') or {}
        if ck.get('ok') is not True:
            err.append(f'IMG-08 {tag}：输出没过 check（分辨率/拉伸/对比度）')
        # ── IMG-11 工具报告"没做成"时不许放行
        if out.get('effected') is False:
            err.append(f'IMG-11 {tag}：工具有效性为 false（效果没做成），不能这样放进去')

        # ── IMG-17 图区尺寸由"页角色"决定，不由模板图位决定
        role = str(it.get('role') or '').strip()
        if role not in ROLE_BANDS:
            err.append(f'IMG-17 {tag}：没写 role（background/case/evidence/icon 之一）—— '
                       f'图该多大由页角色决定，不是"模板留多大就多大"')

        # ── IMG-13 处理后的视觉复核：效果差就打回（这一步不能只靠 AI 自说自话）
        rv = (tr.get('result_check') or {})
        if rv.get('done') is not True:
            err.append(f'IMG-13 {tag}：没做处理后的视觉复核（treatment.result_check.done 必须为 true）')
        elif rv.get('ok') is not True:
            err.append(f'IMG-13 {tag}：视觉判断效果差（ok=false）→ 打回重做，不许凑合用；'
                       f'理由：{rv.get("reason") or "未写"}')
        elif not str(rv.get('reason') or '').strip():
            err.append(f'IMG-13 {tag}：视觉复核没写理由（凭什么说效果好）')

        # ── IMG-14 依赖 alpha 的效果：输入不透明时效果必然差（自动判，不问 AI）
        ALPHA_TOOLS = {'shadow', 'shadowlong', 'glow', 'reflection', 'card3d', 'effect:shadow',
                       'effect:glow', 'effect:softedge', 'effect:reflection', 'feather'}
        if ALPHA_TOOLS & set(used) and src_p:
            sp0 = (root / src_p) if not Path(src_p).is_absolute() else Path(src_p)
            if sp0.is_file():
                try:
                    from PIL import Image
                    im0 = Image.open(sp0)
                    if im0.mode != 'RGBA':
                        err.append(f'IMG-14 {tag}：{sorted(ALPHA_TOOLS & set(used))} 需要带透明通道的输入，'
                                   f'原图是 {im0.mode}（不透明）→ 效果会变成围着矩形一圈，先抠图')
                    else:
                        a0 = im0.getchannel('A')
                        if a0.getextrema()[0] > 250:
                            err.append(f'IMG-14 {tag}：输入有 alpha 但整幅不透明（最小值 {a0.getextrema()[0]}）'
                                       f'→ 投影/发光只会围出矩形')
                except Exception:                            # noqa: BLE001
                    pass

        # ── IMG-15 压暗类动作必须回报压完的实际对比度（不够就没达成目的）
        SCRIM_TOOLS = {'scrim', 'scrimgrad', 'scrimauto'}
        if SCRIM_TOOLS & set(used):
            ratio = out.get('contrast_after') or tr.get('contrast_after')
            if ratio is None:
                warn.append(f'IMG-15 {tag}：用了压暗但没记录压后对比度（建议记 output.contrast_after）')
            elif float(ratio) < 4.5:
                err.append(f'IMG-15 {tag}：压暗后对比度只有 {ratio}:1，低于 WCAG AA 4.5:1 → 打回')

        # ── IMG-10 同源复用
        if src_p:
            sp = (root / src_p) if not Path(src_p).is_absolute() else Path(src_p)
            if sp.is_file():
                seen.setdefault(sha256(sp), []).append(int(it.get('page') or 0))

    for h, pages in seen.items():
        if len(pages) > 2:
            err.append(f'IMG-10 同一张图用了 {len(pages)} 次（页 {sorted(pages)}）—— 上限 2 页')

    if len(items) < 1:
        warn.append('记录为空，等于没有图片流程')
    return err, warn, len(items)


def iter_picture_shapes(shapes):
    """递归遍历图片形状：组合内的 p:pic + 用图片填充的普通形状。

    实测盲区：模板常把照片做成"组合内的形状填充"，只数顶层 p:pic 会漏掉
    （某次成品 P08 实测 0.00%，视觉上却有 5 张竖向现场照合计 42.9%）。
    """
    for sh in shapes:
        try:
            if sh.shape_type == 6:                    # GROUP
                yield from iter_picture_shapes(sh.shapes)
                continue
        except Exception:                             # noqa: BLE001
            pass
        yield sh


def is_picture_like(sh) -> bool:
    try:
        if sh.shape_type == 13:                       # 真 p:pic
            return True
    except Exception:                                 # noqa: BLE001
        pass
    try:
        from pptx.enum.dml import MSO_FILL_TYPE
        return sh.fill.type == MSO_FILL_TYPE.PICTURE
    except Exception:                                 # noqa: BLE001
        return False


# ── 图片"外观成套"判定用的工具（IMG-18 / IMG-19）
def _spPr(el):
    return el.find(qn("p:spPr"))


def look_of(el):
    """返回这张图/形状的外观特征：几何、有没有描边、有没有效果。"""
    sp = _spPr(el)
    if sp is None:
        return {"geom": None, "ln": False, "fx": False, "rad": 0}
    g = sp.find(qn("a:prstGeom"))
    fx = sp.find(qn("a:effectLst"))
    rad = 0
    if fx is not None:
        for node in fx.iter():
            for attr in ("rad", "blurRad"):
                v = node.get(attr)
                if v:
                    rad = max(rad, int(v))
    return {"geom": g.get("prst") if g is not None else None,
            "ln": sp.find(qn("a:ln")) is not None,
            "fx": fx is not None,
            "rad": rad}


def is_dressed(look) -> bool:
    """算不算"被处理过"：不是纯矩形，或带描边，或有效果。"""
    return (look["geom"] not in (None, "rect")) or look["ln"] or look["fx"]


def template_dress_ratio(template: Path) -> tuple[bool, float]:
    """模板里照片的"处理程度"：有没有成套样式；效果半径 / 短边 的比例中位数。"""
    try:
        prs = Presentation(str(template))
    except Exception:                                    # noqa: BLE001
        return False, 0.0
    dressed = 0
    ratios = []
    for sl in prs.slides:
        for sh in iter_picture_shapes(sl.shapes):
            look = look_of(sh._element)
            if not is_dressed(look):
                continue
            dressed += 1
            try:
                short = min(sh.width, sh.height)
                if short and look["rad"]:
                    ratios.append(look["rad"] / float(short))
            except Exception:                            # noqa: BLE001
                pass
    ratios.sort()
    med = ratios[len(ratios) // 2] if ratios else 0.0
    return dressed > 0, med


def deck_vs_records(deck: Path, template: Path | None, plan_path: Path) -> list[str]:
    """IMG-16 对账：PPT 里"新加的图"必须每张都能对到一条记录。

    只比记录数没意义 —— 记录 4 条、PPT 里却有 8 张新图，那 4 张就是偷偷放进去的。
    模板自带的图用 blob 哈希排除。
    """
    err: list[str] = []
    try:
        from pptx import Presentation
        from pptx.oxml.ns import qn
    except ImportError:
        return err
    try:
        prs = Presentation(str(deck))
    except Exception as e:                                      # noqa: BLE001
        return [f'IMG-16 打不开成品：{e}']

    tpl_blobs: dict[str, bytes] = {}
    if template and template.is_file():
        try:
            tp = Presentation(str(template))
            containers = list(tp.slides)
            for lay in tp.slide_layouts:
                containers.append(lay)
            for m in tp.slide_masters:
                containers.append(m)
            for c in containers:
                for sh in iter_picture_shapes(c.shapes):
                    if sh.shape_type != 13:
                        continue
                    try:                                        # 纯 SVG 图（a:blip 无 r:embed）会抛错
                        tpl_blobs[sh.image.sha1] = b''
                    except Exception:                           # noqa: BLE001
                        pass
        except Exception:                                       # noqa: BLE001
            pass

    plan = json.loads(plan_path.read_text(encoding='utf-8')) if plan_path.is_file() else {}
    # 页 → 模板页 的对应关系（build/plan.json 里若记了 tpl 就用它）
    mapping_back = {}
    tpl_prs = None
    mapping_ok = False
    build_plan = deck.parent.parent / "build" / "plan.json"
    try:
        if build_plan.is_file() and template and template.is_file():
            bp = json.loads(build_plan.read_text(encoding="utf-8"))
            for i, pg in enumerate(bp.get("pages") or [], 1):
                if pg.get("tpl"):
                    mapping_back[i] = int(pg["tpl"])
            tpl_prs = Presentation(str(template))
            mapping_ok = bool(mapping_back)
    except Exception:                                    # noqa: BLE001
        mapping_ok = False
    rec_pages = {int(it.get('page') or 0) for it in (plan.get('items') or [])}

    stray: dict[int, int] = {}
    for i, sl in enumerate(prs.slides, 1):
        for sh in sl.shapes:
            if sh.shape_type != 13:
                continue
            try:                                                # 纯 SVG 图：a:blip 上没有 r:embed
                sha = sh.image.sha1
            except Exception:                                   # noqa: BLE001
                continue
            if sha in tpl_blobs:
                continue                                        # 模板自带的图，不算新增
            if i not in rec_pages:
                stray[i] = stray.get(i, 0) + 1

    # ── IMG-17b 实测每页最大图片占比，与记录里的 role 区间对照
    role_of = {int(it.get('page') or 0): str(it.get('role') or '') for it in (plan.get('items') or [])}
    pw = prs.slide_width * prs.slide_height
    for i, sl in enumerate(prs.slides, 1):
        if i not in role_of:
            continue
        role = role_of[i]
        if role not in ROLE_BANDS:
            continue
        biggest = 0.0
        for sh in iter_picture_shapes(sl.shapes):
            if not is_picture_like(sh):
                continue
            try:
                if sh.width and sh.height:
                    biggest = max(biggest, float(sh.width) * float(sh.height) / float(pw))
            except Exception:                           # noqa: BLE001
                continue
        lo, hi = ROLE_BANDS[role]
        if biggest < lo - 1e-6:
            err.append(f'IMG-17 第 {i} 页：页面角色是 {role}（应占 {lo*100:.0f}~{hi*100:.0f}%），'
                       f'但最大图片只占 {biggest*100:.1f}% —— 图太小。'
                       f'该给大图就让正文让位，不要硬塞进模板的小框里')
        elif biggest > hi + 1e-6:
            err.append(f'IMG-17 第 {i} 页：页面角色是 {role}（应占 {lo*100:.0f}~{hi*100:.0f}%），'
                       f'实际 {biggest*100:.1f}% —— 图太大，挤压了正文')

    # ── IMG-18/19：新加的图必须"外观成套"，且效果比例与模板大致一致
    if template and template.is_file():
        dressed_ok, tpl_ratio = template_dress_ratio(template)
        if dressed_ok:
            for i, sl in enumerate(prs.slides, 1):
                for sh in iter_picture_shapes(sl.shapes):
                    try:
                        if sh.shape_type != 13 or sh.image.sha1 in tpl_blobs:
                            continue
                    except Exception:                    # noqa: BLE001
                        continue
                    look = look_of(sh._element)
                    if not is_dressed(look):
                        err.append(f'IMG-18 第 {i} 页：新加的图是"裸矩形"（模板里的图是圆角/描边/效果的）'
                                   f'→ 用 template_build.py 的 add_img + clone_shape 套同款外观')
                        continue
                    if tpl_ratio > 0:
                        short = min(sh.width, sh.height)
                        if not short or not look["rad"]:
                            continue
                        r = look["rad"] / float(short)
                        if r < tpl_ratio * 0.5:
                            err.append(f'IMG-19 第 {i} 页：效果半径/短边 = {r:.3f}，模板是 {tpl_ratio:.3f}'
                                       f'（不到模板的一半）→ 图放大了但效果没放大，看着还是平的；'
                                       f'clone_shape 会按比例放大，别手工抄数值')

    # ── IMG-22：声明了"立体效果"，成品里就必须真的有（不能口头立体）
    LOOK_3D = {"card3d", "tilt", "tilt-left", "tilt-right", "persp", "frame3d", "3d"}
    if deck.is_file():
        need_3d = [(int(it.get("page") or 0), str((it.get("treatment") or {}).get("look") or ""))
                   for it in (plan.get("items") or [])
                   if str((it.get("treatment") or {}).get("look") or "").lower() in LOOK_3D]
        if need_3d:
            try:
                dprs = Presentation(str(deck))
                for page, look in need_3d:
                    sl = dprs.slides[page - 1] if 0 < page <= len(dprs.slides) else None
                    if sl is None:
                        continue
                    hit = False
                    for sh in iter_picture_shapes(sl.shapes):
                        sp = sh._element.find(qn("p:spPr"))
                        if sp is None:
                            continue
                        if sp.find(qn("a:scene3d")) is not None or sp.find(qn("a:sp3d")) is not None:
                            hit = True
                            break
                    if not hit:
                        # 位图路线（perspective/tilt 烧进图里）也算，但记录里必须写清
                        rec = next((it for it in plan.get("items") or [] if int(it.get("page") or 0) == page), None)
                        out_info = (rec or {}).get("output") or {}
                        if not out_info.get("look_baked"):
                            err.append(f'IMG-22 第 {page} 页：记录声明了立体效果（look={look}），'
                                       f'但成品里既没有 scene3d/sp3d，记录也没写 look_baked=true —— '
                                       f'要么用 effects.py apply3d（PowerPoint 可编辑），'
                                       f'要么用 imagetool perspective/tilt 并把 look_baked 记上（WPS 通用）')
            except Exception:                            # noqa: BLE001
                pass

    # ── IMG-21：模板自带的图片素材必须基本保留（它们是模板的立体插画/照片语言）
    if template and template.is_file() and mapping_ok:
        for i, sl in enumerate(prs.slides, 1):
            if i not in rec_pages:
                continue
            t_sl = tpl_prs.slides[mapping_back.get(i, i) - 1] if mapping_back else None
            if t_sl is None:
                continue
            tb = set()
            for x in iter_picture_shapes(t_sl.shapes):
                try:
                    if x.shape_type == 13:
                        tb.add(x.image.sha1)
                except Exception:                        # noqa: BLE001
                    pass
            if not tb:
                continue
            db = set()
            for x in iter_picture_shapes(sl.shapes):
                try:
                    if x.shape_type == 13:
                        db.add(x.image.sha1)
                except Exception:                        # noqa: BLE001
                    pass
            ratio = len(tb & db) / len(tb)
            if ratio < 0.8:
                err.append(f'IMG-21 第 {i} 页：模板原有图片只剩 {len(tb & db)}/{len(tb)}（{ratio*100:.0f}%）—— '
                           f'模板的立体插画/照片被删了，这页的视觉语言就丢了；'
                           f'drop 默认已禁止删图片素材')

    # ── IMG-20：不许把模板的"照片拼贴结构"换成一两张裸大图
    # 实测根因：模板某页是 9 张 1.3~1.9 寸成形小图排成的阵列，AI 删掉整组、贴了一张 7 寸大图，
    # 于是"立体/美学"全没了 —— 那是版式结构，不是单张图的效果。
    if template and template.is_file() and mapping_ok:
        for i, sl in enumerate(prs.slides, 1):
            if i not in rec_pages:
                continue
            t_sl = tpl_prs.slides[mapping_back.get(i, i) - 1] if mapping_back else None
            if t_sl is None:
                continue
            t_n = sum(1 for x in iter_picture_shapes(t_sl.shapes) if is_picture_like(x))
            d_n = sum(1 for x in iter_picture_shapes(sl.shapes) if is_picture_like(x))
            if t_n < 3:
                continue                                   # 模板本来就没拼贴，不适用
            biggest = 0.0
            for sh in iter_picture_shapes(sl.shapes):
                try:
                    if is_picture_like(sh) and sh.width and sh.height:
                        biggest = max(biggest, sh.width * sh.height / float(pw))
                except Exception:                      # noqa: BLE001
                    pass
            if d_n < max(2, int(t_n * 0.6)) and biggest > 0.20:
                err.append(f'IMG-20 第 {i} 页：模板这页是 {t_n} 张图排成的结构，成品只剩 {d_n} 张、'
                           f'其中一张占版面 {biggest*100:.0f}% —— 把拼贴换成了裸大图，'
                           f'模板的层次与质感就没了。要么保留原拼贴只换其中几张，'
                           f'要么按同一套排布复制图位')

    for page, n in sorted(stray.items()):
        err.append(f'IMG-16 第 {page} 页有 {n} 张图是模板之外新加的，但 images_plan.json 里没有这一页的记录')
    return err


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('dir')
    ap.add_argument('--init', action='store_true', help='生成待填模板')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--deck', default='', help='成品 pptx：对账"PPT 里的图是否都有记录"')
    ap.add_argument('--template', default='', help='模板 pptx：用于排除模板自带的图')
    a = ap.parse_args()
    root = Path(a.dir)
    if not root.is_dir():
        print(json.dumps({'ok': False, 'error': f'目录不存在：{root}'}, ensure_ascii=False))
        return 3

    if a.init:
        p = root / PLAN_NAME
        if p.exists():
            print(f'{PLAN_NAME} 已存在，未覆盖')
            return 0
        tpl = {'version': 1, 'items': [{
            'page': 1, 'slot': '背景',
            'need': '【必填】这一页要什么图、为什么',
            'collect': {'mode': 'search|extract|generate|user', 'path': 'images/src/p01.jpg',
                        'source': 'URL 或材料路径', 'license': 'manual|public-domain|...'},
            'visual_check': {'done': False, 'fits': False, 'method': 'read_image',
                             'reason': '【必填】画面内容与本页论点的关系'},
            'treatment': {'needed': None, 'tools': [], 'why': '',
                          'rejected': [{'tool': 'glow', 'why': '标杆 0 次使用'}],
                          'why_rare': ''},
            'output': {'path': 'images/p01.jpg', 'effected': True, 'check': {'ok': False}},
        }]}
        p.write_text(json.dumps(tpl, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f'已生成 {p}（visual_check.done 与 check.ok 现在是 false，填完再跑门禁）')
        return 0

    err, warn, n = check(root, deck_hint=bool(getattr(a, 'deck', '')))
    if a.deck:
        deck_p = Path(a.deck) if Path(a.deck).is_absolute() else (root / a.deck)
        tpl_p = None
        if a.template:
            tpl_p = Path(a.template) if Path(a.template).is_absolute() else (root / a.template)
        if not deck_p.is_file():
            err.append(f'IMG-16 找不到成品：{deck_p}')
        else:
            err += deck_vs_records(deck_p, tpl_p, root / PLAN_NAME)
    if a.json:
        print(json.dumps({'ok': not err, 'checked': n, 'errors': err, 'warnings': warn},
                         ensure_ascii=False, indent=2))
    else:
        print(f'图片处理门禁：检查 {n} 条记录')
        for w in warn:
            print(f'  ⚠ {w}')
        if err:
            print(f'  ✗ 不通过（{len(err)} 项）：')
            for e in err:
                print(f'    - {e}')
            print('\n  退回：按提示补齐 images_plan.json，然后重跑。')
        else:
            print('  ✓ 通过：每张图都有来源、视觉核对、处理决策与产物校验')
    return 0 if not err else 2


if __name__ == '__main__':
    raise SystemExit(main())