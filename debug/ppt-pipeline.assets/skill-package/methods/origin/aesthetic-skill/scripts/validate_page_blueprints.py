# -*- coding: utf-8 -*-
"""校验页面视觉语法蓝图。用法：python validate_page_blueprints.py <page_blueprints.json>"""
import json
import sys
from pathlib import Path

RELATIONS = set(["causal_chain", "process_sequence", "chronological_timeline", "comparison", "hierarchy", "cycle_feedback", "composition", "progression", "claim_evidence", "independent_list"])
REQUIRED = ("page_id", "page_goal", "core_message", "relation", "visual_form", "nodes")

def main() -> int:
    if len(sys.argv) != 2:
        print("用法: python validate_page_blueprints.py <page_blueprints.json>")
        return 2
    try:
        data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"[FAIL] 无法读取 JSON：{exc}")
        return 1
    pages = data.get("pages") if isinstance(data, dict) else None
    if not isinstance(pages, list):
        print("[FAIL] 顶层必须包含 pages 数组")
        return 1
    errors = []
    ids = set()
    for index, page in enumerate(pages, 1):
        if not isinstance(page, dict):
            errors.append(f"第{index}页不是对象")
            continue
        label = page.get("page_id", index)
        if label in ids:
            errors.append(f"第{index}页 page_id 重复：{label}")
        ids.add(label)
        for key in REQUIRED:
            value = page.get(key)
            if key == "nodes":
                if not isinstance(value, list) or len(value) < 2:
                    errors.append(f"第{label}页 nodes 至少需要 2 个节点")
            elif value in (None, ""):
                errors.append(f"第{label}页缺少 {key}")
        if page.get("relation") not in RELATIONS:
            errors.append(f"第{label}页 relation 不在视觉语法映射表中")
        for forbidden in ("x", "y", "left", "top", "width", "height", "coordinates"):
            if forbidden in page:
                errors.append(f"第{label}页含坐标字段 {forbidden}；蓝图只能描述关系")
        for node_index, node in enumerate(page.get("nodes") or [], 1):
            if not isinstance(node, dict) or not all(node.get(k) for k in ("id", "label", "role")):
                errors.append(f"第{label}页第{node_index}个节点缺少 id/label/role")
    for error in errors:
        print("[ERROR]", error)
    if errors:
        print(f"[FAIL] 页面蓝图未通过：{len(errors)} 项")
        return 1
    print(f"[PASS] {len(pages)} 页已具备可执行的逻辑关系蓝图")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
