# -*- coding: utf-8 -*-
"""
validator.py —— 网页转 PPT 转换前校验（浏览器内扫描）

功能：
    在浏览器内对目标网页执行一次「dom-to-pptx 兼容性扫描」，输出结构化
    问题报告，供转换前决策：
        - .slide 数量与页面尺寸；
        - 禁止的 HTML 标签（video/audio/iframe 等）；
        - 外网图片 / 加载失败图片 / 指向媒体文件的图片；
        - 内联样式中的禁止 CSS 特性（transform 位移缩放、非 px 单位、
          锥形渐变、混合模式、文本阴影等）；
        - 自定义 @keyframes、外链样式表/脚本/网络字体；
        - 非白名单动画 class 提醒；
        - 使用的字体族（供交付时的字体轻提示）。

说明：
    本模块只提供校验 API，不承载转换流程；
    扫描脚本在浏览器内执行，返回 JSON 报告，Python 侧只负责组装与解读。
"""

from __future__ import annotations

import json
from typing import Dict, List

from . import whitelist

# 扫描脚本模板：allowed 与 prefixes 由 Python 侧注入（JSON 数组字面量）
_SCAN_SCRIPT = r"""
(() => {
  const ALLOWED = %(allowed)s;
  const PREFIXES = %(prefixes)s;
  const FORBIDDEN_TAGS = %(forbidden_tags)s;
  const EXTERNAL_RE = new RegExp(%(external_re)s, 'i');
  const NON_ANIMATION = %(non_animation)s;
  const ANIMATION_LIKE_RE = new RegExp(%(animation_like_re)s, 'i');
  const UNIT_RE = /\b\d+(\.\d+)?(rem|em|vw|vh|vmin|vmax)\b/i;

  const report = { slideCount: 0, slides: [], pageIssues: [], fonts: [] };
  const fontSet = new Set();

  // ---------- 页面级检查 ----------
  // 1. 自定义 @keyframes（禁止）
  const keyframes = [];
  try {
    for (const sheet of document.styleSheets) {
      let rules = null;
      try { rules = sheet.cssRules; } catch (e) { continue; }
      const walk = (rs) => {
        for (const r of rs) {
          if (r.cssRules) walk(r.cssRules);
          if (r.type === CSSRule.KEYFRAMES_RULE) keyframes.push(r.name || '(匿名)');
        }
      };
      walk(rules);
    }
  } catch (e) {}
  if (keyframes.length) {
    report.pageIssues.push({ level: 'error', code: 'custom_keyframes',
      message: '发现自定义 @keyframes：' + keyframes.join('、') + '（禁止，请改用白名单动画 class）' });
  }

  // 2. 外链样式表 / 外链脚本（禁止网络资源）
  document.querySelectorAll('link[rel="stylesheet"]').forEach((l) => {
    const href = l.getAttribute('href') || '';
    if (EXTERNAL_RE.test(href)) {
      report.pageIssues.push({ level: 'error', code: 'external_stylesheet',
        message: '外链样式表：' + href.slice(0, 100) + '（禁止，请移除或用本地样式）' });
    }
  });
  document.querySelectorAll('script[src]').forEach((s) => {
    const src = s.getAttribute('src') || '';
    if (EXTERNAL_RE.test(src)) {
      report.pageIssues.push({ level: 'error', code: 'external_script',
        message: '外链脚本：' + src.slice(0, 100) + '（禁止，请移除）' });
    }
  });

  // 3. 外链 @font-face（网络字体，禁止）
  try {
    for (const sheet of document.styleSheets) {
      let rules = null;
      try { rules = sheet.cssRules; } catch (e) { continue; }
      const walk = (rs) => {
        for (const r of rs) {
          if (r.cssRules) walk(r.cssRules);
          if (r.type === CSSRule.FONT_FACE_RULE && r.cssText) {
            // 提取 url(...) 后统一用 EXTERNAL_RE（whitelist 单一数据源）判定外链，
            // 避免"白名单改了、扫描脚本还按老规则走"的脱钩问题
            const m = r.cssText.match(/url\(\s*['"]?([^'")]+)/i);
            if (m && EXTERNAL_RE.test(m[1].trim())) {
              report.pageIssues.push({ level: 'error', code: 'external_font',
                message: '网络字体 @font-face：' + m[1].slice(0, 100) + '（禁止，请改用系统字体）' });
            }
          }
        }
      };
      walk(rules);
    }
  } catch (e) {}

  // ---------- 逐页检查 ----------
  const slides = Array.from(document.querySelectorAll('.slide'));
  report.slideCount = slides.length;
  if (!slides.length) {
    report.pageIssues.push({ level: 'error', code: 'no_slide',
      message: '未找到任何 .slide 容器（网页版 PPT 必须以 .slide 为一页）' });
  }

  slides.forEach((slide, idx) => {
    const rect = slide.getBoundingClientRect();
    const info = { index: idx, width: Math.round(rect.width), height: Math.round(rect.height), issues: [] };
    const issue = (level, code, message) => info.issues.push({ level, code, message });

    // 页面尺寸（约定 1920x1080）
    if (Math.abs(rect.width - %(slide_width)s) > 1 || Math.abs(rect.height - %(slide_height)s) > 1) {
      issue('warn', 'slide_size',
        `页面尺寸 ${Math.round(rect.width)}x${Math.round(rect.height)}（约定 ${%(slide_width)s}x%(slide_height)s）`);
    }

    // 禁止的 HTML 标签（视频/音频/内嵌）
    slide.querySelectorAll(FORBIDDEN_TAGS.join(',')).forEach((el) => {
      issue('error', 'forbidden_media',
        `发现 <${el.tagName.toLowerCase()}> 元素（不允许，请改用色块占位并标注【此处放置视频/音频】）`);
    });

    // 绝对定位的文本元素必须显式写 width：
    // 漏写 width 时浏览器预览正常，转换器却会把文本框压窄 → 标题折行、压住下方元素。
    slide.querySelectorAll('*').forEach((el) => {
      const st = (el.getAttribute('style') || '').replace(/\s/g, '').toLowerCase();
      if (!st.includes('position:absolute')) return;
      if (st.includes('width:')) return;
      const hasOwnText = Array.from(el.childNodes).some(
        (n) => n.nodeType === 3 && (n.textContent || '').trim().length > 0);
      if (!hasOwnText) return;
      issue('warn', 'missing_width',
        `<${el.tagName.toLowerCase()}> 绝对定位但未写 width（转换后文本框会被压窄，文字折行并压住下方元素；请显式补 width/height）`);
    });

    // 图片检查：外网 / 加载失败 / 指向媒体文件
    slide.querySelectorAll('img').forEach((img) => {
      const src = img.getAttribute('src') || '';
      if (EXTERNAL_RE.test(src)) {
        issue('error', 'external_image', '外网图片：' + src.slice(0, 100) + '（禁止，只能使用本地 assets/ 素材或 base64）');
      }
      if (img.complete && img.naturalWidth === 0) {
        issue('error', 'broken_image', '图片加载失败：' + (src.slice(0, 80) || '(空 src)'));
      }
      if (/\.(mp4|webm|ogv|ogg|mp3|wav|m4a|aac)(\?|#|$)/i.test(src)) {
        issue('error', 'media_file', '图片路径指向媒体文件：' + src.slice(0, 80) + '（请用色块占位）');
      }
    });

    // 内联样式禁止特性 + 动画 class 白名单检查（slide 自身与其全部后代）
    const all = [slide, ...slide.querySelectorAll('*')];
    all.forEach((el) => {
      const st = el.getAttribute('style') || '';
      // 单位
      if (UNIT_RE.test(st)) {
        issue('error', 'bad_unit', '内联样式含非 px 单位（rem/em/vw/vh 等）：' + UNIT_RE.exec(st)[0] + '（请改用 px）');
      }
      // 禁止 CSS
      if (/conic-gradient/i.test(st)) issue('error', 'conic_gradient', '使用 conic-gradient（不支持，请改用 linear-gradient 或叠层色块）');
      if (/backdrop-filter/i.test(st)) issue('error', 'backdrop_filter', '使用 backdrop-filter（不支持）');
      if (/mix-blend-mode/i.test(st)) issue('error', 'blend_mode', '使用 mix-blend-mode（不支持）');
      if (/text-shadow/i.test(st)) issue('warn', 'text_shadow', '使用 text-shadow（转换时可能被丢弃）');
      if (/radial-gradient/i.test(st)) issue('warn', 'radial_gradient', '使用 radial-gradient（仅简单场景可用，建议 linear-gradient）');
      const tm = st.match(/transform\s*:\s*([^;]+)/i);
      // 说明：只放行"纯 rotate"——rotate 不在禁止列表内，无需额外排除条件；
      // 旧实现多写了一个 `!/^[\s]*rotate/` 前置排除，导致
      // `transform: rotate(...) translate(...)` 这类混写被整体放过（漏报）。
      if (tm && /translate|scale|skew|matrix/i.test(tm[1])) {
        issue('error', 'bad_transform', '使用 transform 位移/缩放/斜切（不支持，请用 left/top 与宽高定位）：' + tm[1].trim().slice(0, 60));
      }
      // 动画 class 白名单
      const cl = el.classList;
      if (cl && cl.length) {
        for (const c of cl) {
          const cls = String(c).toLowerCase();
          if (!cls) continue;
          if (ALLOWED.includes(cls)) continue;
          if (PREFIXES.some((p) => cls.startsWith(p))) continue;
          // .slide（页面容器）/ .slide-stage（自带模板的页面外壳）非动画 class，直接放行
          if (NON_ANIMATION.includes(cls)) continue;
          if (ANIMATION_LIKE_RE.test(cls)) {
            issue('warn', 'unknown_animation', '疑似非白名单动画 class：' + cls + '（请对照动画白名单核对，确认是否可被转换）');
          }
        }
      }
      // 收集字体
      const ff = getComputedStyle(el).fontFamily;
      if (ff) {
        ff.split(',').forEach((f) => {
          const t = f.replace(/['"]/g, '').trim().toLowerCase();
          if (t) fontSet.add(t);
        });
      }
    });

    report.slides.push(info);
  });

  report.fonts = Array.from(fontSet);
  return report;
})()
"""


def build_scan_script() -> str:
    """
    组装完整的浏览器扫描脚本源码（注入白名单常量）。

    说明：
        将 whitelist 中的允许 class 数组、禁止标签数组、外部 URL 正则等
        序列化为 JS 字面量，替换进 _SCAN_SCRIPT 模板；执行后返回符合约定的
        报告 JSON。**禁止在本模块另行硬编码白名单规则**：约束的唯一数据源是
        `whitelist.py`（它同时供 SKILL.md 文案与 Skill 自检脚本消费）。

    返回值：
        str: 可直接作为 page.evaluate 参数执行的 JS 表达式（IIFE）。
    """
    forbidden_tags_json = "[" + ",".join(f'"{t}"' for t in whitelist.FORBIDDEN_HTML_TAGS) + "]"
    # 外部 URL 正则统一取自 whitelist（此前本模块硬编码，与白名单脱钩）
    external_re_json = json.dumps(whitelist.EXTERNAL_URL_PATTERN)
    # 非动画结构 class（.slide / .slide-stage）与"疑似动画"关键词同样取自白名单：
    # 否则用户照本程序自带的 html_template.html 写页面，必然收到一条假告警。
    non_animation_json = json.dumps(list(whitelist.NON_ANIMATION_CLASSES))
    animation_like_json = json.dumps(whitelist.ANIMATION_LIKE_KEYWORDS)
    return _SCAN_SCRIPT % {
        "allowed": whitelist.build_allowed_class_js(),
        "prefixes": whitelist.build_prefix_js(),
        "forbidden_tags": forbidden_tags_json,
        "external_re": external_re_json,
        "non_animation": non_animation_json,
        "animation_like_re": animation_like_json,
        "slide_width": whitelist.SLIDE_WIDTH,
        "slide_height": whitelist.SLIDE_HEIGHT,
    }


def validate_web_page(page) -> Dict:
    """
    对已加载的网页执行兼容性扫描并返回问题报告。

    参数：
        page: Playwright 的 Page 对象（已加载目标网页）。

    返回值：
        dict: 扫描报告，结构如下：
            {
                "slideCount": int,
                "slides": [{index, width, height, issues: [{level, code, message}]}],
                "pageIssues": [{level, code, message}],
                "fonts": [str],
            }
    """
    # 在浏览器上下文执行 IIFE 扫描脚本，返回可序列化 JSON
    return page.evaluate(build_scan_script())


def uncommon_fonts(fonts: List[str]) -> List[str]:
    """
    从扫描到的字体族中挑出「非系统通用字体」（交付时的字体轻提示）。

    背景：
        白名单里的 COMMON_FONTS 是"对方电脑大概率也装有"的字体清单；网页若使用
        清单外的字体，转换后的 PPT 在别人机器上会回退成默认字体。此前
        COMMON_FONTS 只是声明未使用（扫描结果里的 fonts 无人消费），本函数把它
        落实为可展示的提示，供 main.py 在转换报告中提醒用户。

    参数：
        fonts (List[str]): 扫描报告中的字体族列表（可能含 CSS 回退串，
            如 `"微软雅黑", sans-serif`）。

    返回值：
        List[str]: 非通用字体列表（已去重、保持出现顺序）。
    """
    result: List[str] = []
    for raw in fonts or []:
        # CSS font-family 可能是逗号分隔的回退串：逐个候选判断，
        # 只要存在一个通用字体就认为该声明安全，否则提示整串
        candidates = [item.strip().strip("'\"").lower() for item in str(raw).split(",")]
        candidates = [item for item in candidates if item]
        if not candidates:
            continue
        if any(any(common in item for common in whitelist.COMMON_FONTS)
               for item in candidates):
            continue
        label = str(raw).strip()
        if label and label not in result:
            result.append(label)
    return result


def summarize_report(report: Dict) -> Dict:
    """
    汇总扫描报告为便于展示的统计信息。

    参数：
        report (Dict): validate_web_page 返回的原始报告。

    返回值：
        dict: 汇总结果（错误数/警告数/问题条目/字体提示/是否可转换）。
    """
    errors: list = []
    warns: list = []
    # 页面级问题
    for it in report.get("pageIssues") or []:
        (errors if it.get("level") == "error" else warns).append(it)
    # 逐页问题
    for slide in report.get("slides") or []:
        for it in slide.get("issues") or []:
            (errors if it.get("level") == "error" else warns).append(it)
    all_fonts: List[str] = report.get("fonts") or []
    return {
        "slide_count": report.get("slideCount", 0),
        "error_count": len(errors),
        "warn_count": len(warns),
        "errors": errors,
        "warns": warns,
        "fonts": all_fonts,
        # 非系统通用字体：转换后在未装该字体的电脑上会回退，需提示用户
        "uncommon_fonts": uncommon_fonts(all_fonts),
        # 无致命错误且至少有一页，才允许继续转换
        "convertible": report.get("slideCount", 0) > 0 and len(errors) == 0,
    }
