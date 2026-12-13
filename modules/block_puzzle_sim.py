"""
Trình Mô Phỏng Event Xếp Gạch 8×8 (Video-Matched Block Puzzle Simulator).
Mô phỏng chính xác cơ chế từ video mẫu (lưới 8×8 bánh ngọt 4 màu pastel, khay 3 ô nạp lại
ngay từng mảnh 1-by-1, thanh điểm xanh tím, đồng hồ 60s, hiệu ứng nổ hạt) và chạy trực tiếp
qua pipeline Thị giác OpenCV + AI Solver thật của `modules/block_puzzle.py` để test offline 100%.
"""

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
from modules.block_puzzle import (
    BlockMove,
    BoardGeometry,
    choose_best_move,
    compute_drag_endpoints,
    compute_effective_target_score,
    observe_block_frame,
)

logger = logging.getLogger(__name__)

# Bảng màu BGR bánh ngọt 4 màu pastel giống hệt video mẫu (Kem, Hồng dâu, Xanh matcha, Vàng bơ)
SIM_BLOCK_PALETTE_BGR: Tuple[Tuple[int, int, int], ...] = (
    (205, 232, 240),  # Kem bánh mì (Cream)
    (168, 146, 236),  # Hồng dâu (Pink)
    (118, 214, 178),  # Xanh matcha (Matcha Green)
    (102, 198, 244),  # Vàng bơ (Butter Yellow)
)

# Bộ mảnh gạch quan sát thực tế từ video (1×2..1×5, 2×2, 2×3, 3×3, L/J/T/S/Z, góc 3 ô)
SIM_PIECE_CATALOG: Tuple[Tuple[Tuple[int, int], ...], ...] = (
    ((0, 0), (0, 1)),
    ((0, 0), (1, 0)),
    ((0, 0), (0, 1), (0, 2)),
    ((0, 0), (1, 0), (2, 0)),
    ((0, 0), (0, 1), (0, 2), (0, 3)),
    ((0, 0), (1, 0), (2, 0), (3, 0)),
    ((0, 0), (0, 1), (0, 2), (0, 3), (0, 4)),
    ((0, 0), (1, 0), (2, 0), (3, 0), (4, 0)),
    ((0, 0), (0, 1), (1, 0), (1, 1)),
    ((0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2)),
    ((0, 0), (0, 1), (1, 0), (1, 1), (2, 0), (2, 1)),
    ((0, 0), (0, 1), (0, 2), (0, 3), (1, 0), (1, 1), (1, 2), (1, 3)),
    ((0, 0), (0, 1), (1, 0), (1, 1), (2, 0), (2, 1), (3, 0), (3, 1)),
    ((0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2), (2, 0), (2, 1), (2, 2)),
    # Góc 3 ô (4 hướng)
    ((0, 0), (1, 0), (1, 1)),
    ((0, 1), (1, 0), (1, 1)),
    ((0, 0), (0, 1), (1, 0)),
    ((0, 0), (0, 1), (1, 1)),
    # Chữ T (4 hướng)
    ((0, 0), (0, 1), (0, 2), (1, 1)),
    ((0, 1), (1, 0), (1, 1), (1, 2)),
    ((0, 0), (1, 0), (1, 1), (2, 0)),
    ((0, 1), (1, 0), (1, 1), (2, 1)),
    # Chữ Z / S (4 hướng)
    ((0, 0), (0, 1), (1, 1), (1, 2)),
    ((0, 1), (0, 2), (1, 0), (1, 1)),
    ((0, 1), (1, 0), (1, 1), (2, 0)),
    ((0, 0), (1, 0), (1, 1), (2, 1)),
    # Chữ L / J 4 ô
    ((0, 0), (1, 0), (2, 0), (2, 1)),
    ((0, 1), (1, 1), (2, 0), (2, 1)),
    ((0, 0), (0, 1), (0, 2), (1, 0)),
    ((0, 0), (0, 1), (0, 2), (1, 2)),
)


@dataclass
class SimPiece:
    """Một mảnh gạch trong khay của trình mô phỏng."""

    cells: Tuple[Tuple[int, int], ...]
    color_idx: int
    rows: int
    cols: int


@dataclass
class SimParticle:
    """Hạt vụ nổ bánh ngọt hiển thị khi xóa dòng."""

    x: float
    y: float
    vx: float
    vy: float
    color_bgr: Tuple[int, int, int]
    life: float
    max_life: float


@dataclass
class SimPopupText:
    """Chữ nổi cộng điểm (+100, +200, X2...) hiển thị trên bảng."""

    x: float
    y: float
    text: str
    color_bgr: Tuple[int, int, int]
    life: float


@dataclass
class SimRunSummary:
    """Báo cáo tổng kết sau một ván chạy thử mô phỏng."""

    final_score: int
    target_score: int
    effective_target: int
    moves_placed: int
    lines_cleared: int
    max_combo: int
    elapsed_sec: float
    vision_reads: int
    vision_mismatches: int
    target_reached: bool
    game_over: bool


class BlockPuzzleSimEngine:
    """
    Engine mô phỏng chuẩn game Xếp Gạch 8×8 theo video mẫu:
    - Sinh bảng 8×8, khay 3 mảnh nạp lại ngay từng ô (1-by-1 refill)
    - Kết xuất khung hình OpenCV BGR giống giao diện thật (có hiệu ứng nổ & thanh điểm)
    - Nhận thao tác kéo-thả theo tọa độ pixel thật (kiểm chứng ngược lại tính toán của bot)
    """

    def __init__(
        self,
        width: Optional[int] = None,
        height: Optional[int] = None,
        seed: Optional[int] = None,
        round_duration_sec: Optional[float] = None,
        lift_offset_cells: float = 0.0,
    ) -> None:
        self.width = int(width if width is not None else getattr(config, "BLOCK_SIM_WIDTH", 450))
        self.height = int(height if height is not None else getattr(config, "BLOCK_SIM_HEIGHT", 800))
        self.grid_size = int(getattr(config, "BLOCK_GRID_SIZE", 8))
        self.slot_count = int(getattr(config, "BLOCK_TRAY_SLOT_COUNT", 3))
        self.round_duration_sec = float(
            round_duration_sec
            if round_duration_sec is not None
            else getattr(config, "BLOCK_SIM_ROUND_DURATION_SEC", 60.0)
        )
        self.lift_offset_cells = float(lift_offset_cells)
        self.rng = random.Random(seed)
        self._digits = assets.get_phieuluu_digit_templates()

        # Tọa độ layout khớp tỉ lệ chuẩn trong config.py
        b_rel = getattr(config, "BLOCK_BOARD_ROI_REL", (0.073, 0.324, 0.906, 0.785))
        t_rel = getattr(config, "BLOCK_TRAY_ROI_REL", (0.073, 0.825, 0.906, 0.985))
        s_rel = getattr(config, "BLOCK_SCORE_ROI_REL", (0.250, 0.232, 0.750, 0.300))

        bx1 = int(round(b_rel[0] * self.width))
        bx2 = int(round(b_rel[2] * self.width))
        board_side = bx2 - bx1
        by1 = int(round(b_rel[1] * self.height))
        by2 = by1 + board_side
        self.board_rect = (bx1, by1, bx2, by2)
        self.cell_w = board_side / float(self.grid_size)
        self.cell_h = board_side / float(self.grid_size)

        ty1 = max(by2 + int(self.height * 0.036), int(round(t_rel[1] * self.height)))
        ty2 = min(self.height - 8, ty1 + int(round((t_rel[3] - t_rel[1]) * self.height)))
        self.tray_rect = (bx1, ty1, bx2, ty2)
        self.score_rect = (
            int(round(s_rel[0] * self.width)),
            int(round(s_rel[1] * self.height)),
            int(round(s_rel[2] * self.width)),
            int(round(s_rel[3] * self.height)),
        )

        self.board: List[List[int]] = [[0] * self.grid_size for _ in range(self.grid_size)]
        self.tray: List[Optional[SimPiece]] = [None] * self.slot_count
        self.score: int = 0
        self.combo_streak: int = 0
        self.max_combo: int = 0
        self.moves_placed: int = 0
        self.lines_cleared_total: int = 0
        self.elapsed_sec: float = 0.0
        self.particles: List[SimParticle] = []
        self.popups: List[SimPopupText] = []
        self.active_drag_overlay: Optional[Tuple[List[Tuple[int, int]], Tuple[int, int], Optional[Tuple[int, int, SimPiece]]]] = None
        self.reset()

    def reset(self, seed: Optional[int] = None) -> None:
        """Khởi tạo lại ván chơi mới."""
        if seed is not None:
            self.rng = random.Random(seed)
        self.board = [[0] * self.grid_size for _ in range(self.grid_size)]
        self.score = 0
        self.combo_streak = 0
        self.max_combo = 0
        self.moves_placed = 0
        self.lines_cleared_total = 0
        self.elapsed_sec = 0.0
        self.particles.clear()
        self.popups.clear()
        self.active_drag_overlay = None
        # Bàn khởi đầu giống thật trong video: dấu cộng (+) chừa lỗ 2×2 ở giữa + mảnh 2×2 ở Slot 0
        for r in range(self.grid_size):
            for c in range(self.grid_size):
                in_cross = (r in (3, 4) or c in (3, 4)) and not (r in (3, 4) and c in (3, 4))
                if in_cross:
                    self.board[r][c] = 4 if (r in (2, 3, 4, 5) and c in (2, 3, 4, 5)) else 2
        self.tray[0] = SimPiece(cells=((0, 0), (0, 1), (1, 0), (1, 1)), color_idx=3, rows=2, cols=2)
        for idx in range(1, self.slot_count):
            self.tray[idx] = self._spawn_piece()

    def _spawn_piece(self) -> SimPiece:
        """Sinh ngẫu nhiên 1 mảnh gạch mới (có trọng số ưu tiên các mảnh vừa phải dễ chơi như game thật)."""
        # Chọn thiên về mảnh 2..4 ô (~75%) và mảnh lớn 1×5 / 2×3 / 3×3 (~25%)
        small_pool = SIM_PIECE_CATALOG[:9] + SIM_PIECE_CATALOG[12:]
        large_pool = SIM_PIECE_CATALOG[6:12]
        if self.rng.random() < 0.78:
            cells = self.rng.choice(small_pool)
        else:
            cells = self.rng.choice(large_pool)
        rows = max(r for r, _ in cells) + 1
        cols = max(c for _, c in cells) + 1
        color_idx = self.rng.randint(1, len(SIM_BLOCK_PALETTE_BGR))
        return SimPiece(cells=cells, color_idx=color_idx, rows=rows, cols=cols)

    def get_binary_board(self) -> List[List[int]]:
        """Trả về ma trận nhị phân 0/1 (ground truth) để đối chiếu độ chính xác OpenCV."""
        return [[1 if cell > 0 else 0 for cell in row] for row in self.board]

    def can_place_piece(self, piece: SimPiece, row: int, col: int) -> bool:
        """Kiểm tra mảnh có đặt vừa tại (row, col) không."""
        for dr, dc in piece.cells:
            rr, cc = row + dr, col + dc
            if rr < 0 or rr >= self.grid_size or cc < 0 or cc >= self.grid_size:
                return False
            if self.board[rr][cc] != 0:
                return False
        return True

    def has_any_valid_move(self) -> bool:
        """Kiểm tra khay hiện tại còn ít nhất 1 nước đi hợp lệ hay không."""
        for piece in self.tray:
            if piece is None:
                continue
            for r in range(self.grid_size - piece.rows + 1):
                for c in range(self.grid_size - piece.cols + 1):
                    if self.can_place_piece(piece, r, c):
                        return True
        return False

    def try_drop_by_pixels(
        self,
        start_xy: Tuple[int, int],
        drop_xy: Tuple[int, int],
    ) -> Tuple[bool, int, int]:
        """
        Nhận tọa độ kéo-thả pixel thật từ Bot (start_xy -> drop_xy), quy đổi sang slot khay
        và ô đích (row, col) có tính lift_offset_cells của simulator.
        Trả về (placed_ok, lines_cleared, points_gained).
        """
        tx1, ty1, tx2, ty2 = self.tray_rect
        if not (tx1 <= start_xy[0] <= tx2 and ty1 <= start_xy[1] <= ty2):
            return False, 0, 0
        slot_w = max(1.0, (tx2 - tx1) / float(self.slot_count))
        slot_idx = max(0, min(self.slot_count - 1, int((start_xy[0] - tx1) / slot_w)))
        piece = self.tray[slot_idx]
        if piece is None:
            return False, 0, 0

        # Quy đổi ngược tọa độ thả tay -> tâm hình học của mảnh (trừ lift_offset_cells)
        bx1, by1, _, _ = self.board_rect
        piece_center_x = float(drop_xy[0])
        piece_center_y = float(drop_xy[1]) - self.lift_offset_cells * self.cell_h

        col = int(round((piece_center_x - bx1) / self.cell_w - piece.cols / 2.0))
        row = int(round((piece_center_y - by1) / self.cell_h - piece.rows / 2.0))

        return self.place_piece(slot_idx, row, col)

    def place_piece(self, slot_idx: int, row: int, col: int) -> Tuple[bool, int, int]:
        """Đặt mảnh từ slot_idx vào (row, col), xóa dòng đầy, cộng điểm và nạp lại ngay mảnh mới."""
        if not (0 <= slot_idx < self.slot_count):
            return False, 0, 0
        piece = self.tray[slot_idx]
        if piece is None or not self.can_place_piece(piece, row, col):
            return False, 0, 0

        for dr, dc in piece.cells:
            self.board[row + dr][col + dc] = piece.color_idx

        full_rows = [r for r in range(self.grid_size) if all(self.board[r][c] > 0 for c in range(self.grid_size))]
        full_cols = [c for c in range(self.grid_size) if all(self.board[r][c] > 0 for r in range(self.grid_size))]
        lines = len(full_rows) + len(full_cols)

        cleared_coords = set()
        for r in full_rows:
            for c in range(self.grid_size):
                cleared_coords.add((r, c))
        for c in full_cols:
            for r in range(self.grid_size):
                cleared_coords.add((r, c))

        bx1, by1, _, _ = self.board_rect
        part_life = float(getattr(config, "BLOCK_SIM_PARTICLE_DURATION_SEC", 0.32))
        for r, c in cleared_coords:
            c_idx = max(1, self.board[r][c]) - 1
            bgr = SIM_BLOCK_PALETTE_BGR[c_idx % len(SIM_BLOCK_PALETTE_BGR)]
            px = bx1 + (c + 0.5) * self.cell_w
            py = by1 + (r + 0.5) * self.cell_h
            for _ in range(2):
                self.particles.append(
                    SimParticle(
                        x=px,
                        y=py,
                        vx=self.rng.uniform(-110.0, 110.0),
                        vy=self.rng.uniform(-140.0, 60.0),
                        color_bgr=bgr,
                        life=part_life,
                        max_life=part_life,
                    )
                )
            self.board[r][c] = 0

        pts_cell = int(getattr(config, "BLOCK_SIM_POINTS_PER_CELL", 0))
        pts_line = int(getattr(config, "BLOCK_SIM_POINTS_PER_LINE", 100))
        pts_combo = int(getattr(config, "BLOCK_SIM_COMBO_STEP_BONUS", 120))

        gained = len(piece.cells) * pts_cell
        if lines > 0:
            self.combo_streak += 1
            self.max_combo = max(self.max_combo, self.combo_streak)
            # Khớp luật điểm thật từ video: 1 dòng=+100, 2 dòng=+300, 3 dòng=+600, 4 dòng=+680+ & nhân Liên đòn
            base_line_pts = pts_line * (lines * (lines + 1) // 2)
            combo_bonus = pts_combo * min(self.combo_streak - 1, 8) * lines
            line_pts = base_line_pts + combo_bonus
            gained += line_pts
            self.lines_cleared_total += lines

            cx = bx1 + (col + piece.cols * 0.5) * self.cell_w
            cy = by1 + (row + piece.rows * 0.5) * self.cell_h
            self.popups.append(SimPopupText(x=cx, y=cy, text=f"+{line_pts}", color_bgr=(255, 210, 90), life=0.45))
            if self.combo_streak >= 2:
                self.popups.append(
                    SimPopupText(x=cx, y=cy + 22, text=f"X{self.combo_streak}", color_bgr=(230, 145, 255), life=0.50)
                )
        else:
            self.combo_streak = 0

        self.score += gained
        self.moves_placed += 1

        # Cơ chế thực tế phát hiện từ video: nạp lại NGAY mảnh mới vào đúng slot vừa đặt (1-by-1 refill)
        self.tray[slot_idx] = self._spawn_piece()
        return True, lines, gained

    def step_effects(self, dt: float) -> None:
        """Cập nhật đồng hồ, hạt nổ và chữ nổi."""
        self.elapsed_sec += max(0.0, float(dt))
        alive_p: List[SimParticle] = []
        for p in self.particles:
            p.life -= dt
            if p.life > 0:
                p.x += p.vx * dt
                p.y += p.vy * dt
                p.vy += 320.0 * dt
                alive_p.append(p)
        self.particles = alive_p

        alive_t: List[SimPopupText] = []
        for pop in self.popups:
            pop.life -= dt
            if pop.life > 0:
                pop.y -= 28.0 * dt
                alive_t.append(pop)
        self.popups = alive_t

    def _draw_rounded_block(
        self,
        canvas: np.ndarray,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        color_bgr: Tuple[int, int, int],
    ) -> None:
        """Vẽ 1 viên gạch bánh ngọt bo góc có viền sáng/tối nhẹ giống video."""
        pad = max(1, int(round((x2 - x1) * 0.06)))
        ix1, iy1 = x1 + pad, y1 + pad
        ix2, iy2 = max(ix1 + 2, x2 - pad), max(iy1 + 2, y2 - pad)
        dark = tuple(max(0, int(c * 0.72)) for c in color_bgr)
        light = tuple(min(255, int(c * 1.12)) for c in color_bgr)
        cv2.rectangle(canvas, (ix1, iy1), (ix2, iy2), dark, -1)
        cv2.rectangle(canvas, (ix1 + 1, iy1 + 1), (ix2 - 1, max(iy1 + 2, iy2 - 3)), color_bgr, -1)
        cv2.rectangle(canvas, (ix1 + 3, iy1 + 2), (max(ix1 + 4, ix2 - 3), min(iy2 - 2, iy1 + 5)), light, -1)

    def _draw_score_digits(self, canvas: np.ndarray, score_val: int) -> None:
        """Vẽ điểm số trắng đậm bằng chính font 24×16 trong assets.py để OCR test 1:1 như game thật."""
        sx1, sy1, sx2, sy2 = self.score_rect
        # Viền cam + nền xanh tím đặc trưng của thanh điểm
        cv2.rectangle(canvas, (sx1 - 4, sy1 - 4), (sx2 + 4, sy2 + 4), (72, 138, 224), -1)
        cv2.rectangle(canvas, (sx1, sy1), (sx2, sy2), (140, 82, 62), -1)

        text = str(max(0, int(score_val)))
        bh = sy2 - sy1
        digit_h = max(16, int(round(bh * 0.64)))
        digit_w = max(10, int(round(digit_h * (16.0 / 24.0))))
        gap = max(3, digit_w // 4)
        total_w = len(text) * digit_w + max(0, len(text) - 1) * gap
        cur_x = sx1 + max(4, (sx2 - sx1 - total_w) // 2)
        top_y = sy1 + max(2, (bh - digit_h) // 2)

        for ch in text:
            tpl = self._digits.get(ch)
            if tpl is not None and tpl.size > 0:
                scaled = cv2.resize(tpl, (digit_w, digit_h), interpolation=cv2.INTER_AREA)
                mask = scaled > 110
                roi = canvas[top_y : top_y + digit_h, cur_x : cur_x + digit_w]
                if roi.shape[0] == digit_h and roi.shape[1] == digit_w:
                    roi[mask] = (252, 252, 252)
            else:
                cv2.putText(
                    canvas,
                    ch,
                    (cur_x, top_y + digit_h - 2),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.85,
                    (252, 252, 252),
                    2,
                )
            cur_x += digit_w + gap

    def render_frame(self, draw_debug_overlay: bool = True) -> np.ndarray:
        """Kết xuất khung hình BGR 9:16 giống hệt giao diện event Xếp Gạch trong video."""
        canvas = np.zeros((self.height, self.width, 3), dtype=np.uint8)

        # 1. Nền tiệm bánh: rèm đỏ trên + tường xanh pastel dưới
        split_y = int(self.height * 0.25)
        canvas[:split_y, :] = (66, 48, 128)   # Đỏ rượu rèm trên
        canvas[split_y:, :] = (198, 152, 92)  # Xanh dương pastel nền tiệm bánh

        # Sọc rèm nhẹ phía trên
        for x in range(0, self.width, 34):
            cv2.rectangle(canvas, (x, 0), (min(self.width, x + 16), split_y), (56, 40, 114), -1)

        # 2. Đồng hồ đếm ngược ở đỉnh màn hình
        rem_sec = max(0, int(round(self.round_duration_sec - self.elapsed_sec)))
        cv2.circle(canvas, (self.width // 2 - 18, int(self.height * 0.044)), 8, (245, 245, 245), 2)
        cv2.putText(
            canvas,
            f"{rem_sec}",
            (self.width // 2 - 4, int(self.height * 0.052)),
            cv2.FONT_HERSHEY_DUPLEX,
            0.72,
            (250, 250, 250),
            2,
            cv2.LINE_AA,
        )

        # 3. Hai nhân vật chibi dễ thương (giống 2 avatar co-op trong video)
        av_y = int(self.height * 0.155)
        cv2.circle(canvas, (int(self.width * 0.30), av_y), 28, (182, 232, 246), -1)
        cv2.circle(canvas, (int(self.width * 0.70), av_y), 28, (198, 120, 160), -1)
        cv2.circle(canvas, (int(self.width * 0.76), av_y - 16), 12, (195, 110, 46), -1)
        cv2.putText(
            canvas,
            "AI",
            (int(self.width * 0.76) - 9, av_y - 12),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.38,
            (255, 255, 255),
            1,
            cv2.LINE_AA,
        )

        # 4. Thanh điểm xanh tím + chữ số trắng đậm
        self._draw_score_digits(canvas, self.score)

        # 5. Khung gỗ bảng 8×8 và nền khay 3 mảnh
        bx1, by1, bx2, by2 = self.board_rect
        tx1, ty1, tx2, ty2 = self.tray_rect
        frame_pad = 10
        cv2.rectangle(
            canvas,
            (max(0, bx1 - frame_pad), max(0, by1 - frame_pad)),
            (min(self.width - 1, bx2 + frame_pad), min(self.height - 1, ty2 + frame_pad)),
            (74, 98, 164),
            -1,
        )
        cv2.rectangle(canvas, (bx1, by1), (bx2, by2), (38, 52, 86), -1)

        # Vẽ từng ô trong lưới 8×8
        for r in range(self.grid_size):
            cy1 = by1 + int(round(r * self.cell_h))
            cy2 = by1 + int(round((r + 1) * self.cell_h))
            for c in range(self.grid_size):
                cx1 = bx1 + int(round(c * self.cell_w))
                cx2 = bx1 + int(round((c + 1) * self.cell_w))
                # Ô nền gỗ trống tối hơn viền nhẹ
                cv2.rectangle(canvas, (cx1 + 1, cy1 + 1), (cx2 - 1, cy2 - 1), (34, 48, 82), -1)
                val = self.board[r][c]
                if val > 0:
                    bgr = SIM_BLOCK_PALETTE_BGR[(val - 1) % len(SIM_BLOCK_PALETTE_BGR)]
                    self._draw_rounded_block(canvas, cx1, cy1, cx2, cy2, bgr)

        # 6. Khay 3 mảnh bên dưới (mini-block tỉ lệ ~0.44 ô bảng, cách bảng bằng thanh gỗ dấu chân)
        cv2.rectangle(canvas, (tx1, ty1), (tx2, ty2), (38, 52, 84), -1)
        slot_w = (tx2 - tx1) / float(self.slot_count)
        mini_ratio = float(getattr(config, "BLOCK_TRAY_MINI_CELL_RATIO", 0.44))
        mini_sz = max(6.0, self.cell_w * mini_ratio)

        for idx, piece in enumerate(self.tray):
            if piece is None:
                continue
            scx = tx1 + (idx + 0.5) * slot_w
            scy = (ty1 + ty2) * 0.5
            pw = piece.cols * mini_sz
            ph = piece.rows * mini_sz
            ox = scx - pw * 0.5
            oy = scy - ph * 0.5
            bgr = SIM_BLOCK_PALETTE_BGR[(piece.color_idx - 1) % len(SIM_BLOCK_PALETTE_BGR)]
            for dr, dc in piece.cells:
                mx1 = int(round(ox + dc * mini_sz))
                my1 = int(round(oy + dr * mini_sz))
                mx2 = int(round(ox + (dc + 1) * mini_sz))
                my2 = int(round(oy + (dr + 1) * mini_sz))
                self._draw_rounded_block(canvas, mx1, my1, mx2, my2, bgr)

        # 7. Hiệu ứng hạt nổ & chữ nổi (nhẹ và gọn để không làm mù mắt người xem)
        for p in self.particles:
            rad = max(2, int(round(6 * (p.life / max(0.01, p.max_life)))))
            cv2.circle(canvas, (int(p.x), int(p.y)), rad, p.color_bgr, -1)

        for pop in self.popups:
            cv2.putText(
                canvas,
                pop.text,
                (max(12, int(pop.x) - 24), max(24, int(pop.y))),
                cv2.FONT_HERSHEY_DUPLEX,
                0.72,
                (30, 30, 30),
                4,
                cv2.LINE_AA,
            )
            cv2.putText(
                canvas,
                pop.text,
                (max(12, int(pop.x) - 24), max(24, int(pop.y))),
                cv2.FONT_HERSHEY_DUPLEX,
                0.72,
                pop.color_bgr,
                2,
                cv2.LINE_AA,
            )

        # 8. Lớp phủ đường kéo Bezier & bóng đích (chỉ vẽ khi xem trực quan trên cửa sổ mô phỏng)
        if draw_debug_overlay and self.active_drag_overlay is not None:
            trail, cur_pt, ghost_info = self.active_drag_overlay
            if ghost_info is not None:
                gr, gc, g_piece = ghost_info
                for dr, dc in g_piece.cells:
                    gx1 = bx1 + int(round((gc + dc) * self.cell_w))
                    gy1 = by1 + int(round((gr + dr) * self.cell_h))
                    gx2 = bx1 + int(round((gc + dc + 1) * self.cell_w))
                    gy2 = by1 + int(round((gr + dr + 1) * self.cell_h))
                    cv2.rectangle(canvas, (gx1 + 2, gy1 + 2), (gx2 - 2, gy2 - 2), (80, 255, 140), 2)
            for i in range(1, len(trail)):
                cv2.line(canvas, trail[i - 1], trail[i], (56, 189, 248), 2, cv2.LINE_AA)
            cv2.circle(canvas, cur_pt, 8, (56, 189, 248), -1)
            cv2.circle(canvas, cur_pt, 10, (255, 255, 255), 2)

        return canvas


def run_headless_simulation(
    target_score: int = 8000,
    pace_profile: str = "human_fast",
    seed: int = 42,
    lift_offset_cells: float = 0.0,
    round_duration_sec: Optional[float] = None,
    max_moves: int = 250,
) -> SimRunSummary:
    """
    Chạy mô phỏng toàn bộ quy trình thật (Render khung hình BGR -> OpenCV Vision -> OCR Điểm ->
    AI Solver -> Tọa độ kéo pixel -> Engine đặt mảnh) không cần GUI để kiểm thử định lượng.
    """
    eff_duration = float(
        round_duration_sec
        if round_duration_sec is not None
        else getattr(config, "BLOCK_SIM_ROUND_DURATION_SEC", 30.0)
    )
    sim = BlockPuzzleSimEngine(seed=seed, round_duration_sec=eff_duration, lift_offset_cells=lift_offset_cells)
    rng = random.Random(seed + 1009)
    effective_target = compute_effective_target_score(target_score, rng=rng)
    profiles = getattr(config, "BLOCK_PACE_PROFILES", {})
    pace_cfg = profiles.get(pace_profile, profiles.get("human_fast", {}))
    drag_range = pace_cfg.get("drag_ms", (95, 145))
    pause_range = pace_cfg.get("pause_sec", (0.06, 0.13))
    combo_min, combo_max = getattr(config, "BLOCK_COMBO_EXTRA_PAUSE_RANGE", (0.03, 0.07))
    anim_settle = float(getattr(config, "BLOCK_ANIM_SETTLE_WAIT_SEC", 0.07))

    vision_reads = 0
    vision_mismatches = 0
    cached_geom: Optional[BoardGeometry] = None
    target_reached = False
    game_over = False

    while sim.elapsed_sec < sim.round_duration_sec and sim.moves_placed < max_moves:
        frame = sim.render_frame(draw_debug_overlay=False)
        obs = observe_block_frame(frame, cached_geom=cached_geom)
        vision_reads += 1

        if not obs.active or obs.geometry is None:
            vision_mismatches += 1
            break
        cached_geom = obs.geometry

        # Đối chiếu độ chính xác đọc lưới 8×8 & điểm số OCR so với ground truth của simulator
        if obs.board != sim.get_binary_board():
            vision_mismatches += 1
        if obs.score is not None and obs.score != sim.score:
            vision_mismatches += 1

        cur_score = obs.score if obs.score is not None else sim.score
        if effective_target > 0 and cur_score >= effective_target:
            target_reached = True
            break

        move = choose_best_move(obs.board, obs.tray, combo_streak=sim.combo_streak, enable_lookahead=True)
        if move is None:
            game_over = True
            break

        start_pt, drop_pt = compute_drag_endpoints(
            obs.geometry,
            move,
            lift_offset_cells=lift_offset_cells,
            vp_size=(sim.width, sim.height),
        )
        placed_ok, cleared, _ = sim.try_drop_by_pixels(start_pt, drop_pt)
        if not placed_ok:
            vision_mismatches += 1
            game_over = True
            break

        # Cộng thời gian kéo + chờ snap + nghỉ giống người chơi thật (khớp sát live loop)
        drag_sec = rng.uniform(float(drag_range[0]), float(drag_range[1])) / 1000.0
        pause_sec = rng.uniform(float(pause_range[0]), float(pause_range[1]))
        if cleared >= 2:
            pause_sec += rng.uniform(float(combo_min), float(combo_max))
        sim.step_effects(drag_sec + anim_settle + pause_sec)

    return SimRunSummary(
        final_score=sim.score,
        target_score=target_score,
        effective_target=effective_target,
        moves_placed=sim.moves_placed,
        lines_cleared=sim.lines_cleared_total,
        max_combo=sim.max_combo,
        elapsed_sec=round(sim.elapsed_sec, 2),
        vision_reads=vision_reads,
        vision_mismatches=vision_mismatches,
        target_reached=target_reached,
        game_over=game_over,
    )


def launch_simulator_window(
    parent: object = None,
    target_score: int = 8000,
    pace_profile: str = "human_fast",
    log_cb: Optional[Callable[[str], None]] = None,
) -> None:
    """
    Mở cửa sổ Mô Phỏng trực quan (CustomTkinter + PIL) để người dùng xem tận mắt
    Bot Xếp Gạch tự đọc OpenCV, tự kéo Bezier mượt giống người và dừng chuẩn quanh 8,000 điểm.
    """
    import customtkinter as ctk
    from PIL import Image, ImageTk

    is_standalone = parent is None
    win = ctk.CTk() if is_standalone else ctk.CTkToplevel(parent)
    win.title("Mô Phỏng Event Xếp Gạch 8×8 · Test Offline")
    win.configure(fg_color="#0b0f17")
    win.resizable(False, False)
    if not is_standalone and parent is not None:
        win.transient(parent)

    sim_w, sim_h = 360, 640
    win.geometry(f"{sim_w + 32}x{sim_h + 122}")

    header = ctk.CTkFrame(win, fg_color="#131924", corner_radius=8, border_width=1, border_color="#1e293b")
    header.pack(fill="x", padx=14, pady=(10, 6))

    lbl_stats = ctk.CTkLabel(
        header,
        text="Đang khởi tạo mô phỏng...",
        font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
        text_color="#f1f5f9",
        anchor="w",
    )
    lbl_stats.pack(fill="x", padx=10, pady=(6, 2))

    lbl_sub = ctk.CTkLabel(
        header,
        text="OpenCV Vision thật -> AI 2-ply -> Kéo Bezier giống người",
        font=ctk.CTkFont(family="Consolas", size=10),
        text_color="#94a3b8",
        anchor="w",
    )
    lbl_sub.pack(fill="x", padx=10, pady=(0, 6))

    canvas_lbl = ctk.CTkLabel(win, text="", width=sim_w, height=sim_h)
    canvas_lbl.pack(padx=14, pady=(0, 6))

    btn_row = ctk.CTkFrame(win, fg_color="transparent")
    btn_row.pack(fill="x", padx=14, pady=(0, 10))

    stop_flag = threading.Event()
    state_box: Dict[str, object] = {
        "sim": BlockPuzzleSimEngine(seed=random.randint(1, 999999)),
        "effective_target": compute_effective_target_score(target_score),
        "photo": None,
        "running": True,
        "cached_geom": None,
        "plan": None,
        "phase": "think",  # "think" | "drag" | "done"
        "phase_end": time.time() + 0.15,
        "drag_start_t": 0.0,
        "drag_dur": 0.18,
        "drag_pts": ((0, 0), (0, 0)),
        "drag_arc": 10,
        "last_tick": time.time(),
    }

    profiles = getattr(config, "BLOCK_PACE_PROFILES", {})
    pace_cfg = profiles.get(pace_profile, profiles.get("human_fast", {}))
    drag_range = pace_cfg.get("drag_ms", (95, 145))
    pause_range = pace_cfg.get("pause_sec", (0.06, 0.13))
    combo_min, combo_max = getattr(config, "BLOCK_COMBO_EXTRA_PAUSE_RANGE", (0.03, 0.07))
    arc_max = int(pace_cfg.get("bezier_arc_px", 9))

    def _restart_sim() -> None:
        sim_obj: BlockPuzzleSimEngine = state_box["sim"]  # type: ignore
        sim_obj.reset(seed=random.randint(1, 999999))
        eff_t = compute_effective_target_score(target_score)
        state_box["effective_target"] = eff_t
        state_box["cached_geom"] = None
        state_box["plan"] = None
        state_box["phase"] = "think"
        state_box["phase_end"] = time.time() + 0.15
        state_box["running"] = True
        state_box["last_tick"] = time.time()
        if log_cb is not None:
            log_cb(f"[Mô Phỏng] Bắt đầu ván mới · Mục tiêu ~{eff_t:,}đ · Nhịp: {pace_profile}")

    ctk.CTkButton(
        btn_row,
        text="Chơi lại ván mới",
        height=30,
        font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
        fg_color="#0284c7",
        hover_color="#0369a1",
        corner_radius=7,
        command=_restart_sim,
    ).pack(side="left", fill="x", expand=True, padx=(0, 6))

    def _on_close() -> None:
        stop_flag.set()
        try:
            win.destroy()
        except Exception:
            pass

    ctk.CTkButton(
        btn_row,
        text="Đóng",
        width=84,
        height=30,
        font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
        fg_color="#1b2434",
        hover_color="#263348",
        border_width=1,
        border_color="#2d3b52",
        corner_radius=7,
        command=_on_close,
    ).pack(side="right")

    win.protocol("WM_DELETE_WINDOW", _on_close)

    def _bezier_point(
        p0: Tuple[int, int],
        p1: Tuple[int, int],
        arc: float,
        t: float,
    ) -> Tuple[int, int]:
        u = 1.0 - (1.0 - t) * (1.0 - t)
        inv = 1.0 - u
        dx = float(p1[0] - p0[0])
        dy = float(p1[1] - p0[1])
        dist = max(1.0, (dx * dx + dy * dy) ** 0.5)
        cx = 0.5 * (p0[0] + p1[0]) + (-dy / dist) * arc
        cy = 0.5 * (p0[1] + p1[1]) + (dx / dist) * arc
        rx = inv * inv * p0[0] + 2.0 * inv * u * cx + u * u * p1[0]
        ry = inv * inv * p0[1] + 2.0 * inv * u * cy + u * u * p1[1]
        return int(round(rx)), int(round(ry))

    def _tick() -> None:
        if stop_flag.is_set() or not win.winfo_exists():
            return
        now = time.time()
        dt = min(0.08, max(0.005, now - float(state_box["last_tick"])))
        state_box["last_tick"] = now

        sim_obj: BlockPuzzleSimEngine = state_box["sim"]  # type: ignore
        eff_target = int(state_box["effective_target"])
        phase = str(state_box["phase"])

        if state_box["running"]:
            sim_obj.step_effects(dt)
            if sim_obj.elapsed_sec >= sim_obj.round_duration_sec:
                state_box["running"] = False
                state_box["phase"] = "done"
                sim_obj.active_drag_overlay = None
                lbl_sub.configure(
                    text=f"Hết {int(round(sim_obj.round_duration_sec))}s! Tổng điểm: {sim_obj.score:,}đ · {sim_obj.moves_placed} nước"
                )
                if log_cb is not None:
                    log_cb(f"[Mô Phỏng] Hết giờ · Điểm: {sim_obj.score:,}đ ({sim_obj.moves_placed} nước)")
            elif phase == "think" and now >= float(state_box["phase_end"]):
                # Chạy ĐÚNG pipeline OpenCV thật trên ảnh render sạch (không overlay)
                clean_frame = sim_obj.render_frame(draw_debug_overlay=False)
                obs = observe_block_frame(clean_frame, cached_geom=state_box["cached_geom"])  # type: ignore
                if obs.active and obs.geometry is not None:
                    state_box["cached_geom"] = obs.geometry
                    cur_score = obs.score if obs.score is not None else sim_obj.score
                    if eff_target > 0 and cur_score >= eff_target:
                        state_box["running"] = False
                        state_box["phase"] = "done"
                        sim_obj.active_drag_overlay = None
                        lbl_sub.configure(
                            text=f"Đạt mốc {cur_score:,}đ (aim ~{eff_target:,}đ) sau {sim_obj.elapsed_sec:.1f}s -> Dừng đẹp!"
                        )
                        if log_cb is not None:
                            log_cb(
                                f"[Mô Phỏng] Đạt {cur_score:,}đ (mục tiêu ~{eff_target:,}đ) sau "
                                f"{sim_obj.elapsed_sec:.1f}s ({sim_obj.moves_placed} nước) -> Tự dừng!"
                            )
                    else:
                        mv = choose_best_move(obs.board, obs.tray, combo_streak=sim_obj.combo_streak)
                        if mv is None:
                            state_box["running"] = False
                            state_box["phase"] = "done"
                            sim_obj.active_drag_overlay = None
                            lbl_sub.configure(text=f"Hết nước đi · Điểm: {sim_obj.score:,}đ")
                        else:
                            s_pt, e_pt = compute_drag_endpoints(
                                obs.geometry,
                                mv,
                                lift_offset_cells=sim_obj.lift_offset_cells,
                                vp_size=(sim_obj.width, sim_obj.height),
                            )
                            dur_s = random.uniform(float(drag_range[0]), float(drag_range[1])) / 1000.0
                            arc = random.choice([-1, 1]) * random.randint(max(2, arc_max // 2), max(3, arc_max))
                            state_box["plan"] = mv
                            state_box["drag_pts"] = (s_pt, e_pt)
                            state_box["drag_arc"] = arc
                            state_box["drag_start_t"] = now
                            state_box["drag_dur"] = dur_s
                            state_box["phase"] = "drag"
                            lbl_sub.configure(
                                text=f"OCR={cur_score:,} · Slot {mv.slot_index + 1} -> ({mv.target_row},{mv.target_col}) "
                                f"{f'· Xóa {mv.lines_cleared} dòng' if mv.lines_cleared else ''}"
                            )
            elif phase == "drag":
                mv: Optional[BlockMove] = state_box["plan"]  # type: ignore
                p0, p1 = state_box["drag_pts"]  # type: ignore
                arc = float(state_box["drag_arc"])
                dur_s = max(0.03, float(state_box["drag_dur"]))
                frac = min(1.0, (now - float(state_box["drag_start_t"])) / dur_s)

                trail = [_bezier_point(p0, p1, arc, frac * k / 10.0) for k in range(11)]
                ghost = None
                if mv is not None:
                    sim_p = sim_obj.tray[mv.slot_index]
                    if sim_p is not None:
                        ghost = (mv.target_row, mv.target_col, sim_p)
                sim_obj.active_drag_overlay = (trail, trail[-1], ghost)

                if frac >= 1.0:
                    sim_obj.active_drag_overlay = None
                    _, cleared, _ = sim_obj.try_drop_by_pixels(p0, p1)
                    pause_s = random.uniform(float(pause_range[0]), float(pause_range[1]))
                    if cleared >= 2:
                        pause_s += random.uniform(float(combo_min), float(combo_max))
                    state_box["phase"] = "think"
                    state_box["phase_end"] = now + pause_s

        rem = max(0.0, sim_obj.round_duration_sec - sim_obj.elapsed_sec)
        t_str = f"~{eff_target:,}" if eff_target > 0 else "∞"
        lbl_stats.configure(
            text=f"Điểm: {sim_obj.score:,} / {t_str}  ·  Nước: {sim_obj.moves_placed}  ·  "
            f"Combo: x{sim_obj.combo_streak}  ·  Còn: {rem:.1f}s"
        )

        frame_bgr = sim_obj.render_frame(draw_debug_overlay=True)
        frame_rgb = cv2.cvtColor(cv2.resize(frame_bgr, (sim_w, sim_h), interpolation=cv2.INTER_LINEAR), cv2.COLOR_BGR2RGB)
        pil_img = Image.fromarray(frame_rgb)
        tk_img = ImageTk.PhotoImage(image=pil_img)
        state_box["photo"] = tk_img
        canvas_lbl.configure(image=tk_img)

        win.after(16, _tick)

    win.after(20, _tick)
    if is_standalone:
        win.mainloop()


if __name__ == "__main__":
    launch_simulator_window(parent=None, target_score=8000, pace_profile="human_fast")
