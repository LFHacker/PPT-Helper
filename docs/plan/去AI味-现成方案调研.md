# 去 AI 味 / 去鱼八股：现成方案调研报告

> 调查日期：2026-12-01
> 目的：当前任务要求「尽量用现成成熟方案，不自己写规则」，本报告核实有哪些现成方案、哪些能直接用、哪些实测不成立。
> 所有取回的原文与源码存在 `work43_去AI味\_refs\`，可复查。

---

## 一、总体结论（先说结果）

1. 现成方案分两类：**插件**（装进 DSH，管 AI 的对话回复）和 **skill**（一段写作规范，管 AI 动笔时怎么写）。两类都有成熟货。
2. 教程点名的「大肥鱼去八股」插件**没找到可核实的独立仓库**。它描述的那组开关（启用去八股 / 减少套话 / 贴近台词示例 / 给玩家留行动空间）属于角色扮演人格类插件的功能，检索到的 `dsh-cosplay` 只有角色卡与全局开关，没有去八股项。这条不能作为选型依据。
3. **最强的那个现成检测引擎，在中文 PPT / 教学文档上实测方向是反的**：AI 稿打 4~12 分（人味足），人写的教学设计打 71~76 分（浓重 AI 味）。详见第四节。所以不能"装上就完事"。
4. 可行的路线：**借现成的词表与写作规范，不用现成的结构判据**。检测器本身要按我们实测的结论收窄，不做密度和句长。

---

## 二、候选清单

| # | 名称 | 形态 | 获取方式 | 实测/核实状态 |
| --- | --- | --- | --- | --- |
| 1 | [liuzx012/dsh-speakhumantalk](https://github.com/liuzx012/dsh-speakhumantalk) | 插件 | tgz，或 `dsh plugin add` | **源码已读全**，检测引擎已跑实测 |
| 2 | [hellogit2021/avoid-ai-writing-cn](https://github.com/hellogit2021/avoid-ai-writing-cn) | 插件 | `dsh plugin --profile web add github:hellogit2021/avoid-ai-writing-cn` | README 已核实，v1.0.17 |
| 3 | [lynote-ai/dsh-humanizer](https://github.com/lynote-ai/dsh-humanizer) | 插件（bundle） | npm `dsh-humanizer` v0.3.0-rc.2 | **包已解开**，20 份 references 共 36288 字 |
| 4 | [ninehills/public-skills/deslop-zh](https://github.com/ninehills/public-skills/blob/main/deslop-zh/SKILL.md) | skill | 复制 SKILL.md | **全文已读**，359 行 |
| 5 | [CCDawn/briefbound-skills/briefbound-deslop](https://github.com/CCDawn/briefbound-skills/blob/main/skills/engineering/briefbound-deslop/SKILL.md) | skill | 复制 SKILL.md | **全文已读**，83 行 |
| 6 | [ZhejiangF/dsh-humanizer-zh](https://github.com/ZhejiangF/dsh-humanizer-zh) | skill | `dsh plugin add` | README 已核实，MIT |
| 7 | [stvlynn/dsh.fish](https://github.com/stvlynn/dsh.fish) | 插件注册表 | 浏览 | 目录站，找同类插件用 |
| 8 | [awesome-dsh-plugin](https://github.com/awesome-dsh-plugin/awesome-dsh-plugin) | 清单 | 浏览 | 5.2 MB，已 grep 出全部去味类条目 |
| 9 | jinhuoooo/dsh-prompt-polish | 插件 | npm v0.1.0 | README 已核实，治的是**用户输入框**，不治输出 |
| 10 | ZelinW1/dsh-cosplay | 插件 | npm v0.5.1 | README 已核实，**无去八股开关** |
| 11 | 「大肥鱼去八股」 | ？ | — | **未找到可核实仓库** |

`awesome-dsh-plugin` 里与去味相关的一共 6 条，已全部纳入上表。

---

## 三、四个重点方案的实际内容

### 3.1 dsh-speakhumantalk（最匹配，也最需要验证）

宣称做三件事：

| 部件 | 内容 |
| --- | --- |
| 常驻风格层 | 注册 system prompt 段（order 9500），每轮自动注入，`alwaysOn` 默认 true |
| 4 个工具 | `deslop_scan`（0–100 评分 + 命中项 + 句长 CV + 破折号密度，只测不改）、`deslop_rewrite`（确定性第一遍清洗，代码/URL 逐字保留）、`deslop_mode`（off/subtle/balanced/full/voice-match）、`deslop_voice`（从用户样本抽声音画像） |
| 4 个 skill | `deslop`（三遍法 + 14 项自检）、`deslop-chat`、`deslop-docs`、`deslop-report`（中文报告/方案/docx，12321 字） |

它的规则表 `patterns.js` 是纯数据，来源标注清楚（unslop / humanize-ai-writing / humanize-writing-skill / natural-talk）。中文部分有 5 组正则：

- `ZH_OPENERS`：说白了 / 说到底 / 归根结底 / 总的来说 / 综上所述 / 由此可见 / 一句话总结 / 值得注意的是 / 需要指出的是 / 不得不说 / 客观来讲 / 坦白说 / 严格来说（**只在句首且后接冒号逗号时才命中**）
- `ZH_SERVICE`：好问题 / 感谢提问 / 希望对你有帮助 / 作为一个AI语言模型 等客服腔
- `ZH_HEDGE`：从某种程度上 / 在某种意义上 / 不得不说 / 众所周知 / 其实 / 事实上 / 实际上
- `ZH_MACRO`：在当今…时代 / 随着…的不断发展 / 在…的今天
- `ZH_COLON_SHELL`：原因如下 / 核心是 / 本质上 / 关键在于 / 结论 / 直接说 + 冒号

另有 `REPORT_ONLY` 六条只报不改：模糊归因、机械复述、翻译腔、装饰性喻体、序数词小标题、拔高升华。

有一处值得记下来：它**没有**把「首先/其次/最后/此外」列为八股。这跟我此前对 19858 字人类语料的实测一致——这几个是中文书面语的正常路标词。成熟方案与实测结论在这个点上吻合。

### 3.2 dsh-humanizer（lynote-ai）

npm 包 88 KB，核心不是代码而是 20 份 references，共 36288 字：

```
00-工作流  01-体系目标与边界  02-人类作者感  03-复杂度模型  04-十五层语言分析
05-功能路径诊断  06-完整诊断流程  07-改写决策与候选  08-文章类方法  09-十维叙事审计
10-三重审核与原理层自检  11-执行表  12-执行提示全文  13-禁止与回退  14-检测原理与依据
15-完成判据  16-问题对照库  17-复核清单  18-实战迭代经验  19-后处理禁令  20-文笔与温度原理
```

它的 npm 描述里写明：**「不评分、不检测、不画像、不配额。写作辅助，非 AI 检测器。」**
`14-检测原理与依据.md` 开头也写着「只用来理解，不用来执行」。
所以这是**写之前读的理论体系**，不是门禁。价值在于 04、13、16、17 这几份可以直接当写作规范。

### 3.3 deslop-zh（ninehills）

359 行的纯 skill，结构是：核心原则（自然 > 风格化、减法优先、保语义、场景决定策略）→ 16 条速查清单 → 14 类中文 AI 味模式（段末总结句、升华句、对比句式、讲解腔、总结腔标签、开篇套话、互联网黑话、中英混排、第二人称、句式节奏…）→ 改写示例。

其中 3.3 把「不是…而是…」当**硬约束**（一律重写），黑话分「绝对禁用」与「谨慎使用」两档。这份最干净，可以直接改成我们包内的一份说明文档。

### 3.4 briefbound-deslop（CCDawn）

83 行，特点是带 task contract 和一条**文体豁免**：

> 公文、法律、合同、招投标与论文的固定结构（总分总、首先/其次/再次、摘要-引言-方法-结论）是文体要求，不是 AI 味，保留；条款、编号、引用与法律措辞一字不动。豁免只覆盖结构与程式，不豁免黑话。

这条对我们的党史/思政类 PPT 很关键——那类稿子的公文体结构是要求，不是 AI 味。这份方案的作者已经预判到了。

---

## 四、实测：成熟检测引擎在我们的语料上方向是反的

我把它全套 `patterns.js` + `scan.js` 原样跑在十份语料上（`_refs\speak\run\evaluate.mjs`，可重跑）：

| 语料 | 类别 | 字数 | 分数 | 判定 |
| --- | --- | --- | --- | --- |
| ai_work37 | AI 稿 | 1651 | 7 | 人味足 |
| ai_work38 | AI 稿 | 947 | 8 | 人味足 |
| ai_work40 | AI 稿 | 2649 | 12 | 人味足 |
| ai_work41 | AI 稿 | 350 | 4 | 人味足 |
| bench_A | 人类标杆 | 3762 | 4 | 人味足 |
| bench_B | 人类标杆 | 2256 | 21 | 轻微 AI 味 |
| human_minutes | 人写 | 1444 | 18 | 轻微 AI 味 |
| human_guidance | 人写 | 2096 | 39 | 明显 AI 味 |
| human_teaching1 | 人写 | 3574 | **76** | **浓重 AI 味** |
| human_teaching2 | 人写 | 3746 | **71** | **浓重 AI 味** |

分组：AI 稿均值 7.8 分，人类标杆均值 12.5 分，人写均值 51 分。
**判据的排序与事实相反**：写的人越像人，分越高。

原因从命中明细里能直接看出来：

- `human_teaching1` 命中 `zh-dunhao ×17`（顿号罗列过密）+ `struct-emdash ×2`（破折号 8.95/千字，阈值 6）
- `human_teaching2` 命中 `zh-dunhao ×14` + `struct-emdash ×2`
- 教学设计里「教学目标、重难点、学情分析」这种顿号罗列是**体裁必需**，被算成 AI 味
- 破折号 6/千字 的阈值对教学文档偏低
- 反过来，AI 稿字数少、顿号少、破折号 3.0~5.7/千字没超阈值，所以一分不扣

结论：这套引擎是为**博客 / 技术文档 / 文章**设计的连续散文检测器。它的结构类判据（句长 CV、破折号密度、顿号密度）在中文公文与教学设计上系统性误报。这与我 12-01 早先自己写的八组探针得出的结论完全一致：**密度类判据在中文 PPT / 教学语料上不可用。**

可用的部分是它的词表（`ZH_OPENERS`/`ZH_SERVICE`/`ZH_HEDGE`/`ZH_MACRO`/`ZH_COLON_SHELL`/`REPORT_ONLY`），因为这些是精确句式，不是统计量。它的结构类判据必须按场景关掉或重新标定。

---

## 五、两类战场与选型建议

这张表是我建议的落点，每条都注明依据与本机约束。

| 战场 | 要解决的问题 | 推荐方案 | 依据 | 本机约束 |
| --- | --- | --- | --- | --- |
| A. AI 对话回复的鱼八股 | 我说话时的「我认」「我记下了」「说到底」 | 装 `dsh-speakhumantalk` 到 **web profile** | 它有常驻风格层，每轮自动生效，是唯一实测能做到"不用提醒也生效"的方案 | desktop profile 禁装；web profile 可装，但只对 web 端会话生效 |
| A′. 备选 / 补齐 | 同上，要中文专项 + 自学习 | `avoid-ai-writing-cn` | 说"写的不错"能把新发现的词记进个人词表，符合用户"随时可加词"的需求 | 同上 |
| B. 写 PPT 文案时的姿态 | AI 动笔时别写对仗句、别写格言收尾、别堆黑话 | 把 `deslop-zh` + `briefbound-deslop` 并进技能包，作为 `文字规范.md` | 两份都是纯 skill，成熟、MIT、已验证内容质量 | 无，纯文档 |
| B′. 理论底稿 | 需要更深的写作方法论时 | `dsh-humanizer` 的 20 份 references | 36288 字，涵盖诊断/决策/禁止/复核 | 无，纯文档 |
| C. 机检 PPT 成品 | ── | **现有方案都不可用**，见第四节 | 实测方向相反 | ── |

对 C 的处理建议：不做密度与句长判据，只保留**精确句式**（词表 + 边界）。这一条在早先的探针里已经验过——19858 字人类语料 0 误报，13 条构造样本全命中。词表直接沿用 `patterns.js` 的 `ZH_*` 五组加 `REPORT_ONLY` 六条，不自己发明。

---

## 六、需要用户拍板的三件事

**1. 要不要装 web profile。**
本机硬约束是「不许在 desktop profile 里装任何包」。web profile 不在禁区内。装到 web profile 之后，web 端的会话会自动带上风格层；desktop 端会话不受影响。
三个选项：(a) 装 web profile；(b) 都不装，只把 skill 内容复制进 PPT 技能包；(c) 装 web profile，同时复制进包。

**2. 「大肥鱼去八股」要不要继续追。**
教程把它的开关名写得很具体，但检索不到可核实的仓库。可以继续找，也可能那只是某个角色扮演插件的旧版本功能。

**3. C 项的检测器是保留还是整个砍掉。**
如果按第四节结论，PPT 成品层只保留精确词表判据，那这个检测器的作用会很有限（AI 真实稿在词表上同样 0 命中，见早先探针）。三个选项：(a) 保留精简版只做词表；(b) 砍掉检测器，走"事前约束"路线，靠 skill 与插件；(c) 先攒语料、暂不实现。

---

## 七、附件清单（都在 `work43_去AI味\`）

| 路径 | 内容 |
| --- | --- |
| `_refs\jsdelivr-deslop.txt` | deslop-zh SKILL.md 全文 |
| `_refs\briefbound-deslop-SKILL.txt` | briefbound-deslop SKILL.md 全文 |
| `_refs\speak\patterns.js` | speakhumantalk 规则表（纯数据，222 行） |
| `_refs\speak\scan.js` | speakhumantalk 检测引擎（191 行） |
| `_refs\speak\skills\deslop-report-SKILL.md` | 报告类去味 skill，12321 字 |
| `_refs\pkgs\humanizer\package\references\` | dsh-humanizer 的 20 份理论文档 |
| `_refs\speak\run\evaluate.mjs` | 本次实测脚本，`node evaluate.mjs` 可重跑 |
| `probe_*.py` | 早先八组探针 |
| `export_texts.py` | 九份语料导出到 `_refs\texts\` |