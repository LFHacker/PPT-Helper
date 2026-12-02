"""命令行：把设计师参考 PPT 文件夹构建为美学创作 Skill。"""

from __future__ import annotations

import argparse
import json

from src.aesthetic_engine import build_aesthetic_skill


def main() -> int:
    parser = argparse.ArgumentParser(
        description="PPT 设计师美学引擎：作品文件夹 -> AESTHETIC_SKILL")
    parser.add_argument("source_dir", help="含 .pptx 作品的文件夹")
    parser.add_argument("--output", help="Skill 输出根目录（默认项目 skills/）")
    parser.add_argument("--no-render", action="store_true", help="不导出页面 PNG")
    parser.add_argument("--no-vision", action="store_true", help="不调用已配置的视觉模型")
    args = parser.parse_args()
    result = build_aesthetic_skill(
        args.source_dir, out_root=args.output,
        render_pages=not args.no_render, use_vision=not args.no_vision)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
