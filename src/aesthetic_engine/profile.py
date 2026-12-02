"""跨 PPT 语料库的设计语言统计与 Skill 文本组装。"""

from __future__ import annotations

from collections import Counter
from typing import Any, Dict, Iterable, List


def _top(counter: Counter, limit: int) -> List[Dict[str, Any]]:
    return [{"value": value, "count": count}
            for value, count in counter.most_common(limit)]


def build_designer_profile(decks: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """把多份 Blueprint 的视觉 DNA 合成为一份“设计证据”，不假装成审美结论。"""
    rows = list(decks)
    colors: Counter = Counter()
    fonts: Counter = Counter()
    gradients: Counter = Counter()
    layout_types: Counter = Counter()
    element_types: Counter = Counter()
    total_pages = total_elements = total_chars = total_shadows = 0

    for row in rows:
        dna = row.get("visual_dna") or {}
        total_pages += int(row.get("slide_count") or 0)
        total_elements += int(row.get("element_count") or 0)
        total_chars += int(row.get("text_chars") or 0)
        total_shadows += int(dna.get("shadow_count") or 0)
        for item in dna.get("dominant_colors") or []:
            colors[item.get("color")] += int(item.get("count") or 0)
        for item in dna.get("fonts") or []:
            fonts[item.get("name")] += int(item.get("count") or 0)
        for item in dna.get("gradients") or []:
            key = " → ".join(item.get("colors") or [])
            if item.get("angle") is not None:
                key += f" ({item['angle']}°)"
            gradients[key] += int(item.get("count") or 0)
        layout_types.update(row.get("layout_types") or [])
        element_types.update(row.get("element_types") or [])

    return {
        "version": 1,
        "deck_count": len(rows),
        "slide_count": total_pages,
        "evidence": {
            "dominant_colors": _top(colors, 10),
            "fonts": _top(fonts, 8),
            "gradients": _top(gradients, 8),
            "layout_types": _top(layout_types, 8),
            "element_types": _top(element_types, 8),
            "avg_elements_per_slide": round(total_elements / max(1, total_pages), 1),
            "avg_chars_per_slide": round(total_chars / max(1, total_pages), 1),
            "shadow_ratio": round(total_shadows / max(1, total_elements), 3),
        },
        "interpretation_rule": (
            "以上是跨作品的可验证证据，不等于固定模板。制作 Agent 必须先观察"
            " references/pages/ 中的图片，再将这些证据归纳为适合当前主题的视觉方案。"
        ),
    }


def _fmt_top(items: List[Dict[str, Any]], fallback: str = "由页面图片判断") -> str:
    values = [str(item.get("value")) for item in items if item.get("value")]
    return "、".join(values) if values else fallback


def build_aesthetic_skill_md(skill_name: str, profile: Dict[str, Any],
                             has_vision_analysis: bool) -> str:
    """创建可交给任意 Agent 的设计师美学 Skill。"""
    evidence = profile.get("evidence") or {}
    palette = _fmt_top(evidence.get("dominant_colors") or [])
    fonts = _fmt_top(evidence.get("fonts") or [])
    gradients = _fmt_top(evidence.get("gradients") or [])
    vision_note = (
        "`references/vision_observations.json` 含视觉模型对代表页的补充观察；"
        "它是辅助意见，页面图片本身仍是最高优先级。"
        if has_vision_analysis else
        "本次未配置视觉模型，因此没有伪造自动美术评论。请你直接观看"
        "`references/pages/` 的参考页，先写出自己的设计判断再开始制作。"
    )
    return f"""---
name: {skill_name}
description: 学习一位设计师的 PPT 美学语料库，为新主题创作同等审美水准、内容原创的演示文稿。
whenToUse: 用户需要一份风格高级、具有明确设计人格、但不机械复刻某一页模板的 PPT 时使用。
---

# {skill_name} 美学创作 Skill

## 任务定位

你不是模板描图员，而是这位设计师的创作搭档。请学习参考作品的审美判断、信息节奏和视觉气质，为用户主题设计一份**内容原创、结构适配、像同一位设计师会做出来的** PPT。

不要复刻某一页的文字、图片、坐标或版式。可以复用设计语言，也必须根据新主题重新选择叙事、构图与视觉主角。

## 必读语料

1. `references/pages/`：每份参考作品的逐页 PNG。这是理解美学的首要证据。
2. `references/designer_profile.json`：跨 {profile.get('deck_count', 0)} 份作品的客观统计。
3. `references/corpus_catalog.json`：作品与页面索引，用于按不同内容场景寻找灵感。
4. {vision_note}
5. 如果存在 `references/curated_aesthetic_analysis.md`，优先阅读其中经过人工或高级视觉模型复核的美术判断。
6. `references/cover_critique_protocol.md`：封面必须通过的美术审查；封面标题必须作为主视觉物件设计。
7. 如果存在 `references/iteration_lessons.md`，将其视为来自已审阅成品的优先纠偏规则。
8. `references/reference_atlas/atlas_guide.md` 与 `retrieval_index.json`：每页蓝图确定后，检索 3–5 张关系和页面角色相近的真实参考页。学习它们的主视觉、证据作用、文字退让、构图和材料感，绝不复制坐标、文字或素材。`heuristic_candidate` 只是一条待确认标签，不能当作设计师意图。
9. `references/visual_grammar_catalog.json`、`visual_grammar_workflow.md` 与 `page_blueprint_contract.md`：先用映射表把每页内容拆成因果、流程、时间、对比、层级等一种主关系；先写 `references/page_blueprints.json`，并运行 `python scripts/validate_page_blueprints.py references/page_blueprints.json`。未通过前不得画页面。
10. `references/visual_composition_guide.md`：图形骨架和细节层的美术判断；它在页面蓝图通过后才使用，不能把基础形状直接当成成品。
11. `references/authorship_audit_guide.md`：完成缩略图后按此指南判断页面是否是有主题的画面，而非把文字塞进同一套版式。
12. `references/delivery_gate.md`：成品必须交回本项目运行视觉门禁；报告为 `PASS` 前不能称为最终版或交付版。

## 已观察到的设计证据

- 常出现的颜色：{palette}。
- 常出现的字体：{fonts}。
- 常出现的渐变语言：{gradients}。
- 平均每页约 {evidence.get('avg_elements_per_slide', '—')} 个元素、{evidence.get('avg_chars_per_slide', '—')} 个文字；这反映了信息密度倾向，不是硬性字数限制。
- 阴影元素比例约 {evidence.get('shadow_ratio', '—')}；是否使用阴影取决于它是否服务层次与氛围。

## 创作工作流

1. **先看图，再写设计意图。** 选择至少 6 张跨不同作品的参考页，写出本次 PPT 的设计人格：情绪、色彩关系、字体态度、留白节奏、图像风格、装饰语汇与禁忌。
2. **先定信息叙事。** 每页只承担一个清楚的沟通任务。删掉不能支撑结论的文字，不用项目符号堆满页面。
3. **先写配色分镜。** 不只列出色值，还要规定每段内容的明暗与温度：哪几页需要深色压场，哪几页留为浅色呼吸，强调色何时只落在证据或结论上。背景色、结构色、强调色各有职责，不能把一套浅底、藏蓝字、金棕细线平铺到全套。
4. **先完成页面蓝图，后开始美术。** 逐页创建 `references/page_blueprints.json`：每页只能选一个主关系，并从 `visual_grammar_catalog.json` 选择允许的图形骨架、阅读方向、节点和证据。运行 `python scripts/validate_page_blueprints.py references/page_blueprints.json`；失败就回到内容拆解，不得用排版掩盖逻辑不清。流程用路径和产出，因果用方向、分叉或汇聚，层级用归属，对比用共享轴，证据页必须指明证据如何支撑结论。只有确实不存在可视化关系的信息才用列表。
5. **先检索朋友的同类设计判断。** 每页蓝图通过后，在 `references/reference_atlas/retrieval_index.json` 中选择 3–5 张关系、页面角色或视觉原型接近的真实参考页，并查看它们的页面图。写下本页从中学到的“主视觉如何承担内容、证据怎样进入论证、文字为何退到该位置、明暗和材料如何服务题材”。若图谱记录为 `heuristic_candidate`，只把它当作检索线索，不得臆称为设计师意图。
6. **制作视觉资产与主构图表。** 检索完成后，再把关系骨架变成主题化的原创画面。对人物、历史、艺术、思想史等主题，先为每个章节列出可核验的肖像、原作、手稿、地点、器物、地图或时间证据。每张核心内容页都要选定一个主构图锚点：一件视觉证据、一张解释性的关系图，或一个有力量的引文/概念结构。不能只在封面使用图片，正文全部退回通用文字框。相同主图只能作为有意的章节母题重复，且每次必须揭示不同细节或承担不同论证；不能换个裁切就反复使用。
6. **决定材料与版面重量。** 先选择与主题相称的形状语言：古典、历史、艺术题材可借由纸张、石材、版画、档案、书页和克制的框线建立材料感；科技或当代主题才可使用更圆润的界面组件。大色块、大圆、超大图标必须承担与其面积相称的证据或关系，不能只是空白的装饰容器。所有主体沿明确网格聚合，留白围绕主视觉或主关系展开。
7. **为主题建立新视觉方案。** 先写一个可见的主题隐喻，并从中提取可重复但不机械复用的视觉母题（例如人物、原作、手稿、书页、建筑细部、年代题签或批注系统）。让封面、章节、论证、案例、结尾形成节奏变化；不要只把同一套标题、横线、浅底和卡片换文字。
8. **封面先过审。** 封面标题必须是视觉主角，而不是普通文本框。完成后先按 `cover_critique_protocol.md` 自审，未通过不得继续铺开全套页面。
9. **联网研究是创作的一部分。** 如果你具备浏览能力，先检索当前主题的真实、高分辨率、可合法使用的图片与可靠事实；也可查阅优秀演示设计的构图、排版、图像叙事方法。研究结果必须经过本 Skill 的设计人格过滤，不能照搬网页模板或他人完整页面。
10. **直接交付可编辑 PPTX。** 优先使用原生文本、图片、图表和形状；不要把整页渲染成图片。
11. **渲染后自审并提交门禁。** 检查每页是否有明确视觉重心、足够留白、可读字号、统一图像调性、配色深浅和图形节奏。再按 `references/authorship_audit_guide.md` 做缩略图审计：留白应服务一个清楚的主构图，不能让若干卡片和文本像被随手散落在空白中。将 PPTX 交回本项目执行 `audit_pptx.py`；出现 `REJECT` 或 `NEEDS_REWORK` 时按其逐页返工提示重做，不得称为最终版或交付版。

## 美学禁忌

- 不要机械复刻参考页的坐标、文本或素材。
- 不要把每页都做成相同的卡片、导航栏或三栏布局。
- 不要把圆角矩形、细描边和横线当成所有信息关系的默认答案；图形必须承担路径、层级、对比、汇聚或证据标注中的至少一种具体作用。
- 不要只用“白或米白背景 + 深色标题 + 单一棕色强调”完成整套；统一不等于所有页面的明度、饱和度和温度相同。
- 不要把主题图片集中用在封面，再让所有正文页只剩文字、细线和色块。没有图片时，必须有比文字框更具解释力的原生图形结构。
- 不要把一张漂亮的主题图通过不同裁切反复充当整套的视觉证据；每个章节需要自己的证据或清楚的新解释。
- 不要把组件均匀地散在大面积空白中冒充留白；留白要围绕主图、主概念、核心引文或主关系图形成张力。
- 不要把柔软的圆角卡片、胶囊和大图标默认套进所有题材。形状的轮廓、边框、阴影和材质要与主题世界一致；巨大的形状若只装两行字或一个问号，优先删除或重做。
- 不要为了“高级”堆砌渐变、阴影、图标、光效或艺术字。
- 不要用低清、有水印、主题无关的图片。
- 不要用空泛口号、密集长段文字或默认商务模板代替设计判断。

## 交付前的自检问题

1. 这份作品是否能看出稳定的设计人格，而非某个通用模板？
2. 每页是否先传达视觉层级，再传达文字细节？
3. 用户主题是否真正决定了构图和图像选择？
4. 删除文字后，页面中的色块、线条、形状与图像是否仍然能看出本页的关系和重点？若只剩一批相同的空卡片，需要重做。
5. 对人物、历史或思想题材，视觉证据是否贯穿主要章节，而不是只承担封面背景？
6. 同一张主图是否被无解释地反复裁切？大图形的面积是否被同等强度的证据、概念或关系支撑？
7. 如果把参考作品和成品混排，成品是否在审美水准上站得住？
"""


def build_skill_entry_md() -> str:
    """标准 Agent Skills 入口；详细指导放在 AESTHETIC_SKILL.md 以节省上下文。"""
    return """---
name: designer-aesthetics
description: Create an original, high-quality PPT by studying this designer's reference slides and design language. Use when a presentation should feel like the work of this designer rather than a generic template.
---

# Designer Aesthetics

Read [AESTHETIC_SKILL.md](AESTHETIC_SKILL.md) before creating any slides. It contains the design language, creative workflow, online research policy, and delivery requirements.

Before making the deck, inspect the relevant pages in `references/pages/`. First create `references/page_blueprints.json` from `references/visual_grammar_catalog.json`, then run `python scripts/validate_page_blueprints.py references/page_blueprints.json`; do not make slides until it passes. For each approved blueprint, retrieve and inspect 3–5 matching real references through `references/reference_atlas/atlas_guide.md`. For a stronger starting point, read `references/curated_aesthetic_analysis.md` if present; use `references/cover_critique_protocol.md` to review the cover before producing the remaining slides. Before delivery, read `references/authorship_audit_guide.md` and use it on the rendered thumbnail view. Return the deck to this project for `audit_pptx.py`; it is only deliverable after a `PASS` report.

Create original content for the user's topic. Learn the designer's decisions, not the exact words, pictures, coordinates, or a single page layout from the references.
"""


def build_cover_critique_protocol_md() -> str:
    """生成独立的封面美术审查协议，供 Agent 在开始整套制作前执行。"""
    return """# 封面美术审查协议

封面决定观众是否相信整套 PPT 有设计能力。标题不是一段普通文字，而是第一主视觉。

## 先看五件事

1. **体量**：标题是否在第一眼占据足够的视觉重量？标题太小、太细或被信息表抢走注意力时，直接判为不通过。
2. **字形角色**：标题字体是否与主题的文化语境匹配？历史、博物馆、科技、人物、儿童教育不应使用同一种默认字体。正文仍要以可读性为先。
3. **色彩深度**：标题颜色必须与背景建立明确明暗关系。优先选择有重量的主题色或深色，而非浅、灰、脏的中间色；强调色只服务重点。
4. **材质层次**：需要立体感时，用克制的深色投影、浅色高光、细描边或轻微浮雕制造“材质”，而不是粗暴加大阴影或叠加特效。
5. **信息秩序**：标题、主题副句、授课信息、背景图必须有清晰的一级到三级。身份信息应退居下方，不能与标题争夺舞台。

## 渲染后的淘汰问题

- 缩小到手机屏幕时，能否立刻读到主题而不是先看到表格线或背景？
- 把标题遮住后，背景是否仍留有足够安静的空间供标题呼吸？
- 标题是否像一个为本主题定制的视觉物件，而不是默认字体加颜色？
- 标题阴影、高光、描边是否提升了材质感，而没有造成脏边、重影或廉价发光？
- 授课对象、教材、内容等元信息是否对齐、易读、克制？

任意两项回答“否”，重做封面标题与层级后再继续制作正文页。
"""


def build_visual_composition_guide_md() -> str:
    """生成图形组合指南，避免把基础形状误当作视觉设计。"""
    return """# 图形组合与信息图设计指南

图形不是文字的背景板。它的任务是让观众在阅读文字前，先看出时间、关系、冲突、层级、尺度或证据。

## 开始前写下五件事

1. **本页要让人一眼看见的关系**：是演进、对照、因果、归属、选择还是人物与著作的联系？
2. **视觉骨架**：用路径、轴线、括号、网格、同心层、分叉、重叠或注释线中的哪一种组织，而不是先画卡片。
3. **主层与辅层**：哪一项最大、最深或最接近视觉中心？其余项目为什么退后？
4. **证据层**：用肖像、手稿、原作局部、年代、地名、原文摘录或微型图标来证明，而不是只用抽象名词。
5. **材料层**：轮廓、填色、阴影、纹理和字体是否属于同一个题材世界？

## 一个成熟图形至少包含的层次

按页面需要组合这些层次，不要为了复杂而堆叠：

- **骨架层**：决定方向和分组的主线、区域、轴或框架。
- **信息层**：节点、文字、图片、数值或概念。
- **关系层**：连接、箭头、重叠、距离、包裹、层级或对齐，使信息之间的逻辑可见。
- **注释层**：年代、脚注、关键词、引文、来源、局部标记或细小索引，建立可信度和阅读节奏。

单独一个大圆、一个大矩形或几条等长横线通常只有信息层，仍是草图，不是信息图。

## 常见页面的正确起点

### 时间与发展脉络

先设计连续的时间带或路径，再放时代区间、转折节点、人物/著作证据和问题标签。不同阶段可通过色温、材质或图像改变气氛。不要把四个时期做成四张相同卡片再用一根线穿过。

### 概念或论证

先确定前提、张力、转折和结论的位置，再以分叉、汇聚、递进、嵌套或反证结构组织。连线必须有方向或归属意义；若两块内容只是并列，不要假装它们构成流程。

### 对照

先画双方共享的问题、对照轴或交集，再安排差异与证据。双方不应只是不同颜色的相同矩形；要利用方向、尺度、留白或共同中心显示冲突和可比较性。

### 人物、著作与历史场景

让肖像、作品、地点或原文之一成为主视觉，使用边注、引文、时间戳、局部放大或关联线组织解释。图片不是贴在一侧的装饰，文字也不应把人物压缩为两行标签。

### 讨论、总结与行动

把学生的阅读顺序画出来：起点问题、观察/原文、判断、回应或下一步。选项、问题与成果要有路径关系，不能只排成一排卡片。

## 完成后的淘汰检查

- 盖住文字后，是否仍可读出结构和主次？
- 去掉其中任意一个形状，是否会损失关系？若不会，它可能只是装饰或占位符。
- 最大的形状是否装着与其视觉面积相称的证据或关系？
- 同一组图形的边距、轮廓、颜色和文字是否有一致规则，而非若干独立组件？
- 该图形是否比“标题 + 几个圆角矩形”传达了更多信息？若没有，重做骨架。
"""


def build_authorship_audit_guide_md() -> str:
    """生成缩略图审计，校正“排得整齐但不像被设计过”的成品。"""
    return """# 作者感与画面性审计

高级感不等于更多形状或更多特效。它来自清楚的取舍：一页看起来像为这个主题、这段叙事专门搭建的一张画面，而不是通用布局填入了新文字。

## 先分清两种状态

- **版式页**：标题、横线、浅底、等宽卡片、图片和正文各自占一个位置；删掉文字后，几乎无法判断主题，换一套文案仍然成立。
- **画面页**：图像、标题、材质、信息结构和细节共同服务同一个主题动作；删掉文字后，仍能感到它属于人物、时代、场景、冲突或问题。

目标不是让每页复杂，而是让关键页从“版式页”升级为“画面页”。

## 创作前：建立可见的主题世界

为本次主题写一句可见的隐喻，并选择 3--5 个可以贯穿全套的母题。母题必须来自内容，而不是从通用装饰库随手取：

- 人物/思想史可用肖像、原作局部、手稿、书脊、建筑、年代题签、页边批注或引文；
- 历史现场可用档案、地图、器物、场所细节、路线和证词；
- 科技主题可用真实设备、数据痕迹、结构剖面、信号或实验材料。

每个母题应有不同用途：有的承担主视觉，有的成为局部证据、边注、章节转场或阅读线索。不要把一个大背景图当作全部主题世界。

## 每张关键页至少回答三件事

1. **画面主角是谁**：人物、物件、年代、问题、证据或一段关键文字，必须有一个，而不是标题和卡片同时争抢。
2. **元素为什么这样相遇**：图片可以被裁切、放大、标注、局部遮挡或与引文/时间线相连；文字可以成为题签、旁注、引文物件或结构的一部分。不能只是左文右图的互不相干摆放。
3. **什么细节证明它被设计过**：需要恰当的裁切、边注、来源、索引、局部放大、纸张/石材/档案等材料线索，或能说明关系的结构。细节应帮助阅读，而非堆装饰。

## 缩略图审计

在 25% 左右的缩略图视图中检查整套：

- 若大多数页都是同一浅底、页眉横线、酒红标题、金色细线和一两组规则卡片，只是内容换了，说明这是“讲义皮肤”，不是视觉叙事。为每章至少重做一个关键页，使其拥有不同的主构图和材料重量。
- 若图片总被放在右侧并加一条深色题注，说明图片只是附件。改为让一部分图片进入关系结构：用局部、标注、对照、引文、时间戳或裁切参与论证。
- 若深色章节页很有情绪、正文却全部回到安全的米白模板，说明氛围断裂。将章节的色温、材料、标题角色或视觉母题带入关键正文页，而不是复制背景色。
- 若把文字盖住只剩横线、矩形和圆，说明页面没有主题物和关系；补充证据或重建构图，而不是继续增加空色块。

## 不要误判

- 不要求每页都满，也不要求每页都放图片；空白可以很高级，但必须围绕一个有张力的主角或结构。
- 不要为了“有作者感”滥用艺术字、阴影、贴纸或无关纹理。一个明确的主题物件加准确的细节，比十个效果更有力量。
- 不复刻参考页的坐标或素材。学习的是“让材料互相发生关系”的方法。
"""


def build_iteration_feedback_protocol_md() -> str:
    """生成成品评审的通用协议，避免 Agent 把“统一”误做成“单调”。"""
    return """# 成品迭代与反模板协议

每次完成一套 PPT 后都应渲染为图片审阅，并把具体问题写入 `iteration_lessons.md`。下一次创作必须先读这些教训。

## 审阅六个维度

1. **视觉叙事**：图片是否在解释本页，而非只是同一张背景的重复裁切？人物、器物、场景、档案、图表和细节图应随论证推进。
2. **构图节奏**：全套至少应出现封面、章节页、沉浸式图像页、图文论证页、问题或活动页、总结页等不同构图家族。统一来自设计语言，不来自一套版式的复制。
3. **情绪推进**：颜色和明暗要随故事转折而变化。冲突、牺牲、危机、反思、希望等内容不应全部覆盖在同样轻柔的背景气氛中。
4. **标题与证据**：每个章节标题要有相应的字形角色和视觉重量；历史、人物、现场教学等内容优先使用真实且可核验的视觉证据，不默认用泛化的 AI 水墨图替代。
5. **配色与图形语言**：颜色应有明度、饱和度和冷暖的层级，而不是“浅底加一根强调色”的重复。每张信息页的形状必须使关系可见：路径、分组、层级、对比、汇聚、证据标注至少解决其一。只把文字塞进相同圆角框，不算图形设计。
6. **证据密度与主构图**：关键章节不能只靠封面图建立主题。人物、历史、艺术或思想史应让可信的肖像、原作、文本、场景、地图或器物贯穿叙事；若不使用图片，本页须有一张能解释内容的原生关系图。留白应围绕一个主视觉形成张力，不能是零散文字框之间的残余空间。
7. **材料一致性与版面重量**：组件的圆角、边框、阴影和形状要属于同一个主题世界，不能把古典壁画与默认应用卡片生硬拼接。大色块、大圆或大图标必须承载相称的关系或证据；检查页面两侧和上下的视觉重量，避免一块空的巨型组件压过真正内容。
8. **图形组合深度**：图形先有骨架，再有信息、关系和必要的注释层。单独的大圆、大矩形、等长横线或一排同样卡片只是基础形状，不是信息图；若删去形状不影响理解，说明它没有承担设计工作。

## 防止“看起来统一、实际单调”

- 一张主视觉可以作为封面或章节锚点，但不要反复充当大多数内容页的主图。
- 当页面只剩大面积空白、两张浅色卡片和文字时，先问“本页缺少什么视觉证据或论证关系”，而不是再加装饰。
- 同一标题字体可形成识别，但不能替代内容层级、画面明暗和不同页面的构图决策。
- 先做无文字缩略图检查：如果翻页时大多数页都像米白底、深色字、细金线和空心矩形的排列，只是换了文字，说明配色和图形语法尚未进入叙事，必须重做关键内容页。
- 如果只有封面有主题图，随后整章都退化为文字与色块，说明主题人格没有贯穿正文；回到视觉资产表，为关键页面补充可信证据或解释性图形。
- 同一幅主图在全套中反复出现时，逐次说明它新揭示的细节；说不出来就更换为新的视觉证据。若形状只是放大后的空卡片或问号，收缩它或让它承担真正的结构关系。
- 每套完成后，抽看封面、每章开头、中段和结尾；若缩略图视图看起来像同一页复制多次，必须重做其中的关键页。

## 记录格式

每条经验写成：`症状 -> 根因 -> 下次的具体替代做法`。
只记录有明确视觉证据的经验，不把一次偶然偏好写成普遍禁令。
"""
