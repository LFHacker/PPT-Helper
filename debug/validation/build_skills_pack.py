# -*- coding: utf-8 -*-
r"""把自建 skills 打成一个可安装的 zip 包。

产出：
  release/ppt-skills-pack_latest.zip
结构：
  ppt-skills-pack/
    README.md                     安装说明 + 三方依赖边界
    Install.ps1                   一键装到 %DSH_HOME%\skills
    skills/ppt-pipeline/SKILL.md
    skills/ppt-pipeline/assets/make_multimodal_probe.py
    skills/ppt-image-sourcing/SKILL.md
    MANIFEST.txt                  文件清单 + SHA256
"""
import json
import os
import hashlib
import pathlib
import shutil
import sys
import zipfile

sys.stdout.reconfigure(encoding='utf-8')

# 2026-11-29：开发版搬到 C:\0.Computer\ppt-helper\debug，脚本跟着源走（不再写死盘符）
WS = pathlib.Path(__file__).resolve().parent.parent
SRC = WS          # debug 根目录本身就是技能包开发树（不再有 docs/skills 这一层）
STAGE = WS / '_build' / 'ppt-skills-pack'
OUT_DIR = pathlib.Path(os.environ.get('DSH_PACK_OUT') or (WS / '_build'))   # 只打到 _build；release 由 push_release.py 校验通过后才写
OUT = OUT_DIR / 'ppt-skills-pack_latest.zip'

if STAGE.exists():
    shutil.rmtree(STAGE)
STAGE.mkdir(parents=True)
OUT.parent.mkdir(parents=True, exist_ok=True)

# --- 1. 复制 skill 源 ---

def _non_redistributable_fonts(assets_dir):
    """从 fonts.json 读出"不可再分发"的字体文件名，打包时剔除（本机照常可用）。"""
    manifest = assets_dir / 'fonts' / 'fonts.json'
    if not manifest.is_file():
        return set()
    try:
        data = json.loads(manifest.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:   # 只吞"读不到/格式坏"，别把代码错误也吞了
        print(f'[warn] 字体清单读取失败：{manifest}（{exc}）')
        return set()
    names = {'fangsong_gb2312.ttf'}   # 系统仿宋（simfang.ttf）同样不可再分发
    for item in data.get('fonts', []):
        lic = item.get('license') or {}
        if isinstance(lic, dict) and lic.get('redistributable') is False:
            name = pathlib.Path(str(item.get('bundled_file') or '')).name
            if name:
                names.add(name)
    return names

# 暂存区必须每次重建：否则上一轮的文件（比如已剔款的字体）会留在包里
if STAGE.exists():
    shutil.rmtree(STAGE)
STAGE.mkdir(parents=True, exist_ok=True)


def _pack_version(root) -> str:
    """读技能包版本号（apps: SKILL.md 的 metadata.version）。读不到就返回空串。"""
    import re
    sk = root / 'ppt-pipeline.SKILL.md'
    if not sk.is_file():
        return ''
    m = re.search(r'metadata:\s*\n\s*version:\s*"?([\d.]+)"?',
                  sk.read_text(encoding='utf-8'))
    return m.group(1) if m else ''


for name in ('ppt-pipeline', 'ppt-image-sourcing'):
    dst = STAGE / 'skills' / name
    dst.mkdir(parents=True)
    shutil.copyfile(SRC / f'{name}.SKILL.md', dst / 'SKILL.md')
    assets = SRC / f'{name}.assets'
    if assets.is_dir():
        dev_only = set()
        note = assets / '.dev-only'
        if note.is_file():
            dev_only = {line.strip() for line in note.read_text(encoding='utf-8').splitlines()
                        if line.strip() and not line.startswith('#')}
        # 默认全量打包（用户 2026-11-06 决定：字体全给）。
        # 若将来要公开发布、需剥离商业字体：设 DSH_STRIP_COMMERCIAL_FONTS=1
        stripped = _non_redistributable_fonts(assets) if os.environ.get('DSH_STRIP_COMMERCIAL_FONTS') == '1' else set()
        # 2026-11-29：绝不许把 __pycache__ / *.pyc 打进包（开发树跑过测试就会有）
        ignore = sorted(dev_only | stripped | {'__pycache__', '*.pyc', '*.pyo'})

        # 2026-11-30：**包里只留当前版本的 CHECK-*.txt**。
        # 事故：assets 里堆了 2.3~3.6 共 11 份校验文件，每份第一行都写着「技能包 vX.X」，
        # 任何 agent 扫目录都会读到任意一个版本号 —— 实测有会话据此把 3.6 报成 3.4。
        # 版本号在一个包里只能出现一次，就在 SKILL.md。
        cur_ver = _pack_version(SRC)
        stale_checks = sorted({p.name for p in assets.glob('CHECK-*.txt')
                               if p.name != f'CHECK-{cur_ver}.txt'})
        ignore = sorted(set(ignore) | set(stale_checks))
        if stale_checks:
            print(f'     只打当前版本的校验文件 CHECK-{cur_ver}.txt，'
                  f'剔除历史 {len(stale_checks)} 份')
        shutil.copytree(assets, dst / 'assets',
                        ignore=shutil.ignore_patterns(*ignore) if ignore else None)
        if stripped:
            print(f'     剔除不可再分发字体 {len(stripped)} 款：{", ".join(sorted(stripped))}')

README = '''# PPT Skills Pack · ppt-pipeline + ppt-image-sourcing

两个自建 skill，配合第三方 `ppt-master` 与你自己的 PPT 技能包使用。

## 装了什么

| 名字 | 作用 |
| --- | --- |
| `ppt-pipeline` | 五步总流程：环境自检与安装 → 读规范 → 告知可提要求 → 需求对齐 → 生产与交付（定稿点插入图片流程） |
| `ppt-pipeline/assets/skill-package/` | **你的 PPT 技能包本体**：根 SKILL.md + 5 个类型文件 + 示范库 + 全部总览图与分页预览图（174 个文件，约 20 MB） |
| `ppt-pipeline/assets/make_multimodal_probe.py` | 多模态自检探针：生成带随机验证码的图，让模型读；读得出 = 支持看图 |
| `ppt-image-sourcing` | 图片子规程：浏览器取材 → 同色相双色调 → 视觉复核（六条判据/红黄绿）→ 按 ppt-master 契约落进 SVG 与原生 PPTX |

**本包不含**：
- ppt-master 本体（第三方 MIT 资产，第 1 步按需下载）；
- 技能包 `模板/原件/` 下的成品 PPTX/PDF（约 450 MB，体积过大）—— 需要原件时从原路径取，包内有 `模板/_原件未随包分发.md` 说明。

## 1. 安装（3 种方式任选）

```powershell
# 方式 A：一键（推荐）
powershell -ExecutionPolicy Bypass -File .\\Install.ps1
# 已存在旧版要覆盖：
powershell -ExecutionPolicy Bypass -File .\\Install.ps1 -Force

# 方式 B：手动复制
#   把 skills\\ppt-pipeline、skills\\ppt-image-sourcing 两个目录
#   整个复制到 %DSH_HOME%\\skills\\ 下（DSH_HOME 未设置时默认 %USERPROFILE%\\.dsh）

# 方式 C：装到别处（如别的 profile）
powershell -ExecutionPolicy Bypass -File .\\Install.ps1 -Target "<目标目录>\\skills"
```

装完**新开会话**生效（技能目录会刷新）。

> **路径记号**：`%DSH_HOME%` 默认是 `%USERPROFILE%/.dsh`；若目标环境自定义了 `DSH_HOME`（如 `<自定义目录>`），`Install.ps1` 会自动装到 `$env:DSH_HOME/skills`，文档里的 `%DSH_HOME%` 也按此理解。

## 2. 前置依赖（**你的 PPT 技能包已内含**，只需准备下面两样）

### ① ppt-master（第三方，MIT，**必须用最新版**）

> 它**没打进本包**：MIT 允许分发，但塞进来要多 48 MB，还会把版本冻结在我们打包那天。
> 规矩是**用的时候现装最新版**；装不上就停下来问，不许拿旧版凑（详见 `ppt-pipeline` 的 §1.1）。

```powershell
# 1) 查上游最新 tag（有 gh 时也可：gh api repos/hugohe3/ppt-master/releases/latest --jq .tag_name）
$latest = (git ls-remote --tags --refs https://github.com/hugohe3/ppt-master |
  ForEach-Object { ($_ -split '/')[-1] } |
  Where-Object { $_ -match '^v?\\d+\\.\\d+\\.\\d+$' } |
  Sort-Object { [version]($_ -replace '^v','') } | Select-Object -Last 1) -replace '^v',''

# 2) 克隆到 vendor（**不要直接克隆进 skills 目录** —— 它是 monorepo，skill 在下一层）
$vendor = "$env:DSH_HOME/vendor/ppt-master-v$latest"
git clone --depth 1 --branch "v$latest" https://github.com/hugohe3/ppt-master $vendor
#    升级必须**先删后拷**：Copy-Item -Recurse 往已存在的目录里拷会套一层
Remove-Item "$env:DSH_HOME/skills/ppt-master" -Recurse -Force -ErrorAction SilentlyContinue
Copy-Item "$vendor/skills/ppt-master" "$env:DSH_HOME/skills/ppt-master" -Recurse

# 3) 装完验证：版本号 / LICENSE / 文件数 / 有没有套一层
(Select-String "$env:DSH_HOME/skills/ppt-master/SKILL.md" -Pattern '^\\s*version:').Line
Test-Path "$env:DSH_HOME/skills/ppt-master/LICENSE"
(Get-ChildItem "$env:DSH_HOME/skills/ppt-master" -Recurse -File).Count     # ≈1.3 万
Test-Path "$env:DSH_HOME/skills/ppt-master/ppt-master"                     # 必须 False

# 4) Python 依赖
pip install -r "$env:DSH_HOME/skills/ppt-master/requirements.txt"
```

> ⚠ 直接 `git clone … "$env:DSH_HOME/skills/ppt-master"` 会**多套一层**（`skills/ppt-master/ppt-master/…`），
> SKILL.md 找不到、技能不生效 —— 这个坑真踩过。
> ⚠ 离线分发：把上游 `skills/ppt-master` 原样打包时必须带上 `LICENSE`、
> `templates/icons/THIRD_PARTY_NOTICES.md`、`templates/sounds/THIRD_PARTY_NOTICES.md`、
> `scripts/pptx_shapes/data/NOTICE.md`（图标含 CC BY 4.0 需署名 Noah Jacobus；形状数据 Apache-2.0 需留 NOTICE）。

### ② 浏览器自动化（C1）—— 按 agent 类型二选一

```powershell
# (a) 如果 agent 是 DeepSeek Harness：用即定插件（不要换别的）
dsh plugin --profile desktop add @wxg-prc-cpg/browser-skill-dsh-plugin
#     前提：bsk CLI + 浏览器扩展已装。插件版本决定工具名：0.3.2=browser_*，0.3.3+=bsk_*（无旧名别名）

# (b) 如果 agent 不是 DSH：**让 agent 自己去找适合本 agent 的浏览器控制插件并安装**
#     验收标准（缺一条不用）：能读页面 HTML / 能点按 / 有会话句柄 / 能跑通"打开图库搜索页→拿到≥3条图片直链"
#     装完把"装了什么+版本"记进项目 notes
```

**你的 PPT 技能包不需要单独准备** —— 已随本包装到：

```
%DSH_HOME%/skills/ppt-pipeline/assets/skill-package/PPT技能包-带模板/
  ├─ SKILL.md                    （类选择）
  ├─ 讲课比赛型/PPT技能包-讲课比赛型.md
  ├─ 答辩型/ · 课堂作业·汇报型/ · 讲课型（纯授课）/ · 通用（未指定类型）/
  ├─ 示范库/两版成功案例.md
  ├─ 读我-关于原件.md
  └─ <各类型>/模板/   总览图 + page-*.jpg（版式参考）
```

需要换成你自己更新的版本：直接用新版覆盖这个 `PPT技能包-带模板/` 目录即可；或者保持桌面原件更新，并在对话里说「用我桌面那份技能包」。
`模板/原件/`（成品 PPTX/PDF，约 450 MB）不在包内，需要时从桌面原件取。

## 3. 自检

```powershell
# 依赖
python -c "import pptx, PIL, numpy, yaml; print('deps ok', pptx.__version__)"

# 多模态（生成图后让模型 read_image 读它，能读出 4 位码 + 图形颜色即可）
python "$env:DSH_HOME\\skills\\ppt-pipeline\\assets\\make_multimodal_probe.py"
```

## 4. 怎么触发

- 说「**做个 PPT**」「讲课 PPT」「比赛课件」→ 命中 `ppt-pipeline`
- 说「**给 PPT 配图 / 找图 / 换图**」→ 命中 `ppt-image-sourcing`
- 想强制走全流程：说「按 `ppt-pipeline` 走一遍」，或直接 `/ppt-pipeline`

## 5. 边界（重要）

| 依赖 | 能不能改 |
| --- | --- |
| `ppt-master` | **不改**。升级 = 重新下载。要偏离它的规范，写进项目自己的 `design_spec.md` |
| 你的 PPT 技能包 | **不改**（原件）。偏离项写进项目的 `交付说明.md` |
| 本包两个 skill | 随便改，改完重新装即可 |

## 5. 可移植性：换 agent 怎么办

两个 skill 需要的能力只有四样：**浏览器自动化 / 看图 / 命令执行 / 文件读写**。选实现按 agent 类型走：

| agent | 浏览器自动化怎么来 |
| --- | --- |
| **DeepSeek Harness（DSH）** | **用即定插件** `@wxg-prc-cpg/browser-skill-dsh-plugin`（本项目指定，不要换）。装法见 §2 ②(a) |
| **其他 agent**（Cursor / Claude Code / Codex / OpenClaw / Cline…） | **让 agent 自己检索、评估、安装**适合本 agent 的浏览器控制能力。选型验收：能读 HTML、能点按、有会话句柄、跑通"打开图库搜索页→拿到 ≥3 条图片直链" |
| 都没有 / 不想装 | 降级：直接抓图片直链，只做文本级筛图；**或让模型自己生成图**。两种情况都要在交付说明写明 |

- **工具名不要硬编码**：DSH 插件 0.3.3 把 `browser_*` 改成了 `bsk_*` 且无别名 —— 永远以本会话实际暴露的工具名为准。
- **skill 格式**：DSH 与 Claude Code 都是 `SKILL.md` + `name`/`description` frontmatter，可原样复用；Cursor（`.cursor/rules`）、Cline 等需转成自家规则文件，内容照抄。

## 5.1 图片从哪来：**先搜实拍，搜不到才生成**

| 优先级 | 方式 |
| --- | --- |
| **1（默认）** | 浏览器搜可商用实拍（Pexels / Pixabay / CC0…） |
| **2** | 模型自己生成（GPT/DALL·E、Gemini、FLUX、即梦…）；DSH 侧可用 ppt-master `image_gen.py`，需配 key |
| 3 | 用户自带素材 |
| 4 | 原生 SVG 示意图（不能顶替"封面/章节/致谢必须有图"） |

生成图的五条铁律：不当真实记录 / 图上不许有文字 / 必须过视觉复核（查乱码·假公式·水印·肢体）/ 登记为 `AI-generated`+`license_tier: manual` / 交付说明写明哪几页是生成图。

## 6. 版本

- **v1.3**（2026-10-19）：**把 PPT 技能包本体打进包里**（此前只写了路径引用，换机器就失效）。含规范文本 + 5 个类型 + 示范库 + 总览图/分页预览图，共 174 个文件约 20 MB；不含 `模板/原件/`（450 MB 成品参考件）。读取优先级：包内副本 → 用户桌面原件（用户说要用新版时）。
- **v1.2**（2026-10-19）：按用户口径重写工具适配 —— **DSH 用即定插件；非 DSH 由 agent 自己找适合本 agent 的浏览器控制插件**（附选型验收标准）。新增图片取材优先级：**浏览器搜实拍 > 模型自己生成**，含生成图五条铁律与 `AI-generated` 登记写法。
- v1.1（2026-10-19）：把"检查 DSH 插件路径"改成"探测能力"；补工具名换算与降级路径；补回 `ppt-image-sourcing` 丢失的 §3 标题。
- v1.0（2026-10-19）：首版打包。
- 适用：Windows + PowerShell 5.1+；DSH 或其他 shell-capable agent。
'''

PS1 = '''<#
  Install.ps1 — 把本包里的 skills 安装到 %DSH_HOME%\\skills（默认 %USERPROFILE%\\.dsh\\skills）；加 -InstallFonts 同时注册七款字体
  用法：
    powershell -ExecutionPolicy Bypass -File .\\Install.ps1
    powershell -ExecutionPolicy Bypass -File .\\Install.ps1 -Force
    powershell -ExecutionPolicy Bypass -File .\\Install.ps1 -Target "<目标目录>\\skills"
#>
param(
  [string]$Target = '',
  [switch]$Force,
  [switch]$InstallFonts   # 安装时把七款字体注册到当前用户
)

$ErrorActionPreference = 'Stop'
$src = Join-Path $PSScriptRoot 'skills'

# 目标目录：优先显式 -Target，其次自定义 DSH_HOME，最后默认 ~/.dsh/skills
if (-not $Target) {
  $home_ = if ($env:DSH_HOME) { $env:DSH_HOME } else { Join-Path $env:USERPROFILE '.dsh' }
  $Target = Join-Path $home_ 'skills'
}

if (-not (Test-Path $src)) { throw "找不到 skills 目录：$src" }
if (-not (Test-Path $Target)) { New-Item -ItemType Directory -Path $Target -Force | Out-Null }

Write-Host "目标目录：$Target"
$n = 0
foreach ($d in Get-ChildItem $src -Directory) {
  $dst = Join-Path $Target $d.Name
  if (Test-Path $dst) {
    if (-not $Force) {
      Write-Warning "$($d.Name) 已存在，跳过（要覆盖请加 -Force）"
      continue
    }
    Remove-Item $dst -Recurse -Force
  }
  New-Item -ItemType Directory -Path $dst -Force | Out-Null
  Copy-Item (Join-Path $d.FullName '*') -Destination $dst -Recurse -Force
  $files = (Get-ChildItem $dst -Recurse -File | Measure-Object).Count
  Write-Host ("  OK  {0}  ({1} 个文件)" -f $d.Name, $files)
  $n++
}
Write-Host ""
Write-Host "已安装 $n 个 skill。新开一个会话即可生效。"

if ($InstallFonts) {
  $ft = Join-Path $Target "ppt-pipeline\assets\fonts\fonttool.py"
  if (Test-Path $ft) {
    Write-Host "注册七款字体到当前用户…"
    $pyc = Get-Command python -ErrorAction SilentlyContinue
    if (-not $pyc) { $pyc = Get-Command py -ErrorAction SilentlyContinue }
    if ($pyc) {
      if ($pyc.Name -eq "py.exe") { & $pyc.Source -3 $ft install | Out-Host }
      else { & $pyc.Source $ft install | Out-Host }
    } else {
      Write-Warning "找不到 python，字体未注册；稍后手工运行 fonttool.py install"
    }
  } else {
    Write-Warning "字体工具不在 $ft"
  }
}
'''

(STAGE / 'README.md').write_text(README, encoding='utf-8', newline='\n')

# PowerShell 5.1 读无 BOM 的 UTF-8 会按 GBK 解，中文直接语法报错 -> 必须带 BOM
(STAGE / 'Install.ps1').write_text(PS1, encoding='utf-8-sig', newline='\r\n')

# --- 2. MANIFEST ---
rows = []
for p in sorted(STAGE.rglob('*')):
    if p.is_file():
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        rows.append((p.relative_to(STAGE).as_posix(), p.stat().st_size, h))
manifest = ['# ppt-skills-pack 文件清单', f'# generated 2026-10-19', '']
manifest += [f'{h}  {size:>7d}  {name}' for name, size, h in rows]
(STAGE / 'MANIFEST.txt').write_text('\n'.join(manifest) + '\n', encoding='utf-8', newline='\n')

# 2.8：包根也放一份 run.cmd（自动找解释器，摆脱 PATH 依赖）
_run_cmd = SRC / 'ppt-pipeline.assets' / 'run.cmd'
if _run_cmd.is_file():
    shutil.copyfile(_run_cmd, STAGE / 'run.cmd')


# --- 3. 打包 ---
if OUT.exists():
    OUT.unlink()
with zipfile.ZipFile(OUT, 'w') as z:
    for p in sorted(STAGE.rglob('*')):
        if p.is_file():
            rel = 'ppt-skills-pack/' + p.relative_to(STAGE).as_posix()
            # 图片本身已压缩，用 STORE 免得白耗时间；文本仍 deflate
            if p.suffix.lower() in ('.jpg', '.jpeg', '.png', '.webp'):
                z.write(p, rel, compress_type=zipfile.ZIP_STORED)
            else:
                z.write(p, rel, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)

print(f'packed -> {OUT}')
print(f'size   = {round(OUT.stat().st_size/1024/1024, 2)} MB')
print(f'sha256 = {hashlib.sha256(OUT.read_bytes()).hexdigest()}')
print('\n顶层 entries（只列非 skill-package 部分）:')
with zipfile.ZipFile(OUT) as z:
    for i in z.infolist():
        if 'skill-package' not in i.filename:
            print(f'  {i.file_size:>8d}  {i.filename}')
    pkg = [i for i in z.infolist() if 'skill-package' in i.filename]
    print(f'\n  skill-package: {len(pkg)} 个文件, '
          f'{round(sum(i.file_size for i in pkg)/1024/1024, 2)} MB')

