# -*- coding: utf-8 -*-
"""
workflow.py —— 用户层面「接收 → 分析 → 输出 Skill」编排模块

功能：
    对外提供用户层面的处理编排 API process_ppt_to_skill()：
        给定一份用户 PPT，依次完成：
            1. 解析：调用 src/parser.parse_pptx 解析出蓝图 Blueprint，
               媒体实体文件导出到 ppt-parser/<模板名>/assets 子目录；
            2. 落盘：保存蓝图 JSON 与逐元素分析报告 Markdown；
            3. 生成：调用 src/skill_generator.generate_skill 输出
               一份完整 Skill 到 skills/<模板名>.skill（含页面截图 PNG）。
    该 API 是 main.py 与 runTest 共同调用的核心业务接口。

说明：
    本模块只提供编排 API，不承载用户交互（交互见 main.py）；
    流程跑通测试见 runTest/ppt_workflow_runTest.py。
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict, Optional

# 复用 parser 模块的解析、保存与报告生成 API
from ..parser.parser import get_default_output_dir, parse_pptx, save_blueprint
from ..parser.reporter import generate_report
# 复用 skill_generator 模块的 Skill 生成 API
from ..skill_generator.generator import generate_skill, generate_web_skill
# 复用输入接收 API（本模块内）
from .input_selector import validate_pptx_path


def get_default_skill_output_dir() -> Path:
    """
    计算 Skill 的默认输出根目录（后期可允许用户通过界面覆盖）。

    规则：
        - 打包环境（PyInstaller 等，sys.frozen 为 True）：取可执行文件所在
          目录下的 skills，即“软件安装路径/skills”；
        - 开发环境：取项目根目录下的 skills（本文件位于
          src/ppt_workflow/workflow.py，向上三级即为项目根目录）。

    返回值：
        Path: Skill 默认输出根目录（不存在时由调用方负责创建）。
    """
    if getattr(sys, "frozen", False):
        # 打包后的 exe 所在目录
        base_dir = Path(sys.executable).resolve().parent
    else:
        # 开发环境：src/ppt_workflow/workflow.py -> 项目根目录
        base_dir = Path(__file__).resolve().parent.parent.parent
    return base_dir / "skills"


def process_ppt_to_skill(pptx_path: str,
                         out_root: Optional[str] = None,
                         parsed_root: Optional[str] = None,
                         export_pages: bool = True,
                         allow_expand: bool = False) -> Dict:
    """
    【模块核心 API】用户层面编排：单份 PPT → 分析 → 输出 Skill。

    流程：
        1. 校验输入路径（复用 input_selector 的路径校验）；
        2. 确定解析产物目录（默认 ppt-parser）与 Skill 输出目录（默认 skills）；
        3. 为该 PPT 创建独立解析文件夹 <parsed_root>/<模板名>；
        4. 调用 parse_pptx() 解析蓝图，媒体实体导出到该文件夹 assets 子目录；
        5. 调用 save_blueprint() 保存蓝图 JSON；
        6. 调用 generate_report() 生成逐元素分析报告 MD；
        7. 调用 generate_skill() 生成完整 Skill（含素材实体复制与页面 PNG 导出）；
           allow_expand 开启时，额外为 Skill 标注可扩展容器并生成扩展脚本。

    参数：
        pptx_path (str): 用户 PPT 文件路径。
        out_root (Optional[str]): Skill 输出根目录；为 None 时取默认值
            （开发环境为项目根/skills，打包环境为安装路径/skills）。
        parsed_root (Optional[str]): 解析产物根目录；为 None 时取默认值
            （开发环境为项目根/ppt-parser，打包环境为安装路径/ppt-parser）。
        export_pages (bool): 是否导出源 PPT 每页 PNG 到 Skill 的
            references/pages/；默认 True，失败时 Skill 生成自动降级跳过。
        allow_expand (bool): 模式一拓展「受控弹性（动态改版式）」开关。
            True 时允许 AI 对要点列表等可扩展容器按内容增删条目（由配套
            脚本确定性执行），False 时版式完全锁定（仅文本替换）。默认 False。

    返回值：
        dict: 处理结果汇总（PPT 路径 / 模板名 / 页数 / 解析目录 /
              Skill 目录 / 页面截图数 / 导出警告 / 是否开启动态改版式等）。
    """
    # 1. 校验输入路径（不合法直接抛 ValueError，由调用方提示用户）
    path = validate_pptx_path(Path(pptx_path))
    # 2. 确定两个输出根目录（未指定时取默认值）
    parsed_root = Path(parsed_root) if parsed_root else get_default_output_dir()
    out_root = Path(out_root) if out_root else get_default_skill_output_dir()
    parsed_root.mkdir(parents=True, exist_ok=True)
    out_root.mkdir(parents=True, exist_ok=True)

    # 3. 每个 PPT 一个独立解析文件夹（模板名命名），并归位结果文件
    ppt_dir = parsed_root / path.stem
    ppt_dir.mkdir(parents=True, exist_ok=True)

    # 4. 解析蓝图：媒体实体文件导出到该文件夹的 assets 子目录
    blueprint = parse_pptx(str(path), str(ppt_dir))

    # 5. 保存蓝图 JSON（与模板同名，后缀 .blueprint.json）
    json_path = ppt_dir / f"{path.stem}.blueprint.json"
    save_blueprint(blueprint, str(json_path))

    # 6. 生成逐元素分析报告 MD（与 JSON 同级）
    report_path = ppt_dir / f"{path.stem}.report.md"
    generate_report(blueprint, str(report_path))

    # 7. 生成完整 Skill（复制素材实体/分析报告 + 页面 PNG 导出）
    #    allow_expand 开启时，generate_skill 会标注可扩展容器并生成扩展脚本
    skill_stat = generate_skill(blueprint, str(path), str(out_root),
                                parsed_dir=str(ppt_dir), export_pages=export_pages,
                                allow_expand=allow_expand)

    # 8. 汇总处理结果
    return {
        "pptx": str(path),                                  # 源 PPT 绝对路径
        "name": path.stem,                                  # 模板名
        "pages": len(blueprint.slides),                     # 源 PPT 页数
        "parsed_dir": str(ppt_dir),                         # 解析产物目录
        "skill_dir": skill_stat.get("skill_dir"),           # Skill 输出目录
        "all_ok": skill_stat.get("all_ok"),                 # Skill 结构是否齐全
        "page_count": skill_stat.get("page_count", 0),      # 页面截图数量
        "pages_warning": skill_stat.get("pages_warning"),   # 页面导出警告（如有）
        "allow_expand": allow_expand,                       # 是否开启动态改版式
    }


def process_ppt_to_web_skill(pptx_path: str,
                             out_root: Optional[str] = None,
                             parsed_root: Optional[str] = None,
                             export_pages: bool = True,
                             allow_animation: bool = True,
                             user_script: Optional[str] = None) -> Dict:
    """
    【模块核心 API】用户层面编排：单份 PPT → 分析 → 输出网页版 Skill。

    定位：
        新方案（网页为桥 · 程序转 PPT）的 Skill 生成编排。与
        process_ppt_to_skill 的唯一差异在第 7 步：调用 generate_web_skill
        生成「指导 AI 制作网页」的 Skill（而非指导 AI 直接产出 PPTX）。

    流程：
        1. 校验输入路径；
        2. 确定解析产物目录（默认 ppt-parser）与 Skill 输出目录（默认 skills）；
        3. 为该 PPT 创建独立解析文件夹 <parsed_root>/<模板名>；
        4. 调用 parse_pptx() 解析蓝图，媒体实体导出到该文件夹 assets 子目录；
        5. 调用 save_blueprint() 保存蓝图 JSON；
        6. 调用 generate_report() 生成逐元素分析报告 MD；
        7. 调用 generate_web_skill() 生成网页版 Skill
           （含安全 HTML 模板 / 自检脚本 / 预览 CSS / 页面 PNG 导出）；
           allow_animation 控制 SKILL.md 中动画开关，
           user_script 若提供则写入 references/user_script.md 作为唯一内容来源。

    参数：
        pptx_path (str): 用户 PPT 文件路径。
        out_root (Optional[str]): Skill 输出根目录；为 None 时取默认值
            （开发环境为项目根/skills，打包环境为安装路径/skills）。
        parsed_root (Optional[str]): 解析产物根目录；为 None 时取默认值
            （开发环境为项目根/ppt-parser，打包环境为安装路径/ppt-parser）。
        export_pages (bool): 是否导出源 PPT 每页 PNG 到 Skill 的
            references/pages/；默认 True，失败时 Skill 生成自动降级跳过。
        allow_animation (bool): 是否允许 AI 制作动画/切换。
            True 时 SKILL.md 给出白名单动画 class；False 时整段禁止动画。
            默认 True。
        user_script (Optional[str]): 用户原稿/灵感文本。提供时写入
            references/user_script.md 并作为 SKILL.md 的唯一内容来源；
            为 None 时不写入。

    返回值：
        dict: 处理结果汇总（PPT 路径 / 模板名 / 页数 / 解析目录 /
              Skill 目录 / 页面截图数 / 导出警告 / 是否允许动画 /
              是否含原稿等）。
    """
    # 1. 校验输入路径（不合法直接抛 ValueError，由调用方提示用户）
    path = validate_pptx_path(Path(pptx_path))
    # 2. 确定两个输出根目录（未指定时取默认值）
    parsed_root = Path(parsed_root) if parsed_root else get_default_output_dir()
    out_root = Path(out_root) if out_root else get_default_skill_output_dir()
    parsed_root.mkdir(parents=True, exist_ok=True)
    out_root.mkdir(parents=True, exist_ok=True)

    # 3. 每个 PPT 一个独立解析文件夹（模板名命名），并归位结果文件
    ppt_dir = parsed_root / path.stem
    ppt_dir.mkdir(parents=True, exist_ok=True)

    # 4. 解析蓝图：媒体实体文件导出到该文件夹的 assets 子目录
    blueprint = parse_pptx(str(path), str(ppt_dir))

    # 5. 保存蓝图 JSON（与模板同名，后缀 .blueprint.json）
    json_path = ppt_dir / f"{path.stem}.blueprint.json"
    save_blueprint(blueprint, str(json_path))

    # 6. 生成逐元素分析报告 MD（与 JSON 同级）
    report_path = ppt_dir / f"{path.stem}.report.md"
    generate_report(blueprint, str(report_path))

    # 7. 生成网页版 Skill（安全 HTML 模板 + 自检脚本 + 素材/分析报告 + PNG 导出）
    #    allow_animation 写入 SKILL.md 动画开关；user_script 写入 references/
    skill_stat = generate_web_skill(blueprint, str(path), str(out_root),
                                    parsed_dir=str(ppt_dir),
                                    export_pages=export_pages,
                                    allow_animation=allow_animation,
                                    user_script=user_script)

    # 8. 汇总处理结果
    return {
        "pptx": str(path),                                  # 源 PPT 绝对路径
        "name": path.stem,                                  # 模板名
        "pages": len(blueprint.slides),                     # 源 PPT 页数
        "parsed_dir": str(ppt_dir),                         # 解析产物目录
        "skill_dir": skill_stat.get("skill_dir"),           # Skill 输出目录
        "all_ok": skill_stat.get("all_ok"),                 # Skill 结构是否齐全
        "page_count": skill_stat.get("page_count", 0),      # 页面截图数量
        "pages_warning": skill_stat.get("pages_warning"),   # 页面导出警告（如有）
        "allow_animation": allow_animation,                 # 是否允许 AI 制作动画
        "has_user_script": skill_stat.get("has_user_script", False),  # 是否含原稿
    }
