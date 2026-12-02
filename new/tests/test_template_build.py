# -*- coding: utf-8 -*-
"""template_build.py 回归测试：模板页基底编辑必须保真。

验证：
  1) dump 能读出模板页与元素
  2) build 只换文字，元素数与源模板页一致（不重画）
  3) check 通过（母版/版式/媒体都在）
  4) check 能抓到"偷偷重画"（元素数骤降 → exit 2）
"""
import io
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

ROOT = Path(r"D:\0.computer\1.Python\ppt-helper")
ENGINE = ROOT / "docs" / "skills" / "ppt-pipeline.assets" / "template_build.py"
TEMPLATE = Path(r"C:\0.PPT标杆库\修改2最终版11(1).pptx")
PY = sys.executable

passed = failed = 0


def check(name, cond, extra=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"  PASS  {name}  {extra}")
    else:
        failed += 1
        print(f"  FAIL  {name}  {extra}")


def run(*args, timeout=180):
    r = subprocess.run([PY, str(ENGINE), *map(str, args)],
                       capture_output=True, text=True, encoding="utf-8", timeout=timeout)
    return r.returncode, r.stdout, r.stderr


if not TEMPLATE.is_file():
    print(f"跳过：模板不存在 {TEMPLATE}")
    raise SystemExit(0)

tmp = Path(tempfile.mkdtemp(prefix="tb_test_"))
try:
    # 1) dump
    code, out, err = run("dump", "--template", TEMPLATE, "--out", tmp / "inv.json")
    check("dump 成功", code == 0 and (tmp / "inv.json").is_file(), f"exit={code} {err[:80]}")
    inv = json.loads((tmp / "inv.json").read_text(encoding="utf-8"))
    check("模板页数 > 0", inv["slide_count"] > 0, f"{inv['slide_count']} 页")

    # 选一页纯文字 + 一页带图，覆盖两条路径
    text_pages = [p for p in inv["pages"] if any(s.get("text") for s in p["shapes"])]
    img_pages = [p for p in inv["pages"] if p.get("images") and any(s.get("text") for s in p["shapes"])]
    check("找到可用文字页", len(text_pages) >= 1, f"{[p['tpl'] for p in text_pages][:4]}")
    check("找到带图文字页", len(img_pages) >= 1, f"{[p['tpl'] for p in img_pages][:4]}")

    chosen = []
    if text_pages:
        chosen.append(text_pages[0])
    if img_pages:
        pick = img_pages[0]
        if pick["tpl"] != chosen[0]["tpl"] if chosen else True:
            chosen.append(pick)
    pages = chosen

    plan_pages = []
    for p in pages:
        texts = [s for s in p["shapes"] if s.get("text") and s["type"].startswith(("TEXT_BOX", "AUTO_SHAPE", "PLACEHOLDER"))]
        if not texts:
            continue
        first = texts[0]["key"]
        plan_pages.append({"tpl": p["tpl"],
                           "text": {first: {"p": ["引擎回归测试标题"]}},
                           "notes": "test"})
    check("构造 plan", len(plan_pages) >= 1, f"{len(plan_pages)} 页")

    plan = {"template": str(TEMPLATE),
            "out": str(tmp / "demo.pptx"),
            "fonts": {"title": "方正北魏楷书_GBK", "sub": "华文新魏", "body": "方正楷体_GBK"},
            "pages": plan_pages}
    (tmp / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")

    # 2) build
    code, out, err = run("build", "--plan", tmp / "plan.json")
    check("build 成功", code == 0 and (tmp / "demo.pptx").is_file(), f"exit={code} {err[:100]}")

    # 3) check 通过
    code, out, err = run("check", "--deck", tmp / "demo.pptx", "--template", TEMPLATE,
                         "--pages", *[str(p["tpl"]) for p in plan_pages])
    ok = False
    if out.strip().startswith("{"):
        rep = json.loads(out)
        ok = rep.get("ok") is True
        same = all(p["shapes"] == p["tpl_shapes"] for p in rep["pages"] if p["tpl_shapes"])
        check("check 判定保真", code == 0 and ok, f"exit={code} masters={rep.get('masters')} layouts={rep.get('layouts')}")
        check("每页元素数与模板一致", same, str([(p["page"], p["shapes"], p["tpl_shapes"]) for p in rep["pages"]]))
        check("媒体未丢失", rep.get("media_count", 0) > 0, f"{rep.get('media_count')} 个")
    else:
        check("check 输出 JSON", False, out[:120])

    # 4) 反例：把成品页几乎删空，check 必须报错
    from pptx import Presentation
    prs = Presentation(tmp / "demo.pptx")
    from pptx.oxml.ns import qn  # noqa: F401
    for slide in list(prs.slides):
        shapes = list(slide.shapes)
        for sh in shapes[1:]:
            sh._element.getparent().remove(sh._element)
    broken = tmp / "broken.pptx"
    prs.save(broken)
    code, out, err = run("check", "--deck", broken, "--template", TEMPLATE,
                         "--pages", *[str(p["tpl"]) for p in plan_pages])
    check("重画页会被 check 拦下", code == 2, f"exit={code}")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print(f"\n通过 {passed} / {passed + failed}")
raise SystemExit(0 if failed == 0 else 1)
