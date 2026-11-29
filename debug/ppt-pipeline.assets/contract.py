#!/usr/bin/env python3
"""contract —— 统一的"问题契约"：所有门禁共用一套 issue schema 与退出码。

为什么要它（吸取 LayoutProof 的做法，不抄代码）：
    我们 13 道门禁原来各说各话，`rework` 用正则去啃自由文本——页码解析错、
    Ticket 少参数、条目插错位置，全是这套脆弱接口的产物。
    契约化之后：门禁输出 → 归一化 → 固定字段 → agent/CI 直接分支，不用再猜。

退出码语义（四值，全仓统一）：
    0 通过          2 发现问题        3 未能评估（缺输入，不算通过）        1 用法/内部错误

issue 字段：
    rule_id     规则号（RC-01 / FONT-02 / EC-01 / AI-07 …）
    severity    error | warning | info
    slide       页码（0 = 全篇）
    message     事实描述
    fix         怎么改（一句话）
    fixable     是否能自动修
    fix_id      自动修的处理器标识（与 reflect 的修复器表对应）
    evidence    原文行（便于追溯）
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

SCHEMA_VERSION = "1.0"

EXIT_OK = 0
EXIT_USAGE = 1
EXIT_ISSUES = 2
EXIT_SKIPPED = 3

SEVERITIES = ("error", "warning", "info")

# 已知 fix_id：只有在这里登记过的才允许标 fixable=True
FIXERS = {
    "replace-default-font": "把默认字体替换为方案里的内置书法体",
    "clamp-into-slide": "把越界元素拉回画布内",
    "shrink-to-fit": "字号缩小到文本框可容纳",
}

_PAGE_CODE = re.compile(
    r"\[\s*(?:第\s*(?P<page>\d+)\s*页|全篇)\s*\]\s*[：:]?\s*"
    r"(?P<code>[A-Z]{2,}(?:[-_]\d+)?)\s*[：:]\s*(?P<message>.+)")
_CODE_ANY = re.compile(r"\b([A-Z]{2,}(?:[-_]\d+)?)\s*[：:]\s*(.+)")


@dataclass
class Issue:
    rule_id: str
    severity: str
    slide: int
    message: str
    fix: str = ""
    fixable: bool = False
    fix_id: str = ""
    evidence: str = ""
    gate: str = ""
    shape: str = ""

    def __post_init__(self) -> None:
        if self.severity not in SEVERITIES:
            self.severity = "warning"
        if self.fix_id and self.fix_id not in FIXERS:
            self.fixable = False
            self.fix_id = ""
        if self.fixable and not self.fix_id:
            self.fixable = False


@dataclass
class Report:
    tool: str
    file: str
    issues: list[Issue] = field(default_factory=list)
    evaluated: bool = True
    note: str = ""

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "error"]

    @property
    def warnings(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "warning"]

    def exit_code(self) -> int:
        if not self.evaluated:
            return EXIT_SKIPPED
        return EXIT_ISSUES if self.errors else EXIT_OK

    def to_dict(self) -> dict:
        return {
            "schema_version": SCHEMA_VERSION,
            "tool": self.tool,
            "file": self.file,
            "status": "ok" if self.exit_code() == EXIT_OK else ("skipped" if self.exit_code() == EXIT_SKIPPED else "issues"),
            "evaluated": self.evaluated,
            "note": self.note,
            "summary": {
                "error": len(self.errors),
                "warning": len(self.warnings),
                "info": len(self.issues) - len(self.errors) - len(self.warnings),
                "total": len(self.issues),
            },
            "issues": [asdict(i) for i in self.issues],
        }

    def write(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return path


def _severity_from_line(line: str) -> str:
    if "✗" in line or "必修" in line:
        return "error"
    if "·" in line or "提示" in line:
        return "warning"
    return "info"


def normalize(gate: str, text: str, file: str = "", exit_code: int | None = None) -> Report:
    """把门禁的自由文本归一成契约。这是过渡层的核心：不用改 13 个脚本。"""
    report = Report(tool=gate, file=file)
    if exit_code == EXIT_SKIPPED:
        report.evaluated = False
        report.note = "门禁未评估（缺输入）"
    pending: Issue | None = None
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        if line.strip().startswith("→") and pending is not None:
            pending.fix = line.strip().lstrip("→").strip()
            continue
        match = _PAGE_CODE.search(line)
        if match:
            page = match.group("page")
            code = match.group("code").upper()
            message = match.group("message").strip()
            pending = _mk({"rule_id": code, "slide": int(page) if page else 0,
                           "message": message, "severity": _severity_from_line(line)},
                          gate, evidence=line)
            report.issues.append(pending)
            continue
        severity = _severity_from_line(line)
        if severity != "info":
            # 没有 [第N页]/[全篇] 的条目：取行内第一个规则号，后面整段当说明
            token = re.search(r"\b([A-Z]{2,}(?:[-_]\d+)?)\b", line)
            if token:
                code = token.group(1).upper()
                message = line[token.end():].strip(" ：:·—").strip()
                pending = _mk({"rule_id": code, "slide": 0, "message": message,
                               "severity": severity}, gate, evidence=line)
                report.issues.append(pending)
                continue
        if "未命中任何" in line or "无命中" in line:
            continue
    # 后处理：把"→ 修法"回填给最后一条同码 issue（上面已就地填充，这里兜底）
    for issue in report.issues:
        if not issue.fix:
            issue.fix = ""
    if exit_code is not None and exit_code not in (EXIT_OK, EXIT_ISSUES, EXIT_SKIPPED):
        report.note = f"门禁自身异常（exit {exit_code}）"
    return report


def _mk(data: dict, gate: str, evidence: str) -> Issue:
    rule_id = data["rule_id"]
    fixable = False
    fix_id = ""
    if rule_id.startswith("FONT-02"):
        fixable, fix_id = True, "replace-default-font"
    elif rule_id.startswith("FONT-01"):
        fixable, fix_id = True, "replace-default-font"
    return Issue(rule_id=rule_id, severity=data["severity"], slide=data["slide"],
                 message=data["message"], fix=data.get("fix", ""),
                 fixable=fixable, fix_id=fix_id, evidence=evidence.strip()[:200],
                 gate=gate)


def merge(reports: list[Report]) -> Report:
    if not reports:
        return Report(tool="merged", file="")
    out = Report(tool="merged", file=reports[0].file,
                 evaluated=any(r.evaluated for r in reports))
    for r in reports:
        out.issues.extend(r.issues)
    out.issues.sort(key=lambda i: (i.severity != "error", i.slide, i.rule_id))
    return out


def cmd_normalize(args: argparse.Namespace) -> int:
    text = Path(args.text).read_text(encoding="utf-8-sig") if args.text else sys.stdin.read()
    report = normalize(args.gate, text, args.file or "", args.exit_code)
    if args.out:
        report.write(Path(args.out))
        print(f"已写 {args.out}（{report.to_dict()['summary']}）")
    else:
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    return report.exit_code()


def cmd_rules(args: argparse.Namespace) -> int:
    print("退出码：0 通过 / 2 发现问题 / 3 未评估 / 1 用法错误")
    print(f"schema_version={SCHEMA_VERSION}")
    print("可自动修的 fix_id：")
    for key, desc in FIXERS.items():
        print(f"  {key:<22}{desc}")
    return 0


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass
    parser = argparse.ArgumentParser(description="问题契约：归一化门禁输出")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("normalize")
    p.add_argument("--gate", required=True)
    p.add_argument("--text", help="门禁输出文件；省略则读 stdin")
    p.add_argument("--file", default="")
    p.add_argument("--exit-code", type=int, default=None)
    p.add_argument("-o", "--out")
    p.set_defaults(func=cmd_normalize)
    p = sub.add_parser("rules")
    p.set_defaults(func=cmd_rules)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
