#!/usr/bin/env python3
"""rework —— 打回闭环：跑全部门禁 → 出返工单 → 记录轮次 → 防回归/防打转。

为什么需要它：
门禁各自能跑，但"不过之后怎么办"是空的。人（或 agent）看到一堆 error 会乱改：
改了一处、坏了两处；或者原地转圈三小时。这里把闭环做实：

1. **汇总**：一次跑完 5 道门（需求/材料/内容/逻辑/去AI味），合成一张按严重度排序的返工单；
2. **对照改法**：每条 error 带 `fix`（改哪个字段、改成什么）与 `accept`（怎么验）；
3. **记轮次**：`rework-log.json` 记录每轮的 error/warn 数与命中码；
4. **防回归**：这轮比上轮更差 → 明确报"改坏了"；
5. **防打转**：连续 2 轮同一批 error 没减少 → `stalled`，要求换策略而不是继续微调。

不做自动改写文本：把"缩短句子/补讲稿"这种改写自动化，等于用机器语感替换人的判断，
只会制造新的 AI 味。工具负责**说清改什么、验什么**。

用法：
    python rework.py run <项目目录>          # 跑一遍，写 返工单.md / 返工单.json
    python rework.py status <项目目录>       # 看历史轮次、是否回归/打转
    python rework.py accept <项目目录> --note "可交付"   # 全绿后签收
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass, asdict, field
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent

TICKET_MD = "返工单.md"
TICKET_JSON = "返工单.json"
LOG_JSON = "rework-log.json"

# 每条 error 的"改什么、改成什么"。按 code 索引，跨门禁统一。
FIX_HINTS: dict[str, str] = {
    "FONT-09": "没有 10-字体方案.json → 跑 fonttool.py plan init，定好三档再排版",
    "FONT-10": "大标题字体与方案不一致 → 全篇统一成方案里的那一款",
    "FONT-11": "用了方案外字体 → 只能从这 7 款里选（方正北魏/华康魏碑/华康行楷/华文新魏/华文行楷/方正楷体/仿宋）",
    # 需求 / 材料（flowcheck）
    "需求缺失": "在 02-需求规格.json 的 context 里补齐该字段（讲什么/给谁/什么场合/时控或页数）",
    "有阻塞问题": "先真的问用户，再把答复写进该问题的 answer，并把 asked 置 true",
    "阻塞问题问了但没答案": "把用户的实际答复填进 answer；没答就不能往下做",
    "需求未确认": "把该条 requirement 的 confirmed 置 true（前提是用户真的确认过）",
    "假设未经用户批准": "把假设写进确认单让用户点头，或改成他明确说过的口径",
    "没有任何可用且已测": "先解决字体（fonttool）或材料清单",
    "缺 kind": "给材料条目补 kind：text / image / data",
    "缺 source": "写清材料从哪来（用户材料 / 原文 / 网页 / 会议报道）",
    "缺 purpose": "写清这份材料用在哪一页、支撑哪个论点",
    "声明了 needs_images": "跑 imagefind pick 取图，或把 needs_images 改成 false 并说明为什么不需要图",
    # 内容（contentgate）
    "verbatim_copy": "把这段拆成 3~5 个关键短语；展开的文字移到 notes（上屏只留骨架）",
    "high_overlap": "再压一轮：删掉解释性从句，只留主语+动作+结果",
    "slide_too_dense": "上屏降到 ≤140 字：先删重复修饰，再把细节移进 notes",
    "slide_dense": "在 140 字上下就好；超出部分进 notes",
    "slide_too_sparse": "补 1~2 个关键点或换图示；空着的漂亮页也是错（下限同样是规则）",
    "bullet_too_long": "一条压到 ≤24 字：保留「主语+动词+对象」，其余进 notes",
    "bullet_long": "每条再短一点，理想 ≤24 字",
    "too_many_bullets": "拆页或合并到 5 条以内",
    "many_bullets": "6~7 条已经偏多，能合并就合并",
    "title_too_long": "标题压到 ≤20 字（标题只负责让人知道这页讲什么）",
    "missing_notes": "补 150~300 字口播稿到 notes（上屏概括、口播展开）",
    "notes_thin": "notes 补到 ≥上屏字数×1.5；否则说明该讲的话被写上了屏",
    "duplicate_bullet": "两页合并，或换个角度重写（同一句话出现两次＝白给一页）",
    # 逻辑（logicgate）
    "missing_promise": "在 promise 写一句「这份稿子要证明什么」，≤40 字",
    "missing_payoff": "在结尾页用 conclude 回应 promise；payoff 要与 promise 用同一套词",
    "payoff_offsync": "让结尾回扣开场那句承诺（复用关键词，别另起话题）",
    "missing_pov": "每页写一句主张（POV）：这页要让听众记住什么",
    "pov_too_long": "主张压到 ≤40 字（说不完说明这页该拆）",
    "missing_relation": "填 relation：证据/递进/因果/对比/转折/并列/举例/收束",
    "unknown_relation": "从关系词表里选一个（logicgate map 可查）",
    "missing_ref": "ref 填它支撑的那一页页码（必须是更早的页）",
    "bad_ref": "ref 改成存在的页",
    "ref_not_earlier": "ref 只能指向更早的页；指后面等于「先给结论再给前提」",
    "early_conclude": "把 conclude 移到最后 3 页；中间页改用 evidence/deepen",
    "parallel_plateau": "插入一页递进/转折，别一直并列",
    "few_relation_kinds": "补 2 种不同的关系（例如对比 + 递进），别全篇一种句式",
    "list_heavy": "至少一半页面改成非列表结构（因果链/时间轴/双栏对比）",
    "unknown_structure": "从 structures 里选一种（logicgate map 可查）",
    "visual_mismatch": "按 logicgate map 换图形：因果→箭头链、对比→双栏、时间→时间轴…",
    "structure_unexpressed": "给这页加一个表达该结构的图形元素（并写 expresses）",
    "element_structure_mismatch": "让图形的 expresses 与页面 structure 一致，或换页结构",
    "too_many_decorations": "装饰删到 ≤2 个；每个留下的都要说得出它讲什么",
    "element_bad_expresses": "expresses 只能取 structures 里的值或 none",
    # 图片（imagefind）
    "missing_image": "按 image_plan 补齐这一页的图（imagefind pick），或改成图示并更新计划",
    "image_topic_mismatch": "换图或换查询词；图不对题比没图更糟",
    # 去 AI 味（ai_smell 结构通道）
    "AI-01": "等距三卡 → 改成「一大卡 + 一个关系图形」，或按内容换结构",
    "AI-02": "把多张小卡合并成一个承托层（她的做法：一整块大卡）",
    "AI-03": "删掉顶/底整宽色条，改用细线或留白分区",
    "AI-05": "页型轮换：相邻页不同型，页型种类 ≥ 页数×0.7",
    "AI-08": "渐变收敛到 1~2 处（只给标题字或一处主视觉）",
    "AI-23": "同一张图不要用过 2 页；需要复用就换局部放大 + 标注",
    # 版式复用
    "RC-01": "同构页太多 → 这几页至少改一半构图（分区/主视觉位置/元素组合），不是只换文字",
    "RC-02": "整本一半以上是同一版 → 每 3~4 页换一种结构",
    "RC-03": "同一张图用超过 3 页 → 换图或换裁切",
    "RC-04": "多页元素数完全相同 → 页型要跟内容关系走，别同模板换字",
    # 字体方案
    "FONT-09": "没有 10-字体方案.json → 跑 fonttool.py plan init，定好三档再排版",
    "FONT-10": "大标题字体与方案不一致 → 全篇统一成方案里的那一款",
    "FONT-11": "用了方案外字体 → 只能从这 7 款里选（方正北魏/华康魏碑/华康行楷/华文新魏/华文行楷/方正楷体/仿宋）",
    # 字体硬规则
    "FONT-01": "标题 run.font.name 留空了 → 写成内置书法体族名（继承主题会回退）",
    "FONT-02": "标题用了默认字体 → 换成内置 9 款之一（马善政/志莽行书/柳建毛草/方正北魏/华康魏碑/华康行楷/华文新魏/华文行楷/站酷小薇）",
    "FONT-03": "标题不是内置字体 → 能用，但换机器会丢字，建议换内置款",
    # 偷懒式简化（elementcheck，阈值来自标杆实测）
    "EC-01": "加一个真正的视觉构件（图/示意图形/大引文/标签块）；别用文字块凑满",
    "EC-02": "加底层处理（纸纹/浅色底/大图/色带），别在纯白底上直接摆内容",
    # 设计执行（designcheck，阈值来自标杆实测）
    "DC-01": "补中间字号级（如 36/28/22/18/16）；别用「大标题 + 小正文」的断层",
    "DC-02": "正文提到 14pt 以上；放不下就减字或拆页，不要缩字",
    "DC-03": "加一个可复用的装饰母题（细线/笔触/角标），每页 1~3 处、位置固定",
    "DC-04": "每 4~5 页放一张满版图做节奏（10~35% 的页面）",
    # 去 AI 味（ai_smell 像素通道）
    "留白率": "留白 30% → 目标 45~60%：删装饰块、缩正文、加大边距（不是缩字号）",
    "强彩饱和度": "把主色换成降饱和档（S 100 → 55~70）；纯红/纯蓝是最典型的 AI 色",
    "彩色面积": "彩色占 15~40%；过少做图示，过多收进 30% 内",
    "强彩面积": "强彩 10~30%；超过 30% 会压过文字",
    "色相簇数/页中位": "每页色相簇收到 ≤3：统一到一个色相 + 明度阶梯",
    "全篇主色相一致度": "全篇统一到一个色相（一致度 ≥90%）；每页换个主色＝没有主色",
}

ACCEPT_CMDS = {
    "flow": 'python flowcheck.py check <项目> --stage requirement',
    "flow_materials": 'python flowcheck.py check <项目> --stage materials',
    "spec": 'python specgate.py check <项目>',
    "script": 'python script2stage.py check 13-幕上呈现稿.json', 
    "content": 'python contentgate.py check --blueprint 05-内容蓝图.json --source materials\\',
    "logic": 'python logicgate.py check --blueprint 06-逻辑蓝图.json',
    "image": 'python imagefind.py check --plan image_plan.json --images images',
    "aismell": 'python ai_smell.py report <deck.pptx>',
    "design": 'python designcheck.py check <deck.pptx>',
    "score": 'python score.py rate <deck.pptx> --renders <renders>',
    "vision": 'python judge.py gate --deck <deck.pptx> --labels <vision_labels.jsonl>',
    "element": 'python elementcheck.py check <deck.pptx>',
    "font": 'python fonttool.py check-deck <deck.pptx>',
    "fontplan": 'python fonttool.py plan check --plan 10-字体方案.json --deck <deck.pptx>',
    "repeat": 'python repeatcheck.py check <deck.pptx>',
    "aismell_pixels": 'python ai_smell.py pixels <renders目录>',
}

LINE_RE = re.compile(r"^\s*(✗|·)\s*(?:提示\s*)?(?:\[([^\]]+)\])?\s*([A-Za-z0-9_\-()（） ]+?)?[：:]\s*(.*)$")
CODE_RE = re.compile(r"([A-Za-z][A-Za-z0-9_\-]*)\s*$")


@dataclass
class Ticket:
    gate: str
    level: str          # error / warn
    code: str
    slide: str
    message: str
    fix: str
    accept: str


@dataclass
class Round:
    no: int
    ts: str
    errors: int
    warns: int
    codes: dict[str, int] = field(default_factory=dict)
    notes: str = ""


# ---------------------------------------------------------------- 定位门禁

GATE_DIR_ALIAS = {"ai_smell": "aismell", "designcheck": "designcheck", "score": "aesthetic",
                   "judge": "vision", "elementcheck": "elementcheck", "fonttool": "fonts", "repeatcheck": "repeatcheck"}


def find_gate(name: str) -> Path | None:
    """按顺序找：同一目录（安装后）→ 开发期 new/<name>/ → 兄弟技能 assets。"""
    folder = GATE_DIR_ALIAS.get(name, name)
    candidates = [ROOT / f"{name}.py",                     # 安装后：同目录
                  ROOT / folder / f"{name}.py",            # 安装后：子目录（fonts/）
                  ROOT.parent / folder / f"{name}.py"]     # 开发期：new/<name>/
    # 兄弟技能：imagefind 装在 <skills>/ppt-image-sourcing/assets
    for sibling in ("ppt-pipeline", "ppt-image-sourcing"):
        candidates.append(ROOT.parent.parent / sibling / "assets" / f"{name}.py")   # 安装版
        # 开发树是点号平铺（debug\ppt-image-sourcing.assets\imagefind.py），
        # 少了这一条，从 debug 跑 rework 的 image 关永远 exit=127（2026-11-29 实测）。
        candidates.append(ROOT.parent / f"{sibling}.assets" / f"{name}.py")
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def _load_contract():
    """载入问题契约模块（开发期兄弟目录 / 安装后同目录都支持）。"""
    import importlib.util
    for path in (ROOT.parent / "contract" / "contract.py", ROOT / "contract.py"):
        if path.is_file():
            spec = importlib.util.spec_from_file_location("contract", path)
            module = importlib.util.module_from_spec(spec)
            sys.modules["contract"] = module
            spec.loader.exec_module(module)  # type: ignore[union-attr]
            return module
    return None


def _run_gate_raw(name: str, args: list[str]) -> tuple[int, str]:
    gate = find_gate(name)
    if gate is None:
        return 127, ""
    proc = subprocess.run([sys.executable, str(gate), *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")

_CONTRACT_REPORTS: list = []


def run_gate(name, args):
    """执行门禁；同时把输出归一成契约（失败不影响门禁本身）。"""
    code, text = _run_gate_raw(name, args)
    contract = _load_contract()
    if contract is not None:
        try:
            target = next((str(a) for a in reversed(args) if str(a).endswith((".pptx", ".json"))), "")
            report = contract.normalize(name, text, target, code)
            _CONTRACT_REPORTS.append(report)
        except Exception:  # noqa: BLE001 - 契约失败绝不影响门禁
            pass
    return code, text


def write_contract(project: Path, tickets: list | None = None) -> Path | None:
    contract = _load_contract()
    if contract is None:
        return None
    merged = contract.merge(_CONTRACT_REPORTS) if _CONTRACT_REPORTS else contract.Report("merged", "")
    # rework 自己产生的条目（SCORE / FONT-09 / VISION_MISSING）也要进契约
    # 归一化与 rework 票据是同源的，按 (规则号, 页码) 去重，避免同一问题进两条
    seen = {(i.rule_id, i.slide) for i in merged.issues}
    for ticket in tickets or []:
        key = (ticket.code, int(ticket.slide) if str(ticket.slide).isdigit() else 0)
        if key in seen:
            continue
        merged.issues.append(contract.Issue(
            rule_id=ticket.code or f"GATE-{ticket.gate}", severity=ticket.level,
            slide=key[1], message=ticket.message, fix=ticket.fix, gate=ticket.gate))
        seen.add(key)
    merged.issues.sort(key=lambda i: (i.severity != "error", i.slide, i.rule_id))
    return merged.write(project / "gates-report.json")



def parse_output(text: str) -> list[tuple[str, str, str, str]]:
    """把门禁输出解析成 (level, slide, code, message)。"""
    out: list[tuple[str, str, str, str]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith(("✗", "·")):
            continue
        level = "error" if line.startswith("✗") else "warn"
        body = line.lstrip("✗·").strip()
        if body.startswith("提示"):
            body = body[2:].strip()
        slide = ""
        if body.startswith("[") and "]" in body:
            slide, body = body[1:body.index("]")], body[body.index("]") + 1:].strip()
        code, message = "", body
        if "：" in body or ":" in body:
            sep = "：" if "：" in body else ":"
            head, _, tail = body.partition(sep)
            head = head.strip()
            if re.fullmatch(r"[A-Za-z0-9_\-()（） ]{2,40}", head or ""):
                code, message = head, tail.strip()
        # "提示 [第03页] notes_thin：xxx" 这种，head 里可能带"提示"
        code = re.sub(r"^提示\s*", "", code).strip()
        out.append((level, slide, code, message))
    return out


def fix_for(code: str, message: str) -> str:
    if code in FIX_HINTS:
        return FIX_HINTS[code]
    for key, hint in FIX_HINTS.items():
        if code and (key in code or code in key):
            return hint
        if key and key in message:
            return hint
    return "按门禁提示改；改完用同一命令复验"


# ---------------------------------------------------------------- 汇总

def collect(project: Path) -> tuple[list[Ticket], dict[str, int]]:
    """跑所有能跑的门禁，返回返工项与各门禁的 exit code。"""
    tickets: list[Ticket] = []
    codes: dict[str, int] = {}

    spec = project / "02-需求规格.json"
    if spec.is_file():
        code, text = run_gate("flowcheck", ["check", str(project)])
        codes["flow"] = code
        for level, slide, code_name, message in parse_output(text):
            tickets.append(Ticket("flow", level, code_name, slide, message,
                                  fix_for(code_name, message), ACCEPT_CMDS["flow"]))

    # 规范关（2026-11-30）：类型落档 / 引用能对回原文 / 每页锚点与版式理由。
    # exit 3 = 未评估（老工程），给一条 warn 而不是沉默 —— 「少声明就没有要求」
    # 是这个项目栽过的坑（A4 配图底线），沉默等于放行。
    code, text = run_gate("specgate", ["check", str(project)])
    codes["spec"] = code
    if code == 3:
        tickets.append(Ticket("spec", "warn", "SPEC_MISSING", "",
                              "规范关未做（未评估 ≠ 通过）：没有 11-规范引用.json / 12-页锚点.json",
                              "python specgate.py template <项目> → 填引用与每页锚点",
                              ACCEPT_CMDS["spec"]))
    elif code == 2:
        parsed = parse_output(text)
        for level, slide, code_name, message in parsed:
            # level 由行首（✗ / ·）决定：提示不能被升级成必修
            tickets.append(Ticket("spec", level, code_name or "SPEC", slide, message,
                                  "类型落档 / 引用对回原文行号 / 每页写清锚点与版式理由",
                                  ACCEPT_CMDS["spec"]))
        if not parsed:
            first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "规范关未通过")
            tickets.append(Ticket("spec", "error", "SPEC", "", first,
                                  "见 specgate.py check 的输出", ACCEPT_CMDS["spec"]))
    elif code not in (0, 3):
        # 异常退出（缺 type_profiles、路径错…）：绝不能静默 ——
        # 「没跑」和「通过」必须分得开，否则安装版会假装全绿。
        first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
        tickets.append(Ticket("spec", "error", "SPEC_ERROR", "",
                              f"规范关异常退出（exit {code}）{('：' + first) if first else ''}",
                              "先修门禁本身（缺 assets/type_profiles.json？路径错？）",
                              ACCEPT_CMDS["spec"]))

    # 讲稿关（2026-11-30，仅宣讲型）：稿子 → 幕上呈现语言。
    # 非宣讲型一律不加载 —— 不许为一个类型改所有人的流程。
    speech = project / "13-幕上呈现稿.json"
    is_speech = False
    spec_json = project / "02-需求规格.json"
    if spec_json.is_file():
        try:
            _sp = json.loads(spec_json.read_text(encoding="utf-8-sig"))
            _dt = str((_sp.get("context") or {}).get("deck_type") or _sp.get("deck_type") or "")
            is_speech = any(k in _dt for k in ("宣讲", "微党课", "思政宣讲"))
        except Exception:
            is_speech = False
    if is_speech:
        if not speech.is_file():
            tickets.append(Ticket("script", "error", "SCRIPT_MISSING", "",
                                  "宣讲型没有 13-幕上呈现稿.json：稿子不许直接搬到幕上",
                                  "python script2stage.py skeleton <稿子> --out 13-幕上呈现稿.json，再逐页定意象",
                                  ACCEPT_CMDS["script"]))
        else:
            code, text = run_gate("script2stage", ["check", str(speech)])
            codes["script"] = code
            if code == 2:
                parsed = parse_output(text)
                for level, slide, code_name, message in parsed:
                    tickets.append(Ticket("script", level, code_name or "SCRIPT", slide, message,
                                          "主字写成『东西的名字』，把句子放进 to_oral",
                                          ACCEPT_CMDS["script"]))
                if not parsed:
                    first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "讲稿关未通过")
                    tickets.append(Ticket("script", "error", "SCRIPT", "", first,
                                          "见 script2stage.py check 输出", ACCEPT_CMDS["script"]))
            elif code not in (0, 3):
                tickets.append(Ticket("script", "error", "SCRIPT_ERROR", "",
                                      f"讲稿关异常退出（exit {code}）",
                                      "先修门禁本身", ACCEPT_CMDS["script"]))

    blueprint = project / "05-内容蓝图.json"
    if blueprint.is_file():
        args = ["check", "--blueprint", str(blueprint)]
        materials = project / "materials"
        if materials.is_dir():
            args += ["--source", str(materials)]
        code, text = run_gate("contentgate", args)
        codes["content"] = code
        for level, slide, code_name, message in parse_output(text):
            tickets.append(Ticket("content", level, code_name, slide, message,
                                  fix_for(code_name, message), ACCEPT_CMDS["content"]))

    logic = project / "06-逻辑蓝图.json"
    if logic.is_file():
        code, text = run_gate("logicgate", ["check", "--blueprint", str(logic)])
        codes["logic"] = code
        for level, slide, code_name, message in parse_output(text):
            tickets.append(Ticket("logic", level, code_name, slide, message,
                                  fix_for(code_name, message), ACCEPT_CMDS["logic"]))

    plan = project / "image_plan.json"
    images = project / "images"
    if plan.is_file() and images.is_dir():
        code, text = run_gate("imagefind", ["check", "--plan", str(plan), "--images", str(images)])
        codes["image"] = code
        for level, slide, code_name, message in parse_output(text):
            tickets.append(Ticket("image", level, code_name, slide, message,
                                  fix_for(code_name, message), ACCEPT_CMDS["image"]))

    decks = sorted([*project.glob("*.pptx"), *project.glob("out/*.pptx"),
                    *project.glob("out/**/*.pptx")],
                   key=lambda p: p.stat().st_size, reverse=True)
    if decks:
        code, text = run_gate("ai_smell", ["report", str(decks[0])])
        codes["aismell"] = code
        for level, slide, code_name, message in parse_output(text):
            tickets.append(Ticket("aismell", level, code_name, slide, message,
                                  fix_for(code_name, message), ACCEPT_CMDS["aismell"]))

    if decks:
        code, text = run_gate("designcheck", ["check", str(decks[0])])
        codes["design"] = code
        for level, slide, code_name, message in parse_output(text):
            tickets.append(Ticket("design", level, code_name, slide, message,
                                  fix_for(code_name, message), ACCEPT_CMDS["design"]))

        # 美学评判（标杆吻合度）：低于阈值就是 error
        score_args = ["rate", str(decks[0])]
        renders = project / "renders"
        if renders.is_dir():
            score_args += ["--renders", str(renders), "--pattern", "*"]
        code, text = run_gate("score", score_args)
        codes["score"] = code
        if code != 0:
            verdict = next((line.strip() for line in text.splitlines() if "结论：" in line), "美学分未达标")
            tickets.append(Ticket("score", "error", "SCORE", "", verdict,
                                  "看 score.py rate 输出的『最弱三项』：按维度改（版式/字号/色彩/装饰/图片）",
                                  ACCEPT_CMDS["score"]))

        # 字体方案：开工前必须定三档，且成品只用这 7 款
        plan_file = project / "10-字体方案.json"
        if not plan_file.is_file():
            codes["fontplan"] = 2
            tickets.append(Ticket("fontplan", "error", "FONT-09", "",
                                  "没有 10-字体方案.json：开工前必须先定 大标题/小标题/正文",
                                  "跑 fonttool.py plan init，改好再排版", ACCEPT_CMDS["fontplan"]))
        else:
            code, text = run_gate("fonttool", ["plan", "check", "--plan", str(plan_file),
                                               "--deck", str(decks[0])])
            codes["fontplan"] = code
            for level, slide, code_name, message in parse_output(text):
                tickets.append(Ticket("fontplan", level, code_name, slide, message,
                                      fix_for(code_name, message), ACCEPT_CMDS["fontplan"]))

        # 字体硬规则：标题必须是内置书法体（默认字体 = error）
        code, text = run_gate("fonttool", ["check-deck", str(decks[0])])
        codes["font"] = code
        for level, slide, code_name, message in parse_output(text):
            tickets.append(Ticket("font", level, code_name, slide, message,
                                  fix_for(code_name, message), ACCEPT_CMDS["font"]))

        # 版式轮换：同一套版反复用 = error
        code, text = run_gate("repeatcheck", ["check", str(decks[0])])
        codes["repeat"] = code
        for level, slide, code_name, message in parse_output(text):
            tickets.append(Ticket("repeat", level, code_name, slide, message,
                                  fix_for(code_name, message), ACCEPT_CMDS["repeat"]))

        # 偷懒式简化（元素承载）：不是嫌简约，是嫌没做完
        code, text = run_gate("elementcheck", ["check", str(decks[0])])
        codes["element"] = code
        for level, slide, code_name, message in parse_output(text):
            tickets.append(Ticket("element", level, code_name, slide, message,
                                  fix_for(code_name, message), ACCEPT_CMDS["element"]))

        # 视觉门禁：判定权在「看图」，它不过就不许交付
        label_candidates = [project / "vision_labels.jsonl",
                            project.parent.parent / "dataset" / "vision" / "vision_labels.jsonl"]
        labels = next((p for p in label_candidates if p.is_file()), None)
        gate_args = ["gate", "--deck", str(decks[0])]
        if labels:
            gate_args += ["--labels", str(labels)]
        code, text = run_gate("judge", gate_args)
        codes["vision"] = code
        if code == 2:
            parsed = parse_output(text)
            for level, slide, code_name, message in parsed:
                tickets.append(Ticket("vision", "error", code_name or "VISION", slide, message,
                                      "按视觉评审指出的问题改（哪一页、哪个位置、加/删/移/放大）",
                                      ACCEPT_CMDS["vision"]))
            if not parsed:
                first = next((line.strip() for line in text.splitlines() if line.strip()), "视觉评审未通过")
                tickets.append(Ticket("vision", "error", "VISION", "", first,
                                      "按视觉评审指出的问题改", ACCEPT_CMDS["vision"]))
        elif code == 3:
            tickets.append(Ticket("vision", "warn", "VISION_MISSING", "",
                                  "还没做视觉评审（sheet → 看图 → record），规则分不能替代看图",
                                  "跑 judge.py sheet → 看图 → record", ACCEPT_CMDS["vision"]))

    renders = project / "renders"
    if renders.is_dir() and any(renders.glob("*.png")):
        code, text = run_gate("ai_smell", ["pixels", str(renders)])
        codes["aismell_pixels"] = code
        for level, slide, code_name, message in parse_output(text):
            if level == "error" or "命中" in message or "✗" in message:
                tickets.append(Ticket("aismell_pixels", level, code_name, slide, message,
                                      fix_for(code_name, message), ACCEPT_CMDS["aismell_pixels"]))
    try:
        write_contract(project, tickets)
    except Exception:  # noqa: BLE001
        pass
    return tickets, codes


def load_log(project: Path) -> list[Round]:
    path = project / LOG_JSON
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    return [Round(**item) for item in data.get("rounds", [])]


def save_log(project: Path, rounds: list[Round]) -> None:
    path = project / LOG_JSON
    path.write_text(json.dumps({"rounds": [asdict(r) for r in rounds]}, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")


def write_tickets(project: Path, tickets: list[Ticket], summary: dict) -> None:
    payload = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "round": summary["round"],
        "errors": summary["errors"],
        "warns": summary["warns"],
        "stalled": summary.get("stalled", False),
        "regressed": summary.get("regressed", False),
        "tickets": [asdict(t) for t in tickets],
    }
    (project / TICKET_JSON).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                                       encoding="utf-8")

    lines = [f"# 返工单 · 第 {summary['round']} 轮", "",
             f"> {payload['generated_at']}　error {summary['errors']}　提示 {summary['warns']}"]
    if payload["regressed"]:
        lines.append("> ⚠️ **本轮比上一轮更差**：先确认是不是改坏了（看最后一条 error 的改动范围）。")
    if payload["stalled"]:
        lines.append("> ⚠️ **连续两轮同一批问题没减少**：别再微调，换策略（结构性问题通常要重写这一页）。")
    lines.append("")
    errors = [t for t in tickets if t.level == "error"]
    warns = [t for t in tickets if t.level == "warn"]
    if errors:
        lines += ["## 必修（error）", "", "| # | 门禁 | 位置 | 问题 | 改法 |", "| --- | --- | --- | --- | --- |"]
        for i, t in enumerate(errors, 1):
            lines.append(f"| {i} | {t.gate} | {(t.slide or '—')} | {t.code} {t.message[:60]} | {t.fix} |")
        lines += ["", "改完复验："]
        for gate, cmd in ACCEPT_CMDS.items():
            if any(t.gate == gate for t in errors):
                lines.append(f"- `{cmd}`")
    if warns:
        lines += ["", "## 建议（提示）", ""]
        for t in warns[:20]:
            lines.append(f"- [{(t.slide or '—')}] {t.code}：{t.message[:60]} → {t.fix}")
    (project / TICKET_MD).write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- 命令

def cmd_run(args: argparse.Namespace) -> int:
    project = Path(args.project)
    if not project.is_dir():
        raise SystemExit(f"✗ 项目目录不存在：{project}")
    tickets, codes = collect(project)
    errors = [t for t in tickets if t.level == "error"]
    warns = [t for t in tickets if t.level == "warn"]

    rounds = load_log(project)
    previous = rounds[-1] if rounds else None
    code_counts: dict[str, int] = {}
    for ticket in errors:
        code_counts[ticket.code] = code_counts.get(ticket.code, 0) + 1

    regressed = bool(previous and len(errors) > previous.errors)
    stalled = bool(previous and len(errors) == previous.errors
                   and code_counts == previous.codes and len(errors) > 0)
    summary = {"round": len(rounds) + 1, "errors": len(errors), "warns": len(warns),
               "stalled": stalled, "regressed": regressed}
    rounds.append(Round(no=summary["round"],
                        ts=datetime.now().astimezone().isoformat(timespec="seconds"),
                        errors=len(errors), warns=len(warns), codes=code_counts))
    save_log(project, rounds)
    write_tickets(project, tickets, summary)

    print(f"第 {summary['round']} 轮：error {len(errors)}，提示 {len(warns)}"
          + ("（检测到回归）" if regressed else "") + ("（打转中）" if stalled else ""))
    for gate, code in codes.items():
        print(f"  {gate:<14} exit={code}")
    if errors:
        print("\n必修（前 8 条，完整见 返工单.md）：")
        for t in errors[:8]:
            print(f"  ✗ [{(t.slide or '全篇')}] {t.code}：{t.message[:52]}")
            print(f"      → {t.fix}")
    else:
        print("\n所有门禁通过，可以签收：python rework.py accept <项目> --note \"...\"")
    print(f"\n已写 {TICKET_MD} / {TICKET_JSON} / {LOG_JSON}")
    return 3 if stalled else (2 if errors else 0)


def cmd_status(args: argparse.Namespace) -> int:
    project = Path(args.project)
    rounds = load_log(project)
    if not rounds:
        print("还没有跑过：python rework.py run <项目>")
        return 0
    print(f"项目：{project.name}　共 {len(rounds)} 轮")
    print(f"{'轮':>3}{'时间':>22}{'error':>7}{'提示':>6}   命中码")
    for r in rounds:
        top = ", ".join(f"{k}x{v}" for k, v in list(r.codes.items())[:4])
        print(f"{r.no:>3}{r.ts[:19]:>22}{r.errors:>7}{r.warns:>6}   {top}")
    last, prev = rounds[-1], (rounds[-2] if len(rounds) > 1 else None)
    if last.errors == 0:
        print("\n✓ 当前全绿")
    elif prev and last.errors >= prev.errors and last.codes == prev.codes:
        print("\n⚠️ 打转：连续轮次的 error 数没降。别微调了，回头看这一页的结构。")
    elif prev and last.errors > prev.errors:
        print("\n⚠️ 回归：这轮比上轮更差，先回滚再改。")
    else:
        print(f"\n还有 {last.errors} 个 error 待清。")
    return 0


def cmd_accept(args: argparse.Namespace) -> int:
    project = Path(args.project)
    tickets, _codes = collect(project)
    errors = [t for t in tickets if t.level == "error"]
    if errors:
        print(f"✗ 还有 {len(errors)} 个 error，不能签收")
        for t in errors[:5]:
            print(f"  ✗ {t.code}：{t.message[:60]}")
        return 2
    rounds = load_log(project)
    if rounds:
        rounds[-1].notes = args.note or "已签收"
        save_log(project, rounds)
    print(f"✓ 签收：{project.name}（{args.note or '全绿'}）")
    return 0


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        sys.stderr.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass

    parser = argparse.ArgumentParser(description="打回闭环：跑门禁 → 出返工单 → 记轮次")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("run", help="跑全部门禁并写返工单")
    p.add_argument("project")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("status", help="看轮次、是否回归或打转")
    p.add_argument("project")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("accept", help="全绿后签收")
    p.add_argument("project")
    p.add_argument("--note", default="")
    p.set_defaults(func=cmd_accept)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
