# 本机的两个版本（2026-11-29 定）

```
C:\0.Computer\ppt-helper\
├─ debug\     ← 开发版（唯一真源）：改这里
└─ release\   ← 发行版：服务器上那一份的快照，不要手改
```

## 一、开发时

只改 `debug\`。它是技能包的**开发树**：

```
debug\
├─ ppt-pipeline.SKILL.md          ← 主技能（版本号在 metadata.version）
├─ ppt-pipeline.assets\           ← 它的一切工具/规范/字体
├─ ppt-image-sourcing.SKILL.md
├─ ppt-image-sourcing.assets\
├─ NEW-RELEASE.txt                ← 下次发版给用户看的公告原文
└─ validation\
    ├─ build_skills_pack.py       ← 打包（只写 debug\_build，不碰 release）
    └─ release.py                 ← 唯一发版入口
```

## 二、发版

> ⚠️ **更新公告正文由用户本人撰写**（2026-11-29 用户明确要求）。
> `NEW-RELEASE.txt` 里的字就是弹窗给用户看的那段 —— **AI 不得代笔、不得改写、不得沿用上一次**。
> 发版前必须等用户给出这次的公告原文；`release.py` 已经加了硬闸：
> 若公告内容与线上那份一致（= 忘了换），直接拒绝上传。

```powershell
cd C:\0.Computer\ppt-helper\debug

# 1) 公告：由用户写（AI 只提醒、不代写）
notepad NEW-RELEASE.txt

# 2) 打包 + 看计划（dry-run：不联网、不写 release）
python validation\release.py

# 3) 用户同意后才真发
python validation\release.py --push
```

`--push` 做的事，以及它为什么安全：

1. 打包 → `debug\_build\ppt-skills-pack_latest.zip`
2. 上传 zip + 写服务器 `version.json`（版本号取自 `ppt-pipeline.SKILL.md`）
3. **回读服务器 sha256**，和本地不一致就停下、**不同步 release**
4. 一致才把 zip 和解包目录同步到 `C:\0.Computer\ppt-helper\release\`

所以 `release\` 永远等于"线上那一份"，不会出现本地重建的半成品。

## 三、不许做的事

| 不许 | 为什么 |
| --- | --- |
| 手工改 `release\` | 它只是线上快照，改了就和服务器对不上 |
| 不加 `--push` 就期望"已经发了" | 默认是 dry-run，只打包不上传 |
| 用旧仓库里的 `validation\deploy.ps1 -Install` 覆盖本机 | 本机不再手工装 —— 你要用新版就跑一次自更新（见下） |
| 在 `D:\0.computer\1.Python\ppt-helper` 里改 `docs\skills` | 那是迁走前的历史副本，已冻结，不再维护 |

## 四、本机怎么用到最新版

不手工装。让客户端自己拉：

```powershell
python "$env:USERPROFILE\.dsh\skills\ppt-pipeline\assets\selfupdate.py" --check
```

或者在真实使用场景里走第 0 步（`start.py`），它会自动比版本、下载、校验、覆盖。
`%DSH_HOME%\skills\ppt-pipeline` 是**部署产物**，不是第三个版本。

## 五、版本号怎么定

改 `debug\ppt-pipeline.SKILL.md` 的 `metadata.version`，三处会自动跟上：
`_build` 里的包、服务器 `version.json`、以及客户端 `selfupdate` 的比较基线。

> 发版前记得把 `NEW-RELEASE.txt` 换成**这次**的公告，否则用户弹窗看到的是上次的内容。
