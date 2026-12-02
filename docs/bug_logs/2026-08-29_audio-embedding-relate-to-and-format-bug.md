# Bug: 音频实体嵌入失败（relate_to 断言 + format 占位符冲突）

**日期**: 2026-08-29
**版本**: v0.0.1F
**优先级**: 高

## 现象
生成的 Skill 中 `scripts/build_pptx.py` 的 `_add_audio()` 在嵌入音频时崩溃：
- 第一次报错：`AssertionError`（`pptx.opc.package.py` 的 `relate_to` 断言失败）；
- 改用包级部件机制后再次报错：`KeyError: 'DAA4B4D4-6D71-4841-9C94-3DE7FCFB9230'`。

由于现有 5 份模板均不含音频，该缺陷在骨架生成流程中未被触发，
只有单独对 `_add_audio` 做路径验证时才暴露。

## 根因
1. **关系建立方式错误**：原实现调用 `slide.part.relate_to(str(media_path), RT.AUDIO)`，
   把音频的绝对文件路径当作包内部件名处理。python-pptx 的 `relate_to` 在
   `is_external=False`（默认）时要求目标为包内 Part；传入外部文件路径必然触发
   `AssertionError`。正确做法应参照 `add_movie` 的视频路径：把音频字节流封装成
   媒体值对象，经 `package.get_or_add_media_part()` 在包内建立 `MediaPart`，
   再以 `RT.MEDIA` / `RT.AUDIO` 建立指向该部件的两类关系。
2. **format 占位符冲突**：XML 模板字符串里含 `{DAA4B4D4-6D71-4841-9C94-3DE7FCFB9230}`
   的扩展 URI 字面量，被 `str.format()` 误判为格式字段，抛 `KeyError`。

## 修复
- `src/skill_generator/scripts.py` 的 `_add_audio()`：
  - 新增 `from pptx.media import Video` 导入与 `AUDIO_MIME` 常量；
  - 改用 `Video.from_path_or_file_like()` 承载音频字节流（借用 blob/content_type/ext/sha1）；
  - 经 `slide.part.package.get_or_add_media_part()` 创建/复用媒体部件；
  - `media_r_id = slide.part.relate_to(media_part, RT.MEDIA)`（blipFill 引用）、
    `audio_r_id = slide.part.relate_to(media_part, RT.AUDIO)`（audioData 引用）；
  - XML 中把扩展 URI 花括号转义为 `{{DAA4B4D4-...}}`，并把 `p14:audioData r:embed`
    改为引用独立的 `audio_r_id`。

## 验证
1. 重新运行 `runTest/skill_generator_runTest.py`，5 份 Skill 全部生成成功、脚本可运行；
2. 直接调用生成的 `_add_audio()` 注入假音频：XML 含 `mediaAudio` 与 `audioData`，
   建立 MEDIA+AUDIO 两条关系；保存后重新打开 PPTX，音频 relationship 目标部件存在可读；
3. 确定性构建总验证：视频 6/6（扶悦佳 2 + 钟佳怡 4）全部嵌入，
   自选图形、图片、动画、切换均按蓝图重建。
