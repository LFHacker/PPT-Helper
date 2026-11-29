# -*- coding: utf-8 -*-
"""
design_principles.py —— PPT 制作核心原则（内容优先）的单一数据源

定位：
    本模块把「先框架后美化」的制作原则固化为**一处定义、多处消费**的数据：
        1. 模式一 SKILL.md（指导 AI 直接产出 PPTX）；
        2. 模式二 SKILL.md（指导 AI 制作网页版 PPT）；
        3. 生成的 `scripts/validate.py`（PPTX 成品自检）；
        4. 生成的 `scripts/validate_web.py`（网页自检）；
        5. 交付门禁（模式三）的返工提示词。
    因此**禁止**在其它模块里另抄一份原则文本或另定一套阈值——那正是本项目
    之前"同一套规则两处实现、结果互相打架"的老毛病（见 placeholders.py 的教训）。

核心原则（五条，来自实战总结）：
    1. PPT 是"填"出来的：先把内容框架搭好，再套视觉呈现；先把内容当 Word 写，
       再考虑排版/配图/配色。
    2. 用 AI 想框架：AI 生成大纲与素材文案，但**不代替你思考**。
    3. 先把 5 页做出来：开头 / 大纲 / 过渡 / 核心 / 结尾——这 5 页就是骨架。
    4. 排版：一页只说一件事；字少图多；字体与颜色不超过 3 种。
    5. 配图：不用烂大街的商务图，宁可用空镜或留白，也不要"为了有图而放图"。

    一句话：你不是在"做 PPT"，你是在"把想法装进 PPT 里"。
"""

from __future__ import annotations

from typing import Dict, List, Tuple

# ================= 可机检阈值（唯一数据源） =================
# 大纲点数：3–5 点（超过 5 点听众记不住）
OUTLINE_MIN_POINTS: int = 3
OUTLINE_MAX_POINTS: int = 5
# 每块内容的核心点上限
CORE_POINTS_PER_SECTION: int = 3
# 单页正文行数上限（超过就拆页）
MAX_LINES_PER_PAGE: int = 5
# 单段字符数上限（超过没人会看）
MAX_CHARS_PER_PARAGRAPH: int = 30
# 单页字号层级上限与配色数量上限（主色 + 辅助色 + 强调色）
MAX_FONT_LEVELS: int = 3
MAX_COLORS: int = 3
# 字号分级参考区间（PPT 为 pt；网页用同数值的 px）
TITLE_FONT_RANGE: Tuple[int, int] = (36, 44)
BODY_FONT_RANGE: Tuple[int, int] = (20, 28)

# ---- 版式可读性阈值（交付前自检用；来自"复刻实战"踩到的坑） ----
# 背景：把成品渲染出来逐页看时发现两类"预览不显眼、投出去看不清"的问题：
#   ① 文字色与底色太接近（浅灰小字压浅灰条、白字落白底）；
#   ② 同一页两处文字互相压字（封面装饰带里的年份压住页脚信息位）。
# 这两类都可以机检，故固化为阈值，由生成的 validate_web.py 执行。
CONTRAST_MIN_BODY: float = 4.5        # 正文最小对比度（WCAG AA）
CONTRAST_MIN_LARGE: float = 3.0       # 大字号最小对比度（WCAG AA Large）
LARGE_TEXT_MIN_PX: int = 32           # 判定为"大字号"的 px 门限
TEXT_OVERLAP_MAX_RATIO: float = 0.35  # 同页两处文字允许的最大重叠比例（占较小者面积）

# 骨架页顺序（开头 / 大纲 / 过渡 / 核心 / 结尾）
SKELETON_PAGES: Tuple[Tuple[str, str, str], ...] = (
    ("开头页", "标题 + 讲者 + 日期，一句话说清“讲什么”",
     "极简即可：`XXX 汇报/分享 —— XXX`"),
    ("大纲页", "今天要讲几件事，列出要点",
     f"只列 {OUTLINE_MIN_POINTS}–{OUTLINE_MAX_POINTS} 点，超过 {OUTLINE_MAX_POINTS} 点听众记不住"),
    ("过渡页", "每讲完一块内容就过渡一次：“接下来我们看第二部分：核心数据”",
     "只放标题，提醒听众“换频道了”"),
    ("核心页", "每块内容只讲核心点，结论放最显眼处、数据在旁支撑",
     f"每块只讲 {CORE_POINTS_PER_SECTION} 个核心点；一页超过 {MAX_LINES_PER_PAGE} 行就拆页"),
    ("结尾页", "总结 + 致谢 + 互动引导",
     "收束全局，并给听众一个可以参与的动作"),
)


def build_content_first_md(subject: str = "pptx") -> List[str]:
    """
    生成「内容优先：先框架，后美化」章节（SKILL.md 用）。

    说明：
        该章节必须放在 SKILL.md 靠前位置（早于风格 DNA 与版式细节），
        因为**顺序本身就是方法**：先定内容结构，再套视觉呈现。

    参数：
        subject (str): 产出形态。`"pptx"` 表示直接产出 pptx（模式一），
            `"web"` 表示先做网页再转 PPT（模式二）。仅影响措辞。

    返回值：
        List[str]: Markdown 行列表（可直接 extend 进 SKILL.md 行缓冲）。
    """
    page_word = "页" if subject == "pptx" else "个页面（.slide）"
    build_word = ("用 python-pptx 从零构建" if subject == "pptx"
                  else "用 HTML/CSS 制作网页")
    lines: List[str] = [
        "## 内容优先：先框架，后美化（决定成品质量的工作顺序）",
        "做 PPT 的正确顺序不是“先想怎么做好看”，而是**先把内容框架搭好，"
        "再套用合适的视觉呈现方式**。本 Skill 的风格复刻能力只有在这个顺序下"
        "才能发挥作用——否则你会得到一份“很好看但没内容”的稿子。",
        "",
        "### 第 0 步：把 PPT 当 Word 用",
        f"- 动手前先一页页写出标题与核心内容（可以只写文字，先不管排版、配图、配色），"
        f"再回头{build_word}。",
        "- **不要在每一页都“创造”**：先把你能想到的内容全部堆上去 → 删减优化 → "
        "最后才开始美化。",
        "- 接受一个事实：**不是所有页面都要做得很漂亮**。关键页（开头 / 过渡 / 核心）"
        "用心设计，常规页保持整洁即可。",
        "- 你可以先让 AI（或自己）产出大纲、金句、过渡语、配图关键词，但"
        "**AI 是辅助工具，不是替代你思考的终点**。",
        "",
        "### 第 1 步：先定大纲（3–5 点）",
        f"- 说清主题、受众、时长，再定大纲；大纲**最多 {OUTLINE_MAX_POINTS} 点**"
        f"（建议 {OUTLINE_MIN_POINTS}–{OUTLINE_MAX_POINTS} 点），超过就得归类合并。",
        "- 不要先挑模板：**先有内容框架，再套视觉**；版式从 "
        "`references/layout_spec.json` 的版式池里按 `page_type` / `scenario` 挑。",
        "",
        f"### 第 2 步：先把这 5 个骨架{page_word}做出来",
        "PPT 的长度不重要，重要的是这 5 类页面。它们做完，整份演示就有了骨架，"
        "其余页面都是它们的变化与补充。",
        "",
        "| 骨架页 | 内容要点 | 规则 |",
        "| --- | --- | --- |",
    ]
    for name, content, rule in SKELETON_PAGES:
        lines.append(f"| {name} | {content} | {rule} |")
    lines += [
        "",
        "### 第 3 步：填内容（每块 3 个核心点）",
        f"- 每块内容只讲 {CORE_POINTS_PER_SECTION} 个核心点，一页只承载一个核心观点；"
        "多余的内容拆到下一页——听众在一页上只能记住一件事。",
        f"- 硬性密度：**一页正文不超过 {MAX_LINES_PER_PAGE} 行**、"
        f"**单段不超过 {MAX_CHARS_PER_PARAGRAPH} 字**；超了就拆页或精简。",
        "- 骨架自带的占位符（【标题】/【副标题】/【正文】）只标示“该位置填什么角色”，"
        "必须全部替换为你的内容，不得保留、不得照搬源模板文字。",
        "",
        "### 排版原则（硬规则）",
        "1. **一页只说一件事**：一页只讲一个核心观点，多余的拆到下一页。",
        "2. **字少图多**：能用图不用表，能用表不用字；"
        f"一段超过 {MAX_CHARS_PER_PARAGRAPH} 字的文字没人会看——结论放最显眼的位置，"
        "数据放在旁边做支撑。",
        f"3. **字体与颜色不超过 {MAX_FONT_LEVELS} 种**："
        f"字号分级参考 标题 {TITLE_FONT_RANGE[0]}–{TITLE_FONT_RANGE[1]}、"
        f"正文 {BODY_FONT_RANGE[0]}–{BODY_FONT_RANGE[1]}"
        "（PPT 为 pt，网页用同数值的 px）；颜色用 主色 + 辅助色 + 强调色 三种就够。"
        "**若源模板 DNA 已给出明确的字号梯度与色板，则以模板为准**，"
        "但层级数量与对比关系保持不变。",
        f"4. **密度上限**：一页正文 ≤{MAX_LINES_PER_PAGE} 行、单段 ≤"
        f"{MAX_CHARS_PER_PARAGRAPH} 字；字号层级 ≤{MAX_FONT_LEVELS} 级、"
        f"配色 ≤{MAX_COLORS} 种。",
        "",
        "### 配图原则",
        "- 不要用烂大街的商务握手图、套路图库图。",
        "- 宁愿用一张空镜，也不要“为了有图而放图”。",
        "- **没有合适的图就留白**——留白是设计的一部分，不是缺陷。",
        "- 只有在能强化当前页那**一个**核心观点时才配图；配图服务于观点，不服务于装饰。",
        "- **素材来源只有两条合法路径**：① 本地素材（`assets/`，含你自己生成的图片，"
        "如用 Pillow 绘制的信息图／示意图／时间轴／数据对比图，零版权风险且配色可控）；"
        "② 用户提供的图片。**禁止**外链网络图片、禁止盗用带水印或品牌版权素材；"
        "若两条路径都拿不到图，就用色块、数字、图形自绘，或直接留白。",
        "",
    ]
    return lines


def build_self_check_md(subject: str = "pptx") -> List[str]:
    """
    生成「交付前内容自检清单」章节（SKILL.md 用）。

    说明：
        与 `build_content_first_md` 配套：前者讲怎么做，这里讲交付前逐条核对。
        清单中的数值项与 `scripts/validate.py` / `validate_web.py` 的机检阈值
        完全一致（同源于本模块常量），因此"自检清单"与"机检结果"不会打架。

    参数：
        subject (str): 产出形态（`"pptx"` / `"web"`），仅影响措辞。

    返回值：
        List[str]: Markdown 行列表。
    """
    validator = ("validate.py" if subject == "pptx" else "validate_web.py")
    return [
        "## 交付前自检（内容优先，逐条核对）",
        "先核对内容，再看样式——内容不合规时，样式再准也是返工。",
        "",
        "- [ ] 这份演示的**一句话主题**是什么？每个骨架页是否都在服务它？",
        f"- [ ] 大纲页 {OUTLINE_MIN_POINTS}–{OUTLINE_MAX_POINTS} 点，"
        f"每块内容 {CORE_POINTS_PER_SECTION} 个核心点？",
        f"- [ ] 每页只有一个核心观点？没有把两件事塞在同一页？",
        f"- [ ] 每页正文 ≤{MAX_LINES_PER_PAGE} 行、单段 ≤{MAX_CHARS_PER_PARAGRAPH} 字？",
        f"- [ ] 字号层级 ≤{MAX_FONT_LEVELS} 级、配色 ≤{MAX_COLORS} 种"
        "（主色 + 辅助色 + 强调色）？",
        "- [ ] 5 类骨架页（开头 / 大纲 / 过渡 / 核心 / 结尾）齐全？",
        "- [ ] 没有为了凑页数灌水、没有为了配图而配图（该留白就留白）？",
        "- [ ] 所有占位符都已替换，且**没有照搬源模板文字**？",
        "- [ ] **文字看得清**：每处文字与它身后的底色对比度够"
        f"（正文 ≥{CONTRAST_MIN_BODY}，≥{LARGE_TEXT_MIN_PX}px 的大字 ≥{CONTRAST_MIN_LARGE}）？"
        "浅灰字压浅灰底、白字落白底都属于不合格（预览时不显眼，投影后读不出来）。",
        "- [ ] **文字不压字**：同一页里没有两处文字框互相重叠"
        f"（重叠面积不得超过较小者的 {int(TEXT_OVERLAP_MAX_RATIO * 100)}%）？"
        "装饰带/色块里的装饰图形内**不要放文字**，它会和页内文字撞在一起。",
        "- [ ] **没有空槽位**：没有任何一个槽位是「留着没填」的？"
        "（复刻骨架时若某槽位是重复/错位的冗余槽位，请直接删除该元素，不要留一个空盒子）",
        f"- [ ] `python {validator}` 已运行且无 error 级问题"
        f"（其中的内容密度/字号层级/配色数量/对比度/压字/空槽位的告警也要逐条确认）。",
        "",
    ]


def readability_thresholds() -> Dict[str, float]:
    """
    返回"版式可读性"阈值字典（供生成的 validate_web.py 内嵌）。

    说明：
        与 `threshold_summary()` 分开返回，是因为这两组阈值的消费者不同：
        内容密度阈值同时进 PPTX 自检与网页自检，可读性阈值只作用于网页
        （PPTX 侧由 python-pptx 自检，几何与颜色模型不同，暂不覆盖）。

    返回值：
        Dict[str, float]: 键为常量名，值为阈值。
    """
    return {
        "CONTRAST_MIN_BODY": CONTRAST_MIN_BODY,
        "CONTRAST_MIN_LARGE": CONTRAST_MIN_LARGE,
        "LARGE_TEXT_MIN_PX": LARGE_TEXT_MIN_PX,
        "TEXT_OVERLAP_MAX_RATIO": TEXT_OVERLAP_MAX_RATIO,
    }


def threshold_summary() -> Dict[str, int]:
    """
    返回机检阈值字典（供生成校验脚本时内嵌，保证与 SKILL.md 文案同源）。

    返回值：
        Dict[str, int]: 键为阈值名，值为整数阈值。
    """
    return {
        "OUTLINE_MIN_POINTS": OUTLINE_MIN_POINTS,
        "OUTLINE_MAX_POINTS": OUTLINE_MAX_POINTS,
        "CORE_POINTS_PER_SECTION": CORE_POINTS_PER_SECTION,
        "MAX_LINES_PER_PAGE": MAX_LINES_PER_PAGE,
        "MAX_CHARS_PER_PARAGRAPH": MAX_CHARS_PER_PARAGRAPH,
        "MAX_FONT_LEVELS": MAX_FONT_LEVELS,
        "MAX_COLORS": MAX_COLORS,
    }
