# -*- coding: utf-8 -*-
"""
skill_md.py —— 生成 SKILL.md 核心指令文档

功能：
    根据 Blueprint 蓝图动态生成 SKILL.md 的完整文本内容，包含：
        - 功能与使用流程说明
        - 全局约束（AI 只产出文本、样式锁定、输出纯 JSON）
        - 页面结构概览（逐页列出可编辑元素的 ID / 样式 / 容量约束 / 原文示例）
        - AI 输出格式要求（JSON schema 示例）

说明：
    本模块只负责 SKILL.md 文本的组装，不涉及文件写入；
    文件写入见同模块 generator.py。
"""

from __future__ import annotations

from typing import Dict, List, Optional

from ..parser.blueprint import Blueprint, SlideRecord
from .design_principles import build_content_first_md, build_self_check_md
from .placeholders import PLACEHOLDER_BODY, assign_placeholders, get_attr


def _fmt_style(style) -> str:
    """
    将元素样式摘要为一行描述（字号 / 字体 / 颜色 / 加粗）。

    参数：
        style: 元素的 StyleRecord 对象或 dict（可为 None）。

    返回值：
        str: 样式摘要，如“44pt 字魂24号-镇魂手书 #FFD77F 加粗”。
    """
    font = get_attr(style, "font")
    if font is None:
        return "无"
    parts: List[str] = []
    size = get_attr(font, "size")
    if size is not None:
        parts.append(f"{size:g}pt")
    parts.append(get_attr(font, "name") or "默认字体")
    parts.append(get_attr(font, "color") or "默认色")
    if get_attr(font, "bold"):
        parts.append("加粗")
    return " ".join(parts)


def _fmt_constraint(constraints) -> str:
    """
    将容量约束摘要为一行描述。

    参数：
        constraints: 元素的 ConstraintInfo 对象或 dict（可为 None）。

    返回值：
        str: 容量约束摘要，如“≤30字，≤2行”。
    """
    if constraints is None:
        return "无"
    parts: List[str] = []
    max_chars = get_attr(constraints, "max_chars")
    max_lines = get_attr(constraints, "max_lines")
    if max_chars is not None:
        parts.append(f"≤{max_chars}字")
    if max_lines is not None:
        parts.append(f"≤{max_lines}行")
    return "，".join(parts) or "无"


def _fmt_asset(el, assets: Optional[Dict]) -> str:
    """
    返回元素关联素材的文件路径（来自蓝图的 global_assets）。

    参数：
        el: 元素记录（ElementRecord 或 dict）。
        assets (Optional[Dict]): 全局媒体资源字典（global_assets）。

    返回值：
        str: 素材相对路径（如 assets/images/xxx.png）；无素材返回 —。
    """
    # 元素通过 image_ref / media_ref 指向 global_assets 中的键
    ref = get_attr(el, "image_ref") or get_attr(el, "media_ref")
    if not ref or not assets:
        return "—"
    path = assets.get(ref)
    return f"`{path}`" if path else "—"


def _build_slide_table(slide: SlideRecord, assets: Optional[Dict]) -> List[str]:
    """
    构建单页可编辑元素清单的 Markdown 表格行。

    内容隔离：
        表格中的「占位示例」列不展示源模板原文，而是按字号为每个可编辑元素
        显示【标题】/【副标题】/【正文】占位符，防止 AI 把源文字照搬进新 PPT。

    参数：
        slide (SlideRecord): 单页幻灯片记录。
        assets (Optional[Dict]): 全局媒体资源字典（global_assets）。

    返回值：
        List[str]: 表格行列表（含表头与分隔行）。
    """
    editable = [el for el in slide.elements if el.is_editable]
    if not editable:
        return ["本页无可编辑文本元素（内容已锁定在模板中）。"]
    # 占位符角色由 placeholders.assign_placeholders 统一分配（与 layout_spec.json
    # 的 default_text 严格一致；此处不再自行排名，避免两份产物角色错位）
    placeholder = assign_placeholders(slide)
    rows: List[str] = ["| 元素 ID | 名称 | 类型 | 样式 | 容量约束 | 占位示例 | 关联素材 |",
                       "| --- | --- | --- | --- | --- | --- | --- |"]
    for el in editable:
        rows.append(f"| {el.id} | {el.name or '—'} | {el.type} | "
                    f"{_fmt_style(el.style)} | {_fmt_constraint(el.constraints)} | "
                    f"{placeholder.get(el.id, PLACEHOLDER_BODY)} | {_fmt_asset(el, assets)} |")
    rows.append("")
    rows.append("> 说明：上表「占位示例」列的 default_text 已被替换为"
                "【标题】/【副标题】/【正文】占位符，仅标示该位置应填入的新内容角色；"
                "**严禁照搬源模板或 Skill 中的任何示例文字**，"
                "新 PPT 文本只能来自用户提供的说课稿/主题。")
    return rows


def build_skill_md(blueprint: Blueprint, skill_name: str,
                   allow_expand: bool = False) -> str:
    """
    【模块核心 API】根据蓝图生成 SKILL.md 完整文本（风格复刻指导）。

    定位：
        本 Skill 是「模式一」的核心产出物，指导 AI **从零构建**一份
        与源模板「感觉基本一致、内容完全不同」的新 PPT，而不是往
        原模板文件里填字。因此文档必须：
            1. 明确告知 AI 阅读 references/ 中的分析结论（蓝图 JSON + 报告 MD）；
            2. 明确告知 AI assets/ 中的素材及其在源 PPT 中的页/位置/尺寸
               （见 assets/asset_map.json）；
            3. 给出 AI 的产出要求（python-pptx 从零构建、复刻风格 DNA、
               素材放回对应位置、遵守容量约束、用配套脚本自检）。
        模式一拓展（allow_expand=True 时额外）：
            4. 增加「动态改版式（容器扩展）」章节：说明可扩展容器的定位方式
               （layout_spec.json 中 expandable: true）与执行载体
               （scripts/extend_layout.py），允许 AI 按内容密度增删条目，
               同时强调其余元素（风格 DNA）仍完全锁定。

    参数：
        blueprint (Blueprint): 模板蓝图（数据源）。
        skill_name (str): Skill 名称（通常为模板名）。
        allow_expand (bool): 是否开启受控弹性（动态改版式）。True 时
            追加「动态改版式（容器扩展）」章节并调整 AI 产出要求；
            False 时保持版式完全锁定（仅文本替换）。默认 False。

    返回值：
        str: SKILL.md 的完整 Markdown 文本。
    """
    meta = blueprint.meta
    template_name = (meta.template_name if meta and meta.template_name
                     else skill_name)
    # 全局画布信息
    slide_size = "未知"
    if meta and meta.slide_width and meta.slide_height:
        slide_size = f"{meta.slide_width:g} × {meta.slide_height:g} px"
    theme_colors = "，".join(meta.theme_colors) if meta and meta.theme_colors else "—"
    master_count = len(blueprint.master.locked_elements) if blueprint.master else 0

    # YAML frontmatter：供 DeepSeek Harness / Claude Code 等 Agent Skills
    # 平台识别。dsh 要求 name + description 必填，缺失会被直接忽略。
    frontmatter: List[str] = [
        "---",
        f"name: {template_name}",
        f"description: 依据源模板「{template_name}」复刻制作内容全新、风格一致的 PPT。"
        "当用户要求做一份与某 PPT 模板风格相同、内容不同的演示文稿时使用。",
        "whenToUse: 用户给出制作 PPT 的主题需求，且需要与源模板保持"
        "版式 / 配色 / 字体 / 动画 / 切换一致时。",
        "compatibility: 需要 Python 3 与 python-pptx；适用于 DeepSeek Harness"
        " / Claude Code 等支持 Agent Skills 规范的 agent。",
        "---",
        "",
    ]
    lines: List[str] = frontmatter + [
        f"# {template_name} PPT 复刻 Skill（风格复刻 · 内容重生）", ""]
    # 功能与定位
    lines += ["## 功能",
              f"本 Skill 用于让 AI 依照源模板「{template_name}」的整体风格，"
              "制作一份**内容全新、感觉一致**的 PPT。",
              "**AI 是 PPT 的制作者**：基于本 Skill 提供的分析结论与素材，"
              "用 python-pptx 从零构建一份新的 .pptx，而不是往原模板文件里填字。",
              "",
              "一句话要求：**版式、配色、字体、动画、素材位置与源模板保持一致，"
              "文本内容根据用户主题全新编写。**",
              ""]
    # 执行环境与安装（DeepSeek Harness / Claude Code 等）
    lines += ["## 执行环境（DeepSeek Harness / Claude Code）",
              "本 Skill 遵循 Agent Skills 规范（SKILL.md + scripts/ + assets/ + "
              "references/），可在以下 agent 中执行：",
              f"- **DeepSeek Harness（dsh）**：把整个 `{template_name}.skill`"
              " 文件夹复制到 `~/.dsh/skills/`（个人全局）或项目根 `.dsh/skills/`"
              "（项目级），dsh 会自动发现并热加载；之后直接向 agent 描述 PPT 主题"
              "需求即可，agent 会按本 Skill 制作。",
              "- **Claude Code**：把文件夹放入 `~/.claude/skills/`，通过 `/技能名`"
              "或让 agent 自动加载。",
              "- 其他支持 Agent Skills 规范（name + description frontmatter）的平台同理。",
              ""]
    # 内容优先原则（最重要的工作顺序）：必须先于风格 DNA / 版式细节出现，
    # 因为"先框架后美化"的顺序本身就是方法；文本与阈值同源于 design_principles。
    lines += build_content_first_md(subject="pptx")
    lines += ["## 视觉语法蓝图（先决定怎么讲清，再决定怎么做漂亮）",
              "在选择模板版式、绘制图形或填文字之前，先把每页写入 "
              "`references/page_blueprints.json`。使用 `references/visual_grammar_catalog.json` "
              "识别唯一主关系：因果、流程、时间、对比、层级、循环、构成、递进、证据或独立列表。",
              "运行 `python scripts/validate_page_blueprints.py references/page_blueprints.json`。"
              "未通过时必须回到内容拆解；不得用默认卡片、无意义箭头或装饰图标掩盖逻辑。",
              "本模式受模板合同限制：若模板版式池不含所需关系图，不能强行拼造；"
              "应改用设计师美学 Skill 或取得用户同意后重设计页面。",
              ""]
    # 必读材料
    lines += ["## 必读材料（动手前请先阅读）",
              "1. `references/template_contract.json` —— **模板合同（优先遵守）**："
              "每页的 `fixed_elements` 是必须原样复刻的设计骨架；`slots` 是唯一"
              "允许填入新内容的位置。不得新增、删除、移动固定元素，也不得改变槽位"
              "坐标、尺寸、字体或样式。",
              "2. `references/layout_spec.json` —— 模板蓝图：每页结构、元素 ID / "
              "坐标 / 字体 / 颜色 / 容量约束 / 动画 / 切换的完整规格；"
              "每页含 `page_type`（版式类型）与 `scenario`（适用场景）标签，"
              "供你按新内容挑选版式页。",
              "3. `references/analysis_report.md` —— 逐页逐元素的详细分析报告"
              "（背景 / 填充 / 线条 / 文本 / 动画 / 切换 / 媒体归属）。",
              "4. `assets/asset_map.json` —— 素材使用映射：每个素材用在哪一页、"
              "哪个元素、什么位置与尺寸。",
              "5. `assets/` —— 从源 PPT 提取的实体素材"
              "（images / videos / audios / icons）。",
              "6. `references/pages/` —— 源 PPT 每页导出的 PNG 截图"
              "（多模态参考，见下文「页面截图」一节）。",
              ""]
    # 全局风格 DNA
    lines += ["## 全局风格 DNA（必须复刻）",
              f"- 页面尺寸：{slide_size}。",
              f"- 主题色板：{theme_colors}。",
              f"- 母版锁定元素：{master_count} 个（Logo / 页码 / 页脚 / 日期），"
              "新 PPT 中同样需要以一致方式复刻到每一页。",
              ""]
    # 版式选择机制（页数由内容决定，不机械复刻源页数）
    lines += ["## 版式选择（页数由内容决定，勿机械复刻源页数）",
              "源模板的页数是其作者按当时内容编排的，**不代表新 PPT 也必须同页数**。",
              "- 先通读用户的说课稿/主题，梳理出内容结构：需要几块内容、每块讲什么、"
              "是否需要目录/小结/互动/结尾等环节。",
              "- 以内容确定页数与每页用途：内容多就多用页，内容少就少用页，"
              "**不得为了凑源模板页数而拆分或灌水**。",
              "- 从 `references/layout_spec.json` 的「版式池」中，按每页的 "
              "`page_type`（封面/目录页/小节页/内容页/图文页/小结页/互动页/结束页）"
              "与 `scenario`（适用场景）挑选与当前页内容最匹配的版式；",
              "**同一版式可复用于多个页面**（换文字/素材即可），不合适该页内容的版式"
              "可以不用，不必让源模板每一页都出现在新 PPT 里。",
              "- 无论用哪种版式，**版式本身的样式（配色/字体/位置/动画）必须按源模板复刻**。",
              ""]
    # 页面结构与版式
    lines += ["## 页面结构与版式（逐页）",
              "下表逐页列出**可编辑**文本元素与关联素材（其余元素为锁定样式，"
              "内容不可修改，但位置/样式需复刻）。",
              ""]
    for slide in blueprint.slides:
        lines.append(f"### 第 {slide.slide_id + 1} 页（slide_id={slide.slide_id}，"
                     f"布局：{slide.layout_type}）")
        lines.extend(_build_slide_table(slide, blueprint.global_assets))
        lines.append("")
    # 素材使用说明
    lines += ["## 素材使用说明",
              "- `assets/` 目录是从源 PPT 提取的实体素材，按 images / videos / "
              "audios / icons 子目录存放，文件名即素材本体。",
              "- `assets/asset_map.json` 标明了每个素材在源 PPT 中出现的页、"
              "元素 ID、位置与尺寸；AI 应将素材放回对应的页与位置，保持版式一致。",
              "- 若某素材与用户主题不符，可替换为风格相近的同类素材，"
              "但**位置与尺寸必须保持与源模板一致**。",
              ""]
    # 内容隔离（最重要规则）
    lines += ["## 内容隔离（最重要规则，违者重做）",
              "本 Skill 与源模板中的全部文字，**仅供了解版式、配色、字体与素材布局**，"
              "绝不作为新 PPT 的内容来源。",
              "- **新 PPT 的文本只能来自用户提供的说课稿/主题**，由你按各元素的"
              "容量约束（max_chars / max_lines）重新组织、精炼成稿。",
              "- `references/layout_spec.json` 中所有可编辑元素的 default_text 已是"
              "【标题】/【副标题】/【正文】占位符，`references/analysis_report.md`"
              "中出现的源模板文字均为示例——**一律不得照搬**。",
              "- 锁定元素（页脚/页码/日期等）的文字是模板固定元素，保留即可，"
              "也不作为内容来源。",
              "- 若某页现有内容中没有与之匹配的信息，宁可用更贴切的文字重写，"
              "也不要复制源模板文字充数。",
              ""]
    # 页面截图（多模态自适应）
    lines += ["## 页面截图（多模态自适应参考）",
              "`references/pages/*.png` 是源 PPT 每页的真实渲染截图，"
              "用于精确复刻版式、配色、留白与素材摆放。",
              "- **若你（模型）具备图像输入能力**：动手前先逐张查看这些截图，"
              "以它们为视觉基准复刻版式与配色；截图比文字描述更直观，"
              "可有效避免排版/颜色偏差。",
              "- **若你不具备图像输入能力**：跳过这些图片，"
              "改用 `references/layout_spec.json` 与 `references/analysis_report.md`"
              "的文字规格复刻，并在产出说明中**明确告知用户**："
              "「本 Skill 含源 PPT 页面截图，但当前模型不支持图像输入，"
              "本次复刻未参考截图，版式可能存在偏差」。",
              "- 若 `references/pages/` 目录不存在或为空（生成环境未导出截图），"
              "同样按上述无图方式处理并告知用户。",
              ""]
    # 动态改版式（容器扩展）——模式一拓展：受控弹性
    # 仅在用户勾选「同意 AI 改版式」时生成此章节，指导 AI 对可扩展容器
    # 按内容密度动态增删条目（由脚本确定性执行，避免 AI 手改版式出错）。
    if allow_expand:
        lines += ["## 动态改版式（容器扩展）",
                  "用户已同意**对可扩展容器动态改版式**（受控弹性）：在保持"
                  "风格 DNA（配色/字体/母版/动画/切换）完全不变的前提下，"
                  "允许按内容密度增删**要点列表类**容器的条目。",
                  "- **哪些元素可扩展**：`references/layout_spec.json` 中标有 "
                  "`expandable: true` 的文本元素（含 `item_count` 当前条目数、"
                  "`item_step` 单条步进、`max_items` 容量上限），"
                  "通常是某页的要点/列表文本框。",
                  "- **如何扩展**：不要把条目硬塞进模板固定条数；直接在内容 JSON "
                  "中为可扩展容器提供一个**条目数组**（条数可多于 `item_count`，"
                  "但不得超过 `max_items`），然后运行：",
                  "```bash",
                  "python scripts/extend_layout.py \\",
                  "    references/layout_spec.json content.json skeleton.pptx final.pptx",
                  "```",
                  "脚本会确定性执行「复制现有条目节点 + 位移 + 样式克隆 + 填文本」，"
                  "保证新增条目与模板条目视觉一致（字体/字号/颜色/间距）。",
                  "- **增删之外的元素一律不动**：除可扩展容器外，其余元素"
                  "（标题框/图片/自选图形/锁定元素/动画/切换）仍然锁定，"
                  "**不得增删、移动或改样式**，避免改乱版式。",
                  "- **容量超限**：若某容器内容条数超过 `max_items`，"
                  "应拆分为多个页面或精简条目，不要溢出文本框。",
                  ""]
    # AI 产出要求
    lines += ["## AI 产出要求",
              "1. 用 **python-pptx** 从零构建 .pptx（建议先运行 "
              "`python scripts/build_pptx.py references/layout_spec.json skeleton.pptx`"
              " 生成版式骨架，再在骨架上替换文本内容与素材）。",
              "2. **版面结构、配色、字体、动画、切换** 与源模板保持一致；"
              "页数按内容决定（见「版式选择」章节），从版式池挑选页面时，"
              "**所选页的样式必须完整复刻**；骨架已自动克隆源模板的动画/切换，"
              "替换内容时**勿增删或重命名形状**，否则会破坏动画目标。",
              "3. 文本内容根据用户主题**全新编写**，并遵守各元素的容量约束"
              "（总字符数 ≤ 单行上限 max_chars × 行数上限 max_lines，"
              "行数 ≤ max_lines）。",
              "4. 骨架**已确定性构建**以下元素，AI 直接基于骨架微调即可：",
              "   - **自选图形**（矩形/圆角矩形/菱形/箭头/椭圆等）：已按源模板的"
              "类型、填充色、边框、旋转角度重建；",
              "   - **视频**：已用 `add_movie` 嵌入实体文件（位置与尺寸一致）；",
              "   - **音频**：已以 `p:media` 嵌入实体文件；",
              "   - **图片/图标**：已插入 `assets/` 中的实体素材；",
              "   - **锁定文本**（页脚/页码/日期等）：已生成占位文本框保持版式。",
              "5. 动画与切换效果**无需手动编写**——`build_pptx.py` 已从源模板"
              "`assets/template.pptx` 克隆每页的 `p:timing` / `p:transition` XML，"
              "并把形状引用重映射到骨架中的新形状 ID；AI 只须保持形状不变（仅改文字），"
              "即可完整保留源模板的动画与切换（效果名、触发方式、方向、时长）。",
              "6. 已知限制（需 AI 按 `references/analysis_report.md` 手动复刻）："
              "**自由形状**与**组合**在骨架中以占位文本框呈现，AI 应参照分析报告"
              "中的造型与填充信息重建，位置与尺寸须与源模板一致。",
              "7. 生成后用 `python scripts/validate.py <成品.pptx>` 自检，"
              "确保与模板 DNA 一致（页数 / 字体 / 配色 / 素材 / 占位符残留）。",
              "8. 最终输出：一份可直接打开的成品 .pptx 文件路径。",
              ""]
    # 受控弹性开启时，在产出要求末尾追加执行提示，避免与章节分离
    if allow_expand:
        lines += ["> **动态改版式提醒**：若内容条数需要超过模板固定条数，"
                  "请按上文「动态改版式（容器扩展）」章节，"
                  "用 `scripts/extend_layout.py` 完成容器扩展，"
                  "不要直接增删/移动其它元素。",
                  ""]
    # 残留检查清单（内容隔离的落地检查）
    lines += ["## 残留检查（交付前必做）",
              "生成完毕后，逐项核对以下清单，**任一未通过都不得交付**：",
              "- [ ] 新 PPT 中没有出现源模板/Skill 中的任何示例文字"
              "（逐页目视检查，重点看是否出现说课稿之外的内容）；",
              "- [ ] 所有可编辑文本元素均已替换为说课稿内容，"
              "没有残留 `【标题】` / `【副标题】` / `【正文】` 占位符；",
              "- [ ] 页面数量与版式选择符合说课稿的内容结构，"
              "没有为凑数而保留/复制无意义页面；",
              "- [ ] 每页版式（配色/字体/位置/素材/动画/切换）与所选版式页一致；",
              "- [ ] 素材全部来自 `assets/`（可替换为同风格素材），位置与尺寸符合版式；",
              "- [ ] `python scripts/validate.py <成品.pptx>` 通过。",
              ""]
    # 内容优先自检清单：与上面的"残留检查"互补——那份查内容隔离，
    # 这份查内容组织是否遵守「一页一事 / 字少图多 / 层级≤3」的核心原则。
    lines += build_self_check_md(subject="pptx")
    return "\n".join(lines)
