# Bug: media.py export\_blob 无扩展名文件名去重时崩溃

**日期**: 2026-08-29
**版本**: v0.1.0
**优先级**: 中

## 现象

解析 PPT 时，若某个媒体文件原始文件名不含扩展名（如 WPS 常见 `IMAGELIB`），且 assets 目标目录已存在同名文件触发「去重追加后缀」分支，程序抛 `ValueError: not enough values to unpack (expected 2, got 1)`，导致该媒体导出失败甚至中断解析。

## 根因

`export_blob` 的去重逻辑使用 `safe_name.rsplit(".", 1)` 拆分扩展名：

```python
stem, suffix = safe_name.rsplit(".", 1)
```

当 `safe_name` 不含 `.` 时，`rsplit` 返回单元素列表 `["IMAGELIB"]`，解包到 `stem, suffix` 两个变量必然抛 `ValueError`。此前的 fallback 文件名 `asset_key + _MIME_EXT.get(content_type, ".bin")` 因 `.bin` 兜底不会触发，但原始文件名 `file_name` 为非空且无扩展名时（如 `IMAGELIB`）即触发。

## 修复

`d:\COMPUTER\Python\ppt-helper\src\parser\media.py` 的 `export_blob`（L101-113）改用 `Path` 拆分扩展名，兼容无扩展名场景：

```python
name_path = Path(safe_name)
stem, suffix = name_path.stem, name_path.suffix
if suffix:
    target = target_dir / f"{stem}_{asset_key}{suffix}"
else:
    target = target_dir / f"{safe_name}_{asset_key}"
```

* 有扩展名：`image_key.png` → `image_key_asset_1_2.png`（与原逻辑一致）；

* 无扩展名：`IMAGELIB` → `IMAGELIB_asset_1_2`（不再崩溃）。

## 验证

* 模块导入与语法检查通过；

* 构造无扩展名文件名 + 目标已存在的场景单测：去重分支正常产出唯一文件，不再抛异常；

* 解析流程（parser\_runTest）回归通过，确认原有有扩展名去重行为不变。

