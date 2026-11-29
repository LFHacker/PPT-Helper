# -*- coding: utf-8 -*-
"""
generator.py —— Skill 生成器核心 API

功能：
    将 Blueprint 蓝图 + 原始模板文件转化为一套完整 Skill 文件夹。
    依据项目方案「模式一：Skill 生成模式」，Skill 用于指导 AI 依据
    分析结论与提取素材，**从零构建**一份「感觉一致、内容不同」的新 PPT。
    目录结构如下（网页版 Skill 另用 <模板名>.web.skill，见 generate_web_skill）：

        <模板名>.skill/
        ├── SKILL.md                    # 核心指令（风格复刻指南 / 素材使用 / AI 产出要求）
        ├── scripts/
        │   ├── build_pptx.py           # 骨架脚本：依蓝图从零搭建版式一致的 PPT 骨架
        │   ├── validate.py             # 校验脚本：检查成品 PPTX 与模板 DNA 是否一致
        │   └── extend_layout.py        # 可选：受控弹性（容器增删条目）脚本
        ├── assets/
        │   ├── images/ videos/ audios/ icons/   # 从源 PPT 提取的实体素材
        │   ├── template.pptx           # 原始模板（风格参考，非填充底稿）
        │   └── asset_map.json          # 素材使用映射：素材 → 页/元素/位置/尺寸
        └── references/
            ├── layout_spec.json        # 详细布局规格（蓝图 JSON，分析结论）
            └── analysis_report.md      # 逐页逐元素分析报告（分析结论 MD）

说明：
    本模块只提供生成 API（generate_skill / generate_skill_from_pptx），
    不承载流程逻辑；流程跑通见 runTest/skill_generator_runTest.py。
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from ..parser.blueprint import Blueprint
from ..parser.parser import parse_pptx
from .layout_expand import build_extend_layout_script, detect_expandable_containers
from .placeholders import PLACEHOLDER_BODY, assign_placeholders, get_attr
from .scripts import build_pptx_script, build_validate_script, build_validate_web_script
from .skill_md import build_skill_md
from .web_skill_md import build_web_skill_md
from ..template_engine import build_template_contract
from ..logic_grammar import write_visual_grammar_references

# 版式页类型注册表：type 标签 -> (中文标签, 适用场景)
# 写入 layout_spec.json 的每页 page_type / scenario，供 AI 按新内容挑选版式页。
_PAGE_TYPE_SCENARIO: Dict[str, Tuple[str, str]] = {
    "cover": ("封面", "用于演示开场：展示大标题、副标题与演讲人/单位信息。"),
    "toc": ("目录页", "用于总览章节结构，引导观众了解本次演示的脉络。"),
    "section": ("小节页", "用于章节标题过渡，标示进入新的内容板块。"),
    "content": ("内容页", "用于正文内容展示，多含标题 + 正文/要点。"),
    "graphic": ("图文页", "用于图文混排展示，图片为主、文字为辅。"),
    "summary": ("小结页", "用于阶段性总结、要点回顾或归纳。"),
    "interact": ("互动页", "用于提问、讨论、练习等课堂互动场景。"),
    "ending": ("结束页", "用于演示收尾：致谢、结语、联系方式。"),
}
# 判定结束页/目录页/小结页/互动页的关键词（基于源页默认文本，仅用于版式归类）
_ENDING_KEYWORDS = ("谢谢", "感谢", "THANKS", "结束", "Q&A", "敬请指正", "请多指教")
_TOC_KEYWORDS = ("目录", "CONTENTS", "导航")
_SUMMARY_KEYWORDS = ("总结", "小结", "回顾", "归纳")
_INTERACT_KEYWORDS = ("思考", "讨论", "互动", "练习")
# 内容隔离占位符（【标题】/【副标题】/【正文】）与元素读取统一由
# placeholders 模块提供：此前占位符分配在本模块与 skill_md.py 各写一份且
# 筛选条件不同，会导致 SKILL.md 与 layout_spec.json 的元素角色不一致。


def _slide_texts(slide) -> str:
    """
    拼接单页全部元素的默认文本（用于版式类型关键词判定）。

    参数：
        slide: 幻灯片记录（SlideRecord 或 dict）。

    返回值：
        str: 该页所有元素 default_text 的拼接串（全大写便于英文关键词命中）。
    """
    chunks: List[str] = []
    for el in slide.elements if not isinstance(slide, dict) else slide.get("elements") or []:
        text = get_attr(el, "default_text")
        if text:
            chunks.append(str(text))
    return " ".join(chunks).upper()


def _infer_page_type(slide, index: int, total: int) -> Tuple[str, str]:
    """
    推断单页的版式类型（type 标签）与适用场景，供 AI 按内容挑选版式页。

    规则（按优先级）：
        1. 首页 → 封面；
        2. 末页且含致谢类文字 → 结束页；
        3. 含目录类文字 → 目录页；
        4. 含总结类文字 → 小结页；
        5. 含互动类文字 → 互动页；
        6. 图片与文字并存 → 图文页；
        7. 其余 → 内容页（小节页由 AI 结合内容自行选用）。

    参数：
        slide: 幻灯片记录（SlideRecord 或 dict）。
        index (int): 页序号（从 0 开始）。
        total (int): 总页数。

    返回值：
        Tuple[str, str]: (type 标签, 适用场景描述)。
    """
    texts = _slide_texts(slide)
    # 1. 首页固定为封面（标题/副标题/演讲人信息页）
    if index == 0:
        return _PAGE_TYPE_SCENARIO["cover"]
    # 2. 末页且含致谢类文字 → 结束页
    if index == total - 1 and any(k in texts for k in _ENDING_KEYWORDS):
        return _PAGE_TYPE_SCENARIO["ending"]
    # 3~5. 按正文关键词归类（目录/小结/互动）
    if any(k in texts for k in _TOC_KEYWORDS):
        return _PAGE_TYPE_SCENARIO["toc"]
    if any(k in texts for k in _SUMMARY_KEYWORDS):
        return _PAGE_TYPE_SCENARIO["summary"]
    if any(k in texts for k in _INTERACT_KEYWORDS):
        return _PAGE_TYPE_SCENARIO["interact"]
    # 6. 图片与文字并存 → 图文页（图片为主、文字为辅）
    has_picture = any(
        (get_attr(el, "type") == "picture" or get_attr(el, "image_ref"))
        for el in (slide.elements if not isinstance(slide, dict) else slide.get("elements") or []))
    has_text = any(get_attr(el, "default_text")
                   for el in (slide.elements if not isinstance(slide, dict)
                              else slide.get("elements") or []))
    if has_picture and has_text:
        return _PAGE_TYPE_SCENARIO["graphic"]
    # 7. 默认内容页
    return _PAGE_TYPE_SCENARIO["content"]


def _placeholder_map(slide) -> Dict[str, str]:
    """
    为该页可编辑文本元素分配占位符（【标题】/【副标题】/【正文】）。

    说明：
        具体规则由 placeholders.assign_placeholders 实现（唯一实现），
        本函数只是本模块的取用入口；SKILL.md 生成侧调用同一函数，
        保证「规格 JSON 的 default_text」与「SKILL.md 占位示例」一致。

    参数：
        slide: 幻灯片记录（SlideRecord 或 dict）。

    返回值：
        Dict[str, str]: 元素 id -> 占位符文本的映射。
    """
    return assign_placeholders(slide)


def build_layout_spec(blueprint: Blueprint, allow_expand: bool = False) -> Dict:
    """
    【数据增强】构建写盘用的 layout_spec.json 字典。

    定位：
        解决 AI 复刻源模板时的两大问题：
            1. 内容隔离：把可编辑文本元素的 default_text 替换为【占位符】，
               防止 AI 把源模板示例文字照搬进新 PPT；
            2. 版式页索引：为每页补充 page_type（封面/目录/图文页等）与
               scenario（适用场景），让 AI 按新内容挑选最合适的版式页，
               而不是机械复刻源模板页数。
        模式一拓展（allow_expand=True 时额外）：
            3. 受控弹性：对可编辑文本元素做启发式检测，标注「可扩展容器」
               （expandable / item_count / item_step / max_items），
               允许 AI 按内容密度动态增删条目（由配套脚本确定性执行）。

    说明：
        本函数仅在生成 Skill 时对「副本数据」做增强，不改动原 Blueprint；
        版式判定与容器检测均基于清空前的原文（先检测后清空），保证归类准确；
        可扩展容器检测必须在占位符替换之前执行（依赖原文行数/行长度）。

    参数：
        blueprint (Blueprint): 模板蓝图。
        allow_expand (bool): 是否开启受控弹性（动态改版式）——标注可扩展
            容器并在规格中给出容量信息。默认 False（完全锁定版式）。

    返回值：
        dict: 增强后的布局规格字典（可直接 json.dumps 写盘）。
    """
    # 基于蓝图序列化结果操作（to_dict 已剔除 None/空容器）
    data = blueprint.to_dict()
    slides = data.get("slides") or []
    total = len(slides)
    for index, slide in enumerate(slides):
        # 0. 受控弹性：可扩展容器检测（必须在占位符替换之前，用原文判断）
        if allow_expand:
            detect_expandable_containers(slide)
        # 1. 版式页索引：type + scenario（基于原文判定）
        page_type, scenario = _infer_page_type(slide, index, total)
        slide["page_type"] = page_type
        slide["scenario"] = scenario
        # 2. 内容隔离：可编辑文本元素 default_text → 占位符
        placeholders = _placeholder_map(slide)
        for el in slide.get("elements") or []:
            if el.get("is_editable", True) and "default_text" in el:
                el["default_text"] = placeholders.get(el.get("id"), PLACEHOLDER_BODY)
    # 3. 全局说明：解释数据增强语义，避免 AI 误读占位符
    meta = data.setdefault("meta", {})
    meta["note"] = (
        "内容隔离说明：本规格中所有可编辑文本元素的 default_text 已被替换为"
        "【标题】/【副标题】/【正文】占位符，仅标示该位置应填入的新内容角色；"
        "严禁照搬源模板或本文件中的任何示例文字，新 PPT 文本只能来自用户提供的"
        "说课稿/主题。每页 page_type 为版式类型标签，scenario 为该版式的适用场景，"
        "AI 应根据新内容从版式池中挑选合适的页面（可复用、可跳过），"
        "页数由内容决定，不机械复刻源模板页数。"
    )
    if allow_expand:
        meta["note"] += (
            " 受控弹性（动态改版式）说明：标注了 expandable: true 的文本元素为"
            "可扩展容器，AI 可在其内容清单中提供多于 item_count 的条目数组，"
            "由 scripts/extend_layout.py 确定性执行「复制条目 + 样式克隆」完成扩展；"
            "条目数不得超过 max_items；除可扩展容器外，其余元素（含风格 DNA）"
            "一律不允许增删改。"
        )
    return data


def _skill_folder_name(template_name: str, web: bool = False) -> str:
    """
    按「模板名 + 世代后缀」规则生成 Skill 文件夹名。

    规则：
        - 直接 PPT 制作 Skill（模式一）    → <模板名>.skill
        - 网页版 Skill（模式二）           → <模板名>.web.skill
        - 美学创作 Skill（模式一扩展）     → <语料名>.aesthetic.skill（由
          aesthetic_engine 生成，同属本命名约定）

    为什么必须区分：
        两种 Skill 的产物**互斥但目录骨架同名**（都有 SKILL.md / scripts /
        assets / references），早期实现让二者共用 `<模板名>.skill`，于是为同一
        模板先生成直接 Skill、后生成网页版 Skill 时，SKILL.md 被覆盖、而旧的
        scripts/build_pptx.py + validate.py 残留下来，形成"两代混装"的
        Skill 文件夹（实测已发生）。加后缀后各自独立，互不覆盖。

    参数：
        template_name (str): 模板名（不含扩展名）。
        web (bool): 是否为网页版 Skill。默认 False（直接 PPT 制作 Skill）。

    返回值：
        str: Skill 文件夹名，如“扶悦佳 公正司法pptx.skill”或
            “扶悦佳 公正司法pptx.web.skill”。
    """
    return f"{template_name}{'.web' if web else ''}.skill"


def _prune_other_generation_scripts(skill_dir: Path, web: bool) -> List[str]:
    """
    清理目标 Skill 目录中**另一世代遗留**的配套脚本，避免两代混装。

    背景：
        既有用户的 Skill 目录可能是"混装"状态（见 _skill_folder_name 说明）。
        本函数在写盘前把不属于本次世代的脚本删掉，使目录内部自洽。
        只删除本程序自己生成的那几个脚本文件名，不动用户内容与素材。

    参数：
        skill_dir (Path): Skill 文件夹。
        web (bool): 本次生成的是否为网页版 Skill。

    返回值：
        List[str]: 被清理的文件名列表（供统计与提示）。
    """
    stale = (["build_pptx.py", "validate.py", "extend_layout.py"] if web
             else ["validate_web.py"])
    removed: List[str] = []
    for name in stale:
        target = skill_dir / "scripts" / name
        if target.is_file():
            try:
                target.unlink()
                removed.append(name)
            except OSError:
                # 文件被占用时跳过（不影响本次生成）
                pass
    return removed


def _stat_skill(skill_dir: Path, web_skill: bool = False) -> Dict:
    """
    汇总单个 Skill 文件夹的产物统计信息。

    参数：
        skill_dir (Path): Skill 文件夹路径。
        web_skill (bool): 是否为网页版 Skill。True 时校验对象为
            scripts/validate_web.py（网页版不含 build_pptx.py / validate.py），
            False 时校验旧版骨架/校验脚本。默认 False。

    返回值：
        dict: 统计信息（文件是否齐全 / 各文件大小 / 页面截图数等）。
    """
    files = {
        "SKILL.md": skill_dir / "SKILL.md",
        "template.pptx": skill_dir / "assets" / "template.pptx",
        "asset_map.json": skill_dir / "assets" / "asset_map.json",
        "layout_spec.json": skill_dir / "references" / "layout_spec.json",
        "template_contract.json": skill_dir / "references" / "template_contract.json",
        "analysis_report.md": skill_dir / "references" / "analysis_report.md",
    }
    if web_skill:
        # 网页版 Skill 的配套自检脚本与安全 HTML 模板（html_template 是其起始骨架）
        files["validate_web.py"] = skill_dir / "scripts" / "validate_web.py"
        files["html_template.html"] = skill_dir / "references" / "html_template.html"
    else:
        # 旧版 Skill 的骨架/校验脚本（网页版不存在这两份文件）
        files["build_pptx.py"] = skill_dir / "scripts" / "build_pptx.py"
        files["validate.py"] = skill_dir / "scripts" / "validate.py"
    sizes = {}
    for key, path in files.items():
        sizes[key] = path.stat().st_size if path.exists() else 0
    # 可选产物：受控弹性（动态改版式）开启时的容器扩展脚本（不计入 all_ok）
    expand_script = skill_dir / "scripts" / "extend_layout.py"
    sizes["extend_layout.py"] = expand_script.stat().st_size if expand_script.exists() else 0
    # 页面截图统计：references/pages/*.png（多模态参考素材）
    pages_dir = skill_dir / "references" / "pages"
    page_files = sorted(pages_dir.glob("*.png")) if pages_dir.exists() else []
    return {
        "skill_dir": str(skill_dir),
        "all_ok": all(p.exists() and p.stat().st_size > 0 for p in files.values()),
        "sizes": sizes,
        "asset_count": len(_read_asset_count(skill_dir)),
        "page_count": len(page_files),
        "page_files": [str(p) for p in page_files],
    }


def _read_asset_count(skill_dir: Path) -> Dict:
    """
    读取 Skill 内 asset_map.json 的素材条目数（供统计展示）。

    参数：
        skill_dir (Path): Skill 文件夹路径。

    返回值：
        dict: 素材映射字典（key 为素材键）；文件缺失返回空字典。
    """
    map_path = skill_dir / "assets" / "asset_map.json"
    if not map_path.exists():
        return {}
    try:
        data = json.loads(map_path.read_text(encoding="utf-8"))
        return data.get("assets") or {}
    except Exception:
        return {}


def _build_asset_map(blueprint: Blueprint) -> Dict:
    """
    从蓝图构建「素材使用映射」：每个素材 → 出现的页/元素/位置/尺寸/类型。

    规则：
        遍历每页元素，凡带 image_ref / media_ref 的即收集一条使用记录，
        记录其所在页、元素 ID、名称、素材类型与几何位置（px）。
        同一素材在多个位置使用时，used_in 列表会包含多条。

    参数：
        blueprint (Blueprint): 模板蓝图。

    返回值：
        dict: 素材映射结构 {assets: {素材键: {kind/file/used_in:[...]}}}。
    """
    global_assets = blueprint.global_assets or {}
    assets_map: Dict = {}
    for slide in blueprint.slides:
        for el in slide.elements:
            # 元素通过 image_ref / media_ref 指向 global_assets 中的素材键
            ref = get_attr(el, "image_ref") or get_attr(el, "media_ref")
            if not ref:
                continue
            kind = get_attr(el, "media_kind") or "image"
            geom = get_attr(el, "geom") or {}
            # 使用记录：页 / 元素 / 位置（px）
            use = {
                "page": slide.slide_id,
                "element_id": get_attr(el, "id"),
                "element_name": get_attr(el, "name"),
                "kind": kind,
                "x": get_attr(geom, "x"),
                "y": get_attr(geom, "y"),
                "width": get_attr(geom, "width"),
                "height": get_attr(geom, "height"),
            }
            # 素材条目（首次出现时创建），追加使用位置
            entry = assets_map.setdefault(ref, {
                "kind": kind,
                "file": global_assets.get(ref),
                "used_in": [],
            })
            entry["used_in"].append(use)
    return {
        "note": "file 为相对 Skill 根目录的路径（Base64 内嵌时以 data: 开头）；"
                "used_in 列出每个素材在源 PPT 中出现的页/元素/位置/尺寸。",
        "assets": assets_map,
    }


def _copy_assets(parsed_dir: Optional[Path], dst_assets: Path) -> None:
    """
    将解析产物中的素材实体目录（assets/）整体复制到 Skill 的 assets/。

    说明：
        解析时素材按 images / videos / audios / icons 子目录导出，
        global_assets 中记录的相对路径（assets/<子目录>/<文件>）在
        Skill 内同样成立，故直接整树复制即可保持路径一致。

    参数：
        parsed_dir (Optional[Path]): 解析产物目录（ppt-parser/<模板名>）。
        dst_assets (Path): Skill 的 assets 目录。
    """
    if parsed_dir is None:
        return
    src = parsed_dir / "assets"
    if src.exists():
        # 整树复制（覆盖式），保留素材相对路径
        shutil.copytree(src, dst_assets, dirs_exist_ok=True)


def _copy_report(parsed_dir: Optional[Path], dst_references: Path) -> None:
    """
    将解析产物中的分析报告（*.report.md）复制为 references/analysis_report.md。

    参数：
        parsed_dir (Optional[Path]): 解析产物目录（ppt-parser/<模板名>）。
        dst_references (Path): Skill 的 references 目录。
    """
    if parsed_dir is None:
        return
    # 分析报告命名规则：<模板名>.report.md
    candidates = sorted(parsed_dir.glob("*.report.md"))
    if candidates:
        shutil.copy2(candidates[0], dst_references / "analysis_report.md")


def generate_skill(blueprint: Blueprint, template_pptx: str, out_root: str,
                   parsed_dir: Optional[str] = None,
                   export_pages: bool = True,
                   allow_expand: bool = False) -> Dict:
    """
    【模块核心 API】根据蓝图生成 Skill 文件夹（风格复刻指导）。

    流程：
        1. 在 out_root 下创建 <模板名>.skill 目录及 scripts / assets / references 子目录
           （并清理该目录中网页版 Skill 遗留的脚本，避免两代混装）；
        2. 调用 build_skill_md() 生成 SKILL.md 风格复刻指南；
        3. 调用 build_pptx_script() / build_validate_script() 生成配套脚本；
           若 allow_expand 为 True，额外生成 scripts/extend_layout.py（容器扩展脚本）；
        4. 复制原始模板到 assets/template.pptx（作风格参考）；
        5. 复制解析产物中的素材实体（assets/）与分析报告（*.report.md）；
        6. 生成 assets/asset_map.json（素材 → 页/元素/位置映射）；
        7. 将蓝图全量 JSON 经 build_layout_spec() 增强后写入
           references/layout_spec.json（内容隔离 + 版式页索引 +
           受控弹性标注，后者仅在 allow_expand 时生效）；
        8. 若 export_pages 为 True，调用 WPS COM 将源 PPT 每页导出为 PNG，
           存放于 references/pages/（多模态参考；失败降级跳过并记录警告）。

    参数：
        blueprint (Blueprint): 模板蓝图（parser 模块解析产物）。
        template_pptx (str): 原始模板 PPTX 文件路径（复制进 assets 作风格参考）。
        out_root (str): Skill 输出根目录（每个 Skill 在其下建独立文件夹）。
        parsed_dir (Optional[str]): 解析产物目录（ppt-parser/<模板名>），
            用于复制素材实体与分析报告；为 None 时跳过这两项。
        export_pages (bool): 是否导出源 PPT 每页 PNG 到 references/pages/。
            默认 True；本机无 WPS/PowerPoint 时自动降级（跳过并记录警告），
            不影响 Skill 其余产物生成。
        allow_expand (bool): 模式一拓展「受控弹性（动态改版式）」开关。
            True 时对可扩展容器（要点列表等）做启发式标注并生成配套的
            scripts/extend_layout.py，允许 AI 按内容动态增删条目；
            False 时版式完全锁定（仅文本内容替换）。默认 False。

    返回值：
        dict: 统计信息（Skill 文件夹路径 / 文件是否齐全 / 各文件大小 /
              pages 截图数 / 导出警告等）。
    """
    # 1. 确定 Skill 文件夹名与目录骨架
    template_name = (blueprint.meta.template_name if blueprint.meta
                     and blueprint.meta.template_name else Path(template_pptx).stem)
    out_root = Path(out_root)
    skill_dir = out_root / _skill_folder_name(template_name)
    scripts_dir = skill_dir / "scripts"
    assets_dir = skill_dir / "assets"
    refs_dir = skill_dir / "references"
    scripts_dir.mkdir(parents=True, exist_ok=True)
    assets_dir.mkdir(parents=True, exist_ok=True)
    refs_dir.mkdir(parents=True, exist_ok=True)
    # 1.1 清理同目录里网页版遗留的脚本（历史上两代共用同一文件夹，会混装）
    pruned = _prune_other_generation_scripts(skill_dir, web=False)

    # 2. 生成 SKILL.md 风格复刻指南（skill_md 模块组装文本，此处负责写盘）
    #    受控弹性开启时，SKILL.md 会追加「动态改版式（容器扩展）」章节
    (skill_dir / "SKILL.md").write_text(
        build_skill_md(blueprint, template_name, allow_expand), encoding="utf-8")

    # 3. 生成配套骨架 / 校验脚本（scripts 模块组装源码，此处负责写盘）
    (scripts_dir / "build_pptx.py").write_text(
        build_pptx_script(template_name), encoding="utf-8")
    (scripts_dir / "validate.py").write_text(
        build_validate_script(template_name), encoding="utf-8")
    write_visual_grammar_references(refs_dir, scripts_dir)
    # 受控弹性（动态改版式）：额外生成容器扩展脚本，供 AI 按内容增删条目
    if allow_expand:
        (scripts_dir / "extend_layout.py").write_text(
            build_extend_layout_script(template_name), encoding="utf-8")

    # 4. 复制原始模板文件（作风格参考；AI 从零构建，不依赖它填充）
    shutil.copy2(template_pptx, assets_dir / "template.pptx")

    # 5. 复制素材实体与分析报告（来自解析产物目录，若提供）
    parsed = Path(parsed_dir) if parsed_dir else None
    _copy_assets(parsed, assets_dir)
    _copy_report(parsed, refs_dir)

    # 6. 生成素材使用映射（素材 → 页/元素/位置/尺寸）
    (assets_dir / "asset_map.json").write_text(
        json.dumps(_build_asset_map(blueprint), ensure_ascii=False, indent=2),
        encoding="utf-8")

    # 7. 写入详细布局规格：蓝图经数据增强（内容隔离 + 版式页索引 + 受控弹性标注）
    (refs_dir / "layout_spec.json").write_text(
        json.dumps(build_layout_spec(blueprint, allow_expand), ensure_ascii=False, indent=2),
        encoding="utf-8")
    (refs_dir / "template_contract.json").write_text(
        json.dumps(build_template_contract(blueprint), ensure_ascii=False, indent=2),
        encoding="utf-8")

    # 8. 导出源 PPT 每页 PNG（多模态参考素材；失败降级，不影响其余产物）
    pages_warning = ""
    if export_pages:
        try:
            # 延迟导入：pptx_render 依赖 win32com/pywinauto，仅在需要时加载
            from .pptx_render import export_pages_to_png
            export_pages_to_png(template_pptx, str(refs_dir / "pages"))
        except Exception as exc:
            # 导出失败（无 WPS/PowerPoint 或环境异常）：跳过并记录警告，
            # SKILL.md 的多模态说明会让 AI 在无图时跳过并告知用户
            pages_warning = str(exc)

    stat = _stat_skill(skill_dir)
    stat["pages_warning"] = pages_warning
    # 本次清理掉的其他世代遗留脚本（非空表示该目录此前处于两代混装状态）
    stat["pruned_scripts"] = pruned
    return stat


def generate_skill_from_pptx(pptx_path: str, out_root: str) -> Dict:
    """
    便捷 API：直接解析 PPTX 并生成 Skill（内部调用 parser.parse_pptx）。

    说明：
        该入口未提供解析产物目录（parsed_dir），故素材实体与分析报告
        不会复制进 Skill（素材以 Base64 内嵌于蓝图，asset_map 仍会生成）。

    参数：
        pptx_path (str): 模板 PPTX 文件路径。
        out_root (str): Skill 输出根目录。

    返回值：
        dict: 统计信息（同 generate_skill）。
    """
    # 调用 parser 模块的 parse_pptx 解析模板（out_dir=None 时媒体以 Base64 内嵌）
    blueprint = parse_pptx(pptx_path)
    return generate_skill(blueprint, pptx_path, out_root)


def _copy_preview_css(dst_assets: Path) -> None:
    """
    将内置 dom-to-pptx 预览样式（animations.css / transitions.css）复制进
    Skill 的 assets/dom-to-pptx/（供 AI 在浏览器预览动画/切换效果）。

    说明：
        预览样式仅用于浏览器内预览；实际转换时由程序自动注入转换引擎，
        不依赖这两个 CSS 文件。

    参数：
        dst_assets (Path): Skill 的 assets 目录。
    """
    from ..web_converter import engine
    src_dir = engine._VENDOR_DIR  # 内置 dom-to-pptx 发行目录
    dst_dir = dst_assets / "dom-to-pptx"
    dst_dir.mkdir(parents=True, exist_ok=True)
    for name in ("animations.css", "transitions.css"):
        src = src_dir / name
        if src.is_file():
            shutil.copy2(src, dst_dir / name)


def generate_web_skill(blueprint: Blueprint, template_pptx: str, out_root: str,
                       parsed_dir: Optional[str] = None,
                       export_pages: bool = True,
                       allow_animation: bool = True,
                       user_script: Optional[str] = None) -> Dict:
    """
    【模块核心 API】生成「网页版 Skill」文件夹（新方案：网页为桥 · 程序转 PPT）。

    定位：
        与旧版 Skill（指导 AI 直接产出 PPTX）不同，网页版 Skill 指导 AI
        **制作网页版 PPT**（index.html + assets/），用户再把网页交给本程序
        的 web_converter 模块，用 dom-to-pptx 转换为原生可编辑的 PPTX。
        目录结构（**独立命名 `.web.skill`，不与模式一的 `.skill` 混装**）：

            <模板名>.web.skill/
            ├── SKILL.md                    # 网页制作指南（硬性转换规范 + 动画开关）
            ├── scripts/
            │   └── validate_web.py         # 网页自检脚本（AI 制作完网页后运行）
            ├── assets/
            │   ├── images/ videos/ audios/ icons/   # 源 PPT 提取素材
            │   ├── dom-to-pptx/                    # 预览动画/切换样式（可选）
            │   ├── template.pptx           # 原始模板（风格参考）
            │   └── asset_map.json          # 素材使用映射
            └── references/
                ├── html_template.html      # 安全 HTML 模板（起始骨架）
                ├── layout_spec.json        # 蓝图（版式类型/场景标签/容量约束）
                ├── template_contract.json  # 固定骨架 + 唯一可填内容槽位
                ├── analysis_report.md      # 逐页逐元素分析报告
                ├── user_script.md          # 用户原稿/灵感（唯一内容来源，可选）
                └── pages/                  # 源 PPT 每页 PNG 截图

    流程：
        1. 创建目录骨架；
        2. 写 SKILL.md（build_web_skill_md，含动画开关与内容来源章节）；
        3. 写 scripts/validate_web.py（build_validate_web_script）；
        4. 复制 template.pptx 与解析产物素材/分析报告；
        5. 写 assets/asset_map.json 与 references/layout_spec.json；
        6. 若 export_pages，**先**导出源 PPT 每页 PNG 到 references/pages/；
        7. 写 SKILL.md 同级 layout_skeleton.html（逐页版式骨架）——
           它要按源页截图采样组合区域的底色与文字色，故必须在第 6 步之后；
        8. 写 references/html_template.html（安全模板）并复制预览 CSS；
        9. 若提供 user_script，写入 references/user_script.md。

    ⚠️ 第 6 步与第 7 步的顺序不能颠倒（实测踩到）：骨架的底色/文字色采样
       依赖 references/pages/ 里的源页截图。若先建骨架再导出截图，则只有
       "上一轮遗留的旧截图"可采——首次生成（或目录被删后重新生成）时一张都采不到，
       表现为封面红底带等区域**静默丢失底色**、文字色回落成默认深灰。
       截图为可选增强（无 WPS/PowerPoint 时导出失败会降级），失败时骨架照常生成，
       只是不带采样色，此时由 SKILL.md 提示 AI 以源页截图为准。

    参数：
        blueprint (Blueprint): 模板蓝图（parser 模块解析产物）。
        template_pptx (str): 原始模板 PPTX 文件路径（复制进 assets 作风格参考）。
        out_root (str): Skill 输出根目录（每个 Skill 在其下建独立文件夹）。
        parsed_dir (Optional[str]): 解析产物目录（ppt-parser/<模板名>），
            用于复制素材实体与分析报告；为 None 时跳过这两项。
        export_pages (bool): 是否导出源 PPT 每页 PNG 到 references/pages/。
            默认 True；本机无 WPS/PowerPoint 时自动降级（跳过并记录警告）。
        allow_animation (bool): 是否允许 AI 制作动画/切换。
            True 时 SKILL.md 给出白名单动画 class；False 时整段禁止动画。
            默认 True。
        user_script (Optional[str]): 用户原稿/灵感文本。提供时写入
            references/user_script.md 并作为 SKILL.md 的唯一内容来源；
            为 None 时不写该文件。

    返回值：
        dict: 统计信息（Skill 文件夹路径 / 文件是否齐全 / 各文件大小 /
              pages 截图数 / 是否含原稿 / 导出警告等）。
    """
    # 1. 目录骨架（网页版独立命名：<模板名>.web.skill，避免与直接 Skill 互相覆盖）
    template_name = (blueprint.meta.template_name if blueprint.meta
                     and blueprint.meta.template_name else Path(template_pptx).stem)
    out_root = Path(out_root)
    skill_dir = out_root / _skill_folder_name(template_name, web=True)
    scripts_dir = skill_dir / "scripts"
    assets_dir = skill_dir / "assets"
    refs_dir = skill_dir / "references"
    scripts_dir.mkdir(parents=True, exist_ok=True)
    assets_dir.mkdir(parents=True, exist_ok=True)
    refs_dir.mkdir(parents=True, exist_ok=True)
    # 1.1 清理同目录里直接 Skill 遗留的脚本（历史上两代共用同一文件夹，会混装）
    pruned = _prune_other_generation_scripts(skill_dir, web=True)

    # 2. SKILL.md（网页制作指南）：内容来源章节随是否有原稿而变化
    (skill_dir / "SKILL.md").write_text(
        build_web_skill_md(blueprint, template_name,
                           allow_animation=allow_animation,
                           has_user_script=bool(user_script)),
        encoding="utf-8")

    # 3. 网页自检脚本（AI 制作完网页后运行，静态检查转换约束）
    (scripts_dir / "validate_web.py").write_text(
        build_validate_web_script(template_name), encoding="utf-8")
    write_visual_grammar_references(refs_dir, scripts_dir)

    # 4. 复制原始模板 + 解析产物素材/分析报告（作风格参考）
    shutil.copy2(template_pptx, assets_dir / "template.pptx")
    parsed = Path(parsed_dir) if parsed_dir else None
    _copy_assets(parsed, assets_dir)
    _copy_report(parsed, refs_dir)

    # 5. 素材映射 + 蓝图（内容隔离 + 版式页索引）
    (assets_dir / "asset_map.json").write_text(
        json.dumps(_build_asset_map(blueprint), ensure_ascii=False, indent=2),
        encoding="utf-8")
    (refs_dir / "layout_spec.json").write_text(
        json.dumps(build_layout_spec(blueprint, allow_expand=False),
                   ensure_ascii=False, indent=2),
        encoding="utf-8")
    # 5.1 模板合同：把固定设计与可填内容槽位分离，供外部 AI 严格执行。
    # 该文件与 layout_spec 并存：后者保留完整解析细节，前者面向生成/验收。
    (refs_dir / "template_contract.json").write_text(
        json.dumps(build_template_contract(blueprint), ensure_ascii=False, indent=2),
        encoding="utf-8")

    # 5.2 源页截图（**必须在骨架之前**）：骨架的组合区域底色/文字色采样要读它。
    #     顺序颠倒过（先建骨架后导出截图），后果是首次生成时一张都采不到，
    #     封面红底带静默丢失、文字色回落成深灰，且不报任何错——很难发现。
    pages_warning = ""
    if export_pages:
        try:
            # 延迟导入：pptx_render 依赖 win32com/pywinauto，仅在需要时加载
            from .pptx_render import export_pages_to_png
            export_pages_to_png(template_pptx, str(refs_dir / "pages"))
        except Exception as exc:
            pages_warning = str(exc)

    # 5.3 逐页版式骨架（等价于模式一的 build_pptx 骨架）：
    #     把源模板每页的元素按真实坐标换算成绝对定位 HTML，AI 必须以此为起点
    #     逐页复刻，只换文字与素材、不得重排结构。此前网页版 Skill 没有这份骨架，
    #     导致 AI 自行设计版式，成品全片一个味道、与参考 PPT 严重不符。
    #     放在 Skill 根目录（与 SKILL.md 同级）而非 references/：这样骨架里的
    #     `assets/images/...` 图片路径能原地打开就正常显示，AI 把它复制成工程里的
    #     index.html 时路径也无需改动。
    from .web_skeleton import build_layout_skeleton_html, skeleton_stats
    spec_for_skeleton = build_layout_spec(blueprint, allow_expand=False)
    skeleton_html = build_layout_skeleton_html(
        spec_for_skeleton, allow_animation=allow_animation,
        pages_dir=str(refs_dir / "pages"))
    (skill_dir / "layout_skeleton.html").write_text(skeleton_html, encoding="utf-8")
    skeleton_stat = skeleton_stats(skeleton_html)

    # 6. 安全 HTML 模板（起始骨架）+ 预览 CSS（浏览器内预览动画/切换）
    from ..web_converter import safe_template
    (refs_dir / "html_template.html").write_text(
        safe_template.SAFE_HTML_TEMPLATE, encoding="utf-8")
    _copy_preview_css(assets_dir)

    # 7. 用户原稿/灵感（可选）：写入 references/user_script.md 并保留原样
    if user_script and user_script.strip():
        (refs_dir / "user_script.md").write_text(
            user_script.strip() + "\n", encoding="utf-8")

    # 9. 统计（网页版 Skill：校验 validate_web.py / html_template.html 等产物）
    stat = _stat_skill(skill_dir, web_skill=True)
    stat["pages_warning"] = pages_warning
    stat["has_user_script"] = bool(user_script and user_script.strip())
    stat["allow_animation"] = allow_animation
    stat["web_skill"] = True
    # 逐页版式骨架的规模（页数 / 元素数）：供报告与回归测试核对
    stat["skeleton_slides"] = skeleton_stat["slides"]
    stat["skeleton_elements"] = skeleton_stat["elements"]
    # 本次清理掉的其他世代遗留脚本（非空表示该目录此前处于两代混装状态）
    stat["pruned_scripts"] = pruned
    return stat


def generate_web_skill_from_pptx(pptx_path: str, out_root: str,
                                 allow_animation: bool = True,
                                 user_script: Optional[str] = None,
                                 export_pages: bool = True) -> Dict:
    """
    便捷 API：直接解析 PPTX 并生成网页版 Skill（内部调用 parser.parse_pptx）。

    说明：
        该入口未提供解析产物目录（parsed_dir），故素材实体与分析报告
        不会复制进 Skill（素材以 Base64 内嵌于蓝图，asset_map 仍会生成）。

    参数：
        pptx_path (str): 模板 PPTX 文件路径。
        out_root (str): Skill 输出根目录。
        allow_animation (bool): 是否允许 AI 制作动画（默认 True）。
        user_script (Optional[str]): 用户原稿/灵感文本（默认 None）。
        export_pages (bool): 是否导出源 PPT 每页 PNG（默认 True）。

    返回值：
        dict: 统计信息（同 generate_web_skill）。
    """
    blueprint = parse_pptx(pptx_path)
    return generate_web_skill(blueprint, pptx_path, out_root,
                              export_pages=export_pages,
                              allow_animation=allow_animation,
                              user_script=user_script)
