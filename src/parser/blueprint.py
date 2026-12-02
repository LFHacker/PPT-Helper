# -*- coding: utf-8 -*-
"""
blueprint.py —— 模板蓝图（Template Blueprint）数据模型

功能：
    本模块定义整个 PPT 分析流程的核心数据模型。所有解析结果最终都会
    坍缩为 Blueprint 结构（由一系列 dataclass 组成），并可序列化为
    标准 JSON 输出。本模块只负责“数据定义 + 序列化”，不包含任何解析逻辑。

说明：
    该蓝图是模式一（Skill 生成）与模式二（直接生成）的唯一数据源，
    相当于 PPT 的“数字孪生体”。后续 filler / skill_generator 均依赖它。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional


def clean_none(value: Any) -> Any:
    """
    递归清理数据中值为 None 的字段以及空容器（{} / []）。

    参数：
        value (Any): 待清理的任意嵌套数据结构（dict / list / 标量）。

    返回值：
        Any: 清理后的结构。空字典、空列表会被移除，None 值对应的键会被删除。
    """
    if isinstance(value, dict):
        cleaned: Dict[str, Any] = {}
        for key, item in value.items():
            sub = clean_none(item)
            # 删除 None 值以及被清空后的空容器
            if sub is not None and sub != {} and sub != []:
                cleaned[key] = sub
        return cleaned
    if isinstance(value, list):
        cleaned_list: List[Any] = []
        for item in value:
            sub = clean_none(item)
            # 删除空元素
            if sub is not None and sub != {} and sub != []:
                cleaned_list.append(sub)
        return cleaned_list
    return value


@dataclass
class FontStyle:
    """
    文本字体样式（Paragraph 段落粒度）。

    功能：描述一段文本的字体属性，是复刻 PPT “气质” 的关键数据。
    """
    name: Optional[str] = None          # 字体名称，如“思源黑体”“微软雅黑”
    size: Optional[float] = None        # 字号（单位：Pt，如 18.0）
    color: Optional[str] = None         # 字体颜色（十六进制，如 #1A2B3C）
    bold: bool = False                  # 是否加粗
    italic: bool = False                # 是否倾斜
    underline: bool = False             # 是否下划线
    strikethrough: bool = False         # 是否删除线
    spacing: Optional[float] = None     # 字间距（单位：Pt）
    bullet: bool = False                # 是否带项目符号（由 parser 解析写入）
    lvl: Optional[int] = None           # 列表缩进层级 lvl（由 parser 解析写入）


@dataclass
class FillStyle:
    """
    形状填充样式（Visual DNA 的一部分）。

    功能：描述形状的填充类型与颜色信息，用于完整复刻形状外观。
    """
    type: str = "none"                                  # 填充类型：solid / gradient / picture / none
    colors: List[str] = field(default_factory=list)     # 填充色列表（渐变时保存多个色标）
    angle: Optional[float] = None                       # 渐变方向角度（单位：度）


@dataclass
class LineStyle:
    """
    线条（边框）样式。

    功能：描述形状边框的颜色与粗细，用于复刻装饰线等元素。
    """
    color: Optional[str] = None     # 边框颜色（十六进制）
    width: Optional[float] = None   # 边框粗细（单位：Pt）


@dataclass
class StyleRecord:
    """
    元素完整样式记录。

    功能：聚合文本字体、填充、线条、对齐方式与阴影等维度，
    对应解析目标清单中的“② 文本样式与字体 + ③ 形状填充与线条”。
    """
    font: Optional[FontStyle] = None                        # 文本字体样式
    fill: FillStyle = field(default_factory=FillStyle)      # 填充样式
    line: Optional[LineStyle] = None                        # 线条样式
    alignment: Optional[str] = None                         # 对齐方式：left / center / right / justify
    shadow: bool = False                                    # 是否有阴影


@dataclass
class GeomRecord:
    """
    元素几何信息。

    功能：描述元素在画布上的位置与尺寸（统一转换为像素单位，96 DPI）。
    """
    x: Optional[float] = None       # 左上角 X 坐标（px）
    y: Optional[float] = None       # 左上角 Y 坐标（px）
    width: Optional[float] = None   # 宽度（px）
    height: Optional[float] = None  # 高度（px）


@dataclass
class ConstraintInfo:
    """
    文字容量约束（核心防溢出机制）。

    功能：根据文本框尺寸与字号预估最大字符数与最大行数，
    填充引擎必须遵守该约束，否则强制截断或缩容。
    """
    max_chars: Optional[int] = None     # 预估最大字符数
    max_lines: Optional[int] = None     # 预估最大行数


@dataclass
class ElementRecord:
    """
    幻灯片中的单个元素（形状）记录。

    功能：对应解析目标清单 2.3 节，聚合元素的元数据、几何、
    样式与容量约束等七维数据。
    """
    id: str                                             # 元素唯一 ID（如 shape_201，用于关联动画）
    name: Optional[str] = None                          # 元素名称
    type: str = "shape"                                 # 元素类型：placeholder/picture/table/chart/group/shape...
    auto_shape_type: Optional[str] = None               # 自选图形类型（如 RECTANGLE/DIAMOND/OVAL），用于骨架确定性重建
    rotation: Optional[float] = None                    # 旋转角度（度），用于骨架确定性重建
    is_editable: bool = True                            # 是否可编辑（AI 能否修改内容）
    geom: Optional[GeomRecord] = None                   # 几何信息
    style: Optional[StyleRecord] = None                 # 完整样式
    constraints: Optional[ConstraintInfo] = None        # 文字容量约束
    default_text: Optional[str] = None                  # 默认文本内容
    image_ref: Optional[str] = None                     # 关联的图片资源键（指向 global_assets）
    media_ref: Optional[str] = None                     # 关联的媒体（视频/音频）资源键（指向 global_assets）
    media_kind: Optional[str] = None                    # 媒体类型：video / audio / image / icon
    inherited: bool = False                             # 是否继承自母版/版式（母版元素为 True）
    table: Optional[Dict[str, Any]] = None              # 表格结构（rows/cols/cells），仅表格类型


@dataclass
class AnimationRecord:
    """
    元素动画记录。

    功能：对应解析目标清单 2.6 节，描述与 shape_id 绑定的动画。
    """
    target_id: Optional[str] = None     # 动画目标元素 ID（如 shape_201）
    effect: str = "custom"              # 动画效果英文：fly_in / fade / zoom / wipe / custom...
    effect_cn: Optional[str] = None     # 动画效果中文名（WPS 对应名称，如 擦除/飞入），未收录为 None
    trigger: Optional[str] = None       # 触发方式英文：on_click / with_previous / after_previous
    trigger_cn: Optional[str] = None    # 触发方式中文名（WPS 对应名称，如 单击时/与上一动画同时）
    duration_ms: Optional[int] = None   # 动画持续时间（毫秒）
    delay_ms: Optional[int] = None      # 延迟启动时间（毫秒）
    direction: Optional[str] = None     # 飞入/擦除方向：from_left / from_top / up / down...
    from_value: Optional[str] = None    # 起始关键帧值（如 "1+#ppt_w/2"，无预设动画用）
    to_value: Optional[str] = None      # 结束关键帧值（如 "#ppt_x"）
    keyframe_count: Optional[int] = None  # 关键帧数量
    motion_path: Optional[str] = None   # 动作路径数据（animMotion 的 path 属性）
    preset_class: Optional[str] = None  # 预设类别（PowerPoint 原生：entr/exit/emph）
    preset_id: Optional[int] = None     # 预设编号（PowerPoint 原生，与效果名映射）
    order: Optional[int] = None         # 动画在页内的播放顺序（从 1 开始）


@dataclass
class TransitionRecord:
    """
    页面切换效果记录。

    功能：对应解析目标清单 2.5 节，描述幻灯片的切换效果。
    """
    has: bool = False                               # 是否有切换效果
    type: Optional[str] = None                      # 切换类型：fade / push / wipe / split...
    direction: Optional[str] = None                 # 切换方向（如 l / r / u / d）
    duration_ms: Optional[int] = None               # 切换时长（毫秒）
    advance_after_ms: Optional[int] = None          # 自动翻页时间（毫秒）
    advance_on_click: Optional[bool] = None         # 是否点击翻页


@dataclass
class SlideRecord:
    """
    单页幻灯片记录。

    功能：聚合单页幻灯片的布局类型、背景、切换效果、元素与动画。
    """
    slide_id: int = 0                               # 幻灯片序号（从 0 开始）
    layout_type: str = "content_slide"              # 页面布局类型：title_slide / content_slide / ...
    background: Optional[Dict[str, Any]] = None     # 背景信息（type/colors/angle）
    transition: Optional[TransitionRecord] = None   # 切换效果
    elements: List[ElementRecord] = field(default_factory=list)    # 页面元素列表
    animations: List[AnimationRecord] = field(default_factory=list)  # 页面动画列表


@dataclass
class GlobalMeta:
    """
    全局画布属性。

    功能：对应解析目标清单 2.1 节，保存页面尺寸与默认主题色板。
    """
    template_name: Optional[str] = None             # 模板名称（默认取文件名）
    slide_width: Optional[float] = None             # 页面宽度（px）
    slide_height: Optional[float] = None            # 页面高度（px）
    theme_colors: List[str] = field(default_factory=list)   # 默认主题色板（12 色）


@dataclass
class MasterRecord:
    """
    母版与版式记录。

    功能：对应解析目标清单 2.2 节，记录母版中固定的 Logo、页码、
    页脚等元素，并标记为 is_editable=False（AI 不可修改）。
    """
    locked_elements: List[ElementRecord] = field(default_factory=list)  # 母版锁定元素列表


@dataclass
class Blueprint:
    """
    模板蓝图（Template Blueprint）顶层数据模型。

    功能：汇聚 meta / global_assets / master / slides 四大部分，
    是两种模式共用的唯一数据源。支持序列化为标准 JSON。
    """
    meta: Optional[GlobalMeta] = None                           # 全局画布属性
    global_assets: Dict[str, str] = field(default_factory=dict)  # 媒体资源（Base64），键为资源名
    master: Optional[MasterRecord] = None                       # 母版锁定元素
    slides: List[SlideRecord] = field(default_factory=list)     # 幻灯片列表

    def to_dict(self) -> Dict[str, Any]:
        """
        将蓝图转换为干净的 dict（已剔除 None 与空容器）。

        返回值：
            Dict[str, Any]: 可直接 json.dumps 的字典结构。
        """
        return clean_none(asdict(self))

    def to_json(self, indent: int = 2) -> str:
        """
        将蓝图序列化为格式化 JSON 字符串。

        参数：
            indent (int): JSON 缩进空格数，默认 2。

        返回值：
            str: JSON 字符串。
        """
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    @classmethod
    def from_json(cls, json_str: str) -> "Blueprint":
        """
        从 JSON 字符串反序列化为 Blueprint（供后续模块读取蓝图使用）。

        参数：
            json_str (str): 蓝图 JSON 字符串。

        返回值：
            Blueprint: 还原后的蓝图对象。
        """
        data = json.loads(json_str)
        return cls.from_dict(data)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Blueprint":
        """
        从 dict 反序列化为 Blueprint。

        参数：
            data (Dict[str, Any]): 蓝图字典。

        返回值：
            Blueprint: 还原后的蓝图对象。
        """
        def build_element(raw: Dict[str, Any]) -> ElementRecord:
            """恢复元素的嵌套 dataclass，保证 JSON round-trip 后可继续分析。"""
            item = dict(raw)
            geom = item.get("geom")
            style = item.get("style")
            constraints = item.get("constraints")
            if isinstance(geom, dict):
                item["geom"] = GeomRecord(**geom)
            if isinstance(constraints, dict):
                item["constraints"] = ConstraintInfo(**constraints)
            if isinstance(style, dict):
                style_data = dict(style)
                font = style_data.get("font")
                fill = style_data.get("fill")
                line = style_data.get("line")
                if isinstance(font, dict):
                    style_data["font"] = FontStyle(**font)
                if isinstance(fill, dict):
                    style_data["fill"] = FillStyle(**fill)
                if isinstance(line, dict):
                    style_data["line"] = LineStyle(**line)
                item["style"] = StyleRecord(**style_data)
            return ElementRecord(**item)

        meta = GlobalMeta(**(data.get("meta") or {}))
        master = MasterRecord()
        master_data = data.get("master") or {}
        for el in master_data.get("locked_elements") or []:
            master.locked_elements.append(build_element(el))
        slides: List[SlideRecord] = []
        for sd in data.get("slides") or []:
            elements = [build_element(el) for el in sd.get("elements") or []]
            animations = [AnimationRecord(**an) for an in sd.get("animations") or []]
            tr = sd.get("transition")
            transition = TransitionRecord(**tr) if tr else None
            slides.append(SlideRecord(
                slide_id=sd.get("slide_id", 0),
                layout_type=sd.get("layout_type", "content_slide"),
                background=sd.get("background"),
                transition=transition,
                elements=elements,
                animations=animations,
            ))
        return cls(meta=meta, global_assets=data.get("global_assets") or {},
                   master=master, slides=slides)
