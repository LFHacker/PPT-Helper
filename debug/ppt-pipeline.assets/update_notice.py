#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""update_notice —— 更新内容弹窗（v3.0 唯一新增功能 · 强制 · 霓虹五色 × 深底）

第 0 步自更新之后，**必须**用本脚本把「本次更新内容」弹窗给用户看。
这不是建议：弹出即写回执，`envcheck.py` 第 14 项读回执，
回执没有/版本对不上 → `flowcheck --stage env` exit 2，第 2 步进不去。

**弹出即送达，点不点按钮都放行**（用户要求）：
    · 弹窗弹出即算送达，回执立刻写——**不等用户点按钮，程序不暂停**；
    · 用户点「知道了」还是直接叉掉窗口，都放行，不影响任何后续步骤；
    · 窗口是独立进程，本脚本等它确认"已显示"就返回（AI 不会被窗口挂住）。

**为什么不是"必须装 PyQt6"**（2026-11-29 用户要求：包内要保证新机一定弹得出来）：
    PyQt6 只是**首选**通道，不是依赖。新机没装 PyQt6 / Python 不匹配时，
    自动退到同色系的 tkinter 版本，再退到系统 MessageBox，再退到浏览器。
    四条路都用不上才 exit 1（且不写回执）——绝不因为环境缺东西就"假装送达"。

     python update_notice.py                 # 弹窗（独立窗口）+ 立刻返回
     python update_notice.py --channel tk     # 强制走 tkinter 版（对比/排障用）
     python update_notice.py --status         # 只看状态（0 已送达 / 2 未送达）
     python update_notice.py --force          # 已送达过也再弹一次
     python update_notice.py --wait           # 例外：前台等用户关窗
     python update_notice.py --selftest       # 自检四条通道

退出码：
     0  公告已送达（回执已写）
     3  当前版本没有“更新内容”可显示（全新安装 / 已是最新 / 离线未探）
     1  所有显示通道都不可用（必须如实告诉用户，不许当成看过）

回执与原文（固定位置，重装、再更新都不丢）：
     %LOCALAPPDATA%\\ppt-helper\\update_ack.json          ← 回执（envcheck 读它）
     %LOCALAPPDATA%\\ppt-helper\\update_notice_<版本>.txt   ← 这次弹了什么，可复查
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import time
from pathlib import Path

try:  # 中文 Windows 默认 GBK：装降级输出层，否则 print("✓") 会 UnicodeEncodeError
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import _safeio as _so

    _so.install()
except Exception:  # noqa: BLE001
    pass

ACK_SCHEMA = "ppt-pipeline.update-ack.v1"
MARKER = "00-自更新.json"
STATE_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "ppt-helper"
ACK_FILE = STATE_DIR / "update_ack.json"

# ---------------------------------------------------------------- 配色：霓虹五色 × 深底
# 用户指定的五个高饱和荧光色，只有近黑底才立得住。
# 角色分工（五色各占一处，别串用）：
#   绿  #39FF14 → 「更新公告」标题 + 主按钮「知道了」
#   青  #00FFFF → 「本次更新内容」小标题 / 边框 / 次按钮 / 滚动条
#   红  #FF2A2A → 关闭按钮
#   黄  #FFFF00 → 「发现新版本 + 更新时间」
#   橙  #FF8533 → 「当前旧版本」
# 正文不用荧光色：整段说明用近白（带一点青），否则长段落刺眼且读不动。
NEON_GREEN = "#39FF14"
NEON_CYAN = "#00FFFF"
NEON_RED = "#FF2A2A"
NEON_YELLOW = "#FFFF00"
NEON_ORANGE = "#FF8533"
SPECTRUM_STOPS = (NEON_GREEN, NEON_CYAN, NEON_YELLOW, NEON_ORANGE, NEON_RED)
CYAN_DEEP = "#00C8C8"        # 青的暗一档（悬停 / 次要强调）
CYAN_LINE = "#11484D"        # 深底上的 1px 描边
BG_PAGE = "#05070A"          # 窗口外圈（阴影落这里）
BG_CARD = "#0B0F0D"          # 卡片底
BG_FIELD = "#080C0A"         # 正文框底
BG_SOFT = "#0E1C1A"          # 悬停 / 选区底色
TXT_STRONG = "#FFFFFF"
TXT_BODY = "#E6FBF2"         # 正文（近白带青，长段落可读）
TXT_DIM = "#7FA898"          # 次要说明

CHANNELS = ("auto", "pyqt6", "tk", "msgbox", "browser")


# ---------------------------------------------------------------- 版本 / 包根
def ver_tuple(v: str) -> tuple:
    parts = []
    for piece in str(v).strip().replace("v", "").replace("V", "").split("."):
        num = "".join(ch for ch in piece if ch.isdigit())
        parts.append(int(num) if num else 0)
    return tuple(parts + [0, 0, 0])[:3]


def find_root(start: Path | None = None) -> Path | None:
    """技能包根目录。三种布局都要认（与 envcheck._pack_root 同口径）。"""
    here = Path(start or __file__).resolve()
    chain = [here.parent, *here.parents]
    for p in chain:
        if (p / "skills" / "ppt-pipeline" / "SKILL.md").is_file():
            return p
    for p in chain:
        if (p / "ppt-pipeline" / "SKILL.md").is_file():
            return p
    for p in chain:   # 开发树：docs/skills/
        if (p / "ppt-pipeline.SKILL.md").is_file() and (p / "ppt-pipeline.assets").is_dir():
            return p
    return None


def is_dev_layout(root: Path | None) -> bool:
    return bool(root and (root / "ppt-pipeline.SKILL.md").is_file())


def pack_version(root: Path | None) -> str:
    if root is None:
        return ""
    for name in ("version.txt", "_deploy.json"):
        p = root / name
        if not p.is_file():
            continue
        try:
            text = p.read_text(encoding="utf-8-sig")
            if name.endswith(".json"):
                v = json.loads(text).get("version")
                if v:
                    return str(v)
            else:
                lines = text.strip().splitlines()
                if lines:
                    return lines[0].strip()
        except Exception:  # noqa: BLE001
            pass
    for cand in (root / "skills" / "ppt-pipeline" / "SKILL.md",
                 root / "ppt-pipeline" / "SKILL.md",
                 root / "ppt-pipeline.SKILL.md"):
        if cand.is_file():
            m = re.search(r'metadata:\s*\n\s*version:\s*"?([\d.]+)"?',
                          cand.read_text(encoding="utf-8", errors="replace"))
            if m:
                return m.group(1)
    return ""


# ---------------------------------------------------------------- 更新内容
def read_context(root: Path | None) -> dict:
    ctx = {"version": pack_version(root), "from_version": "", "notes": "",
           "status": "", "source": "", "checked_at": ""}
    if root is None:
        return ctx
    marker = root / MARKER
    if not marker.is_file():
        return ctx
    try:
        rec = json.loads(marker.read_text(encoding="utf-8-sig"))
    except Exception:  # noqa: BLE001
        return ctx
    ctx["status"] = str(rec.get("status") or "")
    ctx["source"] = str(rec.get("source") or "")
    ctx["checked_at"] = str(rec.get("checked_at") or "")
    ctx["from_version"] = str(rec.get("local_version") or "")
    ctx["notes"] = str(rec.get("notes") or "")
    if ctx["status"] == "updated":
        ctx["version"] = str(rec.get("remote_version") or ctx["version"])
    return ctx


def notes_text(ctx: dict) -> str:
    return (ctx.get("notes") or "").strip() or "（这次更新没有附带说明文本）"


# ---------------------------------------------------------------- 回执
def read_ack() -> dict:
    try:
        return json.loads(ACK_FILE.read_text(encoding="utf-8-sig"))
    except Exception:  # noqa: BLE001
        return {}


def ack_state(version: str) -> tuple[bool, dict]:
    rec = read_ack()
    if not rec or not version:
        return False, rec
    return str(rec.get("version") or "") == str(version), rec


def notes_file(ctx: dict) -> Path | None:
    notes = ctx.get("notes") or ""
    if not notes:
        return None
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    f = STATE_DIR / f"update_notice_{ctx.get('version') or 'unknown'}.txt"
    f.write_text(notes + "\n", encoding="utf-8")
    return f


def write_ack(ctx: dict, how: str, channel: str) -> dict:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    notes = ctx.get("notes") or ""
    rec = {
        "schema": ACK_SCHEMA,
        "version": ctx.get("version") or "",
        "from_version": ctx.get("from_version") or "",
        "notes_sha256": hashlib.sha256(notes.encode("utf-8")).hexdigest(),
        "notes_chars": len(notes),
        "acked_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "how": how,                      # shown=公告已送达 / confirm / close（--wait 才有）
        "channel": channel,              # pyqt6 / tkinter / ctypes / browser
        "blocking": False,
        "host": platform.node(),
    }
    ACK_FILE.write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
    notes_file(ctx)
    return rec


# ================================================================ 通道 1：PyQt6
def pyqt6_version() -> str:
    try:
        from PyQt6.QtCore import QT_VERSION_STR  # noqa: PLC0415
        return QT_VERSION_STR
    except Exception:  # noqa: BLE001
        return ""


def show_pyqt6(ctx: dict, seconds: float = 0.0, on_shown=None) -> str:
    """霓虹五色 × 深底的无边框卡片窗口。返回 'confirm' / 'close'。"""
    from PyQt6.QtCore import QPoint, Qt, QTimer
    from PyQt6.QtGui import QColor, QFont, QGuiApplication, QTextBlockFormat, QTextCursor
    from PyQt6.QtWidgets import (QApplication, QFrame, QGraphicsDropShadowEffect,
                                 QHBoxLayout, QLabel, QPushButton, QTextBrowser,
                                 QVBoxLayout, QWidget)

    app = QApplication.instance() or QApplication(sys.argv if sys.argv else ["update_notice"])
    try:
        app.setApplicationName("ppt-pipeline update")
    except Exception:  # noqa: BLE001
        pass
    state = {"how": "close"}

    win = QWidget()
    win.setWindowTitle(f"ppt-pipeline 技能包更新 · v{ctx.get('version') or '?'}")
    win.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window
                       | Qt.WindowType.WindowStaysOnTopHint)
    win.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    outer = QVBoxLayout(win)
    outer.setContentsMargins(22, 22, 22, 22)      # 留出阴影
    card = QFrame()
    card.setObjectName("card")
    outer.addWidget(card)

    shadow = QGraphicsDropShadowEffect(card)
    shadow.setBlurRadius(52)
    shadow.setOffset(0, 12)
    shadow.setColor(QColor(0, 255, 255, 70))     # 青色辉光，不是灰阴影
    card.setGraphicsEffect(shadow)

    root_lay = QVBoxLayout(card)
    root_lay.setContentsMargins(0, 0, 0, 0)
    root_lay.setSpacing(0)

    # —— 头部：更新公告（居中）／发现新版本·更新时间（居中）／当前旧版本（靠左）
    head = QFrame()
    head.setObjectName("head")
    head.setFixedHeight(138)
    hl = QHBoxLayout(head)
    hl.setContentsMargins(30, 18, 30, 20)
    hl.setSpacing(0)

    to_v = str(ctx.get("version") or "?")
    fr_v = str(ctx.get("from_version") or "—")
    ts = str(ctx.get("checked_at") or time.strftime("%Y-%m-%d %H:%M"))

    col = QVBoxLayout()
    col.setSpacing(7)
    # 标题行：「ppt-helper」在左，「更新公告」右侧留等宽占位 —— 保证四个大字仍是正中
    trow = QHBoxLayout()
    trow.setContentsMargins(0, 0, 0, 0)
    trow.setSpacing(10)
    SIDE = 96
    brand = QLabel("ppt-helper")
    brand.setObjectName("brand")
    brand.setFixedWidth(SIDE)
    brand.setContentsMargins(0, 0, 0, 3)
    brand.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom)
    title = QLabel("更新公告")
    title.setObjectName("title")
    title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
    spacer_r = QWidget()
    spacer_r.setFixedWidth(SIDE)
    trow.addWidget(brand)
    trow.addWidget(title, 1)
    trow.addWidget(spacer_r)

    meta_new = QLabel(f"发现新版本：v{to_v}　　更新时间：{ts}")
    meta_new.setObjectName("metaNew")
    meta_new.setAlignment(Qt.AlignmentFlag.AlignHCenter)

    meta_old = QLabel(f"当前旧版本：v{fr_v}")
    meta_old.setObjectName("metaOld")
    meta_old.setAlignment(Qt.AlignmentFlag.AlignLeft)

    col.addLayout(trow)
    col.addWidget(meta_new)
    col.addWidget(meta_old)

    hl.addSpacing(32)          # 与右侧关闭按钮等宽，保证居中是真居中
    hl.addLayout(col, 1)

    btn_close = QPushButton("✕")
    btn_close.setObjectName("close")
    btn_close.setFixedSize(32, 32)
    btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_close.setToolTip("关闭（Esc）")
    btn_close.clicked.connect(win.close)
    hl.addWidget(btn_close, 0, Qt.AlignmentFlag.AlignTop)
    root_lay.addWidget(head)

    # —— 五色光谱条：整套配色在一条 4px 的线上走完
    spec = QFrame()
    spec.setObjectName("spec")
    spec.setFixedHeight(4)
    root_lay.addWidget(spec)

    # —— 正文（不放说明性小标题：公告标题与版本信息已经在头部说完了）
    body = QWidget()
    body.setObjectName("body")
    bl = QVBoxLayout(body)
    bl.setContentsMargins(30, 20, 30, 6)
    bl.setSpacing(0)

    browser = QTextBrowser()
    browser.setObjectName("notes")
    # 显式写调色板：QSS 的 background 对 QTextBrowser 的 viewport 未必生效，
    # 某些 Qt/主题组合下会退回白底（用户实测见过一次"深色界面里正文框是白的"）。
    # 这里再钉一次 Base/Text，QSS 万一失效也不会白。
    from PyQt6.QtGui import QColor, QPalette  # noqa: PLC0415
    _pal = browser.palette()
    _pal.setColor(QPalette.ColorRole.Base, QColor(BG_FIELD))
    _pal.setColor(QPalette.ColorRole.Window, QColor(BG_FIELD))
    _pal.setColor(QPalette.ColorRole.Text, QColor(TXT_BODY))
    browser.setPalette(_pal)
    browser.viewport().setAutoFillBackground(True)
    browser.viewport().setPalette(_pal)
    browser.setOpenExternalLinks(False)
    browser.setPlainText(notes_text(ctx))
    # 行高：165% 行距、段距归零 —— 否则每个换行都会变成一个带段距的段落，整段被拉散
    cur = QTextCursor(browser.document())
    cur.select(QTextCursor.SelectionType.Document)
    bf = QTextBlockFormat()
    bf.setLineHeight(165, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
    bf.setTopMargin(0)
    bf.setBottomMargin(0)
    cur.mergeBlockFormat(bf)
    browser.moveCursor(QTextCursor.MoveOperation.Start)
    bl.addWidget(browser, 1)
    root_lay.addWidget(body, 1)

    # —— 页脚
    foot = QWidget()
    foot.setObjectName("foot")
    fl = QHBoxLayout(foot)
    fl.setContentsMargins(30, 10, 30, 22)
    fl.setSpacing(10)
    status = QLabel("已记录本次公告")
    status.setObjectName("status")
    fl.addWidget(status, 1)

    btn_copy = QPushButton("复制内容")
    btn_copy.setObjectName("secondary")
    btn_copy.setCursor(Qt.CursorShape.PointingHandCursor)

    def do_copy() -> None:
        try:
            app.clipboard().setText(notes_text(ctx))
            status.setText("已复制到剪贴板")
        except Exception:  # noqa: BLE001
            status.setText("复制失败（剪贴板不可用）")

    btn_copy.clicked.connect(do_copy)
    fl.addWidget(btn_copy)

    btn_ok = QPushButton("知道了")
    btn_ok.setObjectName("primary")
    btn_ok.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_ok.setDefault(True)

    def do_ok() -> None:
        state["how"] = "confirm"
        win.close()

    btn_ok.clicked.connect(do_ok)
    fl.addWidget(btn_ok)
    root_lay.addWidget(foot)

    # —— 底部注释（v3.3）：告诉用户这窗口是谁弹的、为什么弹，别让人懵逼
    foot_note = QLabel("该弹窗为 ppt-helper 技能包更新公告")
    foot_note.setObjectName("footNote")
    foot_note.setAlignment(Qt.AlignmentFlag.AlignHCenter)
    note_box = QWidget()
    nl = QVBoxLayout(note_box)
    nl.setContentsMargins(30, 0, 30, 14)
    nl.addWidget(foot_note)
    root_lay.addWidget(note_box)

    card.setStyleSheet(f"""
        QFrame#card {{
            background: {BG_CARD};
            border: 1px solid rgba(0, 255, 255, 0.28);
            border-radius: 20px;
        }}
        QFrame#head {{
            background: {BG_CARD};
            border-top-left-radius: 20px;
            border-top-right-radius: 20px;
        }}
        QFrame#spec {{
            border: none;
            background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 {NEON_GREEN}, stop:0.25 {NEON_CYAN}, stop:0.5 {NEON_YELLOW},
                        stop:0.75 {NEON_ORANGE}, stop:1 {NEON_RED});
        }}
        QLabel#title {{ color: {NEON_GREEN}; font-size: 26px; font-weight: 700; }}
        QLabel#brand {{
            color: {NEON_CYAN}; font-size: 13px; font-weight: 700;
            letter-spacing: 1px;
        }}
        QLabel#footNote {{ color: {TXT_DIM}; font-size: 11px; }}
        QLabel#metaNew {{ color: {NEON_YELLOW}; font-size: 12.5px; }}
        QLabel#metaOld {{ color: {NEON_ORANGE}; font-size: 12.5px; }}
        QPushButton#close {{
            background: transparent; color: {NEON_RED}; border: none;
            border-radius: 16px; font-size: 15px; font-weight: 700;
        }}
        QPushButton#close:hover {{ background: rgba(255,42,42,0.18); }}
        QWidget#body, QWidget#foot {{ background: transparent; }}
        QTextBrowser#notes {{
            background: {BG_FIELD}; color: {TXT_BODY};
            border: 1px solid {CYAN_LINE}; border-radius: 12px;
            padding: 14px 16px; font-size: 13.5px;
            selection-background-color: {BG_SOFT}; selection-color: {NEON_CYAN};
        }}
        QLabel#status {{ color: {TXT_DIM}; font-size: 11.5px; }}
        QPushButton#primary {{
            background: {NEON_GREEN}; color: #04140A; border: none; border-radius: 10px;
            padding: 9px 24px; font-size: 13.5px; font-weight: 700;
        }}
        QPushButton#primary:hover  {{ background: #6BFF4D; }}
        QPushButton#primary:pressed{{ background: #2BD80E; }}
        QPushButton#secondary {{
            background: transparent; color: {NEON_CYAN}; border: 1px solid {NEON_CYAN};
            border-radius: 10px; padding: 9px 18px; font-size: 13.5px; font-weight: 600;
        }}
        QPushButton#secondary:hover {{ background: rgba(0,255,255,0.12); }}
        QScrollBar:vertical {{
            background: transparent; width: 12px; margin: 6px 3px 6px 0;
            border: none;
        }}
        QScrollBar::groove:vertical {{ background: transparent; border: none; }}
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
            background: transparent;
        }}
        QScrollBar::handle:vertical {{
            background: rgba(0, 255, 255, 0.34);
            border-radius: 4px; min-height: 30px;
        }}
        QScrollBar::handle:vertical:hover {{ background: rgba(0, 255, 255, 0.70); }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
            height: 0; border: none; background: transparent;
        }}
    """)

    f = QFont("Microsoft YaHei UI", 10)
    try:
        app.setFont(f)
    except Exception:  # noqa: BLE001
        pass

    # —— 窗口尺寸 / 位置：一律夹在可用屏幕内（曾经整窗跑到屏幕外，等于没弹）
    scr = QGuiApplication.primaryScreen()
    avail = scr.availableGeometry() if scr else None
    w = 880
    # 高度跟着公告长度走：短公告不要给一个空荡荡的大框（v3.3）
    _nt = notes_text(ctx)
    _est = _nt.count("\n") + 1 + len(_nt) // 34      # 行数估算（含折行）
    h = 470 if _est <= 7 else (570 if _est <= 15 else 700)
    x = y = 0
    if avail is not None:
        w = min(w, max(640, avail.width() - 120))
        h = min(h, max(440, avail.height() - 140))
        x = avail.x() + (avail.width() - w) // 2
        y = avail.y() + max(20, (avail.height() - h) // 3)
    win.setGeometry(x, y, w, h)

    # —— 无边框拖动
    drag = {"pos": None}

    def on_press(ev) -> None:
        if ev.button() == Qt.MouseButton.LeftButton:
            drag["pos"] = ev.globalPosition().toPoint() - win.frameGeometry().topLeft()

    def on_move(ev) -> None:
        if drag["pos"] is not None and ev.buttons() & Qt.MouseButton.LeftButton:
            win.move(ev.globalPosition().toPoint() - drag["pos"])

    def on_release(_ev) -> None:
        drag["pos"] = None

    head.mousePressEvent = on_press        # type: ignore[assignment]
    head.mouseMoveEvent = on_move          # type: ignore[assignment]
    head.mouseReleaseEvent = on_release    # type: ignore[assignment]
    title.mousePressEvent = on_press       # type: ignore[assignment]
    title.mouseMoveEvent = on_move         # type: ignore[assignment]
    title.mouseReleaseEvent = on_release   # type: ignore[assignment]

    from PyQt6.QtGui import QKeySequence, QShortcut
    sc = QShortcut(QKeySequence("Escape"), win)
    sc.activated.connect(win.close)

    win.show()
    win.raise_()
    win.activateWindow()

    # 位置再钉一次：Windows 在首次 show 时可能自己摆位置，
    # 这里延后一帧把几何写死（曾出现整窗落在屏幕外 = 等于没弹）。
    def _pin() -> None:
        g = QGuiApplication.primaryScreen()
        g = g.availableGeometry() if g else None
        ww = win.width() or w
        hh = win.height() or h
        if g is not None:
            # 每次都按"当前屏幕 + 当前窗口尺寸"重算，并夹紧 —— 谁动过都跑不出去
            xx = g.x() + (g.width() - ww) // 2
            yy = g.y() + max(16, (g.height() - hh) // 3)
            xx = min(max(xx, g.x()), g.x() + max(0, g.width() - ww))
            yy = min(max(yy, g.y()), g.y() + max(0, g.height() - hh))
        else:
            xx, yy = x, y
        win.setGeometry(xx, yy, ww, hh)
        win.raise_()
        win.activateWindow()
    QTimer.singleShot(0, _pin)
    QTimer.singleShot(120, _pin)

    if on_shown:
        try:
            on_shown("pyqt6")
        except Exception:  # noqa: BLE001
            pass
    # 不再切换 WindowStaysOnTopHint：那会让 Windows 重建窗口并重置位置。
    # 公告窗口保持置顶，用户点「知道了」或关掉即消失。
    if seconds and seconds > 0:
        QTimer.singleShot(int(seconds * 1000), win.close)
    app.exec()
    return state["how"]


# ================================================================ 通道 2：tkinter（同色系）
def _hex_lerp(a: str, b: str, t: float) -> str:
    def rgb(h: str) -> tuple:
        h = h.lstrip("#")
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    ar, ag, ab = rgb(a)
    br, bg, bb = rgb(b)
    return "#%02X%02X%02X" % (round(ar + (br - ar) * t),
                              round(ag + (bg - ag) * t),
                              round(ab + (bb - ab) * t))


def _spectrum(t: float) -> str:
    """五色光谱：t∈[0,1] 沿 绿→青→黄→橙→红 插值。"""
    t = max(0.0, min(1.0, t))
    n = len(SPECTRUM_STOPS) - 1
    pos = t * n
    i = min(int(pos), n - 1)
    return _hex_lerp(SPECTRUM_STOPS[i], SPECTRUM_STOPS[i + 1], pos - i)


def _round_rect(cv, x1, y1, x2, y2, r, **kw):
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
           x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return cv.create_polygon(pts, smooth=True, **kw)


class _RoundButton:
    """Canvas 画的圆角平面按钮（tk 原生按钮太丑，不用它）。"""

    def __init__(self, parent, text, command, *, fill, fg, hover,
                 width=118, height=38, radius=11, bold=False, font_family="Microsoft YaHei UI",
                 outline=None):
        import tkinter as tk
        self.cv = tk.Canvas(parent, width=width, height=height, bg=parent.cget("bg"),
                            highlightthickness=0, bd=0, cursor="hand2")
        self._fill, self._hover = fill, hover
        self.shape = _round_rect(self.cv, 1, 1, width - 1, height - 1, radius,
                                 fill=self._fill, outline=outline or "",
                                 width=1 if outline else 0)
        self.label = self.cv.create_text(width // 2, height // 2, text=text, fill=fg,
                                         font=(font_family, 10, "bold" if bold else "normal"))
        for seq, fn in (("<Enter>", lambda _e: self.cv.itemconfig(self.shape, fill=self._hover)),
                        ("<Leave>", lambda _e: self.cv.itemconfig(self.shape, fill=self._fill)),
                        ("<Button-1>", lambda _e: command())):
            self.cv.bind(seq, fn)

    def pack(self, **kw):
        self.cv.pack(**kw)


def show_tkwin(ctx: dict, seconds: float = 0.0, on_shown=None) -> str:
    """tkinter 版：同一套霓虹五色 × 深底。用在没装 PyQt6 的新机 / 强制 --channel tk。"""
    import tkinter as tk
    from tkinter import font as tkfont

    result = {"how": "close"}
    root = tk.Tk()
    # 先藏起来建控件：tk 是"边建边画"，直接可见会在头几十毫秒里
    # 用默认白底渲染一遍（用户见过那一帧，以为配色丢了）。建好再 deiconify。
    root.withdraw()
    root.title(f"ppt-pipeline 技能包更新 · v{ctx.get('version') or '?'}")
    root.configure(bg=BG_CARD)
    root.minsize(720, 520)

    try:
        fams = set(tkfont.families())
    except Exception:  # noqa: BLE001
        fams = set()
    fam = next((f for f in ("Microsoft YaHei UI", "Microsoft YaHei", "微软雅黑",
                            "Segoe UI", "Arial") if f in fams), "Arial")

    # —— 深色头：更新公告（居中）／发现新版本·更新时间（居中）／当前旧版本（靠左）
    HEAD_H = 152
    BAR = 5
    head = tk.Canvas(root, height=HEAD_H, bg=BG_CARD, highlightthickness=0, bd=0)
    head.pack(fill="x")
    # 底部五色光谱条（tk 没有渐变，按位置插值叠线走完五个色）
    for i in range(BAR):
        head.create_line(0, HEAD_H - BAR + i, 4000, HEAD_H - BAR + i,
                         fill=_spectrum(i / max(1, BAR - 1)))
    close_id = head.create_text(0, 0, text="✕", anchor="center",
                                font=(fam, 13, "bold"), fill=NEON_RED)

    # —— 正文（不放说明性小标题）
    body = tk.Frame(root, bg=BG_CARD)
    body.pack(fill="both", expand=True, padx=30, pady=(18, 6))

    cardwrap = tk.Frame(body, bg=BG_FIELD, highlightbackground=CYAN_LINE, highlightthickness=1)
    cardwrap.pack(fill="both", expand=True, pady=(9, 0))
    from tkinter import ttk
    st = ttk.Style(root)
    try:
        st.theme_use("clam")
    except Exception:  # noqa: BLE001
        pass
    # 箭头色 = 底色 → 视觉上把原生滚动条那两个三角"藏掉"，只剩一根细滑块
    st.configure("Sky.Vertical.TScrollbar", background=CYAN_LINE, troughcolor=BG_FIELD,
                 bordercolor=BG_FIELD, darkcolor=CYAN_LINE, lightcolor=CYAN_LINE,
                 arrowcolor=BG_FIELD, gripcount=0, width=10)
    st.map("Sky.Vertical.TScrollbar", background=[("active", CYAN_DEEP)])
    scroll = ttk.Scrollbar(cardwrap, orient="vertical", style="Sky.Vertical.TScrollbar")
    txt = tk.Text(cardwrap, wrap="word", font=(fam, 10), bg=BG_FIELD, fg=TXT_BODY,
                  relief="flat", bd=0, padx=16, pady=14, insertwidth=0, height=15,
                  spacing1=0, spacing2=1, spacing3=3, highlightthickness=0,
                  yscrollcommand=scroll.set, selectbackground=BG_SOFT,
                  selectforeground=NEON_CYAN)
    scroll.config(command=txt.yview)
    scroll.pack(side="right", fill="y")
    txt.pack(side="left", fill="both", expand=True)
    txt.insert("1.0", notes_text(ctx))
    txt.configure(state="disabled")

    # —— 页脚
    foot = tk.Frame(root, bg=BG_CARD)
    foot.pack(fill="x", padx=30, pady=(10, 20))
    status = tk.StringVar(value="已记录本次公告")
    tk.Label(foot, textvariable=status, bg=BG_CARD, fg=TXT_DIM,
             font=(fam, 9), anchor="w").pack(side="left")

    def do_ok() -> None:
        result["how"] = "confirm"
        root.destroy()

    def do_copy() -> None:
        try:
            root.clipboard_clear()
            root.clipboard_append(notes_text(ctx))
            status.set("已复制到剪贴板")
        except Exception:  # noqa: BLE001
            status.set("复制失败（剪贴板不可用）")

    _RoundButton(foot, "知道了", do_ok, fill=NEON_GREEN, fg="#04140A", hover="#6BFF4D",
                 width=110, height=38, radius=11, bold=True, font_family=fam).pack(side="right")
    _RoundButton(foot, "复制内容", do_copy, fill=BG_CARD, fg=NEON_CYAN, hover=BG_SOFT,
                 width=118, height=38, radius=11, font_family=fam,
                 outline=NEON_CYAN).pack(side="right", padx=(0, 10))

    # 底部注释（v3.3）：这窗口是谁弹的、为什么弹
    tk.Label(root, text="该弹窗为 ppt-helper 技能包更新公告", bg=BG_CARD, fg=TXT_DIM,
             font=(fam, 9)).pack(fill="x", pady=(0, 12))

    root.protocol("WM_DELETE_WINDOW", root.destroy)
    root.bind("<Escape>", lambda _e: root.destroy())

    root.update_idletasks()
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    w = min(max(root.winfo_reqwidth(), 820), max(640, sw - 120))
    h = min(max(root.winfo_reqheight(), 560), max(480, sh - 140))
    x, y = max(0, (sw - w) // 2), max(0, (sh - h) // 3)
    root.geometry(f"{w}x{h}+{x}+{y}")

    # 关闭按钮（画在渐变头上，位置依赖窗口宽度 → 布局完再摆）
    _to_v = str(ctx.get("version") or "?")
    _fr_v = str(ctx.get("from_version") or "—")
    _ts = str(ctx.get("checked_at") or time.strftime("%Y-%m-%d %H:%M"))

    def _layout_head(_e=None) -> None:
        cw = head.winfo_width()
        head.delete("head_txt")
        head.create_text(cw // 2, 42, text="更新公告", anchor="center",
                         font=(fam, 21, "bold"), fill=NEON_GREEN, tags="head_txt")
        # 「ppt-helper」贴在四字左侧（右对齐到标题左边缘外 12px），标题仍居中
        head.create_text(cw // 2 - 62, 46, text="ppt-helper", anchor="e",
                         font=(fam, 10, "bold"), fill=NEON_CYAN, tags="head_txt")
        head.create_text(cw // 2, 80, text=f"发现新版本：v{_to_v}　　更新时间：{_ts}",
                         anchor="center", font=(fam, 9), fill=NEON_YELLOW, tags="head_txt")
        head.create_text(30, 118, text=f"当前旧版本：v{_fr_v}", anchor="w",
                         font=(fam, 9), fill=NEON_ORANGE, tags="head_txt")
        head.coords(close_id, cw - 34, 30)
        head.tag_raise(close_id)
    head.bind("<Configure>", _layout_head)
    head.tag_bind(close_id, "<Button-1>", lambda _e2: root.destroy())
    head.tag_bind(close_id, "<Enter>", lambda _e2: head.itemconfig(close_id, fill="#FF7A7A"))
    head.tag_bind(close_id, "<Leave>", lambda _e2: head.itemconfig(close_id, fill=NEON_RED))

    # 控件都建好、几何算好，才真正显示 —— 避免"先白后黑"那一帧
    root.update_idletasks()
    root.deiconify()
    root.attributes("-topmost", True)
    root.after(1800, lambda: root.attributes("-topmost", False))
    root.lift()
    try:
        root.focus_force()
    except Exception:  # noqa: BLE001
        pass
    if on_shown:
        try:
            on_shown("tkinter")
        except Exception:  # noqa: BLE001
            pass
    if seconds and seconds > 0:
        root.after(int(seconds * 1000), root.destroy)
    root.mainloop()
    return result["how"]


# ================================================================ 通道 3：MessageBox
def show_messagebox(ctx: dict, on_shown=None) -> str:
    import ctypes

    title = f"ppt-pipeline 技能包已更新到 v{ctx.get('version') or '?'}"
    notes = notes_text(ctx)
    if len(notes) > 1500:
        rest = len(notes) - 1500
        notes = notes[:1500] + "\n\n……（余下 {} 字见：\n{}）".format(rest, STATE_DIR)
    body = ("【ppt-helper 技能包更新公告】\n\n"
            f"发现新版本：v{ctx.get('version') or '?'}    "
            f"更新时间：{ctx.get('checked_at') or ''}\n"
            f"当前旧版本：v{ctx.get('from_version') or '—'}\n\n"
            f"{notes}\n\n"
            f"（该弹窗为 ppt-helper 技能包更新公告）")
    if on_shown:
        try:
            on_shown("ctypes")
        except Exception:  # noqa: BLE001
            pass
    MB_OK, MB_ICONINFORMATION, MB_SETFOREGROUND = 0x0, 0x40, 0x10000
    ctypes.windll.user32.MessageBoxW(None, body, title,
                                     MB_OK | MB_ICONINFORMATION | MB_SETFOREGROUND)
    return "confirm"


# ================================================================ 通道 4：浏览器
def show_browser(ctx: dict, on_shown=None) -> str:
    import html
    import webbrowser

    STATE_DIR.mkdir(parents=True, exist_ok=True)
    page = STATE_DIR / f"update_notice_{ctx.get('version') or 'unknown'}.html"
    body = html.escape(notes_text(ctx))
    _to = html.escape(str(ctx.get("version") or "?"))
    _fr = html.escape(str(ctx.get("from_version") or "—"))
    _ts = html.escape(str(ctx.get("checked_at") or ""))
    page.write_text(f"""<!doctype html><meta charset='utf-8'>
<title>技能包更新 v{html.escape(str(ctx.get('version')))}</title>
<style>
  :root {{ --green:{NEON_GREEN}; --cyan:{NEON_CYAN}; --red:{NEON_RED};
           --yellow:{NEON_YELLOW}; --orange:{NEON_ORANGE};
           --card:{BG_CARD}; --field:{BG_FIELD}; --line:{CYAN_LINE};
           --body:{TXT_BODY}; --dim:{TXT_DIM}; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; min-height:100vh; background:{BG_PAGE};
          font:15px/1.85 "Microsoft YaHei UI","Microsoft YaHei",system-ui,sans-serif;
          color:var(--body); display:flex; align-items:flex-start; justify-content:center;
          padding:48px 20px; }}
  .card {{ width:100%; max-width:860px; background:var(--card); border:1px solid var(--line);
           border-radius:20px; overflow:hidden; box-shadow:0 18px 48px rgba(0,255,255,.18); }}
  .head {{ padding:26px 32px 20px; text-align:center; }}
  .head h1 {{ margin:0 0 10px; font-size:27px; letter-spacing:2px; color:var(--green); }}
  .head .hrow {{ display:flex; align-items:baseline; justify-content:center; gap:10px; }}
  .head .brand {{ font-size:13px; font-weight:700; letter-spacing:1px; color:var(--cyan); }}
  .head .hspacer {{ display:inline-block; width:96px; }}
  .foot-note {{ text-align:center; color:var(--dim); font-size:11px;
                padding:0 32px 16px; margin:0; }}
  .head .meta-new {{ margin:0; font-size:12.5px; color:var(--yellow); }}
  .head .meta-old {{ margin:8px 0 0; font-size:12.5px; color:var(--orange); text-align:left; }}
  .spec {{ height:4px; background:linear-gradient(90deg,var(--green) 0%,var(--cyan) 25%,
           var(--yellow) 50%,var(--orange) 75%,var(--red) 100%); }}
  .body {{ padding:20px 32px 8px; }}
  pre {{ white-space:pre-wrap; margin:0; padding:16px 18px; border-radius:12px;
         background:var(--field); border:1px solid var(--line); font:inherit; color:var(--body); }}
  .foot {{ display:flex; align-items:center; justify-content:space-between;
           gap:12px; padding:18px 32px 26px; color:var(--dim); font-size:12px; }}
  button {{ font:inherit; font-size:13.5px; border-radius:10px; padding:9px 20px;
            cursor:pointer; border:1px solid transparent; }}
  button.sec {{ background:transparent; color:var(--cyan); border-color:var(--cyan); font-weight:600; }}
  button.pri {{ background:var(--green); color:#04140A; font-weight:700; }}
</style>
<div class="card">
  <div class="head">
    <div class="hrow">
      <span class="brand">ppt-helper</span>
      <h1>更新公告</h1>
      <span class="hspacer"></span>
    </div>
    <p class="meta-new">发现新版本：v{_to}　　更新时间：{_ts}</p>
    <p class="meta-old">当前旧版本：v{_fr}</p>
  </div>
  <div class="spec"></div>
  <div class="body">
    <pre>{body}</pre>
  </div>
  <div class="foot">
    <span>已记录本次公告</span>
    <span><button class="sec" onclick="navigator.clipboard.writeText(document.querySelector('pre').innerText)">复制内容</button></span>
  </div>
  <p class="foot-note">该弹窗为 ppt-helper 技能包更新公告</p>
</div>""", encoding="utf-8")
    if on_shown:
        try:
            on_shown("browser")
        except Exception:  # noqa: BLE001
            pass
    webbrowser.open(page.as_uri())
    return "confirm"


# ================================================================ 通道选择 / 子进程
def _force_no_channel() -> bool:
    """测试/无头机器用：PPT_NOTICE_CHANNEL=none 时假装所有通道都不可用。"""
    return os.environ.get("PPT_NOTICE_CHANNEL", "").strip().lower() in ("none", "off")


def channel_available(ch: str) -> bool:
    if _force_no_channel():
        return False
    if ch == "pyqt6":
        return bool(pyqt6_version())
    if ch == "tk":
        try:
            import tkinter  # noqa: F401
            return True
        except Exception:  # noqa: BLE001
            return False
    if ch == "msgbox":
        if os.name != "nt":
            return False
        try:
            import ctypes
            return hasattr(ctypes, "windll")
        except Exception:  # noqa: BLE001
            return False
    if ch == "browser":
        try:
            import webbrowser  # noqa: F401
            return True
        except Exception:  # noqa: BLE001
            return False
    return False


def first_channel(prefer: str = "auto") -> str:
    """按优先级挑一个能用的通道。pyqt6 首发，缺了就往下走，绝不硬依赖。"""
    order = {"auto": ["pyqt6", "tk", "msgbox", "browser"],
             "pyqt6": ["pyqt6", "tk", "msgbox", "browser"],
             "tk": ["tk", "msgbox", "browser"],
             "msgbox": ["msgbox", "browser"],
             "browser": ["browser"]}.get(prefer, ["pyqt6", "tk", "msgbox", "browser"])
    for ch in order:
        if channel_available(ch):
            return ch
    return ""


def render(ctx: dict, channel: str, seconds: float = 0.0, on_shown=None) -> str:
    """真的把窗口挂出来。返回实际用的通道名。"""
    order = {"pyqt6": [("pyqt6", show_pyqt6)],
             "tk": [("tkinter", show_tkwin)],
             "msgbox": [("ctypes", show_messagebox)],
             "browser": [("browser", show_browser)],
             "auto": [("pyqt6", show_pyqt6), ("tkinter", show_tkwin),
                      ("ctypes", show_messagebox), ("browser", show_browser)]}[channel]
    last: Exception | None = None
    for name, fn in order:
        try:
            if name in ("browser", "ctypes"):       # 这两个没有 seconds 参数
                fn(ctx, on_shown)
            else:
                fn(ctx, seconds, on_shown)
            return name
        except Exception as exc:  # noqa: BLE001
            last = exc
            print(f"（{name} 通道不可用：{exc}）", file=sys.stderr)
    raise RuntimeError(str(last) if last else "没有可用通道")


def spawn_render_child(root_dir: Path | None, nfile: Path | None, channel: str) -> subprocess.Popen | None:
    """窗口交给独立进程：本进程确认"已显示"就走，不被窗口挂住。"""
    exe = sys.executable
    pyw = Path(exe).with_name("pythonw.exe")
    if pyw.is_file() and channel != "tk":      # tk 在 pythonw 下也没问题，只是没必要
        exe = str(pyw)
    cmd = [exe, str(Path(__file__).resolve()), "--render-child", "--channel", channel]
    if root_dir:
        cmd += ["--root", str(root_dir)]
    if nfile:
        cmd += ["--notes-file", str(nfile)]
    flags = 0
    if os.name == "nt":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    try:
        return subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, close_fds=True,
                                creationflags=flags)
    except Exception as exc:  # noqa: BLE001
        print(f"（起不了独立窗口进程：{exc}）", file=sys.stderr)
        return None


# ================================================================ 状态 / 自检
def cmd_status(ctx: dict) -> int:
    version = ctx.get("version") or ""
    ok, rec = ack_state(version)
    print(json.dumps({
        "pack_version": version,
        "ack_file": str(ACK_FILE),
        "acked": ok,
        "ack": rec or None,
        "update_status": ctx.get("status"),
        "has_notes": bool(ctx.get("notes")),
        "channels": {ch: channel_available(ch) for ch in ("pyqt6", "tk", "msgbox", "browser")},
    }, ensure_ascii=False, indent=2))
    if not version:
        return 3
    return 0 if ok else 2


def cmd_selftest(ctx: dict) -> int:
    checks = []

    def add(name: str, ok: bool, detail: str) -> None:
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    qt = pyqt6_version()
    add("pyqt6", bool(qt), f"Qt {qt}" if qt else "未安装（会自动退回 tkinter，不影响弹窗）")
    try:
        import tkinter
        add("tkinter", True, f"Tk {tkinter.TkVersion}")
    except Exception as exc:  # noqa: BLE001
        add("tkinter", False, f"不可用：{exc}")
    try:
        import ctypes
        add("ctypes", bool(os.name == "nt" and hasattr(ctypes, "windll")),
            "MessageBoxW 可用" if os.name == "nt" else "非 Windows")
    except Exception as exc:  # noqa: BLE001
        add("ctypes", False, f"不可用：{exc}")
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        probe = STATE_DIR / ".write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        add("state_dir", True, str(STATE_DIR))
    except Exception as exc:  # noqa: BLE001
        add("state_dir", False, f"不可写：{exc}")
    add("detached", hasattr(subprocess, "DETACHED_PROCESS") or os.name != "nt",
        "可以用独立进程弹窗（不阻塞主流程）")
    add("context", bool(ctx.get("notes")),
        f"更新内容 {len(ctx.get('notes') or '')} 字（{ctx.get('status') or '无记录'}）")
    pick = first_channel("auto")
    print(json.dumps({"checks": checks, "pick": pick, "can_show": bool(pick)},
                     ensure_ascii=False, indent=2))
    return 0 if pick else 1


# ================================================================ 主流程
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="更新内容弹窗：霓虹五色×深底，PyQt6 优先、tkinter 兜底，不阻塞")
    ap.add_argument("--root", help="技能包根目录（默认自动往上找）")
    ap.add_argument("--notes", help="直接给更新内容文本（覆盖包内记录）")
    ap.add_argument("--notes-file", help="从文件读更新内容（子进程用）")
    ap.add_argument("--status", action="store_true", help="只看状态，不弹窗")
    ap.add_argument("--selftest", action="store_true", help="自检四条显示通道")
    ap.add_argument("--force", action="store_true", help="已送达过也再弹一次")
    ap.add_argument("--channel", default="auto", choices=CHANNELS,
                    help="auto=PyQt6→tkinter→MessageBox→浏览器；也可强制某一条（排障用）")
    ap.add_argument("--wait", action="store_true", help="例外：前台阻塞，等用户关窗")
    ap.add_argument("--no-wait", action="store_true", help="前台渲染几秒就关，不写回执（调试）")
    ap.add_argument("--seconds", type=float, default=0.0, help="窗口自动关闭秒数（0=等用户关）")
    ap.add_argument("--render-child", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.root).resolve() if args.root else find_root()
    ctx = read_context(root)
    if args.notes:
        ctx["notes"] = args.notes
        if not ctx.get("status"):
            ctx["status"] = "manual"
    if args.notes_file and not ctx.get("notes"):
        try:
            ctx["notes"] = Path(args.notes_file).read_text(encoding="utf-8")
        except Exception as exc:  # noqa: BLE001
            print(f"（读不到 {args.notes_file}：{exc}）", file=sys.stderr)
    if not ctx.get("version"):
        ctx["version"] = pack_version(root)

    # —— 子进程：挂窗口，窗口显示出来的那一刻写回执（谁来显示谁负责记录）
    if args.render_child:
        resolved = first_channel(args.channel)
        if not resolved:
            return 1
        target = "auto" if args.channel == "auto" else resolved

        def ack_on_shown(_ch: str) -> None:
            write_ack(ctx, "shown", _ch)

        try:
            render(ctx, target, args.seconds, ack_on_shown)
        except Exception:  # noqa: BLE001
            return 1
        return 0

    if args.selftest:
        return cmd_selftest(ctx)
    if args.status:
        return cmd_status(ctx)

    # 没有“更新内容”可显示：全新安装 / 已是最新 / 离线未探 —— 放行，不冒充
    if not ctx.get("notes") and ctx.get("status") != "updated":
        print(f"本次没有需要弹窗的更新内容（status={ctx.get('status') or '无记录'}，"
              f"包版本 {ctx.get('version') or '?'}）")
        return 3

    version = ctx.get("version") or ""
    ok, rec = ack_state(version)
    if ok and not args.force:
        print(f"✓ v{version} 的更新内容已经弹给用户看过（{rec.get('acked_at')}，"
              f"通道 {rec.get('channel') or rec.get('how')}）")
        print("  （要再看一遍加 --force）")
        return 0

    # —— 例外：前台阻塞（--wait / --no-wait）
    if args.wait or args.no_wait:
        seconds = args.seconds if not args.no_wait else (args.seconds or 3.0)
        channel = first_channel(args.channel)
        if not channel:
            print("✗ 所有显示通道都不可用：更新内容没弹出来", file=sys.stderr)
            return 1

        def ack_now(_ch: str) -> None:
            if not args.no_wait:
                write_ack(ctx, "shown", _ch)

        try:
            used = render(ctx, args.channel, seconds, ack_now)
        except Exception as exc:  # noqa: BLE001
            print(f"✗ 弹不出来：{exc}", file=sys.stderr)
            return 1
        if args.no_wait:
            print(f"（--no-wait：用 {used} 渲染了 {seconds:g} 秒，未写回执）")
        else:
            print(f"✓ 已用 {used} 弹给用户；回执：{ACK_FILE}")
        return 0

    # —— 默认：公告式。独立进程挂窗口 → 窗口一出现就写回执 → 本进程立刻返回
    channel = first_channel(args.channel)
    if channel == "browser":
        try:
            show_browser(ctx, lambda ch: write_ack(ctx, "shown", ch))
            print(f"✓ 已用浏览器打开更新内容；回执：{ACK_FILE}")
            return 0
        except Exception as exc:  # noqa: BLE001
            print(f"✗ 浏览器也打不开：{exc}", file=sys.stderr)
            return 1
    if not channel:
        print("✗ 所有显示通道都不可用：更新内容没弹出来", file=sys.stderr)
        print("  必须如实告诉用户，不许当成看过", file=sys.stderr)
        return 1

    nfile = notes_file(ctx)
    # 回执可能是上一次留下的（--force 重播会命中旧回执）：只有"比现在新"的才算这次弹出来了
    before_mtime = ACK_FILE.stat().st_mtime_ns if ACK_FILE.is_file() else 0
    proc = spawn_render_child(root, nfile, args.channel)
    if proc is None:
        try:
            show_browser(ctx, lambda ch: write_ack(ctx, "shown", ch))
            print(f"✓ 窗口起不来，已改用浏览器；回执：{ACK_FILE}")
            return 0
        except Exception as exc:  # noqa: BLE001
            print(f"✗ 弹不出来：{exc}", file=sys.stderr)
            return 1

    # 等的是"这次的新回执"（=窗口真的挂出来了），不是等用户点按钮
    deadline = time.time() + 8.0

    def fresh_ack() -> dict | None:
        got, rec = ack_state(version)
        try:
            if got and ACK_FILE.stat().st_mtime_ns > before_mtime:
                return rec
        except OSError:
            return None
        return None

    while time.time() < deadline:
        rec = fresh_ack()
        if rec:
            print(f"✓ 更新内容已弹窗（通道 {rec.get('channel') or '?'}，独立进程不阻塞）")
            print(f"  回执：{ACK_FILE}")
            print("  点不点按钮都放行：用户点「知道了」还是关掉窗口都一样，后续步骤照常。")
            return 0
        if proc.poll() is not None:
            break
        time.sleep(0.15)

    if proc.poll() is not None:
        # 子进程死了：说明界面通道真的用不了 → 退浏览器，别假装送达
        try:
            show_browser(ctx, lambda ch: write_ack(ctx, "shown", ch))
            print(f"✓ 窗口进程异常，已改用浏览器；回执：{ACK_FILE}")
            return 0
        except Exception as exc:  # noqa: BLE001
            print(f"✗ 三种显示通道全部不可用：{exc}", file=sys.stderr)
            return 1

    # 进程还活着但迟迟没写回执：窗口在初始化，按"已送达"处理并如实标注
    write_ack(ctx, "shown", "gui-slow")
    print(f"✓ 窗口进程仍在初始化，按已送达记录（channel=gui-slow）；回执：{ACK_FILE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
