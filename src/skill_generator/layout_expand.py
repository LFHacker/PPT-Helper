# -*- coding: utf-8 -*-
"""
layout_expand.py —— 模式一拓展：受控弹性（容器扩展）能力模块

功能：
    为模式一（Skill 生成）提供「动态改版式」能力的数据增强与脚本生成 API：
        1. detect_expandable_containers()：解析时对可编辑文本元素做启发式检测，
           标注「可扩展容器」（如一个文本框内的多条要点列表），给出条目数、
           单条步进与容量上限，写入 layout_spec.json 供 AI 参考；
        2. build_extend_layout_script()：生成 Skill 配套脚本
           scripts/extend_layout.py —— 输入「内容 JSON」，对可扩展容器
           执行「增删条目 + 填文本 + 样式克隆」，使版式随内容密度动态调整。

定位：
    对应项目方案「模式一拓展：受控弹性（动态改版式）」：
        - 风格 DNA（配色/字体/母版/动画/切换）仍完全锁定，AI 无权改；
        - 仅「可扩展容器」允许随内容增删条目，且增删由脚本确定性执行
          （复制现有条目节点 + 位移 + 样式克隆），避免 AI 手改版式出错；
        - AI 只需在内容 JSON 中声明条目数组（可多于模板容量），
          其余交给 extend_layout.py 完成。

说明：
    本模块只提供数据标注与脚本源码生成 API，不承载流程逻辑；
    流程跑通见 runTest/skill_generator_runTest.py。
"""

from __future__ import annotations

from typing import Dict, List, Optional


# 可扩展容器判定阈值：单行文本最长字符数（超过则视为长段落，不判为列表项）
_MAX_ITEM_CHARS: int = 30
# 行距系数：单条条目高度 ≈ 字号 × 行距系数（用于估算容量上限与步进）
_LINE_SPACING_FACTOR: float = 1.6
# 可扩展容器的单条容量上限（兜底，避免误判导致容量异常放大）
_MAX_ITEMS_LIMIT: int = 10


def detect_expandable_containers(slide: Dict) -> None:
    """
    【数据增强】对单页元素做启发式检测，原地标注可扩展容器。

    判定规则（全部满足才标注）：
        1. 元素为可编辑文本元素（textbox / placeholder / shape）；
        2. default_text 含 ≥2 个非空行（视为多条要点）；
        3. 每行长度 ≤ _MAX_ITEM_CHARS（避免把长段落误判为列表）；
        4. 元素有可用高度（用于估算容量上限）。

    标注字段（写入元素 dict）：
        expandable (bool)  : 是否为可扩展容器；
        item_count (int)   : 当前条目数（行数）；
        item_step (float)  : 单条步进（px，估算，供 AI 理解条目间距）；
        max_items (int)    : 容量上限（容器高度 ÷ 步进，兜底 _MAX_ITEMS_LIMIT）。

    说明：
        必须在 default_text 被替换为占位符之前调用（用原文判断），
        替换为占位符后 expandable 等标注字段仍独立保留。

    参数：
        slide (Dict): 单页幻灯片字典（其 elements 会被原地标注）。
    """
    for el in slide.get("elements") or []:
        # 1. 仅可编辑文本元素可成为可扩展容器
        if not el.get("is_editable", True):
            continue
        if el.get("type") not in ("textbox", "placeholder", "shape"):
            continue
        # 2. 行数与每行长度判定（基于原文，占位符替换前）
        text = el.get("default_text") or ""
        lines = [ln.strip() for ln in str(text).split("\n") if ln.strip()]
        if len(lines) < 2:
            continue
        if any(len(ln) > _MAX_ITEM_CHARS for ln in lines):
            continue
        # 3. 高度可用性：无高度无法估算容量，跳过
        geom = el.get("geom") or {}
        height = float(geom.get("height") or 0)
        if height <= 0:
            continue
        # 4. 计算单条步进：优先用字号 × 行距系数，无字号用 高度 ÷ 行数 兜底
        style = el.get("style") or {}
        font = style.get("font") or {}
        size = float(font.get("size") or 0)
        if size > 0:
            item_step = size * _LINE_SPACING_FACTOR
        else:
            item_step = height / len(lines)
        # 5. 容量上限：容器高度 ÷ 步进，且不超过兜底上限
        max_items = max(len(lines), int(height // max(item_step, 1)))
        max_items = min(max_items, _MAX_ITEMS_LIMIT)
        # 6. 写入标注字段
        el["expandable"] = True
        el["item_count"] = len(lines)
        el["item_step"] = round(item_step, 1)
        el["max_items"] = max_items


def build_extend_layout_script(skill_name: str) -> str:
    """
    【模块核心 API】生成 scripts/extend_layout.py 的源码文本（容器扩展脚本）。

    生成的脚本完全自包含（仅依赖 python-pptx 与标准库），可脱离本项目
    独立运行：输入 布局规格 JSON + 内容 JSON + 骨架 PPTX，输出扩展后的
    成品 PPTX。AI 只需在内容 JSON 中提供可扩展容器的条目数组（可多于
    模板 item_count），脚本会确定性执行「复制条目 + 位移 + 样式克隆」。

    内容 JSON 格式：
        {
          "content": [
            {
              "slide": 0,                     // 页序号（从 0 开始）
              "elements": {
                "shape_5": ["要点1", "要点2", "要点3", "要点4"],  // expandable 容器条目数组
                "shape_2": "替换后的文本"                         // 普通文本（直接替换）
              }
            }
          ]
        }

    参数：
        skill_name (str): Skill 名称（写入脚本头注释，便于说明归属）。

    返回值：
        str: extend_layout.py 完整源码。
    """
    lines: List[str] = [
        "# -*- coding: utf-8 -*-",
        '"""',
        f"extend_layout.py —— 受控弹性：按内容动态扩展可扩展容器（{skill_name}）",
        "",
        "功能：",
        "    读取 references/layout_spec.json 与一份「内容 JSON」，对其中",
        "    标注为可扩展容器（expandable: true）的文本元素执行「增删条目 + 填文本 +",
        "    样式克隆」，使版式随内容密度动态调整（如模板要点区 3 条、新内容 4 条）。",
        "",
        "    这是模式一拓展「受控弹性」的执行载体：",
        "        - 只有 expandable 容器可增删条目，其余元素（风格 DNA）不允许动；",
        "        - 新增条目由脚本复制现有条目节点并保持样式一致，AI 不手动改版式；",
        "        - 条数超出 max_items 时告警（容量上限，应减少或分页）。",
        "",
        "用法：",
        "    python extend_layout.py <layout_spec.json> <content.json> <骨架.pptx> <输出.pptx>",
        "",
        "内容 JSON 格式：",
        "    {",
        "      \"content\": [",
        "        {",
        "          \"slide\": 0,                    // 页序号（从 0 开始）",
        "          \"elements\": {",
        "            \"shape_5\": [\"要点1\", \"要点2\", \"要点3\", \"要点4\"],  // 可扩展容器条目数组",
        "            \"shape_2\": \"替换后的文本\"                             // 普通文本（直接替换）",
        "          }",
        "        }",
        "      ]",
        "    }",
        '"""',
        "",
        "from __future__ import annotations",
        "",
        "import json",
        "import sys",
        "from copy import deepcopy",
        "from pathlib import Path",
        "",
        "# 统一 stdout/stderr 编码为 UTF-8，避免 Windows / PTY 下中文输出报错",
        "if hasattr(sys.stdout, \"reconfigure\"):",
        "    sys.stdout.reconfigure(encoding=\"utf-8\", errors=\"replace\")",
        "    sys.stderr.reconfigure(encoding=\"utf-8\", errors=\"replace\")",
        "",
        "from pptx import Presentation",
        "from pptx.oxml.ns import qn",
        "",
        "# 每像素 EMU（96 DPI）",
        "EMU_PER_PX = 9525",
        "",
        "",
        "def _copy_run_style(src_run, dst_run):",
        "    \"\"\"把源 run 的字体样式（字号/字体/颜色/加粗/斜体）复制到目标 run。\"\"\"",
        "    try:",
        "        if src_run.font.size is not None:",
        "            dst_run.font.size = src_run.font.size",
        "    except Exception:",
        "        pass",
        "    try:",
        "        if src_run.font.name is not None:",
        "            dst_run.font.name = src_run.font.name",
        "    except Exception:",
        "        pass",
        "    try:",
        "        if src_run.font.bold is not None:",
        "            dst_run.font.bold = src_run.font.bold",
        "    except Exception:",
        "        pass",
        "    try:",
        "        if src_run.font.italic is not None:",
        "            dst_run.font.italic = src_run.font.italic",
        "    except Exception:",
        "        pass",
        "    try:",
        "        if src_run.font.color and src_run.font.color.type is not None:",
        "            dst_run.font.color.rgb = src_run.font.color.rgb",
        "    except Exception:",
        "        pass",
        "",
        "",
        "def _base_run(tf):",
        "    \"\"\"返回文本框架内第一个带 run 的段落的首个 run（作为样式克隆基准）。\"\"\"",
        "    for p in tf.paragraphs:",
        "        if p.runs:",
        "            return p.runs[0]",
        "    return None",
        "",
        "",
        "def _fill_items(tf, items):",
        "    \"\"\"",
        "    将文本框架的段落数量调整为 len(items)，并按序填入条目文本。",
        "",
        "    说明：",
        "        - 条目多于现有段落时，复制首个段落（deepcopy）追加，样式与首段一致；",
        "        - 条目少于现有段落时，从末尾删除多余段落；",
        "        - 每个段落的 run 样式统一克隆自基准 run，保证新条目视觉一致。",
        "",
        "    参数：",
        "        tf: python-pptx 文本框架对象。",
        "        items (list): 条目文本列表。",
        "    \"\"\"",
        "    style_run = _base_run(tf)",
        "    # 1. 增删段落，使段落数与条目数一致",
        "    paras = tf.paragraphs",
        "    while len(paras) > len(items):",
        "        last = paras[-1]._p",
        "        last.getparent().remove(last)",
        "        paras = tf.paragraphs",
        "    while len(paras) < len(items):",
        "        new_p = deepcopy(paras[0]._p)",
        "        tf._txBody.append(new_p)",
        "        paras = tf.paragraphs",
        "    # 2. 逐段清空 run 并写入条目（克隆基准样式）",
        "    for p, text in zip(tf.paragraphs, items):",
        "        for r in list(p.runs):",
        "            r._r.getparent().remove(r._r)",
        "        run = p.add_run()",
        "        run.text = str(text)",
        "        if style_run is not None:",
        "            _copy_run_style(style_run, run)",
        "",
        "",
        "def _replace_text(tf, text):",
        "    \"\"\"整体替换文本框文本（按 \\n 拆行写入，样式克隆基准 run）。\"\"\"",
        "    style_run = _base_run(tf)",
        "    # 1. 保留首个段落，删除其余段落",
        "    paras = tf.paragraphs",
        "    while len(paras) > 1:",
        "        last = paras[-1]._p",
        "        last.getparent().remove(last)",
        "        paras = tf.paragraphs",
        "    # 2. 清空首段 run，按行写入",
        "    p0 = tf.paragraphs[0]",
        "    for r in list(p0.runs):",
        "        r._r.getparent().remove(r._r)",
        "    lines = str(text).split(\"\\n\")",
        "    for i, line in enumerate(lines):",
        "        p = p0 if i == 0 else tf.add_paragraph()",
        "        run = p.add_run()",
        "        run.text = line",
        "        if style_run is not None:",
        "            _copy_run_style(style_run, run)",
        "",
        "",
        "def _find_by_id(slide, el_id):",
        "    \"\"\"按形状名称（= 元素 id）精确查找形状；找不到返回 None。\"\"\"",
        "    for shape in slide.shapes:",
        "        try:",
        "            if shape.name == el_id:",
        "                return shape",
        "        except Exception:",
        "            continue",
        "    return None",
        "",
        "",
        "def _find_by_center(slide, cx, cy, tolerance=24):",
        "    \"\"\"按中心点（px）在容差内查找最近形状；无匹配返回 None。\"\"\"",
        "    best, best_d = None, tolerance",
        "    for s in slide.shapes:",
        "        try:",
        "            left = s.left / EMU_PER_PX",
        "            top = s.top / EMU_PER_PX",
        "            width = s.width / EMU_PER_PX",
        "            height = s.height / EMU_PER_PX",
        "        except Exception:",
        "            continue",
        "        scx, scy = left + width / 2, top + height / 2",
        "        d = ((scx - cx) ** 2 + (scy - cy) ** 2) ** 0.5",
        "        if d <= best_d:",
        "            best, best_d = s, d",
        "    return best",
        "",
        "",
        "def _spec_element(spec_slide, el_id):",
        "    \"\"\"在布局规格的单页元素中按 id 查找元素字典；找不到返回 None。\"\"\"",
        "    if not spec_slide:",
        "        return None",
        "    for el in spec_slide.get(\"elements\") or []:",
        "        if el.get(\"id\") == el_id:",
        "            return el",
        "    return None",
        "",
        "",
        "def _locate(slide, el_id, spec_slide):",
        "    \"\"\"",
        "    定位元素在成品 PPT 中的形状：优先按名称（= 元素 id），回退中心点匹配。",
        "",
        "    参数：",
        "        slide: python-pptx 幻灯片对象。",
        "        el_id (str): 蓝图元素 id（shape_<N>）。",
        "        spec_slide (dict): 对应页的布局规格（用于中心点回退）。",
        "",
        "    返回值：",
        "        形状对象或 None。",
        "    \"\"\"",
        "    shape = _find_by_id(slide, el_id)",
        "    if shape is not None:",
        "        return shape",
        "    # 名称不匹配时按规格中心点回退",
        "    el = _spec_element(spec_slide, el_id)",
        "    if el is None:",
        "        return None",
        "    g = el.get(\"geom\") or {}",
        "    if not g.get(\"width\") or not g.get(\"height\"):",
        "        return None",
        "    return _find_by_center(slide, g.get(\"x\", 0) + g[\"width\"] / 2,",
        "                           g.get(\"y\", 0) + g[\"height\"] / 2)",
        "",
        "",
        "def expand(spec_path, content_path, in_pptx, out_path):",
        "    \"\"\"",
        "    容器扩展主流程：读取规格与内容 JSON，在骨架 PPTX 上执行扩展后保存。",
        "",
        "    参数：",
        "        spec_path (str): references/layout_spec.json 路径。",
        "        content_path (str): 内容 JSON 路径（含各页 elements）。",
        "        in_pptx (str): 骨架 PPTX 路径（build_pptx.py 产物）。",
        "        out_path (str): 输出成品 PPTX 路径。",
        "",
        "    返回值：",
        "        int: 0 表示成功。",
        "    \"\"\"",
        "    spec = json.loads(Path(spec_path).read_text(encoding=\"utf-8\"))",
        "    content = json.loads(Path(content_path).read_text(encoding=\"utf-8\"))",
        "    spec_slides = spec.get(\"slides\") or []",
        "    prs = Presentation(in_pptx)",
        "    warn_count = 0",
        "    # 逐页处理内容清单",
        "    for page in content.get(\"content\") or []:",
        "        idx = page.get(\"slide\")",
        "        if idx is None or idx >= len(prs.slides):",
        "            print(f\"[WARN] 内容页序号 {idx} 超出成品页数，跳过\"); warn_count += 1",
        "            continue",
        "        slide = prs.slides[idx]",
        "        spec_slide = spec_slides[idx] if idx < len(spec_slides) else None",
        "        for el_id, value in (page.get(\"elements\") or {}).items():",
        "            shape = _locate(slide, el_id, spec_slide)",
        "            if shape is None or not shape.has_text_frame:",
        "                print(f\"[WARN] 页 {idx} 未定位到元素 {el_id}，跳过\"); warn_count += 1",
        "                continue",
        "            # 数组值 -> 可扩展容器：增删条目并填文本",
        "            if isinstance(value, list):",
        "                # 容量上限保护：超出 max_items 时告警（仍执行，交由 AI 复核）",
        "                el = _spec_element(spec_slide, el_id)",
        "                max_items = (el or {}).get(\"max_items\")",
        "                if max_items and len(value) > int(max_items):",
        "                    print(f\"[WARN] 页 {idx} 元素 {el_id} 条数 {len(value)} 超过容量"
        "上限 {max_items}，可能溢出\")",
        "                    warn_count += 1",
        "                _fill_items(shape.text_frame, value)",
        "                print(f\"[OK] 页 {idx} 元素 {el_id} 已扩展为 {len(value)} 条\")",
        "            # 字符串值 -> 普通文本替换",
        "            else:",
        "                _replace_text(shape.text_frame, value)",
        "                print(f\"[OK] 页 {idx} 元素 {el_id} 已替换文本\")",
        "    prs.save(out_path)",
        "    print(f\"[OK] 已输出扩展后成品: {out_path}（{warn_count} 条警告）\")",
        "    return 0",
        "",
        "",
        "def main():",
        "    \"\"\"命令行入口：解析参数并调用 expand()。\"\"\"",
        "    if len(sys.argv) != 5:",
        "        print(\"用法: python extend_layout.py <layout_spec.json> <content.json> "
        "<骨架.pptx> <输出.pptx>\")",
        "        return 2",
        "    return expand(sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4])",
        "",
        "",
        'if __name__ == "__main__":',
        "    sys.exit(main())",
        "",
    ]
    return "\n".join(lines)
