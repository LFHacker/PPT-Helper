# PPT-Helper · 技能包开发与发行

两个目录，两个身份：

```
debug/     开发版（唯一真源）—— 改这里
release/   发行版（线上那份的快照）—— 不要手改
```

## 开发

只改 `debug/`：

| 文件 | 是什么 |
| --- | --- |
| `ppt-pipeline.SKILL.md` | 主技能，版本号在 `metadata.version` |
| `ppt-pipeline.assets/` | 它的一切工具、规范、字体 |
| `ppt-image-sourcing.SKILL.md` / `.assets/` | 图片子规程 |
| `NEW-RELEASE.txt` | 下次发版给用户看的公告原文（弹窗显示的就是这段） |
| `validation/build_skills_pack.py` | 打包器（只写 `debug/_build`） |
| `validation/release.py` | **唯一发版入口** |

## 发版

```powershell
cd debug
notepad NEW-RELEASE.txt          # 1) 写这次的公告
python validation\release.py     # 2) 打包 + 看计划（dry-run，不联网、不写 release）
python validation\release.py --push   # 3) 用户同意后：上传 → 校验 → 同步 release
```

`--push` 的闸门在脚本里：上传后**回读服务器 sha256**，与本地不一致就停下、**不同步 release**。
所以 `release/` 永远等于线上那一份。

## 本机怎么用到最新版

不手工安装。`%DSH_HOME%\skills\ppt-pipeline` 是部署产物，由客户端 `selfupdate` 从服务器拉：

```powershell
python "$env:USERPROFILE\.dsh\skills\ppt-pipeline\assets\selfupdate.py" --check
```

## 依赖

```powershell
python -m pip install -r debug\ppt-pipeline.assets\requirements.txt
```

四个必需：`python-pptx` / `Pillow` / `numpy` / `python-docx`。
缺任何一个，对应门禁会在运行时失败（v3.1 起会明确报错，不再静默跳过材料）。

## 这个仓库里没有什么

- `debug/_build/`、`_runs/`（构建产物与本地实验）—— 已 gitignore
- `release/ppt-skills-pack/` 解包目录 —— 用 zip 解压即可，不重复入库
