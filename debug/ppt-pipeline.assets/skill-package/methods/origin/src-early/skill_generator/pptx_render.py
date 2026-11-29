# -*- coding: utf-8 -*-
"""
pptx_render.py —— 将源 PPT 每页导出为 PNG 图片（多模态参考素材）

功能：
    借助本机安装的 WPS（Kwpp.Application，优先）或 Microsoft PowerPoint
    （PowerPoint.Application，备选）的 COM 接口，将源 PPT 的每一页渲染
    导出为 PNG 图片，供 AI 在制作新 PPT 时直接“看图”参考版式、配色、
    留白与素材布局。

关键设计：
    1. 弹窗自动关闭：WPS 打开某些含嵌入字体的 PPT 时会弹出
       “只读嵌入字体未加载”等模态提示框，阻塞 Presentations.Open。
       本模块启动一个后台守护线程（_DialogDismisser），在导出期间持续
       扫描 WPS 窗口并自动点击“确定/OK”类按钮，确保 Open/Export 不被弹窗
       阻塞挂起。弹窗按钮可能是标准 Win32 按钮（用 BM_CLICK 点击），也可能
       是 WPS 自定义绘制按钮 KLiteButton（Win32 枚举不到，需用 UI Automation
       的 InvokePattern 点击），故采用双策略互补。
    2. 实例复用：优先复用用户已运行的 WPS 实例（GetActiveObject），
       结束时不退出；未运行时新建并自动退出。

定位：
    模式一（Skill 生成）的「多模态自适应」与「内容隔离」改造：生成的
    页面截图存放于 Skill 的 references/pages/ 目录，供具备图像能力的
    模型查看复刻；不支持图像的模型跳过图片并被告知。

说明：
    本模块仅封装“单文件导出为逐页 PNG”这一原子能力，不承载流程逻辑；
    流程调用见同模块 generator.py。
"""

from __future__ import annotations

import ctypes
import threading
import time
from ctypes import wintypes
from pathlib import Path
from typing import List, Optional, Tuple


# WPS 演示 ProgID（优先尝试）
WPS_PROGID = "Kwpp.Application"
# Microsoft PowerPoint ProgID（备选）
PPT_PROGID = "PowerPoint.Application"
# 每英寸像素数（96 DPI，与解析引擎保持一致）
DPI = 96
# 每英寸点数（PPT 内置长度单位）
POINTS_PER_INCH = 72
# 导出 PNG 的默认宽度上限（px），源页面更宽时等比缩小
DEFAULT_MAX_WIDTH = 1280
# 弹窗自动关闭线程的扫描间隔（秒）
_DIALOG_SCAN_INTERVAL = 0.3
# 弹窗自动关闭线程每若干轮刷新一次 WPS 进程 PID 集合（应对按需新建的 wpp 进程）
_DIALOG_PID_REFRESH_EVERY = 5
# 每若干轮执行一次 UI Automation 扫描（WPS 自定义弹窗按钮无法用 Win32 枚举，
# 需走 UIA；UIA 树遍历开销较大，故降低频率）
_DIALOG_UIA_SCAN_EVERY = 5
# 需要被自动点击的按钮文案（常见于 WPS 提示/警告模态框）
_DISMISS_BUTTON_TEXTS = ("确定", "OK", "是", "关闭")

# Win32 常量：BM_CLICK 向按钮发送“点击”消息
_BM_CLICK = 0x00F5


def _get_user32() -> "ctypes.WinDLL":
    """
    获取已正确声明参数类型的 user32 DLL（含 W 系列宽字符函数）。

    说明：
        ctypes 默认把 str 当作 ANSI 字节串传给函数，而 FindWindowExW /
        GetWindowTextW 等 W 后缀函数需要宽字符串（wchar_t*）。这里一次性
        设置 argtypes/restype，确保中文控件文本匹配正确。

    参数：
        无。

    返回值：
        ctypes.WinDLL: user32 DLL 句柄（首次调用时完成 argtypes 声明）。
    """
    user32 = ctypes.windll.user32
    # 回调函数类型：EnumWindows / EnumChildWindows 使用
    _EnumWindowsProc = ctypes.WINFUNCTYPE(
        wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    _EnumChildProc = ctypes.WINFUNCTYPE(
        wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    # 窗口枚举类函数
    user32.EnumWindows.argtypes = [_EnumWindowsProc, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    user32.EnumChildWindows.argtypes = [
        wintypes.HWND, _EnumChildProc, wintypes.LPARAM]
    user32.EnumChildWindows.restype = wintypes.BOOL
    # 窗口属性读取类函数
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.GetWindowThreadProcessId.argtypes = [
        wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [
        wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    # 控件消息发送函数
    user32.SendMessageW.argtypes = [
        wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.SendMessageW.restype = wintypes.LPARAM
    return user32


class _DialogDismisser(threading.Thread):
    """
    后台守护线程：在导出期间自动关闭 WPS 的模态提示框（如“只读嵌入字体未加载”）。

    说明：
        WPS 打开含嵌入字体的 PPT 时会弹出模态框阻塞 COM 调用（Open/Export
        挂起）。该线程在导出全程每 _DIALOG_SCAN_INTERVAL 秒扫描一次目标进程
        的顶层窗口，若找到含“确定/OK”按钮的对话框则通过 Win32 BM_CLICK 自动
        点击，保证导出不被弹窗卡死。

    参数：
        target_pids (set[int]): 目标 WPS 进程 PID 集合（含 wpp/wps）。
        stop_event (threading.Event): 置位后线程停止扫描（导出结束）。
    """

    def __init__(self, target_pids: set, stop_event: threading.Event) -> None:
        # 守护线程：主流程退出时不阻塞程序结束
        super().__init__(daemon=True)
        self._target_pids = target_pids
        self._stop_event = stop_event

    def run(self) -> None:
        """线程主循环：持续扫描并关闭目标进程的“确定”类弹窗，直至收到停止信号。

        说明：
            每轮先执行一次轻量 Win32 扫描（处理标准对话框按钮），再按
            _DIALOG_UIA_SCAN_EVERY 的节奏执行一次 UI Automation 扫描（处理
            WPS 自定义绘制按钮，如 KLiteButton），双策略互补确保字体弹窗被
            自动关闭。
        """
        # 扫描计数：每若干轮刷新一次 WPS PID 集合（WPS 可能按需拉起新进程）
        refresh_counter = 0
        # UIA 扫描计数：每若干轮执行一次 UIA 树遍历
        uia_counter = 0
        # 持续扫描，直到导出操作结束（stop_event 置位）
        while not self._stop_event.is_set():
            try:
                self._dismiss_dialogs_once()
            except Exception:
                # 扫描失败不影响导出主流程，忽略并继续
                pass
            # UIA 扫描开销较大，按固定节奏执行
            uia_counter += 1
            if uia_counter >= _DIALOG_UIA_SCAN_EVERY:
                uia_counter = 0
                try:
                    self._dismiss_dialogs_once_uia()
                except Exception:
                    pass
            time.sleep(_DIALOG_SCAN_INTERVAL)
            # 周期性刷新目标 PID：WPS 多进程架构下，打开文档时可能新建 wpp 进程
            refresh_counter += 1
            if refresh_counter >= _DIALOG_PID_REFRESH_EVERY:
                self._target_pids.update(_get_wps_pids())
                refresh_counter = 0

    def _dismiss_dialogs_once(self) -> None:
        """
        执行一次全量扫描：枚举目标进程的顶层窗口，递归查找子按钮并点击匹配项。

        说明：
            通过 EnumChildWindows 递归枚举对话框内的所有子控件，用
            GetWindowTextW 读取每个控件的实际文本（去除首尾空白后）与
            _DISMISS_BUTTON_TEXTS 比对，命中即记录按钮句柄；枚举结束后统一
            发送 BM_CLICK 消息完成点击。
        """
        user32 = _get_user32()
        # 收集需要点击的按钮句柄（先枚举后处理，避免枚举期间窗口变化）
        button_hwnds: List[int] = []

        # 子窗口枚举回调：读取按钮文本，命中“确定/OK”则记录
        def _match_child(hwnd: int, _lparam: int) -> bool:
            """回调：读取控件文本，若匹配“确定”类文案则记录按钮句柄。"""
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            if buf.value.strip() in _DISMISS_BUTTON_TEXTS:
                button_hwnds.append(int(hwnd))
            return True

        child_proc = ctypes.WINFUNCTYPE(
            wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(_match_child)

        # 顶层窗口枚举回调：仅处理目标 WPS 进程的窗口，递归找按钮
        def _on_enum(hwnd: int, _lparam: int) -> bool:
            """回调：判断 hwnd 是否属于目标 WPS 进程，是则递归找其“确定”按钮。

            说明：
                不按 IsWindowVisible 过滤：WPS 的“字体未加载”等模态框在
                Win32 层可能被标记为不可见，但仍会阻塞 COM 调用；因此只要
                属于目标 WPS 进程，就尝试关闭其“确定”类按钮。
            """
            # 获取窗口归属进程 PID，非目标进程则跳过
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if int(pid.value) not in self._target_pids:
                return True
            # 递归枚举该窗口的所有子控件，寻找“确定”类按钮
            user32.EnumChildWindows(hwnd, child_proc, 0)
            return True

        enum_proc = ctypes.WINFUNCTYPE(
            wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(_on_enum)
        # 启动顶层窗口枚举（同步回调）
        user32.EnumWindows(enum_proc, 0)
        # 对收集到的按钮逐一发送“点击”消息（独立发送，避免回调中消息嵌套）
        for hwnd in button_hwnds:
            try:
                user32.SendMessageW(hwnd, _BM_CLICK, 0, 0)
            except Exception:
                pass

    def _dismiss_dialogs_once_uia(self) -> None:
        """
        通过 UI Automation 关闭 WPS 自定义绘制的模态弹窗按钮。

        说明：
            WPS 的“只读嵌入字体未加载”等弹窗按钮为自定义绘制控件
            （KLiteButton），不是标准 Win32 子窗口，EnumChildWindows 无法
            枚举，BM_CLICK 无效。此处改用 UI Automation（pywinauto）遍历目标
            进程窗口的控件树，找到文案匹配的 Button 元素后调用 InvokePattern。
            pywinauto 未安装时静默跳过（Win32 扫描仍可处理标准对话框）。
        """
        try:
            # 延迟导入：仅当 pywinauto 可用时才执行 UIA 扫描
            from pywinauto import Desktop
        except Exception:
            return
        try:
            # UIA 桌面根（每次重建，避免元素句柄过期）
            desktop = Desktop(backend="uia")
        except Exception:
            return
        # 收集目标进程内文案匹配的按钮元素（先收集后统一点击）
        target_buttons: List[object] = []

        def _collect(elem: object) -> None:
            """递归收集目标窗口内“确定”类按钮元素。"""
            try:
                info = elem.element_info
                ctrl = info.control_type
                name = info.name or ""
            except Exception:
                return
            if ctrl == "Button" and name.strip() in _DISMISS_BUTTON_TEXTS:
                target_buttons.append(elem)
            try:
                for child in elem.children():
                    _collect(child)
            except Exception:
                pass

        try:
            # 仅遍历属于目标 WPS 进程的顶层窗口
            for win in desktop.windows():
                if win.process_id() in self._target_pids:
                    _collect(win)
        except Exception:
            return
        # 逐一调用 InvokePattern 点击（回退 click()）
        for btn in target_buttons:
            try:
                btn.invoke()
            except Exception:
                try:
                    btn.click()
                except Exception:
                    pass


def _points_to_pixels(points: float) -> int:
    """
    将 PPT 内置的“点（point）”单位换算为像素（96 DPI）。

    参数：
        points (float): 长度（点）。

    返回值：
        int: 对应像素数（四舍五入）。
    """
    return int(round(points / POINTS_PER_INCH * DPI))


def _get_application() -> Tuple[object, bool]:
    """
    连接演示文稿 COM 应用（优先 WPS，备选 PowerPoint）。

    说明：
        先尝试复用已运行的实例（GetActiveObject），避免新建进程，且结束后
        不退出用户正在使用的实例；若未运行则 Dispatch 新建，并返回
        created=True 供调用方在 finally 中退出。

    参数：
        无。

    返回值：
        Tuple[object, bool]: (COM 应用对象, 是否由本函数新建)。

    异常：
        RuntimeError: 环境未安装 pywin32，或本机未安装 WPS / Microsoft
        PowerPoint（或两者 COM 接口均不可用）时抛出，异常信息含安装指引。
    """
    try:
        import win32com.client  # 延迟导入：仅在真正需要导出时加载
    except ModuleNotFoundError as exc:
        # pywin32 未安装：给出明确的安装指引，避免用户看到晦涩的
        # "No module named 'win32com'" 而不知如何解决
        raise RuntimeError(
            "页面截图导出需要 pywin32（提供 win32com COM 接口），当前环境未安装。"
            "请执行 `pip install pywin32` 后重试；"
            "或关闭 Skill 生成时的页面截图导出（export_pages=False）。"
        ) from exc
    # 1. 复用已运行的 WPS 演示实例（用户正开着 WPS 时不另起进程）
    try:
        return win32com.client.GetActiveObject(WPS_PROGID), False
    except Exception:
        pass
    # 2. 复用已运行的 PowerPoint 实例
    try:
        return win32com.client.GetActiveObject(PPT_PROGID), False
    except Exception:
        pass
    # 3. 均未运行则新建：优先 WPS，其次 PowerPoint
    for progid in (WPS_PROGID, PPT_PROGID):
        try:
            return win32com.client.Dispatch(progid), True
        except Exception:
            continue
    raise RuntimeError("未检测到 WPS 或 Microsoft PowerPoint，无法导出页面图片；"
                       "请安装 WPS（或 PowerPoint）后重试。")


def _get_wps_pids() -> set:
    """
    获取当前 WPS 相关进程 PID 集合（供弹窗自动关闭线程匹配窗口归属）。

    说明：
        WPS 为多进程架构（wpp.exe 承载演示文档与弹窗、wps.exe 为外壳进程），
        通过进程名匹配收集全部相关 PID，避免漏掉承载弹窗的进程。

    参数：
        无。

    返回值：
        set: WPS 相关进程 PID 集合；无法枚举时返回空集合（弹窗线程退化为空转）。
    """
    pids: set = set()
    try:
        import subprocess
        # 枚举进程名（wps/wpp），收集对应 PID
        result = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True, text=True, timeout=10)
        for line in result.stdout.splitlines():
            parts = line.strip('"').split('","')
            if len(parts) >= 2 and parts[0].lower() in ("wps.exe", "wpp.exe"):
                try:
                    pids.add(int(parts[1]))
                except ValueError:
                    continue
    except Exception:
        pass
    return pids


def export_pages_to_png(pptx_path: str, out_dir: str,
                        max_width: Optional[int] = DEFAULT_MAX_WIDTH) -> List[str]:
    """
    【模块核心 API】将源 PPT 的每一页导出为 PNG 图片到 out_dir。

    说明：
        以只读方式打开源 PPT（不显示演示窗口），逐页调用 Slide.Export 导出
        PNG，文件名按页序号命名（page_001.png、page_002.png …）。
        导出尺寸取源页面尺寸（点转像素），可按 max_width 等比限制宽度。
        导出期间启动弹窗自动关闭线程，避免 WPS 的“字体未加载”等模态框
        阻塞 Open/Export。

    参数：
        pptx_path (str): 源 PPTX 文件路径。
        out_dir (str): 输出目录（页面图片写入该目录）。
        max_width (Optional[int]): 导出宽度上限（px）；None 表示用源页原始尺寸。

    返回值：
        List[str]: 生成的 PNG 文件绝对路径列表（按页序号升序）。

    异常：
        FileNotFoundError: 源 PPT 文件不存在。
        RuntimeError: 未安装 WPS/PowerPoint，或打开/导出失败。
    """
    src = Path(pptx_path)
    if not src.exists():
        raise FileNotFoundError(f"源 PPT 不存在：{src}")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    # 先连接 COM 应用（可能新建 wpp 进程），再收集其 PID 用于弹窗自动关闭
    app, created = _get_application()
    # 启动弹窗自动关闭线程：收集 WPS 进程 PID，全程扫描关闭“确定”类弹窗
    stop_event = threading.Event()
    dismisser = _DialogDismisser(_get_wps_pids(), stop_event)
    dismisser.start()

    pres = None
    try:
        # 只读方式打开源 PPT（WPS 下 WithWindow=False 可能异常，采用默认可见窗口，
        # 弹窗由后台线程自动关闭，不影响导出结果）
        pres = app.Presentations.Open(str(src.resolve()), ReadOnly=True)
        # 页面尺寸：点 -> 像素，并按 max_width 等比缩放（防止超大页面）
        width_pt = float(pres.PageSetup.SlideWidth)
        height_pt = float(pres.PageSetup.SlideHeight)
        scale = 1.0
        if max_width:
            scale = min(1.0, max_width / max(1, _points_to_pixels(width_pt)))
        width = int(_points_to_pixels(width_pt) * scale)
        height = int(_points_to_pixels(height_pt) * scale)

        # 逐页导出 PNG（Slide.Export(文件名, 过滤器, 宽, 高)）
        results: List[str] = []
        for i in range(1, int(pres.Slides.Count) + 1):
            png_path = out / f"page_{i:03d}.png"
            pres.Slides(i).Export(str(png_path.resolve()), "PNG", width, height)
            if png_path.exists():
                results.append(str(png_path))
        return results
    except Exception as exc:
        raise RuntimeError(f"导出源 PPT 页面图片失败（{src.name}）：{exc}") from exc
    finally:
        # 停止弹窗自动关闭线程
        stop_event.set()
        # 关闭演示文稿
        if pres is not None:
            try:
                pres.Close()
            except Exception:
                pass
        # 仅退出由本函数新建的应用实例；复用用户正在运行的实例时不退出
        if created:
            try:
                app.Quit()
            except Exception:
                pass
