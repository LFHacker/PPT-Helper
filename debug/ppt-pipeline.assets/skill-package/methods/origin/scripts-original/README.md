# legacy/ —— 已归档的旧一代实现（保留可逆，勿直接引用）

本目录存放**被取代的第二代实现与一次性脚本**。它们不再被 `src/`、`main.py`
或 `runTest/` 中的任何活代码引用（归档前已逐一核对导入关系），保留在这里是为了：

1. **可逆**：需要旧能力时可一条命令还原，不必去翻 git 历史；
2. **可查**：旧实现记录了踩过的坑（如 `transform` 漏判、`python-docx` 目录遮蔽），
   归档而不是删除，便于对照；
3. **清爽**：仓库根目录与 `src/` 只留当前主线的活代码。

> 注意：`legacy/` 内的模块**按旧路径相互引用**（例如 `ppt_refine.refine_loop`
> 依赖 `src.pptx_builder`）。要运行它们，必须先按下面的「还原」步骤放回原位，
> 不能直接从 `legacy/` 里 import。

## 一、归档清单

### 1. 第二代「LLM 直填」路线 —— `legacy/src/direct_generator/`

| 文件 | 原用途 | 为何归档 |
| --- | --- | --- |
| `generator.py` / `fill_engine.py` | 让 LLM 直接产出内容 JSON，再回填模板占位符 | 内容质量与版式保真都弱于「网页桥接」（模式二），主线改用模式二 |
| `prompt_builder.py` | 组织直填提示词 | 同上 |
| `config.py` | 文本模型接入配置 | 活代码不再读取该配置 |
| `llm_client.py` | OpenAI 兼容客户端 + `parse_llm_json` | **解析能力已提取到 `src/llm_json.py`**（活代码用那份），此处仅留旧副本 |

### 2. 第二代「确定性生成 + WPS 预览」闭环 —— `legacy/src/pptx_builder/`

`builder.py`（python-pptx 直接成稿）、`feedback.py`（生成→预览→修正）。
被模式一（Skill 交给 AI 成稿）与模式二（网页转换）取代。

### 3. 「自省精炼」闭环 —— `legacy/src/ppt_refine/` + `legacy/src/vision_critic_critic.py`

- `refine_loop.py`：生成→预览→规则体检→修正 的迭代闭环；
- `dna_rules.py`：版式 DNA 硬约束体检（返回 Issue 清单）；
- `reviser.py`：视觉问题自动修正器；
- `vision_critic_critic.py`（原 `src/vision_critic/critic.py`）：看图批评器 +
  本地像素降级，只作为上述闭环的钩子存在。

归档原因：闭环的定位已被**交付门禁**（模式三 `aesthetic_engine.delivery_audit`
+ `rework_prompt`）取代——后者对"外部 AI 交回的成品"做验收并产出返工指令，
覆盖面更广，且不需要本机 WPS 参与迭代。

仍留在 `src/vision_critic/` 的是活代码：`client.py`（多模态客户端）与
`config.py`（视觉模型配置），供美学 Skill 与交付门禁使用。

### 4. 页面计划验收 —— `legacy/src/template_engine_quality.py`

原 `src/template_engine/quality.py`（`evaluate_page_plan`）。重构后无任何调用方
（`src/template_engine/` 现在只保留活的 `contract.py`：模板合同）。

### 5. 一次性脚本 —— `legacy/scripts/`

根目录原始形态的 33 个 `_*.py` 脚本，按用途分类：

- **图片采集与筛选**：`_fetch_real_images1-5.py`、`_fetch_images.py`、
  `_check_real_image_sizes.py`、`_verify_picks.py`、`_stage_final_images.py`、
  `_make_contact_sheets.py`；
- **图源探测**：`_probe_bing.py`、`_probe_baidu.py`、`_probe_sources2.py`、
  `_test_image_sources.py`、`_test_bing_download.py`、`_debug_bing2.py`、
  `_debug_bing_html.py`；
- **GUI 自动化**：`_wechat_*.py`、`_dialog_enter.py`、`_file_dialog_paste.py`；
- **WPS/COM 可行性验证**：`_poc_wps_ctrl.py`、`_poc_effect_compare.py`；
- **样式/语料分析演示**：`_analyze_style.py`、`_analyze_ref_ppts.py`、
  `_export_desktop_ppts.py`、`_test_visual_dna.py`、`_dsh_vision_refine.py`、
  `_convert_and_preview.py`。

其中若干脚本（`_export_desktop_ppts.py`、`_convert_and_preview.py`、
`_analyze_ref_ppts.py`、`_test_visual_dna.py`）当初是可直接复用的调试入口；
需要时可按下面的还原步骤取回，或直接改写成 `runTest/` 下的回归用例。

### 6. 归档的回归脚本 —— `legacy/runTest/`

`direct_generator_runTest.py`、`pptx_builder_runTest.py`、`ppt_refine_runTest.py`、
`vision_critic_runTest.py`、`gen_web_skill.py`（原 `runTest/.gen_web_skill.py`，
内含写死的旧机器路径）。

它们测的是上面已归档的模块，因此跟着一起归档；`runTest/run_all.py` 只发现
`runTest/*_runTest.py`，不会再执行它们。

### 7. 归档的网页转换试验 —— `legacy/_poc_web2pptx/`

dom-to-pptx 桥接路线的早期可行性验证工程，其结论已固化进
`src/web_converter/`（含内置 `vendor/dom-to-pptx` bundle）。

## 二、还原方法（可逆）

以还原「自省精炼闭环」为例（其余同理）：

```powershell
# 1) 放回原路径（git mv 保留历史）
git mv legacy/src/ppt_refine src/ppt_refine
git mv legacy/src/pptx_builder src/pptx_builder
git mv legacy/src/vision_critic_critic.py src/vision_critic/critic.py
git mv legacy/runTest/ppt_refine_runTest.py runTest/ppt_refine_runTest.py

# 2) 修回被裁剪的导出（两处，均已注明归档位置）
#    src/vision_critic/__init__.py : 加回 from .critic import build_vision_critic, local_pixel_critic
#    src/template_engine/__init__.py: 加回 quality 的 evaluate_page_plan（若还原 quality）

# 3) 验证
.\.venv\Scripts\python.exe runTest\ppt_refine_runTest.py
```

还原 `direct_generator` 时还要注意：活代码已改用 `src/llm_json.py` 的
`parse_llm_json` / `LlmError`，请**不要**把 `src/vision_critic/client.py` 的
import 改回 `..direct_generator.llm_client`——那是一处已修掉的"活代码依赖归档目录"
的隐患。

## 三、无需还原就能查到的东西

- `git log --follow` / `git show` 可查看任一归档文件的完整历史；
- 归档前的整体快照在提交 `79b0b57`（`chore: 基线快照`），
  `git diff 79b0b57 -- <path>` 可对比归档前后的差异。
