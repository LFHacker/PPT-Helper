# -*- coding: utf-8 -*-
"""守门测试：发行包里不许有"指向不存在文件"的引用。

规则：
  所有子技能 SKILL.md（docs/skills/*.SKILL.md）里提到的 *.py / *.ps1（以及反引号里的
  相对脚本路径），必须在包内真实存在；只有 .dev-only 明确排除的研发工具除外。
  历史存档章节（§1.1.1 ppt-master 安装）不参与检查。

2026-11-29 扩充：原先只扫 ppt-pipeline/SKILL.md，导致 ppt-image-sourcing 里
svg_quality_checker / finalize_svg / visual_review 等停用脚本留了两轮没被发现。
"""
import io
import re
import sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

SKILLS_DIR = Path(r"D:\0.computer\1.Python\ppt-helper\docs\skills")
ASSETS_DIRS = [Path(r"D:\0.computer\1.Python\ppt-helper\docs\skills\ppt-pipeline.assets")]
DEVONLY = Path(r"D:\0.computer\1.Python\ppt-helper\docs\skills\ppt-pipeline.assets\.dev-only")

# 已知停用的 ppt-master 脚本：只要出现在"可执行命令"语境里就算悬空引用
RETIRED = {
    "image_gen.py", "visual_review.py", "analyze_images.py",
    "svg_quality_checker.py", "finalize_svg.py", "svg_to_pptx.py",
}

# 这些名字是"工程内自建脚本"的示例（写进项目目录，不随包），不算悬空
EXAMPLES = {"make_photos.py"}

# ppt-master 自带的脚本：属外部依赖（装了才有），写明 ppt-master\scripts 路径即可，不算本包悬空
EXTERNAL_HINT = re.compile(r"ppt-master[\\/]+scripts")

allow = set()
if DEVONLY.is_file():
    for ln in DEVONLY.read_text(encoding="utf-8").splitlines():
        ln = ln.strip()
        if ln and not ln.startswith("#"):
            allow.add(ln)

present = set()
for d in ASSETS_DIRS + sorted(SKILLS_DIR.glob("*.assets")):
    if d.is_dir():
        present |= {p.name for p in d.rglob("*") if p.is_file()}
# 同目录 scripts/ 之类也算（ppt-master 侧不参与，这里只管本包）
for p in SKILLS_DIR.glob("*.assets/*"):
    if p.is_file():
        present.add(p.name)

problems = []
for skill_md in sorted(SKILLS_DIR.glob("*.SKILL.md")):
    text = skill_md.read_text(encoding="utf-8")
    text = re.sub(r"### 1\.1\.1.*?(?=\n## )", "", text, flags=re.S)   # 历史存档章节
    names = sorted(set(re.findall(r"([A-Za-z0-9_\-]+\.(?:py|ps1))", text)))
    # 悬空判定：排除停用脚本（它们单独判"是否仍在命令里"）与工程内示例脚本
    # 出现在 ppt-master\scripts\ 路径里的脚本属外部依赖（装了 ppt-master 才有）
    external = {n for line in text.splitlines() if EXTERNAL_HINT.search(line)
                for n in re.findall(r"([A-Za-z0-9_\-]+\.py)", line)}
    missing = [n for n in names
               if n not in present and n not in allow and n not in RETIRED
               and n not in EXAMPLES and n not in external]
    retired_hits = [n for n in names if n in RETIRED]
    print(f"{skill_md.name}: 提到 {len(names)} 个脚本 → 包里找不到 {missing or '无'}")
    if missing:
        problems.append((skill_md.name, missing, "悬空引用"))
    # 停用脚本可以出现在"说明它已停用"的句子里，但不能出现在命令行里
    for n in retired_hits:
        for line in text.splitlines():
            if EXTERNAL_HINT.search(line):
                continue
            if n in line and re.search(r"(python|pwsh|\.\\|scripts/)", line) and "停用" not in line:
                problems.append((skill_md.name, [n], f"仍在命令里：{line.strip()[:70]}"))
                break

print(f"\n研发专用（.dev-only 豁免）：{sorted(allow)}")
if problems:
    print("\nFAIL：")
    for name, items, why in problems:
        print(f"  - [{name}] {items}  {why}")
    raise SystemExit(1)
print("\nPASS：两份 skill 都没有悬空引用，也没有可执行的停用脚本")
