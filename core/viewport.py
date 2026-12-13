"""
Module Quản lý Cửa sổ Giả lập và Tọa độ Khung nhìn (Viewport)
Hỗ trợ ánh xạ tọa độ màn hình Windows sang tọa độ nội bộ của Android.
"""

import os
import re
import sys
import time
import random
import ctypes
from ctypes import wintypes
from typing import Optional, Tuple, List, Dict, Any
import pygetwindow as gw

import config

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

# Handle user32 riêng bật use_last_error=True để bắt chính xác mã lỗi UIPI (ERROR_ACCESS_DENIED = 5)
_user32_bg = ctypes.WinDLL("user32", use_last_error=True) if hasattr(ctypes, "WinDLL") else None
if _user32_bg is not None:
    _WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    _user32_bg.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _user32_bg.PostMessageW.restype = wintypes.BOOL
    _user32_bg.ScreenToClient.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    _user32_bg.ScreenToClient.restype = wintypes.BOOL
    _user32_bg.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    _user32_bg.GetClientRect.restype = wintypes.BOOL
    _user32_bg.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    _user32_bg.GetWindowRect.restype = wintypes.BOOL
    _user32_bg.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32_bg.GetClassNameW.restype = ctypes.c_int
    _user32_bg.IsWindowVisible.argtypes = [wintypes.HWND]
    _user32_bg.IsWindowVisible.restype = wintypes.BOOL
    _user32_bg.EnumChildWindows.argtypes = [wintypes.HWND, _WNDENUMPROC, wintypes.LPARAM]
    _user32_bg.EnumChildWindows.restype = wintypes.BOOL

WM_ACTIVATE: int = 0x0006
WA_ACTIVE: int = 1
WM_MOUSEMOVE: int = 0x0200
WM_LBUTTONDOWN: int = 0x0201
WM_LBUTTONUP: int = 0x0202
MK_LBUTTON: int = 0x0001
ERROR_ACCESS_DENIED: int = 5

EMULATOR_PROCESS_KEYWORDS = [
    "nemuplayer", "mumuplayer", "mumu", "nemu",      # MuMu Player
    "hd-player", "bluestacks",                        # BlueStacks 5
    "dnplayer", "ldplayer", "ldboxplayer",            # LDPlayer
    "nox",                                            # NoxPlayer
    "memu",                                           # MEmu
]

EMULATOR_TITLE_KEYWORDS = [
    "bluestacks",
    "ldplayer",
    "noxplayer", "nox",
    "mumu", "nemu",
    "memu",
]

# Danh sách đen loại trừ tuyệt đối các ứng dụng Windows thông thường
# Tránh trường hợp tab trình duyệt YouTube, Cốc Cốc, Discord có tên chứa từ khóa
EXCLUDED_PROCESSES = {
    "discord.exe", "chrome.exe", "msedge.exe", "browser.exe", "coccoc.exe",
    "firefox.exe", "brave.exe", "opera.exe", "spotify.exe", "telegram.exe",
    "viber.exe", "devenv.exe", "code.exe", "explorer.exe", "taskmgr.exe",
    "cmd.exe", "powershell.exe", "pwsh.exe", "windowsterminal.exe", "steam.exe",
    "coc_automaster.exe",
}


def setup_windows_environment() -> None:
    """Thiết lập môi trường UTF-8, DPI-awareness và tắt QuickEdit console."""
    if sys.platform.startswith("win"):
        try:
            kernel32.SetConsoleOutputCP(65001)
            kernel32.SetConsoleCP(65001)
        except Exception:
            pass
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    # DPI Awareness: Đọc toạ độ 1:1 chuẩn xác trên màn hình Windows
    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            user32.SetProcessDPIAware()


def get_process_name_by_hwnd(hwnd: int) -> str:
    """Lấy tên file thực thi (.exe) của tiến trình sở hữu cửa sổ."""
    try:
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return ""
        h_proc = kernel32.OpenProcess(0x1000, False, pid.value)
        if not h_proc:
            return ""
        buf = ctypes.create_unicode_buffer(512)
        size = wintypes.DWORD(512)
        exe_name = ""
        if kernel32.QueryFullProcessImageNameW(h_proc, 0, buf, ctypes.byref(size)):
            exe_name = os.path.basename(buf.value).lower()
        kernel32.CloseHandle(h_proc)
        return exe_name
    except Exception:
        return ""


def get_window_title_by_hwnd(hwnd: int) -> str:
    """Lấy tiêu đề cửa sổ hiện tại theo HWND."""
    try:
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        return (buf.value or "").strip()
    except Exception:
        return ""


def find_all_emulator_windows(include_minimized: bool = True) -> List[Dict[str, Any]]:
    """
    Tìm toàn bộ các cửa sổ trình giả lập Android đang mở trên Windows.
    Trả về danh sách dict gồm: hwnd, title, proc_name, is_minimized, is_foreground, area, window.
    Ưu tiên cửa sổ đang hiển thị, đang focus (foreground) và diện tích lớn nhất.
    """
    candidates: List[Dict[str, Any]] = []
    fore_hwnd = user32.GetForegroundWindow()
    try:
        for w in gw.getAllWindows():
            hwnd = w._hWnd
            is_min = bool(user32.IsIconic(hwnd))
            if is_min and not include_minimized:
                continue

            rect = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            left = rect.left
            top = rect.top
            width = rect.right - rect.left
            height = rect.bottom - rect.top

            if not is_min:
                if left < -10000 or top < -10000:
                    continue
                if (width < 250 or height < 350) and (height < 250 or width < 350):
                    continue

            title = (w.title or "").strip()
            if not title:
                continue
            title_lower = title.lower()

            # Loại bỏ chính các cửa sổ của app Auto (kể cả khi mở 2 instance cùng lúc)
            if any(k in title_lower for k in ["coc auto master", "coc automaster", "auto master", "automaster"]):
                continue

            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == os.getpid():
                continue

            proc_name = get_process_name_by_hwnd(hwnd)
            if proc_name in EXCLUDED_PROCESSES:
                continue

            # Chặn triệt để các ứng dụng web/chat electron (Discord, Chrome, Cốc Cốc, Edge...)
            if any(b in proc_name for b in ["chrome", "discord", "browser", "edge", "firefox", "electron"]):
                continue

            title_matched = any(k in title_lower for k in EMULATOR_TITLE_KEYWORDS)
            proc_matched = any(k in proc_name for k in EMULATOR_PROCESS_KEYWORDS)

            if proc_matched or title_matched:
                area = max(0, width * height) if not is_min else 0
                is_foreground = 1 if (hwnd == fore_hwnd and not is_min) else 0
                candidates.append({
                    "hwnd": int(hwnd),
                    "title": title,
                    "proc_name": proc_name,
                    "is_minimized": is_min,
                    "is_foreground": is_foreground,
                    "area": area,
                    "window": w,
                })
    except Exception:
        pass

    candidates.sort(key=lambda c: (0 if c["is_minimized"] else 1, c["is_foreground"], c["area"]), reverse=True)
    return candidates


def get_viewport_by_hwnd(hwnd: int, fallback_title: str = "") -> Optional[Tuple[int, int, int, int]]:
    """
    Lấy vùng viewport game theo đúng HWND đã chọn.
    Trả về None nếu cửa sổ không còn tồn tại hoặc đang bị thu nhỏ (minimize).
    """
    if not hwnd:
        return None
    try:
        if not user32.IsWindow(hwnd) or user32.IsIconic(hwnd):
            return None
        title = get_window_title_by_hwnd(hwnd) or fallback_title
        return get_game_viewport(hwnd, title)
    except Exception:
        return None


def _extract_instance_index(title: str) -> int:
    """Trích xuất chỉ số instance (0, 1, 2...) từ tiêu đề cửa sổ giả lập kiểu LDPlayer-1, MuMu (2)..."""
    m = re.search(r"[-_(#\s](\d+)\)?\s*$", title.strip())
    if m:
        return max(0, int(m.group(1)))
    return 0


def match_window_to_adb_serial(
    win_info: Dict[str, Any],
    adb_devices: List[Dict[str, str]],
) -> Optional[str]:
    """
    Ghép cặp thông minh giữa cửa sổ giả lập đang chọn và danh sách thiết bị ADB đang online.
    """
    if not win_info or not adb_devices:
        return None

    title = str(win_info.get("title", "")).strip()
    title_lower = title.lower()
    proc_name = str(win_info.get("proc_name", "")).lower()
    available_serials = {d["serial"] for d in adb_devices}

    # 1. BlueStacks 5: Khớp trực tiếp display_name trong bluestacks.conf với tiêu đề cửa sổ
    if any(k in proc_name or k in title_lower for k in ["bluestacks", "hd-player", "app player"]):
        bs_devs = [d for d in adb_devices if "bluestacks" in d.get("name", "").lower()]
        for d in bs_devs:
            disp = d.get("display_name", "").strip().lower()
            if disp and disp == title_lower:
                return d["serial"]
        for d in bs_devs:
            disp = d.get("display_name", "").strip().lower()
            if disp and (disp in title_lower or title_lower in disp):
                return d["serial"]
        if len(bs_devs) == 1:
            return bs_devs[0]["serial"]

    # 2. LDPlayer: LDPlayer (idx 0) -> emulator-5554 / 5555, LDPlayer-1 (idx 1) -> emulator-5556 / 5557...
    if any(k in proc_name or k in title_lower for k in ["ldplayer", "dnplayer", "ldbox"]):
        idx = _extract_instance_index(title)
        for cand_serial in (f"emulator-{5554 + idx * 2}", f"127.0.0.1:{5555 + idx * 2}"):
            if cand_serial in available_serials:
                return cand_serial
        ld_devs = [d for d in adb_devices if "ld" in d.get("name", "").lower() or "emulator-" in d["serial"]]
        if len(ld_devs) == 1:
            return ld_devs[0]["serial"]

    # 3. MuMu Player 12 / 6
    if any(k in proc_name or k in title_lower for k in ["mumu", "nemu"]):
        # Tránh nhầm số "12" trong "MuMu Player 12" là index
        cleaned_title = re.sub(r"mumu\s*(?:player|nx)?\s*12", "mumu", title_lower)
        idx = _extract_instance_index(cleaned_title)
        for cand_serial in (f"127.0.0.1:{16384 + idx * 32}", "127.0.0.1:7555"):
            if cand_serial in available_serials:
                return cand_serial
        mm_devs = [d for d in adb_devices if "mumu" in d.get("name", "").lower()]
        if len(mm_devs) == 1:
            return mm_devs[0]["serial"]

    # 4. Nếu chỉ có đúng 1 thiết bị ADB đang kết nối thì chọn luôn
    if len(adb_devices) == 1:
        return adb_devices[0]["serial"]

    return None


def get_window_rect(hwnd: int) -> Tuple[int, int, int, int]:
    """Lấy tọa độ thực (Physical Screen Pixels) của cửa sổ: left, top, width, height."""
    rect = wintypes.RECT()
    try:
        hr = ctypes.windll.dwmapi.DwmGetWindowAttribute(
            hwnd, 9, ctypes.byref(rect), ctypes.sizeof(rect)
        )
        if hr == 0 and (rect.right - rect.left) > 100 and (rect.bottom - rect.top) > 100:
            return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top
    except Exception:
        pass

    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top


def get_game_viewport(hwnd: int, win_title: str) -> Tuple[int, int, int, int]:
    """
    Tính tọa độ vùng hiển thị game thực tế sau khi trừ thanh tiêu đề và thanh công cụ.
    """
    proc_name = get_process_name_by_hwnd(hwnd)
    title_lower = win_title.lower()

    # Xử lý riêng cho RenderWindow của LDPlayer
    if ("ldplayer" in title_lower) or ("dnplayer" in proc_name):
        try:
            render_hwnd = user32.FindWindowExW(hwnd, None, "RenderWindow", None)
            if render_hwnd:
                rect = wintypes.RECT()
                user32.GetWindowRect(render_hwnd, ctypes.byref(rect))
                rw = rect.right - rect.left
                rh = rect.bottom - rect.top
                if rw > 200 and rh > 350:
                    return rect.left, rect.top, rw, rh
        except Exception:
            pass

    left, top, w, h = get_window_rect(hwnd)
    title_bar_px, sidebar_left_px, sidebar_right_px = 0, 0, 0
    for keyword, (tb, sl, sr) in config.EMULATOR_VIEWPORT_OFFSETS.items():
        if (keyword in title_lower) or (keyword in proc_name):
            title_bar_px = tb
            sidebar_left_px = sl
            sidebar_right_px = sr
            break

    # Tự động nhận diện nếu giả lập không có thanh công cụ sidebar (đã ẩn/thu gọn, khung hình 9:16 chuẩn)
    client_h = max(1, h - title_bar_px)
    aspect = w / float(client_h)
    if aspect < 0.60:
        sidebar_left_px = 0
        sidebar_right_px = 0

    game_left = left + sidebar_left_px
    game_top = top + title_bar_px
    game_w = w - sidebar_left_px - sidebar_right_px
    game_h = h - title_bar_px

    if (sidebar_left_px > 0 or sidebar_right_px > 0 or title_bar_px > 0) and (w > 480 or h > 820):
        scale = max(w / 443.0, h / 761.0)
        tb_adj = int(title_bar_px * scale)
        sl_adj = int(sidebar_left_px * scale)
        sr_adj = int(sidebar_right_px * scale)
        game_left = left + sl_adj
        game_top = top + tb_adj
        game_w = w - sl_adj - sr_adj
        game_h = h - tb_adj

    return game_left, game_top, game_w, game_h


def screen_to_android(
    win_x: int,
    win_y: int,
    game_vp: Tuple[int, int, int, int],
    android_size: Tuple[int, int],
) -> Tuple[int, int]:
    """
    Chuyển đổi tọa độ pixel trên màn hình Windows sang tọa độ màn hình Android nội bộ.
    Tự động chuẩn hóa hướng xoay (Portrait vs Landscape) giữa Viewport và Android.
    """
    g_left, g_top, g_w, g_h = game_vp
    a_w, a_h = android_size

    # Tự động đồng bộ hướng xoay nếu game_vp là dọc (g_w < g_h)
    # nhưng android_size lại là ngang (a_w > a_h) hoặc ngược lại
    if (g_w < g_h and a_w > a_h) or (g_w > g_h and a_w < a_h):
        a_w, a_h = a_h, a_w

    rel_x = (win_x - g_left) / float(g_w)
    rel_y = (win_y - g_top) / float(g_h)

    # Giới hạn trong khoảng [0, 1]
    rel_x = max(0.0, min(1.0, rel_x))
    rel_y = max(0.0, min(1.0, rel_y))

    android_x = int(rel_x * a_w)
    android_y = int(rel_y * a_h)
    return android_x, android_y


def _get_window_class_name(hwnd: int) -> str:
    """Lấy tên class Win32 của một HWND."""
    if _user32_bg is None:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(256)
        length = _user32_bg.GetClassNameW(hwnd, buf, 256)
        return (buf.value or "").strip() if length > 0 else ""
    except OSError:
        return ""


def _make_lparam(x: int, y: int) -> int:
    """Đóng gói tọa độ client (x, y) thành LPARAM chuẩn Win32 (16-bit signed)."""
    return ((int(y) & 0xFFFF) << 16) | (int(x) & 0xFFFF)


def find_render_child_hwnd(
    parent_hwnd: int,
    expected_vp: Optional[Tuple[int, int, int, int]] = None,
) -> int:
    """
    Tìm cửa sổ con (Child Render HWND) nhận input chuột của giả lập
    (LDPlayer RenderWindow, BlueStacks PluginAndroid, MuMu nemuwin/subwin/Qt...).
    Trả về parent_hwnd nếu không tìm thấy child phù hợp.
    """
    if _user32_bg is None or not parent_hwnd:
        return parent_hwnd

    pref_classes = [c.lower() for c in getattr(config, "FISHING_RENDER_CHILD_CLASSES", ())]
    pref_titles = [t.lower() for t in getattr(config, "FISHING_RENDER_CHILD_TITLES", ())]

    candidates: List[Tuple[int, int, int]] = []  # (priority_score, area, child_hwnd)
    exp_w = expected_vp[2] if expected_vp is not None else 0
    exp_h = expected_vp[3] if expected_vp is not None else 0

    def _enum_cb(child_hwnd: int, _lparam: int) -> bool:
        try:
            if not _user32_bg.IsWindowVisible(child_hwnd):
                return True
            rect = wintypes.RECT()
            if not _user32_bg.GetWindowRect(child_hwnd, ctypes.byref(rect)):
                return True
            cw = rect.right - rect.left
            ch = rect.bottom - rect.top
            if cw < 150 or ch < 200:
                return True

            cls_lower = _get_window_class_name(child_hwnd).lower()
            title_lower = get_window_title_by_hwnd(child_hwnd).lower()
            area = cw * ch

            score = 0
            for idx, p_cls in enumerate(pref_classes):
                if p_cls == cls_lower or p_cls in cls_lower:
                    score = max(score, 200 - idx * 10)
                    break
            for idx, p_title in enumerate(pref_titles):
                if p_title == title_lower or p_title in title_lower:
                    # Ưu tiên tiêu đề render đặc thù (BlueStacks Android PluginAndroid / _ctl.Window / TheRender)
                    # cao hơn class Qt chung chung của khung ngoài
                    score = max(score, 220 - idx * 10)
                    break

            if exp_w > 0 and exp_h > 0:
                dw = abs(cw - exp_w) / float(exp_w)
                dh = abs(ch - exp_h) / float(exp_h)
                if dw <= 0.15 and dh <= 0.15:
                    score += 60
                elif dw <= 0.30 and dh <= 0.30:
                    score += 25

            candidates.append((score, area, int(child_hwnd)))
        except Exception:
            return True
        return True

    try:
        cb = _WNDENUMPROC(_enum_cb)
        _user32_bg.EnumChildWindows(parent_hwnd, cb, 0)
    except Exception:
        return parent_hwnd

    if not candidates:
        return parent_hwnd

    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return candidates[0][2]


def _resolve_bg_target(
    parent_hwnd: int,
    screen_x: int,
    screen_y: int,
    expected_vp: Optional[Tuple[int, int, int, int]] = None,
) -> Optional[Tuple[int, int, int]]:
    """
    Tìm Child Render HWND phù hợp, đổi tọa độ màn hình -> client và kiểm tra nằm trong vùng hiển thị.
    Trả về (target_hwnd, client_x, client_y) hoặc None nếu không hợp lệ.
    """
    if _user32_bg is None or not parent_hwnd:
        return None

    target_hwnd = find_render_child_hwnd(parent_hwnd, expected_vp=expected_vp)
    crect = wintypes.RECT()

    def _convert_and_validate(hwnd_try: int) -> Optional[Tuple[int, int]]:
        local_pt = wintypes.POINT(int(screen_x), int(screen_y))
        if not _user32_bg.ScreenToClient(hwnd_try, ctypes.byref(local_pt)):
            return None
        if not _user32_bg.GetClientRect(hwnd_try, ctypes.byref(crect)):
            return None
        cw = crect.right - crect.left
        ch = crect.bottom - crect.top
        if cw <= 0 or ch <= 0:
            return None
        if 0 <= local_pt.x < cw and 0 <= local_pt.y < ch:
            return int(local_pt.x), int(local_pt.y)
        return None

    coords = _convert_and_validate(target_hwnd)
    if coords is None and target_hwnd != parent_hwnd:
        target_hwnd = parent_hwnd
        coords = _convert_and_validate(parent_hwnd)
    if coords is None:
        return None
    return target_hwnd, coords[0], coords[1]


def _wake_bg_window(parent_hwnd: int, target_hwnd: int) -> None:
    """Gửi WM_ACTIVATE để đánh thức bộ nhận input của giả lập (nhất là BlueStacks 5) mà không cướp focus."""
    if _user32_bg is None:
        return
    ctypes.set_last_error(0)
    _user32_bg.PostMessageW(target_hwnd, WM_ACTIVATE, WA_ACTIVE, 0)
    if target_hwnd != parent_hwnd:
        _user32_bg.PostMessageW(parent_hwnd, WM_ACTIVATE, WA_ACTIVE, 0)


def post_background_click(
    parent_hwnd: int,
    screen_x: int,
    screen_y: int,
    hold_sec: float = 0.020,
    jitter_px: int = 0,
    expected_vp: Optional[Tuple[int, int, int, int]] = None,
) -> Tuple[bool, int]:
    """
    Gửi click chuột ngầm qua Win32 PostMessageW trực tiếp vào Child Render HWND
    mà không di chuyển con trỏ chuột người dùng (độ trễ ~1-5ms).

    Trả về:
        (True, 0) nếu gửi thành công.
        (False, error_code) nếu thất bại (error_code == 5 là lỗi UIPI thiếu quyền Admin).
    """
    if _user32_bg is None or not parent_hwnd:
        return False, -1

    click_x = int(screen_x)
    click_y = int(screen_y)
    if jitter_px > 0:
        click_x += random.randint(-jitter_px, jitter_px)
        click_y += random.randint(-jitter_px, jitter_px)

    resolved = _resolve_bg_target(parent_hwnd, click_x, click_y, expected_vp=expected_vp)
    if resolved is None:
        return False, -2

    target_hwnd, cx, cy = resolved
    lparam = _make_lparam(cx, cy)

    _wake_bg_window(parent_hwnd, target_hwnd)

    ctypes.set_last_error(0)
    _user32_bg.PostMessageW(target_hwnd, WM_MOUSEMOVE, 0, lparam)

    ctypes.set_last_error(0)
    ok_down = bool(_user32_bg.PostMessageW(target_hwnd, WM_LBUTTONDOWN, MK_LBUTTON, lparam))
    if not ok_down:
        return False, int(ctypes.get_last_error())

    if hold_sec > 0:
        time.sleep(float(hold_sec))

    ctypes.set_last_error(0)
    ok_up = bool(_user32_bg.PostMessageW(target_hwnd, WM_LBUTTONUP, 0, lparam))
    if not ok_up:
        return False, int(ctypes.get_last_error())

    return True, 0


def post_background_hold(
    parent_hwnd: int,
    screen_x: int,
    screen_y: int,
    hold_sec: float,
    stop_event: Any,
    jitter_px: int = 0,
    expected_vp: Optional[Tuple[int, int, int, int]] = None,
) -> Tuple[bool, int]:
    """
    Nhấn giữ chuột ngầm qua Win32 PostMessageW (không chiếm chuột, tự nhả ngay khi stop_event bật).
    Luôn gửi WM_LBUTTONUP trong khối finally để không bao giờ kẹt trạng thái giữ chuột.
    """
    if _user32_bg is None or not parent_hwnd:
        return False, -1

    click_x = int(screen_x)
    click_y = int(screen_y)
    if jitter_px > 0:
        click_x += random.randint(-jitter_px, jitter_px)
        click_y += random.randint(-jitter_px, jitter_px)

    resolved = _resolve_bg_target(parent_hwnd, click_x, click_y, expected_vp=expected_vp)
    if resolved is None:
        return False, -2

    target_hwnd, cx, cy = resolved
    lparam = _make_lparam(cx, cy)

    _wake_bg_window(parent_hwnd, target_hwnd)

    ctypes.set_last_error(0)
    _user32_bg.PostMessageW(target_hwnd, WM_MOUSEMOVE, 0, lparam)

    ctypes.set_last_error(0)
    ok_down = bool(_user32_bg.PostMessageW(target_hwnd, WM_LBUTTONDOWN, MK_LBUTTON, lparam))
    if not ok_down:
        return False, int(ctypes.get_last_error())

    try:
        deadline = time.time() + max(0.05, float(hold_sec))
        while time.time() < deadline:
            if stop_event is not None and stop_event.is_set():
                break
            time.sleep(0.03)
    finally:
        ctypes.set_last_error(0)
        _user32_bg.PostMessageW(target_hwnd, WM_LBUTTONUP, 0, lparam)

    return True, 0


def post_background_swipe(
    parent_hwnd: int,
    screen_x1: int,
    screen_y1: int,
    screen_x2: int,
    screen_y2: int,
    duration_ms: int = 450,
    settle_ms: Optional[int] = None,
    stop_event: Any = None,
    expected_vp: Optional[Tuple[int, int, int, int]] = None,
    arc_px: int = 0,
) -> Tuple[bool, int]:
    """
    Vuốt ngầm qua Win32 PostMessageW (không chiếm chuột).
    Với thao tác cuộn êm (duration_ms >= 300), tự giữ yên một nhịp ngắn ở điểm cuối
    để triệt tiêu quán tính fling trước khi nhả chuột.
    Tham số arc_px != 0 tạo đường cong Bezier nhẹ mô phỏng thao tác kéo tay tự nhiên.
    """
    if _user32_bg is None or not parent_hwnd:
        return False, -1

    resolved_start = _resolve_bg_target(parent_hwnd, int(screen_x1), int(screen_y1), expected_vp=expected_vp)
    if resolved_start is None:
        return False, -2
    target_hwnd, x1, y1 = resolved_start

    end_pt = wintypes.POINT(int(screen_x2), int(screen_y2))
    crect = wintypes.RECT()
    if not _user32_bg.ScreenToClient(target_hwnd, ctypes.byref(end_pt)):
        return False, -2
    if not _user32_bg.GetClientRect(target_hwnd, ctypes.byref(crect)):
        return False, -2
    cw = max(1, crect.right - crect.left)
    ch = max(1, crect.bottom - crect.top)
    x2 = max(0, min(cw - 1, int(end_pt.x)))
    y2 = max(0, min(ch - 1, int(end_pt.y)))

    step_ms = max(8, int(getattr(config, "WIN32_BG_SWIPE_STEP_MS", 16)))
    eff_duration_ms = max(step_ms, int(duration_ms))
    if settle_ms is None:
        eff_settle_ms = int(getattr(config, "WIN32_BG_SWIPE_SETTLE_MS", 50)) if eff_duration_ms >= 300 else 0
    else:
        eff_settle_ms = max(0, int(settle_ms))

    steps = max(4, int(round(eff_duration_ms / float(step_ms))))
    step_sleep = (eff_duration_ms / 1000.0) / float(steps)

    # Điểm điều khiển Bezier bậc 2 lệch vuông góc hướng kéo (mô phỏng đường kéo tay người)
    ctrl_x = 0.5 * (x1 + x2)
    ctrl_y = 0.5 * (y1 + y2)
    if arc_px != 0:
        dx = float(x2 - x1)
        dy = float(y2 - y1)
        dist = max(1.0, (dx * dx + dy * dy) ** 0.5)
        ctrl_x += (-dy / dist) * float(arc_px)
        ctrl_y += (dx / dist) * float(arc_px)

    _wake_bg_window(parent_hwnd, target_hwnd)

    lp_start = _make_lparam(x1, y1)
    ctypes.set_last_error(0)
    _user32_bg.PostMessageW(target_hwnd, WM_MOUSEMOVE, 0, lp_start)

    ctypes.set_last_error(0)
    ok_down = bool(_user32_bg.PostMessageW(target_hwnd, WM_LBUTTONDOWN, MK_LBUTTON, lp_start))
    if not ok_down:
        return False, int(ctypes.get_last_error())

    last_x, last_y = x1, y1
    try:
        for i in range(1, steps + 1):
            if stop_event is not None and stop_event.is_set():
                break
            t = i / float(steps)
            if arc_px != 0:
                # Ease-out nhẹ giống ngón tay người giảm tốc khi sắp đặt mảnh
                u = 1.0 - (1.0 - t) * (1.0 - t)
                inv = 1.0 - u
                raw_x = inv * inv * x1 + 2.0 * inv * u * ctrl_x + u * u * x2
                raw_y = inv * inv * y1 + 2.0 * inv * u * ctrl_y + u * u * y2
            else:
                raw_x = x1 + (x2 - x1) * t
                raw_y = y1 + (y2 - y1) * t
            cur_x = max(0, min(cw - 1, int(round(raw_x))))
            cur_y = max(0, min(ch - 1, int(round(raw_y))))
            last_x, last_y = cur_x, cur_y
            _user32_bg.PostMessageW(target_hwnd, WM_MOUSEMOVE, MK_LBUTTON, _make_lparam(cur_x, cur_y))
            time.sleep(step_sleep)
        if eff_settle_ms > 0 and (stop_event is None or not stop_event.is_set()):
            time.sleep(eff_settle_ms / 1000.0)
    finally:
        ctypes.set_last_error(0)
        _user32_bg.PostMessageW(target_hwnd, WM_LBUTTONUP, 0, _make_lparam(last_x, last_y))

    return True, 0
