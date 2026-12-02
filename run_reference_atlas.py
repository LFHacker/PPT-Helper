"""构建或查询设计师 PPT 参考案例图谱。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from src.reference_atlas import build_reference_atlas, retrieve_reference_pages


def main() -> int:
    parser = argparse.ArgumentParser(description="设计师 PPT 参考案例图谱")
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build", help="从朋友的 PPT 训练集建立案例图谱")
    build.add_argument("corpus", help="训练 PPT 目录")
    build.add_argument("--output", required=True, help="图谱输出目录")
    build.add_argument("--page-root", help="已渲染页面 PNG 根目录")
    build.add_argument("--vision", action="store_true", help="用已配置的本地视觉模型补充候选分析")
    build.add_argument("--vision-limit", type=int, default=0, help="最多分析多少页，0 表示不调用视觉模型")
    query = sub.add_parser("query", help="按页面蓝图查询参考页")
    query.add_argument("atlas", help="atlas.json 路径")
    query.add_argument("blueprint", help="单页 JSON 蓝图路径")
    query.add_argument("--top-k", type=int, default=5)
    args = parser.parse_args()
    if args.command == "build":
        result = build_reference_atlas(args.corpus, args.output, args.page_root, args.vision, args.vision_limit)
    else:
        atlas = json.loads(Path(args.atlas).read_text(encoding="utf-8"))
        blueprint = json.loads(Path(args.blueprint).read_text(encoding="utf-8"))
        result = retrieve_reference_pages(atlas, blueprint, args.top_k)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
