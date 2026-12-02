# -*- coding: utf-8 -*-
"""
whitelist.py —— dom-to-pptx 兼容白名单（转换约束的唯一数据源）

功能：
    集中定义网页转 PPT 允许 / 禁止的 CSS 与 HTML 特性清单：
        - 允许的动画 class（入场/出场/触发/文字构建/方向修饰）；
        - 允许的页面切换 class（slide-transition-* 前缀族）；
        - 禁止的 CSS 属性（transform 位移/缩放、非 px 单位、混合模式等）；
        - 禁止的 HTML 标签（video/audio/iframe 等，走占位方案）；
        - 禁止的外部网络资源（外网图片/字体/脚本）。
    该清单同时被三处消费：
        1. web_converter.validator：浏览器内扫描网页，生成问题报告；
        2. skill_generator：写入 SKILL.md，约束 AI 制作网页；
        3. skill_generator：生成 AI 自检脚本（scripts/validate_web.py）。

说明：
    本模块只提供数据与文案组装，不承载任何流程逻辑。
"""

from __future__ import annotations

from typing import List, Tuple

# ================= 允许的动画 class（dom-to-pptx 官方白名单） =================

# 入场动画（10 种）
ANIMATION_ENTRANCE: Tuple[str, ...] = (
    "fade-in",           # 淡入
    "appear",            # 瞬间出现
    "zoom-in",           # 缩放进入
    "fly-in",            # 飞入（配合 to-up/to-down/to-left/to-right）
    "wipe-in",           # 擦除进入
    "split-in",          # 劈裂展开
    "wheel",             # 轮辐展开
    "bounce-in",         # 弹跳进入
    "checkerboard-in",   # 棋盘格进入
    "random-bars-in",    # 随机条进入
)

# 出场动画（10 种）
ANIMATION_EXIT: Tuple[str, ...] = (
    "fade-out",          # 淡出
    "disappear",         # 瞬间消失
    "zoom-out",          # 缩放退出
    "fly-out",           # 飞出
    "wipe-out",          # 擦除退出
    "split-out",         # 劈裂闭合
    "wheel-out",         # 轮辐收缩
    "bounce-out",        # 弹跳退出
    "checkerboard-out",  # 棋盘格退出
    "random-bars-out",   # 随机条退出
)

# 触发与顺序控制 class
ANIMATION_TRIGGERS: Tuple[str, ...] = (
    "animate-trigger-on-click",  # 单击时（默认）
    "animate-trigger-with",      # 与上一动画同时
    "animate-trigger-after",     # 上一动画之后
    "with-previous",             # 与上一动画同时（兼容别名）
    "after-previous",            # 上一动画之后（兼容别名）
)

# 文字构建 class
ANIMATION_TEXT_BUILDS: Tuple[str, ...] = (
    "letter",                # 逐字构建
    "animate-build-letter",  # 逐字构建（兼容别名）
    "paragraph",             # 逐段构建
    "animate-build-paragraph",  # 逐段构建（兼容别名）
)

# 动画方向 / 朝向修饰 class（附加在动画 class 之后）
ANIMATION_MODIFIERS: Tuple[str, ...] = (
    "to-up",       # 向上（fly/wipe）
    "to-down",     # 向下（fly/wipe）
    "to-left",     # 向左（fly/wipe）
    "to-right",    # 向右（fly/wipe）
    "vertical",    # 垂直（split/random-bars）
    "horizontal",  # 水平（split/random-bars）
)

# 允许的 class 前缀（动态参数类，如 animate-duration-[900]、slide-transition-fade）
ANIMATION_PREFIXES: Tuple[str, ...] = (
    "animate-",          # animate-duration-[MS] / animate-delay-[MS] / animate-trigger-*
    "slide-transition-", # 页面切换效果
    "transition-",       # 切换方向/时长/图案修饰（transition-dir-* / transition-duration-* 等）
)

# 全部允许的动画 class 集合（精确匹配用）
ALLOWED_ANIMATION_CLASSES: Tuple[str, ...] = (
    ANIMATION_ENTRANCE + ANIMATION_EXIT + ANIMATION_TRIGGERS
    + ANIMATION_TEXT_BUILDS + ANIMATION_MODIFIERS
)

# 非动画的结构 class（白名单之外的"豁免名单"）。
# 说明：
#   `slide` 是页面容器约定，`slide-stage` 是**本程序自带网页模板**
#   （references/html_template.html / safe_template）里的页面外壳 class。
#   两者的名字里都含 "slide"，会被"疑似动画 class"的启发式规则命中：
#   旧实现在浏览器扫描脚本与生成的 validate_web.py 里各自硬编码了
#   `cls === 'slide'`，导致用户按官方模板写出的网页必定收到一条
#   「疑似非白名单动画 class：slide-stage」的假告警。此处统一为唯一数据源，
#   两处扫描都从这里取值，避免"模板自带的 class 被判为违规"。
NON_ANIMATION_CLASSES: Tuple[str, ...] = (
    "slide",         # 页面容器
    "slide-stage",   # 页面外壳（浏览器预览用的纵向排列容器）
)

# 提示级：疑似动画的 class 关键词（命中且不在白名单/豁免名单内则告警）
ANIMATION_LIKE_KEYWORDS: str = (
    r"animate|fade|fly|zoom|bounce|appear|disappear|wipe|split|wheel"
    r"|checker|random|letter|paragraph|slide|transition"
)

# ================= 禁止的 CSS 特性（在 style 内联串中探测） =================

# 完整禁止（error 级）：会静默丢失或被忽略
FORBIDDEN_CSS_ERROR: Tuple[str, ...] = (
    "conic-gradient",   # 锥形渐变不支持
    "backdrop-filter",  # 背景模糊不支持
    "mix-blend-mode",   # 混合模式不支持
    "translateX",       # transform 位移不支持（用 left/top）
    "translateY",       # transform 位移不支持
    "translate(",       # transform 位移不支持
    "scale(",           # transform 缩放不支持（直接设宽高）
    "skew",             # transform 斜切不支持
)

# 部分支持（warn 级）：可能被忽略或效果有损
FORBIDDEN_CSS_WARN: Tuple[str, ...] = (
    "text-shadow",   # 文本阴影常被丢弃
    "radial-gradient",  # 径向渐变仅简单场景可用
)

# 单位禁止（error 级）：rem/em/vw/vh 等非常规单位会随视口漂移
FORBIDDEN_UNIT_PATTERN: str = r"\b\d+(\.\d+)?(rem|em|vw|vh|vmin|vmax)\b"

# ================= 禁止的 HTML 标签（error 级） =================

# 视频/音频/内嵌一律不允许：dom-to-pptx 无法捕获，走「色块占位 + 后期放置」
FORBIDDEN_HTML_TAGS: Tuple[str, ...] = (
    "video",
    "audio",
    "iframe",
    "object",
    "embed",
)

# ================= 外部网络资源规则 =================

# 图片 / 样式表 / 脚本 / 字体 的外链正则（匹配即禁止）。
# 说明：
#   - 唯一的"外链判定"数据源：浏览器扫描脚本（validator）、生成的 Skill 自检
#     脚本（scripts.validate_web）都从这里取值，禁止各处自行硬编码；
#   - 同时覆盖协议相对地址 `//host/path`：这类写法同样是外链，且转换后
#     在离线环境必然加载失败（旧实现只匹配 http(s)://，会漏掉它）。
EXTERNAL_URL_PATTERN: str = r"^(?:https?:)?//"

# ================= 系统通用字体（用于交付时的字体轻提示） =================

# 常见系统字体：视为"大概率对方电脑也装有"，不额外提示
COMMON_FONTS: Tuple[str, ...] = (
    "微软雅黑", "microsoft yahei",
    "宋体", "simsun", "nsimsun",
    "黑体", "simhei",
    "楷体", "kaiti",
    "arial", "helvetica", "verdana", "tahoma",
    "times new roman", "georgia", "serif",
    "calibri", "segoe ui", "candara", "cambria",
    "consolas", "courier new",
    "pingfang sc", "hiragino sans gb", "heiti sc", "songti sc", "microsoft jhenghei",
    "sans-serif", "system-ui", "menlo", "monospace",
)

# 默认幻灯片尺寸（AI 网页制作约定的固定画布）
SLIDE_WIDTH: int = 1920
SLIDE_HEIGHT: int = 1080


def build_allowed_class_js() -> str:
    """
    生成供浏览器扫描脚本注入的「允许 class 数组」JS 源码。

    说明：
        将 Python 侧的白名单常量序列化为 JS 数组字符串，供
        validator 的扫描脚本精确判断元素 class 是否越界。

    返回值：
        str: 形如 ["fade-in","appear",...] 的 JS 数组字面量。
    """
    return "[" + ",".join(f'"{c}"' for c in ALLOWED_ANIMATION_CLASSES) + "]"


def build_prefix_js() -> str:
    """
    生成供浏览器扫描脚本注入的「允许 class 前缀数组」JS 源码。

    返回值：
        str: 形如 ["animate-","slide-transition-",...] 的 JS 数组字面量。
    """
    return "[" + ",".join(f'"{p}"' for p in ANIMATION_PREFIXES) + "]"


def build_animation_table_md() -> str:
    """
    生成 SKILL.md 使用的「动画白名单」Markdown 表格文本。

    返回值：
        str: 含表头与数据行的 Markdown 表格（入场/出场/触发/文字构建）。
    """
    lines: List[str] = [
        "| 类别 | 允许的 class（追加到元素上） |",
        "| --- | --- |",
        f"| 入场动画（10 种） | {_join_code(ANIMATION_ENTRANCE)} |",
        f"| 出场动画（10 种） | {_join_code(ANIMATION_EXIT)} |",
        f"| 触发与顺序 | {_join_code(ANIMATION_TRIGGERS)}（未标注时默认单击触发） |",
        f"| 文字构建 | {_join_code(ANIMATION_TEXT_BUILDS)}（`letter` 逐字 / `paragraph` 逐段） |",
        f"| 时长/延迟 | `animate-duration-[毫秒]`（默认 700）/ `animate-delay-[毫秒]`（默认 0） |",
        f"| 方向修饰 | {_join_code(ANIMATION_MODIFIERS)}（与入场/出场动画组合使用） |",
        "",
    ]
    return "\n".join(lines)


def build_transition_table_md() -> str:
    """
    生成 SKILL.md 使用的「页面切换白名单」Markdown 表格文本。

    说明：
        dom-to-pptx 官方支持 70+ 种切换，全部以 `slide-transition-` 前缀，
        故 SKILL 只列出常用子集，并说明其余以该前缀命名的 class 亦可使用。

    返回值:
        str: 含表头与数据行的 Markdown 表格。
    """
    common: Tuple[str, ...] = (
        "slide-transition-fade", "slide-transition-cut", "slide-transition-push",
        "slide-transition-wipe", "slide-transition-pull", "slide-transition-split",
        "slide-transition-dissolve", "slide-transition-circle",
        "slide-transition-doors", "slide-transition-gallery",
    )
    lines: List[str] = [
        "| 页面切换（作用于 `.slide`） | 说明 |",
        "| --- | --- |",
        f"| {_join_code(common)} | 常用切换（方向/时长修饰见下表） |",
        "| `slide-transition-*` 前缀 | 官方其余 60+ 种切换（如 wind/curtains/prism/flip 等）均可使用 |",
        "| 时长 | `transition-duration-fast`（约 1s）/ `transition-duration-normal`（约 1.5s）/ `transition-duration-slow`（约 2s）/ `transition-dur-[毫秒]` 自定义 |",
        "| 方向/朝向 | `transition-dir-u/d/l/r` 等，视具体切换类型而定 |",
        "",
    ]
    return "\n".join(lines)


def build_forbidden_table_md() -> str:
    """
    生成 SKILL.md 使用的「禁止项清单」Markdown 表格文本。

    返回值：
        str: 含表头与数据行的 Markdown 表格（禁止 CSS/标签/资源）。
    """
    lines: List[str] = [
        "| 禁止项 | 原因 / 替代方案 |",
        "| --- | --- |",
        "| `transform: translate/scale/skew` | 转换器忽略位移/缩放，请用 `left/top` 与直接宽高定位 |",
        "| `rem/em/vw/vh` 等单位 | 随视口漂移，页面内容一律使用 `px` |",
        "| `conic-gradient` | 不支持，改用 `linear-gradient` 或叠层色块 |",
        "| `backdrop-filter` / `mix-blend-mode` / `text-shadow` | 不支持或常被丢弃 |",
        "| `@keyframes` 自定义动画 | 只认白名单动画 class，禁止自定义关键帧 |",
        "| `<video>` / `<audio>` / `<iframe>` 等 | 转换器无法捕获；用色块占位并标注【此处放置视频/音频】 |",
        "| 外网图片 URL（http/https） | 只允许 `assets/` 本地素材或 `data:` base64 |",
        "| 网络字体（Google Fonts / @font-face 外链） | 只允许系统通用字体（微软雅黑/宋体/黑体/Arial 等） |",
        "| 非白名单动画 class | 动画只能使用白名单 class，禁止自造 |",
        "",
    ]
    return "\n".join(lines)


def _join_code(items: Tuple[str, ...]) -> str:
    """
    将 class 元组拼接为 Markdown 行内代码串。

    参数：
        items (Tuple[str, ...]): class 名称元组。

    返回值：
        str: 以「`、`」分隔的行内代码文本。
    """
    return "、".join(f"`{c}`" for c in items)
