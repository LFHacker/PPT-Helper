# 本工作区的 DSH Skills（自建部分）

这里放**我们自己写的** skill 源文件，安装到 `%USERPROFILE%\.dsh\skills\` 后才生效。

| 文件 | 安装后名字 | 作用 |
| --- | --- | --- |
| `ppt-pipeline.SKILL.md` | `ppt-pipeline` | **总流程编排**：环境自检 → 读规范 → 收需求 → 对齐 → 生产交付（定稿点插图片流程） |
| `ppt-pipeline.assets/make_multimodal_probe.py` | 随 `ppt-pipeline` 装到 `assets/` | 多模态自检探针（生成带随机码的图，让模型读） |
| `ppt-image-sourcing.SKILL.md` | `ppt-image-sourcing` | 图片取材子规程：查询构造 → 编号联系表 → 视觉筛选 → 落进 SVG/PPTX |
| `ppt-image-sourcing.assets/imagefind.py` | 随 `ppt-image-sourcing` 装到 `assets/` | **图片层唯一执行入口**：`lint-query` / `shortlist` / `pick` / `extract` / `plan` / `check` |

> ⚠️ `imagefind.py` 装在 **`ppt-image-sourcing`** 的 assets 里（不是 ppt-pipeline），因为它属于图片子规程。
> 两份 SKILL.md 里都写成 `...\imagefind.py`，`rework.py` 也是按"兄弟技能"去两个目录里找的 —— **别搬位置**。

## 安装 / 更新

```powershell
python validation\install_skill.py            # 全部（在仓库根执行）
python validation\install_skill.py ppt-pipeline  # 单个
```

装完技能目录会刷新；已开的会话用新名单即可，必要时重开会话。

## 不在本目录的三方依赖（只引用，不复制、不修改）

| 依赖 | 位置 | 来源 |
| --- | --- | --- |
| `ppt-master` | `%USERPROFILE%\.dsh\skills\ppt-master\` | https://github.com/hugohe3/ppt-master （MIT，作者 Hugo He） |
| `browser-skill` 插件 | `%USERPROFILE%\.dsh\profiles\desktop\node_modules\@wxg-prc-cpg\browser-skill-dsh-plugin\` | npm 包 `@wxg-prc-cpg/browser-skill-dsh-plugin` |
| 用户 PPT 技能包 | `<用户原件目录>\2-有模板（原件）技能包\PPT技能包-带模板\`（未随包分发） | 用户自有资产（原件，勿改） |

> 规矩：这三样只读、只调用。要偏离它们的规范，写进**项目自己**的 `design_spec.md` / `交付说明.md`，别动别人的文件。

## 生产包 vs 研发工具（2026-11-06 定）

`ppt-pipeline.assets/.dev-only` 列出**只进 git、不进生产包/发行版**的文件：

```
active.py        主动学习（挑样本 → 盲选 → 拟合权重）
dataset.py       训练数据管道（特征 / 配对 / 合成负样本）
labels.jsonl     训练标签
model.json       拟合出的权重
```

`validation/install_skill.py` 与 `validation/build_skills_pack.py` 都读这个清单并跳过；
**加到清单里的东西，外部 agent 拿到的 skill 包里就不该存在**。

⚠ 两个不要误排除：
- `bench_raw.json`：`score.py` 的运行时依赖（标杆归一基准），**必须随包发**；
- `layout_recipes.json` / `design_params.json`：版面配方与设计参数，产出端要用，**随包发**。

规矩：**研发能力可以留在仓库里积累，但不要让外部用户去加载"还没训练好的模型"**。
