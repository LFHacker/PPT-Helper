# 页面视觉语法蓝图合同

在制作任何页面之前，必须把原稿拆成 `page_blueprints.json`。这不是 PPT 的坐标说明书，而是“这一页如何让人看见逻辑”的设计合同。

## 强制顺序

1. 读原稿，确定每页唯一的 `page_goal` 与 `core_message`。
2. 在 `visual_grammar_catalog.json` 选择一个且仅一个主 `relation`。
3. 选择该关系允许的 `visual_form` 和 `reading_direction`，填入节点、边、比较轴、时间点或证据。
4. 运行 `python scripts/validate_page_blueprints.py references/page_blueprints.json`。
5. 只有校验通过，才能开始选择图片、颜色、字体和制作页面。

## 关键限制

- 不得用 `independent_list` 逃避真实存在的因果、时间、对比或层级关系。
- 不得把无关的并列事项伪装成箭头链、闭环或金字塔。
- 蓝图不得写参考页的 x/y 坐标、尺寸或固定模板位置；美术与布局在逻辑成立后再决定。
- 每页只有一个主视觉语法。若同时有两种核心关系，拆为两页。
- 图形必须承担关系表达。删掉箭头、包裹、轴线或连接后关系仍然完全成立时，该图形只是装饰，应重做。

JSON 结构见 `page_blueprint.schema.json`，可从 `page_blueprint.example.json` 复制开始。
