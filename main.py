# -*- coding: utf-8 -*-
"""
main.py —— 程序入口（用户从此脚本启动整个程序）

功能：
    用户交互式入口，支持两条面向用户的交付路径：
        模式一（直接 PPT Skill）：模板 PPTX → 生成指导 AI 直接制作 .pptx 的 Skill。
            用户把整个 Skill 交给任意 Agent，后续无需回到本项目。
        模式二（网页桥接 Skill）：模板 PPTX → 生成指导 AI 制作网页的 Skill；
            用户可在稍后回到本项目提交网页工程，转换为原生可编辑 PPTX。
    公共交互环节：
        1. 提示用户选择工作模式（模式一 / 模式二）；
        2. 模式一：选择 PPT 输入方式（CLI 粘贴路径 / 图形化文件管理器）
           → 输入模板路径 → 询问是否允许 AI 制作动画
           → 可选粘贴用户原稿/灵感 → 生成网页版 Skill；
        3. 模式二：输入网页工程目录路径 → 转换前扫描 → 转换 → 输出报告。

说明：
    本文件只做最外层业务编排与用户交互，不承载具体算法；
    解析逻辑见 src/parser，Skill 生成见 src/skill_generator，
    网页转 PPT 见 src/web_converter，用户层面接收处理见 src/ppt_workflow。
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# 将项目根目录加入 sys.path（兼容从任意目录以 python main.py 方式启动）
ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

# 用户层面处理模块（输入接收 + 网页版 Skill 生成编排）
from src.ppt_workflow import (
    INPUT_MODE_CLI,
    INPUT_MODE_GUI,
    get_default_skill_output_dir,
    process_ppt_to_skill,
    process_ppt_to_web_skill,
    select_ppt_path,
)
# 网页转 PPT 模块（新方案：AI 制作的网页 -> dom-to-pptx 转 PPT）
from src.web_converter import convert_web_folder, scan_web_folder
from src.aesthetic_engine import (
    DEFAULT_TRAINING_OUTPUT_DIR,
    audit_delivery_pptx,
    build_aesthetic_skill,
    run_shadow_training,
)

# 工作模式枚举（常量全大写）
_MODE_DIRECT: str = "direct"  # 模式一：生成直接 PPT 制作 Skill
_MODE_WEB: str = "web"        # 模式二：网页桥接 Skill / 转换
_MODE_AUDIT: str = "audit"    # 模式三：外部 AI 交付 PPT 的视觉门禁
_MODE_TRAIN: str = "train"    # 模式四：无外部 Agent 的影子训练批次

# 工作模式选择交互提示文案
_MODE_PROMPT: str = (
    "\n请选择工作模式：\n"
    "  1 - 模式一（直接 PPT Skill）：模板 → Skill → 交给 AI 直接制作 PPT\n"
    "  2 - 模式二（网页桥接 Skill）：模板 → 网页 Skill；完成网页后可在此转换 PPT\n"
    "  3 - 模式三（交付视觉门禁）：AI 成品 PPT → 渲染审阅 → 返工指令\n"
    "  4 - 模式四（无人值守影子训练）：拒绝样本 → 候选 Skill → 自动晋升或回滚\n"
    "  q - 退出\n"
    "请输入序号（回车默认 1）: "
)

_WEB_ACTION_PROMPT: str = (
    "\n模式二操作：\n"
    "  1 - 根据模板生成网页版 Skill\n"
    "  2 - 提交已完成的网页工程，转换为 PPT\n"
    "  q - 返回\n"
    "请输入序号（回车默认 1）: "
)

_DIRECT_SOURCE_PROMPT: str = (
    "\n模式一来源：\n"
    "  1 - 单份模板 PPT：生成该模板的直接 PPT 制作 Skill\n"
    "  2 - 设计师作品文件夹：生成跨作品的美学创作 Skill\n"
    "  q - 返回\n"
    "请输入序号（回车默认 1）: "
)

# 输入方式交互提示文案（模式一专用）
_INPUT_PROMPT: str = (
    "\n请选择 PPT 输入方式：\n"
    "  1 - CLI 直接输入路径（粘贴 PPT 文件路径）\n"
    "  2 - 图形化文件管理器选择文件\n"
    "  q - 退出\n"
    "请输入序号（回车默认 1）: "
)

# 是否允许 AI 制作动画（模式一）的交互提示文案
_ALLOW_ANIMATION_PROMPT: str = (
    "\n是否允许 AI 制作动画与切换效果？\n"
    "  允许后 AI 可在网页中给元素添加白名单动画（转换后成为 PPT 原生动画，"
    "可随时在 WPS/PowerPoint 中取消或调整）\n"
    "  y - 允许（复刻源模板动画，一条龙转换）\n"
    "  n - 不允许（网页保持静态，禁止任何动画）\n"
    "请输入（回车默认 y）: "
)

# 是否允许 AI 改版式（模式一「受控弹性」）的交互提示文案
# 说明：设计文档（ProjectDescription/项目方案.docx）承诺模式一需询问"是否同意
#      AI 改版式"；此前 main.py 从未询问、也从未把 allow_expand 传给生成器，
#      导致该能力虽然实现完整却永远处于关闭状态（文档与实现脱节）。
_ALLOW_EXPAND_PROMPT: str = (
    "\n是否允许 AI 改版式（受控弹性）？\n"
    "  允许后 AI 可按内容密度增删**可扩展容器**（要点列表类文本框）的条目，\n"
    "  由 Skill 内的 scripts/extend_layout.py 确定性执行"
    "（复制条目 + 样式克隆 + 位移）；\n"
    "  配色/字体/母版/动画/切换等风格 DNA 仍然完全锁定，其余元素一律不动。\n"
    "  y - 允许（内容多时可自动扩条目，不溢出文本框）\n"
    "  n - 不允许（完全锁定版式，条目数不超过模板原有条数）\n"
    "请输入（回车默认 n）: "
)

# 用户原稿/灵感输入提示文案（模式一）
# 说明：实际踩坑记录——用户把原稿贴进来时，若原稿**内部**夹了空行，多行读取会在
#       空行处提前结束，原稿被静默截断（生成出的 Skill 内容来源只剩前半段）。
#       这是"空行结束"协议的必然行为，因此必须在提示里把这条说清楚。
_USER_SCRIPT_PROMPT: str = (
    "\n可选：粘贴你的原稿/灵感（说课稿/演讲稿/提纲等）。\n"
    "  程序会把它写进 Skill 的 references/user_script.md，"
    "作为 AI 制作网页时的唯一内容来源；\n"
    "  粘贴后按回车，再输入一个空行结束；直接回车跳过。\n"
    "  【注意】空行就是结束标记：原稿**内部**请不要留空行，否则会被截断为前半段。\n"
    ">>> "
)


def _get_mode_from_input(raw: str) -> str:
    """
    将用户输入的序号解析为输入方式枚举。

    参数：
        raw (str): 用户输入的原始字符串（可为空）。

    返回值：
        str: INPUT_MODE_CLI 或 INPUT_MODE_GUI；输入 q/Q 时返回空串表示退出。
    """
    # 空输入默认走 CLI 方式
    if not raw.strip():
        return INPUT_MODE_CLI
    choice = raw.strip().lower()
    if choice == "q":
        return ""  # 空串表示退出
    if choice == "1":
        return INPUT_MODE_CLI
    if choice == "2":
        return INPUT_MODE_GUI
    return INPUT_MODE_CLI  # 非法输入按默认 CLI 处理


def _get_work_mode_from_input(raw: str) -> str:
    """
    将用户输入的序号解析为工作模式枚举。

    参数：
        raw (str): 用户输入的原始字符串（可为空）。

    返回值：
        str: 一个工作模式常量；输入 q/Q 时返回空串表示退出。
    """
    # 空输入默认走模式一（直接 PPT Skill）
    if not raw.strip():
        return _MODE_DIRECT
    choice = raw.strip().lower()
    if choice == "q":
        return ""  # 空串表示退出
    if choice == "2":
        return _MODE_WEB
    if choice == "3":
        return _MODE_AUDIT
    if choice == "4":
        return _MODE_TRAIN
    return _MODE_DIRECT  # 非法输入按默认模式一处理


def _ask_allow_animation() -> bool:
    """
    询问用户是否允许 AI 制作动画与切换效果。

    规则：
        - 输入 y/Y 视为允许（返回 True）；
        - 其余输入（含回车）视为不允许（返回 False）。

    返回值：
        bool: True 表示允许制作动画，False 表示禁止一切动画。
    """
    raw = input(_ALLOW_ANIMATION_PROMPT).strip().lower()
    # 默认允许（回车默认 y）
    if not raw:
        return True
    return raw == "y"


def _ask_allow_expand() -> bool:
    """
    询问用户是否允许 AI 改版式（模式一「受控弹性」开关）。

    规则：
        - 输入 y/Y 视为允许（返回 True）；
        - 其余输入（含回车）视为不允许（返回 False）。

    说明：
        默认不允许：锁死版式是最安全的默认值；只有用户明确同意才让 AI
        增删可扩展容器的条目（由脚本确定性执行，风格 DNA 仍锁定）。

    返回值：
        bool: True 表示允许动态改版式，False 表示完全锁定版式。
    """
    raw = input(_ALLOW_EXPAND_PROMPT).strip().lower()
    return raw == "y"


def _ask_multiline_text() -> str:
    """
    接收用户多行文本输入（用于原稿/灵感粘贴）。

    说明：
        逐行 input() 读取；遇到空行表示输入结束并返回；用户直接回车
        （首行即空）表示跳过，返回空串。

    返回值：
        str: 拼接后的多行文本（首尾去空白，内部保留换行）。
    """
    lines: List[str] = []
    while True:
        line = input()
        # 空行作为结束标记
        if not line.strip():
            break
        lines.append(line)
    return "\n".join(lines).strip()


def _print_web_skill_result(stat: dict) -> None:
    """
    打印模式一（网页版 Skill 生成）的处理结果汇总。

    参数：
        stat (dict): process_ppt_to_web_skill 返回的处理结果。
    """
    print("\n" + "=" * 60)
    print(f"[完成] {stat['name']}")
    print(f"  源 PPT    : {stat['pptx']}")
    print(f"  页数      : {stat['pages']} 页")
    print(f"  允许动画  : {'是（复刻源模板动画，转换后可在 WPS/PPT 中调整）' if stat.get('allow_animation') else '否（网页保持静态）'}")
    print(f"  含用户原稿: {'是（已写入 references/user_script.md，为唯一内容来源）' if stat.get('has_user_script') else '否（AI 依据主题需求编排内容）'}")
    print(f"  解析产物  : {stat['parsed_dir']}（蓝图 JSON + 分析报告 MD + assets）")
    print(f"  Skill     : {stat['skill_dir']}")
    print(f"  页面截图  : {stat.get('page_count', 0)} 张")
    # 页面导出失败时给用户明确的安装指引（区分缺 pywin32 / 缺 Office 组件）
    if stat.get("pages_warning"):
        warn_text = stat["pages_warning"]
        print(f"  [提示] 页面截图导出警告: {warn_text}")
        # 按缺失类型补充可执行的安装命令，方便用户照做
        if "pywin32" in warn_text:
            print("          └─ 解决办法: python -m pip install pywin32")
        elif "WPS" in warn_text or "PowerPoint" in warn_text:
            print("          └─ 解决办法: 安装 WPS 或 Microsoft PowerPoint 后重试")
        # 页面截图缺失时 Skill 仍可正常生成（AI 无图时自动跳过并告知用户）
    if not stat.get("all_ok"):
        print("  [警告] Skill 结构存在缺失，请检查上述目录。")
    print("=" * 60)


def _print_direct_skill_result(stat: dict) -> None:
    """打印模式一（直接 PPT 制作 Skill）的处理结果。"""
    print("\n" + "=" * 60)
    print(f"[完成] 已生成直接 PPT 制作 Skill：{stat['name']}")
    print(f"  源 PPT    : {stat['pptx']}")
    print(f"  页数      : {stat['pages']} 页")
    print(f"  改版式    : "
          f"{'允许（受控弹性：可扩展容器由 scripts/extend_layout.py 确定性增删条目）' if stat.get('allow_expand') else '不允许（完全锁定版式）'}")
    print(f"  Skill     : {stat['skill_dir']}")
    print("  下一步    : 将整个 Skill 文件夹交给 AI Agent，要求其直接交付 .pptx。")
    print("  配套工具  : scripts/build_pptx.py、scripts/validate.py"
          + ("、scripts/extend_layout.py" if stat.get("allow_expand") else ""))
    if stat.get("pages_warning"):
        print(f"  [提示] 页面截图导出警告: {stat['pages_warning']}")
    if not stat.get("all_ok"):
        print("  [警告] Skill 结构存在缺失，请检查上述目录。")
    print("=" * 60)


def _run_direct_skill_mode(ppt_path: Path) -> None:
    """
    模式一：模板 PPT 生成可直接交给 Agent 的 PPTX 制作 Skill。

    流程：
        1. 询问是否允许 AI 改版式（受控弹性，allow_expand）；
        2. 调用 process_ppt_to_skill 解析 + 生成 Skill。

    参数：
        ppt_path (Path): 校验通过的 PPT 文件路径。
    """
    # 1. 受控弹性开关：是否同意 AI 增删可扩展容器的条目（文档要求询问用户）
    allow_expand = _ask_allow_expand()
    print(f"开始处理：{ppt_path.name} ……（解析 + 生成直接 PPT 制作 Skill，请稍候）")
    try:
        stat = process_ppt_to_skill(str(ppt_path), allow_expand=allow_expand)
    except Exception as exc:
        print(f"[错误] 处理失败：{exc}")
        return
    _print_direct_skill_result(stat)


def _run_aesthetic_skill_mode(corpus_dir: Path) -> None:
    """模式一扩展：用一组作品建立可交给 Agent 的设计师美学 Skill。"""
    print(f"开始学习设计师语料库：{corpus_dir.name} ……（解析 + 导出页面图 + 美学归纳，请稍候）")
    try:
        result = build_aesthetic_skill(str(corpus_dir))
    except Exception as exc:
        print(f"[错误] 美学 Skill 生成失败：{exc}")
        return
    print("\n" + "=" * 60)
    print("[完成] 已生成设计师美学 Skill")
    print(f"  参考 PPT : {result['deck_count']} 份，共 {result['slide_count']} 页")
    print(f"  页面图片 : {result['rendered_pages']} 张")
    print(f"  Skill    : {result['skill_dir']}")
    print("  下一步   : 将整个 Skill 文件夹交给 Agent，让其先看参考页，再按新主题创作。")
    if not result.get("vision_used"):
        print("  [提示] 未配置视觉模型：Skill 已保留全部页面图，Agent 会在使用时直接学习视觉语料。")
    if result.get("ingest_errors"):
        print(f"  [提示] 已跳过 {len(result['ingest_errors'])} 份无法解析的文件，不影响其余作品学习。")
    if result.get("render_errors"):
        print(f"  [警告] {len(result['render_errors'])} 份 PPT 的页面导出失败，请查看输出的设计证据。")
    print("=" * 60)


def _print_font_hints(summary: dict) -> None:
    """
    打印字体轻提示（非系统通用字体的交付风险）。

    背景：
        网页若使用了 COMMON_FONTS（微软雅黑/宋体/黑体/Arial 等）之外的字体，
        转换后的 PPT 在没装该字体的电脑上会回退成默认字体、版式走形。
        whitelist.COMMON_FONTS 此前只是声明从未被消费，这里落实为可用提示。

    参数：
        summary (dict): web_converter.summarize_report 的汇总结果
            （含 uncommon_fonts 字段）。

    返回值：
        无（仅打印）。
    """
    fonts = summary.get("uncommon_fonts") or []
    if not fonts:
        return
    shown = "、".join(str(f) for f in fonts[:5])
    more = f"（另有 {len(fonts) - 5} 种）" if len(fonts) > 5 else ""
    print(f"  [字体] 非系统通用字体 {len(fonts)} 种：{shown}{more}")
    print("         提示：对方电脑未安装这些字体时会被替换，建议改用"
          "微软雅黑/宋体等通用字体，或在交付说明中附带字体文件。")


def _print_web_convert_result(result: dict) -> None:
    """
    打印模式二（网页转 PPT）的处理结果汇总。

    参数：
        result (dict): convert_web_folder 返回的转换报告。
    """
    print("\n" + "=" * 60)
    if result.get("ok"):
        print("[完成] 网页已转换为原生 PPT")
        print(f"  网页目录  : {result['web_dir']}")
        print(f"  入口 HTML : {result['entry_html']}")
        print(f"  转换页数  : {result.get('slide_count', 0)} 页")
        print(f"  成品 PPT  : {result['output_pptx']}")
        # 校验信息
        verify = result.get("verify") or {}
        print(f"  文件大小  : {verify.get('size', 0)} bytes")
        # 转换前扫描摘要
        scan = result.get("scan") or {}
        print(f"  扫描告警  : {scan.get('warn_count', 0)} 项"
              f"（错误 {scan.get('error_count', 0)} 项，已通过）")
        # 字体提示：转换成功也要提醒交付风险（字体回退会导致版式走形）
        _print_font_hints(scan)
    else:
        print("[失败] 网页转 PPT 未完成")
        print(f"  网页目录: {result.get('web_dir', '')}")
        print(f"  原因    : {result.get('error', '未知错误')}")
        # 若存在扫描报告，展示错误清单帮助用户定位问题
        scan = result.get("scan") or {}
        if scan.get("errors"):
            print("  转换前扫描发现的问题：")
            for it in scan["errors"]:
                print(f"    - [{it.get('code')}] {it.get('message')}")
    print("=" * 60)


def _run_web_skill_mode(ppt_path: Path) -> None:
    """
    模式一：执行「接收 → 分析 → 输出网页版 Skill」编排流程。

    流程：
        1. 询问是否允许 AI 制作动画；
        2. 可选粘贴用户原稿/灵感；
        3. 调用 process_ppt_to_web_skill 生成网页版 Skill。

    参数：
        ppt_path (Path): 校验通过的 PPT 文件路径。
    """
    # 1. 询问是否允许 AI 制作动画（写入 SKILL.md 的动画开关）
    allow_animation = _ask_allow_animation()
    # 2. 可选接收用户原稿/灵感（写入 references/user_script.md）
    print(_USER_SCRIPT_PROMPT, end="")
    user_script = _ask_multiline_text()
    # 3. 生成网页版 Skill（解析 + 落盘 + 生成）
    print(f"开始处理：{ppt_path.name} ……（解析 + 生成网页版 Skill，请稍候）")
    try:
        stat = process_ppt_to_web_skill(
            str(ppt_path),
            allow_animation=allow_animation,
            user_script=user_script or None,
        )
    except Exception as exc:
        # 文件损坏（如 zip 结构损坏/PDF 改名）无法解析，提示后回到输入环节
        print(f"[错误] 处理失败：{exc}")
        return
    _print_web_skill_result(stat)


def _run_web_convert_mode() -> None:
    """
    模式二：执行「接收网页目录 → 转换前扫描 → 转换 → 输出报告」编排流程。

    说明：
        用户输入 AI 依据 Skill 制作出的网页工程目录路径，程序校验目录后
        执行转换前兼容性扫描；若存在 error 级问题则询问用户是否强制转换，
        否则直接转换并输出成品 PPTX。

    返回值：
        无（错误通过返回值与打印提示处理，回到主循环）。
    """
    raw_path = input("\n请输入网页工程目录路径（含 index.html 或 *.html，回车取消）: ").strip()
    if not raw_path:
        print("[提示] 未输入路径，已取消。")
        return
    web_dir = Path(raw_path).resolve()
    if not web_dir.is_dir():
        print(f"[提示] 路径不是有效目录：{web_dir}")
        return

    # 转换前扫描：经 web_converter 公共 API 执行（本层不直接依赖 playwright，
    # 也不自己起静态服务；扫描结果随后复用给转换，省掉一次无头浏览器启动）
    print(f"正在扫描网页：{web_dir.name} ……（检查 dom-to-pptx 兼容性，请稍候）")
    try:
        scanned = scan_web_folder(str(web_dir))
    except ValueError as exc:
        print(f"[提示] {exc}")
        return
    except Exception as exc:
        # Playwright 不可用等环境问题：提示后中止
        print(f"[错误] 转换前扫描失败：{exc}")
        print("      请确认已安装 playwright 并执行过 `python -m playwright install chromium`。")
        return
    summary = scanned.get("scan") or {}

    # 展示扫描结果
    print(f"\n[扫描] .slide 页数: {summary.get('slide_count', 0)}")
    print(f"       错误: {summary.get('error_count', 0)} 项，"
          f"警告: {summary.get('warn_count', 0)} 项")
    for it in summary.get("errors") or []:
        print(f"  [ERROR] {it.get('message')}")
    for it in summary.get("warns") or []:
        print(f"  [WARN] {it.get('message')}")
    # 字体提示：非系统通用字体会在他人电脑上回退，需提前告知
    _print_font_hints(summary)

    # 存在 error 级问题时询问是否强制转换
    force = False
    if summary.get("error_count", 0) > 0:
        raw = input("\n扫描发现 error 级问题（可能影响转换质量）。"
                    "仍要继续转换吗？(y/n，回车默认 n): ").strip().lower()
        force = raw == "y"
        if not force:
            print("已取消转换。建议让 AI 按 SKILL 规范修正网页后重试。")
            return

    # 执行转换（把已完成的扫描结果传入，避免重复启动浏览器；force 透传）
    print(f"正在转换：{web_dir.name} ……（dom-to-pptx 渲染，请稍候）")
    try:
        result = convert_web_folder(str(web_dir), force=force, scan=summary)
    except Exception as exc:
        print(f"[错误] 转换失败：{exc}")
        return
    _print_web_convert_result(result)


def _run_delivery_audit_mode() -> None:
    """模式三：验收外部 AI 交回的 PPT，不修改原文件。"""
    raw_path = input("\n请输入 AI 交回的 PPTX 路径（回车取消）: ").strip()
    if not raw_path:
        print("[提示] 未输入路径，已取消。")
        return
    deck = Path(raw_path).resolve()
    if not deck.is_file() or deck.suffix.lower() != ".pptx":
        print(f"[提示] 不是有效 PPTX 文件：{deck}")
        return
    print(f"正在渲染并审阅：{deck.name} ……")
    try:
        result = audit_delivery_pptx(str(deck))
    except Exception as exc:
        print(f"[错误] 交付审阅失败：{exc}")
        return
    print("\n" + "=" * 60)
    print(f"[门禁结论] {result['verdict']}")
    print(f"  高严重度问题：{result['high_count']} 项")
    print(f"  中严重度问题：{result['medium_count']} 项")
    print(f"  页面渲染     ：{result['slide_count']} 页")
    print(f"  审阅报告     ：{result['report_md']}")
    print(f"  返工提示词   ：{result['rework_prompt']}")
    print("  原 PPT 未被修改。只有 PASS 才可称为最终版或交付版。")
    print("=" * 60)


def _run_shadow_training_mode() -> None:
    """模式四：执行一次有限、可审计的无外部 Agent 影子训练批次。"""
    raw_corpus = input("\n请输入设计师 PPT 语料库目录（回车取消）: ").strip()
    if not raw_corpus:
        print("[提示] 未输入语料库路径，已取消。")
        return
    corpus = Path(raw_corpus).resolve()
    if not corpus.is_dir():
        print(f"[提示] 不是有效文件夹：{corpus}")
        return
    raw_rejects = input(
        "请输入已拒绝 PPTX 路径（可用 | 分隔多份；没有拒绝样本则只演练、不晋升）: "
    ).strip()
    rejected = [part.strip() for part in raw_rejects.split("|") if part.strip()]
    invalid = [path for path in rejected if not Path(path).is_file() or Path(path).suffix.lower() != ".pptx"]
    if invalid:
        print(f"[提示] 以下不是有效 PPTX，已取消：{invalid}")
        return
    # 训练产物根目录：取 aesthetic_engine 的默认常量，避免与常驻训练器各写一处
    output_root = Path(DEFAULT_TRAINING_OUTPUT_DIR).resolve()
    source_skill = Path("skills") / "8.ppt学习.aesthetic.skill"
    print("正在运行影子训练：构建测试样本、审阅基线/候选版本、决定晋升或回滚 ……")
    try:
        result = run_shadow_training(str(corpus), str(source_skill), str(output_root), rejected)
    except Exception as exc:
        print(f"[错误] 影子训练失败：{exc}")
        return
    print("\n" + "=" * 60)
    print(f"[训练结论] {'PROMOTED（已发布候选 Skill）' if result['promoted'] else 'NOT PROMOTED（已回滚）'}")
    print(f"  训练批次     ：{result['run_id']}")
    print(f"  基线得分     ：{result['baseline_score']['score']}")
    print(f"  候选得分     ：{result['candidate_score']['score']}")
    print(f"  影子样本通过 ：{'是' if result['shadow_ok'] else '否'}")
    print(f"  训练清单     ：{output_root / ('run-' + result['run_id']) / 'training_manifest.json'}")
    if result["published_skill"]:
        print(f"  新 Skill     ：{result['published_skill']}")
    print("  此模式不调用第三方 Agent，不修改你的正式 Skill；没有真实拒绝样本时绝不晋升。")
    print("=" * 60)


def main() -> int:
    """
    程序入口主流程：
        循环提示工作模式 / 输入方式 / PPT 路径 / 动画开关 / 原稿等，
        按模式分发完成生成，支持连续处理多份 PPT。

    返回值：
        int: 0 表示正常退出。
    """
    print("=" * 60)
    print("PPT 美学 Skill 工具（直接 PPT / 网页桥接 / 交付门禁 / 影子训练）")
    print(f"  输出位置：解析产物 -> {Path('ppt-parser').resolve()}")
    print(f"            Skill    -> {get_default_skill_output_dir()}")
    print(f"            成品     -> {Path('web2pptx-output').resolve()}")
    print("=" * 60)

    while True:
        # 1. 选择交付模式（直接 PPT Skill / 网页桥接 Skill）
        raw_work = input(_MODE_PROMPT)
        work_mode = _get_work_mode_from_input(raw_work)
        if not work_mode:
            print("已退出。")
            return 0

        if work_mode == _MODE_AUDIT:
            _run_delivery_audit_mode()
            again = input("\n是否继续处理下一份？(y/n，回车默认 n): ").strip().lower()
            if again != "y":
                print("已退出。")
                return 0
            continue

        if work_mode == _MODE_TRAIN:
            _run_shadow_training_mode()
            again = input("\n是否继续处理下一份？(y/n，回车默认 n): ").strip().lower()
            if again != "y":
                print("已退出。")
                return 0
            continue

        if work_mode == _MODE_WEB:
            web_action = input(_WEB_ACTION_PROMPT).strip().lower()
            if web_action == "q":
                continue
            if web_action == "2":
                _run_web_convert_mode()
                again = input("\n是否继续处理下一份？(y/n，回车默认 n): ").strip().lower()
                if again != "y":
                    print("已退出。")
                    return 0
                continue
            # 空输入和非法输入均按“生成网页版 Skill”处理。
            is_web_skill = True
        else:
            direct_source = input(_DIRECT_SOURCE_PROMPT).strip().lower()
            if direct_source == "q":
                continue
            if direct_source == "2":
                raw_dir = input("请输入设计师 PPT 作品文件夹路径（回车取消）: ").strip()
                corpus_dir = Path(raw_dir).resolve() if raw_dir else None
                if corpus_dir is None or not corpus_dir.is_dir():
                    print("[提示] 路径不是有效文件夹，已取消。")
                    continue
                _run_aesthetic_skill_mode(corpus_dir)
                again = input("\n是否继续处理下一份？(y/n，回车默认 n): ").strip().lower()
                if again != "y":
                    print("已退出。")
                    return 0
                continue
            is_web_skill = False

        # 模式一：选择输入方式
        raw_mode = input(_INPUT_PROMPT)
        mode = _get_mode_from_input(raw_mode)
        if not mode:
            print("已退出。")
            return 0

        # 按方式接收 PPT 路径（校验失败时提示并重试）
        try:
            if mode == INPUT_MODE_GUI:
                print("正在打开文件选择对话框……")
                ppt_path = select_ppt_path(INPUT_MODE_GUI)
            else:
                # CLI 方式：直接提示用户输入路径
                raw_path = input("请输入 PPT 文件路径（回车取消）: ").strip()
                ppt_path = select_ppt_path(INPUT_MODE_CLI, raw_path)
        except ValueError as exc:
            print(f"[提示] {exc}")
            continue

        # 2. 按用户选择生成直接 PPT Skill 或网页桥接 Skill。
        if is_web_skill:
            _run_web_skill_mode(ppt_path)
        else:
            _run_direct_skill_mode(ppt_path)

        # 询问是否继续处理下一份
        again = input("\n是否继续处理下一份 PPT？(y/n，回车默认 n): ").strip().lower()
        if again != "y":
            print("已退出。")
            return 0


if __name__ == "__main__":
    # 输入流结束（如 `type 指令.txt | python main.py` 的自动化用法）或用户 Ctrl+C
    # 时，属于"正常收工"而不是崩溃：给出友好提示并以 0 退出，避免抛裸 traceback。
    try:
        sys.exit(main())
    except (EOFError, KeyboardInterrupt):
        print("\n已退出。")
        sys.exit(0)
