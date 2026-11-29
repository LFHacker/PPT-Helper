# 发行版（线上那份的快照）

```
ppt-skills-pack_latest.zip   ← 与服务器上那份逐字节一致
```

sha256 与版本以服务器 `version.json` 为准；本目录的文件**只在 `release.py --push` 校验通过后**才会被写入，
所以这里的内容永远等于线上那一份，不会出现本地重建的半成品。

解包目录（`ppt-skills-pack/`）不进 git —— 用 zip 解压即可，避免同一批文件在仓库里存两份。

装到本机不要手工复制：客户端 `selfupdate` 会从服务器拉最新版。
