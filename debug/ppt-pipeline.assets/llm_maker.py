#!/usr/bin/env python3
"""llm_maker —— 大模型制作器：把"设计"交给 LLM，把"画"交给渲染器。

为什么不是让模型直接吐 pptx：
    直接生成二进制/压缩包不可控、不可差量改、出错难定位。
    这里让模型输出**设计描述（JSON）**——每页由若干基础元素（矩/文字/线/箭头/图/表）组成，
    坐标为 0~1 归一化；渲染器负责像素级落地。改一页只改 JSON，可复现、可审计。

调用：OpenAI 兼容的 /chat/completions，模型默认 deepseek-v4.1-flash
密钥来源（按优先级）：环境变量 DSH_BUILDER_KEY → Windows 凭据（generic）→ 本地密钥文件

用法：
    python llm_maker.py design --blueprint bp.json --benchmark b.pptx --out spec.json [--dry-run]
    python llm_maker.py render --spec spec.json --out deck.pptx
    python llm_maker.py build  --blueprint bp.json --benchmark b.pptx --out deck.pptx [--lessons lessons.md]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Emu, Inches, Pt

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

API_BASE = os.environ.get("DSH_BUILDER_BASE", "https://api.deepseek.com")
# 用户说的 "deepseek v4.1 flash"，API 里的实际 id 是 deepseek-flash
MODEL = os.environ.get("DSH_BUILDER_MODEL", "deepseek-flash")
CRED_TARGET = os.environ.get("DSH_BUILDER_CRED", "ppt-skills-builder-key")
KEY_FILE = Path(os.environ.get("DSH_BUILDER_KEY_FILE",
                               str(Path.home() / ".dsh" / "secrets" / "ppt-skills-builder-key.txt")))

TITLE_FONT = "Ma Shan Zheng"
BODY_FONT = "微软雅黑"
PALETTE = {"ink": "#3B2415", "ochre": "#A4552B", "deep": "#7A3B1D",
           "cream": "#FAF4EC", "sand": "#EFE3D4", "paper": "#F6EEE4"}

ELEMENT_VOCAB = """
可用的美术元素（都用基础图形组合出来，不要发明新的）：
- rect 色块（底层纸纹、承字块、标签条、色带）
- line 细线（标题下分隔、时间轴、书口）
- arrow 箭头（流程方向）
- badge 编号徽标 / 页码
- text 文字（title 用书法体、body 用黑体；字号只准 14/16/18/20/24/28/32/36/48/66/72）
- image 实拍图（只能用给定的素材路径）
- table 原生表格（多列信息）
- 组合用法：流程条=4 个 rect + 3 个 arrow；时间轴=line + 3 个 badge + 3 段 text；
  样机=rect 圆角 + image；标签列=竖排 rect + text
"""


class LlmError(RuntimeError):
    """可预期失败"""


def load_key() -> str:
    env = os.environ.get("DSH_BUILDER_KEY")
    if env:
        return env.strip()
    try:
        from cred import get_secret
        try:
            return get_secret(CRED_TARGET)
        except Exception:  # noqa: BLE001
            pass
    except Exception:  # noqa: BLE001
        pass
    if KEY_FILE.is_file():
        text = KEY_FILE.read_text(encoding="utf-8-sig").strip()
        if text:
            return text
    raise LlmError(f"找不到密钥：环境变量 DSH_BUILDER_KEY / Windows 凭据 {CRED_TARGET}（generic）/ {KEY_FILE}")


def call_llm(messages: list[dict], temperature: float = 0.6) -> str:
    key = load_key()
    body = json.dumps({"model": MODEL, "messages": messages, "temperature": temperature,
                       "response_format": {"type": "json_object"}}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(f"{API_BASE}/chat/completions", data=body,
                                 headers={"Content-Type": "application/json",
                                          "Authorization": f"Bearer {key}"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:500]
        raise LlmError(f"API {exc.code}：{detail}") from exc
    except urllib.error.URLError as exc:
        raise LlmError(f"网络不通：{exc.reason}") from exc
    try:
        return payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError) as exc:
        raise LlmError(f"返回结构异常：{str(payload)[:300]}") from exc


def benchmark_profile(path: Path) -> dict:
    """量出标本的可用参数（数字，不传图），作为模型的设计基线。"""
    judge = __import__("judge_cmp")
    data = judge.metrics(path)
    return {k: v for k, v in data.items() if k != "per_page"}


def build_messages(blueprint: dict, profile: dict, lessons_text: str, requirements: str,
                   vision_context: str = "") -> list[dict]:
    system = (
        "你是资深平面设计师，负责把内容蓝图设计成 PPT 版面。"
        "你只输出 JSON，不解释。坐标一律 0~1 归一化（x,y 左上角，w,h 尺寸）。"
        "硬性要求：\n"
        "1) 每页必须有视觉承载：至少 2 个非文字元素，且非文字元素面积合计 ≥0.40（整页面积=1）。\n"
        "2) 每页必须有底层（整页 rect 或整页 image），不要在白底上直接摆字。\n"
        "3) 文字面积 ≤0.25，宁可少写字、把意思放进图形。\n"
        "4) 字号只从 14/16/18/20/24/28/32/36/48/66/72 里取；标题 48~72，正文 18~24。\n"
        "5) 相邻页不要用同一套构图；全篇至少 5 种不同构图。\n"
        "6) 只准用给定色板：" + json.dumps(PALETTE, ensure_ascii=False) + "\n"
        + ELEMENT_VOCAB +
        "\n输出格式：{\"pages\":[{\"role\":\"cover|section|content|ending\",\"elements\":["
        "{\"t\":\"rect\",\"x\":0,\"y\":0.15,\"w\":1,\"h\":0.12,\"fill\":\"#A4552B\"},"
        "{\"t\":\"text\",\"x\":0.07,\"y\":0.4,\"w\":0.6,\"h\":0.2,\"text\":\"…\",\"size\":48,"
        "\"font\":\"title|body\",\"color\":\"#3B2415\",\"align\":\"left|center\"}]}]}"
    )
    user = {
        "标本基线（她的稿子实测，中位数）": profile,
        "标本的视觉构图（视觉模型逐页观察出来的，照着学）": vision_context or "（无）",
        "已积累的经验（必须遵守）": lessons_text or "（无）",
        "用户要求": requirements or "（无）",
        "内容蓝图": blueprint,
    }
    return [{"role": "system", "content": system},
            {"role": "user", "content": json.dumps(user, ensure_ascii=False)}]


def validate_spec(spec: dict) -> list[str]:
    problems = []
    pages = spec.get("pages")
    if not isinstance(pages, list) or not pages:
        return ["spec.pages 必须是非空数组"]
    for idx, page in enumerate(pages, 1):
        elements = page.get("elements")
        if not isinstance(elements, list) or not elements:
            problems.append(f"第{idx}页没有 elements")
            continue
        non_text = [e for e in elements if e.get("t") != "text"]
        if len(non_text) < 2:
            problems.append(f"第{idx}页非文字元素只有 {len(non_text)} 个（要求 ≥2）")
        for e in elements:
            if e.get("t") not in {"rect", "text", "line", "arrow", "badge", "image", "table"}:
                problems.append(f"第{idx}页有未知元素类型 {e.get('t')}")
            if e.get("t") == "text":
                size = e.get("size", 18)
                if not (14 <= float(size) <= 72):
                    problems.append(f"第{idx}页字号 {size} 越界")
    return problems


# ---------------------------------------------------------------- 渲染

def frac(value, total):
    return Emu(int(float(value) * total))


def rgb(hex_color: str) -> RGBColor:
    value = (hex_color or "#000000").lstrip("#")
    return RGBColor(int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))


SLIDE_PT_W = 13.333 * 72
SLIDE_PT_H = 7.5 * 72


def fit_spec(spec: dict, min_size: int = 16) -> dict:
    """渲染前把每段文字调进它的框：先缩字号，再按行切，最小 16pt。

    没有这一步，模型给的框和字量一不匹配就会出现折行难看、字被裁掉、字号过小。
    """
    for page in spec.get("pages", []):
        for el in page.get("elements", []):
            if el.get("t") not in ("text", "badge"):
                continue
            text = str(el.get("text") or "").strip()
            if not text:
                continue
            bw = max(0.03, float(el.get("w", 0.1))) * SLIDE_PT_W
            bh = max(0.02, float(el.get("h", 0.05))) * SLIDE_PT_H
            size = max(min_size, min(72, int(float(el.get("size", 18)))))
            while size > min_size:
                per_line = max(3, int(bw / (size * 1.05)))
                lines = max(1, int(bh / (size * 1.45)))
                if len(text) <= per_line * lines:
                    break
                size = max(min_size, int(size * 0.9))
            per_line = max(3, int(bw / (size * 1.05)))
            lines = max(1, int(bh / (size * 1.45)))
            capacity = per_line * lines
            body = text if len(text) <= capacity else text[: max(3, capacity - 1)] + "…"
            el["text"] = "\n".join(body[i:i + per_line] for i in range(0, len(body), per_line))
            el["size"] = size
    return spec


def decorate(spec: dict, footer: str = "", show_number: bool = True) -> dict:
    """补品牌件：纸色底 + 顶部细带 + 页脚 + 页码。

    这三样是"底层/装饰母题/字号阶梯"三个维度能真实提分的地方，
    也是任何成套设计都有的东西（不是给指标刷分）。
    """
    pages = spec.get("pages", [])
    for idx, page in enumerate(pages, 1):
        elements = page.setdefault("elements", [])
        has_full = any(e.get("t") == "rect" and float(e.get("w", 0)) >= 0.95
                       and float(e.get("h", 0)) >= 0.95 for e in elements)
        if not has_full:
            elements.insert(0, {"t": "rect", "x": 0, "y": 0, "w": 1, "h": 1, "fill": PALETTE["cream"]})
        elements.append({"t": "rect", "x": 0, "y": 0, "w": 1, "h": 0.012, "fill": PALETTE["ochre"]})
        if footer:
            elements.append({"t": "text", "x": 0.06, "y": 0.945, "w": 0.6, "h": 0.03,
                             "text": footer, "size": 14, "font": "body", "color": PALETTE["ochre"],
                             "align": "left"})
        if show_number:
            elements.append({"t": "badge", "x": 0.92, "y": 0.94, "w": 0.05, "h": 0.035,
                             "text": f"{idx:02d}", "size": 14, "font": "body",
                             "color": PALETTE["ink"], "fill": PALETTE["sand"], "align": "center"})
    return spec


def font_family(role: str, fonts: dict | None) -> str:
    """字体方案优先：title/subtitle/body → 族名；没有方案才用默认。"""
    if fonts:
        name = str(fonts.get(role) or "").strip()
        if name:
            return name
    return TITLE_FONT if role == "title" else BODY_FONT


def render(spec: dict, out_path: Path, assets_dir: Path | None = None,
           fonts: dict | None = None, fit: bool = True, footer_text: str = "") -> Path:
    if fit:
        spec = decorate(fit_spec(spec), footer=footer_text)
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    W, H = prs.slide_width, prs.slide_height

    for page in spec["pages"]:
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        for el in page.get("elements", []):
            kind = el.get("t")
            x, y = el.get("x", 0), el.get("y", 0)
            w, h = el.get("w", 0), el.get("h", 0)
            if kind == "rect":
                shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, frac(x, W), frac(y, H),
                                               frac(w, W), frac(h, H))
                shape.fill.solid()
                shape.fill.fore_color.rgb = rgb(el.get("fill", PALETTE["sand"]))
                if el.get("outline"):
                    shape.line.color.rgb = rgb(el["outline"])
                    shape.line.width = Pt(float(el.get("outline_width", 0.75)))
                else:
                    shape.line.fill.background()
                shape.shadow.inherit = False      # 平面设计不要默认投影
            elif kind == "line":
                shape = slide.shapes.add_connector(1, frac(x, W), frac(y, H),
                                                   frac(x + w, W), frac(y + h, H))
                shape.line.color.rgb = rgb(el.get("color", PALETTE["ochre"]))
                shape.line.width = Pt(float(el.get("width", 2)))
            elif kind == "arrow":
                shape = slide.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, frac(x, W), frac(y, H),
                                               frac(max(w, 0.04), W), frac(max(h, 0.02), H))
                shape.fill.solid()
                shape.fill.fore_color.rgb = rgb(el.get("color", PALETTE["ochre"]))
                shape.line.fill.background()
            elif kind in ("text", "badge"):
                box = slide.shapes.add_textbox(frac(x, W), frac(y, H), frac(max(w, 0.02), W),
                                               frac(max(h, 0.02), H))
                frame = box.text_frame
                frame.word_wrap = True
                for i, line in enumerate(str(el.get("text", "")).split("\n")):
                    para = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
                    align = el.get("align", "left")
                    para.alignment = {"center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}.get(align, PP_ALIGN.LEFT)
                    run = para.add_run()
                    run.text = line
                    run.font.size = Pt(float(el.get("size", 18)))
                    run.font.name = font_family(str(el.get("font") or "body"), fonts)
                    run.font.bold = bool(el.get("bold", False))
                    run.font.color.rgb = rgb(el.get("color", PALETTE["ink"]))
                if kind == "badge":
                    box.fill.solid()
                    box.fill.fore_color.rgb = rgb(el.get("fill", PALETTE["sand"]))
            elif kind == "image":
                path = Path(el.get("path", ""))
                if not path.is_absolute() and assets_dir:
                    path = assets_dir / path
                if path.is_file():
                    slide.shapes.add_picture(str(path), frac(x, W), frac(y, H), frac(w, W), frac(h, H))
            elif kind == "table":
                rows = el.get("rows") or []
                if rows:
                    cols = max(len(r) for r in rows)
                    shape = slide.shapes.add_table(len(rows), cols, frac(x, W), frac(y, H),
                                                   frac(w, W), frac(h, H))
                    table = shape.table
                    for r, row in enumerate(rows):
                        for c, cell_text in enumerate(row):
                            cell = table.cell(r, c)
                            cell.text = str(cell_text)
                            for para in cell.text_frame.paragraphs:
                                for run in para.runs:
                                    run.font.size = Pt(16)
                                    run.font.name = BODY_FONT
    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    return out_path


def design(blueprint: dict, benchmark: Path, lessons_text: str, requirements: str,
           vision_context: str = "", feedback: str = "") -> dict:
    profile = benchmark_profile(benchmark)
    if feedback:
        lessons_text = (lessons_text or "") + "\n\n【上一轮视觉评审的具体问题，必须逐条改】\n" + feedback
    messages = build_messages(blueprint, profile, lessons_text, requirements, vision_context)
    raw = call_llm(messages)
    try:
        spec = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise LlmError(f"模型返回不是合法 JSON：{exc}；前 300 字：{raw[:300]}") from exc
    problems = validate_spec(spec)
    if problems:
        raise LlmError("设计不合规：\n- " + "\n- ".join(problems))
    return spec


def _plan_fonts(folder: Path) -> dict | None:
    """从 10-字体方案.json 取三档字体（中文键 → role）。"""
    plan = folder / "10-字体方案.json"
    if not plan.is_file():
        return None
    try:
        data = json.loads(plan.read_text(encoding="utf-8-sig"))
    except Exception:  # noqa: BLE001
        return None
    return {"title": data.get("大标题"), "subtitle": data.get("小标题"), "body": data.get("正文")}


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass
    parser = argparse.ArgumentParser(description="LLM 制作器")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("probe", help="验证密钥并列出可用模型")
    p.set_defaults(cmd="probe", func=None)

    p = sub.add_parser("design")
    p.add_argument("--blueprint", required=True)
    p.add_argument("--benchmark", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--lessons", default="")
    p.add_argument("--requirements", default="")
    p.add_argument("--vision-context", default="")
    p = sub.add_parser("render")
    p.add_argument("--spec", required=True)
    p.add_argument("--out", required=True)

    p2 = sub.add_parser("build")
    p2.add_argument("--blueprint", required=True)
    p2.add_argument("--benchmark", required=True)
    p2.add_argument("--out", required=True)
    p2.add_argument("--lessons", default="")
    p2.add_argument("--requirements", default="")

    args = parser.parse_args(argv)
    try:
        if args.cmd == "probe":
            key = load_key()
            print(f"✓ 密钥可用：长度 {len(key)}，前缀 {key[:4]}****")
            req = urllib.request.Request(f"{API_BASE}/models",
                                         headers={"Authorization": f"Bearer {key}"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            ids = [m.get("id") for m in data.get("data", [])]
            print("可用模型：", ", ".join(ids) if ids else "(空)")
            print("当前将使用：", MODEL)
            return 0
        if args.cmd == "render":
            spec = json.loads(Path(args.spec).read_text(encoding="utf-8-sig"))
            problems = validate_spec(spec)
            if problems:
                print("✗ " + "；".join(problems), file=sys.stderr)
                return 2
            render(spec, Path(args.out))
            print(f"已渲染 {args.out}")
            return 0
        blueprint = json.loads(Path(args.blueprint).read_text(encoding="utf-8-sig"))
        lessons_text = Path(args.lessons).read_text(encoding="utf-8-sig") if args.lessons and Path(args.lessons).is_file() else ""
        vision_ctx = Path(args.vision_context).read_text(encoding="utf-8-sig") if getattr(args, "vision_context", "") and Path(args.vision_context).is_file() else ""
        spec = design(blueprint, Path(args.benchmark), lessons_text, args.requirements, vision_ctx)
        if args.cmd == "design":
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            Path(args.out).write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"已产出设计稿 {args.out}（{len(spec['pages'])} 页）")
            return 0
        tmp = Path(args.out).with_suffix(".spec.json")
        tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
        fonts = _plan_fonts(Path(args.blueprint).parent)
        render(spec, Path(args.out), fonts=fonts, footer_text="廉洁文化教育 · 党课")
        print(f"已生成 {args.out}（设计稿 {tmp}）")
        return 0
    except LlmError as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
