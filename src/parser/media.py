# -*- coding: utf-8 -*-
"""
media.py —— 媒体资源处理层

功能：
    1. 识别 PPT 中媒体的具体类型：视频 / 音频 / 图片 / 图标（icon，通常为 SVG）；
    2. 将图片（picture shape）与视频/音频（media shape）的媒体文件本体提取出来，
       写入输出目录的 assets/{类型子目录} 文件夹（videos / audios / images / icons）；
    3. 蓝图 global_assets 记录相对路径（而非 Base64），保证后续生成新 PPT 时
       可直接复用源 PPT 的素材文件；
    4. 兼容无输出目录场景：退回 Base64 数据 URI 内嵌，保持蓝图自包含。

说明：
    对应项目方案的 2.4 节（媒体资源提取）。Logo、图标、视频、音频等素材
    通过实体文件或 Base64 嵌入蓝图后，生成时不会被替换。
"""

from __future__ import annotations

import base64
import logging
from pathlib import Path
from typing import Dict, Optional, Tuple

from pptx.oxml.ns import qn

# 模块级日志器
LOGGER = logging.getLogger(__name__)

# 媒体类型 -> assets 下的子目录名（实体导出按类型分文件夹存放）
_KIND_DIR: Dict[str, str] = {
    "video": "videos",
    "audio": "audios",
    "image": "images",
    "icon": "icons",
}

# MIME 类型 -> 文件扩展名（图片文件名缺失时用于推断）
_MIME_EXT: Dict[str, str] = {
    "image/png": ".png", "image/jpeg": ".jpg", "image/jpg": ".jpg",
    "image/gif": ".gif", "image/bmp": ".bmp", "image/svg+xml": ".svg",
    "image/webp": ".webp", "image/tiff": ".tiff", "image/x-wdp": ".wdp",
    "image/x-emf": ".emf", "image/x-wmf": ".wmf",
    "video/mp4": ".mp4", "video/x-ms-wmv": ".wmv", "video/quicktime": ".mov",
    "audio/mpeg": ".mp3", "audio/mp4": ".m4a", "audio/wav": ".wav",
    "audio/x-wav": ".wav",
}


def detect_media_kind(content_type: Optional[str],
                      file_name: Optional[str] = None) -> str:
    """
    根据 MIME 类型与文件名判断媒体类型。

    规则：
        - SVG 视为图标（icon），PowerPoint/WPS 的“图标”功能导出为 SVG；
        - 其余按 MIME / 扩展名归入 video / audio / image。

    参数：
        content_type (Optional[str]): 媒体 MIME 类型。
        file_name (Optional[str]): 媒体文件名（可空）。

    返回值：
        str: 媒体类型标识：video / audio / image / icon。
    """
    ct = (content_type or "").lower()
    fn = (file_name or "").lower()
    if "svg" in ct or fn.endswith(".svg"):
        return "icon"
    if "video" in ct or fn.endswith((".mp4", ".mov", ".avi", ".wmv", ".mkv", ".m4v", ".webm")):
        return "video"
    if "audio" in ct or fn.endswith((".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".wma")):
        return "audio"
    if "image" in ct or fn.endswith((".png", ".jpg", ".jpeg", ".gif", ".bmp",
                                     ".webp", ".tiff", ".wdp", ".emf", ".wmf")):
        return "image"
    # 无法识别时默认按图片处理
    return "image"


def export_blob(blob: bytes, file_name: str, content_type: str, out_dir: Path,
                assets: Dict[str, str], asset_key: str) -> Optional[str]:
    """
    将媒体二进制本体写入 out_dir/assets/<类型子目录>/ 并登记相对路径。

    参数：
        blob (bytes): 媒体二进制内容。
        file_name (str): 媒体原始文件名（决定扩展名）。
        content_type (str): 媒体 MIME 类型。
        out_dir (Path): 该 PPT 的输出根目录（assets 建在其下）。
        assets (Dict[str, str]): 全局媒体资源字典（写入相对路径）。
        asset_key (str): 该媒体在 global_assets 中的键。

    返回值：
        Optional[str]: 相对 out_dir 的媒体文件路径；写入失败返回 None。
    """
    kind = detect_media_kind(content_type, file_name)
    sub_dir = _KIND_DIR.get(kind, "images")
    target_dir = out_dir / "assets" / sub_dir
    target_dir.mkdir(parents=True, exist_ok=True)
    # 文件名去重：同名文件已存在时追加资源键后缀，避免覆盖
    safe_name = file_name or (asset_key + _MIME_EXT.get(content_type, ".bin"))
    target = target_dir / safe_name
    if target.exists():
        # 用 Path 拆分扩展名：兼容无扩展名文件名（如 IMAGELIB），
        # 避免 rsplit(".", 1) 在无点时解包崩溃
        name_path = Path(safe_name)
        stem, suffix = name_path.stem, name_path.suffix
        if suffix:
            target = target_dir / f"{stem}_{asset_key}{suffix}"
        else:
            target = target_dir / f"{safe_name}_{asset_key}"
    target.write_bytes(blob)
    rel = target.relative_to(out_dir).as_posix()
    assets[asset_key] = rel
    return rel


def export_picture(picture_shape, out_dir: Path, assets: Dict[str, str],
                   asset_key: str) -> Optional[Tuple[str, str]]:
    """
    导出图片形状的图片/图标实体文件到 assets 目录。

    参数：
        picture_shape: python-pptx 的 Picture 形状对象。
        out_dir (Path): 该 PPT 的输出根目录。
        assets (Dict[str, str]): 全局媒体资源字典。
        asset_key (str): 该资源在 global_assets 中的键。

    返回值：
        Optional[Tuple[str, str]]: (媒体类型, 相对路径)；导出失败返回 None。
    """
    try:
        image = picture_shape.image
        content_type = image.content_type or "image/png"
        blob = image.blob
    except Exception:
        return None
    if not blob:
        return None
    # 优先使用原文件名（保留源素材命名），缺失时按 MIME 推断扩展名
    try:
        file_name = Path(image.filename).name
    except Exception:
        file_name = asset_key + _MIME_EXT.get(content_type, ".png")
    rel = export_blob(blob, file_name, content_type, out_dir, assets, asset_key)
    if rel is None:
        return None
    return detect_media_kind(content_type, file_name), rel


def _resolve_media_rid(el) -> Optional[str]:
    """
    从媒体形状 XML 中解析媒体部件的关系 ID（rId）。

    策略：
        1. 优先读取 a:videoFile / a:audioFile 节点的 r:link / r:embed；
        2. 回退到 p14:media 扩展节点的 r:embed（PowerPoint 2010+ / WPS 写法）。

    参数：
        el: 形状的原生 XML 元素。

    返回值：
        Optional[str]: rId；无法定位时返回 None。
    """
    rid: Optional[str] = None
    try:
        nvPr = el.find(qn("p:nvPicPr"))
        nvPr = nvPr.find(qn("p:nvPr")) if nvPr is not None else None
        if nvPr is not None:
            for tag in ("a:videoFile", "a:audioFile"):
                media_node = nvPr.find(qn(tag))
                if media_node is not None:
                    rid = media_node.get(qn("r:link")) or media_node.get(qn("r:embed"))
                    break
    except Exception:
        pass
    if not rid:
        try:
            media_ext = el.find(".//" + qn("p14:media"))
            if media_ext is not None:
                rid = media_ext.get(qn("r:embed"))
        except Exception:
            pass
    return rid


def media_shape_to_data_uri(shape) -> Optional[Tuple[str, str]]:
    """
    提取视频/音频形状（MSO_SHAPE_TYPE.MEDIA）关联的媒体文件本体，
    转为 Base64 数据 URI（无输出目录场景的自包含后备方案）。

    参数：
        shape: python-pptx 的视频/音频形状对象。

    返回值：
        Optional[Tuple[str, str]]: (文件名, Base64 数据 URI) 二元组；
            形状无内嵌媒体（外链视频）或解析失败时返回 None。
    """
    try:
        el = shape._element
        part = shape.part
    except Exception:
        return None
    rid = _resolve_media_rid(el)
    if not rid:
        return None
    try:
        media_part = part.related_part(rid)
        blob = media_part.blob
        content_type = media_part.content_type or "application/octet-stream"
        file_name = Path(media_part.partname).name or rid
    except Exception:
        # 外链视频（target-mode=external）无法取到部件，降级处理
        return None
    if not blob:
        return None
    encoded = base64.b64encode(blob).decode("ascii")
    return file_name, f"data:{content_type};base64,{encoded}"


def export_media_shape(shape, out_dir: Path, assets: Dict[str, str],
                       asset_key: str) -> Optional[Tuple[str, str]]:
    """
    导出视频/音频形状的媒体实体文件到 assets 目录。

    参数：
        shape: python-pptx 的视频/音频形状对象。
        out_dir (Path): 该 PPT 的输出根目录。
        assets (Dict[str, str]): 全局媒体资源字典。
        asset_key (str): 该资源在 global_assets 中的键。

    返回值：
        Optional[Tuple[str, str]]: (媒体类型, 相对路径)；外链媒体或解析失败返回 None。
    """
    try:
        el = shape._element
        part = shape.part
    except Exception:
        return None
    rid = _resolve_media_rid(el)
    if not rid:
        return None
    try:
        media_part = part.related_part(rid)
        blob = media_part.blob
        content_type = media_part.content_type or "application/octet-stream"
        file_name = Path(media_part.partname).name
    except Exception:
        # 外链视频无法取到部件，降级处理
        return None
    if not blob:
        return None
    rel = export_blob(blob, file_name, content_type, out_dir, assets, asset_key)
    if rel is None:
        return None
    return detect_media_kind(content_type, file_name), rel


def picture_to_data_uri(picture_shape) -> Optional[str]:
    """
    将 python-pptx 的图片形状转为 Base64 数据 URI（自包含后备方案）。

    参数：
        picture_shape: python-pptx 的 Picture 形状对象（shape.image 可访问）。

    返回值：
        Optional[str]: 形如 data:image/png;base64,... 的数据 URI；
            该形状没有图片内容时返回 None。
    """
    try:
        image = picture_shape.image
        content_type = image.content_type or "image/png"
        blob = image.blob
    except Exception:
        # 个别特殊图片（如无法读取的媒体）降级处理，不阻断解析
        return None
    encoded = base64.b64encode(blob).decode("ascii")
    return f"data:{content_type};base64,{encoded}"
