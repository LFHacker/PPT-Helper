# -*- coding: utf-8 -*-
"""
web_skill_md.py —— 生成网页版 SKILL.md 核心指令文档

功能：
    根据 Blueprint 蓝图动态生成「网页版 Skill」的 SKILL.md 完整文本。
    与旧版（skill_md.py，指导 AI 直接产出 PPT）不同，本模块指导 AI
    **制作网页版 PPT（HTML/CSS/JS）**：产出物是一个网页工程目录
    （index.html + assets/），再由本程序的 web_converter 模块用
    dom-to-pptx 转换为原生可编辑的 PPTX。核心约束：
        - 1920×1080 画布，每个 .slide 即一页；
        - 内联样式 + 绝对定位（px），禁止 transform 位移/缩放；
        - 动画/切换只允许白名单 class（可由 allow_animation 开关整段关闭）；
        - 视频/音频用色块占位（dom-to-pptx 无法捕获）；
        - 内容严格来自用户原稿（references/user_script.md），AI 不自创。

说明：
    本模块只负责 SKILL.md 文本的组装，不涉及文件写入；
    文件写入与网页版 Skill 整体生成见同模块 generator.py。
"""

from __future__ import annotations

from typing import List, Optional

from ..parser.blueprint import Blueprint
from ..parser.visual_dna import VisualDNA, extract_visual_dna
from ..web_converter import whitelist
from .design_principles import build_content_first_md, build_self_check_md


def _fmt_gradient(dna_item: dict) -> str:
    """
    格式化单条渐变样式为一行可读描述。

    参数：
        dna_item (dict): 渐变样式项（colors / angle / count）。

    返回值：
        str: 如「#F28F97 → #EC5763 → #C00000（90° 线性）」。
    """
    colors = " → ".join(dna_item.get("colors") or [])
    angle = dna_item.get("angle")
    angle_txt = f"{angle:g}° 线性" if angle is not None else "线性"
    return f"{colors}（{angle_txt}）"


def render_visual_dna(dna: VisualDNA) -> List[str]:
    """
    将视觉风格 DNA 渲染为 SKILL.md 的「全局风格 DNA」章节文本。

    说明：
        依据 DNA 量化指标生成 AI 必须复刻的风格约束：主色板、渐变、
        阴影立体化、字体体系与字号梯度、加粗强调、文字密度（大字少字）、
        简约度（每页元素数量与留白）。若 DNA 数据过稀（模板无有效数据），
        返回空列表由调用方回退到通用说明。

    参数：
        dna (VisualDNA): 模板视觉风格 DNA。

    返回值：
        List[str]: 章节 Markdown 行（不含章节标题，以空行收尾）。
    """
    lines: List[str] = []
    has_data = bool(dna.dominant_colors or dna.gradients or dna.fonts
                    or dna.font_size_scale or dna.slide_count)
    if not has_data:
        return lines

    # ---- 主色板 ----
    if dna.dominant_colors:
        palette = "、".join(
            f"`{item['color']}`" for item in dna.dominant_colors)
        lines += ["**主色板**（模板高频使用，优先沿用）：",
                  f"- {palette}",
                  ""]
    else:
        lines += ["**主色板**：以模板页面截图与 `layout_spec.json` 的配色为准。",
                  ""]

    # ---- 渐变（模板反复使用的渐变必须复刻） ----
    if dna.gradients:
        lines += ["**渐变（模板反复使用的渐变，复刻时必须沿用）**："]
        for item in dna.gradients[:4]:
            lines += [f"- `{_fmt_gradient(item)}`"
                      f"（用于{item.get('example') or '元素'}，复用 {item['count']} 处）"]
        lines += ["- 新页面的同类型元素（导航标签/卡片标题条/圆点等）"
                  "必须使用与模板一致的渐变，不要退化为纯色；",
                  "- 渐变只允许 `linear-gradient`（`radial-gradient` 有损、"
                  "`conic-gradient` 不支持）。",
                  ""]
    else:
        lines += ["**渐变**：模板几乎不使用渐变，页面保持与模板一致的"
                  "纯色填充即可。",
                  ""]

    # ---- 阴影（立体化） ----
    if dna.shadow_count > 0:
        lines += ["**阴影 / 立体化（模板大量使用，必须复刻）**："]
        lines += [f"- 模板有 **{dna.shadow_count}** 个元素带阴影"
                  f"（占比 {dna.shadow_ratio * 100:.0f}%），"
                  "卡片、标签、图片等主体元素必须添加柔和投影"
                  "（`box-shadow`，颜色取模板主色半透明），增强层次与立体感；"]
        if dna.shadow_examples:
            lines += ["- 示例元素：" + "、".join(dna.shadow_examples[:4]) + "。"]
        lines += [""]
    else:
        lines += ["**阴影**：模板几乎不用阴影，保持与模板一致的扁平化即可。",
                  ""]

    # ---- 字体体系 + 字号梯度 + 加粗 ----
    if dna.fonts or dna.font_size_scale:
        lines += ["**字体体系（复刻模板的字体气质）**："]
        if dna.fonts:
            font_desc = "、".join(
                f"`{f['name']}`（出现 {f['count']} 次"
                + (f"，其中 {f['bold_count']} 次加粗" if f.get("bold_count") else "")
                + "）" for f in dna.fonts)
            lines += [f"- 主要字体：{font_desc}；"]
        if dna.font_size_scale:
            scale = " / ".join(f"{s:g}pt" for s in dna.font_size_scale)
            lines += [f"- 字号梯度（按层级使用）：{scale}；"
                      "标题用大字号、正文用中小字号，形成明确层级；"]
        if dna.bold_ratio >= 0.15:
            lines += ["- 模板**大量加粗**强调重点（加粗占比 "
                      f"{dna.bold_ratio * 100:.0f}%），关键标题与要点文字"
                      "务必加粗，不要全文同一字重；"]
        lines += ["- 新网页只能使用系统通用字体（如微软雅黑/宋体/华文新魏），"
                  "字号需足够大（正文 ≥ 30px，标题 40px+，1920×1080 画布下），"
                  "保证在 PPT 中清晰可读。",
                  ""]
    else:
        lines += ["**字体**：以 `layout_spec.json` 中各元素的字体/字号为准，"
                  "保证层级分明、字号足够大。",
                  ""]

    # ---- 文字密度（大字少字） ----
    if dna.avg_chars_per_slide > 0:
        lines += ["**文字密度（模板的\u201c字少字大\u201d特征，必须复刻）**："]
        lines += [f"- 模板平均每页约 **{dna.avg_chars_per_slide:g} 字**"
                  f"（最多一页 {dna.max_chars_per_slide} 字），属于"
                  + ("极简风格" if dna.avg_chars_per_slide < 40
                     else "简约风格" if dna.avg_chars_per_slide < 80
                     else "中等密度" if dna.avg_chars_per_slide < 150
                     else "文字较密" if dna.avg_chars_per_slide < 250
                     else "大段文字") + "；",
                  "- 新页面每页文字量**不得超过模板最大页的水平**，"
                  "能用大图、图标、留白表达的不要用文字堆砌；",
                  "- 一页只保留\u201c一个结论/三个要点\u201d式的核心句，"
                  "次要说明文字压到最短。",
                  ""]
    else:
        lines += ["**文字密度**：保持大字少字，每页只放核心句，"
                  "能用图表达的不用文字堆砌。",
                  ""]

    # ---- 简约度 ----
    if dna.avg_elements_per_slide > 0:
        lines += ["**简约与留白（模板的\u201c少而精\u201d原则）**："]
        lines += [f"- 模板平均每页 **{dna.avg_elements_per_slide:g} 个元素**"
                  "，版面克制、留白充足；",
                  "- 新页面元素数量控制在模板平均水平左右，"
                  "**宁少勿多、宁简勿繁**，避免堆砌造成杂乱；",
                  "- 元素位置精确对齐（参考 `layout_spec.json` 坐标），"
                  "相同功能元素（导航/侧栏/卡片）在每页保持位置一致。",
                  ""]
    else:
        lines += ["**简约与留白**：元素克制、留白充足，避免版面杂乱。",
                  ""]

    return lines


def _meta_of(blueprint: Blueprint) -> dict:
    """
    读取蓝图 meta 并归一化为 dict（兼容 dataclass 与 dict 形态）。

    参数：
        blueprint (Blueprint): 模板蓝图。

    返回值：
        dict: meta 字典（可能为空）。
    """
    meta = blueprint.meta
    if meta is None:
        return {}
    if isinstance(meta, dict):
        return meta
    return vars(meta) if hasattr(meta, "__dict__") else {}


def build_web_skill_md(blueprint: Blueprint,
                       skill_name: str,
                       allow_animation: bool = True,
                       has_user_script: bool = False) -> str:
    """
    【模块核心 API】根据蓝图生成网页版 SKILL.md 完整文本。

    定位：
        本 Skill 指导 AI **制作网页版 PPT**，而不是直接产出 .pptx。
        用户拿到 AI 制作的网页工程后，交给本程序（网页转 PPT 模式）
        用 dom-to-pptx 转换为可编辑的原生 PPT。文档必须：
            1. 明确告知 AI 产出物是「网页工程目录」（index.html + assets/）；
            2. 明确 1920×1080 画布与 .slide 容器约定（dom-to-pptx 转页单位）；
            3. 明确动画开关：allow_animation=True 给白名单动画/切换 class，
               否则整段禁止任何动画；
            4. 明确内容隔离：新 PPT 文本只能来自用户原稿 user_script.md
               （若存在），不得照搬源模板/Skill 中的示例文字；
            5. 明确视频/音频用色块占位，图片只用本地素材，字体只用系统字体。

    参数：
        blueprint (Blueprint): 模板蓝图（数据源）。
        skill_name (str): Skill 名称（通常为模板名）。
        allow_animation (bool): 是否允许 AI 制作动画/切换。
            True 时给出白名单动画 class 表；False 时整段禁止动画。
            默认 True。
        has_user_script (bool): Skill 是否包含用户原稿
            （references/user_script.md）。True 时内容来源章节强制
            指向原稿并保留原文，AI 只做排版不做改写。

    返回值：
        str: 网页版 SKILL.md 的完整 Markdown 文本。
    """
    meta = _meta_of(blueprint)
    template_name = meta.get("template_name") or skill_name
    slide_size = "1920 × 1080 px（约定画布）"
    if meta.get("slide_width") and meta.get("slide_height"):
        slide_size = (f"{meta['slide_width']:g} × {meta['slide_height']:g} px"
                      "（转换约定画布 1920×1080 请按此等比适配）")
    theme_colors = "、".join(meta.get("theme_colors") or ["—"])
    master_count = len(blueprint.master.locked_elements) if blueprint.master else 0

    # YAML frontmatter：供 DeepSeek Harness / Claude Code 等 Agent Skills 识别
    frontmatter: List[str] = [
        "---",
        f"name: {template_name}",
        f"description: 依据源模板「{template_name}」制作内容全新、风格一致、"
        "可被网页转 PPT 程序转换为原生 PPT 的网页版演示文稿（HTML/CSS/JS）。"
        "当用户要求做一份与某 PPT 模板风格相同、内容不同的演示文稿时使用。",
        "whenToUse: 用户给出制作 PPT 的主题需求，且需要与源模板保持"
        "版式 / 配色 / 字体 / 动画 / 切换一致时。",
        "compatibility: 需要浏览器打开网页（可选 Playwright）；适用于"
        " DeepSeek Harness / Claude Code 等支持 Agent Skills 规范的 agent。",
        "---",
        "",
    ]

    lines: List[str] = frontmatter + [
        f"# {template_name} 网页版 PPT 制作 Skill（网页为桥 · 程序转 PPT）", ""]

    # 功能与定位
    lines += ["## 功能",
              f"本 Skill 用于让 AI 依照源模板「{template_name}」的整体风格，"
              "制作一份**内容全新、感觉一致**的**网页版 PPT**。",
              "**AI 的产出物是一个网页工程目录**（`index.html` + `assets/`），"
              "**不是 .pptx 文件**。用户会把该网页交给本程序，"
              "由程序内置的 dom-to-pptx 引擎把每个 `.slide` 转换为",
              "原生可编辑的 PPT 页面（文字/形状/图片均为 PPT 对象，动画与"
              "切换也会变成 PPT 原生动画）。",
              "",
              "一句话要求：**版式、配色、字体、动画、素材位置与源模板保持一致，"
              "文本内容根据用户原稿全新编排。**",
              ""]

    # 执行环境与安装
    lines += ["## 执行环境（DeepSeek Harness / Claude Code）",
              "本 Skill 遵循 Agent Skills 规范（SKILL.md + scripts/ + assets/ + "
              "references/），可在以下 agent 中执行：",
              f"- **DeepSeek Harness（dsh）**：把整个 `{template_name}.skill`"
              " 文件夹复制到 `~/.dsh/skills/`（个人全局）或项目根 `.dsh/skills/`"
              "（项目级），dsh 会自动发现并热加载；之后直接向 agent 描述 PPT 主题"
              "需求即可，agent 会按本 Skill 制作网页。",
              "- **Claude Code**：把文件夹放入 `~/.claude/skills/`，通过 `/技能名`"
              "或让 agent 自动加载。",
              "- 其他支持 Agent Skills 规范（name + description frontmatter）的平台同理。",
              "",
              "**交付物形态**：请把做好的网页工程放在一个新文件夹中交付用户"
              "（内含 `index.html` 与 `assets/`），用户将其路径交给本程序即可转换。",
              ""]

    # 内容优先原则（最重要的工作顺序）：放在"必读材料"之前，
    # 先让 AI 定内容框架，再用本 Skill 的风格能力套视觉呈现。
    lines += build_content_first_md(subject="web")
    lines += ["## 视觉语法蓝图（网页制作前的强制步骤）",
              "先建立 `references/page_blueprints.json`，用 `references/visual_grammar_catalog.json` "
              "把每页内容拆为一种主关系和对应阅读路径，再运行 "
              "`python scripts/validate_page_blueprints.py references/page_blueprints.json`。",
              "流程、因果、时间、对比、层级、循环、构成、递进和证据必须使用各自的关系图；"
              "只有没有可视化关系的并列事项才能使用列表。未通过蓝图校验前不得写 HTML/CSS。",
              ""]
    # 必读材料
    lines += ["## 必读材料（动手前请先阅读）",
              "1. `layout_skeleton.html` —— **逐页版式骨架（第一优先，必须以此为起点）**：",
              "   程序已把源模板每一页的每个元素（色块 / 线条 / 文本槽位 / 图片素材）"
              "按真实坐标换算到 1920×1080，写成绝对定位的 `.slide`。",
              "   **你的工作方式**：把它复制成 `index.html` 作为起点，逐页只替换"
              "文本与素材，**位置 / 尺寸 / 层级一个字都不改**。",
              "   这条是硬规则——不要自己设计版式，也不要给全片套一套统一的页头页脚。",
              "2. `references/html_template.html` —— 通用安全模板（仅在骨架某页缺失"
              "或你需要**追加**一页时使用；追加的页面也必须照抄骨架里某一页的结构）。",
              "3. `references/template_contract.json` —— **模板合同（优先遵守）**："
              "每页已分成 `fixed_elements`（固定骨架，只能原样复用）与 `slots`"
              "（唯一允许填写内容的位置）。不得新增、删除、移动固定元素，也不得"
              "改变槽位坐标、尺寸、字体或样式。",
              "4. `references/layout_spec.json` —— 模板蓝图：每页结构、元素 ID / "
              "坐标 / 字体 / 颜色 / 容量约束的完整规格；每页含 `page_type`"
              "（版式类型）与 `scenario`（适用场景）标签。",
              "5. `references/analysis_report.md` —— 逐页逐元素的详细分析报告"
              "（背景 / 填充 / 线条 / 文本 / 动画 / 切换 / 媒体归属）。",
              "6. `assets/asset_map.json` —— 素材使用映射：每个素材用在哪一页、"
              "哪个位置与尺寸（文件需拷贝进你网页工程的 `assets/` 或转 base64）。",
              "7. `assets/` —— 从源 PPT 提取的实体素材"
              "（images / videos / audios / icons），供放入网页对应位置。",
              "8. `references/pages/` —— 源 PPT 每页导出的 PNG 截图"
              "（多模态参考，见下文「页面截图」一节）。"]
    if has_user_script:
        lines += ["9. `references/user_script.md` —— **用户原稿/灵感（唯一内容来源）**："
                  "新 PPT 的全部文字只能来自这份原稿，见「内容来源」章节。"]
    lines.append("")

    # 内容来源（最重要规则）
    if has_user_script:
        lines += ["## 内容来源（最重要规则，违者重做）",
                  "用户已在程序中提供了原稿/灵感，保存在 `references/user_script.md`：",
                  "- **新 PPT 的文本只能来自这份原稿**；原稿是用户的原始表达，"
                  "你只做**排版组织**（按各元素的容量约束分段/精简），"
                  "**不得增删原意、不得改写措辞、不得杜撰内容**；",
                  "- 若原稿长度超出单页容量，按内容结构拆分到多页，"
                  "**不许截断或删除原稿信息**；",
                  "- 源模板与 Skill 中出现的全部文字仅供了解版式/配色/素材布局，"
                  "**绝不作为内容来源**。",
                  ""]
    else:
        lines += ["## 内容来源（最重要规则，违者重做）",
                  "用户未提供原稿：你需要基于用户本次提出的主题/需求来编排内容。",
                  "但以下规则仍然强制：",
                  "- 源模板与 Skill 中出现的全部文字仅供了解版式/配色/字体与素材"
                  "布局，**绝不照搬为内容**；",
                  "- 内容密度参考各元素的容量约束（`layout_spec.json` 中 "
                  "`max_chars` / `max_lines`），保持页面不溢出；",
                  "- 宁可用更贴切的内容重写，也不要复制源模板文字充数。",
                  ""]

    # 全局风格 DNA（含自动提取的视觉 DNA：渐变/阴影/字体/文字密度/简约度）
    lines += ["## 全局风格 DNA（必须复刻）",
              f"- 页面画布：{slide_size}。",
              f"- 主题色板：{theme_colors}。",
              f"- 母版锁定元素：{master_count} 个（Logo / 页码 / 页脚 / 日期），"
              "网页中同样需要以一致方式复刻到每一页。",
              ""]
    # 由程序自动"感知"模板气质：把渐变/阴影/字体分级/文字密度/简约度
    # 量化后写进 Skill，保证任何 AI agent 都能复刻出同一风格
    dna_lines = render_visual_dna(extract_visual_dna(blueprint))
    if dna_lines:
        lines += ["### 视觉风格 DNA（程序自动感知模板气质，必须复刻）",
                  ""]
        lines += dna_lines

    # 版式复刻机制（**硬规则**）
    # 说明：此前的文案是"页数由内容决定、同一版式可复用于多个页面、不必让源模板
    #      每一页都出现"——AI 拿到这种授权后，会自行设计一套版面并套用到全片，
    #      结果每份稿子都是"红方块标题 + 一条红线 + 左要点 / 右卡片"，与参考 PPT
    #      的版式严重不符（用户实测反馈）。因此改为：以逐页骨架为起点、
    #      逐页复刻源版式，页数可以按内容增减，但**版式只能来自源模板**。
    lines += ["## 版式复刻（硬规则：版式只能来自源模板，禁止自创）",
              "**判定标准**：新网页里每一页，都应该能在 `layout_skeleton.html`"
              "里找到**结构一一对应**的那一页——元素数量、位置、尺寸、层级一致，"
              "只有文字与素材不同。做不到这一点就是不合格，必须返工。",
              "",
              "工作方式：",
              "1. **以 `layout_skeleton.html` 为起点**：复制成 `index.html`，"
              "然后逐页替换文本槽位与图片素材；元素的 `left/top/width/height`"
              "**一个字都不改**。",
              "2. **一页对一页复刻**：源模板有 9 页骨架，你的成品就按内容需要选其中"
              "合适的页来用（可以少用、可以复用同一页结构，但**不能自创结构**）。",
              "3. **禁止全片套同一个自造版式**：不许所有页面都做成"
              "「左上角红方块+标题 → 一条横线 → 左边要点 / 右边卡片或图片」。"
              "源模板本身是丰富多样的（整幅色块标题区、三图并列、四图带图注、"
              "大段文本页、纯红底过渡/结尾页…），必须把这些差异如实复刻出来。",
              "4. **版式与内容的匹配**：按 `page_type`（封面/目录页/小节页/内容页/"
              "图文页/小结页/互动页/结束页）与 `scenario`（适用场景）为每块内容"
              "挑选最合适的源版式；内容多就用多页、内容少就用少页，"
              "**不得为了凑源模板页数而灌水**，也不得因为页数变了就自造版式。",
              "5. **结构确实不合适时**：换用**另一个源页的结构**（照抄其骨架），"
              "而不是发明新结构；固定元素（页面边框、色带、页脚、Logo 位、"
              "锁定素材）在任何情况下都不得删除或移动。",
              "6. **装不下就改内容不改版式**：精简文字、拆页、或改用容量更大的源版式页，"
              "绝不允许挤压、移动、缩放骨架元素。",
              ""]

    # 填骨架的标准作业流程（来自一次真实的 1:1 复刻实践，实测有效）
    # 说明：只讲"以骨架为起点"还不够——AI 仍会漏填槽位、漏掉组合区域、
    #      把装饰带塞满文字。这里把可行的五步与四条边界写成可执行流程。
    lines += ["### 填骨架五步法（标准作业流程，照做即可）",
              "",
              "**第 1 步 · 清点**：先通读 `layout_skeleton.html`，在纸上（或注释里）"
              "列出每一页的槽位清单：`元素 id / 类型 / 坐标 / 容量（约 N 字×M 行）/ "
              "素材位`。**先清点再动手**，这一步能避免 90% 的漏填与错位。",
              "",
              "**第 2 步 · 替换文字**：逐个文本槽位填内容，遵守该槽位的容量"
              "（`layout_spec.json` 的 `max_chars` / `max_lines`）；"
              "容量不够就精简文字或换用容量更大的源版式页，**不要改元素尺寸**。",
              "",
              "**第 3 步 · 替换素材**：把图片槽位的 `src` 换成本地 `assets/` 素材；"
              "`object-fit` 按素材长宽比选——比例接近用 `cover`，"
              "竖长素材放进横槽位用 `contain`（否则会被裁掉主体）。",
              "",
              "**第 4 步 · 复刻组合区域**：组合图形（整幅色块标题区、装饰带、"
              "多图并排区…）在骨架里只有一个区域标记，"
              "**必须对照 `references/pages/page_00N.png` 截图照抄**："
              "该是四图并排就做四图并排、该有图注就补图注，位置尺寸按标记区域来。",
              "",
              "**第 5 步 · 验收闭环（不得跳过）**："
              "`validate_web.py` 自检 → 转换 → 把成品**渲染成图片逐页看** → "
              "与截图的对应页并排比对 → 不一致就返工。"
              "自检通过不等于好看；**最终判定标准是渲染出来的画面**。",
              ""]

    # 骨架的已知边界（实战踩到，必须处理）
    lines += ["### 骨架的 4 个已知边界（实战踩到过，务必逐条处理）",
              "骨架是从解析产物生成的，有些信息它拿不到，或拿到的是近似值。"
              "下面四条都是真实踩过的坑：",
              "",
              "1. **版式继承层可能缺失**：源 PPT 里属于母版/版式/组合内部的色块"
              "（例如某一页右侧的深红圆角面板）可能不在骨架里。"
              "若照骨架直接填字，就会出现**白字落在白底上＝文字隐形**。"
              "做法：对照该页截图，在元素列表**最前面**补一块同位置同尺寸的底色块"
              "（早于文字出现即位于文字之下）。",
              "2. **装饰带/剪影带里不要放文字**：源模板的封面底部横带是**无文字**"
              "装饰（剪影、色带）。若你往这类横带里塞带文字的图（例如年份标签），"
              "它会和页内信息位、页脚互相压字。做法：横带只放无文字装饰；"
              "必需的文字请放在独立槽位里。",
              "3. **骨架给的文字色可能是近似色**：没有记录颜色的槽位，骨架是从截图"
              "采样反推的，可能偏浅（抗锯齿灰边）或与底色接近。"
              "做法：交付前看一遍每页的**可读性**——对比度不足就换成正文色/"
              "模板主色；同一页同类文字（如多条图注）**统一颜色**，"
              "不要让采样色各说各话（同页文字色 ≤3 种）。",
              "4. **源坐标退化的重复槽位**：组合里的文本框有时会被解析成 0×0，"
              "骨架会把它们堆叠在所属组合区域里。"
              "若你已在组合区域按截图重建了真实内容（例如四列图注），"
              "这些重复槽位应当**删除元素**而不是留空——留空会在成品里"
              "变成一块空白和一个空文本框（自检会报 `empty_slot`）。",
              ""]

    # 页面截图
    lines += ["## 页面截图（多模态自适应参考）",
              "`references/pages/*.png` 是源 PPT 每页的真实渲染截图，"
              "用于精确复刻版式、配色、留白与素材摆放。",
              "- **若你（模型）具备图像输入能力**：动手前先逐张查看这些截图，"
              "以它们为视觉基准复刻版式与配色；截图比文字描述更直观，"
              "可有效避免排版/颜色偏差。",
              "- **若你不具备图像输入能力**：跳过这些图片，"
              "改用 `references/layout_spec.json` 与 `references/analysis_report.md`"
              "的文字规格复刻，并在交付说明中**明确告知用户**："
              "「本 Skill 含源 PPT 页面截图，但当前模型不支持图像输入，"
              "本次复刻未参考截图，版式可能存在偏差」。",
              "- 若 `references/pages/` 目录不存在或为空（生成环境未导出截图），"
              "同样按上述无图方式处理并告知用户。",
              ""]

    # 硬性规范：网页制作约束（dom-to-pptx 转换前提）
    lines += ["## 网页制作硬性规范（决定能否被转换成 PPT）",
              "下面的每一条都是**转换能否成功的前提**，违反任意一条都会导致"
              "转换失败或内容丢失，务必逐条遵守：",
              "",
              "### 画布与页面结构",
              "- 每一页是一个 `<div class=\"slide\">` 容器，**固定 1920px × 1080px**，"
              "且 `position: relative; overflow: hidden;`；",
              "- 页内元素一律 `position: absolute` + `left/top/width/height`"
              "（单位必须是 **px**）精确定位；",
              "- 页面内容样式全部写在元素的 `style` 内联属性里"
              "（不要把布局样式写进 `<style>`，避免转换器读不到）；",
              "- **禁止** `transform: translate/scale/skew`、"
              "**禁止** `rem/em/vw/vh` 等相对单位（会导致元素漂移/缩放丢失）。",
              "",
              "### 图片 / 字体 / 素材",
              "- 图片只能用 `assets/` 下的本地素材（相对路径）或 `data:` base64，"
              "**禁止外网图片 URL**（转换引擎无法联网取图）；",
              "- 字体只能用**系统通用字体**（微软雅黑/宋体/黑体/Arial 等），"
              "**禁止网络字体**（Google Fonts / @font-face 外链），"
              "否则对方电脑没有该字体会回退显示；",
              "- 素材的摆放位置与尺寸尽量对齐 `assets/asset_map.json` 中的记录，"
              "保持版式一致。",
              "",
              "### 视频 / 音频",
              "- **禁止** `<video>` / `<audio>` / `<iframe>` 等元素"
              "（dom-to-pptx 无法捕获这类元素）；",
              "- 源 PPT 中若有视频/音频，请在网页中**用色块占位**，"
              "并在色块上标注【此处放置视频/音频】，提示用户转换后自行在"
              "WPS/PowerPoint 中放置。",
              "",
              "### 动画 / 切换（由下方开关决定）",
              ]
    if allow_animation:
        # 允许动画：给出白名单（含时长/延迟/触发/文字构建/方向修饰）
        lines += ["用户已**允许制作动画**。动画只能使用下列白名单 class，"
                  "**禁止自定义 `@keyframes` 动画**：",
                  ""]
        lines += whitelist.build_animation_table_md().splitlines()
        lines += ["**页面切换**：为每个 `.slide` 追加一个 `slide-transition-*` "
                  "class 即可（作用于页面进入时的切换效果）：",
                  ""]
        lines += whitelist.build_transition_table_md().splitlines()
        lines += ["动画目标：**凡源模板元素带动画，复刻时必须在网页中给对应元素"
                  "追加同样的动画 class**（触发方式/方向/时长保持一致），"
                  "不要自行编造白名单之外的动画。",
                  ""]
    else:
        # 禁止动画：整段关闭
        lines += ["用户**未允许制作动画**：网页中**禁止添加任何动画与切换效果**，",
                  "- 禁止使用任何动画 class（fade-in / fly-in 等一律不可用）；",
                  "- 禁止自定义 `@keyframes`；",
                  "- 每个 `.slide` 不要追加 `slide-transition-*` 切换 class。",
                  "页面元素保持静态呈现即可。",
                  ""]

    # 禁止项总表
    lines += ["### 禁止项速查表",
              ""]
    lines += whitelist.build_forbidden_table_md().splitlines()

    # 动画预览说明
    if allow_animation:
        lines += ["### 动画/切换预览（可选）",
                  "如需在浏览器里预览动画效果，可在网页 `<head>` 中引用",
                  "`assets/dom-to-pptx/animations.css` 与 "
                  "`assets/dom-to-pptx/transitions.css`（本 Skill 已随包提供），",
                  "并在页面底部执行 `window.domToPptx.applyBrowserAnimations(document.body)`"
                  "（仅预览用，不写进交付网页亦可；转换由程序自动完成）。",
                  ""]

    # AI 产出要求
    lines += ["## AI 产出要求（交付物清单）",
              "1. **交付一个网页工程目录**：`index.html` + `assets/`（素材文件），"
              "用户把它交给本程序即可转换为 PPTX。",
              "2. **以 `layout_skeleton.html` 为起点**（复制成 index.html），"
              "逐页复刻源版式（见「版式复刻（硬规则）」）：",
              "   - 每页结构必须与骨架里某一页**一一对应**：元素位置/尺寸/层级不变，"
              "只替换文字与素材；",
              "   - 页数可按内容增减，但版式只能来自骨架（禁止自创、禁止全片套同一版式）；",
              "   - 每个 `.slide` 保持 1920×1080 与 px 绝对定位；",
              "   - 素材（图片等）拷贝进你交付的 `assets/` 或用 base64 内联，"
              "路径相对 index.html。",
              "3. 文字内容按「内容来源」章节组织，遵守各元素的容量约束"
              "（`layout_spec.json` 的 max_chars / max_lines）。",
              "4. 动画/切换按「网页制作硬性规范」章节执行（是否允许由开关决定）。",
              "5. 生成后用 `python validate_web.py index.html` 自检，"
              "**务必修正全部 error 级问题**（对照规范逐条核验）。",
              "6. 最终交付：网页工程文件夹路径（含 index.html），"
              "并**逐页说明该页复刻的是骨架里的第几页**、替换了哪些文字与素材、"
              "以及动画/切换情况。",
              ""]

    # 残留检查清单
    lines += ["## 残留检查（交付前必做）",
              "生成完毕后，逐项核对以下清单，**任一未通过都不得交付**：",
              "- [ ] **逐页版式核对（最容易失败的一条）**：把你成品里每一页与 "
              "`layout_skeleton.html` 对应页并排对比——元素数量、位置、"
              "尺寸、层级是否一致？有没有出现\"全片一个味道\""
              "（每页都是左上标题 + 左边要点 + 右边卡片/图片）？发现自创版式必须返工；",
              "- [ ] 网页中没有出现源模板/Skill 中的任何示例文字"
              "（逐页目视检查，重点看是否出现内容来源之外的内容）；",
              "- [ ] 所有文字均已来自内容来源（原稿或主题），"
              "没有残留 `【主标题】` / `【要点一】` 等占位符；",
              "- [ ] 页面数量与内容结构匹配，没有为凑数而保留/复制无意义页面；",
              "- [ ] 每个 `.slide` 尺寸为 1920×1080，元素均为 px 绝对定位，"
              "无 transform 位移/缩放、无 rem/em/vw/vh；",
              "- [ ] 图片全部来自本地 `assets/` 或 base64，无外网 URL；",
              "- [ ] 没有 `<video>` / `<audio>` / `<iframe>` 元素"
              "（视频/音频已用色块占位并标注）；",
              "- [ ] 字体均为系统通用字体，无网络字体；",
              "- [ ] **文字看得清**：每处文字与身后底色的对比度够"
              "（自检的 `low_contrast` 告警逐条确认）？浅灰字压浅灰底、"
              "白字落白底都属于不合格；",
              "- [ ] **文字不压字**：同页没有两处文字框重叠"
              "（自检的 `text_collision` 告警逐条确认）？装饰带里没有塞文字？",
              "- [ ] **没有空槽位**：没有任何槽位是「留着没填」的"
              "（自检的 `empty_slot` 告警逐条确认）？冗余槽位已删除元素；",
              "- [ ] **组合区域已按截图复刻**：骨架里标记为组合图形的区域，"
              "已对照 `references/pages/page_00N.png` 补齐内部结构"
              "（多图并排/图注/色块），而不是留一块空白或自创排布；"]
    if allow_animation:
        lines += ["- [ ] 动画/切换只使用了白名单 class，无自定义 @keyframes；"]
    else:
        lines += ["- [ ] 网页未使用任何动画/切换 class（用户未允许动画）；"]
    lines += ["- [ ] `python validate_web.py index.html` 通过（无 error 级问题），"
              "且 render 出来的每一页都亲眼看过一遍（渲染图才是最终判定）。",
              ""]
    # 内容优先自检清单：与上面的"残留检查"互补——那份查内容隔离与转换合规，
    # 这份查内容组织是否遵守「一页一事 / 字少图多 / 层级≤3」的核心原则。
    lines += build_self_check_md(subject="web")
    return "\n".join(lines)
