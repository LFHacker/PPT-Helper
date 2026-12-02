# -*- coding: utf-8 -*-
"""同步两处测试到 v2.9 的新口径：① ppt-master 默认启用（不再断言"已停用"）
② rework 的 fixture 需带 00-环境自检.json（环境关是硬门禁）。"""
import io
import json
import re
import sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
R = Path(r"D:\0.computer\1.Python\ppt-helper")

# ---------------- ① test_quality_gates：PM 断言改为"按配置"
p = R / "new/tests/test_quality_gates.py"
t = p.read_text(encoding="utf-8")
old = '''    # ppt-master 自 2026-11-25 停用：默认记录里 ppt_master_enabled=false，不再对账版本
    check("记录里写明 ppt-master 已停用", data.get("ppt_master_enabled") is False,
          str(data.get("ppt_master_enabled")))
    pm_items = [i for i in data["items"] if i.get("key", "").startswith("ppt_master")]
    check("停用后该项不阻断（required=false）", all(not i["required"] for i in pm_items),
          str([(i["key"], i["required"]) for i in pm_items]))'''
new = '''    # 2026-11-29 起 ppt-master 开关配置化（pack-config.json，默认启用）：
    # 记录里的 ppt_master_enabled 必须与配置一致；启用时该项是必需项、要核对版本。
    import json as _json
    from pathlib import Path as _P
    _cfg = _P(__file__).resolve().parents[2] / "docs/skills/ppt-pipeline.assets/pack-config.json"
    _want = True
    try:
        _want = bool(_json.loads(_cfg.read_text(encoding="utf-8-sig"))["ppt_master"]["enabled"])
    except Exception:
        pass
    check("记录里的 ppt-master 开关与配置一致",
          data.get("ppt_master_enabled") is _want,
          f"记录={data.get('ppt_master_enabled')} 配置={_want}")
    pm_items = [i for i in data["items"] if i.get("key", "").startswith("ppt_master")]
    if _want:
        check("启用时 ppt-master 是必需项",
              any(i["required"] for i in pm_items),
              str([(i["key"], i["required"]) for i in pm_items]))
    else:
        check("停用后该项不阻断（required=false）", all(not i["required"] for i in pm_items),
              str([(i["key"], i["required"]) for i in pm_items]))'''
assert old in t, "找不到 PM 断言块"
t = t.replace(old, new, 1)

# 停用状态的两条断言：改成"配置为停用时才检"
t = t.replace('    check("停用状态下明确提示不再对账版本", "停用" in (r.stdout + r.stderr), r.stdout)',
              '    if _want is False:\n        check("停用状态下明确提示不再对账版本", "停用" in (r.stdout + r.stderr), r.stdout)\n'
              '    else:\n        print("  [SKIP] 停用态提示（当前配置为启用）")')
p.write_text(t, encoding="utf-8")
import ast
ast.parse(t)
print("① ✓ test_quality_gates 改为按 pack-config 判定")

# ---------------- ② test_rework：fixture 补 00-环境自检.json
q = R / "new/tests/test_rework.py"
s = q.read_text(encoding="utf-8")
if '"00-环境自检.json"' not in s:
    anchor = '    (root / "02-需求规格.json").write_text('
    assert anchor in s, "找不到 fixture 初始化位置"
    inject = '''    # 环境关是硬门禁：fixture 必须有 00-环境自检.json（pass=true）
    (root / "00-环境自检.json").write_text(json.dumps({
        "schema": "ppt-pipeline.envcheck.v1",
        "ppt_master_enabled": True,
        "ppt_master_version": "6.10.0",
        "pass": True,
        "items": [{"key": "python_version", "label": "Python 版本", "ok": True,
                   "required": True, "detail": "fixture"}],
    }, ensure_ascii=False), encoding="utf-8")
'''
    s = s.replace(anchor, inject + anchor, 1)
    q.write_text(s, encoding="utf-8")
    ast.parse(s)
    print("② ✓ test_rework fixture 补 00-环境自检.json")
else:
    print("② · 已存在环境自检文件写法")

# 复测
import subprocess
for name in ("test_quality_gates.py", "test_rework.py"):
    r = subprocess.run([sys.executable, str(R / "new/tests" / name)],
                       capture_output=True, text=True, encoding="utf-8")
    tail = [l for l in (r.stdout or "").splitlines() if "通过" in l or "失败" in l][-1:] or ["?"]
    print(f"  {name}: exit={r.returncode}  {tail[0].strip()}")
    for l in (r.stdout or "").splitlines():
        if l.strip().startswith("[FAIL]"):
            print("     " + l.strip()[:110])
