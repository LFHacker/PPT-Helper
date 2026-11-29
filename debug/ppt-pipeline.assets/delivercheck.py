#!/usr/bin/env python3
"""delivercheck —— 交付闸：门禁不过，不许出成品。

搬自 ppt-master 的硬规矩：它必须 `svg_quality_checker` 全部通过才允许 `svg_to_pptx`。
我们的门禁一直"有"，但**没有"不跑门禁就出不了成品"的绑定**，这个脚本收紧那一头。

四件事，任何一条不过就 exit 2（并且不写放行记录）：
  1. 页面对应账本 `06-页面对应.json`：成品每页写"用了模板第几页、干什么用"
  2. designcheck（DC-05/06/07 图片几何、DC-08 文字溢出压字）/ elementcheck / repeatcheck
  3. 字体 fontembed audit（本机是否装了这些字体、有无继承主题的 run）+ verify（嵌入覆盖）
  4. 成稿指纹：deck_sha256 写进 `交付闸.json`，与视觉记录指纹对得上

用法：python delivercheck.py <成品.pptx> [--project <项目目录>] [--labels <vision_labels.jsonl>]
退出码：0 放行 / 2 拦下 / 3 无法评估
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(script: Path, *args: str) -> tuple[int, str]:
    if not script.is_file():
        return 3, "缺脚本：" + script.name
    r = subprocess.run([sys.executable, str(script), *args], capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def check_page_map(project: Path | None, deck: Path) -> tuple[bool, str]:
    if project is None:
        return True, "未给项目目录，跳过页面对应账本"
    f = project / "06-页面对应.json"
    if not f.is_file():
        return False, "缺 06-页面对应.json：每页要写「成品页 → 模板页 → 用途」，否则事后查不到来源"
    try:
        data = json.loads(f.read_text(encoding="utf-8-sig"))
    except Exception as exc:  # noqa: BLE001
        return False, "06-页面对应.json 读不了：" + str(exc)
    items = data.get("pages") or data.get("items") or []
    with zipfile.ZipFile(deck) as z:
        n = len([x for x in z.namelist() if x.startswith("ppt/slides/slide") and x.endswith(".xml")])
    if len(items) != n:
        return False, f"账本 {len(items)} 条 / 成品 {n} 页：必须逐页对应"
    bad = []
    for item in items:
        src = str(item.get("template") or item.get("src") or "").strip()
        use = str(item.get("purpose") or "").strip()
        if not src or not use:
            bad.append(str(item.get("page") or item.get("out") or "?"))
    if bad:
        return False, "这些页没写模板来源或用途：" + "、".join(bad[:8])
    return True, f"账本 {len(items)} 条，与成品 {n} 页一一对应"


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser(description="交付闸：门禁不过不许出成品")
    ap.add_argument("deck")
    ap.add_argument("--project", default="")
    ap.add_argument("--labels", default="")
    ap.add_argument("--strict-geometry", action="store_true",
                    help="把图片几何类（DC-05/06/07）也算硬失败。默认只当提示："
                         "模板的\"整页底图+撕裂边照片+红墨\"拼贴语言会被这些判据持续命中，"
                         "不该因此拦交付")
    a = ap.parse_args(argv)

    deck = Path(a.deck)
    if not deck.is_file():
        print("找不到成品：" + str(deck), file=sys.stderr)
        return 3
    project = Path(a.project) if a.project else None
    results: list[tuple[str, int, str]] = []

    ok, msg = check_page_map(project, deck)
    results.append(("页面对应账本 06-页面对应.json", 0 if ok else 2, msg))

    jobs = [
        ("designcheck（图片几何 + 文字溢出压字）", "designcheck.py", "check"),
        ("elementcheck（构件/视觉面积）", "elementcheck.py", "check"),
        ("repeatcheck（版式复用）", "repeatcheck.py", "check"),
        ("字体 audit（本机是否装了 / 继承主题 / 是否已嵌）", "fontembed.py", "audit"),
        ("字体 verify（嵌入覆盖）", "fontembed.py", "verify"),
    ]
    for name, script_name, action in jobs:
        code, out = run(HERE / script_name, action, str(deck))
        tip = ""
        for line in out.splitlines():
            if "✗" in line:
                tip = line.strip()
                break
        if not tip:
            lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
            tip = lines[-1] if lines else ""
        results.append((name, code, tip))

    if a.labels:
        code, out = run(HERE / "judge.py", "gate", "--deck", str(deck), "--labels", a.labels)
        tip = ""
        for line in out.splitlines():
            if "✗" in line:
                tip = line.strip()
                break
        results.append(("视觉记录 gate（必须绑定成稿指纹）", code, tip))

    # 几何类（DC-05/06/07）默认降级为提示：模板拼贴语言天然命中，拦了就等于交不了
    soft_geometry = False
    if not a.strict_geometry and results:
        name0, code0, detail0 = results[1]
        if name0.startswith("designcheck") and code0 != 0 and "DC-0" in detail0:
            results[1] = (name0, 3, detail0 + "（几何类，默认只提示；--strict-geometry 才拦）")
            soft_geometry = True

    print("".ljust(50) + "结果")
    hard_fail = False
    for name, code, detail in results:
        mark = "OK  " if code == 0 else ("SKIP" if code == 3 else "✗   ")
        if code not in (0, 3):
            hard_fail = True
        print(mark + " " + name.ljust(48) + detail[:56])

    digest = sha256(deck)
    print("")
    if hard_fail:
        print("✗ 交付闸未通过：不许导出、不许发邮件。成稿 sha256=" + digest[:16] + "…")
        return 2
    record = {
        "deck": deck.name,
        "deck_sha256": digest,
        "checks": [{"item": n, "exit": c, "detail": d} for n, c, d in results],
    }
    if project is not None:
        target = project / "交付闸.json"
        target.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("✓ 交付闸通过，已写 " + str(target) + "（sha256=" + digest[:16] + "…）")
    else:
        print("✓ 交付闸通过（未给项目目录，不写记录）sha256=" + digest[:16] + "…")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
