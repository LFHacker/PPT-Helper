"""命令行：运行一次无外部 Agent 的美学影子训练批次。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from src.aesthetic_engine import run_shadow_training


def main() -> int:
    parser = argparse.ArgumentParser(description="PPT 美学影子训练器：不调用外部 Agent 的有限训练批次")
    parser.add_argument("corpus", help="朋友 PPT 语料库目录")
    parser.add_argument("--skill-dir", default=str(Path("skills") / "8.ppt学习.aesthetic.skill"), help="当前正式 Skill 目录")
    parser.add_argument("--output", default="shadow_training", help="训练运行与状态目录")
    parser.add_argument("--rejected", action="append", default=[], help="已被人工/门禁拒绝的 PPTX，可重复传入")
    parser.add_argument("--case-limit", type=int, help="仅运行前 N 个固定测试场景，适合快速验证")
    args = parser.parse_args()
    result = run_shadow_training(args.corpus, args.skill_dir, args.output, args.rejected, args.case_limit)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["promoted"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
