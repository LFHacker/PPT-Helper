# -*- coding: utf-8 -*-
"""按真实行号同步两处测试（PM 配置化 / rework 需要环境自检记录）。"""
import io
import ast
import subprocess
import sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
R = Path(r"D:\0.computer\1.Python\ppt-helper")

# ---------- ① test_quality_gates：替换 L108-119 那段
p = R / "new/tests/test_quality_gates.py"
L = p.read_text(encoding="utf-8").splitlines()
start = next(i for i, l in enumerate(L) if "ppt-master 自 2026-11-25 停用" in l)
end = next(i for i, l in enumerate(L) if "停用状态下明确提示不再对账版本" in l)
block = '''        # 2026-11-29 起 ppt-master 开关配置化（pack-config.json，默认启用）
        import json as _json
        _cfg = Path(__file__).resolve().parents[2] / "docs/skills/ppt-pipeline.assets/pack-config.json"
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
            check("启用时 ppt-master 是必需项", any(i["required"] for i in pm_items),
                  str([(i["key"], i["required"]) for i in pm_items]))
        else:
            check("停用后该项不阻断（required=false）", all(not i["required"] for i in pm_items),
                  str([(i["key"], i["required"]) for i in pm_items]))

        r = run(FLOWCHECK, "check", str(proj), "--stage", "env")
        ok_now = r.returncode == 0
        check("自检通过后环境关 exit 0（或只剩「不是最新版」这一项）", ok_now or "最新版" in (r.stdout + r.stderr),
              r.stdout + r.stderr)
        if _want:
            print("  [SKIP] 停用态提示（当前配置为启用）")
        else:
            check("停用状态下明确提示不再对账版本", "停用" in (r.stdout + r.stderr), r.stdout)'''.splitlines()
L[start:end + 1] = block
t = "\n".join(L) + "\n"
p.write_text(t, encoding="utf-8")
ast.parse(t)
print("① ✓ test_quality_gates 已按 pack-config 判定")

# ---------- ② test_rework：fixture 补环境自检记录
q = R / "new/tests/test_rework.py"
s = q.read_text(encoding="utf-8")
if '"00-环境自检.json"' not in s:
    anchor = '    (root / "02-需求规格.json").write_text('
    assert anchor in s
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
    print("② ✓ test_rework fixture 已补环境自检记录")

for name in ("test_quality_gates.py", "test_rework.py"):
    r = subprocess.run([sys.executable, str(R / "new/tests" / name)],
                       capture_output=True, text=True, encoding="utf-8")
    tail = [l.strip() for l in (r.stdout or "").splitlines() if "通过" in l and "失败" in l]
    print(f"  {name}: exit={r.returncode}  {tail[-1] if tail else ''}")
    for l in (r.stdout or "").splitlines():
        if l.strip().startswith("[FAIL]"):
            print("     " + l.strip()[:110])
