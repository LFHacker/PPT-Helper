# -*- coding: utf-8 -*-
"""
生成「项目方案.docx」：基于「网页转 PPT」的新一代 PPT 生成方案。

本脚本汇总了产品讨论中用户的想法、助手的建议以及双方达成的结论，
输出一份正式的 Word 项目方案文档，作为后续开发依据。
"""
import os
from docx import Document
from docx.shared import Pt, RGBColor, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn

# 输出路径（与脚本同目录）
OUTPUT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "项目方案.docx")

# 主题色
BRAND = RGBColor(0x1F, 0x4E, 0x79)      # 深蓝（主标题/表格头）
ACCENT = RGBColor(0x2E, 0x74, 0xB5)     # 中蓝（二级标题）
GRAY = RGBColor(0x59, 0x59, 0x59)       # 灰（说明文字）


def set_run(run, size=11, bold=False, color=None, italic=False):
    """统一设置一个文本片段的格式。"""
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    if color is not None:
        run.font.color.rgb = color
    run.font.name = "微软雅黑"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")


def add_para(doc, text="", size=11, bold=False, color=None, italic=False,
             align=None, space_after=6):
    """新增一个正文段落，支持单段文本与格式控制。"""
    p = doc.add_paragraph()
    if align is not None:
        p.alignment = align
    p.paragraph_format.space_after = Pt(space_after)
    if text:
        r = p.add_run(text)
        set_run(r, size=size, bold=bold, color=color, italic=italic)
    return p


def add_rich(doc, segments, space_after=6, bullet=False, size=11):
    """新增一个多片段段落，segments 为 (文本, 是否加粗) 列表。"""
    p = doc.add_paragraph(style="List Bullet" if bullet else None)
    p.paragraph_format.space_after = Pt(space_after)
    for text, bold in segments:
        r = p.add_run(text)
        set_run(r, size=size, bold=bold)
    return p


def add_bullet(doc, text, size=11, bold=False, space_after=4):
    """新增一个无序列表项。"""
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.space_after = Pt(space_after)
    r = p.add_run(text)
    set_run(r, size=size, bold=bold)
    return p


def add_h1(doc, text):
    h = doc.add_heading(level=1)
    r = h.add_run(text)
    set_run(r, size=18, bold=True, color=BRAND)
    h.paragraph_format.space_before = Pt(18)
    h.paragraph_format.space_after = Pt(8)
    return h


def add_h2(doc, text):
    h = doc.add_heading(level=2)
    r = h.add_run(text)
    set_run(r, size=14, bold=True, color=ACCENT)
    h.paragraph_format.space_before = Pt(12)
    h.paragraph_format.space_after = Pt(6)
    return h


def add_h3(doc, text):
    h = doc.add_heading(level=3)
    r = h.add_run(text)
    set_run(r, size=12, bold=True, color=GRAY)
    h.paragraph_format.space_before = Pt(10)
    h.paragraph_format.space_after = Pt(4)
    return h


def add_table(doc, headers, rows, col_widths=None):
    """新增一张带表头的表格。"""
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    # 表头
    for i, htext in enumerate(headers):
        cell = table.rows[0].cells[i]
        cell.text = ""
        p = cell.paragraphs[0]
        r = p.add_run(htext)
        set_run(r, size=10.5, bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))
        # 表头底色
        shd = cell._tc.get_or_add_tcPr().makeelement(qn("w:shd"), {
            qn("w:val"): "clear", qn("w:color"): "auto", qn("w:fill"): "1F4E79"})
        cell._tc.get_or_add_tcPr().append(shd)
    # 数据行
    for row in rows:
        cells = table.add_row().cells
        for i, val in enumerate(row):
            cells[i].text = ""
            p = cells[i].paragraphs[0]
            r = p.add_run(str(val))
            set_run(r, size=10.5)
    # 列宽
    if col_widths:
        for i, w in enumerate(col_widths):
            for row in table.rows:
                row.cells[i].width = Cm(w)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    return table


def build():
    doc = Document()
    # 页边距
    for section in doc.sections:
        section.top_margin = Cm(2.2)
        section.bottom_margin = Cm(2.2)
        section.left_margin = Cm(2.4)
        section.right_margin = Cm(2.4)

    # ================= 封面标题 =================
    add_para(doc, "项目方案", size=26, bold=True, color=BRAND,
             align=WD_ALIGN_PARAGRAPH.CENTER, space_after=4)
    add_para(doc, "基于「网页转 PPT」的新一代 PPT 生成方案", size=16, bold=True,
             color=ACCENT, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=10)
    add_para(doc, "版本：v1.0    日期：2026-08-30    状态：方案定稿，待开发", size=10.5,
             color=GRAY, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=16)

    # ================= 一、背景与动机 =================
    add_h1(doc, "一、背景与动机（为什么更换方案）")
    add_para(doc, "原方案（模式一 Skill 生成 / 模式二直接生成）的思路是让 AI 根据模板 PPT 直接生成 PPT 文件。"
                  "但经过实际测试，AI 直接做 PPT 的排版效果非常混乱：即便在生成的技能文件中明确提示"
                  "“不要修改任何排版”，AI 仍然会改动版式，无法保证高保真。")
    add_para(doc, "用户的洞察：AI 编写前端（HTML/CSS/JS）的能力很强，且网页渲染具有确定的坐标系与结果，"
                  "因此可以将“AI 生成 PPT”转化为“AI 生成网页，再由程序将网页转换为 PPT”。"
                  "这一步从根源上绕开了“AI 排版混乱”的问题——排版问题变成了网页布局问题，而网页布局恰恰是 AI 擅长的。")
    add_h3(doc, "工具选型：dom-to-pptx")
    add_bullet(doc, "并非简单截图，而是将 HTML 元素“翻译”为原生 PPT 形状与文本框，生成的文件清晰且完全可编辑；")
    add_bullet(doc, "最新版本 v2 已原生支持动画与切换效果（通过 CSS class 声明）；")
    add_bullet(doc, "开源项目，可完全私有化部署，国内可用、完全免费；")
    add_bullet(doc, "运行在浏览器内，可由我们的程序内置浏览器环境执行，实现本地闭环。")
    add_para(doc, "架构约束（用户明确）：程序不内置 AI Agent。用户自行拿生成的技能文件去外部 AI"
                  "（如 dsh、Cursor 等）生成网页，再把网页交回程序转换、交付。", italic=True)

    # ================= 二、方案目标 =================
    add_h1(doc, "二、方案目标")
    add_bullet(doc, "让 AI 以模板 PPT 为“版式池 + 风格库”，根据用户内容生成高质量网页；")
    add_bullet(doc, "程序将网页高保真转换为可编辑的 PPT（动画、切换、图片均为 PPT 原生元素）；")
    add_bullet(doc, "内容由人控制、版面由 AI 控制，二者分工明确；")
    add_bullet(doc, "跨平台（Windows / Mac 统一）；本地运行、国内可用、离线可用。")

    # ================= 三、整体流程 =================
    add_h1(doc, "三、整体流程（用户视角）")
    add_para(doc, "整个方案共五步，全部由用户在程序界面内完成引导：")
    add_table(doc,
              ["步骤", "操作", "产出"],
              [
                  ["1", "用户提供模板 PPT，可选上传内容稿/想法，勾选是否允许动画", "网页版 Skill（含版式池、风格规范、约束清单、用户原稿）"],
                  ["2", "用户拿 Skill 去外部 AI（dsh/Cursor 等），由 AI 生成纯静态网页", "网页（HTML/CSS/JS，1920×1080 页面）"],
                  ["3", "用户把网页 + 自带素材（图片/字体）放进约定目录", "完整可转换的网页工程"],
                  ["4", "程序内置 Chromium 加载网页，dom-to-pptx 逐页转换", "高保真 PPTX"],
                  ["5", "程序交付 PPTX，并给出必要提示（字体/占位/失败页）", "最终 PPT"],
              ],
              col_widths=[1.5, 8.5, 6.0])

    # ================= 四、核心决策与结论 =================
    add_h1(doc, "四、核心决策与结论（讨论沉淀）")
    add_para(doc, "以下为产品讨论中形成的全部决策，每条均包含决策依据（用户想法 / 助手建议 / 共同结论）。")

    add_h2(doc, "4.1 模板定位：版式池 + 风格库，而非“复刻对象”")
    add_para(doc, "【讨论】“复刻”会让 AI 生硬照搬模板页，版式被规格定死，导致“根据画面做内容”的倒挂："
                  "用户稿子有 4 点内容，模板却只有 3 点式样版式，AI 将无从下手。")
    add_para(doc, "【结论】PPT 应“根据内容做画面，而非根据画面做内容”。模板只作为版式池与风格库："
                  "AI 提取其中配色、字体、留白、排版风格，再根据用户内容灵活挑选/组合适用的版式，"
                  "并允许一定范围内的自由发挥，最终保证成品与原模板同等高级、美观。")

    add_h2(doc, "4.2 内容来源：稿子或想法，AI 禁止自创")
    add_para(doc, "【结论】AI 是“排版者”，不是“内容创作者”。全部内容必须源自用户输入：")
    add_table(doc,
              ["输入模式", "用户提供", "AI 的权限"],
              [
                  ["稿子模式", "完整讲稿/演讲稿", "一字不改，只做排版组织（分点、断句、选版式）"],
                  ["想法模式", "主题/大纲/要点", "在用户想法范围内组织页面文案，不新增用户未提的观点、数据、事实、案例"],
              ],
              col_widths=[3.0, 5.5, 7.5])
    add_para(doc, "共同底线：不改变原意、不新增实质内容。这与“根据模板做个 PPT，主题是 XX”的使用习惯一致——"
                  "主题即边界，AI 在边界内干活。")

    add_h2(doc, "4.3 用户原稿必须原样保存进 Skill")
    add_para(doc, "【讨论】用户在生成 Skill 时可上传稿子/想法。若程序只是“参考后丢掉”，用户就还得在 AI 侧重复上传。")
    add_para(doc, "【结论】Skill 生成时新增“内容输入”环节：")
    add_bullet(doc, "上传了稿子/想法 → 原始内容原封不动保存为 references/user_content.md（硬性要求：不加工、不丢弃）；"
                    "SKILL.md 引用该文件并写明“全部内容必须严格以此为准”。此时提示用户：稿子已包含在 Skill 中，去 AI 侧无需再传。")
    add_bullet(doc, "未上传 → Skill 照常生成，SKILL.md 留内容占位说明，提示用户去 AI 侧提供稿子/想法。")
    add_para(doc, "“根据稿子润色 Skill”指：程序分析稿子结构（篇幅、分点、章节），在 SKILL.md 中给出“内容概览 + 推荐版式组合”"
                  "（如 4 段 → 封面 + 4 个图文页 + 结束页）；稿子原文只存在于 user_content.md，二者不混写，避免指令混入内容。")

    add_h2(doc, "4.4 动画：可勾选，允许则包揽")
    add_para(doc, "【讨论】PPT 通常夹带动画，且原模板的分析文件已记录每个元素的动画类型。")
    add_para(doc, "【结论】加一个勾选选项“是否允许 AI 制作动画”：")
    add_bullet(doc, "勾选 → AI 使用官方白名单动画一条龙包揽；且必须复用分析文件中对应元素的动画映射，不自造动画；"
                    "由于产出的是 PPT 原生动画，用户后期可在 WPS 自由取消或重新调整。")
    add_bullet(doc, "不勾选 → SKILL 明确禁止任何动画。")

    add_h2(doc, "4.5 视频/音频：明确不允许，走占位 + 后期放置")
    add_para(doc, "【讨论】用户确认了“网页中直接放视频/音频”的可行性问题。经核实："
                  "dom-to-pptx 官方白名单明确 video/audio 不被捕获（其底层虽有媒体 API，但 DOM→PPT 桥接层未接通），因此无法转换。")
    add_para(doc, "【结论】明确不允许网页内放置视频/音频。若模板分析发现视频/音频，SKILL 告知 AI 在该位置用“色块占位”"
                  "（标注【此处放置视频/音频】），转换后占位框以文本框/色块正常呈现、版式完整；"
                  "交付时提示用户：因技术限制，请在 WPS 中删除占位框并自行插入真实媒体。")

    add_h2(doc, "4.6 字体：交给 dom-to-pptx，不单独补功能")
    add_para(doc, "【讨论】字体嵌入失败≠显示错误。PPT 中字体是“引用”而非“内嵌”，能否正确显示取决于“打开 PPT 的机器是否装有该字体”，"
                  "这是所有 PPT 生产方式（WPS/Office 手搓亦然）的通用特性，并非转换环节的缺陷，不属于本项目应解决的问题。")
    add_para(doc, "【结论】字体嵌入交给 dom-to-pptx 原生机制，不单独实现功能。转换后仅做一条非阻塞轻提示："
                  "若检测到非通用字体，提醒“该 PPT 使用 XX 字体，对方电脑未安装时会显示为默认字体”。")

    add_h2(doc, "4.7 图片素材：只用用户自带素材")
    add_para(doc, "【结论】图片从源头限定为“用户自带的确定性素材”：SKILL 提示词禁止 AI 引用任何外网图片 URL，"
                  "AI 只能使用用户提供的本地素材（放 assets 目录，程序本地托管，同源无 CORS 问题）；"
                  "无素材的占位区域用纯色块/渐变占位，AI 只负责排版、不负责选图，从根本上杜绝 AI 自行搜罗素材。")

    add_h2(doc, "4.8 浏览器运行环境：内置 Playwright Chromium（跨平台）")
    add_para(doc, "【讨论】程序需要“轻量浏览器”执行 dom-to-pptx。若复用系统 Edge 仅限 Windows，Mac 无法适配，无法满足跨平台目标。")
    add_para(doc, "【结论】采用 Playwright 内置 Chromium：其本身即跨平台（Windows/Mac 安装对应版本），"
                  "两端行为完全一致。代价是体积约 130MB/平台，随打包分发，换取 Windows + Mac 统一适配。")

    add_h2(doc, "4.9 转换引擎：逐页转换 + 转换前校验")
    add_para(doc, "【结论】AI 网页是不可控输入，为提升健壮性：")
    add_bullet(doc, "逐页转换：每个 .slide 单独导出，失败页跳过并明确报告，其余页正常交付（避免一页出错全盘失败）；")
    add_bullet(doc, "转换前校验：加载网页后先运行扫描脚本（.slide 数量、禁用 CSS、缺失图片、违规网络引用），先出问题清单再决定是否转换。")

    # ================= 五、详细设计 =================
    add_h1(doc, "五、详细设计")

    add_h2(doc, "5.1 网页版 Skill 文件夹结构")
    add_para(doc, "生成技能时复用原模板解析能力，产出如下结构（新增 user_content.md 承载用户内容）：")
    add_para(doc, "xxx.skill/", size=10.5, bold=True)
    add_bullet(doc, "SKILL.md —— 网页制作规范：内容红线 + 版式池指导 + 约束清单 + 动画白名单 + 占位规则")
    add_bullet(doc, "references/layout_spec.json —— 版式池（类型/适用场景/几点式/动画映射）")
    add_bullet(doc, "references/analysis_report.md —— 模板分析报告")
    add_bullet(doc, "references/pages/ —— 模板每页截图（AI 复刻版式、配色、留白的视觉参考）")
    add_bullet(doc, "references/user_content.md —— 用户原稿/想法（原样保存，内容唯一来源）")
    add_bullet(doc, "assets/ —— 模板素材 + 用户自带图片/字体")

    add_h2(doc, "5.2 SKILL.md 约束清单（写给 AI 的硬性规则）")
    add_para(doc, "【必须】", bold=True)
    add_bullet(doc, "输出纯静态网页：单个 index.html + 可选 assets/ 目录，禁止 React/Vite 等框架与构建产物")
    add_bullet(doc, "页面为 1920×1080，一个页面 = 一个 .slide 容器（position: relative; overflow: hidden）")
    add_bullet(doc, ".slide 内部元素用 position: absolute + left/top/width/height（px）精确定位")
    add_bullet(doc, "布局样式使用内联样式；字体用系统通用字体（微软雅黑/宋体/黑体/Arial）")
    add_bullet(doc, "内容严格来自 references/user_content.md 或用户后续提供，禁止自创")
    add_para(doc, "【禁止】", bold=True)
    add_bullet(doc, "禁止外网图片 URL、网络字体（Google Fonts 等）")
    add_bullet(doc, "禁止 transform: translate/scale、vh/vw/rem/em、conic-gradient、backdrop-filter 等不支持属性")
    add_bullet(doc, "禁止 video/audio 元素（用色块占位）；禁止自定义 @keyframes 动画 class")
    add_bullet(doc, "禁止自造动画 class（仅限白名单动画，且允许动画时须复用模板分析中的动画映射）")

    add_h2(doc, "5.3 动画白名单（供 SKILL 引用）")
    add_table(doc,
              ["类别", "支持的 class"],
              [
                  ["入场（10 种）", "fade-in / appear / zoom-in / fly-in / wipe-in / split-in / wheel / bounce-in / checkerboard-in / random-bars-in"],
                  ["出场（10 种）", "fade-out / disappear / zoom-out / fly-out / wipe-out / split-out / wheel-out / bounce-out / checkerboard-out / random-bars-out"],
                  ["触发与顺序", "animate-trigger-on-click（默认）/ animate-trigger-with / animate-trigger-after"],
                  ["时间控制", "animate-duration-[MS] / animate-delay-[MS]"],
                  ["文字构建", "letter（逐字）/ paragraph（逐段）"],
                  ["页切换（70+ 种）", "slide-transition-fade / push / wipe / zoom / split 等，配合 transition-duration-fast 等"],
              ],
              col_widths=[4.0, 12.0])

    add_h2(doc, "5.4 转换引擎（web_converter 模块）")
    add_bullet(doc, "本地静态托管：启动本地 HTTP 服务托管网页目录（含 assets，带 CORS 头），同源加载零跨域问题")
    add_bullet(doc, "Playwright 内置 Chromium 无头加载网页（视口 1920×1080），等待字体/图片就绪")
    add_bullet(doc, "调用 domToPptx.exportToPptx 逐页转换（skipDownload: true 拿 Blob），base64 回传落盘")
    add_bullet(doc, "转换前校验脚本（.slide 数量/非法 CSS/缺图/违规引用）")
    add_bullet(doc, "逐页容错：失败页跳过并记录原因，其余页正常交付")

    add_h2(doc, "5.5 交付与提示")
    add_bullet(doc, "交付最终 PPTX 文件")
    add_bullet(doc, "轻提示：非通用字体提醒（非阻塞）")
    add_bullet(doc, "占位提示：视频/音频占位框位置，提醒用户在 WPS 后期插入")
    add_bullet(doc, "失败页报告：列出转换失败的页面及原因")

    # ================= 六、技术模块与代码改造 =================
    add_h1(doc, "六、技术模块拆分与代码改造")
    add_table(doc,
              ["模块", "动作", "说明"],
              [
                  ["src/skill_generator", "改造", "复用模板解析能力（每页截图、layout_spec）；SKILL.md 从“PPT 生成指令”重写为“网页制作规范”；新增用户内容（user_content.md）集成"],
                  ["src/web_converter", "新建", "网页→PPTX 转换引擎：本地托管 + Playwright Chromium + dom-to-pptx 逐页转换 + 校验与容错"],
                  ["main.py", "整合", "两条入口：生成网页版 Skill / 转换网页为 PPT；含勾选选项（是否允许动画）、内容输入（稿子/想法）"],
                  ["原 build_pptx / validate / fill_engine", "废弃或收敛", "不再由 AI 直接生成 PPT，相关脚本管线不再使用"],
              ],
              col_widths=[5.0, 2.5, 8.5])
    add_para(doc, "运行环境依赖：Python（playwright）、Node（dom-to-pptx bundle，可随程序内置）。")

    # ================= 七、PoC 验证结果 =================
    add_h1(doc, "七、PoC 可行性验证（已完成）")
    add_para(doc, "已搭建最小 PoC 并验证成功（目录 _poc_web2pptx）：")
    add_bullet(doc, "环境：Python Playwright + Chromium、Node v24、dom-to-pptx v2.1.1 均可用")
    add_bullet(doc, "测试网页：3 页 1920×1080，含渐变背景、绝对定位、本地 SVG 图片、淡入/飞入/缩放入场动画、fade/push/zoom 页切换")
    add_bullet(doc, "转换脚本：本地静态服务 + 无头 Chromium + domToPptx.exportToPptx（skipDownload 拿 Blob）")
    add_para(doc, "产出校验结果（3 页，约 3.4MB）：", bold=True)
    add_table(doc,
              ["验证项", "结果"],
              [
                  ["幻灯片数量", "3 页（结构合法）"],
                  ["图片嵌入", "本地 SVG → 栅格 PNG + SVG 矢量双份入包"],
                  ["元素动画", "第 1/3 页含原生 <p:timing>/<p:animEffect>/<p:bldLst>"],
                  ["页切换过渡", "3 页全部含 <p:transition>"],
                  ["文本内容", "与 HTML 完全一致"],
              ],
              col_widths=[4.5, 11.5])

    # ================= 八、待落地事项与风险 =================
    add_h1(doc, "八、待落地事项与风险")
    add_table(doc,
              ["事项", "说明", "优先级"],
              [
                  ["转换引擎实现", "逐页转换容错、转换前校验脚本、本地托管与 Playwright 封装", "高"],
                  ["SKILL 约束清单落地", "单文件纯静态、absolute 定位、动画白名单、禁网络字体/图片", "高"],
                  ["目录约定", "用户网页与素材（assets/images、assets/fonts）的目录结构约定", "高"],
                  ["跨平台打包", "Windows exe / Mac app 打包时携带 Chromium", "中"],
                  ["Mac 端实测", "Mac 环境安装 Playwright Chromium 并验证转换流程", "中"],
                  ["交付预览图（可选）", "转换后逐页渲染 PNG 供用户核对质量（依赖 Office/LibreOffice 自动化，成本高，可后置）", "低"],
              ],
              col_widths=[4.5, 9.0, 2.5])

    # ================= 结尾 =================
    add_h1(doc, "附：方案定稿汇总")
    add_table(doc,
              ["维度", "决策"],
              [
                  ["核心路线", "模板做版式池/风格库 → AI 按用户内容造网页 → 内置 Chromium + dom-to-pptx 转 PPT"],
                  ["浏览器", "内置 Playwright Chromium（跨平台 Windows/Mac 统一）"],
                  ["内容来源", "用户稿子（一字不改）/ 想法（范围内组织），AI 禁自创内容"],
                  ["原稿保存", "用户原稿/想法原样存进 Skill 的 references/user_content.md"],
                  ["动画", "可勾选；允许→白名单动画+复用模板映射（可后期编辑）；不允许→禁止"],
                  ["视频/音频", "不允许，色块占位 + 提示用户后期 WPS 放置"],
                  ["字体", "交 dom-to-pptx 原生嵌入，最多一句轻提示"],
                  ["图片", "只用用户自带素材，禁外网，杜绝 AI 搜罗"],
                  ["网页约束", "单文件纯静态、1920×1080 .slide、absolute 定位、白名单 CSS/动画"],
                  ["转换引擎", "逐页转换容错 + 转换前校验脚本"],
                  ["降级规则", "白名单外动画/视频/音频 → 占位 + 后期 WPS 补"],
              ],
              col_widths=[3.5, 12.5])

    doc.save(OUTPUT_PATH)
    print(f"已生成: {OUTPUT_PATH}")


if __name__ == "__main__":
    build()
