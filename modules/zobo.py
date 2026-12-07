"""
Module Auto Zobo Shooter (Săn Bắn Zobo - Farm Buff 1× & Săn Shaman 200×)
Kiến trúc tách biệt hoàn toàn lớp Thị giác (OpenCV Dual Shaman Detector + Local ROI Tracking)
và lớp Máy trạng thái quyết định (FSM) để kiểm thử offline 100% và đảm bảo an toàn xu tối đa.
"""

import ctypes
import logging
import random
import threading
import time
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

import cv2
import numpy as np

import assets
import config
from core.adb_manager import ADBManager
from core.viewport import (
    screen_to_android,
    post_background_click,
    post_background_hold,
    ERROR_ACCESS_DENIED,
)
from core.vision import create_capture_session, make_adb_viewport_getter, safe_grab

logger = logging.getLogger(__name__)
user32 = ctypes.windll.user32 if hasattr(ctypes, "windll") else None

_zobo_templates_cache: Optional[Dict[str, np.ndarray]] = None


@dataclass
class ShamanMatch:
    """Kết quả phát hiện Boss Shaman trên khung hình."""

    found: bool = False
    cx: int = 0
    cy: int = 0
    score: float = 0.0
    scale: float = 0.78
    source: str = "none"


@dataclass
class ZoboFrameObservation:
    """Trạng thái quan sát được từ một khung hình game Zobo Shooter."""

    screen: str = "unknown"  # "lobby" | "arena" | "unknown"
    arena_tier: str = "other"  # "1x" | "200x" | "500x" | "1000x" | "other"
    lobby_dot_index: int = -1
    lobby_dot_count: int = 0
    lockon_score: float = 0.0
    enrage_score: float = 0.0
    lockon_available: bool = False
    enrage_available: bool = False
    lockon_pos: Optional[Tuple[float, float]] = None
    enrage_pos: Optional[Tuple[float, float]] = None
    profile_popup_open: bool = False
    shaman: ShamanMatch = None  # type: ignore

    def __post_init__(self) -> None:
        if self.shaman is None:
            self.shaman = ShamanMatch()


@dataclass
class ZoboRunState:
    """Trạng thái nội bộ của phiên chạy Auto Zobo."""

    submode: str = "farm_1x"  # "dry_run" | "farm_1x" | "hunt_200x" | "auto_full"
    use_enrage_1x: bool = True
    use_enrage_200x: bool = False
    max_fire_sec: float = 12.0
    farm_duration_sec: float = 180.0
    phase: str = "IDLE"  # "IDLE" | "SCANNING" | "FIGHTING" | "FARMING"
    auto_goal: str = "hunt_200x"  # Dùng cho auto_full: "farm_1x" | "hunt_200x"
    scan_start_time: float = 0.0
    shaman_confirm_count: int = 0
    fight_start_time: float = 0.0
    missing_frames: int = 0
    missing_since: float = 0.0
    last_shaman_pos: Optional[Tuple[int, int]] = None
    last_shaman_scale: float = 0.78
    last_enrage_time: float = 0.0
    enrage_retry_after: float = 0.0
    farm_start_time: float = 0.0
    unknown_since: float = 0.0
    hops_count: int = 0
    shaman_found_count: int = 0
    shaman_fights_count: int = 0

    def reset_arena_tracking(self) -> None:
        """Đặt lại bộ đếm quét/chiến đấu khi thoát khỏi phòng."""
        self.phase = "IDLE"
        self.scan_start_time = 0.0
        self.shaman_confirm_count = 0
        self.fight_start_time = 0.0
        self.missing_frames = 0
        self.missing_since = 0.0
        self.last_shaman_pos = None
        self.last_shaman_scale = 0.78


def load_zobo_templates() -> Dict[str, np.ndarray]:
    """Tải và cache bộ template Zobo Shooter từ assets.py."""
    global _zobo_templates_cache
    if _zobo_templates_cache is None:
        _zobo_templates_cache = assets.get_zobo_templates()
    return _zobo_templates_cache


def estimate_zobo_coins_spent(
    elapsed_sec: float,
    use_enrage: bool = False,
    multiplier: int = 200,
) -> int:
    """Ước tính số xu đã tiêu theo số đo thực tế (~686 xu/s ở 200× khi chỉ bật Lock On)."""
    base_rate = float(getattr(config, "ZOBO_200X_EST_COINS_PER_SEC", 686.0)) * (
        float(max(1, multiplier)) / 200.0
    )
    mult = float(getattr(config, "ZOBO_200X_ENRAGE_SPEED_MULT", 2.5)) if use_enrage else 1.0
    return max(0, int(round(max(0.0, float(elapsed_sec)) * base_rate * mult)))


def _get_hunt_multiplier(submode: str) -> int:
    """Trả về hệ số xu (200 / 500 / 1000) của chế độ săn Shaman."""
    if submode == "hunt_500x":
        return 500
    if submode == "hunt_1000x":
        return 1000
    return 200


def _tier_to_dot_index(tier: str) -> int:
    """Ánh xạ mã phòng sang chỉ số chấm tròn (0-based) trên thanh chọn phòng Lobby."""
    if tier == "1x":
        return 0
    if tier == "500x":
        return int(getattr(config, "ZOBO_LOBBY_500X_DOT_INDEX", 8))
    if tier == "1000x":
        return int(getattr(config, "ZOBO_LOBBY_1000X_DOT_INDEX", 9))
    return int(getattr(config, "ZOBO_LOBBY_200X_DOT_INDEX", 7))


def _sleep_check(seconds: float, stop_event: threading.Event) -> bool:
    """Nghỉ có thể ngắt ngay lập tức khi stop_event được bật."""
    deadline = time.time() + max(0.0, float(seconds))
    while time.time() < deadline:
        if stop_event.is_set():
            return True
        time.sleep(min(0.02, max(0.005, deadline - time.time())))
    return stop_event.is_set()


def _warn_uipi_once(
    err_code: int,
    log_cb: Optional[Callable[[str], None]],
    uipi_warned_ref: Optional[list],
) -> None:
    """Cảnh báo đúng 1 lần khi Windows chặn PostMessageW do lệch quyền Admin (UIPI)."""
    if err_code != ERROR_ACCESS_DENIED or log_cb is None:
        return
    if uipi_warned_ref is None or not uipi_warned_ref:
        log_cb(
            "[Cảnh báo] Windows chặn click ngầm Win32 (ERROR_ACCESS_DENIED). "
            "Hãy chạy COC AutoMaster bằng 'Run as Administrator' cùng quyền với giả lập, "
            "hoặc chuyển Đọc ảnh sang 'Chạy ngầm (ADB)'."
        )
        if uipi_warned_ref is not None:
            uipi_warned_ref.append(True)


def _tap_point(
    click_mode: str,
    adb: ADBManager,
    vp: Tuple[int, int, int, int],
    rel_x: float,
    rel_y: float,
    desc: str = "",
    log_cb: Optional[Callable[[str], None]] = None,
    fast: bool = False,
    hwnd: Optional[int] = None,
    uipi_warned_ref: Optional[list] = None,
) -> bool:
    """Thực hiện chạm vào tọa độ tỉ lệ (rel_x, rel_y) bằng Win32 ngầm, chuột siêu tốc hoặc ADB."""
    vx, vy, vw, vh = vp
    rx = max(0.0, min(1.0, float(rel_x)))
    ry = max(0.0, min(1.0, float(rel_y)))
    sx = int(vx + vw * rx)
    sy = int(vy + vh * ry)

    if click_mode == "win32_bg":
        if hwnd:
            hold = random.uniform(0.014, 0.024) if fast else random.uniform(0.045, 0.065)
            jitter = int(getattr(config, "FISHING_WIN32_BG_JITTER_PX", 2))
            ok, err_code = post_background_click(
                hwnd,
                sx,
                sy,
                hold_sec=hold,
                jitter_px=jitter,
                expected_vp=vp,
            )
            if ok:
                if desc and log_cb:
                    log_cb(f"-> [Win32 Ngầm] {desc} ({sx}, {sy})")
                return True
            _warn_uipi_once(err_code, log_cb, uipi_warned_ref)
        return False

    if click_mode == "mouse" and user32 is not None:
        jx = sx + random.randint(-2, 2)
        jy = sy + random.randint(-2, 2)
        hold = random.uniform(0.014, 0.024) if fast else random.uniform(0.045, 0.065)
        user32.SetCursorPos(int(jx), int(jy))
        user32.mouse_event(0x0002, 0, 0, 0, 0)
        time.sleep(hold)
        user32.mouse_event(0x0004, 0, 0, 0, 0)
        if desc and log_cb:
            log_cb(f"-> [Chuột] {desc} ({jx}, {jy})")
        return True

    if adb is not None and adb.active_serial:
        screen_sz = adb.screen_size or (720, 1280)
        ax, ay = screen_to_android(sx, sy, vp, screen_sz)
        if desc and log_cb:
            log_cb(f"-> [ADB] {desc} (Android: {ax}, {ay})")
        adb.tap(ax, ay)
        return True

    return False


def _hold_point(
    click_mode: str,
    adb: ADBManager,
    vp: Tuple[int, int, int, int],
    rel_x: float,
    rel_y: float,
    hold_sec: float,
    stop_event: threading.Event,
    hwnd: Optional[int] = None,
    log_cb: Optional[Callable[[str], None]] = None,
    uipi_warned_ref: Optional[list] = None,
) -> bool:
    """Nhấn giữ liên tục tại tọa độ tỉ lệ (rel_x, rel_y) để bắn mượt ở 1× (tự nhả ngay khi bấm Dừng)."""
    vx, vy, vw, vh = vp
    rx = max(0.0, min(1.0, float(rel_x)))
    ry = max(0.0, min(1.0, float(rel_y)))
    sx = int(vx + vw * rx)
    sy = int(vy + vh * ry)
    duration = max(0.2, float(hold_sec))

    if click_mode == "win32_bg":
        if hwnd:
            jitter = int(getattr(config, "FISHING_WIN32_BG_JITTER_PX", 2))
            ok, err_code = post_background_hold(
                hwnd,
                sx,
                sy,
                hold_sec=duration,
                stop_event=stop_event,
                jitter_px=jitter,
                expected_vp=vp,
            )
            if ok:
                return True
            _warn_uipi_once(err_code, log_cb, uipi_warned_ref)
        if adb is not None and adb.active_serial:
            screen_sz = adb.screen_size or (720, 1280)
            ax, ay = screen_to_android(sx, sy, vp, screen_sz)
            adb.swipe(ax, ay, ax, ay, duration_ms=int(duration * 1000))
            return True
        return False

    if click_mode == "mouse" and user32 is not None:
        user32.SetCursorPos(int(sx), int(sy))
        user32.mouse_event(0x0002, 0, 0, 0, 0)  # LEFTDOWN
        try:
            deadline = time.time() + duration
            while time.time() < deadline:
                if stop_event.is_set():
                    break
                time.sleep(0.03)
        finally:
            user32.mouse_event(0x0004, 0, 0, 0, 0)  # Luôn nhả chuột an toàn
        return True

    if adb is not None and adb.active_serial:
        screen_sz = adb.screen_size or (720, 1280)
        ax, ay = screen_to_android(sx, sy, vp, screen_sz)
        adb.swipe(ax, ay, ax, ay, duration_ms=int(duration * 1000))
        return True

    return False


def _tap_pixel(
    click_mode: str,
    adb: ADBManager,
    vp: Tuple[int, int, int, int],
    px: int,
    py: int,
    desc: str = "",
    log_cb: Optional[Callable[[str], None]] = None,
    fast: bool = False,
    hwnd: Optional[int] = None,
    uipi_warned_ref: Optional[list] = None,
) -> bool:
    """Thực hiện chạm vào tọa độ pixel cục bộ trong khung viewport."""
    vx, vy, vw, vh = vp
    if vw <= 0 or vh <= 0:
        return False
    rel_x = max(0.0, min(1.0, float(px) / float(vw)))
    rel_y = max(0.0, min(1.0, float(py) / float(vh)))
    rel_x, rel_y = clamp_away_from_pedestals(rel_x, rel_y)
    return _tap_point(
        click_mode,
        adb,
        vp,
        rel_x,
        rel_y,
        desc=desc,
        log_cb=log_cb,
        fast=fast,
        hwnd=hwnd,
        uipi_warned_ref=uipi_warned_ref,
    )


def clamp_away_from_pedestals(rel_x: float, rel_y: float) -> Tuple[float, float]:
    """Đẩy tọa độ bắn ra khỏi 4 vùng bệ đứng người chơi để không bao giờ mở nhầm Profile."""
    rx = max(0.0, min(1.0, float(rel_x)))
    ry = max(0.0, min(1.0, float(rel_y)))
    zones = getattr(
        config,
        "ZOBO_PEDESTAL_EXCLUSION_ZONES",
        [
            (0.260, 0.140, 0.660, 0.345),
            (0.000, 0.425, 0.245, 0.640),
            (0.675, 0.425, 1.000, 0.640),
            (0.240, 0.685, 0.720, 0.895),
        ],
    )
    center_x, center_y = 0.460, 0.500
    for _ in range(2):
        inside = False
        for zx1, zy1, zx2, zy2 in zones:
            if zx1 <= rx <= zx2 and zy1 <= ry <= zy2:
                inside = True
                # Đẩy nhẹ về phía tâm sân (an toàn khỏi cả 4 bệ)
                if zx1 <= 0.01:
                    rx = zx2 + 0.015
                elif zx2 >= 0.99:
                    rx = zx1 - 0.015
                elif ry < center_y:
                    ry = zy2 + 0.015
                else:
                    ry = zy1 - 0.015
                break
        if not inside:
            break
    return max(0.05, min(0.95, rx)), max(0.10, min(0.90, ry))


def detect_profile_popup(frame: np.ndarray) -> bool:
    """Nhận diện Popup Profile người chơi (thẻ tím sáng + nền trắng lớn) hoặc Tooltip hết buff (x0) để tự đóng ngay."""
    if frame is None or frame.size == 0:
        return False
    # 1. Kiểm tra Tooltip hết buff (x0) — khung nền trắng lớn góc giữa-phải
    tip_roi, _, _ = crop_rel(
        frame,
        getattr(config, "ZOBO_BUFF_TOOLTIP_ROI_REL", (0.440, 0.460, 0.950, 0.710)),
    )
    if tip_roi is not None and tip_roi.size > 0:
        try:
            thsv = cv2.cvtColor(tip_roi, cv2.COLOR_BGR2HSV)
            t_white = float(
                np.count_nonzero((thsv[:, :, 1] < 18) & (thsv[:, :, 2] > 240))
            ) / float(tip_roi.shape[0] * tip_roi.shape[1])
            if t_white >= float(getattr(config, "ZOBO_BUFF_TOOLTIP_WHITE_MIN_RATIO", 0.250)):
                return True
        except cv2.error as exc:
            logger.warning(f"Lỗi nhận diện Tooltip hết buff Zobo: {exc}")

    # 2. Kiểm tra Popup Profile người chơi (thẻ tím sáng + nền trắng lớn)
    roi, _, _ = crop_rel(
        frame,
        getattr(config, "ZOBO_PROFILE_POPUP_ROI_REL", (0.050, 0.280, 0.850, 0.950)),
    )
    if roi is None or roi.size == 0:
        return False
    try:
        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        total = float(roi.shape[0] * roi.shape[1])
        purple_mask = cv2.inRange(
            hsv,
            np.array(getattr(config, "HSV_ZOBO_PROFILE_PURPLE_LOWER", [115, 90, 180]), dtype=np.uint8),
            np.array(getattr(config, "HSV_ZOBO_PROFILE_PURPLE_UPPER", [140, 195, 255]), dtype=np.uint8),
        )
        purple_r = float(np.count_nonzero(purple_mask)) / total
        white_r = float(np.count_nonzero((hsv[:, :, 1] < 15) & (hsv[:, :, 2] > 245))) / total
        return (
            purple_r >= float(getattr(config, "ZOBO_PROFILE_PURPLE_MIN_RATIO", 0.100))
            and white_r >= float(getattr(config, "ZOBO_PROFILE_WHITE_MIN_RATIO", 0.045))
        )
    except cv2.error as exc:
        logger.warning(f"Lỗi nhận diện Popup Profile Zobo: {exc}")
        return False


def crop_rel(
    frame: np.ndarray,
    rel_box: Tuple[float, float, float, float],
) -> Tuple[Optional[np.ndarray], int, int]:
    """Cắt vùng ảnh theo tọa độ tỉ lệ (x1, y1, x2, y2), đảm bảo an toàn biên."""
    if frame is None or frame.size == 0:
        return None, 0, 0
    fh, fw = frame.shape[:2]
    x1 = max(0, min(fw - 1, int(fw * rel_box[0])))
    y1 = max(0, min(fh - 1, int(fh * rel_box[1])))
    x2 = max(x1 + 1, min(fw, int(fw * rel_box[2])))
    y2 = max(y1 + 1, min(fh, int(fh * rel_box[3])))
    if x2 <= x1 or y2 <= y1:
        return None, 0, 0
    return frame[y1:y2, x1:x2], x1, y1


def _hsv_ratio(bgr_crop: Optional[np.ndarray], lower: List[int], upper: List[int]) -> float:
    """Tính tỉ lệ pixel thuộc dải màu HSV trong vùng ảnh."""
    if bgr_crop is None or bgr_crop.size == 0:
        return 0.0
    try:
        hsv = cv2.cvtColor(bgr_crop, cv2.COLOR_BGR2HSV)
        mask = cv2.inRange(
            hsv,
            np.array(lower, dtype=np.uint8),
            np.array(upper, dtype=np.uint8),
        )
        return float(np.count_nonzero(mask)) / float(mask.size)
    except cv2.error as exc:
        logger.warning(f"Lỗi tính tỉ lệ màu HSV Zobo: {exc}")
        return 0.0


def match_template_multiscale(
    roi: Optional[np.ndarray],
    tpl: Optional[np.ndarray],
    scales: List[float],
) -> Tuple[float, int, int, float]:
    """So khớp ảnh mẫu đa tỉ lệ an toàn kích thước; trả về (score, cx, cy, best_scale)."""
    if roi is None or roi.size == 0 or tpl is None or tpl.size == 0:
        return 0.0, 0, 0, 1.0
    rh, rw = roi.shape[:2]
    th0, tw0 = tpl.shape[:2]
    best_score = 0.0
    best_cx = 0
    best_cy = 0
    best_scale = 1.0

    for scale in scales:
        tw = max(5, int(tw0 * scale))
        th = max(5, int(th0 * scale))
        if th > rh or tw > rw:
            continue
        try:
            resized = cv2.resize(tpl, (tw, th), interpolation=cv2.INTER_AREA)
            res = cv2.matchTemplate(roi, resized, cv2.TM_CCOEFF_NORMED)
            _, max_val, _, max_loc = cv2.minMaxLoc(res)
            if float(max_val) > best_score:
                best_score = float(max_val)
                best_cx = int(max_loc[0] + tw // 2)
                best_cy = int(max_loc[1] + th // 2)
                best_scale = float(scale)
        except cv2.error as exc:
            logger.warning(f"Lỗi matchTemplate Zobo (scale={scale}): {exc}")
            continue
    return best_score, best_cx, best_cy, best_scale


def _zobo_vp_scale(frame_width: int) -> float:
    """Tính hệ số phóng đại theo chiều rộng viewport so với chuẩn 484px (hỗ trợ cả màn 2K/4K như VP 940x1550)."""
    ref_w = float(getattr(config, "ZOBO_REF_VIEWPORT_WIDTH", 484.0))
    if ref_w <= 1.0 or frame_width <= 0:
        return 1.0
    return max(0.55, min(3.0, float(frame_width) / ref_w))


def detect_lobby_arrow(frame: np.ndarray, side: str) -> Optional[Tuple[float, float]]:
    """Tự động tìm tâm nút mũi tên chuyển phòng (< hoặc >) ở Lobby để bấm chuẩn trên mọi tỉ lệ & độ phân giải."""
    if frame is None or frame.size == 0:
        return None
    fh, fw = frame.shape[:2]
    vp_s = _zobo_vp_scale(fw)
    rel = (
        getattr(config, "ZOBO_LOBBY_LEFT_ARROW_ROI_REL", (0.030, 0.545, 0.220, 0.650))
        if side == "left"
        else getattr(config, "ZOBO_LOBBY_RIGHT_ARROW_ROI_REL", (0.740, 0.545, 0.960, 0.650))
    )
    crop, ox, oy = crop_rel(frame, rel)
    if crop is None or crop.size == 0:
        return None
    try:
        hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
        white = ((hsv[:, :, 1] < 30) & (hsv[:, :, 2] > 230)).astype(np.uint8)
        num_l, _, stats, centroids = cv2.connectedComponentsWithStats(white)
        area_scale = vp_s * vp_s
        min_area = int(getattr(config, "ZOBO_LOBBY_ARROW_MIN_AREA", 80) * area_scale)
        max_area = int(getattr(config, "ZOBO_LOBBY_ARROW_MAX_AREA", 1800) * area_scale)
        min_bw, max_bw = max(5, int(8 * vp_s)), int(70 * vp_s)
        min_bh, max_bh = max(8, int(12 * vp_s)), int(80 * vp_s)
        best_pos: Optional[Tuple[float, float]] = None
        best_area = 0
        for idx in range(1, num_l):
            area = int(stats[idx, cv2.CC_STAT_AREA])
            bw = int(stats[idx, cv2.CC_STAT_WIDTH])
            bh = int(stats[idx, cv2.CC_STAT_HEIGHT])
            if (
                min_area <= area <= max_area
                and min_bw <= bw <= max_bw
                and min_bh <= bh <= max_bh
                and 0.35 <= (float(bw) / float(max(1, bh))) <= 1.25
            ):
                if area > best_area:
                    best_area = area
                    rx = max(0.02, min(0.98, float(ox + centroids[idx][0]) / float(fw)))
                    ry = max(0.10, min(0.90, float(oy + centroids[idx][1]) / float(fh)))
                    best_pos = (rx, ry)
        return best_pos
    except cv2.error as exc:
        logger.warning(f"Lỗi tìm mũi tên chuyển phòng Lobby ({side}): {exc}")
        return None


def detect_lobby_dots(frame: np.ndarray) -> Tuple[int, int]:
    """Đếm vị trí chấm vàng (0-based) và tổng số chấm phòng ở Lobby (hỗ trợ 8..10 phòng: 1×..1000×)."""
    if frame is None or frame.size == 0:
        return -1, 0
    vp_s = _zobo_vp_scale(frame.shape[1])
    dots_crop, _, _ = crop_rel(
        frame,
        getattr(config, "ZOBO_LOBBY_DOTS_REL", (0.180, 0.635, 0.820, 0.705)),
    )
    if dots_crop is None or dots_crop.size == 0:
        return -1, 0
    try:
        hsv = cv2.cvtColor(dots_crop, cv2.COLOR_BGR2HSV)
        mask = cv2.inRange(
            hsv,
            np.array(getattr(config, "HSV_ZOBO_PILL_1X_YELLOW_LOWER", [18, 120, 170]), dtype=np.uint8),
            np.array(getattr(config, "HSV_ZOBO_PILL_1X_YELLOW_UPPER", [36, 255, 255]), dtype=np.uint8),
        )
        ys, xs = np.where(mask > 0)
        min_px = int(getattr(config, "ZOBO_LOBBY_DOT_MIN_PX", 12))
        if xs.size < min_px:
            return -1, 0
        yx = float(np.mean(xs))
        yy = float(np.mean(ys))
        ch = dots_crop.shape[0]
        band_half = max(14, int(18 * vp_s))
        by1 = max(0, int(yy - band_half))
        by2 = min(ch, int(yy + band_half))
        dark_max = int(getattr(config, "ZOBO_LOBBY_DOT_DARK_VAL_MAX", 70))
        dark = (hsv[by1:by2, :, 2] < dark_max).astype(np.uint8)
        num_l, _, stats, centroids = cv2.connectedComponentsWithStats(dark)
        area_s = vp_s * vp_s
        min_d_area, max_d_area = max(15, int(20 * area_s)), int(1400 * area_s)
        min_d_bw, max_d_bw = max(5, int(6 * vp_s)), int(38 * vp_s)
        dot_xs: List[float] = []
        for idx in range(1, num_l):
            area = int(stats[idx, cv2.CC_STAT_AREA])
            bw = int(stats[idx, cv2.CC_STAT_WIDTH])
            bh = int(stats[idx, cv2.CC_STAT_HEIGHT])
            if (
                min_d_area <= area <= max_d_area
                and 0.55 <= (float(bw) / float(max(1, bh))) <= 1.75
                and min_d_bw <= bw <= max_d_bw
            ):
                dot_xs.append(float(centroids[idx][0]))
        dot_xs.sort()
        merge_px = float(getattr(config, "ZOBO_LOBBY_DOT_MERGE_PX", 10.0)) * vp_s
        merged: List[float] = []
        for dx in dot_xs:
            if not merged or abs(dx - merged[-1]) > merge_px:
                merged.append(dx)
        if len(merged) >= 4:
            left_cnt = sum(1 for dx in merged if dx < yx - merge_px)
            return left_cnt, len(merged)
    except cv2.error as exc:
        logger.warning(f"Lỗi đọc chấm chọn phòng Lobby Zobo: {exc}")
    return -1, 0


def detect_arena_tier(frame: np.ndarray, screen: str) -> str:
    """
    Phân biệt phòng 1× / 200× / 500× / 1000×:
    - Ở Lobby: đếm vị trí chấm vàng (0=1×, 7=200×, 8=500×, 9=1000×), chống lệch tỉ lệ/DPI/toolbar.
    - Ở Arena: kiểm tra màu HSV của nhãn hệ số ở góc trên (nhãn cầu vồng trả về '200x').
    """
    if frame is None or frame.size == 0:
        return "other"

    if screen == "lobby":
        dot_idx, dot_cnt = detect_lobby_dots(frame)
        if dot_idx >= 0 and dot_cnt >= 4:
            if dot_idx == 0:
                return "1x"
            if dot_idx == int(getattr(config, "ZOBO_LOBBY_200X_DOT_INDEX", 7)):
                return "200x"
            if dot_idx == int(getattr(config, "ZOBO_LOBBY_500X_DOT_INDEX", 8)):
                return "500x"
            if dot_idx == int(getattr(config, "ZOBO_LOBBY_1000X_DOT_INDEX", 9)):
                return "1000x"
            return "other"

        # Fallback khi ảnh quá mờ không tách đủ chấm tròn
        dots_crop, _, _ = crop_rel(
            frame,
            getattr(config, "ZOBO_LOBBY_DOTS_REL", (0.180, 0.635, 0.820, 0.705)),
        )
        if dots_crop is not None and dots_crop.size > 0:
            try:
                hsv = cv2.cvtColor(dots_crop, cv2.COLOR_BGR2HSV)
                mask = cv2.inRange(
                    hsv,
                    np.array(getattr(config, "HSV_ZOBO_PILL_1X_YELLOW_LOWER", [18, 120, 170]), dtype=np.uint8),
                    np.array(getattr(config, "HSV_ZOBO_PILL_1X_YELLOW_UPPER", [36, 255, 255]), dtype=np.uint8),
                )
                _, xs = np.where(mask > 0)
                if xs.size >= int(getattr(config, "ZOBO_LOBBY_DOT_MIN_PX", 12)):
                    dot_x_rel = float(np.mean(xs)) / float(dots_crop.shape[1])
                    if dot_x_rel <= float(getattr(config, "ZOBO_LOBBY_DOT_1X_MAX_X", 0.21)):
                        return "1x"
                    if dot_x_rel >= float(getattr(config, "ZOBO_LOBBY_DOT_200X_MIN_X", 0.84)):
                        return "200x"
                    return "other"
            except cv2.error as exc:
                logger.warning(f"Lỗi fallback đọc chấm chọn phòng Lobby Zobo: {exc}")

    pill_rel = (
        getattr(config, "ZOBO_ARENA_PILL_REL", (0.550, 0.015, 0.720, 0.065))
        if screen == "arena"
        else getattr(config, "ZOBO_LOBBY_PILL_REL", (0.580, 0.570, 0.790, 0.625))
    )
    pill_crop, _, _ = crop_rel(frame, pill_rel)
    if pill_crop is None or pill_crop.size == 0:
        return "other"

    yellow_ratio = _hsv_ratio(
        pill_crop,
        getattr(config, "HSV_ZOBO_PILL_1X_YELLOW_LOWER", [18, 120, 170]),
        getattr(config, "HSV_ZOBO_PILL_1X_YELLOW_UPPER", [36, 255, 255]),
    )
    cyan_ratio = _hsv_ratio(
        pill_crop,
        getattr(config, "HSV_ZOBO_PILL_200X_CYAN_LOWER", [80, 45, 160]),
        getattr(config, "HSV_ZOBO_PILL_200X_CYAN_UPPER", [135, 255, 255]),
    )

    cyan_min = float(getattr(config, "ZOBO_PILL_200X_CYAN_MIN_RATIO", 0.18))
    yellow_min = float(getattr(config, "ZOBO_PILL_1X_YELLOW_MIN_RATIO", 0.15))
    max_yellow_for_200x = float(getattr(config, "ZOBO_PILL_200X_MAX_YELLOW_RATIO", 0.08))

    # Kiểm tra nhãn vàng 1× trước vì nền xung quanh header có màu xanh lam
    if yellow_ratio >= yellow_min:
        return "1x"
    if cyan_ratio >= cyan_min and yellow_ratio <= max_yellow_for_200x:
        return "200x"
    return "other"


def _check_shaman_body_color_guard(frame: np.ndarray, cx: int, cy: int, radius: int) -> bool:
    """Kiểm tra màu xanh lá+tím của thân Shaman HOẶC vòng đỏ của bong bóng cảnh báo Boss quanh mặt nạ."""
    if frame is None or frame.size == 0:
        return False
    fh, fw = frame.shape[:2]
    x1 = max(0, int(cx - radius))
    y1 = max(0, int(cy - radius))
    x2 = min(fw, int(cx + radius))
    y2 = min(fh, int(cy + int(radius * 1.35)))
    if x2 <= x1 or y2 <= y1:
        return False
    patch = frame[y1:y2, x1:x2]
    green_r = _hsv_ratio(
        patch,
        getattr(config, "HSV_ZOBO_SHAMAN_GREEN_LOWER", [36, 90, 90]),
        getattr(config, "HSV_ZOBO_SHAMAN_GREEN_UPPER", [82, 255, 255]),
    )
    purple_r = _hsv_ratio(
        patch,
        getattr(config, "HSV_ZOBO_SHAMAN_PURPLE_LOWER", [125, 60, 70]),
        getattr(config, "HSV_ZOBO_SHAMAN_PURPLE_UPPER", [165, 255, 255]),
    )
    min_green = float(getattr(config, "ZOBO_SHAMAN_COLOR_GUARD_MIN_GREEN", 0.015))
    min_purple = float(getattr(config, "ZOBO_SHAMAN_COLOR_GUARD_MIN_PURPLE", 0.015))
    if green_r >= min_green and purple_r >= min_purple:
        return True

    # Trường hợp Shaman nằm trong bong bóng cảnh báo viền đỏ ở 4 góc (chưa lộ lá xanh)
    red_r1 = _hsv_ratio(patch, [0, 120, 120], [10, 255, 255])
    red_r2 = _hsv_ratio(patch, [168, 120, 120], [180, 255, 255])
    return (red_r1 + red_r2) >= float(getattr(config, "ZOBO_SHAMAN_RED_BUBBLE_MIN_RATIO", 0.080))


def detect_shaman_full(
    frame: np.ndarray,
    templates: Dict[str, np.ndarray],
) -> ShamanMatch:
    """
    Nhận diện Shaman kép (Dual Shaman Detector):
    - Detector A: Bong bóng cảnh báo đỏ chứa mặt nạ Shaman khi vừa xuất hiện.
    - Detector B: Mặt nạ gỗ + kiểm tra màu lá xanh/tím (2 chiều trái/phải, khóa ngưỡng Boss scale)
      khi Shaman đã có sẵn trong sân không còn bong bóng.
    """
    if frame is None or frame.size == 0:
        return ShamanMatch()

    scan_rel = getattr(config, "ZOBO_ARENA_SCAN_REL", (0.005, 0.200, 0.995, 0.810))
    scan_crop, ox, oy = crop_rel(frame, scan_rel)
    if scan_crop is None or scan_crop.size == 0:
        return ShamanMatch()

    vp_s = _zobo_vp_scale(frame.shape[1])

    # Detector A: Full Shaman icon / red spawn alert bubble
    shaman_tpl = templates.get("shaman")
    bubble_thresh = float(getattr(config, "ZOBO_SHAMAN_BUBBLE_THRESHOLD", 0.52))
    scales_a = [s * vp_s for s in getattr(config, "ZOBO_SHAMAN_SCALES", [0.50, 0.62, 0.76, 0.90, 1.06])]
    best_raw_score = 0.0
    if shaman_tpl is not None and shaman_tpl.size > 0:
        sc_a, cx_a, cy_a, best_s = match_template_multiscale(scan_crop, shaman_tpl, scales_a)
        best_raw_score = max(best_raw_score, sc_a)
        if sc_a >= bubble_thresh:
            return ShamanMatch(
                found=True,
                cx=int(ox + cx_a),
                cy=int(oy + cy_a),
                score=sc_a,
                scale=best_s,
                source="bubble",
            )

    # Detector B: Tight wooden mask (normal + horizontal flip) + green AND purple body color guard
    mask_tpl = templates.get("shaman_mask")
    sprite_thresh = float(getattr(config, "ZOBO_SHAMAN_SPRITE_THRESHOLD", 0.58))
    scales_b = [s * vp_s for s in getattr(config, "ZOBO_SHAMAN_SPRITE_SCALES", [0.48, 0.58, 0.70, 0.84])]
    if mask_tpl is not None and mask_tpl.size > 0:
        candidates: List[Tuple[str, np.ndarray]] = [
            ("sprite", mask_tpl),
            ("sprite_flip", cv2.flip(mask_tpl, 1)),
        ]
        best_match = ShamanMatch()
        for src_name, cand_tpl in candidates:
            sc_b, cx_b, cy_b, best_s = match_template_multiscale(scan_crop, cand_tpl, scales_b)
            best_raw_score = max(best_raw_score, sc_b)
            if sc_b >= sprite_thresh and sc_b > best_match.score:
                abs_cx = int(ox + cx_b)
                abs_cy = int(oy + cy_b)
                guard_radius = max(28, int(mask_tpl.shape[1] * best_s * 1.40))
                if sc_b >= 0.70 or _check_shaman_body_color_guard(frame, abs_cx, abs_cy, guard_radius):
                    best_match = ShamanMatch(
                        found=True,
                        cx=abs_cx,
                        cy=abs_cy,
                        score=sc_b,
                        scale=best_s,
                        source=src_name,
                    )
        if best_match.found:
            return best_match

    return ShamanMatch(found=False, score=best_raw_score, source="none")


def _check_hitflash_red_guard(
    bgr_img: np.ndarray,
    cx: int,
    cy: int,
    radius: int,
) -> bool:
    """Xác nhận vùng khớp đang nháy đỏ chói do dính đạn (hit-flash), tránh nhầm sàn xám khi Shaman đã chết."""
    if bgr_img is None or bgr_img.size == 0:
        return False
    fh, fw = bgr_img.shape[:2]
    x1 = max(0, cx - radius)
    y1 = max(0, cy - radius)
    x2 = min(fw, cx + radius)
    y2 = min(fh, cy + radius)
    if x2 <= x1 or y2 <= y1:
        return False
    patch = bgr_img[y1:y2, x1:x2]
    try:
        hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
        min_sat = int(getattr(config, "ZOBO_SHAMAN_HITFLASH_RED_MIN_SAT", 170))
        min_val = int(getattr(config, "ZOBO_SHAMAN_HITFLASH_RED_MIN_VAL", 130))
        red_mask = (
            ((hsv[:, :, 0] <= 10) | (hsv[:, :, 0] >= 170))
            & (hsv[:, :, 1] >= min_sat)
            & (hsv[:, :, 2] >= min_val)
        )
        red_ratio = float(np.count_nonzero(red_mask)) / float(red_mask.size)
        min_red = float(getattr(config, "ZOBO_SHAMAN_HITFLASH_RED_MIN_RATIO", 0.12))
        return red_ratio >= min_red
    except cv2.error as exc:
        logger.warning(f"Lỗi kiểm tra hit-flash đỏ Shaman: {exc}")
        return False


def track_shaman_local_roi(
    roi_bgr: Optional[np.ndarray],
    roi_left: int,
    roi_top: int,
    templates: Dict[str, np.ndarray],
    locked_scale: float,
    vp_scale: float = 1.0,
) -> ShamanMatch:
    """Quét nhanh (~5-8ms) trên vùng ROI cục bộ quanh Shaman (hỗ trợ cả lúc Shaman nháy đỏ dính đạn)."""
    if roi_bgr is None or roi_bgr.size == 0:
        return ShamanMatch()
    shaman_tpl = templates.get("shaman")
    mask_tpl = templates.get("shaman_mask")
    track_thresh = float(getattr(config, "ZOBO_SHAMAN_TRACK_THRESHOLD", 0.52))
    # Quét tỉ lệ đã khóa + 2 tỉ lệ thân Shaman phổ biến (tự scale theo VP) để không trượt khi bong bóng đỏ biến mất
    track_scales = sorted(set([round(locked_scale, 2), round(0.48 * vp_scale, 2), round(0.58 * vp_scale, 2)]))

    best = ShamanMatch()
    if mask_tpl is not None and mask_tpl.size > 0:
        for cand_tpl in (mask_tpl, cv2.flip(mask_tpl, 1)):
            sc, cx, cy, used_s = match_template_multiscale(roi_bgr, cand_tpl, track_scales)
            if sc >= track_thresh and sc > best.score:
                guard_r = max(26, int(mask_tpl.shape[1] * used_s * 1.40))
                if sc >= 0.65 or _check_shaman_body_color_guard(roi_bgr, cx, cy, guard_r):
                    best = ShamanMatch(
                        found=True,
                        cx=int(roi_left + cx),
                        cy=int(roi_top + cy),
                        score=sc,
                        scale=used_s,
                        source="local_roi",
                    )
    if not best.found and shaman_tpl is not None and shaman_tpl.size > 0:
        sc, cx, cy, used_s = match_template_multiscale(roi_bgr, shaman_tpl, track_scales)
        if sc >= track_thresh:
            best = ShamanMatch(
                found=True,
                cx=int(roi_left + cx),
                cy=int(roi_top + cy),
                score=sc,
                scale=used_s,
                source="local_roi",
            )
    # Fallback theo kênh đỏ (R-channel) cho trạng thái Boss nháy đỏ rực khi đang bị bắn liên tục
    if not best.found and mask_tpl is not None and mask_tpl.size > 0 and roi_bgr.ndim == 3:
        hitflash_thresh = float(getattr(config, "ZOBO_SHAMAN_HITFLASH_TRACK_THRESHOLD", 0.62))
        try:
            roi_red = roi_bgr[:, :, 2]
            mask_gray = cv2.cvtColor(mask_tpl, cv2.COLOR_BGR2GRAY)
            for cand_gray in (mask_gray, cv2.flip(mask_gray, 1)):
                sc, cx, cy, used_s = match_template_multiscale(roi_red, cand_gray, track_scales)
                if sc >= hitflash_thresh and sc > best.score:
                    guard_r = max(24, int(mask_tpl.shape[1] * used_s * 1.25))
                    if _check_hitflash_red_guard(roi_bgr, cx, cy, guard_r):
                        best = ShamanMatch(
                            found=True,
                            cx=int(roi_left + cx),
                            cy=int(roi_top + cy),
                            score=sc,
                            scale=used_s,
                            source="local_roi_hitflash",
                        )
        except cv2.error as exc:
            logger.warning(f"Lỗi bám dấu hit-flash Shaman: {exc}")
    return best


def _is_buff_icon_saturated(roi: Optional[np.ndarray]) -> bool:
    """Kiểm tra nút buff còn sáng màu (còn lượt) hay đã xám/tối (hết lượt)."""
    if roi is None or roi.size == 0:
        return False
    try:
        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        mean_sat = float(np.mean(hsv[:, :, 1]))
        min_sat = float(getattr(config, "ZOBO_BUFF_AVAILABLE_MIN_SAT", 55.0))
        return mean_sat >= min_sat
    except cv2.error:
        return False


def detect_densest_zobo_target(
    frame: np.ndarray,
) -> Optional[Tuple[float, float, float]]:
    """
    Tìm tâm cụm quái Zobo đông nhất trong lòng sàn đấu an toàn (tránh 4 bệ người chơi).
    Trả về (rel_x, rel_y, density) nếu mật độ >= ZOBO_FARM_MIN_CLUSTER_DENSITY, ngược lại trả về None (sân trống).
    """
    if frame is None or frame.size == 0:
        return None
    fh, fw = frame.shape[:2]
    floor_rel = getattr(config, "ZOBO_FARM_FLOOR_REL", (0.220, 0.340, 0.720, 0.670))
    floor_crop, ox, oy = crop_rel(frame, floor_rel)
    if floor_crop is None or floor_crop.size == 0:
        return None
    try:
        hsv = cv2.cvtColor(floor_crop, cv2.COLOR_BGR2HSV)
        min_sat = int(getattr(config, "ZOBO_FARM_ZOBO_MIN_SAT", 55))
        max_val = int(getattr(config, "ZOBO_FARM_ZOBO_MAX_VAL", 95))
        zobo_mask = ((hsv[:, :, 1] >= min_sat) | (hsv[:, :, 2] <= max_val)).astype(np.float32)

        ch, cw = zobo_mask.shape[:2]
        blur_k = max(5, min(int(getattr(config, "ZOBO_FARM_CLUSTER_BLUR_PX", 55)), min(ch, cw)))
        density_map = cv2.blur(zobo_mask, (blur_k, blur_k))
        _, max_density, _, max_loc = cv2.minMaxLoc(density_map)

        min_density = float(getattr(config, "ZOBO_FARM_MIN_CLUSTER_DENSITY", 0.14))
        if float(max_density) < min_density:
            return None

        rel_x = max(0.0, min(1.0, float(ox + max_loc[0]) / float(fw)))
        rel_y = max(0.0, min(1.0, float(oy + max_loc[1]) / float(fh)))
        return rel_x, rel_y, float(max_density)
    except cv2.error as exc:
        logger.warning(f"Lỗi tìm cụm quái Zobo 1×: {exc}")
        return None


def analyze_zobo_frame(
    frame: np.ndarray,
    templates: Dict[str, np.ndarray],
    scan_shaman: bool = True,
) -> ZoboFrameObservation:
    """Phân tích một khung hình đầy đủ để nhận diện Lobby / Arena, hệ số phòng, Buff và Shaman."""
    obs = ZoboFrameObservation()
    if frame is None or frame.size == 0:
        return obs

    fh, fw = frame.shape[:2]
    vp_s = _zobo_vp_scale(fw)
    buff_scales = [s * vp_s for s in getattr(config, "ZOBO_BUFF_SCALES", [0.55, 0.66, 0.78, 0.92, 1.08])]
    lockon_roi, lx_off, ly_off = crop_rel(frame, getattr(config, "ZOBO_LOCKON_ROI_REL", (0.810, 0.765, 0.990, 0.895)))
    enrage_roi, ex_off, ey_off = crop_rel(frame, getattr(config, "ZOBO_ENRAGE_ROI_REL", (0.810, 0.660, 0.990, 0.790)))

    lockon_tpl = templates.get("lockon")
    enrage_tpl = templates.get("enrage")

    lockon_score, lcx, lcy, _ = match_template_multiscale(lockon_roi, lockon_tpl, buff_scales)
    enrage_score, ecx, ecy, _ = match_template_multiscale(enrage_roi, enrage_tpl, buff_scales)
    obs.lockon_score = lockon_score
    obs.enrage_score = enrage_score

    lockon_thresh = float(getattr(config, "ZOBO_LOCKON_MATCH_THRESHOLD", 0.56))
    enrage_thresh = float(getattr(config, "ZOBO_ENRAGE_MATCH_THRESHOLD", 0.52))
    if lockon_score >= lockon_thresh and fw > 0 and fh > 0:
        obs.lockon_pos = (float(lx_off + lcx) / float(fw), float(ly_off + lcy) / float(fh))
    if enrage_score >= enrage_thresh and fw > 0 and fh > 0:
        obs.enrage_pos = (float(ex_off + ecx) / float(fw), float(ey_off + ecy) / float(fh))

    # 1. Kiểm tra nút vàng lớn "Bắt Đầu Ngay" ở đáy Lobby trước để tránh nhầm
    start_crop, _, _ = crop_rel(
        frame,
        getattr(config, "ZOBO_LOBBY_START_BTN_REL", (0.200, 0.900, 0.880, 0.985)),
    )
    yellow_ratio = _hsv_ratio(
        start_crop,
        getattr(config, "HSV_ZOBO_LOBBY_YELLOW_LOWER", [18, 130, 170]),
        getattr(config, "HSV_ZOBO_LOBBY_YELLOW_UPPER", [36, 255, 255]),
    )
    is_lobby_yellow = yellow_ratio >= float(getattr(config, "ZOBO_LOBBY_YELLOW_MIN_RATIO", 0.35))

    # 2. Xác định Arena (khớp icon Buff HOẶC khớp thanh đáy tối có nút X trắng + nhãn phòng góc trên
    #    để không bị mất nhận diện khi cả 2 buff đang đếm ngược ⏳ 00:15)
    is_arena_by_buff = lockon_score >= lockon_thresh or enrage_score >= enrage_thresh
    is_arena_by_hud = False
    if not is_arena_by_buff and not is_lobby_yellow:
        x_crop, _, _ = crop_rel(
            frame,
            getattr(config, "ZOBO_ARENA_X_ROI_REL", (0.420, 0.910, 0.580, 0.985)),
        )
        if x_crop is not None and x_crop.size > 0:
            try:
                xhsv = cv2.cvtColor(x_crop, cv2.COLOR_BGR2HSV)
                total_px = float(x_crop.shape[0] * x_crop.shape[1])
                dark_r = float(np.count_nonzero(xhsv[:, :, 2] < 70)) / total_px
                white_r = float(
                    np.count_nonzero((xhsv[:, :, 1] < 45) & (xhsv[:, :, 2] > 195))
                ) / total_px
                if (
                    dark_r >= float(getattr(config, "ZOBO_ARENA_X_DARK_MIN_RATIO", 0.55))
                    and white_r >= float(getattr(config, "ZOBO_ARENA_X_WHITE_MIN_RATIO", 0.03))
                    and detect_arena_tier(frame, "arena") in ("1x", "200x")
                ):
                    is_arena_by_hud = True
            except cv2.error as exc:
                logger.warning(f"Lỗi kiểm tra nút X đáy Arena Zobo: {exc}")

    if is_arena_by_buff or is_arena_by_hud:
        obs.screen = "arena"
        obs.arena_tier = detect_arena_tier(frame, "arena")
        obs.lockon_available = (lockon_score >= lockon_thresh) and _is_buff_icon_saturated(lockon_roi)
        obs.enrage_available = (enrage_score >= enrage_thresh) and _is_buff_icon_saturated(enrage_roi)
        obs.profile_popup_open = detect_profile_popup(frame)
        if scan_shaman and obs.arena_tier == "200x" and not obs.profile_popup_open:
            obs.shaman = detect_shaman_full(frame, templates)
        return obs

    # Nếu Popup Profile (bệ phải/trái) che mất cả nút X đáy lẫn nút buff -> vẫn bắt & đóng ngay!
    if not is_lobby_yellow and detect_profile_popup(frame):
        obs.screen = "arena"
        obs.arena_tier = detect_arena_tier(frame, "arena")
        obs.profile_popup_open = True
        return obs

    if is_lobby_yellow:
        obs.screen = "lobby"
        obs.lobby_dot_index, obs.lobby_dot_count = detect_lobby_dots(frame)
        obs.arena_tier = detect_arena_tier(frame, "lobby")
        return obs

    obs.screen = "unknown"
    return obs


def _target_tier_for_state(state: ZoboRunState) -> str:
    """Trả về loại phòng mục tiêu ('1x', '200x', '500x', '1000x') theo chế độ hiện tại."""
    if state.submode == "farm_1x":
        return "1x"
    if state.submode == "hunt_500x":
        return "500x"
    if state.submode == "hunt_1000x":
        return "1000x"
    if state.submode == "auto_full":
        return "1x" if state.auto_goal == "farm_1x" else "200x"
    return "200x"


def decide_zobo_action(
    obs: ZoboFrameObservation,
    state: ZoboRunState,
    now: float,
) -> Tuple[str, str]:
    """
    Hàm ra quyết định thuần logic (FSM) — dễ kiểm thử offline 100% mọi kịch bản an toàn.
    Trả về (action, reason).
    """
    # 0. Màn hình không xác định -> Tuyệt đối không tap mù
    if obs.screen == "unknown":
        if state.unknown_since <= 0.0:
            state.unknown_since = now
        pause_sec = float(getattr(config, "ZOBO_UNKNOWN_SCREEN_PAUSE_SEC", 3.0))
        if (now - state.unknown_since) >= pause_sec:
            return "SAFE_PAUSE", "Không nhận diện được màn hình Zobo > 3s -> Tạm dừng an toàn"
        return "WAIT", "Đang chờ tải màn hình Zobo..."

    state.unknown_since = 0.0
    target_tier = _target_tier_for_state(state)

    # 1. Đang ở LOBBY
    if obs.screen == "lobby":
        state.reset_arena_tracking()
        if obs.arena_tier != target_tier:
            if target_tier == "1x":
                return "LOBBY_SWITCH_TO_1X", f"Đang ở Lobby ({obs.arena_tier}) -> Chuyển về phòng 1×"
            target_idx = _tier_to_dot_index(target_tier)
            if obs.lobby_dot_index >= 0 and obs.lobby_dot_count >= 4:
                if target_idx >= obs.lobby_dot_count:
                    return (
                        "SAFE_PAUSE",
                        f"Acc chưa mở khóa phòng {target_tier} (chỉ có {obs.lobby_dot_count} phòng) -> Tạm dừng an toàn!",
                    )
                if obs.lobby_dot_index > target_idx:
                    return (
                        "LOBBY_SWITCH_LEFT",
                        f"Đang ở Lobby ({obs.arena_tier}) -> Lùi trái (<) về phòng {target_tier}",
                    )
                return (
                    "LOBBY_SWITCH_RIGHT",
                    f"Đang ở Lobby ({obs.arena_tier}) -> Tiến phải (>) sang phòng {target_tier}",
                )
            return "LOBBY_SWITCH_TO_200X", f"Đang ở Lobby ({obs.arena_tier}) -> Chuyển sang phòng {target_tier}"
        return "LOBBY_START", f"Lobby đúng phòng {target_tier} -> Bấm Bắt Đầu Ngay"

    # 2. Đang ở ARENA — Nếu lỡ mở Popup Profile người chơi -> đóng ngay lập tức
    if obs.profile_popup_open:
        return "DISMISS_PROFILE_POPUP", "Phát hiện Popup Profile người chơi -> Tự đóng ngay"

    # Kiểm tra đúng loại phòng trước khi cho phép làm bất cứ gì
    # Lưu ý: 200× / 500× / 1000× trong Arena đều dùng chung nhãn cầu vồng ('200x')
    high_tiers = ("200x", "500x", "1000x")
    arena_matches_target = (
        obs.arena_tier == target_tier
        or (target_tier in high_tiers and obs.arena_tier in high_tiers)
    )
    if not arena_matches_target:
        state.reset_arena_tracking()
        return "EXIT_ARENA", f"Sai phòng ({obs.arena_tier} != {target_tier}) -> Thoát ngay về Lobby"

    # 3. CHẾ ĐỘ FARM BUFF 1× (hoặc pha farm_1x của auto_full)
    if target_tier == "1x":
        if state.phase != "FARMING":
            state.phase = "FARMING"
            state.farm_start_time = now
        if state.submode == "auto_full":
            elapsed_farm = now - state.farm_start_time
            if elapsed_farm >= state.farm_duration_sec:
                state.auto_goal = "hunt_200x"
                state.reset_arena_tracking()
                return "EXIT_ARENA", f"Đã farm 1× đủ {int(elapsed_farm)}s -> Thoát để chuyển sang 200×"
        return "FARM_1X_TICK", "Farm Buff 1× (Bắn sân + Cuồng Nộ, không bấm Khóa Mục Tiêu)"

    # 4. CHẾ ĐỘ SĂN SHAMAN 200× / 500× / 1000× / DRY-RUN 200×
    hunt_mult = _get_hunt_multiplier(state.submode)
    # 4a. Đang trong pha chiến đấu với Shaman (MONITOR_FIGHT)
    if state.phase == "FIGHTING":
        elapsed_fire = now - state.fight_start_time
        # Lớp ngắt 1: Chạm giới hạn thời gian bắn tối đa
        if elapsed_fire >= state.max_fire_sec:
            est_coins = estimate_zobo_coins_spent(elapsed_fire, state.use_enrage_200x, multiplier=hunt_mult)
            state.reset_arena_tracking()
            return (
                "EXIT_ARENA",
                f"Thoát Shaman sau {elapsed_fire:.1f}s (~{est_coins / 1000.0:.1f}K xu) · Hết thời gian tối đa ({state.max_fire_sec:.1f}s)",
            )

        # Lớp ngắt 2: Shaman biến mất / chết / bị KS (chỉ kích hoạt sau 1.0s đầu và mất dấu liên tục >= 0.95s)
        if obs.shaman.found:
            state.missing_frames = 0
            state.missing_since = 0.0
            state.last_shaman_pos = (obs.shaman.cx, obs.shaman.cy)
            state.last_shaman_scale = obs.shaman.scale
            return "KEEP_FIRING_SHAMAN", f"Đang bắn Shaman ({elapsed_fire:.2f}s / {state.max_fire_sec:.1f}s)"

        min_grace = float(getattr(config, "ZOBO_MIN_FIGHT_BEFORE_KS_CHECK_SEC", 1.00))
        if elapsed_fire < min_grace:
            return "KEEP_FIRING_SHAMAN", f"Đang khóa bắn Shaman ({elapsed_fire:.2f}s)..."

        state.missing_frames += 1
        if state.missing_since <= 0.0:
            state.missing_since = now
        miss_limit = int(getattr(config, "ZOBO_MISSING_FRAMES_TO_EXIT", 2))
        miss_sec = float(getattr(config, "ZOBO_SHAMAN_MISSING_EXIT_SEC", 0.75))
        if state.missing_frames >= miss_limit and (now - state.missing_since) >= miss_sec:
            est_coins = estimate_zobo_coins_spent(elapsed_fire, state.use_enrage_200x, multiplier=hunt_mult)
            state.reset_arena_tracking()
            return (
                "EXIT_ARENA",
                f"Thoát Shaman sau {elapsed_fire:.1f}s (~{est_coins / 1000.0:.1f}K xu) · Shaman chết / bị KS!",
            )
        return "KEEP_FIRING_SHAMAN", f"Tạm mất dấu Shaman ({now - state.missing_since:.2f}s/{miss_sec:.2f}s)"

    # 4b. Kiểm tra nếu auto_full hết Lock On -> chuyển mục tiêu về 1× farm trước
    if state.submode == "auto_full" and not obs.lockon_available:
        state.auto_goal = "farm_1x"
        state.reset_arena_tracking()
        return "EXIT_ARENA", "Hết Khóa Mục Tiêu ở 200× -> Thoát về Lobby để farm 1×"

    # 4c. Pha quét tìm Shaman (SCAN_SHAMAN — 0 xu)
    if state.phase != "SCANNING":
        state.phase = "SCANNING"
        state.scan_start_time = now
        state.shaman_confirm_count = 0

    confirm_needed = int(getattr(config, "ZOBO_CONFIRM_FRAMES", 2))
    if obs.shaman.found:
        state.shaman_confirm_count += 1
        state.last_shaman_pos = (obs.shaman.cx, obs.shaman.cy)
        state.last_shaman_scale = obs.shaman.scale
        if state.shaman_confirm_count >= confirm_needed:
            state.shaman_found_count += 1
            if state.submode == "dry_run":
                state.reset_arena_tracking()
                return (
                    "EXIT_ARENA",
                    f"[DRY-RUN 0 XU] Đã thấy Shaman ({obs.shaman.source}, score={obs.shaman.score:.2f}) -> Thoát!",
                )
            state.phase = "FIGHTING"
            state.fight_start_time = now
            state.missing_frames = 0
            state.shaman_fights_count += 1
            return (
                "ACTIVATE_AND_FIRE_SHAMAN",
                f"Xác nhận Shaman ({obs.shaman.source}, score={obs.shaman.score:.2f}) -> Bật buff & Bắn!",
            )
        return "WAIT", f"Phát hiện Shaman ({state.shaman_confirm_count}/{confirm_needed}), đang xác nhận..."

    scan_limit = float(getattr(config, "ZOBO_SCAN_DURATION_SEC", 0.85))
    if (now - state.scan_start_time) >= scan_limit:
        state.reset_arena_tracking()
        score_hint = f" (max={obs.shaman.score:.2f})" if state.submode == "dry_run" else ""
        return "EXIT_ARENA", f"Không thấy Shaman sau {scan_limit:.2f}s{score_hint} -> Thoát ngay (0 xu)"

    return "WAIT", f"Đang quét tìm Shaman trong {target_tier} (0 xu)..."


def run_zobo_loop(
    adb: ADBManager,
    get_vp_func: Callable[[], Optional[Tuple[int, int, int, int]]],
    stop_event: threading.Event,
    log_cb: Callable[[str], None],
    capture_mode: str = "mss",
    click_mode: str = "adb",
    submode: str = "farm_1x",
    max_fire_sec: Optional[float] = None,
    use_enrage_200x: Optional[bool] = None,
    use_enrage_1x: Optional[bool] = None,
    get_hwnd_func: Optional[Callable[[], Optional[int]]] = None,
) -> None:
    """Vòng lặp chạy chính của Auto Zobo Shooter (hỗ trợ MSS + Win32 Ngầm & ADB chạy ngầm)."""
    templates = load_zobo_templates()
    if not templates:
        log_cb("Lỗi: Không tải được template Zobo Shooter từ assets.py!")
        return

    fire_cap = float(
        getattr(config, "ZOBO_DEFAULT_MAX_FIRE_SEC", 7.0)
        if max_fire_sec is None
        else max_fire_sec
    )
    enrage_1x = bool(
        getattr(config, "ZOBO_USE_ENRAGE_IN_1X", True)
        if use_enrage_1x is None
        else use_enrage_1x
    )
    enrage_200x = bool(
        getattr(config, "ZOBO_USE_ENRAGE_IN_200X_DEFAULT", True)
        if use_enrage_200x is None
        else use_enrage_200x
    )

    state = ZoboRunState(
        submode=submode,
        use_enrage_1x=enrage_1x,
        use_enrage_200x=enrage_200x,
        max_fire_sec=fire_cap,
        farm_duration_sec=float(getattr(config, "ZOBO_FARM_1X_DURATION_SEC", 180.0)),
        auto_goal="hunt_200x",
    )

    sct = create_capture_session(adb, capture_mode=capture_mode)
    vp_getter = make_adb_viewport_getter(sct, adb) if capture_mode == "adb" else get_vp_func
    eff_click = "adb" if capture_mode == "adb" else click_mode
    uipi_warned_ref: list = []
    win32_exit_streak = 0

    mode_names = {
        "dry_run": "Test 200× (0 xu)",
        "farm_1x": "Farm Buff 1×",
        "hunt_200x": "Săn Shaman 200×",
        "hunt_500x": "Săn Shaman 500×",
        "hunt_1000x": "Săn Shaman 1000×",
        "auto_full": "Auto Đầy Đủ (1× ↔ 200×)",
    }
    click_labels = {
        "win32_bg": "Win32 Ngầm",
        "mouse": "Chuột",
        "adb": "ADB",
    }
    hunt_mult = _get_hunt_multiplier(submode)
    is_hunt_mode = submode in ("hunt_200x", "hunt_500x", "hunt_1000x")
    enrage_label = "Tự bật" if (enrage_1x if submode == "farm_1x" else enrage_200x) else "Tắt"
    extra_info = f" | Bắn tối đa: {fire_cap:.1f}s" if is_hunt_mode else ""
    log_cb(
        f"Bắt đầu Auto Zobo [{mode_names.get(submode, submode)}] | "
        f"Đọc ảnh: {capture_mode.upper()} | Thao tác: {click_labels.get(eff_click, eff_click)} | "
        f"Cuồng Nộ: {enrage_label}{extra_info}"
    )

    last_log_reason = ""
    local_half = int(getattr(config, "ZOBO_LOCAL_ROI_HALF_PX", 120))
    poll_fight = float(
        getattr(config, "ZOBO_MONITOR_POLL_INTERVAL_MSS", 0.015)
        if capture_mode == "mss"
        else getattr(config, "ZOBO_MONITOR_POLL_INTERVAL_ADB", 0.080)
    )

    try:
        while not stop_event.is_set():
            vp = vp_getter()
            if vp is None:
                log_cb("Chưa tìm thấy khung hình giả lập, chờ 1s...")
                if _sleep_check(1.0, stop_event):
                    break
                continue

            vx, vy, vw, vh = vp
            cur_hwnd = get_hwnd_func() if get_hwnd_func is not None else None
            now = time.time()

            def _z_tap(
                rx: float,
                ry: float,
                desc: str = "",
                cb: Optional[Callable[[str], None]] = log_cb,
                fast: bool = False,
            ) -> bool:
                return _tap_point(
                    eff_click,
                    adb,
                    vp,
                    rx,
                    ry,
                    desc=desc,
                    log_cb=cb,
                    fast=fast,
                    hwnd=cur_hwnd,
                    uipi_warned_ref=uipi_warned_ref,
                )

            def _z_tap_px(px: int, py: int, desc: str = "", fast: bool = False) -> bool:
                return _tap_pixel(
                    eff_click,
                    adb,
                    vp,
                    px,
                    py,
                    desc=desc,
                    log_cb=log_cb,
                    fast=fast,
                    hwnd=cur_hwnd,
                    uipi_warned_ref=uipi_warned_ref,
                )

            def _z_exit_arena(desc: str, force_fallback: bool = False) -> None:
                exit_x = float(getattr(config, "ZOBO_ARENA_EXIT_X", 0.500))
                exit_y = float(getattr(config, "ZOBO_ARENA_EXIT_Y", 0.950))
                if not force_fallback:
                    ok = _z_tap(exit_x, exit_y, desc=desc, cb=log_cb, fast=True)
                    if ok or eff_click != "win32_bg":
                        return
                # Cơ chế an toàn cắt lỗ xu: nếu win32_bg thất bại khi thoát phòng -> fallback ADB hoặc Chuột ngay
                fb_mode = "adb" if (adb is not None and adb.active_serial) else "mouse"
                log_cb(f"[An toàn xu] Win32 Ngầm thoát phòng không phản hồi -> Fallback sang {fb_mode.upper()}!")
                _tap_point(fb_mode, adb, vp, exit_x, exit_y, desc=f"{desc} (Fallback)", log_cb=log_cb, fast=True)

            # Tối ưu siêu tốc: khi đang bắn Shaman ở MSS -> chỉ chụp Local ROI quanh Shaman (~15-30ms)
            if (
                state.phase == "FIGHTING"
                and capture_mode == "mss"
                and state.last_shaman_pos is not None
            ):
                elapsed_fire = now - state.fight_start_time
                if elapsed_fire >= state.max_fire_sec:
                    est_coins = estimate_zobo_coins_spent(elapsed_fire, state.use_enrage_200x, multiplier=hunt_mult)
                    log_cb(
                        f"Thoát Shaman sau {elapsed_fire:.1f}s (~{est_coins / 1000.0:.1f}K xu) · Hết thời gian tối đa!"
                    )
                    _z_exit_arena("Thoát Arena (Hết giờ)")
                    state.reset_arena_tracking()
                    _sleep_check(float(getattr(config, "ZOBO_EXIT_WAIT_SEC", 0.55)), stop_event)
                    continue

                vp_s = _zobo_vp_scale(vw)
                eff_local_half = max(60, int(local_half * vp_s))
                lx, ly = state.last_shaman_pos
                rx1 = max(0, lx - eff_local_half)
                ry1 = max(0, ly - eff_local_half)
                rx2 = min(vw, lx + eff_local_half)
                ry2 = min(vh, ly + eff_local_half)
                roi_reg = {
                    "left": int(vx + rx1),
                    "top": int(vy + ry1),
                    "width": max(10, int(rx2 - rx1)),
                    "height": max(10, int(ry2 - ry1)),
                }
                roi_bgr = safe_grab(sct, roi_reg)
                local_match = track_shaman_local_roi(
                    roi_bgr, rx1, ry1, templates, state.last_shaman_scale, vp_scale=vp_s
                )
                if local_match.found:
                    state.missing_frames = 0
                    state.missing_since = 0.0
                    state.last_shaman_pos = (local_match.cx, local_match.cy)
                    if _sleep_check(poll_fight, stop_event):
                        break
                    continue

                # Local ROI trượt -> quét nhanh toàn sân 1 phát để xem Shaman đi xa hoặc có con thứ 2 không
                full_bgr = safe_grab(sct, {"left": vx, "top": vy, "width": vw, "height": vh})
                full_match = (
                    detect_shaman_full(full_bgr, templates)
                    if (full_bgr is not None and full_bgr.size > 0)
                    else ShamanMatch()
                )
                if full_match.found:
                    state.missing_frames = 0
                    state.missing_since = 0.0
                    state.last_shaman_pos = (full_match.cx, full_match.cy)
                    state.last_shaman_scale = full_match.scale
                    # Nếu con mới ở xa vị trí cũ -> tap chuyển mục tiêu
                    if abs(full_match.cx - lx) > local_half or abs(full_match.cy - ly) > local_half:
                        _z_tap_px(
                            full_match.cx,
                            full_match.cy,
                            desc="Chuyển mục tiêu Shaman #2",
                            fast=True,
                        )
                    if _sleep_check(poll_fight, stop_event):
                        break
                    continue

                min_grace = float(getattr(config, "ZOBO_MIN_FIGHT_BEFORE_KS_CHECK_SEC", 1.00))
                if elapsed_fire < min_grace:
                    if _sleep_check(poll_fight, stop_event):
                        break
                    continue

                state.missing_frames += 1
                if state.missing_since <= 0.0:
                    state.missing_since = now
                miss_limit = int(getattr(config, "ZOBO_MISSING_FRAMES_TO_EXIT", 2))
                miss_sec = float(getattr(config, "ZOBO_SHAMAN_MISSING_EXIT_SEC", 0.75))
                if state.missing_frames >= miss_limit and (now - state.missing_since) >= miss_sec:
                    est_coins = estimate_zobo_coins_spent(elapsed_fire, state.use_enrage_200x, multiplier=hunt_mult)
                    log_cb(
                        f"Thoát Shaman sau {elapsed_fire:.1f}s (~{est_coins / 1000.0:.1f}K xu) · Shaman chết / bị KS!"
                    )
                    _z_exit_arena("Thoát Arena siêu tốc (KS/Kill)")
                    state.reset_arena_tracking()
                    _sleep_check(float(getattr(config, "ZOBO_EXIT_WAIT_SEC", 1.25)), stop_event)
                    continue

                if _sleep_check(poll_fight, stop_event):
                    break
                continue

            # Chụp toàn khung hình cho các trạng thái còn lại
            frame = safe_grab(sct, {"left": vx, "top": vy, "width": vw, "height": vh})
            if frame is None or frame.size == 0:
                if _sleep_check(0.25, stop_event):
                    break
                continue

            need_shaman_scan = state.submode != "farm_1x"
            obs = analyze_zobo_frame(frame, templates, scan_shaman=need_shaman_scan)
            action, reason = decide_zobo_action(obs, state, now)

            if reason != last_log_reason and action not in ("WAIT", "FARM_1X_TICK", "KEEP_FIRING_SHAMAN"):
                log_cb(reason)
                last_log_reason = reason

            if action != "EXIT_ARENA":
                win32_exit_streak = 0

            if action == "DISMISS_PROFILE_POPUP":
                # Nếu popup xuất hiện ngay sau khi bấm Cuồng Nộ -> tức là Cuồng Nộ đã hết (x0), nghỉ 45s mới thử lại
                if state.last_enrage_time > 0.0 and (now - state.last_enrage_time) <= 2.0:
                    empty_cd = float(getattr(config, "ZOBO_ENRAGE_EMPTY_COOLDOWN_SEC", 45.0))
                    state.enrage_retry_after = now + empty_cd
                    log_cb(f"Cuồng Nộ đã hết (x0) -> Đóng thông báo & tạm nghỉ bấm Cuồng Nộ {int(empty_cd)}s")
                _z_tap(
                    float(getattr(config, "ZOBO_PROFILE_DISMISS_X", 0.860)),
                    float(getattr(config, "ZOBO_PROFILE_DISMISS_Y", 0.340)),
                    desc="Đóng Popup / Tooltip",
                    cb=log_cb,
                    fast=True,
                )
                _sleep_check(0.25, stop_event)

            elif action in ("LOBBY_SWITCH_TO_1X", "LOBBY_SWITCH_LEFT"):
                arrow_pos = detect_lobby_arrow(frame, "left")
                tap_x = arrow_pos[0] if arrow_pos is not None else float(getattr(config, "ZOBO_LOBBY_PREV_X", 0.130))
                tap_y = arrow_pos[1] if arrow_pos is not None else float(getattr(config, "ZOBO_LOBBY_PREV_Y", 0.595))
                _z_tap(tap_x, tap_y, desc="Chuyển phòng trái (<)", cb=None)
                _sleep_check(float(getattr(config, "ZOBO_LOBBY_SWITCH_STEP_DELAY_SEC", 0.25)), stop_event)

            elif action in ("LOBBY_SWITCH_TO_200X", "LOBBY_SWITCH_RIGHT"):
                arrow_pos = detect_lobby_arrow(frame, "right")
                tap_x = arrow_pos[0] if arrow_pos is not None else float(getattr(config, "ZOBO_LOBBY_NEXT_X", 0.860))
                tap_y = arrow_pos[1] if arrow_pos is not None else float(getattr(config, "ZOBO_LOBBY_NEXT_Y", 0.595))
                _z_tap(tap_x, tap_y, desc="Chuyển phòng phải (>)", cb=None)
                _sleep_check(float(getattr(config, "ZOBO_LOBBY_SWITCH_STEP_DELAY_SEC", 0.25)), stop_event)

            elif action == "LOBBY_START":
                state.hops_count += 1
                _z_tap(
                    float(getattr(config, "ZOBO_LOBBY_START_X", 0.540)),
                    float(getattr(config, "ZOBO_LOBBY_START_Y", 0.945)),
                    desc=f"Vào Arena (Lượt #{state.hops_count})",
                    cb=log_cb,
                )
                # Chờ game load xong vào Arena (tối đa 2.8s) để tránh click đúp nút Bắt Đầu Ngay / > lúc đang chuyển cảnh
                if _sleep_check(float(getattr(config, "ZOBO_ARENA_ENTER_WAIT_SEC", 0.45)), stop_event):
                    break
                enter_deadline = time.time() + float(getattr(config, "ZOBO_ARENA_ENTER_MAX_WAIT_SEC", 2.80))
                while time.time() < enter_deadline and not stop_event.is_set():
                    wait_frame = safe_grab(sct, {"left": vx, "top": vy, "width": vw, "height": vh})
                    if wait_frame is not None and wait_frame.size > 0:
                        wait_obs = analyze_zobo_frame(wait_frame, templates, scan_shaman=False)
                        if wait_obs.screen == "arena":
                            # Đợi thêm 0.35s cho nhãn hệ số (1×/200×) ở góc trên hiện hẳn sau hiệu ứng chuyển cảnh
                            _sleep_check(
                                float(getattr(config, "ZOBO_ARENA_SETTLE_AFTER_ENTER_SEC", 0.35)),
                                stop_event,
                            )
                            break
                    if _sleep_check(0.15, stop_event):
                        break

            elif action == "ACTIVATE_AND_FIRE_SHAMAN":
                # Bấm Cuồng Nộ trước (nếu người dùng bật) rồi bấm Khóa Mục Tiêu + Tap thẳng vào Shaman
                # Dùng tâm icon thực tế đã nhận diện & giữ tap đủ lâu (fast=False, trễ 0.15s) để game không nuốt nút
                buff_delay = float(getattr(config, "ZOBO_BUFF_TAP_DELAY_SEC", 0.15))
                if state.use_enrage_200x:
                    ex_rel = obs.enrage_pos[0] if obs.enrage_pos is not None else float(getattr(config, "ZOBO_ENRAGE_BTN_X", 0.905))
                    ey_rel = obs.enrage_pos[1] if obs.enrage_pos is not None else float(getattr(config, "ZOBO_ENRAGE_BTN_Y", 0.725))
                    _z_tap(ex_rel, ey_rel, desc=f"Bật Cuồng Nộ ({hunt_mult}×)", cb=log_cb, fast=False)
                    _sleep_check(buff_delay, stop_event)

                lx_rel = obs.lockon_pos[0] if obs.lockon_pos is not None else float(getattr(config, "ZOBO_LOCKON_BTN_X", 0.905))
                ly_rel = obs.lockon_pos[1] if obs.lockon_pos is not None else float(getattr(config, "ZOBO_LOCKON_BTN_Y", 0.830))
                _z_tap(lx_rel, ly_rel, desc=f"Bật Khóa Mục Tiêu ({hunt_mult}×)", cb=log_cb, fast=False)
                _sleep_check(buff_delay, stop_event)
                if state.last_shaman_pos is not None:
                    _z_tap_px(
                        state.last_shaman_pos[0],
                        state.last_shaman_pos[1],
                        desc="Khóa & Bắn Shaman Boss",
                        fast=True,
                    )
                state.fight_start_time = time.time()
                _sleep_check(poll_fight, stop_event)

            elif action == "EXIT_ARENA":
                win32_exit_streak += 1
                force_fb = eff_click == "win32_bg" and win32_exit_streak >= 2
                _z_exit_arena("Bấm X thoát về Lobby", force_fallback=force_fb)
                if force_fb:
                    win32_exit_streak = 0
                _sleep_check(float(getattr(config, "ZOBO_EXIT_WAIT_SEC", 0.55)), stop_event)

            elif action == "FARM_1X_TICK":
                target = detect_densest_zobo_target(frame)
                if target is None:
                    # Sân đang trống quái -> không bắn phí xu & không bật Cuồng Nộ phí
                    _sleep_check(float(getattr(config, "ZOBO_FARM_EMPTY_WAIT_SEC", 0.20)), stop_event)
                    continue

                target_rx, target_ry, _ = target
                enrage_cd = float(getattr(config, "ZOBO_ENRAGE_DURATION_SEC", 15.0))
                if (
                    state.use_enrage_1x
                    and obs.enrage_available
                    and now >= state.enrage_retry_after
                    and (now - state.last_enrage_time) >= enrage_cd
                ):
                    ex_rel = obs.enrage_pos[0] if obs.enrage_pos is not None else float(getattr(config, "ZOBO_ENRAGE_BTN_X", 0.905))
                    ey_rel = obs.enrage_pos[1] if obs.enrage_pos is not None else float(getattr(config, "ZOBO_ENRAGE_BTN_Y", 0.725))
                    _z_tap(ex_rel, ey_rel, desc="Bật Cuồng Nộ (Farm 1×)", cb=log_cb)
                    state.last_enrage_time = now
                    _sleep_check(0.08, stop_event)

                # Nhấn giữ thẳng vào tâm cụm quái đông nhất (đã né 4 bệ người chơi, tuyệt đối không bấm Khóa Mục Tiêu)
                safe_rx, safe_ry = clamp_away_from_pedestals(target_rx, target_ry)
                hold_sec = float(getattr(config, "ZOBO_FARM_HOLD_SEC", 0.65))
                _hold_point(
                    eff_click,
                    adb,
                    vp,
                    safe_rx,
                    safe_ry,
                    hold_sec,
                    stop_event,
                    hwnd=cur_hwnd,
                    log_cb=log_cb,
                    uipi_warned_ref=uipi_warned_ref,
                )

            elif action == "KEEP_FIRING_SHAMAN":
                _sleep_check(poll_fight, stop_event)

            elif action == "SAFE_PAUSE":
                _sleep_check(1.0, stop_event)

            else:
                _sleep_check(0.12, stop_event)
    except Exception as exc:
        logger.exception(f"Lỗi không mong muốn trong Auto Zobo: {exc}")
        log_cb(f"Lỗi Auto Zobo: {exc}")
    finally:
        if hasattr(sct, "close"):
            try:
                sct.close()
            except Exception as exc:
                logger.warning(f"Lỗi đóng session chụp màn hình Zobo: {exc}")
        log_cb(
            f"Đã dừng Auto Zobo (Lượt vào: {state.hops_count} | "
            f"Thấy Shaman: {state.shaman_found_count} | Giao tranh: {state.shaman_fights_count})"
        )
