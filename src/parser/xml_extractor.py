# -*- coding: utf-8 -*-
"""
xml_extractor.py —— 动态解析层（原生 XML 强解析）

功能：
    直接操作每张幻灯片的原生 XML（slide._element，lxml 元素），
    解析 python-pptx 无法提供的两类动态信息：
        1) p:transition  —— 页面切换效果
        2) p:timing      —— 元素动画
    这是“双轨并行”解析策略中补齐 python-pptx 盲区的关键模块。

动画解析能力（对应项目方案 2.6 节，目标“99% 非特殊情况均可解析”）：
    - PowerPoint 原生预设：按 presetClass(entr/exit/emph) + presetID + presetSubtype
      完整映射出效果名与方向（编号与 PowerPoint MsoAnimEffect 枚举一致）；
    - WPS 等无预设编号的自定义动画：根据 attrName（ppt_x/ppt_y/ppt_w/ppt_h/ppt_r/
      style.visibility/style.opacity...）推断语义，并解析关键帧、方向；
    - 细节解析：关键帧 from/to、关键帧数量、animMotion 路径、animRot 旋转角、
      animScale 缩放比、动画顺序 order。

说明：
    动画类型若仍无法识别，统一降级归类为 "custom" 并记录警告日志，
    不阻断生成流程（对应项目方案中的容错机制）。
"""

from __future__ import annotations

import logging
import re
from typing import List, Optional, Tuple

from .blueprint import AnimationRecord, TransitionRecord

# 模块级日志器，用于记录降级与警告信息
LOGGER = logging.getLogger(__name__)

# PresentationML / DrawingML 命名空间映射（用于 lxml 前缀查找）
NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p14": "http://schemas.microsoft.com/office/powerpoint/2010/main",
}

# 触发方式：p:cTn nodeType -> 蓝图 trigger 字段（英文）
_TRIGGER_MAP = {
    "clickEffect": "on_click",
    "withEffect": "with_previous",
    "afterEffect": "after_previous",
}

# 触发方式英文 -> WPS 中文名（报告中英双语展示用）
_TRIGGER_CN_MAP = {
    "on_click": "单击时",
    "with_previous": "与上一动画同时",
    "after_previous": "上一动画之后",
}

# 切换时长：spd 属性 -> 毫秒
_SPD_TO_MS = {"slow": 1000, "med": 750, "fast": 500}

# 预设编号 -> 效果名（入场/退场共用同一编号空间，退场加 _out 后缀区分）。
# 编号与 PowerPoint 原生（MsoAnimEffect 枚举 / 画廊顺序）一致。
# 依据：ECMA-376 ST_TLAnimateBehaviorPresetID + PowerPoint 画廊顺序 + AiPPT 实测。
_ENTRANCE_NAMES: dict = {
    1: "appear", 2: "fly_in", 3: "blinds", 4: "box", 5: "checkerboard",
    6: "circle", 7: "crawl", 8: "diamond", 9: "dissolve", 10: "fade",
    11: "flash_once", 12: "cut", 13: "plus", 14: "random_bars", 15: "spiral",
    16: "split", 17: "stretch", 18: "strips", 19: "swivel", 20: "fan",
    21: "wheel", 22: "wipe", 23: "zoom", 24: "random", 25: "boomerang",
    26: "bounce", 28: "credits", 29: "ease_in", 30: "float", 31: "grow_turn",
    34: "light_speed", 35: "pinwheel", 37: "rise_up", 38: "wave", 39: "line",
    40: "expand", 41: "whip", 42: "float_up", 43: "center_revolve",
    45: "faded_swivel", 47: "descend", 48: "throw", 49: "revolve",
    50: "squeeze", 51: "zoom_slight", 52: "curve_up", 53: "faded_zoom",
    54: "glide", 55: "expand_out", 56: "flip", 58: "fold",
}

# 退场编号需特判的效果名（其余直接在上表效果名后加 _out 后缀）
_EXIT_OVERRIDES: dict = {
    1: "disappear",
    24: "random",
}

# 强调动画预设编号 -> 效果名（presClass="emph"，独立编号空间）
_EMPHASIS_NAMES: dict = {
    5: "font_style", 6: "grow_shrink", 8: "spin", 9: "transparency",
    10: "bold_flash", 14: "blast", 15: "bold_reveal", 18: "underline",
    21: "complementary_color", 22: "complementary_color_2",
    23: "contrasting_color", 24: "darken", 25: "desaturate",
    26: "flash_bulb", 27: "flicker", 30: "lighten", 32: "teeter",
    34: "color_wave", 35: "flash", 36: "shimmer",
}

# 媒体控制预设编号（cmd 节点，MsoAnimEffect Media 类）
_MEDIA_PRESETS: dict = {83: "media_play", 84: "media_pause", 85: "media_stop"}

# 动画效果英文名 -> WPS 中文名（报告中英双语展示用）。
# 依据：PowerPoint/WPS 动画画廊的标准中文名称（两者命名一致）。
# 说明：
#   1) 入场/退场中文名大多相同（如 wipe_in/wipe_out 均为“擦除”），
#      仅飞入/飞出、淡入/淡出、缓慢移入/移出、切入/切出等少数不同，需单独列出；
#   2) animEffect 滤镜派生名（如 "wipe_in"/"fade_out"）也在此收录或经兜底派生；
#   3) 未收录的效果名返回 None，报告层回退显示英文。
_EFFECT_CN: dict = {
    # ---- 入场 / 退场（大多数入场与退场中文名一致）----
    "appear": "出现", "disappear": "消失",
    "barn": "劈裂", "barn_in": "劈裂", "barn_out": "劈裂",
    "fly_in": "飞入", "fly_out": "飞出",
    "blinds": "百叶窗", "blinds_out": "百叶窗",
    "box": "盒状", "box_out": "盒状",
    "checkerboard": "棋盘式", "checkerboard_out": "棋盘式",
    "circle": "圆形扩展", "circle_out": "圆形扩展",
    "crawl": "缓慢移入", "crawl_out": "缓慢移出",
    "diamond": "菱形", "diamond_out": "菱形",
    "dissolve": "溶解", "dissolve_out": "溶解",
    "fade": "淡入", "fade_in": "淡入", "fade_out": "淡出",
    "flash_once": "闪烁一次", "flash_once_out": "闪烁一次",
    "cut": "切入", "cut_out": "切出",
    "plus": "加号", "plus_out": "加号",
    "random_bars": "随机线条", "random_bars_out": "随机线条",
    "randombars": "随机线条", "randombars_in": "随机线条", "randombars_out": "随机线条",
    "spiral": "螺旋", "spiral_out": "螺旋",
    "split": "劈裂", "split_out": "劈裂",
    "stretch": "伸展", "stretch_out": "伸展",
    "strips": "条纹", "strips_out": "条纹",
    "swivel": "回旋", "swivel_out": "回旋",
    "fan": "扇形展开", "fan_out": "扇形展开",
    "wheel": "轮子", "wheel_out": "轮子",
    "wipe": "擦除", "wipe_in": "擦除", "wipe_out": "擦除",
    "zoom": "缩放", "zoom_in": "缩放", "zoom_out": "缩放",
    "random": "随机效果",
    "boomerang": "回旋", "boomerang_out": "回旋",
    "bounce": "弹跳", "bounce_out": "弹跳",
    "credits": "字幕式", "credits_out": "字幕式",
    "ease_in": "缓慢进入", "ease_out": "缓慢退出",
    "float": "浮动", "float_out": "浮动",
    "grow_turn": "放大并旋转", "grow_turn_out": "放大并旋转",
    "light_speed": "光速", "light_speed_out": "光速",
    "pinwheel": "风车", "pinwheel_out": "风车",
    "rise_up": "上升", "rise_out": "下降",
    "wave": "波浪", "wave_out": "波浪",
    "line": "线条", "line_out": "线条",
    "expand": "展开", "expand_out": "展开",
    "whip": "挥鞭式", "whip_out": "挥鞭式",
    "float_up": "浮动上升", "float_up_out": "浮动上升",
    "center_revolve": "中心旋转", "center_revolve_out": "中心旋转",
    "faded_swivel": "淡出回旋", "faded_swivel_out": "淡出回旋",
    "descend": "下降", "descend_out": "下降",
    "throw": "投掷", "throw_out": "投掷",
    "revolve": "旋转", "revolve_out": "旋转",
    "squeeze": "压缩", "squeeze_out": "压缩",
    "zoom_slight": "轻微缩放", "zoom_slight_out": "轻微缩放",
    "curve_up": "曲线向上", "curve_up_out": "曲线向上",
    "faded_zoom": "淡出缩放", "faded_zoom_out": "淡出缩放",
    "glide": "滑行", "glide_out": "滑行",
    "flip": "翻转", "flip_out": "翻转",
    "fold": "折叠", "fold_out": "折叠",
    # ---- 强调动画（emph）----
    "font_style": "字体样式", "grow_shrink": "放大/缩小", "spin": "陀螺旋",
    "transparency": "透明", "bold_flash": "加粗闪烁", "blast": "爆炸",
    "bold_reveal": "加粗显示", "underline": "下划线",
    "complementary_color": "补色", "complementary_color_2": "补色2",
    "contrasting_color": "对比色", "darken": "变暗", "desaturate": "变淡",
    "flash_bulb": "闪烁", "flicker": "忽明忽暗", "lighten": "变亮",
    "teeter": "跷跷板", "color_wave": "彩色脉冲", "flash": "闪烁",
    "shimmer": "跳跳板",
    # ---- 媒体控制 / 媒体播放 ----
    "media_play": "播放", "media_pause": "暂停", "media_stop": "停止",
    "media_video": "播放视频", "media_audio": "播放音频", "media_call": "媒体调用",
    # ---- WPS 无预设动画按属性名推断的语义效果 ----
    "move_x": "水平移动", "move_out_x": "水平移出",
    "move_y": "垂直移动", "move_out_y": "垂直移出",
    "scale": "缩放", "rotate": "旋转", "motion": "动作路径", "color": "变色",
}

# 方向性动画的 presetSubtype -> 方向（编号来自 PowerPoint 原生，未列出的子类型方向为空）
_DIRECTION_BY_SUBTYPE: dict = {
    2: {1: "from_top", 2: "from_right", 3: "from_top_right", 4: "from_bottom",
        6: "from_bottom_right", 8: "from_left", 9: "from_top_left",
        12: "from_bottom_left"},
    3: {5: "vertical", 10: "horizontal"},
    4: {16: "in", 32: "out"},
    5: {5: "across", 10: "down"},
    6: {16: "in", 32: "out"},
    7: {1: "from_top", 2: "from_right", 4: "from_bottom", 8: "from_left"},
    8: {16: "in", 32: "out"},
    12: {1: "from_top", 2: "from_right", 4: "from_bottom", 8: "from_left"},
    13: {16: "in", 32: "out"},
    14: {5: "horizontal", 10: "vertical"},
    16: {21: "vertical_in", 26: "vertical_out",
         37: "horizontal_in", 42: "horizontal_out"},
    17: {1: "from_top", 2: "from_right", 4: "from_bottom", 8: "from_left",
         10: "across"},
    18: {3: "down_left", 6: "down_right", 9: "up_left", 12: "up_right"},
    19: {5: "horizontal", 10: "vertical"},
    21: {2: "2_spokes", 3: "3_spokes", 4: "4_spokes", 8: "8_spokes"},
    22: {1: "from_top", 2: "from_right", 4: "from_bottom", 8: "from_left"},
    23: {16: "in", 32: "out", 36: "from_bottom", 272: "slight_in",
         288: "slight_out", 528: "from_center"},
}

# 可视为“叶子动画/媒体节点”的标签（直接生成动画记录）
_LEAF_TAGS = ("anim", "animEffect", "animMotion", "animRot", "animScale",
              "animClr", "set", "cmd", "video", "audio")


def _localname(tag: str) -> str:
    """
    提取 XML 标签的本地名称（去掉命名空间前缀）。

    参数：
        tag (str): lxml/ET 元素标签，形如 {namespace}tag。

    返回值：
        str: 标签本地名称，如 "animEffect"。
    """
    return tag.rsplit("}", 1)[-1]


def _duration_to_ms(value: Optional[str]) -> Optional[int]:
    """
    将 p:cTn 的 dur 属性值解析为毫秒整数。

    参数：
        value (Optional[str]): 时长属性值，如 "500"（毫秒）或 "indefinite"。

    返回值：
        Optional[int]: 毫秒数；无法解析返回 None。
    """
    if not value or value == "indefinite":
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _delay_to_ms(value: Optional[str]) -> int:
    """
    将 p:cond 的 delay 属性值解析为毫秒整数（默认 0）。

    参数：
        value (Optional[str]): 延迟属性值，如 "0" / "1000" / "indefinite"。

    返回值：
        int: 毫秒数，indefinite 或非法值视为 0。
    """
    if not value or value == "indefinite":
        return 0
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


def _extract_preset(c_tn) -> Tuple[Optional[str], Optional[int], Optional[str]]:
    """
    从 p:cTn 中提取动画预设信息（presetClass / presetID / presetSubtype）。

    说明：
        PowerPoint 原生动画的预设属性位于包裹叶子动画节点的 par/cTn 上，
        本函数供遍历树时读取该预设信息。

    参数：
        c_tn: p:cTn 节点（lxml 元素）。

    返回值：
        Tuple[Optional[str], Optional[int], Optional[str]]:
            (预设类别, 预设编号, 预设子类型)。
    """
    if c_tn is None:
        return None, None, None
    pres_class = c_tn.get("presetClass")
    pres_id_raw = c_tn.get("presetID")
    pres_id = None
    if pres_id_raw is not None:
        try:
            pres_id = int(pres_id_raw)
        except (TypeError, ValueError):
            pres_id = None
    return pres_class, pres_id, c_tn.get("presetSubtype")


def _map_animation_preset(pres_class: Optional[str], pres_id: Optional[int],
                          pres_subtype: Optional[str]) -> Tuple[str, Optional[str]]:
    """
    根据动画预设类别 / 编号 / 子类型映射出 (效果类型, 方向)。

    说明：
        入场与退场共用同一编号空间（如飞入/飞出都是 2），退场效果名加 _out 后缀；
        强调动画使用独立编号空间。方向性动画依据 presetSubtype 映射方向。

    参数：
        pres_class (Optional[str]): 预设类别（entr / exit / emph...）。
        pres_id (Optional[int]): 预设编号。
        pres_subtype (Optional[str]): 预设子类型（方向）。

    返回值：
        Tuple[str, Optional[str]]: (效果类型, 方向)；无法识别返回 ("custom", None)。
    """
    if pres_id is None:
        return "custom", None
    # 媒体控制预设（cmd 节点）
    if pres_class == "entr" and pres_id in _MEDIA_PRESETS:
        return _MEDIA_PRESETS[pres_id], None
    # 强调动画
    if pres_class == "emph":
        return _EMPHASIS_NAMES.get(pres_id, ("custom", None)), None
    # 入场 / 退场（共用编号空间）
    name = _ENTRANCE_NAMES.get(pres_id)
    if name is None:
        return "custom", None
    if pres_class == "exit":
        name = _EXIT_OVERRIDES.get(pres_id, f"{name}_out")
    # 方向：仅对方向性动画有效
    direction = None
    subtype_map = _DIRECTION_BY_SUBTYPE.get(pres_id)
    if subtype_map and pres_subtype is not None:
        try:
            direction = subtype_map.get(int(pres_subtype))
        except (TypeError, ValueError):
            direction = None
    return name, direction


def _effect_cn(effect: str) -> Optional[str]:
    """
    将动画效果英文名映射为 WPS 中文名（中英双语展示用）。

    说明：
        优先精确查表；未命中时尝试剥离 _in/_out 后缀后查基础效果名，
        覆盖 animEffect 滤镜派生名（如 wipe_in -> 擦除）。
        飞入/淡入等入场与退场中文不同的效果已显式收录，保证精确映射。

    参数：
        effect (str): 动画效果英文名（如 wipe_in / fly_out / appear）。

    返回值：
        Optional[str]: WPS 中文效果名；未收录返回 None（报告层回退英文）。
    """
    cn = _EFFECT_CN.get(effect)
    if cn:
        return cn
    # 兜底：animEffect 滤镜派生名（如 "wipe_in"），剥离后缀后按基础名映射
    for suffix in ("_in", "_out"):
        if effect.endswith(suffix):
            return _EFFECT_CN.get(effect[: -len(suffix)])
    return None


def _tav_value(tav) -> Optional[str]:
    """
    提取单个关键帧的取值（p:tav/p:val 下的 strVal / fltVal / intVal）。

    参数：
        tav: p:tav 节点（lxml 元素）。

    返回值：
        Optional[str]: 关键帧取值字符串；无取值返回 None。
    """
    val_el = tav.find("p:val", NS)
    if val_el is None:
        return None
    for child in val_el:
        value = child.get("val")
        if value is not None:
            return value
    return None


def _parse_keyframes(node) -> Tuple[Optional[str], Optional[str], Optional[int]]:
    """
    解析动画节点的关键帧序列（p:tavLst/p:tav）。

    说明：
        关键帧位于 p:anim 等叶子节点的 p:tavLst 下，每个 p:tav 带 tm（时刻）与取值；
        返回首个与末个关键帧值及关键帧数量，供效果方向推断与细节展示。

    参数：
        node: 动画叶子节点（lxml 元素）。

    返回值：
        Tuple[Optional[str], Optional[str], Optional[int]]:
            (起始值, 结束值, 关键帧数量)；无关键帧返回 (None, None, None)。
    """
    tav_lst = node.find("p:tavLst", NS)
    if tav_lst is None:
        return None, None, None
    tavs = tav_lst.findall("p:tav", NS)
    if not tavs:
        return None, None, None
    return _tav_value(tavs[0]), _tav_value(tavs[-1]), len(tavs)


def _attr_names(node) -> List[str]:
    """
    读取动画节点的属性名列表（p:attrNameLst/p:attrName）。

    参数：
        node: 动画叶子节点（lxml 元素）。

    返回值：
        List[str]: 属性名列表，如 ["ppt_x", "ppt_y"]。
    """
    names = []
    lst = node.find("p:cBhvr/p:attrNameLst", NS)
    if lst is None:
        return names
    for attr_el in lst.findall("p:attrName", NS):
        if attr_el.text:
            names.append(attr_el.text.strip())
    return names


def _infer_semantic(attr_names: List[str], to_value: Optional[str],
                    is_exit: bool) -> Tuple[str, Optional[str]]:
    """
    依据属性名推断无预设编号动画（WPS 等）的语义效果。

    规则：
        ppt_x           -> 水平移动 move_x
        ppt_y           -> 垂直移动 move_y
        ppt_w / ppt_h   -> 缩放 scale
        ppt_r           -> 旋转 rotate
        style.visibility-> 出现/消失 appear / disappear
        style.opacity   -> 淡入/淡出 fade

    参数：
        attr_names (List[str]): 动画属性名列表。
        to_value (Optional[str]): 结束关键帧值（用于判断 visibility）。
        is_exit (bool): 是否为退场（决定 appear/fade 的 _out 语义）。

    返回值：
        Tuple[str, Optional[str]]: (效果类型, 方向)；无法推断返回 ("custom", None)。
    """
    if not attr_names:
        return "custom", None
    first = attr_names[0]
    if first == "ppt_x":
        return ("move_out_x" if is_exit else "move_x"), None
    if first == "ppt_y":
        return ("move_out_y" if is_exit else "move_y"), None
    if first in ("ppt_w", "ppt_h"):
        return "scale", None
    if first == "ppt_r":
        return "rotate", None
    if first == "style.visibility":
        # 结束值为 "visible" 即出现，否则为消失
        return ("disappear" if (to_value and to_value != "visible") else "appear"), None
    if first == "style.opacity":
        return ("fade_out" if is_exit else "fade"), None
    return "custom", None


def _infer_move_direction(attr_name: str, from_value: Optional[str]) -> Optional[str]:
    """
    依据位置动画关键帧推断移动方向（针对无预设编号的 WPS 动画）。

    规则：
        ppt_y 起始值含 "+#ppt_h*<正数>" -> 自下方进入（from_bottom）；
             含 "-#ppt_h*<正数>"        -> 自上方进入（from_top）。
        ppt_x 起始值含 "+#ppt_w*<正数>" -> 自右侧进入（from_right）；
             含 "-#ppt_w*<正数>"        -> 自左侧进入（from_left）。

    参数：
        attr_name (str): 属性名（ppt_x / ppt_y）。
        from_value (Optional[str]): 起始关键帧值，形如 "#ppt_y+#ppt_h*1.125"。

    返回值：
        Optional[str]: 方向描述；无法推断返回 None。
    """
    if not from_value:
        return None
    if attr_name == "ppt_y":
        match = re.search(r"#ppt_h\s*\*\s*(-?[\d.]+)", from_value)
        if match and float(match.group(1)) > 0:
            return "from_bottom"
        if match and float(match.group(1)) < 0:
            return "from_top"
        # 常数偏移兜底：+N 起始于下方，-N 起始于上方
        m = re.search(r"([+-])\s*([\d.]+)", from_value)
        if m:
            return "from_bottom" if m.group(1) == "+" else "from_top"
    elif attr_name == "ppt_x":
        match = re.search(r"#ppt_w\s*\*\s*(-?[\d.]+)", from_value)
        if match and float(match.group(1)) > 0:
            return "from_right"
        if match and float(match.group(1)) < 0:
            return "from_left"
        m = re.search(r"([+-])\s*([\d.]+)", from_value)
        if m:
            return "from_right" if m.group(1) == "+" else "from_left"
    return None


def _parse_common(node, trigger: Optional[str]) -> dict:
    """
    解析动画节点公共信息（目标、时长、延迟、关键帧）。

    参数：
        node: 动画叶子节点（lxml 元素）。
        trigger (Optional[str]): 当前继承的触发方式。

    返回值：
        dict: 公共信息字典（target_id / duration_ms / delay_ms /
              from_value / to_value / keyframe_count）。
    """
    c_bhvr = node.find("p:cBhvr", NS)
    c_tn = c_bhvr.find("p:cTn", NS) if c_bhvr is not None else None
    # 动画目标 shape_id
    target_id = None
    if c_bhvr is not None:
        tgt_el = c_bhvr.find("p:tgtEl", NS)
        if tgt_el is not None:
            sp_tgt = tgt_el.find("p:spTgt", NS)
            if sp_tgt is not None and sp_tgt.get("spid"):
                target_id = f"shape_{sp_tgt.get('spid')}"
    # 时长与延迟
    duration_ms = _duration_to_ms(c_tn.get("dur")) if c_tn is not None else None
    delay_ms = 0
    if c_tn is not None:
        cond = c_tn.find("p:stCondLst/p:cond", NS)
        if cond is not None:
            delay_ms = _delay_to_ms(cond.get("delay"))
    # 关键帧
    from_value, to_value, keyframe_count = _parse_keyframes(node)
    return {
        "target_id": target_id,
        "duration_ms": duration_ms,
        "delay_ms": delay_ms,
        "from_value": from_value,
        "to_value": to_value,
        "keyframe_count": keyframe_count,
    }


def _parse_media_node(node, trigger: Optional[str]) -> Optional[AnimationRecord]:
    """
    解析媒体节点（p:video / p:audio，音视频播放）。

    说明：
        媒体节点结构特殊：没有 p:cBhvr，时长/目标位于 p:cMediaNode 下，
        且它们作为“媒体播放”类动画记录，effect 记为 media_video/media_audio。

    参数：
        node: 媒体节点（lxml 元素，p:video 或 p:audio）。
        trigger (Optional[str]): 当前继承的触发方式（如 on_click）。

    返回值：
        Optional[AnimationRecord]: 媒体动画记录；缺少关键结构返回 None。
    """
    c_media = node.find("p:cMediaNode", NS)
    if c_media is None:
        return None
    # 解析目标形状 spid
    target_id = None
    tgt_el = c_media.find("p:tgtEl", NS)
    if tgt_el is not None:
        sp_tgt = tgt_el.find("p:spTgt", NS)
        if sp_tgt is not None and sp_tgt.get("spid"):
            target_id = f"shape_{sp_tgt.get('spid')}"
    # 解析媒体时长与播放延迟
    c_tn = c_media.find("p:cTn", NS)
    duration_ms = _duration_to_ms(c_tn.get("dur")) if c_tn is not None else None
    delay_ms = 0
    if c_tn is not None:
        cond = c_tn.find("p:stCondLst/p:cond", NS)
        if cond is not None:
            delay_ms = _delay_to_ms(cond.get("delay"))
    # 区分视频/音频
    media_type = "video" if _localname(node.tag) == "video" else "audio"
    effect = f"media_{media_type}"
    return AnimationRecord(
        target_id=target_id,
        effect=effect,
        effect_cn=_effect_cn(effect),
        trigger=trigger,
        trigger_cn=_TRIGGER_CN_MAP.get(trigger),
        duration_ms=duration_ms,
        delay_ms=delay_ms,
        direction=None,
    )


def _parse_effect(node, trigger: Optional[str],
                  parent_preset: Optional[Tuple[Optional[str], Optional[int],
                                                Optional[str]]]) -> Optional[AnimationRecord]:
    """
    解析单个动画叶子节点（p:anim / p:animEffect / p:animMotion / p:set / cmd / 媒体等）。

    说明：
        - 优先依据父 par 的 presetClass/presetID/presetSubtype 映射原生预设；
        - 无预设编号（WPS）时依据 attrName + 关键帧推断语义；
        - 解析 animMotion 路径、animRot 旋转角、animScale 缩放比等细节。

    参数：
        node: 动画叶子节点（lxml 元素）。
        trigger (Optional[str]): 当前继承的触发方式。
        parent_preset (Optional[Tuple]): 父 par 的预设信息
            (presetClass, presetID, presetSubtype)。

    返回值：
        Optional[AnimationRecord]: 动画记录；缺少关键信息返回 None。
    """
    tag = _localname(node.tag)
    # 媒体节点（音/视频播放）结构特殊，没有 cBhvr，单独分发处理
    if tag in ("video", "audio"):
        return _parse_media_node(node, trigger)

    info = _parse_common(node, trigger)
    # 预设信息（取父 par 传递下来的预设）
    pres_class, pres_id, pres_subtype = parent_preset or (None, None, None)
    effect_type, direction = _map_animation_preset(pres_class, pres_id, pres_subtype)

    # 节点自身属性
    attr_names = _attr_names(node)
    from_value = info["from_value"]
    to_value = info["to_value"]

    if tag == "anim":
        # 有预设编号：已按 presetClass/presetID 映射，方向可能来自子类型
        if pres_id is None:
            # 无预设编号（WPS 自定义动画）：按属性名推断语义，并推断方向
            is_exit = pres_class == "exit"
            effect_type, direction = _infer_semantic(attr_names, to_value, is_exit)
            if effect_type.startswith("move"):
                attr_axis = attr_names[0] if attr_names else ""
                inferred = _infer_move_direction(attr_axis, from_value)
                if inferred:
                    direction = inferred
        else:
            # 有预设但未收录：告警并降级为 custom（不阻断流程）
            if effect_type == "custom":
                LOGGER.warning("未识别的动画预设（presClass=%s presID=%s），已降级为 custom",
                               pres_class, pres_id)
    elif tag == "animEffect":
        # 滤镜动画，filter 形如 "fade" / "wipe(up)"，transition 为 in/out
        transition = node.get("transition", "")
        filter_name = node.get("filter", "")
        if "(" in filter_name and filter_name.endswith(")"):
            effect_type = filter_name.split("(", 1)[0]
            direction = filter_name.split("(", 1)[1].rstrip(")")
        else:
            effect_type = filter_name
        if transition:
            effect_type = f"{effect_type}_{transition}"
    elif tag == "animMotion":
        # 动作路径动画：path 为 SVG 路径数据（相对于形状/版式），pathEditMode 为 relative/absolute
        effect_type = "motion"
        info["motion_path"] = node.get("path")
        path_mode = node.get("pathEditMode")
        if path_mode:
            info["motion_path"] = f"{info['motion_path']} [{path_mode}]"
        # 旋转角度 rAng（1/60000 度）
        r_ang = node.get("rAng")
        if r_ang:
            try:
                info["to_value"] = f"r_ang={float(r_ang) / 60000:.1f}deg"
            except (TypeError, ValueError):
                pass
    elif tag == "animRot":
        # 旋转动画：p:by 的 ang 属性为旋转角（1/60000 度）
        effect_type = "rotate"
        by_el = node.find("p:by", NS)
        if by_el is not None and by_el.get("ang"):
            try:
                info["to_value"] = f"rotate_{float(by_el.get('ang')) / 60000:.1f}deg"
            except (TypeError, ValueError):
                pass
    elif tag == "animScale":
        # 缩放动画：p:by 的 x/y 为缩放比（ST_Percentage，100000=100%）
        effect_type = "scale"
        by_el = node.find("p:by", NS)
        if by_el is not None:
            x, y = by_el.get("x"), by_el.get("y")
            if x or y:
                info["to_value"] = f"scale_x={x},scale_y={y} (100000=100%)"
    elif tag == "animClr":
        effect_type = "color"
    elif tag == "set":
        # set 节点通常用于设置可见性（style.visibility -> visible/hidden）
        effect_type, direction = _infer_semantic(attr_names, to_value, pres_class == "exit")
    elif tag == "cmd":
        # 媒体播放命令：type="call" cmd="playFrom(0.0)"；
        # 父预设为 media 控制（83/84/85）时优先映射为 play/pause/stop
        if pres_id is not None and pres_class == "entr" and pres_id in _MEDIA_PRESETS:
            effect_type = _MEDIA_PRESETS[pres_id]
        else:
            effect_type = "media_call"
        direction = node.get("cmd")

    effect = effect_type or "custom"
    record = AnimationRecord(
        target_id=info["target_id"],
        effect=effect,
        effect_cn=_effect_cn(effect),
        trigger=trigger,
        trigger_cn=_TRIGGER_CN_MAP.get(trigger),
        duration_ms=info["duration_ms"],
        delay_ms=info["delay_ms"],
        direction=direction,
        from_value=info.get("from_value"),
        to_value=info.get("to_value"),
        keyframe_count=info.get("keyframe_count"),
        motion_path=info.get("motion_path"),
        preset_class=pres_class,
        preset_id=pres_id,
    )
    return record


def _walk_timing_tree(container, trigger: Optional[str], result: List[AnimationRecord],
                      parent_preset: Optional[Tuple[Optional[str], Optional[int],
                                                    Optional[str]]] = None,
                      skip_set: bool = False) -> None:
    """
    递归遍历 p:timing 动画树，收集所有动画记录。

    说明：
        PowerPoint 原生动画的预设（presetClass/presetID/presetSubtype）位于
        包裹叶子节点的 par/cTn 上，遍历到 par 时读取并向下传递给叶子节点解析。

        关于 <p:set> 可见性节点：
            预设动画组内通常同时含一个 <p:set>（将元素 style.visibility 置为
            visible，时长 1ms）与真实动画节点。该 <p:set> 是 PowerPoint/WPS
            自动生成的“可见性初始化”，并非制作者手动添加的动画，不应作为
            独立的“出现”动画输出。因此：当动画组内存在非 set 的真实动画节点
            时，组内 set 节点被跳过；若动画组内只有 set 节点（如真·“出现/消失”
            动画），则保留为独立动画记录。

    参数：
        container: 当前 childTnLst 节点（lxml 元素）。
        trigger (Optional[str]): 当前继承的触发方式。
        result (List[AnimationRecord]): 收集结果的列表（原地追加）。
        parent_preset (Optional[Tuple]): 从父 par 继承的预设信息。
        skip_set (bool): 是否跳过组内 set 节点（默认 False，由 par 分支判断后置位）。
    """
    for child in list(container):
        tag = _localname(child.tag)
        if tag == "par":
            # par 节点：其 cTn 的 nodeType 决定子动画的触发方式，并携带预设信息；
            # 注意 childTnLst 位于 p:par/p:cTn 内部，需按层级路径查找
            c_tn = child.find("p:cTn", NS)
            node_type = c_tn.get("nodeType") if c_tn is not None else None
            new_trigger = _TRIGGER_MAP.get(node_type, trigger)
            preset = _extract_preset(c_tn)
            child_tn = child.find("p:cTn/p:childTnLst", NS)
            if child_tn is not None:
                # 判断本动画组内是否存在非 set 的真实动画节点：
                # 若存在，则组内 set 节点是自动可见性初始化，应跳过；
                # 若组内只有 set 节点（真·出现/消失），则保留为独立动画。
                leaves = [c for c in child_tn if _localname(c.tag) in _LEAF_TAGS]
                has_real = any(_localname(c.tag) != "set" for c in leaves)
                _walk_timing_tree(child_tn, new_trigger, result, preset, has_real)
        elif tag in _LEAF_TAGS:
            # 叶子动画/媒体节点（含媒体播放命令 cmd 与音视频节点）；
            # 组内自动可见性初始化的 set 节点在此被跳过
            if skip_set and tag == "set":
                continue
            record = _parse_effect(child, trigger, parent_preset)
            if record is not None:
                result.append(record)
        else:
            # 其他容器节点（如 seq，childTnLst 同样在 cTn 内部），继续向下递归
            child_tn = child.find("p:cTn/p:childTnLst", NS)
            if child_tn is not None:
                _walk_timing_tree(child_tn, trigger, result, parent_preset, skip_set)


def extract_transitions(slide_el) -> Optional[TransitionRecord]:
    """
    解析单张幻灯片的切换效果（p:transition 节点）。

    参数：
        slide_el: 幻灯片根元素（lxml，即 slide._element）。

    返回值：
        Optional[TransitionRecord]: 切换记录；无切换返回 None。
    """
    transition_el = slide_el.find("p:transition", NS)
    if transition_el is None:
        return None
    trans_type, direction = None, None
    # 切换类型即第一个子元素的本地名称（p:fade / p:push / p:wipe...）
    for child in transition_el:
        local = _localname(child.tag)
        if local in ("extLst", "sound"):
            continue
        trans_type = local
        direction = child.get("dir")
        break
    # 时长：优先取 p14:dur（毫秒），否则按 spd 映射，缺省按 PowerPoint 默认 med
    p14_dur = transition_el.get(f"{{{NS['p14']}}}dur")
    duration_ms = _duration_to_ms(p14_dur)
    if duration_ms is None:
        duration_ms = _SPD_TO_MS.get(transition_el.get("spd"), 750)
    # 自动翻页与点击翻页
    advance_after = _duration_to_ms(transition_el.get("advTm"))
    adv_click_raw = transition_el.get("advClick")
    advance_on_click = None
    if adv_click_raw is not None:
        advance_on_click = adv_click_raw == "1"
    return TransitionRecord(
        has=True,
        type=trans_type,
        direction=direction,
        duration_ms=duration_ms,
        advance_after_ms=advance_after,
        advance_on_click=advance_on_click,
    )


def extract_animations(slide_el) -> List[AnimationRecord]:
    """
    解析单张幻灯片的元素动画（p:timing 节点树）。

    说明：
        遍历完成后按文档顺序为每条动画补上页内播放顺序 order（从 1 开始），
        order 与 PowerPoint 动画窗格的播放顺序一致。

    参数：
        slide_el: 幻灯片根元素（lxml，即 slide._element）。

    返回值：
        List[AnimationRecord]: 该页的全部动画记录。
    """
    timing_el = slide_el.find("p:timing", NS)
    if timing_el is None:
        return []
    result: List[AnimationRecord] = []
    # 从主序列的 childTnLst 开始递归遍历
    tn_lst = timing_el.find("p:tnLst", NS)
    if tn_lst is None:
        return result
    root_child = tn_lst.find("p:par/p:cTn/p:childTnLst", NS)
    if root_child is None:
        return result
    _walk_timing_tree(root_child, None, result)
    # 按遍历顺序补全播放顺序（order）
    for index, record in enumerate(result, start=1):
        record.order = index
    return result
