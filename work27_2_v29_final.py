# -*- coding: utf-8 -*-
"""2.9 收尾：版本号 + 发布记录 + 出包到 2.9-release（不碰 release/ 与服务端）。"""
import io
import re
import sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
R = Path(r"D:\0.computer\1.Python\ppt-helper")
SK = R / "docs/skills/ppt-pipeline.SKILL.md"
REC = R / "docs/skills/ppt-pipeline.assets/发布记录.md"

t = SK.read_text(encoding="utf-8")
t2 = re.sub(r'(metadata:\s*\n\s*version:\s*")[\d.]+(")', r"\g<1>2.9\g<2>", t, count=1)
assert t2 != t
SK.write_text(t2, encoding="utf-8")
print("✓ 版本 -> 2.9")

entry = """
## v2.9（2026-11-29）— 全部吸收新机实测缺陷（PATCH-2026-11-29.md）

来源：另一台干净机器（Windows 11 / 用户 18378 / **只有 Windows PowerShell 5.1** /
`python` 是 Microsoft Store 0 字节存根）实跑整条链路后留下的记录。逐条修进源码，不再靠现场打补丁。

| # | 缺陷 | 现象 | 修法 |
| --- | --- | --- | --- |
| P1 | 门禁拒收带 BOM 的 JSON | PowerShell 5.1 的 `Set-Content -Encoding UTF8` 会写 BOM → `Unexpected UTF-8 BOM`，所有门禁吞掉 `plan.json`/蓝图/字体方案 | 全包 `read_text(encoding="utf-8")` → **`utf-8-sig`**（**64 处 / 27 个文件**；对无 BOM 文件等价） |
| P2 | `fontembed.py` 写死 `C:\\Users\\Administrator` | 逐用户字体（`%LOCALAPPDATA%\\Microsoft\\Windows\\Fonts`）全判"没装" → 嵌入流程进不去 | 已改 `%LOCALAPPDATA%`（v2.8 已修，本版复核保留） |
| P3 | **七款里 3 款族名错** | `仿宋_GB2312`/`方正楷体GBK`/`方正北魏楷书GBK` 在 TTF 里不存在 → PowerPoint 静默回退（标题实际不是书法体） | 全包改真实族名：**`仿宋` / `方正楷体_GBK` / `方正北魏楷书_GBK`**（TTF name 表实测确认）；`fonts.json`+`fonttool.py` 常量+`plan init` 默认+SKILL 字体表 同步，旧名留作 alias；用户原件（skill-package）不动 |
| P4 | `gateway.py` 找不到 `assets/fonts/fonttool.py` | 字体门永久 `exit 3 未评估` → 项目级门禁永远过不了 | `resolve_script` 增加 `assets/<子目录>/` 候选（assets → assets/fonts → new/） |
| P5 | HKCU 字体键混入 `sdk_init_timestamp`（REG_DWORD） | `Path(int)` 崩 → `fonttool list/resolve/check-deck` 全不可用 | `system_font_map` 跳过非字符串值 |
| P6 | `fonttool install` 重复执行 | `WinError 32`（字体被缓存/Office 占用） | 同尺寸目标文件跳过复制（幂等） |
| 环境 | `render_pages.ps1` 无 BOM | 5.1 按 GBK 读 → 满屏语法错，渲染断 | `render_pages.ps1` / `ensure_pwsh.ps1` **补 UTF-8 BOM** |
| 环境 | 执行策略 Restricted | 所有 `.ps1` 拒执行 | `envcheck` 新增**行为测试**（真跑一个最小 .ps1，pwsh 7 受限才算失败；5.1 仅信息） |
| 环境 | `python` 是 Store 存根（9009） | 所有 `python …` 命令直接死 | `envcheck` 新增 Store 存根检测 + 文档给 winget 安装命令；包根 `run.cmd` 兜底 |
| 杂项 | `\\W` 转义警告（4 个文件） | 启动刷警告，看着像故障 | 全部改 `\\\\Windows` |

**envcheck 现在 13 项**：PowerShell 7 / 脚本可执行 / PATH 上的 python / ppt-master 已装 / 是否最新 /
Python 依赖 / 字体库 / 用户技能包 / 图片采集 API / PowerPoint / Python 版本 / 身份 cookie / 技能包自更新。

**验证**：`fonttool list` 正常（改前因缺 `import os` 会崩）；`resolve --role body` → `仿宋`；
`plan init` 的七款为新族名；`gateway` 五道门全跑（`gates_skipped=0`）；本机 envcheck 除"未跑第 0 步"外全绿。
"""
rt = REC.read_text(encoding="utf-8")
if "## v2.9（2026-11-29）" not in rt:
    REC.write_text(rt.rstrip() + "\n" + entry, encoding="utf-8")
    print("✓ 发布记录已加 v2.9")
