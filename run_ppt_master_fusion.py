"""PPT Helper × PPT Master 融合项目命令行入口。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from src.ppt_master_bridge import (
    build_fusion_workspace,
    export_fusion_workspace,
    validate_ppt_master_runtime,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="案例图谱决策层 × PPT Master 制作层")
    actions = parser.add_subparsers(dest="action", required=True)
    runtime = actions.add_parser("runtime", help="检查 PPT Master 供应运行时")
    runtime.add_argument("--guard", action="store_true", help="执行官方完整性保护脚本")
    init = actions.add_parser("init", help="由页面蓝图和案例图谱创建融合工作区")
    init.add_argument("name", help="项目名称")
    init.add_argument("--blueprints", required=True, help="已通过校验的 page_blueprints.json")
    init.add_argument("--atlas", required=True, help="reference_atlas/atlas.json")
    init.add_argument("--output-root", help="融合项目根目录，默认 fusion_projects/")
    init.add_argument("--style-brief", default="从朋友作品中提炼的主题化、证据驱动教学设计")
    init.add_argument("--theme", help="主题契约 JSON（colors/typography 覆盖项）；缺省用内置默认主题")
    export = actions.add_parser("export", help="质检、生成 SVG 预览并导出原生 PPTX")
    export.add_argument("workspace", help="融合工作区路径")
    export.add_argument("--with-notes", action="store_true", help="导出已准备的逐页讲稿")
    args = parser.parse_args()
    if args.action == "runtime":
        result = validate_ppt_master_runtime(run_guard=args.guard)
    elif args.action == "init":
        theme = None
        if args.theme:
            theme = json.loads(Path(args.theme).read_text(encoding="utf-8"))
        result = build_fusion_workspace(args.name, args.blueprints, args.atlas,
                                        args.output_root, args.style_brief, theme)
    else:
        result = export_fusion_workspace(args.workspace, no_notes=not args.with_notes)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
