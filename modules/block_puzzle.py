"""
Module Auto Xếp Gạch 8×8 (Block Puzzle Co-op Event - Human-like Pacing Aim 5K..8K).
Kiến trúc tách biệt 3 lớp độc lập:
1. Lớp Thị giác (OpenCV): Tự dò khung gỗ 8×8, đọc trạng thái ô, giải mã 3 mảnh khay (1-by-1 refill) và OCR điểm.
2. Lớp AI Giải Đố (Bitboard 8×8 + 2-ply Lookahead): Ưu tiên combo xóa nhiều hàng/cột và giữ bàn thông thoáng.
3. Lớp Điều khiển Giống Người (Human-like Bezier Drag + Target Score Stop + Auto Lift-Offset Recovery).
"""

import logging
import random
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence, Set, Tuple

import cv2
import numpy as np

import assets
import config
from core.adb_manager import ADBManager
from core.viewport import (
    ERROR_ACCESS_DENIED,
    find_render_child_hwnd,
    get_window_rect,
    post_background_swipe,
    screen_to_android,
)
from core.vision import create_capture_session, make_adb_viewport_getter, safe_grab

logger = logging.getLogger(__name__)

_digit_templates_cache: Optional[Dict[str, np.ndarray]] = None


@dataclass
class BoardGeometry:
    """Tọa độ pixel của bảng 8×8, khay 3 mảnh và thanh điểm trong khung hình viewport."""

    board_rect: Tuple[int, int, int, int]  # (x1, y1, x2, y2)
    tray_rect: Tuple[int, int, int, int]   # (x1, y1, x2, y2)
    score_rect: Tuple[int, int, int, int]  # (x1, y1, x2, y2)
    cell_w: float
    cell_h: float
    is_dynamic: bool = False


@dataclass
class TrayPiece:
    """Thông tin một mảnh gạch đọc được từ khay dưới."""

    slot_index: int
    cells: Tuple[Tuple[int, int], ...]  # Tập tọa độ tương đối (dr, dc) đã chuẩn hóa về (0, 0)
    rows: int
    cols: int
    center_x: int  # Tâm pixel của mảnh trong khung viewport (điểm bắt đầu kéo)
    center_y: int

    @property
    def cell_count(self) -> int:
        return len(self.cells)

    @property
    def signature(self) -> Tuple[int, int, Tuple[Tuple[int, int], ...]]:
        return (self.rows, self.cols, self.cells)


@dataclass
class BlockMove:
    """Một nước đặt gạch ứng viên do AI lựa chọn."""

    slot_index: int
    piece: TrayPiece
    target_row: int
    target_col: int
    lines_cleared: int
    heuristic_score: float


@dataclass
class BlockFrameObservation:
    """Trạng thái quan sát đầy đủ từ một khung hình sự kiện Xếp Gạch."""

    active: bool = False
    has_heavy_flash: bool = False
    geometry: Optional[BoardGeometry] = None
    board: List[List[int]] = field(default_factory=list)
    tray: List[Optional[TrayPiece]] = field(default_factory=list)
    score: Optional[int] = None


@dataclass
class BlockRunState:
    """Trạng thái phiên chạy Auto Xếp Gạch (phục vụ cả chạy thật và mô phỏng)."""

    target_score: int = 8000
    effective_target_score: int = 8000
    pace_profile: str = "human_fast"
    lift_offset_cells: float = 0.0
    auto_adjust_lift: bool = True
    moves_placed: int = 0
    lines_cleared_est: int = 0
    combo_streak: int = 0
    last_confirmed_score: int = 0
    pending_score_reading: Optional[int] = None
    consecutive_misses: int = 0
    no_move_retries: int = 0
    lift_probe_index: int = 0
    target_reached: bool = False
    start_time: float = field(default_factory=time.time)


def _load_digit_templates() -> Dict[str, np.ndarray]:
    """Tải và cache bộ template chữ số 0..9 kích thước 24×16 từ assets.py."""
    global _digit_templates_cache
    if _digit_templates_cache is None:
        raw = assets.get_phieuluu_digit_templates()
        _digit_templates_cache = {ch: raw[ch] for ch in "0123456789" if ch in raw}
    return _digit_templates_cache


def _sleep_check(seconds: float, stop_event: threading.Event) -> bool:
    """Nghỉ theo khoảng thời gian ngắn nhưng dừng ngay nếu stop_event bật."""
    deadline = time.time() + max(0.0, float(seconds))
    while time.time() < deadline:
        if stop_event.is_set():
            return True
        time.sleep(min(0.02, max(0.005, deadline - time.time())))
    return stop_event.is_set()


def _clamp_rect(
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    img_w: int,
    img_h: int,
) -> Tuple[int, int, int, int]:
    """Giới hạn hình chữ nhật nằm gọn trong kích thước khung hình."""
    cx1 = max(0, min(img_w - 1, int(x1)))
    cy1 = max(0, min(img_h - 1, int(y1)))
    cx2 = max(cx1 + 1, min(img_w, int(x2)))
    cy2 = max(cy1 + 1, min(img_h, int(y2)))
    return cx1, cy1, cx2, cy2


def _rel_to_rect(
    rel_box: Sequence[float],
    img_w: int,
    img_h: int,
) -> Tuple[int, int, int, int]:
    """Quy đổi vùng tỉ lệ (rx1, ry1, rx2, ry2) sang tọa độ pixel hợp lệ."""
    return _clamp_rect(
        int(round(rel_box[0] * img_w)),
        int(round(rel_box[1] * img_h)),
        int(round(rel_box[2] * img_w)),
        int(round(rel_box[3] * img_h)),
        img_w,
        img_h,
    )


def compute_effective_target_score(target_score: int, rng: Optional[random.Random] = None) -> int:
    """
    Tạo mục tiêu điểm ngẫu nhiên nhẹ quanh mốc người dùng chọn (ví dụ 8000 -> ~7820..8360)
    để điểm kết thúc các ván tự nhiên như người chơi thật.
    """
    if target_score <= 0:
        return 0
    gen = rng if rng is not None else random
    low = int(getattr(config, "BLOCK_TARGET_SCORE_JITTER_LOW", 180))
    high = int(getattr(config, "BLOCK_TARGET_SCORE_JITTER_HIGH", 360))
    return max(500, int(target_score) + gen.randint(-low, high))


# ==============================================================================
# 1. LỚP THỊ GIÁC (VISION): NHẬN DIỆN BẢNG 8×8, KHAY 3 MẢNH & ĐỌC ĐIỂM
# ==============================================================================
def detect_board_and_tray(frame: np.ndarray) -> BoardGeometry:
    """
    Xác định tọa độ bảng 8×8, khay 3 mảnh và thanh điểm.
    Ưu tiên nhận diện động khung gỗ nâu đậm của bảng 8×8; fallback về tỉ lệ chuẩn nếu bị che nổ hạt.
    """
    h, w = frame.shape[:2]
    grid_n = int(getattr(config, "BLOCK_GRID_SIZE", 8))

    default_board = _rel_to_rect(
        getattr(config, "BLOCK_BOARD_ROI_REL", (0.073, 0.324, 0.906, 0.785)), w, h
    )
    default_tray = _rel_to_rect(
        getattr(config, "BLOCK_TRAY_ROI_REL", (0.073, 0.825, 0.906, 0.985)), w, h
    )
    default_score = _rel_to_rect(
        getattr(config, "BLOCK_SCORE_ROI_REL", (0.250, 0.232, 0.750, 0.300)), w, h
    )

    board_rect = default_board
    tray_rect = default_tray
    score_rect = default_score
    is_dynamic = False

    # 1. Tự động dò thanh điểm màu xanh tím ở vùng trên bảng (thích nghi đa tỉ lệ màn hình)
    try:
        sb_rel = getattr(config, "BLOCK_SCORE_SEARCH_ROI_REL", (0.14, 0.16, 0.86, 0.35))
        sb_w_min, sb_w_max = getattr(config, "BLOCK_SCORE_BANNER_W_RATIO_RANGE", (0.34, 0.64))
        sb_h_min, sb_h_max = getattr(config, "BLOCK_SCORE_BANNER_H_RATIO_RANGE", (0.030, 0.100))
        sb_ar_min, sb_ar_max = getattr(config, "BLOCK_SCORE_BANNER_ASPECT_RANGE", (2.8, 7.5))
        sb_x1, sb_y1, sb_x2, sb_y2 = _rel_to_rect(sb_rel, w, h)
        sb_roi = frame[sb_y1:sb_y2, sb_x1:sb_x2]
        if sb_roi is not None and sb_roi.size > 0:
            hsv_sb = cv2.cvtColor(sb_roi, cv2.COLOR_BGR2HSV)
            lo_b = np.array(getattr(config, "BLOCK_SCORE_BANNER_BLUE_LOWER", [95, 45, 55]), dtype=np.uint8)
            hi_b = np.array(getattr(config, "BLOCK_SCORE_BANNER_BLUE_UPPER", [138, 255, 225]), dtype=np.uint8)
            b_mask = cv2.inRange(hsv_sb, lo_b, hi_b)
            k_sb = cv2.getStructuringElement(cv2.MORPH_RECT, (9, 5))
            b_closed = cv2.morphologyEx(b_mask, cv2.MORPH_CLOSE, k_sb)
            sb_cnts, _ = cv2.findContours(b_closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            best_sb: Optional[Tuple[int, int, int, int]] = None
            best_sb_area = 0
            for cnt in sb_cnts:
                rx, ry, rw, rh = cv2.boundingRect(cnt)
                if rw < int(w * sb_w_min) or rw > int(w * sb_w_max) or rh < int(h * sb_h_min) or rh > int(h * sb_h_max):
                    continue
                ar = rw / float(max(1, rh))
                if not (sb_ar_min <= ar <= sb_ar_max):
                    continue
                area = rw * rh
                if area > best_sb_area:
                    best_sb_area = area
                    best_sb = (sb_x1 + rx, sb_y1 + ry, sb_x1 + rx + rw, sb_y1 + ry + rh)
            if best_sb is not None:
                score_rect = _clamp_rect(best_sb[0], best_sb[1], best_sb[2], best_sb[3], w, h)
    except cv2.error as exc:
        logger.warning("Lỗi OpenCV khi dò thanh điểm Xếp Gạch: %s", exc)

    try:
        sy_min_rel, sy_max_rel = getattr(config, "BLOCK_BOARD_SEARCH_Y_REL", (0.28, 0.84))
        search_y1 = int(h * sy_min_rel)
        search_y2 = int(h * sy_max_rel)
        roi = frame[search_y1:search_y2, 0:w]
        if roi is not None and roi.size > 0:
            hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
            wood_h_max = int(getattr(config, "BLOCK_BOARD_WOOD_H_MAX", 32))
            wood_v_max = int(getattr(config, "BLOCK_BOARD_WOOD_V_MAX", 128))
            wood_mask = ((hsv[:, :, 0] <= wood_h_max) & (hsv[:, :, 2] <= wood_v_max) & (hsv[:, :, 2] >= 18)).astype(
                np.uint8
            ) * 255
            kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7))
            closed = cv2.morphologyEx(wood_mask, cv2.MORPH_CLOSE, kernel)
            contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

            min_w = float(getattr(config, "BLOCK_BOARD_MIN_WIDTH_RATIO", 0.68)) * w
            max_w = float(getattr(config, "BLOCK_BOARD_MAX_WIDTH_RATIO", 0.96)) * w
            min_ar = float(getattr(config, "BLOCK_BOARD_MIN_ASPECT", 0.88))
            max_ar = float(getattr(config, "BLOCK_BOARD_MAX_ASPECT", 1.12))

            best_cand: Optional[Tuple[int, int, int, int]] = None
            best_area = 0
            for cnt in contours:
                bx, by, bw, bh = cv2.boundingRect(cnt)
                if bw < min_w or bw > max_w or bh <= 10:
                    continue
                ar = bw / float(bh)
                if not (min_ar <= ar <= max_ar):
                    continue
                area = bw * bh
                if area > best_area:
                    best_area = area
                    best_cand = (bx, search_y1 + by, bx + bw, search_y1 + by + bh)

            if best_cand is not None:
                bx1, by1, bx2, by2 = best_cand
                bw = bx2 - bx1
                bh = by2 - by1
                max_dx = int(w * float(getattr(config, "BLOCK_BOARD_MAX_SHIFT_X_RATIO", 0.08)))
                max_dy = int(h * float(getattr(config, "BLOCK_BOARD_MAX_SHIFT_Y_RATIO", 0.07)))
                dx_ok = abs(bx1 - default_board[0]) <= max_dx and abs(bx2 - default_board[2]) <= max_dx
                dy_ok = abs(by1 - default_board[1]) <= max_dy and abs(by2 - default_board[3]) <= max_dy
                if dx_ok and dy_ok and bw > 80 and bh > 80:
                    board_rect = _clamp_rect(bx1, by1, bx2, by2, w, h)
                    tray_gap = int(h * float(getattr(config, "BLOCK_TRAY_GAP_BELOW_BOARD_RATIO", 0.032)))
                    tray_h = int(h * float(getattr(config, "BLOCK_TRAY_HEIGHT_RATIO", 0.160)))
                    tray_top = min(h - 20, board_rect[3] + max(8, tray_gap))
                    tray_bot = min(h - 4, tray_top + max(40, tray_h))
                    tray_rect = _clamp_rect(board_rect[0], tray_top, board_rect[2], tray_bot, w, h)
                    is_dynamic = True
    except cv2.error as exc:
        logger.warning("Lỗi OpenCV khi dò khung bảng Xếp Gạch: %s", exc)

    bw_px = max(1, board_rect[2] - board_rect[0])
    bh_px = max(1, board_rect[3] - board_rect[1])
    return BoardGeometry(
        board_rect=board_rect,
        tray_rect=tray_rect,
        score_rect=score_rect,
        cell_w=bw_px / float(grid_n),
        cell_h=bh_px / float(grid_n),
        is_dynamic=is_dynamic,
    )


def is_block_puzzle_screen(frame: np.ndarray, geom: BoardGeometry) -> bool:
    """
    Kiểm tra khung hình hiện tại có đang ở màn chơi Xếp Gạch 8×8 không:
    - Có thanh điểm xanh tím phía trên bảng
    - Có nền tối của khay gạch ở đáy
    """
    if frame is None or frame.size == 0:
        return False
    sx1, sy1, sx2, sy2 = geom.score_rect
    score_crop = frame[sy1:sy2, sx1:sx2]
    if score_crop is None or score_crop.size == 0:
        return False

    try:
        hsv_score = cv2.cvtColor(score_crop, cv2.COLOR_BGR2HSV)
        lower = np.array(getattr(config, "BLOCK_SCORE_BANNER_BLUE_LOWER", [95, 45, 55]), dtype=np.uint8)
        upper = np.array(getattr(config, "BLOCK_SCORE_BANNER_BLUE_UPPER", [138, 255, 225]), dtype=np.uint8)
        blue_mask = cv2.inRange(hsv_score, lower, upper)
        blue_ratio = float(np.count_nonzero(blue_mask)) / float(max(1, blue_mask.size))
        min_blue = float(getattr(config, "BLOCK_SCORE_BANNER_MIN_BLUE_RATIO", 0.14))
        if blue_ratio < min_blue:
            return False

        # Kiểm tra khay dưới có nền tối đặc trưng nhưng không bị làm tối mờ bởi banner intro/kết thúc
        tx1, ty1, tx2, ty2 = geom.tray_rect
        tray_crop = frame[ty1:ty2, tx1:tx2]
        if tray_crop is None or tray_crop.size == 0:
            return False
        hsv_tray = cv2.cvtColor(tray_crop, cv2.COLOR_BGR2HSV)
        mean_tray_v = float(np.mean(hsv_tray[:, :, 2]))
        min_dim_v = float(getattr(config, "BLOCK_TRAY_DIM_MIN_MEAN_V", 52.0))
        if mean_tray_v < min_dim_v:
            return False
        dark_ratio = float(np.mean(hsv_tray[:, :, 2] < 135))
        return dark_ratio >= float(getattr(config, "BLOCK_TRAY_DARK_MIN_RATIO", 0.35))
    except cv2.error as exc:
        logger.warning("Lỗi OpenCV khi kiểm tra màn hình Xếp Gạch: %s", exc)
        return False


def read_board_state(frame: np.ndarray, geom: BoardGeometry) -> Tuple[List[List[int]], bool]:
    """
    Đọc ma trận trạng thái 8×8 của bảng xếp gạch (1 = đã có gạch, 0 = ô trống).
    Đồng thời phát hiện xem bảng có đang bị chớp sáng nổ hạt quá mạnh hay không.
    """
    grid_n = int(getattr(config, "BLOCK_GRID_SIZE", 8))
    margin = float(getattr(config, "BLOCK_CELL_INNER_MARGIN", 0.24))
    empty_v_max = int(getattr(config, "BLOCK_CELL_EMPTY_V_MAX", 115))
    occ_v_min = int(getattr(config, "BLOCK_CELL_OCCUPIED_V_MIN", 126))
    occ_diff_min = float(getattr(config, "BLOCK_CELL_OCCUPIED_DIFF_MIN", 28.0))
    flash_v_min = int(getattr(config, "BLOCK_CELL_FLASH_V_MIN", 235))
    flash_s_max = int(getattr(config, "BLOCK_CELL_FLASH_S_MAX", 24))
    flash_max_ratio = float(getattr(config, "BLOCK_CELL_FLASH_MAX_RATIO", 0.72))

    bx1, by1, bx2, by2 = geom.board_rect
    board_crop = frame[by1:by2, bx1:bx2]
    if board_crop is None or board_crop.size == 0:
        return [[0] * grid_n for _ in range(grid_n)], False

    hsv = cv2.cvtColor(board_crop, cv2.COLOR_BGR2HSV)
    v_chan = hsv[:, :, 2]
    s_chan = hsv[:, :, 1]

    # Kiểm tra chớp nổ trắng phủ quá lớn lên mặt bảng
    flash_mask = (v_chan >= flash_v_min) & (s_chan <= flash_s_max)
    has_heavy_flash = float(np.mean(flash_mask)) >= flash_max_ratio

    cell_medians = np.zeros((grid_n, grid_n), dtype=np.float32)

    bh, bw = board_crop.shape[:2]
    cw = bw / float(grid_n)
    ch = bh / float(grid_n)

    for r in range(grid_n):
        cy1 = max(0, int(round((r + margin) * ch)))
        cy2 = min(bh, max(cy1 + 1, int(round((r + 1.0 - margin) * ch))))
        for c in range(grid_n):
            cx1 = max(0, int(round((c + margin) * cw)))
            cx2 = min(bw, max(cx1 + 1, int(round((c + 1.0 - margin) * cw))))
            patch_v = v_chan[cy1:cy2, cx1:cx2]
            cell_medians[r, c] = float(np.median(patch_v))

    # Ước lượng độ sáng nền ô trống động (phân vị 15% của các ô tối nhất, chặn trên empty_v_max)
    dark_baseline = float(np.percentile(cell_medians, 15))
    empty_ref = min(float(empty_v_max), dark_baseline)
    dynamic_thresh = max(float(occ_v_min), empty_ref + occ_diff_min)

    grid: List[List[int]] = []
    for r in range(grid_n):
        row_vals: List[int] = []
        for c in range(grid_n):
            med_v = float(cell_medians[r, c])
            # Ô gạch bánh pastel luôn sáng rõ hơn nền gỗ nâu trống
            occupied = 1 if med_v >= dynamic_thresh else 0
            row_vals.append(occupied)
        grid.append(row_vals)

    return grid, has_heavy_flash


def _normalize_piece_cells(raw_cells: List[Tuple[int, int]]) -> Tuple[Tuple[Tuple[int, int], ...], int, int]:
    """Chuẩn hóa tọa độ các ô gạch về góc trên-trái (0, 0) và trả về (cells, rows, cols)."""
    if not raw_cells:
        return tuple(), 0, 0
    min_r = min(r for r, _ in raw_cells)
    min_c = min(c for _, c in raw_cells)
    norm = tuple(sorted((r - min_r, c - min_c) for r, c in raw_cells))
    rows = max(r for r, _ in norm) + 1
    cols = max(c for _, c in norm) + 1
    return norm, rows, cols


def _is_four_connected(cells: Sequence[Tuple[int, int]]) -> bool:
    """Kiểm tra mảnh gạch có liên thông 4 hướng thành 1 khối duy nhất (loại vòng spawn rỗng/nhiễu rời)."""
    if len(cells) <= 1:
        return len(cells) == 1
    cell_set = set(cells)
    stack = [cells[0]]
    visited = {cells[0]}
    while stack:
        r, c = stack.pop()
        for nr, nc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
            nxt = (nr, nc)
            if nxt in cell_set and nxt not in visited:
                visited.add(nxt)
                stack.append(nxt)
    return len(visited) == len(cell_set)


def read_tray_pieces(frame: np.ndarray, geom: BoardGeometry) -> List[Optional[TrayPiece]]:
    """
    Đọc hình dạng 3 mảnh gạch ở khay dưới (hỗ trợ mọi hình 1×1..5×5 không cần template cố định).
    Trả về danh sách đúng 3 phần tử [slot0, slot1, slot2] (None nếu ô khay trống).
    """
    slot_count = int(getattr(config, "BLOCK_TRAY_SLOT_COUNT", 3))
    pad_x = float(getattr(config, "BLOCK_TRAY_SLOT_PAD_X", 0.03))
    pad_y = float(getattr(config, "BLOCK_TRAY_SLOT_PAD_Y", 0.08))
    mini_ratio = float(getattr(config, "BLOCK_TRAY_MINI_CELL_RATIO", 0.44))
    bright_v_min = int(getattr(config, "BLOCK_TRAY_BRIGHT_V_MIN", 135))
    bright_diff_min = float(getattr(config, "BLOCK_TRAY_BRIGHT_DIFF_MIN", 36.0))
    ring_open_ratio = float(getattr(config, "BLOCK_TRAY_RING_OPEN_RATIO", 0.28))
    min_area_ratio = float(getattr(config, "BLOCK_TRAY_MIN_PIXEL_AREA_RATIO", 0.014))
    fill_thresh = float(getattr(config, "BLOCK_TRAY_CELL_FILL_THRESHOLD", 0.36))
    max_dim = int(getattr(config, "BLOCK_TRAY_MAX_PIECE_DIM", 5))

    tx1, ty1, tx2, ty2 = geom.tray_rect
    tray_w = max(1, tx2 - tx1)
    tray_h = max(1, ty2 - ty1)
    slot_w = tray_w / float(slot_count)
    mini_sz = max(4.0, geom.cell_w * mini_ratio)
    open_k_sz = max(3, int(round(mini_sz * ring_open_ratio)))
    if open_k_sz % 2 == 0:
        open_k_sz += 1
    k_open = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (open_k_sz, open_k_sz))
    close_k_sz = max(3, int(round(mini_sz * 0.28)))
    if close_k_sz % 2 == 0:
        close_k_sz += 1
    k_close = cv2.getStructuringElement(cv2.MORPH_RECT, (close_k_sz, close_k_sz))
    oversize_cells = float(getattr(config, "BLOCK_TRAY_OVERSIZE_DIM_CELLS", 4.2))
    min_cell_area_ratio = float(getattr(config, "BLOCK_TRAY_MIN_CELL_AREA_RATIO", 0.55))
    min_cell_pixels = max(12, int(round(mini_sz * mini_sz * min_cell_area_ratio)))

    results: List[Optional[TrayPiece]] = []
    img_h, img_w = frame.shape[:2]

    for idx in range(slot_count):
        sx1 = int(round(tx1 + (idx + pad_x) * slot_w))
        sx2 = int(round(tx1 + (idx + 1.0 - pad_x) * slot_w))
        sy1 = int(round(ty1 + pad_y * tray_h))
        sy2 = int(round(ty2 - pad_y * tray_h))
        sx1, sy1, sx2, sy2 = _clamp_rect(sx1, sy1, sx2, sy2, img_w, img_h)

        slot_crop = frame[sy1:sy2, sx1:sx2]
        if slot_crop is None or slot_crop.size == 0:
            results.append(None)
            continue

        hsv = cv2.cvtColor(slot_crop, cv2.COLOR_BGR2HSV)
        v_chan = hsv[:, :, 2]

        bg_v = float(np.percentile(v_chan, 18))
        thresh_v = max(float(bright_v_min), bg_v + bright_diff_min)
        fg_mask = (v_chan >= thresh_v).astype(np.uint8) * 255

        # Morphological Opening với kernel ~40% mini-block để triệt tiêu hoàn toàn vòng tròn vàng & sao đang spawn
        fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_OPEN, k_open)

        # Nối nhẹ các rãnh 1-2px giữa ô gạch cùng mảnh rồi giữ lại thành phần liên thông lớn nhất
        # -> loại bỏ hoàn toàn sao vàng bay lơ lửng làm lệch tâm kéo (start_y)
        bridged = cv2.morphologyEx(fg_mask, cv2.MORPH_CLOSE, k_close)
        n_cc, labels, stats, _ = cv2.connectedComponentsWithStats(bridged, connectivity=4)
        if n_cc <= 1:
            results.append(None)
            continue
        best_cc = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        fg_mask = np.where(labels == best_cc, fg_mask, 0).astype(np.uint8)

        nz_count = int(np.count_nonzero(fg_mask))
        slot_area = max(1, fg_mask.shape[0] * fg_mask.shape[1])
        if nz_count < max(int(slot_area * min_area_ratio), min_cell_pixels):
            results.append(None)
            continue

        ys, xs = np.where(fg_mask > 0)
        if xs.size == 0 or ys.size == 0:
            results.append(None)
            continue

        bx1, bx2 = int(xs.min()), int(xs.max()) + 1
        by1, by2 = int(ys.min()), int(ys.max()) + 1
        bw = max(1, bx2 - bx1)
        bh = max(1, by2 - by1)

        # Bỏ qua mảnh đang nảy ngược về khay ở kích thước phóng to (chưa thu nhỏ xong về mini-scale)
        if bw > mini_sz * oversize_cells and bh > mini_sz * oversize_cells:
            results.append(None)
            continue

        cols = max(1, min(max_dim, int(round(bw / mini_sz))))
        rows = max(1, min(max_dim, int(round(bh / mini_sz))))

        raw_cells: List[Tuple[int, int]] = []
        sub_w = bw / float(cols)
        sub_h = bh / float(rows)
        for r in range(rows):
            ry1 = by1 + int(round(r * sub_h))
            ry2 = min(by2, max(ry1 + 1, by1 + int(round((r + 1) * sub_h))))
            for c in range(cols):
                rx1 = bx1 + int(round(c * sub_w))
                rx2 = min(bx2, max(rx1 + 1, bx1 + int(round((c + 1) * sub_w))))
                sub_mask = fg_mask[ry1:ry2, rx1:rx2]
                fill_ratio = float(np.count_nonzero(sub_mask)) / float(max(1, sub_mask.size))
                if fill_ratio >= fill_thresh:
                    raw_cells.append((r, c))

        norm_cells, norm_rows, norm_cols = _normalize_piece_cells(raw_cells)
        if not norm_cells or not _is_four_connected(norm_cells):
            results.append(None)
            continue

        center_x = sx1 + (bx1 + bx2) // 2
        center_y = sy1 + (by1 + by2) // 2
        results.append(
            TrayPiece(
                slot_index=idx,
                cells=norm_cells,
                rows=norm_rows,
                cols=norm_cols,
                center_x=int(center_x),
                center_y=int(center_y),
            )
        )

    return results


def read_score_banner(frame: np.ndarray, geom: BoardGeometry) -> Optional[int]:
    """
    Đọc điểm số trắng đậm trên thanh điểm xanh tím bằng bộ template chữ số chuẩn 24×16.
    Trả về None nếu bị hiệu ứng nổ che khuất hoặc không đọc đủ tin cậy.
    """
    if frame is None or frame.size == 0:
        return None
    digits = _load_digit_templates()
    if not digits:
        return None

    sx1, sy1, sx2, sy2 = geom.score_rect
    roi = frame[sy1:sy2, sx1:sx2]
    if roi is None or roi.size == 0:
        return None

    s_max = int(getattr(config, "BLOCK_SCORE_WHITE_S_MAX", 70))
    v_min = int(getattr(config, "BLOCK_SCORE_WHITE_V_MIN", 185))
    min_h_ratio = float(getattr(config, "BLOCK_SCORE_DIGIT_MIN_H_RATIO", 0.36))
    match_thresh = float(getattr(config, "BLOCK_SCORE_DIGIT_MATCH_THRESHOLD", 0.45))
    merge_aspect = float(getattr(config, "PHIEULUU_DIGIT_MERGE_ASPECT_THRESHOLD", 1.08))

    try:
        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        mask = ((hsv[:, :, 1] <= s_max) & (hsv[:, :, 2] >= v_min)).astype(np.uint8) * 255
        roi_h, roi_w = max(1, roi.shape[0]), max(1, roi.shape[1])
        min_h = max(8, int(round(roi_h * min_h_ratio)))
        max_h = int(round(roi_h * float(getattr(config, "BLOCK_SCORE_DIGIT_MAX_H_RATIO", 0.90))))
        edge_pad = max(3, int(round(roi_w * float(getattr(config, "BLOCK_SCORE_EDGE_PAD_RATIO", 0.04)))))
        h_tol = float(getattr(config, "BLOCK_SCORE_DIGIT_ALIGN_H_TOL", 0.30))
        y_tol = float(getattr(config, "BLOCK_SCORE_DIGIT_ALIGN_Y_TOL", 0.32))
        gap_ratio = float(getattr(config, "BLOCK_SCORE_DIGIT_MAX_GAP_RATIO", 1.15))
        split_w_ratio = float(getattr(config, "BLOCK_SCORE_DIGIT_SPLIT_WIDTH_RATIO", 0.62))

        n_comp, _, stats, _ = cv2.connectedComponentsWithStats(mask)
        raw_boxes: List[Tuple[int, int, int, int]] = []
        for i in range(1, n_comp):
            cx, cy, cw, ch, area = stats[i]
            if ch < min_h or ch > max_h or cw < 4 or area < 28:
                continue
            if cx <= edge_pad or (cx + cw) >= (roi_w - edge_pad):
                continue
            raw_boxes.append((int(cx), int(cy), int(cw), int(ch)))

        if not raw_boxes:
            return None

        raw_boxes.sort(key=lambda b: b[0])
        med_h = float(np.median([b[3] for b in raw_boxes]))
        med_yc = float(np.median([b[1] + b[3] * 0.5 for b in raw_boxes]))
        aligned = [
            b for b in raw_boxes
            if abs(b[3] - med_h) <= max(4.0, med_h * h_tol)
            and abs((b[1] + b[3] * 0.5) - med_yc) <= max(4.0, med_h * y_tol)
        ]
        if not aligned:
            return None

        clusters: List[List[Tuple[int, int, int, int]]] = [[aligned[0]]]
        max_gap = max(8.0, med_h * gap_ratio)
        for box in aligned[1:]:
            prev = clusters[-1][-1]
            if (box[0] - (prev[0] + prev[2])) <= max_gap:
                clusters[-1].append(box)
            else:
                clusters.append([box])
        best_cluster = max(
            clusters,
            key=lambda cl: (len(cl), -abs(((cl[0][0] + cl[-1][0] + cl[-1][2]) * 0.5) - roi_w * 0.5)),
        )

        boxes: List[Tuple[int, int, int, int]] = []
        for cx, cy, cw, ch in best_cluster:
            aspect = cw / float(max(1, ch))
            if aspect >= merge_aspect:
                n_split = max(2, min(4, int(round(aspect / split_w_ratio))))
                step_w = cw / float(n_split)
                for k in range(n_split):
                    sub_x = int(round(cx + k * step_w))
                    sub_w = max(3, int(round(step_w)))
                    boxes.append((sub_x, int(cy), sub_w, int(ch)))
            else:
                boxes.append((int(cx), int(cy), int(cw), int(ch)))

        if not boxes:
            return None
        boxes.sort(key=lambda b: b[0])

        chars: List[str] = []
        for cx, cy, cw, ch in boxes:
            patch = mask[cy : cy + ch, cx : cx + cw]
            if patch is None or patch.size == 0:
                continue
            resized = cv2.resize(patch, (16, 24), interpolation=cv2.INTER_AREA)
            best_ch = ""
            best_sc = -1.0
            for ch_key, tpl in digits.items():
                if tpl.shape[0] > resized.shape[0] or tpl.shape[1] > resized.shape[1]:
                    continue
                res = cv2.matchTemplate(resized, tpl, cv2.TM_CCOEFF_NORMED)
                sc = float(res[0, 0])
                if sc > best_sc:
                    best_sc = sc
                    best_ch = ch_key
            if best_ch and best_sc >= match_thresh:
                chars.append(best_ch)

        if not chars or len(chars) > 7:
            return None
        return int("".join(chars))
    except (cv2.error, ValueError) as exc:
        logger.warning("Lỗi đọc điểm số Xếp Gạch: %s", exc)
        return None


def observe_block_frame(
    frame: np.ndarray,
    cached_geom: Optional[BoardGeometry] = None,
) -> BlockFrameObservation:
    """Quan sát đầy đủ một khung hình game Xếp Gạch (bảng 8×8, khay 3 mảnh, điểm số)."""
    if frame is None or frame.size == 0:
        return BlockFrameObservation(active=False)

    geom = cached_geom if cached_geom is not None else detect_board_and_tray(frame)
    active = is_block_puzzle_screen(frame, geom)
    if not active:
        return BlockFrameObservation(active=False, geometry=geom)

    board, has_flash = read_board_state(frame, geom)
    tray = read_tray_pieces(frame, geom)
    score = read_score_banner(frame, geom)
    return BlockFrameObservation(
        active=True,
        has_heavy_flash=has_flash,
        geometry=geom,
        board=board,
        tray=tray,
        score=score,
    )


# ==============================================================================
# 2. LỚP TRÍ TUỆ AI GIẢI ĐỐ (BITBOARD 8×8 + 2-PLY LOOKAHEAD)
# ==============================================================================
def board_to_bitrows(board: Sequence[Sequence[int]]) -> Tuple[int, ...]:
    """Chuyển ma trận 8×8 thành tuple 8 số nguyên bitmask để tính toán siêu tốc."""
    rows: List[int] = []
    for row in board:
        bits = 0
        for c, val in enumerate(row):
            if val:
                bits |= 1 << c
        rows.append(bits)
    return tuple(rows)


def _piece_to_row_masks(piece: TrayPiece) -> Tuple[int, ...]:
    """Biểu diễn mảnh gạch thành danh sách bitmask theo từng hàng tương đối."""
    masks = [0] * piece.rows
    for dr, dc in piece.cells:
        masks[dr] |= 1 << dc
    return tuple(masks)


def can_place_piece(bitrows: Tuple[int, ...], piece_masks: Tuple[int, ...], row: int, col: int) -> bool:
    """Kiểm tra nhanh bằng bitwise xem mảnh có đặt hợp lệ tại (row, col) không."""
    grid_n = len(bitrows)
    if row < 0 or col < 0 or row + len(piece_masks) > grid_n:
        return False
    for dr, pm in enumerate(piece_masks):
        if bitrows[row + dr] & (pm << col):
            return False
    return True


def apply_piece_and_clear(
    bitrows: Tuple[int, ...],
    piece_masks: Tuple[int, ...],
    row: int,
    col: int,
) -> Tuple[Tuple[int, ...], int]:
    """
    Đặt mảnh vào bảng bitrows và tự động xóa mọi hàng/cột đã lấp đầy 8/8.
    Trả về (new_bitrows, lines_cleared).
    """
    grid_n = len(bitrows)
    full_row_mask = (1 << grid_n) - 1
    new_rows = list(bitrows)
    for dr, pm in enumerate(piece_masks):
        new_rows[row + dr] |= pm << col

    full_rows = [r for r in range(grid_n) if new_rows[r] == full_row_mask]

    # Tính mặt nạ cột đầy bằng phép AND tất cả các hàng
    all_cols_mask = full_row_mask
    for rv in new_rows:
        all_cols_mask &= rv

    full_col_count = bin(all_cols_mask).count("1")
    lines_cleared = len(full_rows) + full_col_count

    if lines_cleared > 0:
        keep_col_mask = full_row_mask ^ all_cols_mask
        for r in range(grid_n):
            if r in full_rows:
                new_rows[r] = 0
            else:
                new_rows[r] &= keep_col_mask

    return tuple(new_rows), lines_cleared


def evaluate_board_state(
    bitrows: Tuple[int, ...],
    lines_cleared: int,
    piece_cells: int,
    combo_streak: int = 0,
) -> float:
    """
    Hàm đánh giá Heuristic cho trạng thái bảng 8×8 sau khi đặt mảnh:
    - Thưởng cao cho xóa nhiều dòng + nối chuỗi combo (giúp cán mốc 8,000 điểm nhanh)
    - Phạt nặng lỗ hổng cô lập & độ gồ ghề (tránh tự khóa bàn)
    - Thưởng cho khoảng trống chứa vừa mảnh 3×3
    """
    grid_n = len(bitrows)
    full_mask = (1 << grid_n) - 1

    w_clear = float(getattr(config, "BLOCK_HEURISTIC_WEIGHT_LINE_CLEAR", 28.0))
    w_multi = float(getattr(config, "BLOCK_HEURISTIC_WEIGHT_MULTI_CLEAR_BONUS", 22.0))
    w_combo = float(getattr(config, "BLOCK_HEURISTIC_WEIGHT_COMBO_BONUS", 16.0))
    w_cells = float(getattr(config, "BLOCK_HEURISTIC_WEIGHT_PIECE_CELLS", 1.6))
    w_holes = float(getattr(config, "BLOCK_HEURISTIC_WEIGHT_HOLES", -11.5))
    w_rtrans = float(getattr(config, "BLOCK_HEURISTIC_WEIGHT_ROW_TRANSITIONS", -2.2))
    w_ctrans = float(getattr(config, "BLOCK_HEURISTIC_WEIGHT_COL_TRANSITIONS", -2.2))
    w_near = float(getattr(config, "BLOCK_HEURISTIC_WEIGHT_NEAR_FULL_LINE", 3.8))
    w_center = float(getattr(config, "BLOCK_HEURISTIC_WEIGHT_EMPTY_CENTER", 1.2))
    w_room3 = float(getattr(config, "BLOCK_HEURISTIC_WEIGHT_3X3_ROOM", 5.5))

    score = 0.0
    if lines_cleared > 0:
        score += lines_cleared * w_clear
        if lines_cleared >= 2:
            score += (lines_cleared - 1) * lines_cleared * w_multi
        score += min(combo_streak + 1, 5) * w_combo

    score += piece_cells * w_cells

    # Chuyển đổi ngang (row transitions) & dòng gần đầy (6..7 ô)
    row_transitions = 0
    near_full = 0
    for r in range(grid_n):
        rv = bitrows[r]
        cnt = bin(rv).count("1")
        if cnt >= grid_n - 2:
            near_full += 1
        # Coi 2 tường trái/phải là ô đầy (1) để khuyến khích xếp sát mép gọn gàng
        padded = (rv << 1) | 1 | (1 << (grid_n + 1))
        diff = padded ^ (padded >> 1)
        row_transitions += bin(diff & ((1 << (grid_n + 1)) - 1)).count("1")

    # Chuyển đổi dọc (col transitions) & cột gần đầy
    col_transitions = 0
    for c in range(grid_n):
        col_bit = 1 << c
        col_cnt = 0
        prev = 1
        for r in range(grid_n):
            cur = 1 if (bitrows[r] & col_bit) else 0
            col_cnt += cur
            if cur != prev:
                col_transitions += 1
            prev = cur
        if prev == 0:
            col_transitions += 1
        if col_cnt >= grid_n - 2:
            near_full += 1

    # Lỗ hổng cô lập 1×1 (ô trống bị bao kín 4 phía bởi gạch hoặc tường)
    isolated_holes = 0
    for r in range(grid_n):
        empty_bits = (~bitrows[r]) & full_mask
        if empty_bits == 0:
            continue
        up_row = bitrows[r - 1] if r > 0 else full_mask
        dn_row = bitrows[r + 1] if r < grid_n - 1 else full_mask
        left_filled = ((bitrows[r] << 1) | 1) & full_mask
        right_filled = (bitrows[r] >> 1) | (1 << (grid_n - 1))
        surrounded = empty_bits & up_row & dn_row & left_filled & right_filled
        if surrounded:
            isolated_holes += bin(surrounded).count("1")

    # Vùng trung tâm 4×4 thông thoáng
    center_empty = 0
    for r in range(2, min(grid_n, 6)):
        center_bits = (bitrows[r] >> 2) & 0x0F
        center_empty += 4 - bin(center_bits).count("1")

    # Số vị trí còn đặt lọt khối vuông 3×3 (chống chết bất ngờ khi ra 3×3)
    room_3x3 = 0
    for r in range(max(0, grid_n - 2)):
        band = bitrows[r] | bitrows[r + 1] | bitrows[r + 2]
        for c in range(max(0, grid_n - 2)):
            if (band & (0x07 << c)) == 0:
                room_3x3 += 1

    score += isolated_holes * w_holes
    score += row_transitions * w_rtrans
    score += col_transitions * w_ctrans
    score += near_full * w_near
    score += center_empty * w_center
    score += min(room_3x3, 6) * w_room3
    return score


def choose_best_move(
    board: Sequence[Sequence[int]],
    tray: Sequence[Optional[TrayPiece]],
    combo_streak: int = 0,
    enable_lookahead: bool = True,
    excluded_moves: Optional[Sequence[Tuple[int, int, int]]] = None,
) -> Optional[BlockMove]:
    """
    Tìm nước đặt gạch tối ưu nhất từ các mảnh đang có trong khay (hỗ trợ 2-ply lookahead).
    Hỗ trợ loại trừ tạm các nước (slot_index, row, col) vừa kéo trượt để tránh kẹt vòng lặp.
    Trả về BlockMove tốt nhất hoặc None nếu không còn nước hợp lệ nào.
    """
    if not board:
        return None
    grid_n = len(board)
    bitrows = board_to_bitrows(board)
    excluded_set: Set[Tuple[int, int, int]] = set(excluded_moves) if excluded_moves else set()

    available: List[Tuple[int, TrayPiece, Tuple[int, ...]]] = []
    for piece in tray:
        if piece is not None and piece.cell_count > 0:
            available.append((piece.slot_index, piece, _piece_to_row_masks(piece)))

    if not available:
        return None

    # Bước 1: Quét toàn bộ nước đi 1-ply hợp lệ trên cả 3 mảnh
    candidates: List[Tuple[float, BlockMove, Tuple[int, ...]]] = []
    for slot_idx, piece, p_masks in available:
        max_r = grid_n - piece.rows + 1
        max_c = grid_n - piece.cols + 1
        for r in range(max_r):
            for c in range(max_c):
                if (slot_idx, r, c) in excluded_set:
                    continue
                if not can_place_piece(bitrows, p_masks, r, c):
                    continue
                next_bits, cleared = apply_piece_and_clear(bitrows, p_masks, r, c)
                sc = evaluate_board_state(next_bits, cleared, piece.cell_count, combo_streak=combo_streak)
                mv = BlockMove(
                    slot_index=slot_idx,
                    piece=piece,
                    target_row=r,
                    target_col=c,
                    lines_cleared=cleared,
                    heuristic_score=sc,
                )
                candidates.append((sc, mv, next_bits))

    if not candidates:
        return None

    candidates.sort(key=lambda item: item[0], reverse=True)
    if not enable_lookahead or len(available) < 2:
        return candidates[0][1]

    # Bước 2: 2-ply lookahead trên top K ứng viên để nối combo 2 nước liên tiếp với các mảnh còn lại
    top_k = max(1, int(getattr(config, "BLOCK_LOOKAHEAD_TOP_K", 8)))
    best_move: BlockMove = candidates[0][1]
    best_total: float = -1e9

    followup_w = float(getattr(config, "BLOCK_LOOKAHEAD_FOLLOWUP_WEIGHT", 0.55))
    deadend_pen = float(getattr(config, "BLOCK_LOOKAHEAD_DEADEND_PENALTY", -80.0))

    for base_sc, mv, mid_bits in candidates[:top_k]:
        next_combo = (combo_streak + 1) if mv.lines_cleared > 0 else 0
        best_followup = -200.0
        found_followup = False
        for o_slot, o_piece, o_masks in available:
            if o_slot == mv.slot_index:
                continue
            max_r = grid_n - o_piece.rows + 1
            max_c = grid_n - o_piece.cols + 1
            for r2 in range(max_r):
                for c2 in range(max_c):
                    if not can_place_piece(mid_bits, o_masks, r2, c2):
                        continue
                    found_followup = True
                    end_bits, cleared2 = apply_piece_and_clear(mid_bits, o_masks, r2, c2)
                    sc2 = evaluate_board_state(end_bits, cleared2, o_piece.cell_count, combo_streak=next_combo)
                    if sc2 > best_followup:
                        best_followup = sc2

        total_sc = base_sc + (followup_w * best_followup if found_followup else deadend_pen)
        if total_sc > best_total:
            best_total = total_sc
            best_move = BlockMove(
                slot_index=mv.slot_index,
                piece=mv.piece,
                target_row=mv.target_row,
                target_col=mv.target_col,
                lines_cleared=mv.lines_cleared,
                heuristic_score=total_sc,
            )

    return best_move


# ==============================================================================
# 3. TÍNH TỌA ĐỘ KÉO THẢ & VÒNG LẶP ĐIỀU KHIỂN GIỐNG NGƯỜI (LIVE LOOP)
# ==============================================================================
def compute_drag_endpoints(
    geom: BoardGeometry,
    move: BlockMove,
    lift_offset_cells: float = 0.0,
    vp_size: Optional[Tuple[int, int]] = None,
) -> Tuple[Tuple[int, int], Tuple[int, int]]:
    """
    Tính tọa độ điểm bắt đầu (trên khay) và điểm kết thúc (trên bảng 8×8) trong khung viewport.
    Có tính đến độ nâng ngón tay (lift_offset_cells) khi kéo trên điện thoại/giả lập.
    """
    bx1, by1, _, _ = geom.board_rect
    start_x = int(move.piece.center_x)
    start_y = int(move.piece.center_y)

    # Tâm hình học của mảnh khi khớp vào (target_row, target_col) trên bảng 8×8
    dst_x = bx1 + (move.target_col + move.piece.cols / 2.0) * geom.cell_w
    dst_y = by1 + (move.target_row + move.piece.rows / 2.0) * geom.cell_h

    # Nếu game nâng mảnh lên cao hơn ngón tay `lift_offset_cells` ô -> tay phải thả thấp hơn tương ứng
    drop_x = int(round(dst_x))
    drop_y = int(round(dst_y + float(lift_offset_cells) * geom.cell_h))

    if vp_size is not None:
        vw, vh = vp_size
        start_x = max(2, min(vw - 3, start_x))
        start_y = max(2, min(vh - 3, start_y))
        drop_x = max(2, min(vw - 3, drop_x))
        drop_y = max(2, min(vh - 3, drop_y))

    return (start_x, start_y), (drop_x, drop_y)


def _get_pace_params(profile_key: str) -> Dict[str, object]:
    """Lấy thông số tốc độ kéo & nghỉ giống người từ config.py."""
    profiles = getattr(config, "BLOCK_PACE_PROFILES", {})
    default_key = str(getattr(config, "BLOCK_DEFAULT_PACE_PROFILE", "human_fast"))
    return profiles.get(profile_key, profiles.get(default_key, {
        "drag_ms": (145, 225),
        "pause_sec": (0.12, 0.25),
        "jitter_px": 3,
        "bezier_arc_px": 11,
        "settle_ms": 48,
    }))


def _vp_to_region(vp: Tuple[int, int, int, int]) -> Dict[str, int]:
    """Chuyển tuple viewport (left, top, width, height) sang dict chuẩn cho safe_grab (MSS & ADB)."""
    return {
        "left": int(vp[0]),
        "top": int(vp[1]),
        "width": max(1, int(vp[2])),
        "height": max(1, int(vp[3])),
    }


def _resolve_exact_render_viewport(
    hwnd: Optional[int],
    fallback_vp: Tuple[int, int, int, int],
) -> Tuple[int, int, int, int]:
    """
    Ưu tiên lấy chính xác hình chữ nhật của cửa sổ con render Android (ví dụ 389×692 trên BlueStacks 5)
    để tránh bị cắt hụt lề phải khi tính tọa độ kéo và ánh xạ sang Android (900×1600).
    """
    if not hwnd:
        return fallback_vp
    try:
        child_hwnd = find_render_child_hwnd(hwnd, expected_vp=fallback_vp)
        if child_hwnd and child_hwnd != hwnd:
            rx, ry, rw, rh = get_window_rect(child_hwnd)
            if rw >= 200 and rh >= 300:
                aspect = rw / float(rh)
                if 0.45 <= aspect <= 0.72:
                    return int(rx), int(ry), int(rw), int(rh)
    except Exception as exc:
        logger.warning("Không lấy được rect render child cho Xếp Gạch: %s", exc)
    return fallback_vp


def _perform_drag_piece(
    drag_transport: str,
    adb: Optional[ADBManager],
    vp: Tuple[int, int, int, int],
    start_rel_px: Tuple[int, int],
    end_rel_px: Tuple[int, int],
    duration_ms: int,
    settle_ms: int,
    arc_px: int,
    stop_event: threading.Event,
    hwnd: Optional[int],
    log_cb: Callable[[str], None],
    uipi_warned_ref: List[bool],
) -> bool:
    """Thực thi thao tác kéo mảnh từ khay lên bảng (hỗ trợ Win32 Ngầm không chiếm chuột & ADB)."""
    g_left, g_top, g_w, g_h = vp
    sx = g_left + int(start_rel_px[0])
    sy = g_top + int(start_rel_px[1])
    ex = g_left + int(end_rel_px[0])
    ey = g_top + int(end_rel_px[1])

    if drag_transport == "win32_bg" and hwnd is not None:
        ok, err = post_background_swipe(
            hwnd,
            sx,
            sy,
            ex,
            ey,
            duration_ms=duration_ms,
            settle_ms=settle_ms,
            stop_event=stop_event,
            expected_vp=vp,
            arc_px=arc_px,
        )
        if not ok:
            if err == ERROR_ACCESS_DENIED:
                if not uipi_warned_ref:
                    uipi_warned_ref.append(True)
                    log_cb("Windows chặn kéo ngầm (ERROR_ACCESS_DENIED). Mở tool bằng Run as Administrator cùng quyền giả lập.")
            else:
                log_cb(f"[Xếp Gạch] Lỗi gửi kéo ngầm Win32 (mã lỗi: {err}, start=({sx},{sy}) -> end=({ex},{ey})).")
        return ok

    if adb is not None and adb.active_serial:
        android_sz = adb.screen_size if adb.screen_size else (int(g_w), int(g_h))
        ax1, ay1 = screen_to_android(sx, sy, vp, android_sz)
        ax2, ay2 = screen_to_android(ex, ey, vp, android_sz)
        ok_adb = adb.swipe(ax1, ay1, ax2, ay2, duration_ms=duration_ms)
        if not ok_adb:
            log_cb(f"[Xếp Gạch] Lỗi gửi lệnh kéo ADB ({adb.last_error or 'không phản hồi'}).")
        return ok_adb

    log_cb("[Xếp Gạch] Không có kênh kéo khả dụng (kiểm tra cửa sổ giả lập hoặc kết nối ADB).")
    return False


def _update_confirmed_score(state: BlockRunState, raw_score: Optional[int]) -> int:
    """
    Lọc nhiễu OCR điểm số (chống trường hợp hạt nổ bay ngang che chữ số làm điểm nhảy ảo):
    Chỉ chấp nhận điểm tăng hợp lệ khi ổn định hoặc tăng trong giới hạn hợp lý của 1 nước đi.
    """
    if raw_score is None or raw_score < 0:
        return state.last_confirmed_score

    init_max = int(getattr(config, "BLOCK_SCORE_INIT_MAX_DIRECT", 25000))
    max_jump = int(getattr(config, "BLOCK_SCORE_MAX_SINGLE_JUMP", 4500))
    confirm_tol = int(getattr(config, "BLOCK_SCORE_CONFIRM_DIFF_TOL", 600))

    if state.last_confirmed_score == 0:
        if state.pending_score_reading == raw_score or raw_score <= init_max:
            state.last_confirmed_score = raw_score
            state.pending_score_reading = None
        else:
            state.pending_score_reading = raw_score
        return state.last_confirmed_score

    delta = raw_score - state.last_confirmed_score
    if 0 <= delta <= max_jump:
        state.last_confirmed_score = raw_score
        state.pending_score_reading = None
    elif delta > max_jump:
        if state.pending_score_reading is not None and abs(raw_score - state.pending_score_reading) <= confirm_tol:
            state.last_confirmed_score = raw_score
            state.pending_score_reading = None
        else:
            state.pending_score_reading = raw_score

    return state.last_confirmed_score


def run_block_puzzle_loop(
    adb: ADBManager,
    get_viewport_func: Callable[[], Optional[Tuple[int, int, int, int]]],
    stop_event: threading.Event,
    log_cb: Callable[[str], None],
    capture_mode: str = "mss",
    target_score: int = 8000,
    pace_profile: str = "human_fast",
    lift_offset_cells: float = 0.0,
    get_hwnd_func: Optional[Callable[[], Optional[int]]] = None,
) -> BlockRunState:
    """
    Vòng lặp chính cho Auto Xếp Gạch 8×8 trên giả lập thật (MSS + Win32 Ngầm hoặc ADB).
    Tự động đọc bảng 8×8 + khay 3 mảnh, tính nước đi tối ưu, kéo mượt giống người
    và tự dừng chuẩn quanh mốc mục tiêu (5,000..8,000 điểm).
    """
    state = BlockRunState(
        target_score=int(target_score),
        effective_target_score=compute_effective_target_score(int(target_score)),
        pace_profile=pace_profile,
        lift_offset_cells=float(lift_offset_cells),
    )

    pace_cfg = _get_pace_params(pace_profile)
    drag_range = pace_cfg["drag_ms"]  # type: ignore
    pause_range = pace_cfg["pause_sec"]  # type: ignore
    jitter_px = int(pace_cfg["jitter_px"])  # type: ignore
    arc_max = int(pace_cfg["bezier_arc_px"])  # type: ignore
    settle_ms = int(pace_cfg["settle_ms"])  # type: ignore

    poll_sec = float(getattr(config, "BLOCK_POLL_INTERVAL_SEC", 0.06))
    anim_wait = float(getattr(config, "BLOCK_ANIM_SETTLE_WAIT_SEC", 0.07))
    verify_retry_wait = float(getattr(config, "BLOCK_VERIFY_RETRY_WAIT_SEC", 0.11))
    drag_retry_wait = float(getattr(config, "BLOCK_DRAG_RETRY_WAIT_SEC", 0.20))
    combo_pause_min, combo_pause_max = getattr(config, "BLOCK_COMBO_EXTRA_PAUSE_RANGE", (0.03, 0.07))
    lift_probe_thresh = max(1, int(getattr(config, "BLOCK_LIFT_PROBE_MISS_THRESHOLD", 1)))
    move_ban_thresh = max(1, int(getattr(config, "BLOCK_MOVE_FAIL_BAN_THRESHOLD", 2)))
    win32_fallback_thresh = max(2, int(getattr(config, "BLOCK_WIN32_FALLBACK_MISS_THRESHOLD", 4)))
    unknown_wait = float(getattr(config, "BLOCK_UNKNOWN_SCREEN_SLEEP_SEC", 0.35))
    max_misses = int(getattr(config, "BLOCK_MAX_CONSECUTIVE_MISSES", 6))
    no_move_limit = int(getattr(config, "BLOCK_NO_MOVE_RETRY_LIMIT", 4))
    lift_candidates = tuple(getattr(config, "BLOCK_LIFT_OFFSET_OPTIONS", (0.25, 0.0, 0.50, 0.85, -0.25)))

    # Khởi tạo lift_probe_index khớp với giá trị Lift ban đầu để lần dò đầu tiên luôn chuyển sang mốc mới
    if lift_candidates:
        state.lift_probe_index = min(
            range(len(lift_candidates)),
            key=lambda i: abs(float(lift_candidates[i]) - state.lift_offset_cells),
        )

    target_desc = (
        f"~{state.effective_target_score:,}đ (mốc {state.target_score:,}đ)"
        if state.effective_target_score > 0
        else "Không giới hạn"
    )
    log_cb(
        f"[Xếp Gạch] Sẵn sàng · Mục tiêu: {target_desc} · Nhịp: {pace_cfg.get('label', pace_profile)} · "
        f"Lift: {state.lift_offset_cells:.2f} ô"
    )

    sct = create_capture_session(adb, capture_mode=capture_mode)
    eff_vp_getter = (
        make_adb_viewport_getter(sct, adb) if capture_mode == "adb" else get_viewport_func
    )
    drag_transport = "win32_bg" if capture_mode == "mss" else "adb"
    win32_miss_streak = 0
    banned_moves: Set[Tuple[int, int, int]] = set()
    move_fail_counts: Dict[Tuple[int, int, int], int] = {}
    uipi_warned: List[bool] = []
    cached_geom: Optional[BoardGeometry] = None
    last_unknown_log = 0.0
    last_grab_warn = 0.0

    try:
        while not stop_event.is_set():
            vp = eff_vp_getter()
            if vp is None:
                now = time.time()
                if now - last_grab_warn >= 3.0:
                    log_cb("[Xếp Gạch] Chưa lấy được khung hình giả lập (kiểm tra cửa sổ không bị thu nhỏ).")
                    last_grab_warn = now
                if _sleep_check(unknown_wait, stop_event):
                    break
                continue

            hwnd = get_hwnd_func() if get_hwnd_func is not None else None
            if capture_mode == "mss" and hwnd is not None:
                vp = _resolve_exact_render_viewport(hwnd, vp)

            frame = safe_grab(sct, _vp_to_region(vp))
            if frame is None or frame.size == 0:
                now = time.time()
                if now - last_grab_warn >= 3.0:
                    log_cb(f"[Xếp Gạch] Không chụp được ảnh vùng VP {vp[2]}x{vp[3]} (thử Quét lại hoặc chuyển ADB).")
                    last_grab_warn = now
                if _sleep_check(poll_sec, stop_event):
                    break
                continue

            obs = observe_block_frame(frame, cached_geom=cached_geom)
            if not obs.active or obs.geometry is None:
                cached_geom = None
                banned_moves.clear()
                move_fail_counts.clear()
                now = time.time()
                if now - last_unknown_log >= 3.0:
                    log_cb("[Xếp Gạch] Đang chờ màn hình Event Xếp Gạch 8×8 xuất hiện...")
                    last_unknown_log = now
                if _sleep_check(unknown_wait, stop_event):
                    break
                continue

            cached_geom = obs.geometry

            # Kiểm tra điểm số hiện tại -> dừng đẹp nếu đã chạm mốc mục tiêu
            cur_score = _update_confirmed_score(state, obs.score)
            if state.effective_target_score > 0 and cur_score >= state.effective_target_score:
                state.target_reached = True
                log_cb(
                    f"[Xếp Gạch] Đã đạt {cur_score:,} điểm (mục tiêu ~{state.effective_target_score:,}đ) "
                    f"sau {state.moves_placed} nước -> Tự động dừng giống người chơi thật!"
                )
                break

            # Nếu bảng đang nổ sáng mạnh -> chờ ngắn cho hiệu ứng lắng xuống để đọc chính xác
            if obs.has_heavy_flash:
                if _sleep_check(anim_wait, stop_event):
                    break
                continue

            move = choose_best_move(
                obs.board,
                obs.tray,
                combo_streak=state.combo_streak,
                enable_lookahead=True,
                excluded_moves=banned_moves,
            )
            if move is None and banned_moves:
                # Đã loại trừ hết nước khả dụng -> mở khóa lại danh sách (ưu tiên chuyển kéo ADB nếu đang dùng Win32)
                banned_moves.clear()
                move_fail_counts.clear()
                if drag_transport == "win32_bg" and adb is not None and adb.active_serial:
                    drag_transport = "adb"
                    win32_miss_streak = 0
                    state.consecutive_misses = 0
                    state.lift_offset_cells = float(lift_offset_cells)
                    log_cb(
                        f"[Xếp Gạch] Win32 Ngầm kéo trượt liên tục -> Tự chuyển sang kéo ADB "
                        f"(giữ MSS chụp ảnh 15ms, Lift={state.lift_offset_cells:.2f} ô)!"
                    )
                move = choose_best_move(
                    obs.board,
                    obs.tray,
                    combo_streak=state.combo_streak,
                    enable_lookahead=True,
                )

            if move is None:
                state.no_move_retries += 1
                if state.no_move_retries >= no_move_limit:
                    log_cb("[Xếp Gạch] Không còn nước đặt hợp lệ trên bảng (chờ ván mới hoặc hết giờ).")
                    state.no_move_retries = 0
                    if _sleep_check(unknown_wait, stop_event):
                        break
                else:
                    if _sleep_check(anim_wait, stop_event):
                        break
                continue

            state.no_move_retries = 0

            # Tính điểm kéo-thả kèm lệch ngón tay ngẫu nhiên nhẹ (giống người thật)
            start_pt, end_pt = compute_drag_endpoints(
                obs.geometry,
                move,
                lift_offset_cells=state.lift_offset_cells,
                vp_size=(vp[2], vp[3]),
            )
            jx1 = random.randint(-jitter_px, jitter_px)
            jy1 = random.randint(-jitter_px, jitter_px)
            jx2 = random.randint(-jitter_px, jitter_px)
            jy2 = random.randint(-jitter_px, jitter_px)
            start_j = (max(2, min(vp[2] - 3, start_pt[0] + jx1)), max(2, min(vp[3] - 3, start_pt[1] + jy1)))
            end_j = (max(2, min(vp[2] - 3, end_pt[0] + jx2)), max(2, min(vp[3] - 3, end_pt[1] + jy2)))

            drag_ms = random.randint(int(drag_range[0]), int(drag_range[1]))
            arc_px = random.choice([-1, 1]) * random.randint(max(1, arc_max // 2), max(2, arc_max))

            before_board = obs.board
            before_score = state.last_confirmed_score

            ok = _perform_drag_piece(
                drag_transport=drag_transport,
                adb=adb,
                vp=vp,
                start_rel_px=start_j,
                end_rel_px=end_j,
                duration_ms=drag_ms,
                settle_ms=settle_ms,
                arc_px=arc_px,
                stop_event=stop_event,
                hwnd=hwnd,
                log_cb=log_cb,
                uipi_warned_ref=uipi_warned,
            )
            if not ok:
                if drag_transport == "win32_bg" and adb is not None and adb.active_serial:
                    drag_transport = "adb"
                    log_cb("[Xếp Gạch] Win32 Ngầm bị chặn -> Tự chuyển sang kéo ADB (vẫn giữ MSS đọc ảnh siêu tốc)!")
                if _sleep_check(drag_retry_wait, stop_event):
                    break
                continue

            # Nghỉ ngắn để game hoàn tất snap gạch & hiệu ứng nổ
            if _sleep_check(anim_wait, stop_event):
                break

            # Xác minh thực tế dựa trên trạng thái BẢNG 8×8 / ĐIỂM / NỔ SÁNG (không bị đánh lừa khi mảnh đang thu nhỏ về khay)
            placed_ok = False
            verify_frame = safe_grab(sct, _vp_to_region(vp))
            if verify_frame is not None and verify_frame.size > 0:
                after_obs = observe_block_frame(verify_frame, cached_geom=cached_geom)
                if after_obs.active:
                    if after_obs.score is not None:
                        _update_confirmed_score(state, after_obs.score)
                    if (
                        after_obs.board != before_board
                        or after_obs.has_heavy_flash
                        or state.last_confirmed_score > before_score
                    ):
                        placed_ok = True
                    else:
                        # Bảng chưa đổi sau 70ms -> chờ thêm 110ms cho hiệu ứng snap trễ hoặc nảy ngược về khay lắng hẳn
                        if _sleep_check(verify_retry_wait, stop_event):
                            break
                        verify_frame_2 = safe_grab(sct, _vp_to_region(vp))
                        if verify_frame_2 is not None and verify_frame_2.size > 0:
                            after_obs_2 = observe_block_frame(verify_frame_2, cached_geom=cached_geom)
                            if after_obs_2.active:
                                if after_obs_2.score is not None:
                                    _update_confirmed_score(state, after_obs_2.score)
                                if (
                                    after_obs_2.board != before_board
                                    or after_obs_2.has_heavy_flash
                                    or state.last_confirmed_score > before_score
                                ):
                                    placed_ok = True
                else:
                    # Màn hình vừa kết thúc ván / chuyển cảnh -> tránh coi là lỗi kéo
                    placed_ok = True
            else:
                placed_ok = True

            if placed_ok:
                state.consecutive_misses = 0
                win32_miss_streak = 0
                banned_moves.clear()
                move_fail_counts.clear()
                state.moves_placed += 1
                state.lines_cleared_est += move.lines_cleared
                state.combo_streak = (state.combo_streak + 1) if move.lines_cleared > 0 else 0

                if state.moves_placed == 1 or state.moves_placed % 5 == 0 or move.lines_cleared >= 2:
                    clear_tag = f" · Xóa {move.lines_cleared} dòng!" if move.lines_cleared > 0 else ""
                    log_cb(
                        f"[Xếp Gạch] #{state.moves_placed} · Slot {move.slot_index + 1} -> "
                        f"({move.target_row},{move.target_col}){clear_tag} · Điểm: {state.last_confirmed_score:,}"
                    )
            else:
                state.consecutive_misses += 1
                move_key = (move.slot_index, move.target_row, move.target_col)
                move_fail_counts[move_key] = move_fail_counts.get(move_key, 0) + 1
                if move_fail_counts[move_key] >= move_ban_thresh:
                    banned_moves.add(move_key)
                    log_cb(
                        f"[Xếp Gạch] Slot {move.slot_index + 1} -> ({move.target_row},{move.target_col}) chưa khớp "
                        f"-> Chuyển sang mảnh/vị trí khác!"
                    )

                if drag_transport == "win32_bg":
                    win32_miss_streak += 1
                    if win32_miss_streak >= win32_fallback_thresh and adb is not None and adb.active_serial:
                        drag_transport = "adb"
                        state.consecutive_misses = 0
                        win32_miss_streak = 0
                        banned_moves.clear()
                        move_fail_counts.clear()
                        state.lift_offset_cells = float(lift_offset_cells)
                        if lift_candidates:
                            state.lift_probe_index = min(
                                range(len(lift_candidates)),
                                key=lambda i: abs(float(lift_candidates[i]) - state.lift_offset_cells),
                            )
                        log_cb(
                            f"[Xếp Gạch] Win32 Ngầm kéo trượt {win32_fallback_thresh} lần liên tiếp -> Tự chuyển sang kéo ADB "
                            f"(giữ MSS chụp ảnh 15ms, Lift={state.lift_offset_cells:.2f} ô)!"
                        )
                        continue

                if state.consecutive_misses >= max_misses:
                    cached_geom = None
                    state.consecutive_misses = 0
                    log_cb("[Xếp Gạch] Quét lại tọa độ khung bảng 8×8...")
                elif state.auto_adjust_lift and (state.consecutive_misses % lift_probe_thresh == 0) and lift_candidates:
                    state.lift_probe_index = (state.lift_probe_index + 1) % len(lift_candidates)
                    state.lift_offset_cells = float(lift_candidates[state.lift_probe_index])
                    log_cb(
                        f"[Xếp Gạch] Mảnh chưa khớp ô -> Tự dò bù nâng tay Lift = {state.lift_offset_cells:.2f} ô"
                    )

            # Nghỉ quan sát tự nhiên giống người thật (thêm nhịp nghỉ nhẹ sau khi ăn combo lớn)
            pause_sec = random.uniform(float(pause_range[0]), float(pause_range[1]))
            if move.lines_cleared >= 2:
                pause_sec += random.uniform(float(combo_pause_min), float(combo_pause_max))
            if _sleep_check(pause_sec, stop_event):
                break
    finally:
        if hasattr(sct, "close"):
            try:
                sct.close()
            except Exception as exc:
                logger.warning("Lỗi đóng capture session Xếp Gạch: %s", exc)

    return state
