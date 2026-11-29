# 交付视觉门禁

完成 PPTX 后，将文件交回本项目运行：

```powershell
.\.venv\Scripts\python.exe audit_pptx.py <你的PPTX路径>
```

配置 `config/vision_config.json` 后，门禁会额外使用独立视觉模型审阅构图与作者感。

只有报告结论为 `PASS` 才能称为最终版或交付版。`REJECT` 与 `NEEDS_REWORK` 必须按生成的 `rework_prompt.md` 逐页返工后重新提交。
