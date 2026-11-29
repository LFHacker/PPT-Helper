# -*- coding: utf-8 -*-
"""
safe_template.py —— dom-to-pptx 安全 HTML 模板（AI 制作网页的起始骨架）

功能：
    提供一份符合网页转 PPT 全部约束的 HTML 模板源码（1920×1080、.slide 容器、
    绝对定位、内联样式、白名单动画/切换），作为 Skill 的 references/html_template.html
    随技能交付，让 AI 以此为骨架制作网页，从源头规避转换不支持的特性。

说明：
    本模块只提供模板源码字符串，不承载流程逻辑；
    模板中不包含任何 dom-to-pptx 脚本（转换时由程序自动注入）。
"""

from __future__ import annotations

# 安全 HTML 模板源码（写入 references/html_template.html）
# 注意：模板刻意不引入 dom-to-pptx bundle，转换由程序在浏览器内注入；
# 动画/切换预览可选引 animations.css（本地 assets/ 下由程序提供，预览用）。
SAFE_HTML_TEMPLATE: str = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <title>演示文稿标题（可改）</title>
  <!--
    ============================================================
    网页版 PPT 制作规范（dom-to-pptx 转换约束）
    ------------------------------------------------------------
    1. 每个 .slide 即一页，尺寸固定 1920px x 1080px（position: relative; overflow: hidden）。
    2. 页内元素一律 position: absolute + left/top/width/height（px）精确定位，
       禁止 transform: translate/scale、禁止 rem/em/vw/vh。
    3. 页面内容样式全部写在元素的 style 内联属性里（不要把布局样式写进 <style>）。
    4. 图片只能用本地 assets/ 下的素材（相对路径）或 data: base64，禁止外网 URL。
    5. 字体只用系统通用字体（微软雅黑/宋体/黑体/Arial 等），禁止网络字体。
    6. 动画只能使用白名单 class（fade-in / fly-in 等，见 SKILL.md），禁止自定义 @keyframes。
    7. 禁止 <video>/<audio>/<iframe> 等元素，需要处用色块占位并标注【此处放置视频/音频】。
    8. 本文件不需要引入任何 dom-to-pptx 脚本，转换时程序会自动注入。
    ============================================================
  -->
  <style>
    /* 页面外壳样式（浏览器预览用，不影响 .slide 内容转换） */
    html, body { margin: 0; padding: 0; background: #2b2b2b; }
    body { font-family: "Microsoft YaHei", Arial, sans-serif; }
    .slide-stage { display: flex; flex-direction: column; align-items: center; gap: 32px; padding: 32px 0; }
    /* 可选：本地动画预览（需 assets/dom-to-pptx/animations.css 存在；纯预览用，可删） */
    @media (prefers-reduced-motion: no-preference) {
      /* 动画由白名单 class 驱动，无需自定义关键帧 */
    }
  </style>
</head>
<body>
  <div class="slide-stage">

    <!-- ════════════════ 第 1 页：封面 ════════════════ -->
    <div class="slide slide-transition-fade" style="width: 1920px; height: 1080px; position: relative; overflow: hidden; background: linear-gradient(135deg, #1a2980 0%, #26d0ce 100%);">
      <!-- 主标题（淡入动画）；注意：绝对定位的文本必须显式写 width/height，
           否则浏览器预览正常、转换后文本框会被压窄，标题折行并压住下方元素 -->
      <h1 class="fade-in animate-duration-[900]" style="position: absolute; left: 160px; top: 440px; width: 1600px; height: 120px; margin: 0; font-size: 90px; font-weight: 700; line-height: 1.1; color: #ffffff;">【主标题】</h1>
      <!-- 副标题（飞入动画，标题之后出现） -->
      <p class="fly-in to-up animate-duration-[800] animate-delay-[200] animate-trigger-after" style="position: absolute; left: 160px; top: 620px; width: 1600px; height: 60px; margin: 0; font-size: 36px; color: #e6f7ff;">【副标题/演讲人】</p>
    </div>

    <!-- ════════════════ 第 2 页：要点内容 ════════════════ -->
    <div class="slide" style="width: 1920px; height: 1080px; position: relative; overflow: hidden; background: #ffffff;">
      <h2 style="position: absolute; left: 120px; top: 100px; width: 1200px; height: 80px; margin: 0; font-size: 56px; font-weight: 700; color: #1a2980;">【章节标题】</h2>
      <ul style="position: absolute; left: 120px; top: 260px; width: 900px; margin: 0; padding-left: 40px; list-style: disc;">
        <li style="font-size: 32px; color: #333333; line-height: 1.5; margin-bottom: 28px;">【要点一】</li>
        <li style="font-size: 32px; color: #333333; line-height: 1.5; margin-bottom: 28px;">【要点二】</li>
        <li style="font-size: 32px; color: #333333; line-height: 1.5;">【要点三】</li>
      </ul>
      <!-- 本地图片（相对路径，同源加载） -->
      <img src="assets/images/example.jpg" alt="示例图" style="position: absolute; right: 120px; top: 180px; width: 720px; height: 640px; object-fit: cover; border-radius: 24px; box-shadow: 0 24px 60px rgba(26, 41, 128, 0.25);" />
    </div>

    <!-- ════════════════ 第 3 页：结束页 ════════════════ -->
    <div class="slide slide-transition-zoom" style="width: 1920px; height: 1080px; position: relative; overflow: hidden; background: linear-gradient(180deg, #f5f7ff 0%, #e6f0ff 100%);">
      <h2 class="zoom-in animate-duration-[1000]" style="position: absolute; left: 0; top: 420px; width: 1920px; height: 110px; margin: 0; text-align: center; font-size: 84px; font-weight: 700; color: #1a2980;">谢谢观看</h2>
      <p class="fade-in animate-duration-[800] animate-delay-[300] animate-trigger-after" style="position: absolute; left: 0; top: 560px; width: 1920px; height: 60px; margin: 0; text-align: center; font-size: 32px; color: #5a6a9a;">【结束语/联系方式】</p>
    </div>

  </div>
</body>
</html>
"""
