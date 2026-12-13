"""
Module Auto Câu Cá (COC Auto Fishing)
Kế thừa 100% thuật toán nhận diện màu HSV, bộ lọc nhiễu, máy trạng thái 4 bước và
cơ chế 2 pha Continuous Sweep từ auto_cauca.py gốc.
Thay thế toàn bộ click chuột Win32 bằng ADB Tap ngầm (Không chiếm chuột).
"""

import time
import logging
import threading
import ctypes
import random
from typing import Optional, Tuple, Callable, Dict

import cv2
import numpy as np
import mss

import assets
import config
from core.viewport import screen_to_android, post_background_click, ERROR_ACCESS_DENIED
from core.vision import safe_grab
from core.adb_manager import ADBManager

logger = logging.getLogger(__name__)
user32 = ctypes.windll.user32 if hasattr(ctypes, "windll") else None
_fishing_digit_templates: Optional[Dict[str, np.ndarray]] = None


def _sleep_check(seconds: float, stop_event: threading.Event) -> bool:
    """Nghỉ có thể ngắt ngay lập tức khi stop_event được bật."""
    deadline = time.time() + seconds
    while time.time() < deadline:
        if stop_event.is_set():
            return True
        time.sleep(0.015)
    return False


def _mouse_fast_tap(x: int, y: int, jitter: bool = True) -> None:
    """Bấm siêu tốc phản xạ mili-giây qua Win32 mouse_event mô phỏng tay người (±2px, 16-26ms)."""
    if not user32:
        return
    click_x = int(x)
    click_y = int(y)
    hold_time = 0.020
    if jitter:
        click_x += random.randint(-2, 2)
        click_y += random.randint(-2, 2)
        hold_time = random.uniform(0.016, 0.026)
    user32.SetCursorPos(click_x, click_y)
    user32.mouse_event(0x0002, 0, 0, 0, 0)  # MOUSEEVENTF_LEFTDOWN
    time.sleep(hold_time)
    user32.mouse_event(0x0004, 0, 0, 0, 0)  # MOUSEEVENTF_LEFTUP


def _mouse_touch_tap(
    x: int,
    y: int,
    desc: str = "",
    log_cb: Optional[Callable[[str], None]] = None,
    jitter: bool = True,
) -> None:
    """Chạm cảm ứng Win32 mô phỏng tay người giữ 55-75ms, độ lệch ±2px."""
    if not user32:
        return
    click_x = int(x)
    click_y = int(y)
    hold_time = 0.065
    if jitter:
        click_x += random.randint(-2, 2)
        click_y += random.randint(-2, 2)
        hold_time = random.uniform(0.055, 0.075)
    user32.SetCursorPos(click_x, click_y)
    user32.mouse_event(0x0002, 0, 0, 0, 0)  # MOUSEEVENTF_LEFTDOWN
    time.sleep(hold_time)
    user32.mouse_event(0x0004, 0, 0, 0, 0)  # MOUSEEVENTF_LEFTUP


def _adb_tap(
    adb: ADBManager,
    vp: Tuple[int, int, int, int],
    win_x: int,
    win_y: int,
    desc: str = "",
    log_cb: Optional[Callable[[str], None]] = None,
):
    """Chuyển đổi tọa độ Windows sang Android và chạm ngầm qua ADB."""
    if not adb or not adb.active_serial:
        return
    screen_sz = adb.screen_size or (720, 1280)
    ax, ay = screen_to_android(win_x, win_y, vp, screen_sz)
    adb.tap(ax, ay)


def _win32_bg_tap(
    hwnd: Optional[int],
    vp: Tuple[int, int, int, int],
    screen_x: int,
    screen_y: int,
    desc: str = "",
    log_cb: Optional[Callable[[str], None]] = None,
    is_fast: bool = False,
    uipi_warned_ref: Optional[list] = None,
) -> bool:
    """Chạm ngầm siêu tốc qua Win32 PostMessageW trực tiếp vào Child Render HWND (không chiếm chuột)."""
    if not hwnd:
        return False

    hold_range = (
        getattr(config, "FISHING_WIN32_BG_FAST_HOLD_RANGE", (0.014, 0.022))
        if is_fast
        else getattr(config, "FISHING_WIN32_BG_TOUCH_HOLD_RANGE", (0.045, 0.065))
    )
    hold_sec = random.uniform(float(hold_range[0]), float(hold_range[1]))
    jitter_px = int(getattr(config, "FISHING_WIN32_BG_JITTER_PX", 2))

    ok, err_code = post_background_click(
        hwnd,
        screen_x,
        screen_y,
        hold_sec=hold_sec,
        jitter_px=jitter_px,
        expected_vp=vp,
    )
    if not ok and err_code == ERROR_ACCESS_DENIED and log_cb is not None:
        if uipi_warned_ref is None or not uipi_warned_ref:
            log_cb("Windows chặn click ngầm (ERROR_ACCESS_DENIED). Mở tool bằng Run as Administrator cùng quyền giả lập.")
            if uipi_warned_ref is not None:
                uipi_warned_ref.append(True)
    return ok


def _perform_tap(
    click_mode: str,
    adb: ADBManager,
    vp: Tuple[int, int, int, int],
    screen_x: int,
    screen_y: int,
    desc: str = "",
    log_cb: Optional[Callable[[str], None]] = None,
    is_fast: bool = False,
    hwnd: Optional[int] = None,
    uipi_warned_ref: Optional[list] = None,
) -> None:
    """Điều phối tap dựa theo click_mode: 'win32_bg' (Ngầm Win32), 'mouse' (Chuột 0.02s), hoặc 'adb' (ADB ngầm)."""
    if click_mode == "win32_bg":
        _win32_bg_tap(
            hwnd,
            vp,
            screen_x,
            screen_y,
            desc=desc,
            log_cb=log_cb,
            is_fast=is_fast,
            uipi_warned_ref=uipi_warned_ref,
        )
    elif click_mode == "mouse":
        if is_fast:
            _mouse_fast_tap(screen_x, screen_y, jitter=True)
        else:
            _mouse_touch_tap(screen_x, screen_y, desc=desc, log_cb=log_cb, jitter=True)
    else:
        _adb_tap(adb, vp, screen_x, screen_y, desc=desc, log_cb=log_cb)


def analyze_button_colors(btn_bgr: np.ndarray) -> Tuple[int, int, int]:
    """Phân tích số lượng pixel tương ứng với trạng thái nút câu."""
    hsv = cv2.cvtColor(btn_bgr, cv2.COLOR_BGR2HSV)

    green_mask = cv2.inRange(
        hsv,
        np.array(config.HSV_READY_GREEN_LOWER, dtype=np.uint8),
        np.array(config.HSV_READY_GREEN_UPPER, dtype=np.uint8),
    )
    green_px = int(np.count_nonzero(green_mask))

    s_channel = hsv[:, :, 1]
    v_channel = hsv[:, :, 2]
    grey_mask = (s_channel < config.GREY_SATURATION_MAX) & (
        v_channel >= config.GREY_VALUE_MIN
    ) & (v_channel <= config.GREY_VALUE_MAX)
    grey_px = int(np.count_nonzero(grey_mask))

    purple_mask = cv2.inRange(
        hsv,
        np.array(config.HSV_BITE_PURPLE_LOWER, dtype=np.uint8),
        np.array(config.HSV_BITE_PURPLE_UPPER, dtype=np.uint8),
    )
    purple_px = int(np.count_nonzero(purple_mask))

    return green_px, grey_px, purple_px


def detect_fishing_button(
    scan_bgr: np.ndarray,
    scan_left: int,
    scan_top: int,
    ref_rel: Optional[Tuple[Optional[float], Optional[float]]] = None,
    gw_vp: Optional[Tuple[int, int, int, int]] = None,
) -> Optional[Tuple[int, int, str, int]]:
    """
    Quét dải đáy màn hình để tìm nút câu cá hình tròn thích ứng (Smart Adaptive Button).
    Tự động nhận diện tâm nút câu qua 3 trạng thái màu:
    - Tím (Cá cắn / Giật cần)
    - Xanh lá (Sẵn sàng quăng cần)
    - Xám (Cần dưới nước đang chờ cá)

    Hỗ trợ cả BlueStacks, LDPlayer, Nox, MuMu mà không cần fix cứng toạ độ.
    Trả về: (screen_x, screen_y, color_type, contour_area) nếu tìm thấy, ngược lại None.
    """
    if scan_bgr is None or scan_bgr.size == 0:
        return None

    try:
        hsv = cv2.cvtColor(scan_bgr, cv2.COLOR_BGR2HSV)
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
        sh, sw = scan_bgr.shape[:2]
        min_btn_area = max(
            150,
            int(float(sw * sh) * float(getattr(config, "FISHING_BTN_MIN_AREA_RATIO", 0.060))),
        )
        min_grey_area = max(250, min_btn_area)
        min_btn_dim = max(
            22,
            int(float(min(sw, sh)) * float(getattr(config, "FISHING_BTN_MIN_DIM_RATIO", 0.250))),
        )

        ref_x, ref_y = None, None
        if ref_rel and ref_rel[0] is not None and ref_rel[1] is not None and gw_vp:
            gw_l, gw_t, gw_w, gw_h = gw_vp
            ref_x = int(gw_l + gw_w * ref_rel[0])
            ref_y = int(gw_t + gw_h * ref_rel[1])
        elif gw_vp:
            gw_l, gw_t, gw_w, gw_h = gw_vp
            ref_x = int(gw_l + gw_w * config.BUTTON_REL_X)
            ref_y = int(gw_t + gw_h * config.BUTTON_REL_Y)

        # 1. Quét màu Tím (Ưu tiên cao nhất khi cá cắn câu)
        purple_mask = cv2.inRange(
            hsv,
            np.array(config.HSV_BITE_PURPLE_LOWER, dtype=np.uint8),
            np.array(config.HSV_BITE_PURPLE_UPPER, dtype=np.uint8),
        )
        if np.count_nonzero(purple_mask) >= min_btn_area:
            clean_p = cv2.morphologyEx(purple_mask, cv2.MORPH_CLOSE, kernel)
            contours, _ = cv2.findContours(clean_p, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            p_candidates = []
            for c in contours:
                area = cv2.contourArea(c)
                if area >= min_btn_area:
                    x, y, bw, bh = cv2.boundingRect(c)
                    aspect_ratio = float(bw) / float(bh) if bh > 0 else 0
                    if 0.65 <= aspect_ratio <= 1.50 and bw >= min_btn_dim and bh >= min_btn_dim and bw <= sw * 0.96 and bh <= sh * 0.96:
                        M = cv2.moments(c)
                        cx = int(M["m10"] / M["m00"]) if M["m00"] > 0 else x + bw // 2
                        cy = int(M["m01"] / M["m00"]) if M["m00"] > 0 else y + bh // 2
                        p_candidates.append((area, cx, cy))
            if p_candidates:
                if ref_x is not None and ref_y is not None:
                    p_candidates.sort(key=lambda item: ((scan_left + item[1] - ref_x) ** 2 + (scan_top + item[2] - ref_y) ** 2))
                else:
                    p_candidates.sort(key=lambda item: item[0], reverse=True)
                area, cx, cy = p_candidates[0]
                return scan_left + cx, scan_top + cy, "purple", int(area)

        # 2. Quét màu Xanh lá (Nút sẵn sàng quăng cần trên bờ)
        green_mask = cv2.inRange(
            hsv,
            np.array(config.HSV_READY_GREEN_LOWER, dtype=np.uint8),
            np.array(config.HSV_READY_GREEN_UPPER, dtype=np.uint8),
        )
        if np.count_nonzero(green_mask) >= min_btn_area:
            clean_g = cv2.morphologyEx(green_mask, cv2.MORPH_CLOSE, kernel)
            contours, _ = cv2.findContours(clean_g, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            g_candidates = []
            for c in contours:
                area = cv2.contourArea(c)
                if area >= min_btn_area:
                    x, y, bw, bh = cv2.boundingRect(c)
                    aspect_ratio = float(bw) / float(bh) if bh > 0 else 0
                    if 0.65 <= aspect_ratio <= 1.50 and bw >= min_btn_dim and bh >= min_btn_dim and bw <= sw * 0.96 and bh <= sh * 0.96:
                        M = cv2.moments(c)
                        cx = int(M["m10"] / M["m00"]) if M["m00"] > 0 else x + bw // 2
                        cy = int(M["m01"] / M["m00"]) if M["m00"] > 0 else y + bh // 2
                        g_candidates.append((area, cx, cy))
            if g_candidates:
                if ref_x is not None and ref_y is not None:
                    g_candidates.sort(key=lambda item: ((scan_left + item[1] - ref_x) ** 2 + (scan_top + item[2] - ref_y) ** 2))
                else:
                    g_candidates.sort(key=lambda item: item[0], reverse=True)
                area, cx, cy = g_candidates[0]
                return scan_left + cx, scan_top + cy, "green", int(area)

        # 3. Quét màu Xám (Cần đã thả xuống nước, đang chờ cá cắn)
        s_channel = hsv[:, :, 1]
        v_channel = hsv[:, :, 2]
        grey_mask = (
            (s_channel < config.GREY_SATURATION_MAX)
            & (v_channel >= config.GREY_VALUE_MIN)
            & (v_channel <= config.GREY_VALUE_MAX)
        ).astype(np.uint8) * 255

        if np.count_nonzero(grey_mask) >= min_grey_area:
            clean_grey = cv2.morphologyEx(grey_mask, cv2.MORPH_CLOSE, kernel)
            contours, _ = cv2.findContours(clean_grey, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            grey_candidates = []
            for c in contours:
                area = cv2.contourArea(c)
                if area >= min_grey_area:
                    x, y, bw, bh = cv2.boundingRect(c)
                    aspect_ratio = float(bw) / float(bh) if bh > 0 else 0
                    fill_ratio = area / float(bw * bh) if (bw * bh) > 0 else 0
                    if 0.65 <= aspect_ratio <= 1.50 and bw >= min_btn_dim and bh >= min_btn_dim and bw <= sw * 0.96 and bh <= sh * 0.96 and fill_ratio >= 0.35:
                        M = cv2.moments(c)
                        cx = int(M["m10"] / M["m00"]) if M["m00"] > 0 else x + bw // 2
                        cy = int(M["m01"] / M["m00"]) if M["m00"] > 0 else y + bh // 2
                        grey_candidates.append((area, cx, cy))
            if grey_candidates:
                if ref_x is not None and ref_y is not None:
                    grey_candidates.sort(key=lambda item: ((scan_left + item[1] - ref_x) ** 2 + (scan_top + item[2] - ref_y) ** 2))
                else:
                    grey_candidates.sort(key=lambda item: item[0], reverse=True)
                area, cx, cy = grey_candidates[0]
                return scan_left + cx, scan_top + cy, "grey", int(area)

    except Exception:
        pass

    return None


def detect_yellow_and_bobber(roi_img: np.ndarray) -> Tuple[Optional[Tuple[int, int]], Optional[int]]:
    """
    Quét ô vàng mục tiêu và phao đỏ trên thanh trượt mini-game bằng contour & morphology.
    Kế thừa 100% thuật toán gốc từ auto_cauca.py:
    - Hỗ trợ cả ô vàng siêu hẹp của cá hiếm / cá kỷ lục (area >= 8).
    - Tự động ghép nối nếu phao đỏ che đôi ô vàng ở giữa (gap <= 26px).
    - Cô lập rãnh trượt 0.25 <= Y <= 0.78, loại bỏ 100% chữ 'Hoàn hảo!' và hoa giấy confetti.
    """
    hsv = cv2.cvtColor(roi_img, cv2.COLOR_BGR2HSV)
    kernel_yellow = np.ones((3, 1), np.uint8)
    kernel_red = np.ones((3, 3), np.uint8)
    rh, rw = roi_img.shape[:2]

    # 1. Quét ô vàng mục tiêu (Dùng kernel dọc 3x1 để giữ trọn vẹn ô vàng hẹp)
    lower_yellow = np.array(config.HSV_YELLOW_LOWER, dtype=np.uint8)
    upper_yellow = np.array(config.HSV_YELLOW_UPPER, dtype=np.uint8)
    yellow_mask = cv2.inRange(hsv, lower_yellow, upper_yellow)
    clean_yellow = cv2.morphologyEx(yellow_mask, cv2.MORPH_OPEN, kernel_yellow)

    area_total = float(max(1, rw * rh))
    margin_left = max(4, int(rw * getattr(config, "FISHING_SLIDER_MARGIN_LEFT_RATIO", 0.040)))
    margin_right = max(4, int(rw * getattr(config, "FISHING_SLIDER_MARGIN_RIGHT_RATIO", 0.027)))
    yellow_min_area = max(4.0, area_total * getattr(config, "FISHING_YELLOW_MIN_AREA_RATIO", 0.00028))
    yellow_min_h = max(4, int(rh * getattr(config, "FISHING_YELLOW_MIN_H_RATIO", 0.085)))
    yellow_max_w = max(40, int(rw * getattr(config, "FISHING_YELLOW_MAX_W_RATIO", 0.435)))
    merge_gap = max(8, int(rw * getattr(config, "FISHING_YELLOW_MERGE_GAP_RATIO", 0.087)))
    bobber_min_area = max(16.0, area_total * getattr(config, "FISHING_BOBBER_MIN_AREA_RATIO", 0.00140))
    bobber_min_w = max(5, int(rw * getattr(config, "FISHING_BOBBER_MIN_W_RATIO", 0.030)))
    bobber_min_h = max(4, int(rh * getattr(config, "FISHING_BOBBER_MIN_H_RATIO", 0.055)))

    yellow_range = None
    contours, _ = cv2.findContours(clean_yellow, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    valid_yellows = []
    for c in contours:
        area = cv2.contourArea(c)
        if area >= yellow_min_area:
            x, y, w, h = cv2.boundingRect(c)
            # Cô lập không gian rãnh trượt:
            if y < int(0.25 * rh) or (y + h) > int(0.78 * rh):
                continue
            if x < margin_left or (x + w) > rw - margin_right:
                continue
            if h >= yellow_min_h and w <= yellow_max_w:
                valid_yellows.append((x, x + w, area))

    if valid_yellows:
        if len(valid_yellows) == 1:
            yellow_range = (valid_yellows[0][0], valid_yellows[0][1])
        else:
            valid_yellows.sort(key=lambda item: item[2], reverse=True)
            main_box = valid_yellows[0]
            second_box = valid_yellows[1]
            left_box = min(main_box, second_box, key=lambda b: b[0])
            right_box = max(main_box, second_box, key=lambda b: b[0])
            gap = right_box[0] - left_box[1]
            merged_width = right_box[1] - left_box[0]
            if gap <= merge_gap and merged_width <= yellow_max_w:
                yellow_range = (left_box[0], right_box[1])
            else:
                yellow_range = (main_box[0], main_box[1])

    # 2. Quét phao đỏ (bobber)
    lower_red1 = np.array(config.HSV_RED_LOWER1, dtype=np.uint8)
    upper_red1 = np.array(config.HSV_RED_UPPER1, dtype=np.uint8)
    lower_red2 = np.array(config.HSV_RED_LOWER2, dtype=np.uint8)
    upper_red2 = np.array(config.HSV_RED_UPPER2, dtype=np.uint8)

    red_mask = cv2.inRange(hsv, lower_red1, upper_red1) | cv2.inRange(hsv, lower_red2, upper_red2)
    clean_red = cv2.morphologyEx(red_mask, cv2.MORPH_OPEN, kernel_red)

    bobber_x = None
    r_contours, _ = cv2.findContours(clean_red, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    valid_reds = []
    for c in r_contours:
        area = cv2.contourArea(c)
        if area >= bobber_min_area:
            x, y, w, h = cv2.boundingRect(c)
            if w < bobber_min_w or h < bobber_min_h:
                continue
            if y < int(0.15 * rh) or (y + h) > int(0.85 * rh):
                continue
            if x < margin_left or (x + w) > rw - margin_right:
                continue
            M = cv2.moments(c)
            if M["m00"] > 0:
                cx = int(M["m10"] / M["m00"])
            else:
                cx = x + w // 2
            valid_reds.append((cx, area))

    if valid_reds:
        valid_reds.sort(key=lambda item: item[1], reverse=True)
        bobber_x = valid_reds[0][0]

    return yellow_range, bobber_x


def _update_locked_yellow(
    locked_yellow: Tuple[int, int],
    new_yellow: Tuple[int, int],
    slider_w: int,
) -> Tuple[int, int]:
    """
    Cập nhật khung ô vàng đã khóa mà không bị phình to vô hạn khi ô vàng đổi vị trí.
    - Nếu khung mới nằm gọn trong khung đã khóa (±edge_tol): phao đang che bớt 1 phần -> giữ nguyên khung khóa.
    - Nếu cùng vị trí (dịch tâm nhỏ & IoU cao): cập nhật khung sạch mới mà không gộp min/max cộng dồn.
    - Nếu ô vàng đã dịch chuyển sang vị trí mới: chuyển thẳng sang tọa độ mới.
    """
    l_start, l_end = locked_yellow
    c_start, c_end = new_yellow
    edge_tol = max(3, int(slider_w * 0.015))

    # Trường hợp phao đỏ đang che bớt 1 phần của chính ô vàng đang khóa -> giữ nguyên khung đã khóa
    if c_start >= (l_start - edge_tol) and c_end <= (l_end + edge_tol):
        return (l_start, l_end)

    l_center = (l_start + l_end) * 0.5
    c_center = (c_start + c_end) * 0.5
    max_shift = max(10.0, slider_w * float(getattr(config, "FISHING_YELLOW_LOCK_MAX_SHIFT_RATIO", 0.080)))
    min_iou = float(getattr(config, "FISHING_YELLOW_LOCK_MIN_OVERLAP_RATIO", 0.45))

    overlap = max(0, min(l_end, c_end) - max(l_start, c_start))
    union = max(1, max(l_end, c_end) - min(l_start, c_start))
    iou = overlap / float(union)

    if abs(c_center - l_center) <= max_shift and iou >= min_iou:
        return (c_start, c_end)

    return (c_start, c_end)


def _get_fishing_digit_templates() -> Dict[str, np.ndarray]:
    """Tải và cache bộ template chữ số 0..9 từ assets.py để đọc Cỏ 4 lá & Túi mồi."""
    global _fishing_digit_templates
    if _fishing_digit_templates is None:
        _fishing_digit_templates = assets.get_phieuluu_digit_templates()
    return _fishing_digit_templates


def _crop_vp_rel(
    vp_img: Optional[np.ndarray],
    roi_rel: Tuple[float, float, float, float],
) -> Optional[np.ndarray]:
    """Cắt vùng ảnh theo tọa độ tỉ lệ (x1, y1, x2, y2) an toàn biên."""
    if vp_img is None or vp_img.size == 0:
        return None
    vh, vw = vp_img.shape[:2]
    x1 = max(0, min(vw - 1, int(vw * roi_rel[0])))
    y1 = max(0, min(vh - 1, int(vh * roi_rel[1])))
    x2 = max(x1 + 1, min(vw, int(vw * roi_rel[2])))
    y2 = max(y1 + 1, min(vh, int(vh * roi_rel[3])))
    if x2 <= x1 or y2 <= y1:
        return None
    return vp_img[y1:y2, x1:x2]


def _classify_digit_glyph(
    glyph_mask: np.ndarray,
    allowed_digits: Tuple[str, ...],
) -> Tuple[str, float]:
    """So khớp ảnh nhị phân của 1 ký tự số với bộ chữ số chuẩn; trả về (ký_tự, điểm)."""
    digits = _get_fishing_digit_templates()
    best_ch = ""
    best_sc = -1.0
    if glyph_mask is None or glyph_mask.size == 0 or not digits:
        return best_ch, best_sc
    for ch in allowed_digits:
        tpl = digits.get(ch)
        if tpl is None or tpl.size == 0:
            continue
        th, tw = tpl.shape[:2]
        if tw <= 0 or th <= 0:
            continue
        try:
            resized = cv2.resize(glyph_mask, (tw, th), interpolation=cv2.INTER_AREA)
            res = cv2.matchTemplate(resized, tpl, cv2.TM_CCOEFF_NORMED)
            sc = float(res[0, 0])
            if sc > best_sc:
                best_sc = sc
                best_ch = ch
        except cv2.error as exc:
            logger.warning(f"Lỗi khớp chữ số câu cá ({ch}): {exc}")
    return best_ch, best_sc


def read_fishing_luck_detail(
    vp_img: Optional[np.ndarray],
) -> Tuple[Optional[int], Optional[int], float, int]:
    """
    Đọc Cấp Vận May (1..8) trên Cỏ 4 lá kèm thông tin chẩn đoán để ghi log khi đọc không chắc.
    Trả về (confirmed_luck, best_digit, best_score, valid_comp_count).
    """
    if vp_img is None or vp_img.size == 0:
        return None, None, -1.0, 0
    vh, vw = vp_img.shape[:2]
    roi_rel = getattr(config, "FISHING_CLOVER_ROI_REL", (0.055, 0.725, 0.160, 0.795))
    clover = _crop_vp_rel(vp_img, roi_rel)
    if clover is None or clover.size == 0:
        return None, None, -1.0, 0

    try:
        hsv = cv2.cvtColor(clover, cv2.COLOR_BGR2HSV)
        max_sat = int(getattr(config, "FISHING_CLOVER_DIGIT_MAX_SAT", 130))
        min_val = int(getattr(config, "FISHING_CLOVER_DIGIT_MIN_VAL", 230))
        mask = ((hsv[:, :, 1] < max_sat) & (hsv[:, :, 2] > min_val)).astype(np.uint8) * 255
        num, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    except cv2.error as exc:
        logger.warning(f"Lỗi đọc số Cỏ 4 lá câu cá: {exc}")
        return None, None, -1.0, 0

    min_bh = max(7, int(0.014 * vh))
    max_bh = max(min_bh + 4, int(0.055 * vh))
    min_bw = max(4, int(0.010 * vw))
    max_bw = max(min_bw + 4, int(0.075 * vw))
    min_area = max(20, int(0.00010 * vw * vh))
    thresh = float(getattr(config, "FISHING_CLOVER_DIGIT_MATCH_THRESHOLD", 0.55))

    best_digit: Optional[int] = None
    best_score = -1.0
    valid_comp_count = 0
    allowed = ("1", "2", "3", "4", "5", "6", "7", "8")
    for i in range(1, num):
        bx, by, bw, bh, area = [int(v) for v in stats[i]]
        if not (min_bh <= bh <= max_bh and min_bw <= bw <= max_bw and area >= min_area):
            continue
        aspect = float(bw) / float(max(1, bh))
        if not (0.25 <= aspect <= 1.25):
            continue
        valid_comp_count += 1
        ch, sc = _classify_digit_glyph(mask[by : by + bh, bx : bx + bw], allowed)
        if ch.isdigit() and sc > best_score:
            best_score = sc
            best_digit = int(ch)

    confirmed = best_digit if (best_digit is not None and best_score >= thresh) else None
    return confirmed, best_digit, best_score, valid_comp_count


def read_fishing_luck_level(vp_img: Optional[np.ndarray]) -> Optional[int]:
    """
    Đọc Cấp Vận May (1..8) hiển thị trên biểu tượng Cỏ 4 lá góc dưới trái.
    Trả về None nếu không đủ độ tin cậy (tuyệt đối không đoán mù để tránh phí mồi).
    """
    confirmed, _, _, _ = read_fishing_luck_detail(vp_img)
    return confirmed


def read_fishing_bait_count(vp_img: Optional[np.ndarray]) -> Optional[int]:
    """
    Đọc số lượng túi mồi còn lại ở góc dưới phải (ví dụ 0, 21).
    Trả về None nếu không đọc được.
    """
    if vp_img is None or vp_img.size == 0:
        return None
    vh, vw = vp_img.shape[:2]
    roi_rel = getattr(config, "FISHING_BAIT_COUNT_ROI_REL", (0.815, 0.775, 0.955, 0.815))
    sub = _crop_vp_rel(vp_img, roi_rel)
    if sub is None or sub.size == 0:
        return None

    try:
        hsv = cv2.cvtColor(sub, cv2.COLOR_BGR2HSV)
        max_sat = int(getattr(config, "FISHING_BAIT_COUNT_MAX_SAT", 65))
        min_val = int(getattr(config, "FISHING_BAIT_COUNT_MIN_VAL", 200))
        mask = ((hsv[:, :, 1] < max_sat) & (hsv[:, :, 2] > min_val)).astype(np.uint8) * 255
        num, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    except cv2.error as exc:
        logger.warning(f"Lỗi đọc số lượng túi mồi câu cá: {exc}")
        return None

    min_bh = max(6, int(0.009 * vh))
    max_bh = max(min_bh + 4, int(0.032 * vh))
    min_bw = max(2, int(0.006 * vw))
    max_bw = max(min_bw + 3, int(0.045 * vw))
    min_area = max(12, int(0.00004 * vw * vh))
    thresh = float(getattr(config, "FISHING_BAIT_COUNT_MATCH_THRESHOLD", 0.48))

    comps = []
    for i in range(1, num):
        bx, by, bw, bh, area = [int(v) for v in stats[i]]
        if min_bh <= bh <= max_bh and min_bw <= bw <= max_bw and area >= min_area:
            comps.append((bx, by, bw, bh))
    if not comps:
        return None

    comps.sort(key=lambda item: item[0])
    allowed = ("0", "1", "2", "3", "4", "5", "6", "7", "8", "9")
    chars = []
    for bx, by, bw, bh in comps:
        ch, sc = _classify_digit_glyph(mask[by : by + bh, bx : bx + bw], allowed)
        if sc < thresh or not ch.isdigit():
            return None
        chars.append(ch)
    return int("".join(chars)) if chars else None


def inspect_bait_popup(vp_img: Optional[np.ndarray]) -> Tuple[bool, bool, float, float]:
    """
    Kiểm tra chi tiết popup túi mồi và tỉ lệ màu khung trắng / nút xanh 'Rải Mồi'.
    Trả về (popup_open, scatter_green, white_ratio, green_ratio).
    """
    if vp_img is None or vp_img.size == 0:
        return False, False, 0.0, 0.0
    white_roi = _crop_vp_rel(
        vp_img,
        getattr(config, "FISHING_BAIT_POPUP_WHITE_ROI_REL", (0.620, 0.445, 0.950, 0.560)),
    )
    scatter_roi = _crop_vp_rel(
        vp_img,
        getattr(config, "FISHING_BAIT_SCATTER_ROI_REL", (0.640, 0.565, 0.940, 0.628)),
    )
    if white_roi is None or scatter_roi is None or white_roi.size == 0 or scatter_roi.size == 0:
        return False, False, 0.0, 0.0

    try:
        whsv = cv2.cvtColor(white_roi, cv2.COLOR_BGR2HSV)
        white_ratio = float(
            np.count_nonzero((whsv[:, :, 1] < 25) & (whsv[:, :, 2] > 225))
        ) / float(white_roi.shape[0] * white_roi.shape[1])

        ghsv = cv2.cvtColor(scatter_roi, cv2.COLOR_BGR2HSV)
        gmask = cv2.inRange(
            ghsv,
            np.array(config.HSV_READY_GREEN_LOWER, dtype=np.uint8),
            np.array(config.HSV_READY_GREEN_UPPER, dtype=np.uint8),
        )
        green_ratio = float(np.count_nonzero(gmask)) / float(gmask.size)
    except cv2.error as exc:
        logger.warning(f"Lỗi kiểm tra popup rải mồi: {exc}")
        return False, False, 0.0, 0.0

    popup_open = white_ratio >= float(getattr(config, "FISHING_BAIT_POPUP_WHITE_MIN_RATIO", 0.40))
    scatter_green = green_ratio >= float(getattr(config, "FISHING_BAIT_SCATTER_GREEN_MIN_RATIO", 0.30))
    return popup_open, scatter_green, white_ratio, green_ratio


def is_bait_popup_ready(vp_img: Optional[np.ndarray]) -> Tuple[bool, bool]:
    """
    Kiểm tra popup túi mồi có đang mở và nút 'Rải Mồi' có đang xanh lá hay không.
    Trả về (popup_open, scatter_green).
    """
    popup_open, scatter_green, _, _ = inspect_bait_popup(vp_img)
    return popup_open, scatter_green


def _ensure_fishing_bait_luck(
    sct,
    vp: Tuple[int, int, int, int],
    target_luck: int,
    tap_fn: Callable[[int, int, str, bool], None],
    stop_event: threading.Event,
    log_cb: Callable[[str], None],
    empty_bait_logged_ref: list,
    status_logged_ref: Optional[list] = None,
) -> float:
    """
    Kiểm tra Cỏ 4 lá và tự rải từng gói mồi (tối đa 4 gói) cho đến khi đạt target_luck.
    Bảo vệ đa tầng chống lãng phí mồi:
    - Không rải nếu không đọc được số Cỏ 4 lá (None) -> ghi log chẩn đoán rõ để debug.
    - Không bấm túi mồi nếu đọc thấy số lượng = 0.
    - Chỉ bấm nút xanh 'Rải Mồi' khi xác nhận popup mở & nút xanh lá (tránh nút vàng 'Báo cho đội').
    - Chờ hết animation (2.6s) và xác nhận số Luck thực sự tăng sau từng gói; nếu không tăng -> dừng ngay & cooldown 60s.
    Trả về thời điểm cooldown tiếp theo (0.0 nếu đã đạt đủ Luck).
    """
    if target_luck <= 0 or stop_event.is_set():
        return 0.0

    gw_l, gw_t, gw_w, gw_h = vp
    vp_box = {"left": gw_l, "top": gw_t, "width": gw_w, "height": gw_h}
    retry_cd = float(getattr(config, "FISHING_BAIT_RETRY_COOLDOWN_SEC", 60.0))
    retry_read_wait = float(getattr(config, "FISHING_BAIT_RETRY_READ_WAIT_SEC", 0.25))

    vp_img = safe_grab(sct, vp_box)
    if vp_img is None or vp_img.size == 0:
        log_cb(f"Chưa chụp được khung game ({gw_w}x{gw_h}) để kiểm tra mồi -> bỏ qua")
        return 0.0

    cur_luck, best_dig, best_sc, comp_cnt = read_fishing_luck_detail(vp_img)
    if cur_luck is None:
        # Chờ ngắn 0.25s đọc lại 1 nhịp đề phòng Cỏ 4 lá đang chớp sáng
        if _sleep_check(retry_read_wait, stop_event):
            return 0.0
        retry_img = safe_grab(sct, vp_box)
        if retry_img is not None and retry_img.size > 0:
            vp_img = retry_img
            cur_luck, best_dig, best_sc, comp_cnt = read_fishing_luck_detail(vp_img)

    if cur_luck is None:
        if best_dig is not None:
            log_cb(
                f"Chưa đọc chắc Cỏ 4 lá (gần nhất: {best_dig} · {best_sc:.2f}, VP {gw_w}x{gw_h}) -> bỏ qua rải mồi"
            )
        else:
            log_cb(
                f"Không thấy số trên Cỏ 4 lá ({comp_cnt} khối, VP {gw_w}x{gw_h}) -> bỏ qua rải mồi"
            )
        return 0.0

    if cur_luck >= target_luck:
        if status_logged_ref is not None and not status_logged_ref:
            bait_cnt = read_fishing_bait_count(vp_img)
            bait_txt = str(bait_cnt) if bait_cnt is not None else "?"
            log_cb(f"Cỏ 4 lá: Luck {cur_luck}/{target_luck} (mồi: {bait_txt}) -> đủ mồi")
            status_logged_ref.append(True)
        return 0.0

    max_per_pass = int(getattr(config, "FISHING_BAIT_MAX_PER_PASS", 4))
    open_wait = float(getattr(config, "FISHING_BAIT_POPUP_OPEN_WAIT_SEC", 0.45))
    open_retries = max(1, int(getattr(config, "FISHING_BAIT_POPUP_OPEN_RETRIES", 3)))
    open_retry_wait = float(getattr(config, "FISHING_BAIT_POPUP_RETRY_WAIT_SEC", 0.60))
    anim_wait = float(getattr(config, "FISHING_BAIT_ANIM_WAIT_SEC", 2.60))
    next_bag_delay = float(getattr(config, "FISHING_BAIT_NEXT_BAG_DELAY_SEC", 0.85))

    bag_x = int(gw_l + gw_w * float(getattr(config, "FISHING_BAIT_BTN_REL_X", 0.885)))
    bag_y = int(gw_t + gw_h * float(getattr(config, "FISHING_BAIT_BTN_REL_Y", 0.760)))
    scatter_x = int(gw_l + gw_w * float(getattr(config, "FISHING_BAIT_SCATTER_BTN_REL_X", 0.790)))
    scatter_y = int(gw_t + gw_h * float(getattr(config, "FISHING_BAIT_SCATTER_BTN_REL_Y", 0.596)))
    dismiss_x = int(gw_l + gw_w * float(getattr(config, "FISHING_BAIT_DISMISS_REL_X", 0.300)))
    dismiss_y = int(gw_t + gw_h * float(getattr(config, "FISHING_BAIT_DISMISS_REL_Y", 0.550)))

    for step_idx in range(max_per_pass):
        if stop_event.is_set() or cur_luck >= target_luck:
            break

        bait_cnt = read_fishing_bait_count(vp_img)
        if bait_cnt == 0:
            if not empty_bait_logged_ref:
                log_cb("Hết mồi (0), tiếp tục câu bình thường")
                empty_bait_logged_ref.append(True)
            return time.time() + retry_cd
        if bait_cnt is not None and bait_cnt > 0:
            empty_bait_logged_ref.clear()

        if step_idx == 0:
            bait_txt = str(bait_cnt) if bait_cnt is not None else "?"
            log_cb(f"Cỏ 4 lá: Luck {cur_luck}/{target_luck} (mồi: {bait_txt}) -> mở túi rải mồi")

        # 1. Mở popup túi mồi (thử lại tối đa 3 lần đề phòng game còn khóa input ở cuối animation rải mồi)
        popup_open = False
        scatter_green = False
        white_ratio = 0.0
        green_ratio = 0.0
        for open_try in range(open_retries):
            if open_try > 0:
                if _sleep_check(open_retry_wait, stop_event):
                    return 0.0
                # Kiểm tra trước xem popup có vừa bật trễ không để tránh bấm lại làm đóng popup
                late_img = safe_grab(sct, vp_box)
                popup_open, scatter_green, white_ratio, green_ratio = inspect_bait_popup(late_img)
                if popup_open:
                    break

            tap_fn(bag_x, bag_y, "Mở túi mồi", False)
            if _sleep_check(open_wait, stop_event):
                return 0.0

            popup_img = safe_grab(sct, vp_box)
            popup_open, scatter_green, white_ratio, green_ratio = inspect_bait_popup(popup_img)
            if popup_open:
                break

        if not popup_open:
            log_cb(
                f"Mở túi mồi chưa thấy khung popup sau {open_retries} lần (trắng={white_ratio:.2f}, VP {gw_w}x{gw_h}) -> tạm nghỉ 60s"
            )
            return time.time() + retry_cd
        if not scatter_green:
            tap_fn(dismiss_x, dismiss_y, "Đóng popup mồi", False)
            _sleep_check(0.30, stop_event)
            log_cb(
                f"Nút Rải Mồi đang xám (xanh={green_ratio:.2f}, đã max 4 mồi hoặc hết mồi) -> tạm nghỉ 60s"
            )
            return time.time() + retry_cd

        # 2. Bấm nút xanh 'Rải Mồi' và chờ hết animation + chớp sáng cỏ 4 lá
        tap_fn(scatter_x, scatter_y, "Rải Mồi", False)
        if _sleep_check(anim_wait, stop_event):
            return 0.0

        # 3. Xác nhận Luck tăng thật sự rồi mới rải gói tiếp theo
        after_img = safe_grab(sct, vp_box)
        new_luck, after_dig, after_sc, after_cnt = read_fishing_luck_detail(after_img)
        if new_luck is None or new_luck <= cur_luck:
            if _sleep_check(0.80, stop_event):
                return 0.0
            after_img = safe_grab(sct, vp_box)
            new_luck, after_dig, after_sc, after_cnt = read_fishing_luck_detail(after_img)

        if new_luck is None:
            detail = (
                f"gần nhất: {after_dig} · {after_sc:.2f}"
                if after_dig is not None
                else f"{after_cnt} khối"
            )
            log_cb(f"Rải xong chưa đọc lại được Cỏ 4 lá ({detail}) -> dừng rải & nghỉ 60s")
            return time.time() + retry_cd

        if new_luck <= cur_luck:
            log_cb(f"Luck vẫn giữ {new_luck} sau khi rải (đã chạm giới hạn) -> dừng rải & nghỉ 60s")
            return time.time() + retry_cd

        log_cb(f"Đã rải mồi (Luck {cur_luck} -> {new_luck})")
        cur_luck = new_luck
        vp_img = after_img
        if status_logged_ref is not None:
            status_logged_ref.clear()
            status_logged_ref.append(True)

        # Nghỉ ngắn để game mở khóa hoàn toàn thao tác UI sau hiệu ứng chớp Cỏ 4 lá trước khi rải gói tiếp
        if cur_luck < target_luck and next_bag_delay > 0.0:
            if _sleep_check(next_bag_delay, stop_event):
                return 0.0
            fresh_img = safe_grab(sct, vp_box)
            if fresh_img is not None and fresh_img.size > 0:
                vp_img = fresh_img

    return 0.0


def run_fishing_loop(
    adb: ADBManager,
    get_vp_func: Callable[[], Optional[Tuple[int, int, int, int]]],
    stop_event: threading.Event,
    log_cb: Callable[[str], None],
    click_mode: str = "mouse",
    get_hwnd_func: Optional[Callable[[], Optional[int]]] = None,
    target_luck: int = 0,
):
    """
    Vòng lặp chạy chính của Auto Câu Cá (FSM 4 bước + 2 Pha Minigame chuẩn 100%).
    Hỗ trợ 3 cơ chế click độc lập và tùy chọn tự động rải mồi giữ Cấp Vận May (target_luck: 0=Tắt, 5..8).
    """
    mode_labels = {
        "win32_bg": "Ngầm siêu tốc (Win32)",
        "mouse": "Chiếm chuột (0.02s)",
        "adb": "Click ảo (ADB ngầm)",
    }
    mode_name = mode_labels.get(click_mode, "ADB ngầm")
    bait_txt = f" | Tự rải mồi: Luck {target_luck}" if target_luck > 0 else ""
    log_cb(f"Bắt đầu Auto Câu Cá ({mode_name}{bait_txt})")
    sct = mss.mss()
    uipi_warned_ref: list = []
    empty_bait_logged_ref: list = []
    bait_status_logged_ref: list = []
    bait_cooldown_until: float = 0.0

    state = "READY_TO_CAST"
    wait_ready_start = time.time()
    last_heartbeat = time.time()
    bite_wait_start = time.time()
    no_rod_start = 0.0
    last_claim_check_waiting = 0.0
    fish_count = 0
    adaptive_btn_rel_x: Optional[float] = None
    adaptive_btn_rel_y: Optional[float] = None

    try:
      while not stop_event.is_set():
        vp = get_vp_func()
        if not vp:
            log_cb("Chờ phát hiện cửa sổ game...")
            _sleep_check(1.0, stop_event)
            continue

        gw_l, gw_t, gw_w, gw_h = vp
        cur_hwnd = get_hwnd_func() if get_hwnd_func is not None else None

        def _tap(sx: int, sy: int, desc: str = "", is_fast: bool = False) -> None:
            _perform_tap(
                click_mode,
                adb,
                vp,
                sx,
                sy,
                desc=desc,
                log_cb=log_cb,
                is_fast=is_fast,
                hwnd=cur_hwnd,
                uipi_warned_ref=uipi_warned_ref,
            )

        # Tọa độ nút câu thích ứng (Tự động thích nghi giữa BlueStacks, LDPlayer, Nox, MuMu)
        cur_btn_rel_x = adaptive_btn_rel_x if adaptive_btn_rel_x is not None else config.BUTTON_REL_X
        cur_btn_rel_y = adaptive_btn_rel_y if adaptive_btn_rel_y is not None else config.BUTTON_REL_Y

        btn_screen_x = int(gw_l + gw_w * cur_btn_rel_x)
        btn_screen_y = int(gw_t + gw_h * cur_btn_rel_y)
        claim_screen_x = int(gw_l + gw_w * config.CLAIM_REL_X)
        claim_screen_y = int(gw_t + gw_h * config.CLAIM_REL_Y)
        card_screen_x = int(gw_l + gw_w * config.CARD_REL_X)
        card_screen_y = int(gw_t + gw_h * config.CARD_REL_Y)
        card_confirm_y = int(gw_t + gw_h * config.CARD_CONFIRM_REL_Y)

        btn_radius = 55
        btn_box = {
            "top": btn_screen_y - btn_radius,
            "left": btn_screen_x - btn_radius,
            "width": btn_radius * 2,
            "height": btn_radius * 2,
        }

        scan_box = {
            "left": int(gw_l + gw_w * config.BUTTON_SCAN_REL_X_MIN),
            "top": int(gw_t + gw_h * config.BUTTON_SCAN_REL_Y_MIN),
            "width": max(1, int(gw_w * (config.BUTTON_SCAN_REL_X_MAX - config.BUTTON_SCAN_REL_X_MIN))),
            "height": max(1, int(gw_h * (config.BUTTON_SCAN_REL_Y_MAX - config.BUTTON_SCAN_REL_Y_MIN))),
        }

        slider_box = {
            "left": int(gw_l + gw_w * config.SLIDER_REL_X_MIN),
            "top": int(gw_t + gw_h * config.SLIDER_REL_Y_MIN),
            "width": max(1, int(gw_w * (config.SLIDER_REL_X_MAX - config.SLIDER_REL_X_MIN))),
            "height": max(1, int(gw_h * (config.SLIDER_REL_Y_MAX - config.SLIDER_REL_Y_MIN))),
        }

        claim_box = {
            "top": claim_screen_y - 15,
            "left": claim_screen_x - 30,
            "width": 60,
            "height": 30,
        }

        now = time.time()

        # =========================================================
        # BƯỚC 1: CHUẨN BỊ QUĂNG CẦN (READY_TO_CAST)
        # =========================================================
        if state == "READY_TO_CAST":
            # 1. Nhận diện nút tròn câu cá TRƯỚC (vì mép dưới nút tròn xanh trùng vùng y=0.87 của claim_box)
            scan_bgr = safe_grab(sct, scan_box)
            bgr = None
            det_col = None
            det_area = 0
            if scan_bgr is not None:
                det = detect_fishing_button(
                    scan_bgr,
                    scan_box["left"],
                    scan_box["top"],
                    ref_rel=(adaptive_btn_rel_x, adaptive_btn_rel_y),
                    gw_vp=vp,
                )
                if det is not None:
                    det_x, det_y, det_col, det_area = det
                    det_rel_x = (det_x - gw_l) / float(gw_w)
                    det_rel_y = (det_y - gw_t) / float(gw_h)
                    if (
                        adaptive_btn_rel_x is None
                        or abs(det_rel_x - adaptive_btn_rel_x) > 0.015
                        or abs(det_rel_y - adaptive_btn_rel_y) > 0.015
                    ):
                        adaptive_btn_rel_x = det_rel_x
                        adaptive_btn_rel_y = det_rel_y
                    btn_screen_x = det_x
                    btn_screen_y = det_y
                    btn_box["left"] = btn_screen_x - btn_radius
                    btn_box["top"] = btn_screen_y - btn_radius

                    # Cắt nhanh btn_bgr từ scan_bgr đã có trong RAM (tiết kiệm thời gian chụp màn hình)
                    rel_l = btn_screen_x - btn_radius - scan_box["left"]
                    rel_t = btn_screen_y - btn_radius - scan_box["top"]
                    box_sz = btn_radius * 2
                    if (
                        0 <= rel_l
                        and 0 <= rel_t
                        and (rel_l + box_sz) <= scan_box["width"]
                        and (rel_t + box_sz) <= scan_box["height"]
                    ):
                        bgr = scan_bgr[rel_t : rel_t + box_sz, rel_l : rel_l + box_sz]

            # 2. Chỉ kiểm tra nút hình chữ nhật "Nhận Ngay" khi KHÔNG có nút tròn câu cá
            if det_col is None:
                claim_bgr = safe_grab(sct, claim_box)
                if claim_bgr is not None:
                    c_hsv = cv2.cvtColor(claim_bgr, cv2.COLOR_BGR2HSV)
                    c_green = cv2.inRange(
                        c_hsv,
                        np.array(config.HSV_READY_GREEN_LOWER, dtype=np.uint8),
                        np.array(config.HSV_READY_GREEN_UPPER, dtype=np.uint8),
                    )
                    if np.count_nonzero(c_green) > 300:
                        log_cb("[Phục hồi] Phát hiện nút Nhận Ngay -> Nhận thưởng!")
                        state = "CLAIM_REWARD"
                        continue

            if bgr is None:
                bgr = safe_grab(sct, btn_box)

            if bgr is None:
                if _sleep_check(0.5, stop_event):
                    break
                continue

            green_px, grey_px, purple_px = analyze_button_colors(bgr)

            is_bite = (det_col == "purple") or (purple_px > config.PURPLE_PX_THRESHOLD)
            if is_bite:
                log_cb("Cá đang cắn -> giật cần")
                _tap(btn_screen_x, btn_screen_y, "Giật cần", is_fast=True)
                if _sleep_check(0.35, stop_event):
                    break
                state = "MINIGAME_SLIDER"
                continue

            is_grey = (det_col == "grey") or (grey_px > config.GREY_PX_THRESHOLD)
            if is_grey and not is_bite:
                state = "WAITING_BITE"
                bite_wait_start = time.time()
                no_rod_start = 0.0
                last_claim_check_waiting = 0.0
                last_heartbeat = now
                continue

            is_green = (det_col == "green") or (green_px > config.GREEN_PX_THRESHOLD)
            if is_green:
                if target_luck > 0 and now >= bait_cooldown_until:
                    bait_cooldown_until = _ensure_fishing_bait_luck(
                        sct,
                        vp,
                        target_luck,
                        _tap,
                        stop_event,
                        log_cb,
                        empty_bait_logged_ref,
                        bait_status_logged_ref,
                    )
                    if stop_event.is_set():
                        break
                log_cb("Thả cần")
                _tap(btn_screen_x, btn_screen_y, "Nút quăng cần")
                if _sleep_check(1.5, stop_event):
                    break
                state = "WAITING_BITE"
                bite_wait_start = time.time()
                no_rod_start = 0.0
                last_claim_check_waiting = 0.0
                last_heartbeat = time.time()
                continue

            if now - last_heartbeat > 4.0:
                log_cb("Đang chờ nút thả cần...")
                last_heartbeat = now

            if now - wait_ready_start > 1.5:
                _tap(card_screen_x, card_screen_y, "Giải phóng thẻ bài")
                time.sleep(0.2)
                _tap(card_screen_x, card_confirm_y, "Giải phóng xác nhận giữa")
                time.sleep(0.2)
                _tap(claim_screen_x, claim_screen_y, "Giải phóng Nhận Ngay")
                if _sleep_check(0.5, stop_event):
                    break
                wait_ready_start = time.time()
            else:
                if _sleep_check(0.15, stop_event):
                    break

        # =========================================================
        # BƯỚC 2: CHỜ CÁ CẮN CÂU (WAITING_BITE)
        # =========================================================
        elif state == "WAITING_BITE":
            # 1. Tự động thích ứng vị trí nút câu cá trong dải đáy màn hình TRƯỚC
            scan_bgr = safe_grab(sct, scan_box)
            bgr = None
            det_col = None
            det_area = 0
            if scan_bgr is not None:
                det = detect_fishing_button(
                    scan_bgr,
                    scan_box["left"],
                    scan_box["top"],
                    ref_rel=(adaptive_btn_rel_x, adaptive_btn_rel_y),
                    gw_vp=vp,
                )
                if det is not None:
                    det_x, det_y, det_col, det_area = det
                    det_rel_x = (det_x - gw_l) / float(gw_w)
                    det_rel_y = (det_y - gw_t) / float(gw_h)
                    if (
                        adaptive_btn_rel_x is None
                        or abs(det_rel_x - adaptive_btn_rel_x) > 0.015
                        or abs(det_rel_y - adaptive_btn_rel_y) > 0.015
                    ):
                        adaptive_btn_rel_x = det_rel_x
                        adaptive_btn_rel_y = det_rel_y
                    btn_screen_x = det_x
                    btn_screen_y = det_y
                    btn_box["left"] = btn_screen_x - btn_radius
                    btn_box["top"] = btn_screen_y - btn_radius

                    rel_l = btn_screen_x - btn_radius - scan_box["left"]
                    rel_t = btn_screen_y - btn_radius - scan_box["top"]
                    box_sz = btn_radius * 2
                    if (
                        0 <= rel_l
                        and 0 <= rel_t
                        and (rel_l + box_sz) <= scan_box["width"]
                        and (rel_t + box_sz) <= scan_box["height"]
                    ):
                        bgr = scan_bgr[rel_t : rel_t + box_sz, rel_l : rel_l + box_sz]

            # 2. Chỉ kiểm tra nút "Nhận Ngay" khi nút tròn câu cá không còn trên màn hình
            if det_col is None and (now - last_claim_check_waiting > 0.35):
                last_claim_check_waiting = now
                claim_bgr = safe_grab(sct, claim_box)
                if claim_bgr is not None:
                    c_hsv = cv2.cvtColor(claim_bgr, cv2.COLOR_BGR2HSV)
                    c_green = cv2.inRange(
                        c_hsv,
                        np.array(config.HSV_READY_GREEN_LOWER, dtype=np.uint8),
                        np.array(config.HSV_READY_GREEN_UPPER, dtype=np.uint8),
                    )
                    if np.count_nonzero(c_green) > 300:
                        log_cb("[Phục hồi] Nút Nhận Ngay xuất hiện khi đang chờ -> Nhận thưởng!")
                        state = "CLAIM_REWARD"
                        continue

            if bgr is None:
                bgr = safe_grab(sct, btn_box)

            if bgr is None:
                if _sleep_check(0.5, stop_event):
                    break
                continue

            green_px, grey_px, purple_px = analyze_button_colors(bgr)

            # Phát hiện cá cắn (Ưu tiên trực tiếp từ nhận diện thích ứng det_col hoặc qua ngưỡng pixel tím)
            is_bite = (det_col == "purple") or (purple_px > config.PURPLE_PX_THRESHOLD)
            if is_bite:
                log_cb("Cá cắn -> giật cần")
                _tap(btn_screen_x, btn_screen_y, "Giật cần", is_fast=True)
                if _sleep_check(0.35, stop_event):
                    break
                state = "MINIGAME_SLIDER"
                continue

            is_green = (det_col == "green") or (green_px > config.GREEN_PX_THRESHOLD and grey_px < 300)
            if is_green and not is_bite:
                state = "READY_TO_CAST"
                wait_ready_start = time.time()
                continue

            if now - last_heartbeat > 5.0:
                log_cb("Đang chờ cá cắn...")
                last_heartbeat = now

            # Bất thường: Không có cần dưới nước > 2.5s (chỉ kích hoạt khi chắc chắn không có cá cắn)
            if not is_bite and grey_px < 100 and purple_px < 100 and det_col != "grey":
                if no_rod_start == 0.0:
                    no_rod_start = now
                elif now - no_rod_start > 2.5:
                    log_cb("Mất nút câu > 2.5s -> đóng popup tồn dư")
                    _tap(card_screen_x, card_screen_y, "Giải phóng thẻ")
                    time.sleep(0.2)
                    _tap(card_screen_x, card_confirm_y, "Giải phóng xác nhận giữa")
                    time.sleep(0.2)
                    _tap(claim_screen_x, claim_screen_y, "Giải phóng Nhận Ngay")
                    state = "READY_TO_CAST"
                    wait_ready_start = time.time()
                    no_rod_start = 0.0
                    if _sleep_check(0.5, stop_event):
                        break
                    continue
            else:
                no_rod_start = 0.0

            # Timeout an toàn > 18s
            if now - bite_wait_start > 18.0:
                log_cb("[Timeout] Chờ cá cắn > 18s -> Tự giải phóng và thả lại...")
                _tap(card_screen_x, card_screen_y, "Đóng thẻ tồn dư")
                time.sleep(0.2)
                _tap(card_screen_x, card_confirm_y, "Xác nhận giữa tồn dư")
                time.sleep(0.2)
                _tap(claim_screen_x, claim_screen_y, "Nhận Ngay tồn dư")
                state = "READY_TO_CAST"
                wait_ready_start = time.time()
                no_rod_start = 0.0
                if _sleep_check(0.5, stop_event):
                    break
                continue

            if _sleep_check(0.015, stop_event):
                break

        # =========================================================
        # BƯỚC 3: MINI-GAME THANH TRƯỢT (2 PHA CHUẨN 100%)
        # =========================================================
        elif state == "MINIGAME_SLIDER":
            no_slider_since = 0.0
            last_hit_time = 0.0
            hit_count = 0
            minigame_start = time.time()
            last_bobber_seen = time.time()
            last_claim_check = 0.0
            prev_bobber_x = None

            slider_phase = "SEARCH_BOX"
            locked_yellow = None

            while not stop_event.is_set():
                cur_t = time.time()

                if cur_t - minigame_start > config.MINIGAME_MAX_DURATION:
                    log_cb(f"[Timeout] Minigame > {config.MINIGAME_MAX_DURATION}s -> Thu cần và nhận thưởng...")
                    state = "CLAIM_REWARD"
                    break

                s_bgr = safe_grab(sct, slider_box)
                if s_bgr is None:
                    time.sleep(0.01)
                    continue

                yellow_range, bobber_x = detect_yellow_and_bobber(s_bgr)
                slider_w = max(1, int(s_bgr.shape[1]))
                min_yellow_w = max(5, int(slider_w * float(getattr(config, "FISHING_YELLOW_MIN_W_RATIO", 0.025))))
                max_bobber_jump = max(30, int(slider_w * float(getattr(config, "FISHING_BOBBER_MAX_JUMP_RATIO", 0.285))))

                # Cập nhật thời gian nhìn thấy phao đỏ
                if bobber_x is not None:
                    last_bobber_seen = cur_t

                # Giãn tần suất chụp claim_box khi đang bám phao + ô vàng để tránh cắt ngang nhịp quét
                claim_interval = (
                    float(getattr(config, "FISHING_CLAIM_CHECK_INTERVAL_ACTIVE", 0.35))
                    if (yellow_range is not None and bobber_x is not None)
                    else float(getattr(config, "FISHING_CLAIM_CHECK_INTERVAL_IDLE", 0.15))
                )
                if cur_t - last_claim_check > claim_interval:
                    last_claim_check = cur_t
                    claim_bgr = safe_grab(sct, claim_box)
                    if claim_bgr is not None:
                        c_hsv = cv2.cvtColor(claim_bgr, cv2.COLOR_BGR2HSV)
                        c_green = cv2.inRange(
                            c_hsv,
                            np.array(config.HSV_READY_GREEN_LOWER, dtype=np.uint8),
                            np.array(config.HSV_READY_GREEN_UPPER, dtype=np.uint8),
                        )
                        if np.count_nonzero(c_green) > 250:
                            log_cb("[3/4] Phát hiện nút Nhận Ngay -> Kết thúc minigame!")
                            state = "CLAIM_REWARD"
                            break

                # Nếu minigame > 0.4s mà không thấy phao đỏ > 0.65s -> Trận đã kết thúc!
                if (cur_t - minigame_start > 0.4) and (cur_t - last_bobber_seen > 0.65):
                    log_cb(f"[3/4] Kéo cá hoàn tất ({hit_count} Hoàn Hảo, phao biến mất). Nhận thưởng...")
                    state = "CLAIM_REWARD"
                    break

                # Kiểm tra mất thanh trượt (chỉ cần không thấy ô vàng trên màn hình là tính timeout kết thúc)
                if yellow_range is None:
                    if no_slider_since == 0.0:
                        no_slider_since = cur_t
                    slider_timeout = 0.35 if hit_count >= 2 else 0.70
                    if cur_t - no_slider_since > slider_timeout:
                        log_cb(f"[3/4] Kéo cá hoàn tất ({hit_count} Hoàn Hảo, thanh trượt kết thúc). Nhận thưởng...")
                        state = "CLAIM_REWARD"
                        break
                else:
                    no_slider_since = 0.0

                # ---------------------------------------------------------
                # PHA 1: SEARCH_BOX - Chờ game sinh ô vàng mới & khóa tọa độ
                # ---------------------------------------------------------
                if slider_phase == "SEARCH_BOX":
                    if cur_t - last_hit_time < 0.20:
                        prev_bobber_x = bobber_x
                        continue

                    if yellow_range is not None:
                        ystart, yend = yellow_range
                        y_width = yend - ystart
                        if y_width >= min_yellow_w:
                            locked_yellow = (ystart, yend)
                            slider_phase = "WAIT_HIT"
                            prev_bobber_x = bobber_x

                # ---------------------------------------------------------
                # PHA 2: WAIT_HIT - Ô vàng đã khóa, theo dõi phao đỏ để bấm Hoàn Hảo
                # ---------------------------------------------------------
                elif slider_phase == "WAIT_HIT":
                    if locked_yellow is None:
                        slider_phase = "SEARCH_BOX"
                        continue

                    if yellow_range is not None:
                        locked_yellow = _update_locked_yellow(locked_yellow, yellow_range, slider_w)

                    l_start, l_end = locked_yellow
                    y_width = l_end - l_start

                    if bobber_x is not None:
                        inside = (l_start <= bobber_x <= l_end)

                        if prev_bobber_x is not None and abs(bobber_x - prev_bobber_x) <= max_bobber_jump:
                            move_min = min(prev_bobber_x, bobber_x)
                            move_max = max(prev_bobber_x, bobber_x)
                            crossed = max(move_min, l_start) <= min(move_max, l_end)
                        else:
                            crossed = False

                        if inside or crossed:
                            _tap(btn_screen_x, btn_screen_y, is_fast=True)
                            hit_count += 1
                            last_hit_time = cur_t
                            locked_yellow = None
                            prev_bobber_x = None
                            slider_phase = "SEARCH_BOX"
                            continue

                        prev_bobber_x = bobber_x
                    else:
                        # Reset prev_bobber_x khi mất dấu phao để tránh bấm giả crossed=True khi phao hiện lại
                        prev_bobber_x = None

            if stop_event.is_set():
                break

        # =========================================================
        # BƯỚC 4: NHẬN QUÀ / ĐÓNG POPUP (CLAIM_REWARD - ĐA TẦNG AN TOÀN)
        # =========================================================
        elif state == "CLAIM_REWARD":
            if _sleep_check(1.0, stop_event):
                break

            def _is_back_on_fishing_screen() -> bool:
                s_bgr = safe_grab(sct, scan_box)
                if s_bgr is None:
                    return False
                det_chk = detect_fishing_button(
                    s_bgr,
                    scan_box["left"],
                    scan_box["top"],
                    ref_rel=(adaptive_btn_rel_x, adaptive_btn_rel_y),
                    gw_vp=vp,
                )
                return det_chk is not None

            # Chuỗi chạm 3 điểm an toàn đa tầng (Tâm thẻ -> Nút giữa -> Nút đáy)
            # Dừng NGAY khi nút tròn câu cá xuất hiện lại trên bờ để tránh bấm đè thả cần (bỏ qua bước kiểm tra mồi)
            for attempt in range(4):
                if _is_back_on_fishing_screen():
                    break

                _tap(card_screen_x, card_screen_y, "Đóng thẻ bài")
                if _sleep_check(0.25, stop_event):
                    break
                if _is_back_on_fishing_screen():
                    break

                _tap(card_screen_x, card_confirm_y, "Xác nhận giữa")
                if _sleep_check(0.25, stop_event):
                    break
                if _is_back_on_fishing_screen():
                    break

                _tap(claim_screen_x, claim_screen_y, "Nhận Ngay")
                if _sleep_check(0.45, stop_event):
                    break
                if _is_back_on_fishing_screen():
                    break

            fish_count += 1
            log_cb(f"Xong cá #{fish_count}")

            if _sleep_check(0.3, stop_event):
                break

            state = "READY_TO_CAST"
            wait_ready_start = time.time()
            last_heartbeat = time.time()
    finally:
        if hasattr(sct, "close"):
            try:
                sct.close()
            except Exception:
                pass
        log_cb("Đã dừng Auto Câu Cá.")
