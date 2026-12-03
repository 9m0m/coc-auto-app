"""
Module Auto Phiêu Lưu Cổ Vật (Smart Artifact Adventure)
Hỗ trợ đa ngôn ngữ (Tiếng Việt, Tiếng Anh & Universal Icon), tự động đọc chỉ số game
(Stage, Multiplier, Torch Level, Tỉ lệ thắng, Balo kèm cuộn) và ra quyết định Chiến Đấu / Rút Lui theo EV.
"""

import logging
import time
import threading
from dataclasses import dataclass, field
from typing import Optional, Tuple, Dict, Callable, List

import cv2
import numpy as np

import config
import assets
from core.viewport import screen_to_android
from core.vision import safe_grab, create_capture_session, make_adb_viewport_getter
from core.adb_manager import ADBManager

logger = logging.getLogger(__name__)

_templates: Optional[Dict[str, np.ndarray]] = None
_digit_templates: Optional[Dict[str, np.ndarray]] = None
_grade_s_template: Optional[np.ndarray] = None


@dataclass
class BackpackSlot:
    """Thông tin một ô cổ vật đọc được trong Balo."""
    row: int
    col: int
    value: float
    rarity: str
    is_grade_s: bool
    used_fallback: bool


@dataclass
class BackpackSummary:
    """Tổng hợp nội dung Balo hiện tại."""
    item_count: int
    total_silver: float
    has_s_grade: bool
    fallback_count: int = 0
    rarities: List[str] = field(default_factory=list)
    slot_values: List[int] = field(default_factory=list)
    slots: List[BackpackSlot] = field(default_factory=list)
    is_top_clipped: bool = False
    merged_from_cache: bool = False
    hidden_top_count: int = 0


@dataclass
class DecisionResult:
    """Kết quả phân tích quyết định Chiến Đấu hay Rút Lui."""
    action: str  # "FIGHT" hoặc "FLEE"
    reason: str
    expected_gain: float = 0.0
    expected_loss: float = 0.0
    ev_diff: float = 0.0
    effective_stage: int = 2
    loss_ratio: float = 0.30


@dataclass
class AdventureRunState:
    """Theo dõi trạng thái phiên thám hiểm hiện tại."""
    stage: int = 1
    multiplier: int = 1
    torch_level: Optional[int] = None
    active_buff: Optional[str] = None
    last_decision: str = ""
    cached_backpack_slots: Optional[List[BackpackSlot]] = None
    bag_dirty: bool = False
    last_known_item_count: int = 0

    def reset_run(self) -> None:
        self.stage = 1
        self.active_buff = None
        self.last_decision = ""
        self.cached_backpack_slots = None
        self.bag_dirty = False
        self.last_known_item_count = 0


def load_templates() -> Dict[str, np.ndarray]:
    """Tải và cache bộ template nhận diện màn hình Phiêu Lưu."""
    global _templates
    if _templates is None:
        _templates = assets.get_phieuluu_templates()
    return _templates


def load_digit_templates() -> Dict[str, np.ndarray]:
    """Tải và cache bộ template chữ số chuẩn (0-9, %) dạng ảnh xam 16x24."""
    global _digit_templates
    if _digit_templates is None:
        _digit_templates = assets.get_phieuluu_digit_templates()
    return _digit_templates


def load_grade_s_template() -> Optional[np.ndarray]:
    """Tải và cache mặt na chữ 'S' chuẩn 16x20."""
    global _grade_s_template
    if _grade_s_template is None:
        _grade_s_template = assets.get_phieuluu_grade_s_template()
    return _grade_s_template


def _sleep(seconds: float, stop_event: threading.Event) -> bool:
    """Ngủ ngắt quãng theo cờ dừng."""
    deadline = time.time() + seconds
    while time.time() < deadline:
        if stop_event.is_set():
            return True
        time.sleep(0.02)
    return False


def _adb_tap(
    adb: ADBManager,
    vp: Tuple[int, int, int, int],
    win_x: int,
    win_y: int,
    desc: str = "",
    log_cb: Optional[Callable[[str], None]] = None,
) -> None:
    """Chuyển tọa độ viewport sang Android và gửi lệnh ADB tap."""
    if adb is None or not adb.active_serial:
        return
    screen_sz = adb.screen_size if adb.screen_size is not None else (720, 1280)
    ax, ay = screen_to_android(int(win_x), int(win_y), vp, screen_sz)
    if desc and log_cb is not None:
        log_cb(f"-> {desc} (Android: {ax}, {ay})")
    adb.tap(ax, ay)


def _adb_swipe(
    adb: ADBManager,
    vp: Tuple[int, int, int, int],
    win_x1: int,
    win_y1: int,
    win_x2: int,
    win_y2: int,
    duration_ms: int,
) -> None:
    """Chuyển tọa độ viewport sang Android và gửi lệnh ADB swipe."""
    if adb is None or not adb.active_serial:
        return
    screen_sz = adb.screen_size if adb.screen_size is not None else (720, 1280)
    ax1, ay1 = screen_to_android(int(win_x1), int(win_y1), vp, screen_sz)
    ax2, ay2 = screen_to_android(int(win_x2), int(win_y2), vp, screen_sz)
    adb.swipe(ax1, ay1, ax2, ay2, duration_ms=int(duration_ms))


def _crop_rel(img: np.ndarray, roi_rel: Tuple[float, float, float, float]) -> Tuple[Optional[np.ndarray], int, int]:
    """Cắt vùng ROI theo tỉ lệ tương đối an toàn trong khung hình."""
    if img is None or img.size == 0:
        return None, 0, 0
    vh, vw = img.shape[:2]
    rx1 = max(0, min(vw - 1, int(vw * roi_rel[0])))
    ry1 = max(0, min(vh - 1, int(vh * roi_rel[1])))
    rx2 = max(rx1 + 1, min(vw, int(vw * roi_rel[2])))
    ry2 = max(ry1 + 1, min(vh, int(vh * roi_rel[3])))
    if rx2 <= rx1 or ry2 <= ry1:
        return None, 0, 0
    return img[ry1:ry2, rx1:rx2], rx1, ry1


def find_template_flex(
    gray_vp: np.ndarray,
    tpl: np.ndarray,
    roi_rel: Tuple[float, float, float, float],
    thresh: float = 0.68,
) -> Optional[Tuple[float, Tuple[int, int, int, int]]]:
    """Tìm template đa tỉ lệ quanh mốc chuẩn chiều rộng 405px."""
    if gray_vp is None or gray_vp.size == 0 or tpl is None or tpl.size == 0:
        return None

    if len(tpl.shape) == 3:
        tpl_gray = cv2.cvtColor(tpl, cv2.COLOR_BGR2GRAY)
    else:
        tpl_gray = tpl

    sub, rx1, ry1 = _crop_rel(gray_vp, roi_rel)
    if sub is None or sub.shape[0] < 15 or sub.shape[1] < 15:
        return None

    vw = gray_vp.shape[1]
    est_scale = vw / 405.0
    fine_factors = [1.0, 0.96, 1.04, 0.92, 1.08, 0.88, 1.12, 0.84, 1.16, 0.80, 1.22, 1.30, 0.70, 1.40]
    scales: List[float] = []
    seen = set()
    for sc in [1.0] + [est_scale * f for f in fine_factors]:
        sc_r = round(sc, 3)
        if 0.35 <= sc_r <= 2.5 and sc_r not in seen:
            seen.add(sc_r)
            scales.append(sc_r)

    best_score = 0.0
    best_match: Optional[Tuple[int, int, int, int]] = None

    for cur_sc in scales:
        tw = max(5, int(tpl_gray.shape[1] * cur_sc))
        th = max(5, int(tpl_gray.shape[0] * cur_sc))
        if tw > sub.shape[1] or th > sub.shape[0] or tw < 10 or th < 10:
            continue

        interp = cv2.INTER_AREA if cur_sc < 1.0 else cv2.INTER_LINEAR
        cur_tpl = cv2.resize(tpl_gray, (tw, th), interpolation=interp)
        try:
            res = cv2.matchTemplate(sub, cur_tpl, cv2.TM_CCOEFF_NORMED)
        except cv2.error as e:
            logger.warning(f"Lỗi khớp ảnh mẫu OpenCV: {e}")
            continue

        _, max_v, _, max_l = cv2.minMaxLoc(res)
        if max_v > best_score:
            best_score = float(max_v)
            cx = int(rx1 + max_l[0] + tw // 2)
            cy = int(ry1 + max_l[1] + th // 2)
            best_match = (cx, cy, tw, th)

        if max_v >= 0.88:
            break

    if best_score >= thresh and best_match is not None:
        return best_score, best_match

    return None


def _match_first_template(
    gray_vp: np.ndarray,
    tpls: Dict[str, np.ndarray],
    keys: Tuple[str, ...],
    roi_rel: Tuple[float, float, float, float],
    thresh: float,
) -> Optional[Tuple[float, Tuple[int, int, int, int]]]:
    """Thử khớp lần lượt danh sách key template và trả về kết quả tốt nhất đầu tiên."""
    for key in keys:
        tpl_img = tpls.get(key)
        if tpl_img is not None and tpl_img.size > 0:
            m = find_template_flex(gray_vp, tpl_img, roi_rel, thresh=thresh)
            if m is not None:
                return m
    return None


def _detect_pet_reward_confirm_button(
    hsv: np.ndarray,
    vw: int,
    vh: int,
) -> Optional[Tuple[int, int]]:
    """
    Nhận diện nút 'Xác Nhận' / 'Confirm' màu xanh lá rộng ngang ở màn hình nhận thưởng Pet.
    Trả về tọa độ tâm (cx, cy) tương đối theo viewport nếu khớp hình học, ngược lại None.
    """
    if hsv is None or hsv.size == 0 or vw <= 0 or vh <= 0:
        return None

    rx1_rel, ry1_rel, rx2_rel, ry2_rel = getattr(
        config, "PHIEULUU_CONFIRM_ROI_REL", (0.04, 0.82, 0.96, 0.96)
    )
    x1 = max(0, min(vw, int(vw * rx1_rel)))
    y1 = max(0, min(vh, int(vh * ry1_rel)))
    x2 = max(0, min(vw, int(vw * rx2_rel)))
    y2 = max(0, min(vh, int(vh * ry2_rel)))
    if x2 <= x1 or y2 <= y1:
        return None

    roi = hsv[y1:y2, x1:x2]
    lower = np.array(getattr(config, "HSV_PHIEULUU_CONFIRM_GREEN_LOWER", [35, 100, 120]), dtype=np.uint8)
    upper = np.array(getattr(config, "HSV_PHIEULUU_CONFIRM_GREEN_UPPER", [80, 255, 255]), dtype=np.uint8)
    mask = cv2.inRange(roi, lower, upper)
    cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    min_w = float(getattr(config, "PHIEULUU_CONFIRM_MIN_W_RATIO", 0.55)) * vw
    min_h = float(getattr(config, "PHIEULUU_CONFIRM_MIN_H_RATIO", 0.035)) * vh
    max_h = float(getattr(config, "PHIEULUU_CONFIRM_MAX_H_RATIO", 0.120)) * vh
    min_aspect = float(getattr(config, "PHIEULUU_CONFIRM_MIN_ASPECT", 4.0))
    min_fill = float(getattr(config, "PHIEULUU_CONFIRM_MIN_FILL", 0.75))
    cx_min = float(getattr(config, "PHIEULUU_CONFIRM_CENTER_X_MIN", 0.40))
    cx_max = float(getattr(config, "PHIEULUU_CONFIRM_CENTER_X_MAX", 0.60))

    best_center: Optional[Tuple[int, int]] = None
    best_area = 0.0
    for c in cnts:
        bx, by, bw, bh = cv2.boundingRect(c)
        if bw < min_w or bh < min_h or bh > max_h:
            continue
        aspect = bw / float(max(1, bh))
        if aspect < min_aspect:
            continue
        area = float(cv2.contourArea(c))
        fill = area / float(max(1, bw * bh))
        if fill < min_fill:
            continue
        cx = x1 + bx + bw // 2
        cy = y1 + by + bh // 2
        rel_cx = cx / float(vw)
        if not (cx_min <= rel_cx <= cx_max):
            continue
        if area > best_area:
            best_area = area
            best_center = (int(cx), int(cy))

    return best_center


def classify_screen_flex(vp_img: np.ndarray) -> Tuple[str, float, Optional[Tuple[int, int]]]:
    """Phân loại trạng thái màn hình Phiêu Lưu (hỗ trợ Tiếng Việt, Tiếng Anh, Tiếng Trung & Icon chung)."""
    if vp_img is None or vp_img.size == 0:
        return "UNKNOWN", 0.0, None

    vh, vw = vp_img.shape[:2]
    gray = cv2.cvtColor(vp_img, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(vp_img, cv2.COLOR_BGR2HSV)
    tpls = load_templates()

    # 0. Menu Thoát / Tạm Dừng
    m = _match_first_template(gray, tpls, ("tiep_tuc",), (0.35, 0.70, 0.65, 0.95), thresh=0.70)
    if m is not None:
        score, (cx, cy, _, _) = m
        return "PAUSE_MENU", score, (cx, cy)

    # 1. Màn Mở Nhộng / Quà Mốc (kiểm tra trước REWARD_CONFIRM vì có cặp nút xanh + vàng)
    m = _match_first_template(gray, tpls, ("mo_tat_ca",), (0.45, 0.80, 0.98, 0.96), thresh=0.75)
    if m is not None:
        score, (cx, cy, _, _) = m
        return "REWARD_EGG", score, (cx, cy)

    # Fallback màu sắc cặp nút xanh + vàng
    y1_btn, y2_btn = int(vh * 0.80), int(vh * 0.96)
    roi_l = hsv[y1_btn:y2_btn, int(vw * 0.04):int(vw * 0.50)]
    mask_g = cv2.inRange(roi_l, np.array([35, 120, 140]), np.array([85, 255, 255]))
    cnts_g, _ = cv2.findContours(mask_g, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    roi_r = hsv[y1_btn:y2_btn, int(vw * 0.50):int(vw * 0.96)]
    mask_y = cv2.inRange(roi_r, np.array([12, 120, 150]), np.array([35, 255, 255]))
    cnts_y, _ = cv2.findContours(mask_y, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    for cg in cnts_g:
        _, _, g_bw, g_bh = cv2.boundingRect(cg)
        if g_bw < 0.25 * vw or g_bh < 0.03 * vh or not (2.5 <= g_bw / max(1, g_bh) <= 4.5):
            continue
        for cy_cnt in cnts_y:
            y_bx, y_by, y_bw, y_bh = cv2.boundingRect(cy_cnt)
            if y_bw < 0.25 * vw or y_bh < 0.03 * vh or not (2.5 <= y_bw / max(1, y_bh) <= 4.5):
                continue
            cx = int(vw * 0.50) + y_bx + y_bw // 2
            cy = y1_btn + y_by + y_bh // 2
            return "REWARD_EGG", 0.95, (cx, cy)

    # 2. Bảng Nhận Thưởng Pet / Nút 'Xác Nhận' rộng ngang (> 55% bề rộng, aspect >= 4.0)
    # Kiểm tra trước SETTLEMENT để nút xanh rộng ngang không bị khớp nhầm với 'Accept'
    confirm_pt = _detect_pet_reward_confirm_button(hsv, vw, vh)
    if confirm_pt is not None:
        return "REWARD_CONFIRM", 0.95, confirm_pt

    # 3. Màn Kết Toán / Thất Bại (Kiểm tra trước REWARD_OK để 'Accept' tiếng Anh phân loại đúng SETTLEMENT)
    m = _match_first_template(gray, tpls, ("chap_nhan",), (0.20, 0.75, 0.80, 0.98), thresh=0.70)
    if m is None:
        m = _match_first_template(gray, tpls, ("chap_nhan_en",), (0.20, 0.78, 0.80, 0.98), thresh=0.76)
    if m is not None:
        score, (cx, cy, _, _) = m
        if 0.35 <= cx / float(max(1, vw)) <= 0.65 and cy >= int(vh * 0.82):
            return "SETTLEMENT", score, (cx, cy)

    # 4. Bảng Phần Thưởng / Nút OK
    m = _match_first_template(gray, tpls, ("btn_ok",), (0.20, 0.82, 0.80, 0.96), thresh=0.88)
    if m is not None:
        score, (cx, cy, _, _) = m
        if 0.35 <= cx / float(max(1, vw)) <= 0.65:
            return "REWARD_OK", score, (cx, cy)

    # 4. Quái Vật Chặn Đường (Hỗ trợ chữ Việt, chữ Anh & Icon 2 thanh kiếm chéo đa ngôn ngữ)
    m = _match_first_template(
        gray,
        tpls,
        ("chien_dau", "chien_dau_en", "monster_swords_icon"),
        (0.45, 0.55, 0.98, 0.98),
        thresh=0.68,
    )
    if m is not None:
        score, (cx, cy, _, _) = m
        return "MONSTER", score, (cx, cy)

    # 5. Popup Cổ Vật / Bảo Vật (Ưu tiên kiểm tra trước IN_DUNGEON để không bấm nhầm nền mờ)
    m = _match_first_template(
        gray,
        tpls,
        ("cham_tiep_tuc", "cham_tiep_tuc_en"),
        (0.05, 0.75, 0.95, 1.00),
        thresh=0.70,
    )
    if m is not None:
        score, (cx, cy, _, _) = m
        return "POPUP_RELIC", score, (cx, cy)

    # 6. Sảnh Chính (Hỗ trợ chữ Việt, Trung, Anh & Icon chuột chũi cầm đuốc đa ngôn ngữ)
    m = _match_first_template(
        gray,
        tpls,
        ("bat_dau", "bat_dau_cn", "bat_dau_en"),
        (0.15, 0.70, 0.85, 0.98),
        thresh=0.68,
    )
    if m is not None:
        score, (cx, cy, _, _) = m
        return "LOBBY", score, (cx, cy)

    m = _match_first_template(gray, tpls, ("lobby_mole_icon",), (0.08, 0.72, 0.50, 0.95), thresh=0.68)
    if m is not None:
        score, (cx, cy, tw, _) = m
        tap_x = min(int(vw * 0.80), int(cx + tw * 0.65))
        return "LOBBY", score, (tap_x, cy)

    # 7. Trong Mê Cung - Nút Tiến Lên / Advance
    m = _match_first_template(gray, tpls, ("tien_len",), (0.15, 0.50, 0.85, 1.00), thresh=0.65)
    if m is not None:
        score, (cx, cy, _, _) = m
        return "IN_DUNGEON", score, (cx, cy)

    roi_y1 = int(vh * 0.65)
    roi_y2 = int(vh * 0.98)
    roi_x1 = int(vw * 0.20)
    roi_x2 = int(vw * 0.80)
    roi_hsv = hsv[roi_y1:roi_y2, roi_x1:roi_x2]
    mask_cyan = cv2.inRange(roi_hsv, np.array([65, 75, 95]), np.array([100, 255, 255]))
    cnts, _ = cv2.findContours(mask_cyan, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    min_dim = int(35 * (vw / 405.0))
    min_h_ratio = float(getattr(config, "PHIEULUU_ADVANCE_CYAN_MIN_H_RATIO", 0.60))
    asp_min = float(getattr(config, "PHIEULUU_ADVANCE_CYAN_ASPECT_MIN", 0.55))
    asp_max = float(getattr(config, "PHIEULUU_ADVANCE_CYAN_ASPECT_MAX", 1.65))
    for c in cnts:
        bx, by, bw, bh = cv2.boundingRect(c)
        aspect = float(bw) / float(max(1, bh))
        cx = roi_x1 + bx + bw // 2
        cy = roi_y1 + by + bh // 2
        rel_cx = float(cx) / float(max(1, vw))
        if bw >= min_dim and bh >= int(min_dim * min_h_ratio) and (asp_min <= aspect <= asp_max) and (0.35 <= rel_cx <= 0.65):
            return "IN_DUNGEON", 0.90, (cx, cy)

    return "UNKNOWN", 0.0, None


def _trim_glyph_patch(gray_crop: np.ndarray) -> np.ndarray:
    """Cắt bỏ viền tối rỗng xung quanh một patch ký tự để tránh lệch khung sau khi tách đôi."""
    if gray_crop is None or gray_crop.size == 0:
        return gray_crop
    mx = float(gray_crop.max())
    if mx < 60.0:
        return gray_crop
    thr = max(70.0, mx * 0.35)
    ys, xs = np.where(gray_crop >= thr)
    if ys.size == 0 or xs.size == 0:
        return gray_crop
    return gray_crop[int(ys.min()):int(ys.max()) + 1, int(xs.min()):int(xs.max()) + 1]


def _normalize_glyph(gray_crop: np.ndarray, size: Tuple[int, int] = (16, 24)) -> np.ndarray:
    """Chuẩn hóa ký tự ảnh xám về kích thước cố định và kéo dãn tương phản [0..255]."""
    g = cv2.resize(gray_crop, size, interpolation=cv2.INTER_CUBIC)
    mn = int(g.min())
    mx = int(g.max())
    if mx > mn + 10:
        scaled = (g.astype(np.float32) - float(mn)) * (255.0 / float(mx - mn))
        g = np.clip(scaled, 0, 255).astype(np.uint8)
    return g


def _classify_glyph(
    gray_crop: np.ndarray,
    allowed_chars: Optional[Tuple[str, ...]] = None,
) -> Tuple[str, float]:
    """Khớp một vùng ảnh ký tự với bộ chữ số chuẩn (0-9, %) kèm chống nhầm '1' với '3' ở ảnh nhỏ."""
    if gray_crop is None or gray_crop.size == 0:
        return "?", 0.0

    digit_tpls = load_digit_templates()
    if not digit_tpls:
        return "?", 0.0

    trimmed_crop = _trim_glyph_patch(gray_crop)
    ph, pw = trimmed_crop.shape[:2]
    norm_gl = _normalize_glyph(trimmed_crop, (16, 24))
    scores: Dict[str, float] = {}
    best_ch = "?"
    best_score = -1.0
    for ch, tpl in digit_tpls.items():
        if allowed_chars is not None and ch not in allowed_chars:
            continue
        if tpl is None or tpl.shape != norm_gl.shape:
            continue
        try:
            res = cv2.matchTemplate(norm_gl, tpl, cv2.TM_CCOEFF_NORMED)
            score = float(res[0, 0])
        except cv2.error as e:
            logger.warning(f"Lỗi matchTemplate ký tự '{ch}': {e}")
            continue
        scores[ch] = score
        if score > best_score:
            best_score = score
            best_ch = ch

    # Trên ảnh độ phân giải nhỏ (ph <= 10), số '3' rộng >= 3px dễ ăn nhầm điểm với template '1' do nét phải thẳng
    if best_ch == "1" and best_score < 0.80 and ph <= 10 and pw >= 3 and "3" in scores:
        sc3 = scores["3"]
        g_f = trimmed_crop.astype(np.float32)
        g_mn, g_mx = float(g_f.min()), float(g_f.max())
        if g_mx > g_mn + 10.0:
            g_f = (g_f - g_mn) / (g_mx - g_mn)
        mid_y = ph // 2
        left_mid = float(g_f[max(0, mid_y - 1):min(ph, mid_y + 1), 0].max())
        left_top = float(g_f[0, 0])
        left_bot = float(g_f[-1, 0])
        if sc3 >= best_score - 0.14 and left_mid >= 0.40 and (left_bot >= 0.25 or left_top >= 0.25):
            return "3", max(sc3, best_score - 0.01)

    return best_ch, best_score


def parse_stage_number(vp_img: np.ndarray) -> Optional[int]:
    """Đọc số Chặng hiện tại từ tiêu đề đầu màn hình, có lọc an toàn bảng cảnh báo 18+."""
    if vp_img is None or vp_img.size == 0:
        return None
    vh, vw = vp_img.shape[:2]
    roi_rel = getattr(config, "PHIEULUU_STAGE_ROI_REL", (0.150, 0.006, 0.880, 0.055))
    sub, _, _ = _crop_rel(vp_img, roi_rel)
    if sub is None or sub.size == 0:
        return None

    roi_x1 = int(vw * roi_rel[0])
    hsv = cv2.cvtColor(sub, cv2.COLOR_BGR2HSV)
    gray = cv2.cvtColor(sub, cv2.COLOR_BGR2GRAY)
    mask_w = ((hsv[:, :, 1] < 80) & (hsv[:, :, 2] > 200)).astype(np.uint8) * 255
    num, _, stats, _ = cv2.connectedComponentsWithStats(mask_w)

    min_h = max(8, int(vh * 0.018))
    comps: List[Tuple[int, int, int, int]] = []
    small_right_comps: List[Tuple[int, int, int, int]] = []
    badge18_x_min = float(getattr(config, "PHIEULUU_STAGE_BADGE18_X_MIN", 0.670))
    for i in range(1, num):
        bx, by, bw_c, bh_c, _ = [int(v) for v in stats[i]]
        if bh_c >= min_h and bw_c >= 3:
            comps.append((bx, by, bw_c, bh_c))
        elif bh_c >= 4 and (roi_x1 + bx) >= int(vw * badge18_x_min):
            small_right_comps.append((bx, by, bw_c, bh_c))
    if not comps:
        return None

    comps.sort(key=lambda c: c[0])
    digits = [comps[-1]]
    word_gap = max(6, int(vw * 0.013))
    for prev in reversed(comps[:-1]):
        gap = digits[0][0] - (prev[0] + prev[2])
        if gap > word_gap:
            break
        digits.insert(0, prev)

    # Nếu cụm số nằm ở góc trên phải (>= 0.67 vw) và ngay bên phải cùng dòng có dấu '+' / chữ nhỏ của bảng '18+ Chơi quá 180...', bỏ qua tránh đọc nhầm 18/180
    last_right = digits[-1][0] + digits[-1][2]
    band_y1 = min(d[1] for d in digits) - 2
    band_y2 = max(d[1] + d[3] for d in digits) + 2
    plus_gap_limit = int(word_gap * float(getattr(config, "PHIEULUU_STAGE_PLUS_GAP_RATIO", 1.60)))
    if (roi_x1 + digits[0][0]) >= int(vw * badge18_x_min):
        near_small_hits = 0
        for sx, sy, _, sh_c in small_right_comps:
            if sx >= last_right and not (sy + sh_c < band_y1 or sy > band_y2):
                near_small_hits += 1
        if near_small_hits >= 2:
            return None
        for cx, cy, cw_c, ch_c in comps:
            if cx >= last_right and (cx - last_right) <= plus_gap_limit:
                if not (cy + ch_c < band_y1 or cy > band_y2):
                    return None

    min_score = float(getattr(config, "PHIEULUU_DIGIT_MATCH_THRESHOLD", 0.48))
    chars: List[str] = []
    for bx, by, bw_c, bh_c in digits:
        ch, sc = _classify_glyph(gray[by:by + bh_c, bx:bx + bw_c], allowed_chars=tuple(str(d) for d in range(10)))
        if sc < min_score or not ch.isdigit():
            return None
        chars.append(ch)

    val = int("".join(chars))
    return val if 1 <= val <= 999 else None


def parse_multiplier(vp_img: np.ndarray, is_lobby: bool = False) -> Optional[int]:
    """Đọc hệ số nhân (1x, 2x, 5x, 10x, 20x, 50x, 100x, 200x, 500x) từ pill vàng."""
    if vp_img is None or vp_img.size == 0:
        return None

    roi_rel = (
        getattr(config, "PHIEULUU_LOBBY_MULT_ROI_REL", (0.680, 0.765, 0.900, 0.822))
        if is_lobby
        else getattr(config, "PHIEULUU_DUNGEON_MULT_ROI_REL", (0.380, 0.050, 0.620, 0.110))
    )
    sub, _, _ = _crop_rel(vp_img, roi_rel)
    if sub is None or sub.size == 0:
        return None

    hsv = cv2.cvtColor(sub, cv2.COLOR_BGR2HSV)
    ymask = cv2.inRange(hsv, np.array([18, 95, 190]), np.array([36, 255, 255]))
    ymask = cv2.morphologyEx(ymask, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    cnts, _ = cv2.findContours(ymask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:
        return None

    best_c = max(cnts, key=cv2.contourArea)
    px, py, pw, ph = cv2.boundingRect(best_c)
    if pw < 15 or ph < 8:
        return None

    pill_bgr = sub[py:py + ph, px:px + pw]
    phsv = cv2.cvtColor(pill_bgr, cv2.COLOR_BGR2HSV)
    pgray = cv2.cvtColor(pill_bgr, cv2.COLOR_BGR2GRAY)
    wm = ((phsv[:, :, 1] < 85) & (phsv[:, :, 2] > 210)).astype(np.uint8) * 255
    num, _, stats, _ = cv2.connectedComponentsWithStats(wm)

    min_comp_h = max(4, int(ph * float(getattr(config, "PHIEULUU_MULT_MIN_COMP_HEIGHT_RATIO", 0.22))))
    comps: List[Tuple[int, int, int, int]] = []
    for i in range(1, num):
        bx, by, bw_c, bh_c, _ = [int(v) for v in stats[i]]
        mid_y = by + bh_c * 0.5
        if bx < int(pw * 0.12) or (bx + bw_c) > int(pw * 0.88):
            continue
        if not (ph * 0.18 <= mid_y <= ph * 0.85):
            continue
        if max(min_comp_h, int(ph * 0.22)) <= bh_c <= int(ph * 0.85) and 2 <= bw_c <= int(pw * 0.30):
            comps.append((bx, by, bw_c, bh_c))

    if len(comps) < 2:
        return None
    comps.sort(key=lambda c: c[0])
    # Lọc bỏ mảnh nhỏ nhiễu phía dưới chữ 'x', vẫn giữ chữ 'x' thường (~55% chiều cao số)
    max_bh = max(c[3] for c in comps)
    major_comps = [c for c in comps if c[3] >= max(min_comp_h, int(max_bh * 0.50))]
    if len(major_comps) < 2:
        major_comps = comps
    x_box = major_comps[-1]
    digit_comps = [
        c for c in major_comps[:-1]
        if abs((c[1] + c[3]) - (x_box[1] + x_box[3])) <= max(3, int(ph * 0.20))
    ]
    if not digit_comps:
        return None

    min_score = float(getattr(config, "PHIEULUU_DIGIT_MATCH_THRESHOLD", 0.48))
    chars: List[str] = []
    for bx, by, bw_c, bh_c in digit_comps:
        ch, sc = _classify_glyph(pgray[by:by + bh_c, bx:bx + bw_c], allowed_chars=tuple(str(d) for d in range(10)))
        if sc < min_score or not ch.isdigit():
            return None
        chars.append(ch)

    val = int("".join(chars))
    valid_mults = tuple(getattr(config, "PHIEULUU_VALID_MULTIPLIERS", (1, 2, 5, 10, 20, 50, 100, 200, 500)))
    return val if val in valid_mults else None


def parse_torch_level(vp_img: np.ndarray) -> Optional[int]:
    """Đọc cấp Đuốc (Lv.1..Lv.5) ở góc dưới bên phải màn LOBBY hoặc IN_DUNGEON."""
    if vp_img is None or vp_img.size == 0:
        return None
    vh, _ = vp_img.shape[:2]
    roi_rel = getattr(config, "PHIEULUU_TORCH_LV_ROI_REL", (0.760, 0.860, 0.970, 0.935))
    sub, _, _ = _crop_rel(vp_img, roi_rel)
    if sub is None or sub.size == 0:
        return None

    hsv = cv2.cvtColor(sub, cv2.COLOR_BGR2HSV)
    gray = cv2.cvtColor(sub, cv2.COLOR_BGR2GRAY)
    mask_w = ((hsv[:, :, 1] < 85) & (hsv[:, :, 2] > 200)).astype(np.uint8) * 255
    num, _, stats, _ = cv2.connectedComponentsWithStats(mask_w)

    min_h = max(6, int(vh * 0.008))
    comps: List[Tuple[int, int, int, int]] = []
    for i in range(1, num):
        bx, by, bw_c, bh_c, _ = [int(v) for v in stats[i]]
        if bh_c >= min_h and bw_c >= 3:
            comps.append((bx, by, bw_c, bh_c))
    if not comps:
        return None

    comps.sort(key=lambda c: c[0])
    bx, by, bw_c, bh_c = comps[-1]
    ch, sc = _classify_glyph(gray[by:by + bh_c, bx:bx + bw_c], allowed_chars=("1", "2", "3", "4", "5"))
    min_score = float(getattr(config, "PHIEULUU_DIGIT_MATCH_THRESHOLD", 0.48))
    if sc >= min_score and ch in ("1", "2", "3", "4", "5"):
        return int(ch)
    return None


def _merge_winrate_boxes(raw_boxes: List[List[int]]) -> List[List[int]]:
    """Gộp các mảnh ký tự chồng lấn theo trục X (chữ '%') mà không dính hai ký tự cạnh nhau."""
    if not raw_boxes:
        return []
    ordered = sorted(raw_boxes, key=lambda b: b[0])
    full_h_ref = max(b[3] - b[1] for b in ordered)
    merged: List[List[int]] = [list(ordered[0])]
    for bx1, by1, bx2, by2 in ordered[1:]:
        px1, py1, px2, py2 = merged[-1]
        h_prev = py2 - py1
        h_cur = by2 - by1
        overlap_x = bx1 < px2
        touch_small = (bx1 <= px2 + 1) and (min(h_prev, h_cur) < full_h_ref * 0.65)
        if overlap_x or touch_small:
            merged[-1] = [min(px1, bx1), min(py1, by1), max(px2, bx2), max(py2, by2)]
        else:
            merged.append([bx1, by1, bx2, by2])
    return merged


def _extract_winrate_from_pill(
    pill_img: np.ndarray,
    vh: int,
) -> Tuple[Optional[float], str]:
    """Thử tách và đọc cặp tỉ lệ thắng 'XX% + YY%' (RTL) trên một dải pill ứng viên."""
    phsv = cv2.cvtColor(pill_img, cv2.COLOR_BGR2HSV)
    pgray = cv2.cvtColor(pill_img, cv2.COLOR_BGR2GRAY)
    sh, sw = pill_img.shape[:2]

    digits_only = tuple(str(d) for d in range(10))
    all_allowed = digits_only + ("%",)
    thresholds = tuple(getattr(config, "PHIEULUU_WINRATE_TEXT_THRESHOLDS", (160, 180, 145)))
    pct_thresh = float(getattr(config, "PHIEULUU_WINRATE_PCT_MATCH_THRESHOLD", 0.42))
    digit_thresh = float(getattr(config, "PHIEULUU_WINRATE_DIGIT_MATCH_THRESHOLD", 0.48))

    last_diag = "no_raw_boxes"
    for v_thr in thresholds:
        tmask = (phsv[:, :, 2] > int(v_thr)).astype(np.uint8) * 255
        num, _, stats, _ = cv2.connectedComponentsWithStats(tmask)
        min_comp_h = max(3, int(sh * 0.16))
        min_comp_area = max(4, int(vh * 0.004))
        raw_boxes: List[List[int]] = []
        for i in range(1, num):
            bx, by, bw_c, bh_c, area = [int(val) for val in stats[i]]
            if bx <= int(sw * 0.04) or (bx + bw_c) >= int(sw * 0.92):
                continue
            if bh_c >= min_comp_h and area >= min_comp_area:
                raw_boxes.append([bx, by, bx + bw_c, by + bh_c])
        if not raw_boxes:
            continue

        merged = _merge_winrate_boxes(raw_boxes)
        max_h = max(b[3] - b[1] for b in merged)
        final_boxes = [
            (b[0], b[1], b[2] - b[0], b[3] - b[1])
            for b in merged
            if (b[3] - b[1]) >= max(5, int(max_h * 0.68)) and (b[2] - b[0]) <= int(sw * 0.20)
        ]
        if not final_boxes:
            last_diag = "no_final_boxes"
            continue

        # Cho phép bỏ qua tối đa 2 thành phần nhiễu ngoài cùng bên phải (VD: chấm tròn vàng) để tìm '%'
        idx = len(final_boxes) - 1
        found_tail_pct = False
        for _ in range(3):
            if idx < 0:
                break
            bx, by, bw_c, bh_c = final_boxes[idx]
            ch, sc = _classify_glyph(pgray[by:by + bh_c, bx:bx + bw_c], allowed_chars=all_allowed)
            if ch == "%" and sc >= pct_thresh:
                found_tail_pct = True
                break
            idx -= 1
        if not found_tail_pct:
            last_diag = f"no_right_pct@n={len(final_boxes)}"
            continue

        pct_values: List[int] = []
        max_digit_gap = max(4, int(max_h * 0.45))
        while idx >= 0 and len(pct_values) < 2:
            bx, by, bw_c, bh_c = final_boxes[idx]
            ch, sc = _classify_glyph(pgray[by:by + bh_c, bx:bx + bw_c], allowed_chars=all_allowed)
            if ch != "%" or sc < pct_thresh:
                break
            right_edge = bx
            idx -= 1
            cur_digits: List[str] = []
            while idx >= 0:
                dbx, dby, dbw, dbh = final_boxes[idx]
                if (right_edge - (dbx + dbw)) > max_digit_gap:
                    break
                dch, dsc = _classify_glyph(pgray[dby:dby + dbh, dbx:dbx + dbw], allowed_chars=digits_only)
                if dsc < digit_thresh or not dch.isdigit():
                    break
                cur_digits.insert(0, dch)
                right_edge = dbx
                idx -= 1
            if not cur_digits:
                break
            val = int("".join(cur_digits))
            if val > 100 and len(cur_digits) > 1:
                val = int("".join(cur_digits[1:]))
            pct_values.append(val)

        if pct_values:
            total_pct = sum(pct_values)
            if 5 <= total_pct <= 100:
                return float(total_pct) / 100.0, f"ok({pct_values})"
            last_diag = f"bad_pct={total_pct}({pct_values})"
        else:
            last_diag = f"no_pct_vals@n={len(final_boxes)}"

    return None, last_diag


def parse_zobo_winrate_with_info(vp_img: np.ndarray) -> Tuple[Optional[float], str]:
    """
    Đọc tỉ lệ thắng trên nút Chiến Đấu/Fight (VD: '45% + 10%', '30% + 10%', hoặc '45%').
    Quét vùng lõi rộng và duyệt ngược từ dưới lên để miễn nhiễm viền khung sáng và sai lệch tỉ lệ màn hình.
    """
    if vp_img is None or vp_img.size == 0:
        return None, "empty_frame"
    vh, _ = vp_img.shape[:2]
    roi_rel = getattr(config, "PHIEULUU_WINRATE_ROI_REL", (0.500, 0.780, 0.970, 0.925))
    sub, _, _ = _crop_rel(vp_img, roi_rel)
    if sub is None or sub.size == 0:
        return None, "empty_roi"

    hsv = cv2.cvtColor(sub, cv2.COLOR_BGR2HSV)
    sh_all, sw_all = sub.shape[:2]
    cx1 = int(sw_all * float(getattr(config, "PHIEULUU_WINRATE_CORE_X_MIN", 0.10)))
    cx2 = max(cx1 + 4, int(sw_all * float(getattr(config, "PHIEULUU_WINRATE_CORE_X_MAX", 0.88))))
    core_v = hsv[:, cx1:cx2, 2]

    dark_v_max = int(getattr(config, "PHIEULUU_WINRATE_DARK_V_MAX", 130))
    min_dark_frac = float(getattr(config, "PHIEULUU_WINRATE_MIN_DARK_FRAC", 0.35))
    bright_v_min = int(getattr(config, "PHIEULUU_WINRATE_BRIGHT_V_MIN", 165))
    min_bright_frac = float(getattr(config, "PHIEULUU_WINRATE_MIN_BRIGHT_FRAC", 0.05))

    dark_frac = (core_v < dark_v_max).mean(axis=1)
    bright_frac = (core_v > bright_v_min).mean(axis=1)
    text_rows = np.where((dark_frac >= min_dark_frac) & (bright_frac >= min_bright_frac))[0]
    if len(text_rows) == 0:
        return None, "no_text_rows"

    runs: List[List[int]] = []
    for r in text_rows:
        r_int = int(r)
        if not runs or r_int > runs[-1][1] + 2:
            runs.append([r_int, r_int])
        else:
            runs[-1][1] = r_int

    min_run_h = max(5, int(vh * 0.006))
    valid_runs = [rn for rn in runs if (rn[1] - rn[0] + 1) >= min_run_h]
    if not valid_runs:
        return None, "no_valid_run"

    pad = max(2, int(vh * 0.003))
    last_diag = "no_pct_vals"
    for y_top, y_bot in reversed(valid_runs):
        y1 = max(0, y_top - pad)
        y2 = min(sh_all, y_bot + pad + 1)
        pill_img = sub[y1:y2, :]
        if pill_img is None or pill_img.size == 0:
            continue
        win_prob, diag = _extract_winrate_from_pill(pill_img, vh)
        if win_prob is not None:
            return win_prob, diag
        last_diag = diag

    return None, last_diag


def parse_zobo_winrate(vp_img: np.ndarray) -> Optional[float]:
    """Đọc tỉ lệ thắng trên nút Chiến Đấu/Fight (VD: '45% + 8%', '80% + 10%', hoặc '45%')."""
    win_prob, _ = parse_zobo_winrate_with_info(vp_img)
    return win_prob


def _detect_card_rarity(card_bgr: np.ndarray) -> str:
    """Xác định độ hiếm (blue, purple, gold, red) từ dải màu nền viền của thẻ cổ vật."""
    if card_bgr is None or card_bgr.size == 0:
        return "unknown"
    ch, cw = card_bgr.shape[:2]
    if ch < 20 or cw < 20:
        return "unknown"

    hsv = cv2.cvtColor(card_bgr, cv2.COLOR_BGR2HSV)
    # Lấy các dải nền ít bị che bởi icon trung tâm và pill dưới đáy
    strips = [
        hsv[int(ch * 0.08):int(ch * 0.22), int(cw * 0.52):int(cw * 0.92)],
        hsv[int(ch * 0.22):int(ch * 0.65), int(cw * 0.80):int(cw * 0.94)],
        hsv[int(ch * 0.56):int(ch * 0.70), int(cw * 0.06):int(cw * 0.24)],
    ]
    sample = np.vstack([s.reshape(-1, 3) for s in strips if s.size > 0])
    if sample.size == 0:
        return "unknown"
    sample_img = sample.reshape(1, -1, 3)

    blue_px = int(cv2.countNonZero(cv2.inRange(
        sample_img,
        np.array(getattr(config, "HSV_PHIEULUU_RARITY_BLUE_LOWER", [95, 95, 110]), dtype=np.uint8),
        np.array(getattr(config, "HSV_PHIEULUU_RARITY_BLUE_UPPER", [118, 255, 255]), dtype=np.uint8),
    )))
    purple_px = int(cv2.countNonZero(cv2.inRange(
        sample_img,
        np.array(getattr(config, "HSV_PHIEULUU_RARITY_PURPLE_LOWER", [130, 110, 95]), dtype=np.uint8),
        np.array(getattr(config, "HSV_PHIEULUU_RARITY_PURPLE_UPPER", [155, 255, 255]), dtype=np.uint8),
    )))
    gold_px = int(cv2.countNonZero(cv2.inRange(
        sample_img,
        np.array(getattr(config, "HSV_PHIEULUU_RARITY_GOLD_LOWER", [15, 115, 150]), dtype=np.uint8),
        np.array(getattr(config, "HSV_PHIEULUU_RARITY_GOLD_UPPER", [32, 255, 255]), dtype=np.uint8),
    )))
    red_m1 = cv2.inRange(
        sample_img,
        np.array(getattr(config, "HSV_PHIEULUU_RARITY_RED_LOWER1", [0, 120, 140]), dtype=np.uint8),
        np.array(getattr(config, "HSV_PHIEULUU_RARITY_RED_UPPER1", [10, 255, 255]), dtype=np.uint8),
    )
    red_m2 = cv2.inRange(
        sample_img,
        np.array(getattr(config, "HSV_PHIEULUU_RARITY_RED_LOWER2", [170, 120, 140]), dtype=np.uint8),
        np.array(getattr(config, "HSV_PHIEULUU_RARITY_RED_UPPER2", [180, 255, 255]), dtype=np.uint8),
    )
    red_px = int(cv2.countNonZero(red_m1 | red_m2))

    counts = {"blue": blue_px, "purple": purple_px, "gold": gold_px, "red": red_px}
    best_rarity = max(counts, key=counts.get)
    if counts[best_rarity] < max(8, int(sample.shape[0] * 0.15)):
        return "unknown"
    return best_rarity


def _detect_card_grade_s(card_bgr: np.ndarray, is_top_clipped: bool = False) -> bool:
    """Kiểm tra góc trên bên trái của thẻ cổ vật có phải huy hiệu hạng 'S' hay không."""
    if card_bgr is None or card_bgr.size == 0:
        return False
    ch, cw = card_bgr.shape[:2]
    y_ratio = float(getattr(config, "PHIEULUU_GRADE_S_BADGE_Y_RATIO", 0.46))
    x_ratio = float(getattr(config, "PHIEULUU_GRADE_S_BADGE_X_RATIO", 0.54))
    if is_top_clipped:
        y_ratio = max(y_ratio, 0.55)
    badge = card_bgr[0:max(6, int(ch * y_ratio)), 0:max(6, int(cw * x_ratio))]
    if badge is None or badge.size == 0:
        return False

    hsv = cv2.cvtColor(badge, cv2.COLOR_BGR2HSV)
    m1 = cv2.inRange(
        hsv,
        np.array(getattr(config, "HSV_PHIEULUU_GRADE_S_LOWER1", [150, 75, 100]), dtype=np.uint8),
        np.array(getattr(config, "HSV_PHIEULUU_GRADE_S_UPPER1", [180, 255, 255]), dtype=np.uint8),
    )
    m2 = cv2.inRange(
        hsv,
        np.array(getattr(config, "HSV_PHIEULUU_GRADE_S_LOWER2", [150, 75, 100]), dtype=np.uint8),
        np.array(getattr(config, "HSV_PHIEULUU_GRADE_S_UPPER2", [180, 255, 255]), dtype=np.uint8),
    )
    mask = m1 | m2
    min_px = max(int(getattr(config, "PHIEULUU_GRADE_S_MIN_PX", 18)), int(ch * cw * 0.003))
    num, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    if num <= 1:
        return False

    s_tpl = load_grade_s_template()
    if s_tpl is None or s_tpl.size == 0:
        for i in range(1, num):
            if int(stats[i, cv2.CC_STAT_AREA]) >= min_px:
                return True
        return False

    thresh = float(getattr(config, "PHIEULUU_GRADE_S_MATCH_THRESHOLD", 0.58))
    for i in range(1, num):
        bx = int(stats[i, cv2.CC_STAT_LEFT])
        by = int(stats[i, cv2.CC_STAT_TOP])
        bw_c = int(stats[i, cv2.CC_STAT_WIDTH])
        bh_c = int(stats[i, cv2.CC_STAT_HEIGHT])
        area = int(stats[i, cv2.CC_STAT_AREA])
        if area < min_px or bh_c < 6 or bw_c < 4:
            continue
        aspect = float(bw_c) / float(max(1, bh_c))
        if is_top_clipped and by <= max(8, int(ch * 0.25)) and area >= max(min_px, 30) and aspect <= 1.80:
            return True
        if not (0.40 <= aspect <= 1.30):
            continue
        glyph_patch = mask[by:by + bh_c, bx:bx + bw_c]
        glyph = cv2.resize(glyph_patch, (16, 20), interpolation=cv2.INTER_NEAREST)
        try:
            score = float(cv2.matchTemplate(glyph, s_tpl, cv2.TM_CCOEFF_NORMED)[0, 0])
        except cv2.error as e:
            logger.warning(f"Lỗi matchTemplate huy hiệu S: {e}")
            continue
        if score >= thresh:
            return True
    return False


def _split_merged_digit_patch(patch_gray: np.ndarray, mask_patch: np.ndarray) -> List[np.ndarray]:
    """Tách đôi một khối chữ số dính ngang bằng thung lũng chiếu đứng quanh tâm."""
    ph, pw = patch_gray.shape[:2]
    if pw < 8:
        return [patch_gray]
    col_ink = (mask_patch > 0).sum(axis=0)
    x_start = max(2, int(pw * 0.30))
    x_end = min(pw - 2, int(pw * 0.70))
    if x_end <= x_start:
        mid = pw // 2
    else:
        rel_idx = int(np.argmin(col_ink[x_start:x_end]))
        mid = x_start + rel_idx
    if mid < 2 or (pw - mid) < 2:
        return [patch_gray]
    return [patch_gray[:, :mid], patch_gray[:, mid:]]


def _parse_card_silver_with_threshold(
    pill_bgr: np.ndarray,
    hsv: np.ndarray,
    gray: np.ndarray,
    max_s: int,
    min_v: int,
    min_score: float,
) -> Optional[int]:
    """Đọc giá trị xu bạc từ pill đen ở một ngưỡng sáng V và điểm khớp tối thiểu cho trước."""
    sh, sw = pill_bgr.shape[:2]
    mask = ((hsv[:, :, 1] < max_s) & (hsv[:, :, 2] > min_v)).astype(np.uint8) * 255
    num, _, stats, _ = cv2.connectedComponentsWithStats(mask)

    comps: List[Tuple[int, int, int, int]] = []
    min_h = max(5, int(sh * 0.18))
    max_h = int(sh * 0.48)
    max_w = int(sw * 0.28)
    for i in range(1, num):
        bx, by, bw_c, bh_c, _ = [int(v) for v in stats[i]]
        if min_h <= bh_c <= max_h and bw_c <= max_w:
            if (by == 0 or (by + bh_c) >= sh) and bw_c > bh_c * 2:
                continue
            comps.append((bx, by, bw_c, bh_c))
    if not comps:
        return None

    comps.sort(key=lambda c: c[0])
    coin_left_lim = int(sw * float(getattr(config, "PHIEULUU_COIN_MAX_LEFT_RATIO", 0.44)))
    if len(comps) >= 2:
        med_h_rest = float(np.median([c[3] for c in comps[1:]]))
        c0_is_left = comps[0][0] < coin_left_lim
        c0_is_big = comps[0][3] > med_h_rest * 1.35 or (
            comps[0][2] > med_h_rest * 1.35 and comps[0][3] > med_h_rest * 1.15
        )
        if c0_is_left and c0_is_big:
            comps = comps[1:]
    if len(comps) >= 2:
        # Dùng cụm bên phải (>= 3 phần tử cuối nếu có) làm chuẩn baseline tránh nhiễu mảnh icon xu bên trái
        ref_slice = comps[-3:] if len(comps) >= 4 else comps
        med_y = float(np.median([c[1] for c in ref_slice]))
        med_h = float(np.median([c[3] for c in ref_slice]))
        comps = [
            c for c in comps
            if abs(c[1] - med_y) <= max(2.0, med_h * 0.25)
            and abs(c[3] - med_h) <= max(2.0, med_h * 0.25)
        ]
    if not comps:
        return None

    med_h_cur = float(np.median([c[3] for c in comps]))
    merge_aspect = float(getattr(config, "PHIEULUU_DIGIT_MERGE_ASPECT_THRESHOLD", 1.08))
    allowed = tuple(str(d) for d in range(10))
    digits: List[str] = []
    for idx_c, (bx, by, bw_c, bh_c) in enumerate(comps):
        patch_gray = gray[by:by + bh_c, bx:bx + bw_c]
        if bw_c > int(bh_c * merge_aspect) and bh_c <= med_h_cur * 1.30:
            sub_patches = _split_merged_digit_patch(patch_gray, mask[by:by + bh_c, bx:bx + bw_c])
        else:
            sub_patches = [patch_gray]
        for sub_g in sub_patches:
            ch, sc = _classify_glyph(sub_g, allowed_chars=allowed)
            if sc < min_score or not ch.isdigit():
                # Nếu mảnh đầu bên trái là mảnh rìa của icon đồng xu (điểm thấp) thì bỏ qua và giữ cụm số
                if idx_c == 0 and bx < coin_left_lim and len(comps) >= 3:
                    digits = []
                    break
                return None
            digits.append(ch)
    return int("".join(digits)) if digits else None


def _parse_card_silver_value(pill_bgr: np.ndarray) -> Optional[int]:
    """Đọc giá trị xu bạc từ pill đen ở đáy một thẻ cổ vật (có thử lại ngưỡng V thấp hơn cho ảnh nhỏ)."""
    if pill_bgr is None or pill_bgr.size == 0:
        return None
    sh = pill_bgr.shape[0]
    hsv = cv2.cvtColor(pill_bgr, cv2.COLOR_BGR2HSV)
    gray = cv2.cvtColor(pill_bgr, cv2.COLOR_BGR2GRAY)
    max_s = int(getattr(config, "PHIEULUU_PILL_WHITE_MAX_S", 85))
    min_v = int(getattr(config, "PHIEULUU_PILL_WHITE_MIN_V", 150))
    min_score = float(getattr(config, "PHIEULUU_DIGIT_MATCH_THRESHOLD", 0.48))

    val = _parse_card_silver_with_threshold(pill_bgr, hsv, gray, max_s, min_v, min_score)
    if val is not None:
        return val

    retry_v = int(getattr(config, "PHIEULUU_BAG_RETRY_WHITE_MIN_V", 130))
    lowres_score = float(getattr(config, "PHIEULUU_DIGIT_MIN_SCORE_LOWRES", 0.42)) if sh <= 26 else min_score
    return _parse_card_silver_with_threshold(pill_bgr, hsv, gray, max_s, retry_v, lowres_score)


def _build_dynamic_bag_row_specs(y_shift: float) -> List[Tuple[Tuple[float, float], Tuple[float, float]]]:
    """Sinh danh sách cặp (pill_y_rel, card_y_rel) từ hàng đáy đi ngược lên trên tới mép màn hình."""
    row_y_rels = getattr(
        config,
        "PHIEULUU_BAG_ROW_Y_RELS",
        ((0.123, 0.156), (0.209, 0.242), (0.295, 0.328), (0.382, 0.415)),
    )
    card_y_rels = getattr(
        config,
        "PHIEULUU_BAG_CARD_Y_RELS",
        ((0.066, 0.156), (0.152, 0.242), (0.238, 0.328), (0.324, 0.415)),
    )
    stride = float(getattr(config, "PHIEULUU_BAG_ROW_STRIDE_Y", 0.086))
    max_rows = int(getattr(config, "PHIEULUU_BAG_MAX_ROWS", 9))
    min_vis_y2 = float(getattr(config, "PHIEULUU_BAG_MIN_VISIBLE_ROW_Y2", 0.035))

    specs: List[Tuple[Tuple[float, float], Tuple[float, float]]] = []
    # Giữ nguyên 4 hàng chuẩn ở đầu, rồi mở rộng thêm các hàng phía trên (hàng 5 ở MONSTER, tới 9 hàng ở IN_DUNGEON)
    base_len = min(len(row_y_rels), len(card_y_rels))
    for r_idx in range(base_len - 1, -1, -1):
        ry1 = row_y_rels[r_idx][0] + y_shift
        ry2 = row_y_rels[r_idx][1] + y_shift
        cy1 = card_y_rels[r_idx][0] + y_shift
        cy2 = card_y_rels[r_idx][1] + y_shift
        if ry2 >= min_vis_y2:
            specs.append(((ry1, ry2), (max(0.0, cy1), cy2)))

    top_pill = row_y_rels[0]
    top_card = card_y_rels[0]
    for extra_idx in range(1, max(1, max_rows - base_len + 1)):
        offset = stride * float(extra_idx)
        ry1 = top_pill[0] - offset + y_shift
        ry2 = top_pill[1] - offset + y_shift
        cy1 = top_card[0] - offset + y_shift
        cy2 = top_card[1] - offset + y_shift
        if ry2 < min_vis_y2:
            break
        specs.append(((max(0.0, ry1), ry2), (max(0.0, cy1), cy2)))
    return specs


def _parse_backpack_frame_with_meta(
    vp_img: np.ndarray,
    multiplier: int = 1,
) -> Tuple[List[BackpackSlot], bool]:
    """Quét lưới động từ đáy lên trên trong popup Balo (trả về danh sách slot và cờ chạm trần màn hình)."""
    if vp_img is None or vp_img.size == 0:
        return [], False

    col_x_rels = getattr(
        config,
        "PHIEULUU_BAG_COL_X_RELS",
        ((0.055, 0.170), (0.200, 0.315), (0.350, 0.465), (0.495, 0.610)),
    )
    card_x_rels = getattr(
        config,
        "PHIEULUU_BAG_CARD_X_RELS",
        ((0.030, 0.160), (0.175, 0.305), (0.322, 0.452), (0.468, 0.598)),
    )
    fallback_vals = getattr(
        config,
        "PHIEULUU_RARITY_FALLBACK_VALUES",
        {"blue": 480.0, "purple": 1800.0, "gold": 3150.0, "red": 7500.0, "unknown": 1000.0},
    )
    max_s = int(getattr(config, "PHIEULUU_PILL_WHITE_MAX_S", 85))
    min_v = int(getattr(config, "PHIEULUU_PILL_WHITE_MIN_V", 150))
    top_clip_thresh = float(getattr(config, "PHIEULUU_BAG_TOP_CLIPPED_Y_THRESHOLD", 0.015))
    num_cols = len(col_x_rels)

    # Neo cả X và Y theo vị trí nút Ba lô thực tế (tự bù sai số viền giả lập & dịch xuống ở IN_DUNGEON)
    x_shift = 0.0
    y_shift = 0.0
    tpls = load_templates()
    gray_vp = cv2.cvtColor(vp_img, cv2.COLOR_BGR2GRAY)
    bag_m = _match_first_template(gray_vp, tpls, ("bag_icon",), (0.01, 0.42, 0.28, 0.94), thresh=0.58)
    if bag_m is not None:
        vh = float(max(1, vp_img.shape[0]))
        vw = float(max(1, vp_img.shape[1]))
        bag_x_rel = float(bag_m[1][0]) / vw
        bag_y_rel = float(bag_m[1][1]) / vh
        ref_x = float(getattr(config, "PHIEULUU_BAG_ANCHOR_REF_X", 0.092))
        max_xs = float(getattr(config, "PHIEULUU_BAG_MAX_X_SHIFT", 0.030))
        raw_xs = bag_x_rel - ref_x
        if abs(raw_xs) <= max_xs:
            x_shift = raw_xs
        if bag_y_rel >= float(getattr(config, "PHIEULUU_BAG_DUNGEON_MIN_Y", 0.650)):
            y_shift = bag_y_rel - float(getattr(config, "PHIEULUU_BAG_ANCHOR_REF_Y", 0.504))

    row_specs = _build_dynamic_bag_row_specs(y_shift)
    rows_found: List[List[Tuple[int, float, str, bool, bool]]] = []
    top_row_cy1 = 1.0

    for (ry1, ry2), (cy1, cy2) in row_specs:
        is_row_top_clipped = cy1 <= top_clip_thresh
        row_items: List[Tuple[int, float, str, bool, bool]] = []
        digit_hits = 0
        known_rarity_hits = 0
        for c_idx, (rx1, rx2) in enumerate(col_x_rels):
            cx1, cx2 = card_x_rels[c_idx]
            pill_bgr, _, _ = _crop_rel(vp_img, (rx1 + x_shift, ry1, rx2 + x_shift, ry2))
            card_bgr, _, _ = _crop_rel(vp_img, (cx1 + x_shift, cy1, cx2 + x_shift, cy2))
            if pill_bgr is None or card_bgr is None:
                continue

            # Kiểm tra ô có thẻ thật hay ô trống: nền pill đen + chữ số trắng rõ ràng
            phsv = cv2.cvtColor(pill_bgr, cv2.COLOR_BGR2HSV)
            dark_ratio = float((phsv[:, :, 2] < 65).mean())
            white_px = int(((phsv[:, :, 1] < max_s) & (phsv[:, :, 2] > min_v)).sum())
            min_dark_ratio = float(getattr(config, "PHIEULUU_PILL_MIN_DARK_RATIO", 0.12))
            if white_px < 12 or dark_ratio < min_dark_ratio:
                continue

            rarity = _detect_card_rarity(card_bgr)
            if rarity != "unknown":
                known_rarity_hits += 1
            is_s = _detect_card_grade_s(card_bgr, is_top_clipped=is_row_top_clipped)
            parsed_val = _parse_card_silver_value(pill_bgr)
            if parsed_val is not None:
                if parsed_val < 10:
                    continue
                digit_hits += 1
                row_items.append((c_idx, float(parsed_val), rarity, is_s, False))
            else:
                if rarity == "unknown":
                    continue
                fb_val = float(fallback_vals.get(rarity, 1000.0)) * float(max(1, multiplier))
                row_items.append((c_idx, fb_val, rarity, is_s, True))

        if not rows_found:
            # Hàng đáy cho phép nhận 1..4 món xếp liên tiếp từ cột 0 (kể cả khi 1 món duy nhất bị fallback)
            cols_seq = [it[0] for it in row_items]
            is_contiguous_from_zero = bool(cols_seq) and cols_seq == list(range(len(cols_seq)))
            if digit_hits == 0 and not is_contiguous_from_zero:
                continue
        else:
            if digit_hits == 0 or len(row_items) < num_cols:
                break
            if is_row_top_clipped and known_rarity_hits < max(2, num_cols - 1):
                break

        rows_found.append(row_items)
        top_row_cy1 = cy1

    is_top_clipped = bool(rows_found) and (top_row_cy1 <= top_clip_thresh) and (len(rows_found[-1]) >= num_cols)
    rows_found.reverse()
    slots: List[BackpackSlot] = []
    for logical_r, row_items in enumerate(rows_found):
        for c_idx, val, rarity, is_s, used_fb in row_items:
            slots.append(
                BackpackSlot(
                    row=logical_r,
                    col=c_idx,
                    value=val,
                    rarity=rarity,
                    is_grade_s=is_s,
                    used_fallback=used_fb,
                )
            )
    return slots, is_top_clipped


def parse_backpack_frame(vp_img: np.ndarray, multiplier: int = 1) -> List[BackpackSlot]:
    """Quét lưới động 1..9 hàng x 4 cột trong popup Balo đang mở (neo từ đáy lên trên)."""
    slots, _ = _parse_backpack_frame_with_meta(vp_img, multiplier=multiplier)
    return slots


def _tap_backpack_button(
    adb: ADBManager,
    vp: Tuple[int, int, int, int],
    vp_img: np.ndarray,
    log_cb: Optional[Callable[[str], None]] = None,
    desc: str = "Mở Ba lô",
    fallback_y_rel: Optional[float] = None,
) -> None:
    """Tìm icon Ba lô bằng template matching và chạm vào (hỗ trợ cả MONSTER lẫn IN_DUNGEON)."""
    gw_l, gw_t, gw_w, gw_h = vp
    tpls = load_templates()
    gray = cv2.cvtColor(vp_img, cv2.COLOR_BGR2GRAY) if vp_img is not None and vp_img.size > 0 else None
    bag_thresh = float(getattr(config, "PHIEULUU_BAG_ICON_MATCH_THRESHOLD", 0.55))
    m = _match_first_template(gray, tpls, ("bag_icon",), (0.01, 0.42, 0.28, 0.94), thresh=bag_thresh) if gray is not None else None
    if m is not None:
        _, (cx, cy, _, _) = m
        _adb_tap(adb, vp, gw_l + cx, gw_t + cy, desc, log_cb)
    else:
        fx = int(gw_l + gw_w * getattr(config, "PHIEULUU_BAG_BTN_REL_X", 0.095))
        fb_y = fallback_y_rel if fallback_y_rel is not None else getattr(config, "PHIEULUU_BAG_BTN_REL_Y", 0.502)
        fy = int(gw_t + gw_h * float(fb_y))
        _adb_tap(adb, vp, fx, fy, desc, log_cb)


def _grab_vp_frame(sct: object, vp: Tuple[int, int, int, int]) -> Optional[np.ndarray]:
    """Chụp lại toàn bộ vùng viewport hiện tại."""
    gw_l, gw_t, gw_w, gw_h = vp
    return safe_grab(sct, {"left": gw_l, "top": gw_t, "width": gw_w, "height": gw_h})


def _group_slots_by_row(
    slots: List[BackpackSlot],
) -> Tuple[List[List[Tuple[float, str, bool]]], List[List[BackpackSlot]]]:
    """Nhóm danh sách BackpackSlot theo chỉ số hàng tăng dần để hỗ trợ cuộn nhiều hàng."""
    row_ids = sorted(set(s.row for s in slots))
    sigs: List[List[Tuple[float, str, bool]]] = []
    buckets: List[List[BackpackSlot]] = []
    for r_id in row_ids:
        r_items = [s for s in slots if s.row == r_id]
        buckets.append(r_items)
        sigs.append([(s.value, s.rarity, s.is_grade_s) for s in r_items])
    return sigs, buckets


def _build_backpack_summary(
    slots: List[BackpackSlot],
    is_top_clipped: bool = False,
    merged_from_cache: bool = False,
    hidden_top_count: int = 0,
) -> BackpackSummary:
    """Tổng hợp các chỉ số từ danh sách BackpackSlot."""
    return BackpackSummary(
        item_count=len(slots),
        total_silver=float(sum(s.value for s in slots)),
        has_s_grade=any(s.is_grade_s for s in slots),
        fallback_count=sum(1 for s in slots if s.used_fallback),
        rarities=[s.rarity for s in slots],
        slot_values=[int(round(s.value)) for s in slots],
        slots=list(slots),
        is_top_clipped=is_top_clipped,
        merged_from_cache=merged_from_cache,
        hidden_top_count=hidden_top_count,
    )


def merge_clipped_backpack(
    cached_slots: Optional[List[BackpackSlot]],
    monster_slots: List[BackpackSlot],
) -> Tuple[List[BackpackSlot], int]:
    """
    Ghép phần cổ vật phía trên bị che mất ở màn MONSTER từ snapshot IN_DUNGEON ngay trước đó.
    Trả về (danh_sach_day_du, so_mon_bi_che_duoc_bo_sung).
    """
    if not cached_slots or len(cached_slots) <= len(monster_slots) or not monster_slots:
        return list(monster_slots), 0

    prefix_len = len(cached_slots) - len(monster_slots)
    cached_tail = cached_slots[prefix_len:]
    matched = 0
    for c_slot, m_slot in zip(cached_tail, monster_slots):
        same_rarity = (
            c_slot.rarity != "unknown"
            and m_slot.rarity != "unknown"
            and c_slot.rarity == m_slot.rarity
        )
        close_value = (
            not c_slot.used_fallback
            and not m_slot.used_fallback
            and abs(c_slot.value - m_slot.value) <= max(50.0, max(c_slot.value, m_slot.value) * 0.15)
        )
        if same_rarity or close_value:
            matched += 1

    if float(matched) / float(len(monster_slots)) < 0.70:
        return list(monster_slots), 0

    combined: List[BackpackSlot] = []
    for c_slot in cached_slots[:prefix_len]:
        combined.append(
            BackpackSlot(
                row=c_slot.row,
                col=c_slot.col,
                value=c_slot.value,
                rarity=c_slot.rarity,
                is_grade_s=c_slot.is_grade_s,
                used_fallback=c_slot.used_fallback,
            )
        )
    for c_slot, m_slot in zip(cached_tail, monster_slots):
        use_cached_val = m_slot.used_fallback and not c_slot.used_fallback
        combined.append(
            BackpackSlot(
                row=c_slot.row,
                col=m_slot.col,
                value=c_slot.value if use_cached_val else m_slot.value,
                rarity=m_slot.rarity if m_slot.rarity != "unknown" else c_slot.rarity,
                is_grade_s=bool(c_slot.is_grade_s or m_slot.is_grade_s),
                used_fallback=c_slot.used_fallback if use_cached_val else m_slot.used_fallback,
            )
        )
    return combined, prefix_len


def _try_close_open_backpack(
    adb: ADBManager,
    vp: Tuple[int, int, int, int],
    vp_img: np.ndarray,
    run_state: AdventureRunState,
    stop_event: threading.Event,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Optional[BackpackSummary]:
    """
    Kiểm tra nếu popup Ba lô đang mở sẵn trên màn hình thì đọc cache miễn phí và bấm nút Ba lô để đóng lại.
    Giúp tránh bị kẹt chạm vùng an toàn (0.15, 0.35) khi người chơi tự mở Ba lô giữa trận.
    """
    open_slots, is_top_clipped = _parse_backpack_frame_with_meta(vp_img, multiplier=run_state.multiplier)
    if not open_slots:
        return None
    summary = _build_backpack_summary(open_slots, is_top_clipped=is_top_clipped)
    if not is_top_clipped:
        run_state.cached_backpack_slots = list(summary.slots)
        run_state.last_known_item_count = summary.item_count
        run_state.bag_dirty = False
    else:
        run_state.last_known_item_count = max(run_state.last_known_item_count, summary.item_count)

    _tap_backpack_button(
        adb,
        vp,
        vp_img,
        log_cb=log_cb,
        desc="Đóng Ba lô đang mở",
        fallback_y_rel=float(getattr(config, "PHIEULUU_BAG_DUNGEON_BTN_REL_Y", 0.867)),
    )
    _sleep(float(getattr(config, "PHIEULUU_DELAY_AFTER_BAG_CLOSE", 0.30)), stop_event)
    return summary


def scan_backpack_with_scroll(
    adb: ADBManager,
    sct: object,
    vp: Tuple[int, int, int, int],
    vp_img: np.ndarray,
    multiplier: int,
    stop_event: threading.Event,
    log_cb: Optional[Callable[[str], None]] = None,
    allow_scroll: bool = True,
    fallback_y_rel: Optional[float] = None,
    desc: str = "Mở Ba lô kiểm tra đồ",
) -> Optional[BackpackSummary]:
    """
    Mở Ba lô, đọc toàn bộ cổ vật (hỗ trợ popup tự giãn 1..9 hàng và cuộn nếu cần), rồi đóng Ba lô.
    Trả về None nếu không mở/đọc được Ba lô để kích hoạt Fail-safe.
    """
    # Nếu Ba lô đã mở sẵn từ trước thì đọc trực tiếp, tránh chạm nhầm thành đóng ngay bước đầu
    slots, is_top_clipped = _parse_backpack_frame_with_meta(vp_img, multiplier=multiplier)
    if slots:
        bag_img = vp_img
    else:
        _tap_backpack_button(
            adb, vp, vp_img, log_cb=log_cb, desc=desc, fallback_y_rel=fallback_y_rel
        )
        if _sleep(float(getattr(config, "PHIEULUU_DELAY_AFTER_BAG_OPEN", 0.75)), stop_event):
            return None

        bag_img = _grab_vp_frame(sct, vp)
        if bag_img is None or bag_img.size == 0:
            return None

        slots, is_top_clipped = _parse_backpack_frame_with_meta(bag_img, multiplier=multiplier)
        if not slots:
            # Thử chạm mở lại 1 lần phòng trường hợp chạm đầu bị trễ
            _tap_backpack_button(
                adb, vp, vp_img, log_cb=None, desc="", fallback_y_rel=fallback_y_rel
            )
            if _sleep(float(getattr(config, "PHIEULUU_DELAY_AFTER_BAG_OPEN", 0.75)), stop_event):
                return None
            bag_img = _grab_vp_frame(sct, vp)
            if bag_img is None or bag_img.size == 0:
                return None
            slots, is_top_clipped = _parse_backpack_frame_with_meta(bag_img, multiplier=multiplier)
            if not slots:
                return None

    collected: List[BackpackSlot] = list(slots)
    prev_sigs, _ = _group_slots_by_row(slots)
    num_cols = len(getattr(config, "PHIEULUU_BAG_COL_X_RELS", ((0.055, 0.170), (0.200, 0.315), (0.350, 0.465), (0.495, 0.610))))

    # Chỉ thử cuộn xuống khi popup không bị chạm trần và hàng cuối cùng đã đầy đủ 4 cột
    if allow_scroll and not is_top_clipped and len(slots) >= 8 and len(prev_sigs[-1]) >= num_cols:
        gw_l, gw_t, gw_w, gw_h = vp
        sx = int(gw_l + gw_w * float(getattr(config, "PHIEULUU_BAG_SWIPE_X_REL", 0.315)))
        sy_bot = int(gw_t + gw_h * float(getattr(config, "PHIEULUU_BAG_SWIPE_BOTTOM_Y_REL", 0.395)))
        sy_top = int(gw_t + gw_h * float(getattr(config, "PHIEULUU_BAG_SWIPE_TOP_Y_REL", 0.220)))
        dur_ms = int(getattr(config, "PHIEULUU_BAG_SWIPE_DURATION_MS", 450))
        max_scrolls = int(getattr(config, "PHIEULUU_BAG_MAX_SCROLLS", 5))
        diff_thresh = float(getattr(config, "PHIEULUU_BAG_SCROLL_DIFF_THRESHOLD", 4.5))
        popup_roi = getattr(config, "PHIEULUU_BAG_POPUP_ROI_REL", (0.025, 0.130, 0.620, 0.430))

        prev_full_crop, _, _ = _crop_rel(bag_img, popup_roi)
        for _ in range(max_scrolls):
            if stop_event.is_set():
                break
            _adb_swipe(adb, vp, sx, sy_bot, sx, sy_top, dur_ms)
            if _sleep(float(getattr(config, "PHIEULUU_DELAY_AFTER_BAG_SCROLL", 0.45)), stop_event):
                break

            next_img = _grab_vp_frame(sct, vp)
            if next_img is None or next_img.size == 0:
                break
            cur_full_crop, _, _ = _crop_rel(next_img, popup_roi)
            if prev_full_crop is not None and cur_full_crop is not None and prev_full_crop.shape == cur_full_crop.shape:
                frame_diff = float(cv2.absdiff(prev_full_crop, cur_full_crop).mean())
                if frame_diff < diff_thresh:
                    break

            next_slots, _ = _parse_backpack_frame_with_meta(next_img, multiplier=multiplier)
            if not next_slots:
                break
            next_sigs, next_buckets = _group_slots_by_row(next_slots)

            # Tìm số hàng gối đầu (suffix của khung trước == prefix của khung sau)
            overlap = 0
            max_k = min(len(prev_sigs), len(next_sigs))
            for k in range(max_k, 0, -1):
                if prev_sigs[-k:] == next_sigs[:k]:
                    overlap = k
                    break

            if overlap == len(next_sigs):
                break
            new_rows = next_buckets[overlap:]
            for row_items in new_rows:
                collected.extend(row_items)

            prev_full_crop = cur_full_crop
            prev_sigs = next_sigs
            if len(next_sigs[-1]) < num_cols:
                break

    # Đóng Ba lô lại bằng cách chạm lại icon Ba lô
    _tap_backpack_button(adb, vp, vp_img, log_cb=None, desc="", fallback_y_rel=fallback_y_rel)
    _sleep(float(getattr(config, "PHIEULUU_DELAY_AFTER_BAG_CLOSE", 0.25)), stop_event)

    return _build_backpack_summary(collected, is_top_clipped=is_top_clipped)


def detect_active_buff_from_popup(vp_img: np.ndarray) -> Optional[str]:
    """
    Hook nhận diện Buff từ popup nhận thưởng (Golden Touch, Rule of Threes, Divine Protection).
    Trả về tên Buff nếu khớp template trong assets, ngược lại None.
    """
    if vp_img is None or vp_img.size == 0:
        return None
    tpls = load_templates()
    gray = cv2.cvtColor(vp_img, cv2.COLOR_BGR2GRAY)
    for buff_key in ("buff_golden_touch", "buff_rule_of_threes", "buff_divine_protection"):
        tpl = tpls.get(buff_key)
        if tpl is not None and tpl.size > 0:
            m = find_template_flex(gray, tpl, (0.20, 0.25, 0.80, 0.65), thresh=0.72)
            if m is not None:
                return buff_key.replace("buff_", "")
    return None


def decide_zobo_action(
    strategy: str,
    stage: int,
    torch_bonus: int,
    multiplier: int,
    win_prob: Optional[float],
    backpack: Optional[BackpackSummary],
    active_buff: Optional[str] = None,
) -> DecisionResult:
    """
    Tính toán quyết định Chiến Đấu ('FIGHT') hay Rút Lui ('FLEE') khi gặp Zobo.
    Hoàn toàn tách biệt với OpenCV để dễ kiểm thử và đảm bảo chính xác toán học.
    """
    max_eff = int(getattr(config, "PHIEULUU_MAX_EFFECTIVE_STAGE", 28))
    eff_stage = min(max_eff, max(2, int(stage) + max(0, int(torch_bonus))))

    if strategy == "always_fight":
        return DecisionResult("FIGHT", "Chiến lược: Luôn Đánh", effective_stage=eff_stage)

    if active_buff in ("golden_touch", "rule_of_threes") and getattr(config, "PHIEULUU_BUFF_ALWAYS_FIGHT", True):
        return DecisionResult("FIGHT", f"Đang giữ Buff ({active_buff}) -> Luôn Đánh", effective_stage=eff_stage)

    if strategy in ("protect_s", "smart_hybrid") and backpack is not None and backpack.has_s_grade:
        return DecisionResult("FLEE", "Phát hiện cổ vật hạng S -> Rút lui bảo toàn", effective_stage=eff_stage)

    if strategy == "protect_s":
        return DecisionResult("FIGHT", "Balo không có hạng S -> Chiến Đấu", effective_stage=eff_stage)

    failsafe = str(getattr(config, "PHIEULUU_FAILSAFE_ACTION", "FIGHT"))
    if win_prob is None or backpack is None:
        return DecisionResult(failsafe, "Lỗi đọc dữ liệu -> Fail-safe Chiến Đấu", effective_stage=eff_stage)

    gain_table = getattr(config, "PHIEULUU_TOTAL_GAIN_BY_STAGE", {})
    base_gain = float(gain_table.get(eff_stage, 11094.2496))
    expected_gain = base_gain * float(max(1, int(multiplier))) * float(win_prob)

    drop_ratio = float(getattr(config, "PHIEULUU_LOSS_DROP_RATIO", 0.30))
    min_items = int(getattr(config, "PHIEULUU_LOSS_MIN_ITEMS", 1))
    n_items = int(backpack.item_count)
    if n_items > 0:
        dropped = max(min_items, int(n_items * drop_ratio))
        dropped = min(n_items, dropped)
        loss_ratio = float(dropped) / float(n_items)
    else:
        loss_ratio = drop_ratio

    expected_loss = float(backpack.total_silver) * loss_ratio * (1.0 - float(win_prob))
    ev_diff = expected_gain - expected_loss

    if ev_diff > 0.0:
        return DecisionResult(
            action="FIGHT",
            reason=f"EV dương (+{ev_diff:,.0f} bạc)",
            expected_gain=expected_gain,
            expected_loss=expected_loss,
            ev_diff=ev_diff,
            effective_stage=eff_stage,
            loss_ratio=loss_ratio,
        )
    return DecisionResult(
        action="FLEE",
        reason=f"EV âm ({ev_diff:,.0f} bạc)",
        expected_gain=expected_gain,
        expected_loss=expected_loss,
        ev_diff=ev_diff,
        effective_stage=eff_stage,
        loss_ratio=loss_ratio,
    )


def _tap_monster_action(
    adb: ADBManager,
    vp: Tuple[int, int, int, int],
    vp_img: np.ndarray,
    action: str,
    center_pt: Optional[Tuple[int, int]],
    log_cb: Callable[[str], None],
) -> None:
    """Thực hiện bấm nút Chiến Đấu hoặc Rút Lui dựa trên template hoặc tọa độ chuẩn."""
    gw_l, gw_t, gw_w, gw_h = vp
    if action == "FLEE":
        tpls = load_templates()
        gray = cv2.cvtColor(vp_img, cv2.COLOR_BGR2GRAY) if vp_img is not None and vp_img.size > 0 else None
        m = _match_first_template(
            gray,
            tpls,
            ("monster_flee_icon", "rut_lui_en"),
            (0.02, 0.55, 0.50, 0.96),
            thresh=0.65,
        ) if gray is not None else None
        if m is not None:
            _, (fx, fy, _, _) = m
            cx, cy = gw_l + fx, gw_t + fy
        else:
            cx = int(gw_l + gw_w * getattr(config, "PHIEULUU_FLEE_REL_X", 0.255))
            cy = int(gw_t + gw_h * getattr(config, "PHIEULUU_FLEE_REL_Y", 0.785))
        _adb_tap(adb, vp, cx, cy, "Rút Lui", log_cb)
        return

    cx = gw_l + (center_pt[0] if center_pt is not None else int(gw_w * config.PHIEULUU_FIGHT_REL_X))
    cy = gw_t + (center_pt[1] if center_pt is not None else int(gw_h * config.PHIEULUU_FIGHT_REL_Y))
    _adb_tap(adb, vp, cx, cy, "Chiến Đấu", log_cb)


def run_adventure_loop(
    adb: ADBManager,
    get_vp_func: Callable[[], Optional[Tuple[int, int, int, int]]],
    stop_event: threading.Event,
    log_cb: Callable[[str], None],
    capture_mode: str = "mss",
    strategy: Optional[str] = None,
    torch_bonus_override: Optional[int] = None,
) -> None:
    """Vòng lặp chính của Auto Phiêu Lưu Thông Minh (hỗ trợ 'mss' và 'adb' chạy ngầm)."""
    active_strategy = strategy if strategy in getattr(config, "PHIEULUU_STRATEGIES", ()) else getattr(
        config, "PHIEULUU_DEFAULT_STRATEGY", "silver_ev"
    )
    cap_desc = "Chạy ngầm ADB" if capture_mode == "adb" else "Hiển thị MSS"
    torch_bonus_fixed = (
        int(torch_bonus_override)
        if torch_bonus_override is not None
        else int(getattr(config, "PHIEULUU_DEFAULT_TORCH_BONUS", 0))
    )
    log_cb(f"Khởi động Auto Phiêu Lưu ({cap_desc} · Chiến lược: {active_strategy} · Đuốc: +{torch_bonus_fixed})...")

    sct = create_capture_session(adb, capture_mode)
    active_get_vp = make_adb_viewport_getter(sct, adb) if capture_mode == "adb" else get_vp_func

    run_state = AdventureRunState()
    runs_count = 0
    advances_count = 0
    relics_count = 0
    last_known_state = "UNKNOWN"
    last_known_state_time = time.time()
    same_state_count = 0

    while not stop_event.is_set():
        vp = active_get_vp()
        if not vp:
            log_cb("Chờ phát hiện cửa sổ game...")
            if _sleep(1.0, stop_event):
                break
            continue

        gw_l, gw_t, gw_w, gw_h = vp
        vp_img = safe_grab(sct, {"left": gw_l, "top": gw_t, "width": gw_w, "height": gw_h})
        if vp_img is None or vp_img.size == 0:
            _sleep(0.3, stop_event)
            continue

        state, _, center_pt = classify_screen_flex(vp_img)
        now = time.time()

        if state != "UNKNOWN":
            last_known_state_time = now
            if state == last_known_state:
                same_state_count += 1
            else:
                same_state_count = 1
                last_known_state = state
        else:
            same_state_count = 0

        if state == "LOBBY":
            run_state.reset_run()
            detected_mult = parse_multiplier(vp_img, is_lobby=True)
            if detected_mult is not None:
                run_state.multiplier = detected_mult

            cx = gw_l + (center_pt[0] if center_pt is not None else int(gw_w * config.PHIEULUU_START_REL_X))
            cy = gw_t + (center_pt[1] if center_pt is not None else int(gw_h * config.PHIEULUU_START_REL_Y))
            runs_count += 1
            log_cb(f"Sảnh chính (Lượt #{runs_count} · {run_state.multiplier}x · Đuốc +{torch_bonus_fixed}): Bắt đầu!")
            _adb_tap(adb, vp, cx, cy, "Bắt Đầu", log_cb)
            _sleep(config.PHIEULUU_DELAY_AFTER_START, stop_event)
            continue

        elif state == "IN_DUNGEON":
            parsed_st = parse_stage_number(vp_img)
            if parsed_st is not None:
                run_state.stage = parsed_st
            parsed_mult = parse_multiplier(vp_img, is_lobby=False)
            if parsed_mult is not None:
                run_state.multiplier = parsed_mult

            # Nếu người chơi (hoặc thao tác trước đó) đang mở Ba lô ở màn đi hầm -> đồng bộ cache & đóng Ba lô trước
            closed_summary = _try_close_open_backpack(adb, vp, vp_img, run_state, stop_event, log_cb=None)
            if closed_summary is not None:
                same_state_count = 0
                log_cb(
                    f"[Ba lô đang mở ở Chặng {run_state.stage}] Đã đọc {closed_summary.item_count} món "
                    f"({closed_summary.total_silver:,.0f} bạc) và đóng Ba lô để đi tiếp..."
                )
                continue

            max_retries = getattr(config, "PHIEULUU_SAME_STATE_MAX_RETRIES", 6)
            if same_state_count > max_retries:
                log_cb(f"[Cảnh báo] Bấm 'Tiến Lên' {same_state_count} lần liên tiếp mà chưa đổi cảnh.")
                log_cb("[Chống kẹt] Có thể ĐÃ HẾT ĐUỐC hoặc lag -> Chạm nhẹ điểm an toàn...")
                cx = int(gw_l + gw_w * config.PHIEULUU_DISMISS_REL_X)
                cy = int(gw_t + gw_h * config.PHIEULUU_DISMISS_REL_Y)
                _adb_tap(adb, vp, cx, cy, "Chạm an toàn", log_cb)
                same_state_count = 0
                _sleep(1.0, stop_event)
                continue

            sync_min_items = int(getattr(config, "PHIEULUU_BAG_DUNGEON_SYNC_MIN_ITEMS", 12))
            need_bag_check = active_strategy != "always_fight" and not (
                run_state.active_buff in ("golden_touch", "rule_of_threes")
                and getattr(config, "PHIEULUU_BUFF_ALWAYS_FIGHT", True)
            )
            should_sync_dungeon_bag = need_bag_check and (
                (run_state.bag_dirty and run_state.last_known_item_count >= sync_min_items)
                or (run_state.cached_backpack_slots is None and run_state.stage >= sync_min_items)
            )
            if should_sync_dungeon_bag:
                dungeon_bag = scan_backpack_with_scroll(
                    adb,
                    sct,
                    vp,
                    vp_img,
                    run_state.multiplier,
                    stop_event,
                    log_cb=None,
                    allow_scroll=False,
                    fallback_y_rel=float(getattr(config, "PHIEULUU_BAG_DUNGEON_BTN_REL_Y", 0.867)),
                    desc="Đồng bộ Ba lô (IN_DUNGEON)",
                )
                if dungeon_bag is not None:
                    run_state.cached_backpack_slots = list(dungeon_bag.slots)
                    run_state.last_known_item_count = dungeon_bag.item_count
                    run_state.bag_dirty = False
                    log_cb(
                        f"[Đồng bộ Ba lô Chặng {run_state.stage}] "
                        f"{dungeon_bag.item_count} món ({dungeon_bag.total_silver:,.0f} bạc, "
                        f"S: {'Có' if dungeon_bag.has_s_grade else 'Không'})"
                    )

            cx = gw_l + (center_pt[0] if center_pt is not None else int(gw_w * config.PHIEULUU_ADVANCE_REL_X))
            cy = gw_t + (center_pt[1] if center_pt is not None else int(gw_h * config.PHIEULUU_ADVANCE_REL_Y))
            advances_count += 1
            log_cb(f"Chặng {run_state.stage} ({run_state.multiplier}x): Bấm 'Tiến Lên' (Bước {advances_count})")
            _adb_tap(adb, vp, cx, cy, "Tiến Lên", log_cb)
            run_state.stage += 1
            _sleep(config.PHIEULUU_DELAY_AFTER_ADVANCE, stop_event)
            continue

        elif state == "POPUP_RELIC":
            detected_buff = detect_active_buff_from_popup(vp_img)
            if detected_buff is not None:
                run_state.active_buff = detected_buff
                log_cb(f"Nhận Buff: {detected_buff}!")
            else:
                if run_state.active_buff in ("golden_touch", "rule_of_threes"):
                    run_state.active_buff = None
                run_state.bag_dirty = True
                relics_count += 1
                log_cb(f"Nhận Cổ vật #{relics_count} -> Chờ timing hoạt ảnh...")

            if _sleep(config.PHIEULUU_DELAY_POPUP_TIMING, stop_event):
                break
            cx = int(gw_l + gw_w * config.PHIEULUU_DISMISS_REL_X)
            cy = int(gw_t + gw_h * config.PHIEULUU_DISMISS_REL_Y)
            _adb_tap(adb, vp, cx, cy, "Đóng Popup bảo vật", log_cb)
            _sleep(config.PHIEULUU_DELAY_AFTER_DISMISS, stop_event)
            continue

        elif state == "MONSTER":
            parsed_st = parse_stage_number(vp_img)
            if parsed_st is not None:
                run_state.stage = parsed_st
            parsed_mult = parse_multiplier(vp_img, is_lobby=False)
            if parsed_mult is not None:
                run_state.multiplier = parsed_mult

            torch_bonus = torch_bonus_fixed

            if active_strategy == "always_fight":
                decision = decide_zobo_action(
                    active_strategy, run_state.stage, torch_bonus, run_state.multiplier, None, None, run_state.active_buff
                )
            elif run_state.active_buff in ("golden_touch", "rule_of_threes") and getattr(config, "PHIEULUU_BUFF_ALWAYS_FIGHT", True):
                decision = decide_zobo_action(
                    active_strategy, run_state.stage, torch_bonus, run_state.multiplier, None, None, run_state.active_buff
                )
            else:
                win_prob, wr_info = parse_zobo_winrate_with_info(vp_img)
                if win_prob is None:
                    if _sleep(float(getattr(config, "PHIEULUU_DELAY_AFTER_MONSTER_SETTLE", 0.35)), stop_event):
                        break
                    vp_retry = _grab_vp_frame(sct, vp)
                    if vp_retry is not None and vp_retry.size > 0:
                        vp_img = vp_retry
                        win_prob, wr_info = parse_zobo_winrate_with_info(vp_img)

                bag_summary = scan_backpack_with_scroll(
                    adb, sct, vp, vp_img, run_state.multiplier, stop_event, log_cb=log_cb
                )
                if bag_summary is not None:
                    if bag_summary.is_top_clipped and run_state.cached_backpack_slots and not run_state.bag_dirty:
                        merged_slots, hidden_cnt = merge_clipped_backpack(
                            run_state.cached_backpack_slots, bag_summary.slots
                        )
                        if hidden_cnt > 0:
                            bag_summary = _build_backpack_summary(
                                merged_slots,
                                is_top_clipped=True,
                                merged_from_cache=True,
                                hidden_top_count=hidden_cnt,
                            )
                    if not bag_summary.is_top_clipped or bag_summary.merged_from_cache:
                        run_state.cached_backpack_slots = list(bag_summary.slots)
                        run_state.last_known_item_count = bag_summary.item_count
                        run_state.bag_dirty = False
                    else:
                        run_state.last_known_item_count = max(run_state.last_known_item_count, bag_summary.item_count)

                decision = decide_zobo_action(
                    strategy=active_strategy,
                    stage=run_state.stage,
                    torch_bonus=torch_bonus,
                    multiplier=run_state.multiplier,
                    win_prob=win_prob,
                    backpack=bag_summary,
                    active_buff=run_state.active_buff,
                )
                win_txt = f"{win_prob * 100:.0f}%" if win_prob is not None else f"? [{wr_info}]"
                if bag_summary is not None:
                    vals = getattr(bag_summary, "slot_values", [])
                    vals_txt = f" [{', '.join(str(v) for v in vals)}]" if vals and len(vals) <= 24 else ""
                    fb_txt = f", fb:{bag_summary.fallback_count}" if bag_summary.fallback_count > 0 else ""
                    clip_txt = ""
                    if bag_summary.merged_from_cache:
                        clip_txt = f", +{bag_summary.hidden_top_count} che đỉnh"
                    elif bag_summary.is_top_clipped:
                        clip_txt = ", chạm trần-có thể còn món trên đỉnh"
                    bag_txt = (
                        f"{bag_summary.item_count} món "
                        f"({bag_summary.total_silver:,.0f} bạc{vals_txt}, S: {'Có' if bag_summary.has_s_grade else 'Không'}{fb_txt}{clip_txt})"
                    )
                else:
                    bag_txt = "Lỗi đọc Balo"
                log_cb(
                    f"[Zobo Chặng {run_state.stage} (Eff {decision.effective_stage}) · {run_state.multiplier}x] "
                    f"Thắng: {win_txt} | Balo: {bag_txt} | {decision.reason} -> {decision.action}"
                )

            _tap_monster_action(adb, vp, vp_img, decision.action, center_pt, log_cb)
            if decision.action == "FIGHT":
                run_state.bag_dirty = True
                if run_state.active_buff in ("golden_touch", "rule_of_threes"):
                    run_state.active_buff = None
                _sleep(config.PHIEULUU_DELAY_AFTER_FIGHT, stop_event)
            else:
                _sleep(float(getattr(config, "PHIEULUU_DELAY_AFTER_FLEE", 1.60)), stop_event)
            continue

        elif state == "SETTLEMENT":
            run_state.reset_run()
            cx = gw_l + (center_pt[0] if center_pt is not None else int(gw_w * config.PHIEULUU_SETTLE_REL_X))
            cy = gw_t + (center_pt[1] if center_pt is not None else int(gw_h * config.PHIEULUU_SETTLE_REL_Y))
            log_cb("Kết toán lượt chơi -> Bấm 'Chấp Nhận / Accept' và reset về Sảnh...")
            _adb_tap(adb, vp, cx, cy, "Chấp Nhận", log_cb)
            _sleep(config.PHIEULUU_DELAY_AFTER_RESET, stop_event)
            continue

        elif state == "REWARD_EGG":
            cx = gw_l + (center_pt[0] if center_pt is not None else int(gw_w * config.PHIEULUU_UNBOX_REL_X))
            cy = gw_t + (center_pt[1] if center_pt is not None else int(gw_h * config.PHIEULUU_UNBOX_REL_Y))
            log_cb("Quà mốc -> Bấm 'Mở Tất Cả'...")
            _adb_tap(adb, vp, cx, cy, "Mở Tất Cả", log_cb)
            _sleep(config.PHIEULUU_DELAY_AFTER_UNBOX, stop_event)
            continue

        elif state == "REWARD_OK":
            cx = gw_l + (center_pt[0] if center_pt is not None else int(gw_w * config.PHIEULUU_OK_REL_X))
            cy = gw_t + (center_pt[1] if center_pt is not None else int(gw_h * config.PHIEULUU_OK_REL_Y))
            log_cb("Bảng thưởng -> Bấm 'OK'")
            _adb_tap(adb, vp, cx, cy, "Bấm OK", log_cb)
            _sleep(config.PHIEULUU_DELAY_AFTER_OK, stop_event)
            continue

        elif state == "REWARD_CONFIRM":
            cx = gw_l + (center_pt[0] if center_pt is not None else int(gw_w * getattr(config, "PHIEULUU_CONFIRM_REL_X", 0.500)))
            cy = gw_t + (center_pt[1] if center_pt is not None else int(gw_h * getattr(config, "PHIEULUU_CONFIRM_REL_Y", 0.897)))
            log_cb("Bảng thưởng Pet -> Bấm 'Xác Nhận'")
            _adb_tap(adb, vp, cx, cy, "Xác Nhận", log_cb)
            _sleep(getattr(config, "PHIEULUU_DELAY_AFTER_CONFIRM", 1.30), stop_event)
            continue

        elif state == "PAUSE_MENU":
            cx = gw_l + (center_pt[0] if center_pt is not None else int(gw_w * 0.47))
            cy = gw_t + (center_pt[1] if center_pt is not None else int(gw_h * 0.83))
            log_cb("Bảng tạm dừng -> Bấm 'Tiếp Tục'")
            _adb_tap(adb, vp, cx, cy, "Tiếp Tục", log_cb)
            _sleep(1.0, stop_event)
            continue

        else:
            now = time.time()
            if state != last_known_state:
                last_known_state = state
                last_known_state_time = now

            unknown_duration = now - last_known_state_time
            if unknown_duration >= getattr(config, "PHIEULUU_WATCHDOG_UNKNOWN_TIMEOUT", 3.5):
                closed_summary = _try_close_open_backpack(adb, vp, vp_img, run_state, stop_event, log_cb=None)
                if closed_summary is not None:
                    log_cb(
                        f"[Chống kẹt] Phát hiện Ba lô đang mở ({closed_summary.item_count} món) -> Đóng Ba lô..."
                    )
                    last_known_state_time = now
                else:
                    log_cb(f"[Chống treo] Đợi hoạt ảnh quá {unknown_duration:.1f}s -> Chạm an toàn...")
                    cx = int(gw_l + gw_w * config.PHIEULUU_DISMISS_REL_X)
                    cy = int(gw_t + gw_h * config.PHIEULUU_DISMISS_REL_Y)
                    _adb_tap(adb, vp, cx, cy, "Chạm an toàn", log_cb)
                    last_known_state_time = now - 1.5

        _sleep(0.35, stop_event)

    log_cb("Đã dừng Auto Phiêu Lưu.")
