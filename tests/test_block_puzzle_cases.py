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

import config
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

    def test_run_block_puzzle_loop_mss_and_adb_wiring(self):
        """Kiểm tra run_block_puzzle_loop gọi đúng chữ ký create_capture_session, safe_grab(dict) và drag."""
        import threading
        from unittest import mock
        from modules.block_puzzle_sim import BlockPuzzleSimEngine

        sim = BlockPuzzleSimEngine(seed=99, lift_offset_cells=0.50)
        vp = (1413, 210, sim.width, sim.height)  # left > width (nửa phải màn hình / màn hình 2)
        stop_ev = threading.Event()
        logs = []
        grab_regions = []
        drag_calls = []

        class _FakeSct:
            closed = False

            def grab(self, region):
                self.assert_dict_region = isinstance(region, dict)
                grab_regions.append(region)
                return sim.render_frame(draw_debug_overlay=False)

            def close(self):
                self.closed = True

        fake_sct = _FakeSct()

        def _fake_swipe(hwnd, x1, y1, x2, y2, **kwargs):
            drag_calls.append((hwnd, x1, y1, x2, y2))
            sim.try_drop_by_pixels((x1 - vp[0], y1 - vp[1]), (x2 - vp[0], y2 - vp[1]))
            stop_ev.set()
            return True, 0

        with mock.patch.object(block_puzzle, "create_capture_session", return_value=fake_sct) as m_cap, \
             mock.patch.object(block_puzzle, "_resolve_exact_render_viewport", side_effect=lambda _h, v: v), \
             mock.patch.object(block_puzzle, "post_background_swipe", side_effect=_fake_swipe), \
             mock.patch.object(block_puzzle, "_sleep_check", return_value=False):
            st = block_puzzle.run_block_puzzle_loop(
                adb=None,
                get_viewport_func=lambda: vp,
                stop_event=stop_ev,
                log_cb=logs.append,
                capture_mode="mss",
                target_score=8000,
                pace_profile="human_fast",
                lift_offset_cells=0.50,
                get_hwnd_func=lambda: 999999,
            )

        m_cap.assert_called_once_with(None, capture_mode="mss")
        self.assertTrue(fake_sct.closed)
        self.assertGreaterEqual(len(grab_regions), 1)
        for reg in grab_regions:
            self.assertIsInstance(reg, dict, "safe_grab bắt buộc nhận dict {'left','top','width','height'}")
            self.assertEqual(reg, {"left": 1413, "top": 210, "width": sim.width, "height": sim.height})
        self.assertEqual(len(drag_calls), 1)
        self.assertEqual(st.moves_placed, 1)
        self.assertTrue(any("#1 · Slot" in m for m in logs))

    def test_win32_to_adb_hybrid_fallback_and_adb_mode(self):
        """Nếu Win32 Ngầm không nhấc được mảnh 3 lần đầu -> tự chuyển kéo ADB (giữ MSS & Lift 0.50)."""
        import threading
        from unittest import mock
        from modules.block_puzzle_sim import BlockPuzzleSimEngine

        sim = BlockPuzzleSimEngine(seed=105, lift_offset_cells=0.50)
        vp = (1414, 211, sim.width, sim.height)
        stop_ev = threading.Event()
        logs = []
        win32_calls = []
        adb_swipes = []

        class _FakeSct:
            def grab(self, region):
                return sim.render_frame(draw_debug_overlay=False)

            def close(self):
                pass

        class _FakeADB:
            active_serial = "127.0.0.1:5555"
            screen_size = (sim.width, sim.height)
            last_error = ""

            def swipe(self, x1, y1, x2, y2, duration_ms=120):
                adb_swipes.append((x1, y1, x2, y2))
                sim.try_drop_by_pixels((x1, y1), (x2, y2))
                stop_ev.set()
                return True

        def _noop_win32(*args, **kwargs):
            win32_calls.append(args)
            return True, 0  # Gửi Win32 OK nhưng game không phản hồi (mảnh không rơi vào bảng)

        with mock.patch.object(block_puzzle, "create_capture_session", return_value=_FakeSct()), \
             mock.patch.object(block_puzzle, "_resolve_exact_render_viewport", side_effect=lambda _h, v: v), \
             mock.patch.object(block_puzzle, "post_background_swipe", side_effect=_noop_win32), \
             mock.patch.object(block_puzzle, "_sleep_check", return_value=False):
            st = block_puzzle.run_block_puzzle_loop(
                adb=_FakeADB(),
                get_viewport_func=lambda: vp,
                stop_event=stop_ev,
                log_cb=logs.append,
                capture_mode="mss",
                target_score=8000,
                pace_profile="human_fast",
                lift_offset_cells=0.50,
                get_hwnd_func=lambda: 854252,
            )

        self.assertEqual(len(win32_calls), int(getattr(config, "BLOCK_WIN32_FALLBACK_MISS_THRESHOLD", 4)))
        self.assertEqual(len(adb_swipes), 1)
        self.assertEqual(st.moves_placed, 1)
        self.assertAlmostEqual(st.lift_offset_cells, 0.50, places=2)
        self.assertTrue(any("Tự chuyển sang kéo ADB" in m for m in logs))

    def test_choose_best_move_respects_excluded_moves(self):
        """excluded_moves phải bỏ qua nước vừa kéo trượt và chọn nước hợp lệ tốt thứ hai."""
        board = [[0] * 8 for _ in range(8)]
        p0 = block_puzzle.TrayPiece(0, ((0, 0), (0, 1), (1, 0), (1, 1)), 2, 2, 85, 629)
        p1 = block_puzzle.TrayPiece(1, ((0, 0), (1, 0), (1, 1)), 2, 2, 196, 629)
        first = block_puzzle.choose_best_move(board, [p0, p1, None], enable_lookahead=True)
        self.assertIsNotNone(first)
        second = block_puzzle.choose_best_move(
            board,
            [p0, p1, None],
            enable_lookahead=True,
            excluded_moves=[(first.slot_index, first.target_row, first.target_col)],
        )
        self.assertIsNotNone(second)
        self.assertNotEqual(
            (first.slot_index, first.target_row, first.target_col),
            (second.slot_index, second.target_row, second.target_col),
        )

    def test_stuck_move_detected_and_banned_despite_tray_shrink(self):
        """
        Tái hiện đúng lỗi thực tế: kéo 1 nước bị game trả về khay (bảng 8×8 không đổi dù mảnh đang thu nhỏ).
        Bot KHÔNG được đếm nhầm là đặt thành công, phải cấm tạm nước kẹt sau 2 lần và chuyển sang nước khác!
        """
        import threading
        from unittest import mock
        from modules.block_puzzle_sim import BlockPuzzleSimEngine

        sim = BlockPuzzleSimEngine(seed=109, lift_offset_cells=0.25)
        vp = (1414, 211, sim.width, sim.height)
        stop_ev = threading.Event()
        logs = []
        chosen_moves = []

        # Lấy trước nước đi #1 của AI để cố tình chặn riêng nước đó (giả lập nước bị kẹt)
        init_frame = sim.render_frame(draw_debug_overlay=False)
        init_obs = block_puzzle.observe_block_frame(init_frame)
        blocked_mv = block_puzzle.choose_best_move(init_obs.board, init_obs.tray, enable_lookahead=True)
        self.assertIsNotNone(blocked_mv)
        blocked_key = (blocked_mv.slot_index, blocked_mv.target_row, blocked_mv.target_col)

        class _FakeSct:
            def grab(self, region):
                return sim.render_frame(draw_debug_overlay=False)

            def close(self):
                pass

        real_choose = block_puzzle.choose_best_move

        def _spy_choose(*args, **kwargs):
            mv = real_choose(*args, **kwargs)
            if mv is not None:
                chosen_moves.append((mv.slot_index, mv.target_row, mv.target_col))
            return mv

        def _selective_swipe(hwnd, x1, y1, x2, y2, **kwargs):
            cur_key = chosen_moves[-1] if chosen_moves else None
            if cur_key == blocked_key:
                # Chặn hoàn toàn nước kẹt (bảng không đổi)
                return True, 0
            # Nước khác được đặt thành công -> dừng vòng lặp
            sim.try_drop_by_pixels((x1 - vp[0], y1 - vp[1]), (x2 - vp[0], y2 - vp[1]))
            stop_ev.set()
            return True, 0

        with mock.patch.object(block_puzzle, "create_capture_session", return_value=_FakeSct()), \
             mock.patch.object(block_puzzle, "_resolve_exact_render_viewport", side_effect=lambda _h, v: v), \
             mock.patch.object(block_puzzle, "choose_best_move", side_effect=_spy_choose), \
             mock.patch.object(block_puzzle, "post_background_swipe", side_effect=_selective_swipe), \
             mock.patch.object(block_puzzle, "_sleep_check", return_value=False):
            st = block_puzzle.run_block_puzzle_loop(
                adb=None,
                get_viewport_func=lambda: vp,
                stop_event=stop_ev,
                log_cb=logs.append,
                capture_mode="mss",
                target_score=8000,
                pace_profile="human_fast",
                lift_offset_cells=0.25,
                get_hwnd_func=lambda: 999999,
            )

        # Phải thử blocked_key đúng 2 lần rồi chuyển ngay sang nước khác và đặt thành công (moves_placed == 1)
        self.assertEqual(chosen_moves.count(blocked_key), 2)
        self.assertGreaterEqual(len(chosen_moves), 3)
        self.assertNotEqual(chosen_moves[-1], blocked_key)
        self.assertEqual(st.moves_placed, 1)
        self.assertTrue(any("Chuyển sang mảnh/vị trí khác" in m for m in logs))


if __name__ == "__main__":
    unittest.main(verbosity=2)
