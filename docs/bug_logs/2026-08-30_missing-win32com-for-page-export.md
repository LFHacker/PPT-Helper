# Bug: 页面截图导出报 No module named 'win32com'

**日期**: 2026-08-30
**版本**: v0.1.0（网页为桥 · 程序转 PPT 新方案）
**优先级**: 中

## 现象

运行模式一（Skill 生成 / 网页版 Skill 生成）时，控制台输出：
```
页面截图导出警告: No module named 'win32com'
```

即源 PPT 每页 PNG（references/pages/）未能导出，Skill 生成被降级跳过
多模态参考素材。

## 根因

页面截图导出由 `src/skill_generator/pptx_render.py` 的
`export_pages_to_png()` 完成，其底层通过 `win32com.client` 调用本机
WPS（Kwpp.Application）或 Microsoft PowerPoint（PowerPoint.Application）
的 COM 接口逐页渲染导出。

`win32com` 属于第三方包 pywin32，当前 Python 环境未安装该包，
`import win32com.client` 抛 `ModuleNotFoundError`。generator.py 的
导出环节捕获所有异常并降级（仅记录警告），因此不会中断流程，但
页面截图这一多模态参考素材缺失，AI 无法"看图"复刻版式。

## 修复

安装 pywin32 补全 COM 依赖：

```
python -m pip install pywin32
```

安装后 `win32com.client` 可正常导入，COM 调用链恢复（本机需装有
WPS 或 PowerPoint 才能实际渲染）。

## 验证

安装后直接调用 `export_pages_to_png()` 导出示例模板：

```
导出页数: 33
page_001.png 52486 bytes
page_002.png 160940 bytes
page_003.png 26199 bytes
```

33 页全部导出成功，`page_count` 统计恢复正常；重新生成 Skill 后
`references/pages/` 目录含全部页面截图，不再出现降级警告。
