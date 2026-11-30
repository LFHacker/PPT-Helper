#!/usr/bin/env python3
"""flowcheck —— PPT 生产流程的机检门槛。

解决一个真实痛点：**"我确认过了"这句话不可验**。
所以把"读材料 → 需求分析 → 问清楚 → 收材料 → 做"里的前三道，落成可机检的状态文件：

    01-输入盘点.md      读了什么（人读）
    02-需求规格.json    需求与假设、待确认问题（机读，门禁看这个）
    03-需求确认单.md    给用户点头的那一页（人读）
    04-材料清单.json    收了哪些文字/图片（机读）
    images/             图片 + image_sources.json（imagefind 写）

三道门禁：
    requirement  需求关：必填项齐、无阻塞问题、假设全部获批 —— 不通过不许开始收材料
    materials    材料关：材料清单有来源与用途；需要配图时图片与其清单都存在
    delivery     交付关：交付件齐全（交给 ppt-master 的门禁与 imagefind check 之前的一道粗筛）

用法：
    python flowcheck.py init <项目目录>
    python flowcheck.py check <项目目录> --stage requirement
    python flowcheck.py check <项目目录> --stage materials
    python flowcheck.py status <项目目录>
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

SPEC_NAME = "02-需求规格.json"
INVENTORY_NAME = "01-输入盘点.md"
CONFIRM_NAME = "03-需求确认单.md"
MATERIALS_NAME = "04-材料清单.json"
IMAGES_DIR = "images"
ENV_NAME = "00-环境自检.json"
DSH_HOME = Path(os.environ.get("DSH_HOME") or (Path.home() / ".dsh"))
IMAGE_PLAN_NAME = "image_plan.json"
BLUEPRINT_GLOBS = ("05-内容蓝图.json", "*内容蓝图*.json", "05-*.json")

# 技能包硬底线 A4：这几类页面必须有图。要豁免，必须在 image_plan.json 该页写 exempt_reason。
# ⚠ 与 ppt-image-sourcing/assets/imagefind.py 的同名常量必须一致
#   （new/tests/test_image_a4.py 有断言守着；改一处必须改两处）。
IMAGE_REQUIRED_ROLES = {"cover": "封面", "section": "章节页", "ending": "结尾/致谢页",
                        "closing": "结尾/致谢页"}

# 需求关必须填的上下文字段（其余可推导，这四个推导不出来）
REQUIRED_CONTEXT = {
    "topic": "讲什么（课题/主题）",
    "audience": "讲给谁听",
    "occasion": "什么场合（讲课比赛/答辩/汇报/纯授课/宣讲）",
}
# 二者至少给一个：时控或目标页数
REQUIRED_EITHER = ("duration_min", "pages_target")

# 每条需求/假设"从哪来的"——v3.2 起必填。用户口径：
# 不必为了凑数而提问、有必要才问；但没问就定了的，必须交代依据。
SOURCE_KINDS = {
    "user": "用户明确说过（原话）",
    "delegation": "派单方/上级会话下发的任务书",
    "material": "用户材料里写着的",
    "default": "行业默认（低风险，标「按默认走，可改」）",
    "inferred": "据上下文推断（必须在 note 写清怎么推的）",
}


class FlowError(RuntimeError):
    """可预期失败：打印原因并非 0 退出。"""


SPEC_TEMPLATE = {
    "project": "",
    "created": "",
    "context": {
        "topic": "",
        "subject": "",
        "audience": "",
        "occasion": "",
        "duration_min": 0,
        "pages_target": 0,
        "language": "zh-CN",
        "deck_type": "",
    },
    "requirements": [],
    "assumptions": [],
    "open_questions": [],
    "constraints": {"must_include": [], "must_avoid": [], "deliverables": []},
    "needs_images": False,
    "materials_confirmed": False,
}


def _spec_path(root: Path) -> Path:
    return root / SPEC_NAME


def load_spec(root: Path) -> dict:
    path = _spec_path(root)
    if not path.is_file():
        raise FlowError(f"找不到需求规格：{path}（先运行 flowcheck.py init）")
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise FlowError(f"需求规格不是合法 JSON：{path}（{exc}）") from exc


def save_spec(root: Path, spec: dict) -> None:
    _spec_path(root).write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- init

def cmd_init(args: argparse.Namespace) -> int:
    root = Path(args.dir)
    root.mkdir(parents=True, exist_ok=True)
    spec = json.loads(json.dumps(SPEC_TEMPLATE))
    spec["project"] = args.name or root.name
    spec["created"] = datetime.now().astimezone().isoformat(timespec="seconds")
    if _spec_path(root).exists() and not args.force:
        raise FlowError(f"{SPEC_NAME} 已存在；要覆盖请加 --force")
    save_spec(root, spec)

    inventory = root / INVENTORY_NAME
    if not inventory.exists():
        inventory.write_text(
            "# 01 输入盘点\n\n"
            "| # | 材料/提示词 | 类型 | 能读到什么 | 关键要求（编号） |\n"
            "| --- | --- | --- | --- | --- |\n"
            "| 1 |  |  |  |  |\n\n"
            "## 用户原话里的硬要求（逐条编号，后面每页要能追溯）\n\n"
            "- R1：\n\n"
            "## 读不出来的东西（→ 进 02 的 open_questions）\n\n"
            "- \n",
            encoding="utf-8")

    confirm = root / CONFIRM_NAME
    if not confirm.exists():
        confirm.write_text(
            "# 03 需求确认单（让用户点头的那一页）\n\n"
            "| 项 | 确认结果 | 来源 |\n| --- | --- | --- |\n"
            "| 讲什么 |  |  |\n| 讲给谁 |  |  |\n| 什么场合 |  |  |\n| 限时 |  |  |\n"
            "| 页数 |  |  |\n| 必须出现 |  |  |\n| 必须避免 |  |  |\n| 配图 |  |  |\n| 交付物 |  |  |\n\n"
            "## 我的假设（请逐条确认或否掉）\n\n| # | 假设 | 依据 | 已获批 |\n| --- | --- | --- | --- |\n\n"
            "## 待你回答的问题\n\n| # | 问题 | 阻塞 | 回答 |\n| --- | --- | --- | --- |\n",
            encoding="utf-8")

    materials = root / MATERIALS_NAME
    if not materials.exists():
        materials.write_text(json.dumps({
            "items": [],
            "note": "每条材料写清：类型/来源/用途/是否已核验。图片另由 imagefind 写 image_sources.json。"
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    (root / IMAGES_DIR).mkdir(exist_ok=True)
    print(f"已在 {root} 建好流程骨架：")
    for name in (INVENTORY_NAME, SPEC_NAME, CONFIRM_NAME, MATERIALS_NAME, IMAGES_DIR + "/"):
        print(f"  - {name}")
    print("下一步：填 02-需求规格.json，然后 flowcheck.py check --stage requirement")
    return 0


# ---------------------------------------------------------------- 门禁

def gate_requirement(spec: dict) -> tuple[list[str], list[str]]:
    """需求关：能不能开始收材料。"""
    errors: list[str] = []
    warnings: list[str] = []
    ctx = spec.get("context", {}) or {}
    for key, label in REQUIRED_CONTEXT.items():
        if not str(ctx.get(key) or "").strip():
            errors.append(f"需求缺失：{key}（{label}）")
    if not any(ctx.get(key) for key in REQUIRED_EITHER):
        errors.append("需求缺失：duration_min 与 pages_target 至少给一个（否则页数无从推导）")

    for q in spec.get("open_questions", []) or []:
        if not q.get("blocking", True):
            continue
        if not q.get("asked"):
            errors.append(f"有阻塞问题还没问用户：{q.get('id')} {q.get('question')}")
        elif not str(q.get("answer") or "").strip():
            errors.append(f"阻塞问题问了但没答案：{q.get('id')} {q.get('question')}")

    for req in spec.get("requirements", []) or []:
        if not req.get("confirmed"):
            errors.append(f"需求未确认：{req.get('id')} {req.get('text')}")

    for a in spec.get("assumptions", []) or []:
        if not a.get("confirmed"):
            errors.append(f"假设未经用户批准不许当事实用：{a.get('id')} {a.get('text')}")

    # ---- 来源与依据（v3.2）----
    # 用户口径（2026-11-29）：**不必为了凑数而提问**，有必要/关系重大时才问；
    # 但"没问就定了"的，必须交代它是从哪来的 —— 否则就是凭空拍板。
    # 不强制"必须有一条阻塞问题"，只强制"每条都得说清来源"。
    src_stat: dict[str, int] = {}
    missing_src: list[str] = []
    for kind, items in (("需求", spec.get("requirements") or []),
                        ("假设", spec.get("assumptions") or [])):
        for it in items:
            src = str(it.get("source") or "").strip().lower()
            iid = it.get("id") or "?"
            if not src:
                missing_src.append(f"{kind} {iid}")
                continue
            if src not in SOURCE_KINDS:
                errors.append(f"来源写法不认：{kind} {iid} 的 source=「{src}」，"
                              f"只能是 {'/'.join(SOURCE_KINDS)}")
                continue
            src_stat[src] = src_stat.get(src, 0) + 1
            # 推断/默认 = 没问就定了：必须写依据（按什么默认、怎么推的）
            if src in ("default", "inferred") and not str(it.get("note") or "").strip():
                errors.append(f"没问就定了，但没写依据：{kind} {iid}"
                              f"（source={src}，请补 note：「按什么默认/据什么推的，可改」）")

    if missing_src:
        warnings.append(f"{len(missing_src)} 条没有标注来源（source）："
                        f"{'、'.join(missing_src[:6])}"
                        f"{' 等' if len(missing_src) > 6 else ''} —— 旧格式不拦，"
                        f"但交代不清来源就等于凭空拍板")
    if src_stat and not src_stat.get("user"):
        detail = "、".join(f"{k}×{v}" for k, v in sorted(src_stat.items()))
        warnings.append(f"本次需求 **0 条来自最终用户**（{detail}）—— 不算错，"
                        f"但确认单必须写清「确认人是谁」，交付时也要告知用户哪些是替他定的")

    if not spec.get("requirements"):
        warnings.append("requirements 为空：确认单里连一条编号要求都没有，容易漏需求")
    if not ctx.get("deck_type"):
        warnings.append("deck_type 未填：类型（讲课比赛/答辩/汇报/纯授课）会在读规范时再定")
    return errors, warnings


def _pages_with_roles(root: Path) -> list[dict]:
    """读内容蓝图每页的 role —— 这是"哪页是封面/章节页"的唯一真源。

    读不到蓝图或没有 role，就返回空列表：此时**不做 A4 判断**（不猜），
    但会由调用方给一条提示，让 agent 知道这道关没真正检查。
    """
    for pattern in BLUEPRINT_GLOBS:
        for path in sorted(root.glob(pattern)):
            if not path.is_file():
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8-sig"))
            except (json.JSONDecodeError, OSError):
                continue
            slides = data.get("slides") or data.get("pages") or []
            pages = []
            for item in slides:
                no = str(item.get("no") or item.get("slide") or "").strip()
                if not no:
                    continue
                pages.append({"no": no,
                              "role": str(item.get("role") or "").strip().lower(),
                              "title": str(item.get("title") or "")})
            if pages:
                return pages
    return []


def gate_materials(root: Path, spec: dict) -> tuple[list[str], list[str]]:
    """材料关：能不能开始做页面。"""
    errors: list[str] = []
    warnings: list[str] = []
    path = root / MATERIALS_NAME
    if not path.is_file():
        errors.append(f"缺少材料清单：{MATERIALS_NAME}")
        return errors, warnings
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        errors.append(f"材料清单不是合法 JSON（{exc}）")
        return errors, warnings

    items = data.get("items", []) or []
    for i, item in enumerate(items, 1):
        if not str(item.get("kind") or "").strip():
            errors.append(f"材料 #{i} 缺 kind（text/image/data）")
        if not str(item.get("source") or "").strip():
            errors.append(f"材料 #{i} 缺 source（从哪来：用户材料/原文/网页）")
        if not str(item.get("purpose") or "").strip():
            errors.append(f"材料 #{i} 缺 purpose（用在哪一页/哪个论点）")
    if not items:
        warnings.append("材料清单为空：确认是不是真的没有文字/数据要整理")

    if spec.get("needs_images"):
        images_dir = root / IMAGES_DIR
        manifest = images_dir / "image_sources.json"
        if not manifest.is_file():
            errors.append("声明了 needs_images，但 images/image_sources.json 不存在（配图还没收，或没收进清单）")
        else:
            try:
                entries = json.loads(manifest.read_text(encoding="utf-8-sig")).get("items", []) or []
            except json.JSONDecodeError:
                entries = []
                errors.append("image_sources.json 不是合法 JSON")
            if not entries:
                errors.append("needs_images 为真，但图片清单为空")
            missing = [e.get("filename") for e in entries if e.get("filename") and not (images_dir / e["filename"]).is_file()]
            if missing:
                errors.append(f"清单里有 {len(missing)} 张图在磁盘上不存在：{', '.join(map(str, missing[:5]))}")

    # ---- 技能包硬底线 A4：封面 / 每张章节页 / 结尾页必须有图（或写明豁免理由）----
    # 为什么挂在这里：以前 needs_image 完全由 agent 手填，**少声明 = 门禁永远绿**。
    # 实测一本 20 页稿子只声明 3 页要图，封面和 4 个章节页全是纯文字，imagefind check 照样 exit 0。
    pages = _pages_with_roles(root)
    if not pages:
        warnings.append("读不到内容蓝图的 role：跳过「封面/章节页必须有图」的 A4 检查 —— 这不算通过，"
                        "只是没查（先给 05-内容蓝图.json 每页写 role）")
        return errors, warnings

    required = [p for p in pages if p["role"] in IMAGE_REQUIRED_ROLES]
    plan_path = root / IMAGE_PLAN_NAME
    if required and not plan_path.is_file():
        errors.append(f"有 {len(required)} 个封面/章节页/结尾页，但缺少 {IMAGE_PLAN_NAME}："
                      f"先跑 imagefind.py plan --blueprint … 声明哪几页要图")
        return errors, warnings
    if plan_path.is_file():
        try:
            plan_items = {str(i.get("slide")): i
                          for i in json.loads(plan_path.read_text(encoding="utf-8-sig")).get("items", [])}
        except json.JSONDecodeError:
            plan_items = {}
            errors.append(f"{IMAGE_PLAN_NAME} 不是合法 JSON")
        if plan_items:
            uncovered = [p["no"] for p in pages if p["no"] not in plan_items]
            if uncovered:
                errors.append(f"{IMAGE_PLAN_NAME} 没覆盖这些页：{', '.join(uncovered[:10])}"
                              f"（共 {len(pages)} 页，计划只有 {len(plan_items)} 项）")
            silent = []
            for page in required:
                item = plan_items.get(page["no"]) or {}
                if not item.get("needs_image") and not str(item.get("exempt_reason") or "").strip():
                    silent.append(f"P{page['no']}（{IMAGE_REQUIRED_ROLES[page['role']]}）")
            if silent:
                errors.append(
                    "技能包 A4 要求封面/每张章节页/结尾页有图，这些页既没声明要图、也没写豁免理由："
                    + "、".join(silent)
                    + "。要么补图，要么在该页写 exempt_reason"
                      "（例：模板自带满版装饰，再加图会重复）")
    return errors, warnings


def gate_env(root: Path) -> tuple[list[str], list[str]]:
    """环境关：第 1 步必须留下证据，且 ppt-master 版本要与**当前安装的**对得上。

    用户要求（2026-11-25）：**环境检查不能跳过**。以前它只是流程里的一段文字，
    跑没跑没人知道；现在跑 `envcheck.py` 会写 `00-环境自检.json`，这道关读它。
    版本对账是为了防"拿旧自检记录冒充" —— 换了 ppt-master 就必须重跑。
    """
    errors: list[str] = []
    warnings: list[str] = []
    path = root / ENV_NAME
    if not path.is_file():
        errors.append(f"缺少 {ENV_NAME}：第 1 步环境自检没跑"
                      f"（python envcheck.py --project \"{root}\"）—— 不允许跳过")
        return errors, warnings
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        errors.append(f"{ENV_NAME} 不是合法 JSON（{exc}）")
        return errors, warnings

    items = data.get("items") or []
    if not items:
        errors.append(f"{ENV_NAME} 里没有任何检查项：等于没检查")
        return errors, warnings
    for it in items:
        if it.get("required") and not it.get("ok"):
            errors.append(f"环境项未通过：{it.get('label')} —— {it.get('detail')}")
    if not data.get("pass"):
        errors.append("自检总判为未通过（pass=false）：修完重跑 envcheck")

    # ppt-master 自 2026-11-25 起停用：只有记录**明确写了 enabled=true** 才对账版本。
    # 老记录（没有这个字段）按停用处理 —— 不再让它拦住交付。
    if data.get("ppt_master_enabled") is not True:
        warnings.append("ppt-master 已停用（按 2026-11-25 决定）：不再核对它的版本")
        return errors, warnings
    recorded = str(data.get("ppt_master_version") or "").strip()
    skill = DSH_HOME / "skills" / "ppt-master" / "SKILL.md"
    current = ""
    if skill.is_file():
        text = skill.read_text(encoding="utf-8", errors="replace")[:4000]
        m = re.search(r"^\s*version:\s*\"?([\d.]+)\"?", text, flags=re.M)
        current = m.group(1) if m else ""
    if not current:
        errors.append("读不到当前安装的 ppt-master 版本：按 SKILL.md §1.1 装最新版，不许跳过")
    elif recorded != current:
        errors.append(f"自检记录写的是 ppt-master v{recorded or '?'}，当前安装的是 v{current}："
                      f"换了版本必须重跑 envcheck")
    return errors, warnings


def gate_delivery(root: Path, spec: dict) -> tuple[list[str], list[str]]:
    """交付关（粗筛）：真正的门禁在 ppt-master + imagefind check。"""
    errors: list[str] = []
    warnings: list[str] = []
    for name in ("design_spec.md", "spec_lock.md"):
        if not (root / name).is_file():
            warnings.append(f"还没看到 {name}（ppt-master 的必需输入）")
    return errors, warnings


STAGE_FILE = "13-幕上呈现稿.json"
DECLARATIVE_TYPES = ("宣讲型", "宣讲", "微党课", "思政宣讲")


def _is_speech(spec: dict) -> bool:
    """这个项目是不是宣讲型（决定要不要走第 5.5 步）。

    只在宣讲型返回 True —— 别的类型连这个文件都不该要求，
    否则就是"为了一个类型改所有人的流程"。
    """
    raw = str((spec.get("context") or {}).get("deck_type") or spec.get("deck_type") or "")
    return any(k in raw for k in DECLARATIVE_TYPES)


def gate_script(root: Path, spec: dict) -> tuple[list[str], list[str]]:
    """讲稿关（第 5.5 步）：宣讲型/逐字稿必须先出幕上呈现稿，才许进第 6 步制作。"""
    errors: list[str] = []
    warnings: list[str] = []
    if not _is_speech(spec):
        return errors, warnings          # 非宣讲型：这一关不适用，不拦
    path = root / STAGE_FILE
    if not path.is_file():
        errors.append(f"宣讲型缺 {STAGE_FILE}：稿子不许直接搬到幕上，"
                      f"先跑 script2stage.py skeleton 再逐页定意象（见 §5.5）")
        return errors, warnings
    # 文件在 → 交给 script2stage 自己判（同一套判据，不在这里重写一遍）
    gate = Path(__file__).resolve().parent / "script2stage.py"
    if not gate.is_file():
        warnings.append("找不到 script2stage.py，讲稿关未真正执行")
        return errors, warnings
    import subprocess
    proc = subprocess.run([sys.executable, str(gate), "check", str(path),
                           "--script", str(next(iter(_script_candidates(spec, root)), ""))],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode == 2:
        for line in (proc.stdout or "").splitlines():
            if line.strip().startswith("✗"):
                errors.append(line.strip().lstrip("✗ ").strip())
    elif proc.returncode not in (0, 3):
        warnings.append(f"script2stage 异常退出（{proc.returncode}），讲稿关未真正执行")
    return errors, warnings


def _script_candidates(spec: dict, root: Path):
    """原稿路径：优先 spec 里记的，其次项目 materials/ 下的第一份文档。"""
    for key in ("script", "source_script"):
        v = spec.get(key)
        if v and Path(str(v)).is_file():
            yield str(v)
    for pat in ("*.docx", "*.md", "*.txt"):
        for f in sorted((root / "materials").glob(pat)):
            yield str(f)
            return


STAGES = {
    "env": ("环境关", lambda root, spec: gate_env(root)),
    "requirement": ("需求关", lambda root, spec: gate_requirement(spec)),
    "materials": ("材料关", lambda root, spec: gate_materials(root, spec)),
    "delivery": ("交付关", lambda root, spec: gate_delivery(root, spec)),
    "script": ("讲稿关", lambda root, spec: gate_script(root, spec)),
}


def cmd_check(args: argparse.Namespace) -> int:
    root = Path(args.dir)
    if not root.is_dir():
        raise FlowError(f"目录不存在：{root}")
    stages = [args.stage] if args.stage else ["env", "requirement", "materials"]
    # 环境关是第 1 步：那时还没有 02-需求规格.json（第 3 步才写），不能拿它卡住
    spec = load_spec(root) if any(s != "env" for s in stages) else {}
    failed = False
    for stage in stages:
        label, fn = STAGES[stage]
        errors, warnings = fn(root, spec)
        for w in warnings:
            print(f"  · 提示（{label}）：{w}")
        if errors:
            failed = True
            print(f"{label}未通过：")
            for e in errors:
                print(f"  ✗ {e}")
        else:
            print(f"{label}通过")
    return 2 if failed else 0


def cmd_status(args: argparse.Namespace) -> int:
    root = Path(args.dir)
    spec = load_spec(root)
    print(f"项目：{spec.get('project') or root.name}")
    ctx = spec.get("context", {})
    print(f"  主题={ctx.get('topic') or '—'} 听众={ctx.get('audience') or '—'} "
          f"场合={ctx.get('occasion') or '—'} 页数={ctx.get('pages_target') or '—'} "
          f"时控={ctx.get('duration_min') or '—'}")
    print(f"  需求 {len(spec.get('requirements') or [])} 条；"
          f"假设 {len(spec.get('assumptions') or [])} 条；"
          f"待确认问题 {len(spec.get('open_questions') or [])} 条；"
          f"需要配图={'是' if spec.get('needs_images') else '否'}")
    for stage in ("requirement", "materials", "delivery"):
        label, fn = STAGES[stage]
        errors, _ = fn(root, spec)
        mark = "✗ 阻塞" if errors else "✓ 可过"
        print(f"  {label:<6} {mark}" + (f"（{len(errors)} 项）" if errors else ""))
    return 0


# ---------------------------------------------------------------- 入口

def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        sys.stderr.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass

    parser = argparse.ArgumentParser(description="PPT 流程门禁：需求关 / 材料关 / 交付关")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init", help="建流程骨架（盘点/需求规格/确认单/材料清单/图片目录）")
    p.add_argument("dir")
    p.add_argument("--name", default="")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("check", help="跑门禁")
    p.add_argument("dir")
    p.add_argument("--stage", choices=list(STAGES))
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("status", help="一眼看卡在哪一关")
    p.add_argument("dir")
    p.set_defaults(func=cmd_status)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except FlowError as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
