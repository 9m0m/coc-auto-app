"""
Unit Test Suite cho Auto Zobo Shooter (modules/zobo.py).
Kiểm tra 100% logic FSM an toàn, chống đốt xu, thoát siêu tốc khi Shaman bị KS,
không bao giờ bắn ở Dry-Run, không bấm Lock On ở 1×, và vòng lặp Auto Đầy Đủ (1× ↔ 200×).
"""

import os
import sys
import unittest
import numpy as np

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

import assets
import config
from modules import zobo


class TestZoboShooterFSM(unittest.TestCase):

    def test_dry_run_never_fires_even_when_shaman_confirmed(self):
        """Dry-Run 200×: thấy Shaman xác nhận 2 frame -> EXIT_ARENA ngay (0 xu), tuyệt đối không bắn."""
        state = zobo.ZoboRunState(submode="dry_run", max_fire_sec=7.0)
        obs = zobo.ZoboFrameObservation(
            screen="arena",
            arena_tier="200x",
            lockon_available=True,
            enrage_available=True,
            shaman=zobo.ShamanMatch(found=True, cx=120, cy=400, score=0.72, scale=0.78, source="bubble"),
        )
        act1, _ = zobo.decide_zobo_action(obs, state, now=100.0)
        self.assertEqual(act1, "WAIT")
        act2, reason2 = zobo.decide_zobo_action(obs, state, now=100.1)
        self.assertEqual(act2, "EXIT_ARENA")
        self.assertIn("DRY-RUN", reason2)
        self.assertEqual(state.shaman_fights_count, 0)

    def test_hunt_200x_no_shaman_exits_after_scan_timeout(self):
        """Săn 200×: không thấy Shaman sau scan timeout -> thoát ngay (0 xu)."""
        state = zobo.ZoboRunState(submode="hunt_200x", max_fire_sec=7.0)
        obs_empty = zobo.ZoboFrameObservation(
            screen="arena",
            arena_tier="200x",
            lockon_available=True,
            enrage_available=True,
            shaman=zobo.ShamanMatch(found=False),
        )
        act1, _ = zobo.decide_zobo_action(obs_empty, state, now=10.0)
        self.assertEqual(act1, "WAIT")
        act_mid, _ = zobo.decide_zobo_action(obs_empty, state, now=12.5)
        self.assertEqual(act_mid, "WAIT")
        act2, _ = zobo.decide_zobo_action(obs_empty, state, now=13.6)
        self.assertEqual(act2, "EXIT_ARENA")

    def test_hunt_200x_shaman_ks_at_2s_exits_immediately(self):
        """Case KS ở giây thứ 2: mất dấu 2 frame liên tiếp -> EXIT_ARENA ngay, không chờ hết 7s."""
        state = zobo.ZoboRunState(submode="hunt_200x", max_fire_sec=7.0)
        obs_shaman = zobo.ZoboFrameObservation(
            screen="arena",
            arena_tier="200x",
            lockon_available=True,
            enrage_available=True,
            shaman=zobo.ShamanMatch(found=True, cx=150, cy=420, score=0.70, scale=0.78, source="bubble"),
        )
        # Xác nhận 2 frame -> Bật buff & Bắn
        zobo.decide_zobo_action(obs_shaman, state, now=50.0)
        act_fire, _ = zobo.decide_zobo_action(obs_shaman, state, now=50.1)
        self.assertEqual(act_fire, "ACTIVATE_AND_FIRE_SHAMAN")
        self.assertEqual(state.phase, "FIGHTING")

        # Giây thứ 2.0 Shaman bị KS biến mất
        obs_gone = zobo.ZoboFrameObservation(
            screen="arena",
            arena_tier="200x",
            lockon_available=True,
            enrage_available=True,
            shaman=zobo.ShamanMatch(found=False),
        )
        # Giây thứ 0.3s (trong 1.0s grace period đầu) -> không thoát nhầm do chớp đạn / tắt bong bóng
        act_grace, _ = zobo.decide_zobo_action(obs_gone, state, now=50.4)
        self.assertEqual(act_grace, "KEEP_FIRING_SHAMAN")

        # Giây thứ 2.0 Shaman bị KS biến mất -> mất dấu 0.35s chưa thoát, mất dấu >= 0.95s thoát ngay!
        act_m1, _ = zobo.decide_zobo_action(obs_gone, state, now=52.0)
        self.assertEqual(act_m1, "KEEP_FIRING_SHAMAN")
        act_m2, _ = zobo.decide_zobo_action(obs_gone, state, now=52.35)
        self.assertEqual(act_m2, "KEEP_FIRING_SHAMAN")
        act_m3, reason_m3 = zobo.decide_zobo_action(obs_gone, state, now=53.00)
        self.assertEqual(act_m3, "EXIT_ARENA")
        self.assertIn("KS", reason_m3)

    def test_hunt_200x_hard_cap_7s_exits_even_if_shaman_alive(self):
        """Chạm trần 7.0s (còn 8s Lock On) mà Shaman vẫn sống -> EXIT_ARENA ngay chống lỗ xu."""
        state = zobo.ZoboRunState(submode="hunt_200x", max_fire_sec=7.0)
        obs_shaman = zobo.ZoboFrameObservation(
            screen="arena",
            arena_tier="200x",
            lockon_available=True,
            enrage_available=True,
            shaman=zobo.ShamanMatch(found=True, cx=150, cy=420, score=0.70, scale=0.78, source="sprite"),
        )
        zobo.decide_zobo_action(obs_shaman, state, now=200.0)
        zobo.decide_zobo_action(obs_shaman, state, now=200.1)
        self.assertEqual(state.phase, "FIGHTING")

        act_mid, _ = zobo.decide_zobo_action(obs_shaman, state, now=206.5)
        self.assertEqual(act_mid, "KEEP_FIRING_SHAMAN")

        act_cap, _ = zobo.decide_zobo_action(obs_shaman, state, now=207.15)
        self.assertEqual(act_cap, "EXIT_ARENA")

    def test_farm_1x_never_activates_shaman_hunt_and_exits_wrong_room(self):
        """Farm 1×: đúng phòng 1× thì FARM_1X_TICK; nếu lỡ vào nhầm 200× thì EXIT_ARENA ngay."""
        state = zobo.ZoboRunState(submode="farm_1x")
        obs_wrong = zobo.ZoboFrameObservation(screen="arena", arena_tier="200x", lockon_available=True)
        act_wrong, _ = zobo.decide_zobo_action(obs_wrong, state, now=1.0)
        self.assertEqual(act_wrong, "EXIT_ARENA")

        obs_1x = zobo.ZoboFrameObservation(screen="arena", arena_tier="1x", enrage_available=True)
        act_1x, _ = zobo.decide_zobo_action(obs_1x, state, now=2.0)
        self.assertEqual(act_1x, "FARM_1X_TICK")

    def test_auto_full_switches_to_1x_when_out_of_lockon_and_back_to_200x(self):
        """Auto Đầy Đủ: hết Lock On ở 200× -> thoát về 1× farm đủ giờ -> chuyển lại sang 200×."""
        state = zobo.ZoboRunState(submode="auto_full", farm_duration_sec=60.0, auto_goal="hunt_200x")
        obs_no_buff = zobo.ZoboFrameObservation(
            screen="arena", arena_tier="200x", lockon_available=False, enrage_available=False
        )
        act1, _ = zobo.decide_zobo_action(obs_no_buff, state, now=10.0)
        self.assertEqual(act1, "EXIT_ARENA")
        self.assertEqual(state.auto_goal, "farm_1x")

        # Ra Lobby đang ở 200× -> tự chuyển về 1×
        obs_lobby_200 = zobo.ZoboFrameObservation(screen="lobby", arena_tier="200x")
        act2, _ = zobo.decide_zobo_action(obs_lobby_200, state, now=11.0)
        self.assertEqual(act2, "LOBBY_SWITCH_TO_1X")

        # Vào 1× farm đủ 60s -> thoát để chuyển lại 200×
        obs_1x = zobo.ZoboFrameObservation(screen="arena", arena_tier="1x", enrage_available=True)
        self.assertEqual(zobo.decide_zobo_action(obs_1x, state, now=20.0)[0], "FARM_1X_TICK")
        act_done, _ = zobo.decide_zobo_action(obs_1x, state, now=81.0)
        self.assertEqual(act_done, "EXIT_ARENA")
        self.assertEqual(state.auto_goal, "hunt_200x")

    def test_unknown_screen_triggers_safe_pause(self):
        """Màn hình lạ quá 3s -> SAFE_PAUSE, tuyệt đối không tap mù."""
        state = zobo.ZoboRunState(submode="hunt_200x")
        obs_unk = zobo.ZoboFrameObservation(screen="unknown")
        self.assertEqual(zobo.decide_zobo_action(obs_unk, state, now=10.0)[0], "WAIT")
        self.assertEqual(zobo.decide_zobo_action(obs_unk, state, now=13.5)[0], "SAFE_PAUSE")

    def test_vision_pipeline_safety_on_synthetic_frame(self):
        """Kiểm tra analyze_zobo_frame và track_shaman_local_roi không crash trên ảnh giả lập."""
        tpls = assets.get_zobo_templates()
        self.assertIn("lockon", tpls)
        self.assertIn("enrage", tpls)
        self.assertIn("shaman", tpls)
        self.assertIn("shaman_mask", tpls)

        dummy = np.random.randint(40, 180, (720, 400, 3), dtype=np.uint8)
        obs = zobo.analyze_zobo_frame(dummy, tpls, scan_shaman=True)
        self.assertIn(obs.screen, ("lobby", "arena", "unknown"))

        local = zobo.track_shaman_local_roi(dummy[200:350, 100:250], 100, 200, tpls, 0.78)
        self.assertIsInstance(local, zobo.ShamanMatch)

    def test_detect_densest_zobo_target_empty_vs_cluster(self):
        """Sân trống trả về None; có cụm quái đậm màu trả về đúng tọa độ cụm quái."""
        # Sân trống màu xám nhạt (BGR ~ 195, 190, 200 -> S thấp, V cao)
        empty = np.full((720, 400, 3), (195, 190, 200), dtype=np.uint8)
        self.assertIsNone(zobo.detect_densest_zobo_target(empty))

        # Chèn 1 cụm quái màu xanh lá đậm ở góc dưới-trái lòng sân (x~120..180, y~400..460)
        with_cluster = empty.copy()
        with_cluster[400:460, 120:180] = (30, 180, 40)
        res = zobo.detect_densest_zobo_target(with_cluster)
        self.assertIsNotNone(res)
        rx, ry, dens = res
        self.assertGreater(dens, 0.5)
        self.assertTrue(0.24 <= rx <= 0.50)
        self.assertTrue(0.50 <= ry <= 0.68)

    def test_clamp_away_from_pedestals_and_dismiss_profile_popup(self):
        """Đảm bảo mọi tọa độ bấm đều né 4 bệ người chơi và tự đóng Popup Profile nếu mở."""
        # Bệ trái (0.12, 0.52) -> phải bị đẩy ra phải (> 0.245)
        rx_l, _ = zobo.clamp_away_from_pedestals(0.12, 0.52)
        self.assertGreater(rx_l, 0.245)
        # Bệ phải (0.80, 0.52) -> phải bị đẩy sang trái (< 0.675)
        rx_r, _ = zobo.clamp_away_from_pedestals(0.80, 0.52)
        self.assertLess(rx_r, 0.675)
        # Bệ trên (0.48, 0.25) -> phải bị đẩy xuống dưới (> 0.345)
        _, ry_t = zobo.clamp_away_from_pedestals(0.48, 0.25)
        self.assertGreater(ry_t, 0.345)
        # Nút Cuồng Nộ góc phải dưới (0.905, 0.725) -> phải bị đẩy sang trái (< 0.770) để không bấm nhầm khi khóa Shaman
        rx_buf, _ = zobo.clamp_away_from_pedestals(0.905, 0.725)
        self.assertLess(rx_buf, 0.770)

        # Popup Profile đang mở -> trả về DISMISS_PROFILE_POPUP ngay
        state = zobo.ZoboRunState(submode="farm_1x")
        obs_pop = zobo.ZoboFrameObservation(screen="arena", arena_tier="1x", profile_popup_open=True)
        act, _ = zobo.decide_zobo_action(obs_pop, state, now=10.0)
        self.assertEqual(act, "DISMISS_PROFILE_POPUP")

    def test_estimate_zobo_coins_spent_matches_live_measurement(self):
        """Kiểm tra ước tính xu 200× khớp số đo thực tế (~4,800 xu trong 7s chỉ Lock On)."""
        est_7s = zobo.estimate_zobo_coins_spent(7.0, use_enrage=False)
        self.assertAlmostEqual(est_7s, 4800, delta=50)
        est_14_5s = zobo.estimate_zobo_coins_spent(14.5, use_enrage=False)
        self.assertAlmostEqual(est_14_5s, 10000, delta=150)

    def test_track_shaman_local_roi_survives_red_hitflash(self):
        """Shaman đang nháy đỏ chói khi dính đạn vẫn bám dấu được, còn sàn trống trả về False."""
        import cv2

        tpls = assets.get_zobo_templates()
        mask_tpl = tpls["shaman_mask"]
        lum = cv2.cvtColor(mask_tpl, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
        flashed = np.zeros_like(mask_tpl)
        flashed[:, :, 0] = np.clip(lum * 15.0, 0, 255).astype(np.uint8)
        flashed[:, :, 1] = np.clip(lum * 12.0, 0, 255).astype(np.uint8)
        flashed[:, :, 2] = np.clip(lum * 255.0, 0, 255).astype(np.uint8)

        sw = max(5, int(mask_tpl.shape[1] * 0.58))
        sh = max(5, int(mask_tpl.shape[0] * 0.58))
        canvas = np.full((200, 200, 3), (195, 190, 200), dtype=np.uint8)
        canvas[70 : 70 + sh, 70 : 70 + sw] = cv2.resize(flashed, (sw, sh), interpolation=cv2.INTER_AREA)

        hit_res = zobo.track_shaman_local_roi(canvas, 100, 200, tpls, 0.58)
        self.assertTrue(hit_res.found)

        empty_canvas = np.full((200, 200, 3), (195, 190, 200), dtype=np.uint8)
        empty_res = zobo.track_shaman_local_roi(empty_canvas, 100, 200, tpls, 0.58)
        self.assertFalse(empty_res.found)

    def test_lobby_directional_navigation_for_200x_500x_1000x(self):
        """Kiểm tra chuyển phòng thông minh trái/phải cho acc mở 10 phòng (1×..1000×) và chặn khi chưa mở khóa."""
        # Đang đứng ở 1000× (idx=9/10) mà muốn săn 200× (idx=7) -> phải bấm lùi trái (<), không kẹt bấm phải!
        st_200 = zobo.ZoboRunState(submode="hunt_200x")
        obs_1000 = zobo.ZoboFrameObservation(screen="lobby", arena_tier="1000x", lobby_dot_index=9, lobby_dot_count=10)
        act_left, _ = zobo.decide_zobo_action(obs_1000, st_200, now=1.0)
        self.assertEqual(act_left, "LOBBY_SWITCH_LEFT")

        # Đang đứng ở 200× (idx=7/10) mà muốn săn 500× (idx=8) -> bấm tiến phải (>)
        st_500 = zobo.ZoboRunState(submode="hunt_500x")
        obs_200_10 = zobo.ZoboFrameObservation(screen="lobby", arena_tier="200x", lobby_dot_index=7, lobby_dot_count=10)
        act_right, _ = zobo.decide_zobo_action(obs_200_10, st_500, now=2.0)
        self.assertEqual(act_right, "LOBBY_SWITCH_RIGHT")

        # Đứng đúng 500× / 1000× -> LOBBY_START
        obs_500 = zobo.ZoboFrameObservation(screen="lobby", arena_tier="500x", lobby_dot_index=8, lobby_dot_count=10)
        self.assertEqual(zobo.decide_zobo_action(obs_500, st_500, now=3.0)[0], "LOBBY_START")
        st_1000 = zobo.ZoboRunState(submode="hunt_1000x")
        self.assertEqual(zobo.decide_zobo_action(obs_1000, st_1000, now=4.0)[0], "LOBBY_START")

        # Acc chỉ mở 8 phòng (tới 200×) mà chọn 500× -> SAFE_PAUSE, không bấm mù
        obs_200_8 = zobo.ZoboFrameObservation(screen="lobby", arena_tier="200x", lobby_dot_index=7, lobby_dot_count=8)
        self.assertEqual(zobo.decide_zobo_action(obs_200_8, st_500, now=5.0)[0], "SAFE_PAUSE")

        # Ước tính xu theo hệ số 500× và 1000×
        self.assertAlmostEqual(zobo.estimate_zobo_coins_spent(8.0, use_enrage=False, multiplier=500), 13720, delta=50)
        self.assertAlmostEqual(zobo.estimate_zobo_coins_spent(8.0, use_enrage=False, multiplier=1000), 27440, delta=100)


if __name__ == "__main__":
    unittest.main(verbosity=2)
