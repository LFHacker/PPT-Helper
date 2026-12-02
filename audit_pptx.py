"""命令行：对外部 AI 交回的 PPTX 执行交付视觉门禁。"""

from __future__ import annotations

import argparse
import json

from src.aesthetic_engine import audit_delivery_pptx


def main() -> int:
    parser = argparse.ArgumentParser(description="PPT 交付视觉门禁：渲染后拒绝不合格成品")
    parser.add_argument("pptx", help="外部 AI 交回的 PPTX 路径")
    parser.add_argument("--output", help="审阅报告输出目录，默认 aesthetic_audits/<文件名>")
    parser.add_argument("--no-vision", action="store_true", help="跳过已配置的视觉模型，仅执行本地硬性门禁")
    args = parser.parse_args()
    result = audit_delivery_pptx(args.pptx, args.output, use_vision=not args.no_vision)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["verdict"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
