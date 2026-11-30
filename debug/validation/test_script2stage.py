#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""script2stage 的夹具矩阵（开发用，不进生产包）。

每个用例 = 一份 13-幕上呈现稿.json + 期望退出码；跑子进程取真实 exit code。
用法：python debug/validation/test_script2stage.py
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
GATE = HERE.parent / "ppt-pipeline.assets" / "script2stage.py"
SCRIPT = Path(r"C:\Users\Administrator\Desktop"
              r"\白衣秉丹心 祁连石榴红：从高金城事迹读懂烽火里的共同体力量.docx")


def base() -> dict:
    return {
        "deck_type": "宣讲型",
        "script": str(SCRIPT),
        "pages": [
            {"page": 1, "kind": "figure", "anchor": "红薯窖",
             "image": "images/15_cellar.jpg", "image_license": "CC-BY-SA-3.0",
             "source_paras": [13, 13],
             "to_oral": ["汉族张大爷把伤员藏进自家红薯窖", "每天顺着缝隙递一碗热小米粥"]},
            {"page": 2, "kind": "number", "anchor": "200 余人",
             "image": "", "image_license": "", "source_paras": [13, 13],
             "to_oral": ["裕固族牧民连夜送进祁连山"]},
            {"page": 3, "kind": "quote", "anchor": "你藏一个，我护一个",
             "image": "images/24_pomegranate.jpg", "image_license": "CC0-1.0",
             "source_paras": [14, 14], "to_oral": ["我去年在肃南采访"]},
        ],
    }


def run(doc: dict | None) -> tuple[int, str]:
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "13-幕上呈现稿.json"
        if doc is not None:
            path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        else:
            path = Path(td) / "nothing.json"
        p = subprocess.run([sys.executable, str(GATE), "check", str(path)],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=120)
        return p.returncode, (p.stdout or "") + (p.stderr or "")


def main() -> int:
    cases: list[tuple[str, dict | None, int, str]] = []
    cases.append(("01 完整合规", base(), 0, "呈现稿通过"))

    d = base(); d["pages"][0]["anchor"] = "张大爷把伤员藏进地窖，每天递一碗热粥。"
    cases.append(("02 把整句塞进主字位", d, 2, "不是句子"))

    d = base(); d["pages"][1]["anchor"] = "他救了两百多人。"
    cases.append(("03 主字带句末标点", d, 2, "句末标点"))

    d = base(); d["pages"][1]["anchor"] = "我们救了两百多人"
    cases.append(("04 主字含讲者姿态词", d, 2, "姿态词"))

    d = base(); d["pages"][0]["to_oral"] = []
    cases.append(("05 没做舍弃（to_oral 空）", d, 2, "没做『舍弃』"))

    d = base(); del d["pages"][0]["source_paras"]
    cases.append(("06 没写来源段号", d, 2, "source_paras"))

    d = base(); d["pages"][0]["source_paras"] = [999, 999]
    cases.append(("07 来源段号越界", d, 2, "越界"))

    d = base(); d["pages"][0]["image"] = ""
    cases.append(("08 图页没有图", d, 2, "没有 image"))

    d = base(); d["pages"][0]["image_license"] = ""
    cases.append(("09 有图不写授权", d, 2, "image_license"))

    d = base(); d["pages"][0]["kind"] = "poster"
    cases.append(("10 页型不在清单里", d, 2, "不在"))

    d = base(); d["pages"] = []
    cases.append(("11 pages 是空的", d, 2, "没有 pages"))

    cases.append(("12 方案文件不存在", None, 3, "找不到方案"))

    fails = 0
    for name, doc, want, must in cases:
        code, out = run(doc)
        ok = code == want and must in out
        print(f"{'✓' if ok else '✗'} {name:<26} exit={code}（期望 {want}）"
              + ("" if must in out else f"  ← 输出里没有「{must}」"))
        if not ok:
            fails += 1
            for ln in out.strip().splitlines()[-5:]:
                print(f"      {ln}")
    print()
    print(f"合计 {len(cases)} 例，通过 {len(cases)-fails}，失败 {fails}")
    return 2 if fails else 0


if __name__ == "__main__":
    sys.exit(main())