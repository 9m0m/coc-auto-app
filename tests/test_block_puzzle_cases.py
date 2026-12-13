"""
Bộ kiểm thử chuyên sâu cho Auto Xếp Gạch 8×8 (modules/block_puzzle.py & block_puzzle_sim.py):
- Nhận diện mọi hình polyomino từ khay 3 mảnh (1-by-1 refill)
- Bộ lọc chống nhiễu OCR điểm số khi hạt nổ che chữ
- Ưu tiên xóa nhiều dòng + 2-ply lookahead của AI Solver
- Ánh xạ tọa độ kéo-thả có bù nâng ngón tay (lift_offset_cells)
- Độ ổn định đa hạt giống (multi-seed) cho mục tiêu 5,000đ và 8,000đ giống người chơi thật
"""

import os
import sys
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from modules import block_puzzle
from modules.block_puzzle_sim import run_headless_simulation


class TestBlockPuzzleCases(unittest.TestCase):

    def test_solver_prefers_multi_line_clear_over_non_clear(self):
        """AI phải chọn nước hoàn thành xóa đồng thời 1 hàng + 1 cột thay vì đặt bừa."""
        board = [[0] * 8 for _ in range(8)]
        # Lấp gần kín hàng 3 (thiếu cột 4) và cột 4 (thiếu hàng 3)
        for c in range(8):
            if c != 4:
                board[3][c] = 1
        for r in range(8):
            if r != 3:
                board[r][4] = 1

        piece_1x1 = block_puzzle.TrayPiece(
            slot_index=0,
            cells=((0, 0),),
            rows=1,
            cols=1,
            center_x=100,
            center_y=700,
        )
        mv = block_puzzle.choose_best_move(board, [piece_1x1, None, None], combo_streak=1)
        self.assertIsNotNone(mv)
        self.assertEqual((mv.target_row, mv.target_col), (3, 4))
        self.assertEqual(mv.lines_cleared, 2)

    def test_score_monotonic_glitch_filter(self):
        """Bộ lọc OCR điểm phải bỏ qua giá trị tụt do hạt nổ che chữ và nhảy vọt 1 frame bất thường."""
        st = block_puzzle.BlockRunState()
        self.assertEqual(block_puzzle._update_confirmed_score(st, 1200), 1200)
        # Hạt nổ che mất chữ số đầu -> đọc nhầm 200 -> phải giữ nguyên 1200
        self.assertEqual(block_puzzle._update_confirmed_score(st, 200), 1200)
        # Tăng hợp lệ trong 1 nước ăn combo -> cập nhật 1850
        self.assertEqual(block_puzzle._update_confirmed_score(st, 1850), 1850)
        # Nhảy ảo 1 frame lên 99999 -> chưa tin ngay ở lần đọc đầu
        self.assertEqual(block_puzzle._update_confirmed_score(st, 99999), 1850)
        # Nếu 2 frame liên tiếp nhất quán ~99999 -> chấp nhận (ví dụ bật auto giữa ván cao điểm)
        self.assertEqual(block_puzzle._update_confirmed_score(st, 99999), 99999)

    def test_lift_offset_drag_roundtrip(self):
        """Kéo-thả với lift_offset_cells = 1.25 ô phải khớp ngược lại đúng ô đích trên Simulator."""
        summary = run_headless_simulation(
            target_score=5000,
            pace_profile="human_fast",
            seed=2026,
            lift_offset_cells=1.25,
        )
        self.assertTrue(summary.target_reached)
        self.assertEqual(summary.vision_mismatches, 0)
        self.assertGreaterEqual(summary.final_score, 4800)

    def test_human_like_multi_seed_5k_and_8k(self):
        """Kiểm thử nhiều hạt giống trong ván 30s: human_fast chạm 8k và human_relaxed chạm 5k đều trong 30s."""
        for seed in (11, 22, 33, 44, 55):
            s8 = run_headless_simulation(target_score=8000, pace_profile="human_fast", seed=seed)
            self.assertTrue(s8.target_reached, f"Seed {seed} không đạt 8k trong 30s: {s8}")
            self.assertEqual(s8.vision_mismatches, 0)
            self.assertLessEqual(s8.elapsed_sec, 30.0)

        for seed in (66, 77, 88):
            s5 = run_headless_simulation(target_score=5000, pace_profile="human_relaxed", seed=seed)
            self.assertTrue(s5.target_reached, f"Seed {seed} không đạt 5k trong 30s: {s5}")
            self.assertEqual(s5.vision_mismatches, 0)
            self.assertLessEqual(s5.elapsed_sec, 30.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
