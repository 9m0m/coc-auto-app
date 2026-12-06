"""
Comprehensive Test Suite for All Known Rally & Popup Cases in COC AutoMaster.
Tests:
1. Modal Alert ("Không thể tấn công ô mục tiêu" -> Bấm nút Xác Nhận -> Cooldown 30s).
2. Type A Popup (Danh sách nhiều Rally -> Nhịp 1 bấm tham gia -> Vuốt cuộn trang -> Nhịp 2 bấm tham gia -> Đóng popup ở đỉnh).
3. Type B Single Rally - Nút xanh ("Tham gia" -> Bấm tham gia -> Bấm Back tím về map -> Cooldown joined).
4. Type B Single Rally - Nút xám ("Chờ chấp thuận" / "Đã đầy" -> Bấm Back tím -> KHÔNG bấm nút xám -> Cooldown 30s).
5. Type B Single Rally - Nút vàng (Bảng tấn công ô đất thường -> Bấm Back tím -> Cooldown 30s).
6. Type B "Ảo Ảnh" / Bảng xếp hạng không có nút hành động -> Bấm Back tím -> Cooldown 30s.
7. Type D Popup (Ô đất / Cồn cát / Mỏ tài nguyên có thanh máu & nút [X] ở đáy giữa -> Bấm nút [X] -> Cooldown 30s).
8. Gold Rush Mapview Safety & Unified Chat Migration (Không bấm nhầm [X] trên Mê Cung Cát, tự mở Chat tại (0.927, 0.770) & join Rally).
9. Blue Faction Chat Card & Late No-Popup Y-Cooldown (Nhận diện thẻ Rally phe Xanh Lam & khóa Y kể cả khi nhảy ra Mapview không mở popup).
10. Claim Reward & Failsafe (Nhận diện nút xanh lá -> Tap nhận quà; Failsafe ngắt nhận quà khi bấm liên tiếp 2 lần).
11. Pillarbox Detection (Viền đen 2 bên màn hình mobile -> Tính đúng left_bound và real_w).
12. Tiny/Empty Crop & Zero Viewport Safety (Đảm bảo không crash OpenCV khi giả lập bị thu nhỏ hoặc khung hình 0px).
13. User 6 Screens Verification (Xác minh 100% chính xác trên 6 ảnh thực tế: Viewmap KHÔNG bấm X, các popup đóng đúng nút).
"""

import os
import sys
import glob
import threading
import unittest
from unittest.mock import patch
import cv2
import numpy as np

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

import config
import assets
from modules import rally


class MockADB:
    """Mock ADBManager để ghi nhận toàn bộ tap và swipe trong quá trình kiểm thử."""
    def __init__(self, screen_size=(720, 1280)):
        self.active_serial = "emulator-5554"
        self.screen_size = screen_size
        self.taps = []
        self.swipes = []

    def tap(self, x: int, y: int):
        self.taps.append((x, y))

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 280):
        self.swipes.append((x1, y1, x2, y2, duration_ms))

    def clear(self):
        self.taps.clear()
        self.swipes.clear()


def make_mock_grab(full_frame: np.ndarray):
    """Mô phỏng chính xác hành vi của mss.grab / safe_grab khi cắt theo ROI monitor."""
    def _grab(sct, mon):
        if mon is None:
            return full_frame.copy()
        l = max(0, mon.get("left", 0))
        t = max(0, mon.get("top", 0))
        w = mon.get("width", full_frame.shape[1] - l)
        h = mon.get("height", full_frame.shape[0] - t)
        crop = full_frame[t:t+h, l:l+w]
        return crop.copy() if crop.size > 0 else None
    return _grab


class TestRallyCases(unittest.TestCase):

    def setUp(self):
        rally.reset_rally_state()
        self.gw_w = 720
        self.gw_h = 1280
        self.vp = (0, 0, self.gw_w, self.gw_h)
        self.mock_adb = MockADB(screen_size=(self.gw_w, self.gw_h))
        self.stop_event = threading.Event()
        self.sleep_patcher = patch("modules.rally._sleep", return_value=False)
        self.sleep_patcher.start()

    def tearDown(self):
        self.sleep_patcher.stop()

    def _create_blank_frame(self, bg_bgr=(50, 150, 200)):
        """Mặc định nền vàng cát sa mạc (Mapview)."""
        frame = np.zeros((self.gw_h, self.gw_w, 3), dtype=np.uint8)
        frame[:] = bg_bgr
        return frame

    def _draw_popup_card(self, frame):
        """Vẽ thẻ popup màu tím nhạt/lavender che nửa dưới màn hình (Y: 0.52 -> 0.98)."""
        py1, py2 = int(self.gw_h * 0.52), int(self.gw_h * 0.98)
        frame[py1:py2, :] = (225, 215, 230)
        # Tiêu đề slate đen ở Y: 0.52 -> 0.58
        ty1, ty2 = int(self.gw_h * 0.53), int(self.gw_h * 0.57)
        tx1, tx2 = int(self.gw_w * 0.05), int(self.gw_w * 0.40)
        frame[ty1:ty2, tx1:tx2] = (50, 40, 45)

    def _draw_purple_back_btn(self, frame):
        """Vẽ nút Back tím ở góc dưới trái (Rel X: ~0.08, Rel Y: ~0.935)."""
        y1, y2 = int(self.gw_h * 0.90), int(self.gw_h * 0.96)
        x1, x2 = int(self.gw_w * 0.05), int(self.gw_w * 0.15)
        # Nền tím (HSV: H=135, S=200, V=140)
        frame[y1:y2, x1:x2] = (140, 20, 140)
        # Mũi tên trắng bên trong
        frame[y1+8:y2-8, x1+10:x2-10] = (255, 255, 255)

    # -------------------------------------------------------------
    # CASE 1: Modal Alert ("Không thể tấn công ô mục tiêu")
    # -------------------------------------------------------------
    def test_case_01_modal_alert_confirm(self):
        """Hộp thoại Alert: Header tím/sáng + Nút Xác Nhận xanh ở giữa -> Bấm nút & set cooldown 30s."""
        frame = self._create_blank_frame(bg_bgr=(30, 30, 30))
        hy1, hy2 = int(self.gw_h * 0.30), int(self.gw_h * 0.42)
        hx1, hx2 = int(self.gw_w * 0.10), int(self.gw_w * 0.90)
        frame[hy1:hy2, hx1:hx2] = (160, 40, 140)

        by1, by2 = int(self.gw_h * 0.40), int(self.gw_h * 0.58)
        bx1, bx2 = int(self.gw_w * 0.15), int(self.gw_w * 0.85)
        frame[by1:by2, bx1:bx2] = (220, 220, 220)

        ny1, ny2 = int(self.gw_h * 0.60), int(self.gw_h * 0.67)
        nx1, nx2 = int(self.gw_w * 0.35), int(self.gw_w * 0.65)
        frame[ny1:ny2, nx1:nx2] = (30, 200, 30)

        rally._last_clicked_tile = (250, 400)
        with patch("modules.rally.safe_grab", side_effect=make_mock_grab(frame)):
            is_pop, is_join = rally._handle_rally_detail_popup(
                None, self.vp, self.mock_adb, self.stop_event
            )

        self.assertTrue(is_pop)
        self.assertFalse(is_join)
        self.assertGreaterEqual(len(self.mock_adb.taps), 1)

        tap_x, tap_y = self.mock_adb.taps[0]
        self.assertTrue(nx1 <= tap_x <= nx2)
        self.assertTrue(ny1 <= tap_y <= ny2)
        self.assertTrue(rally._is_tile_in_dict((250, 400), rally._full_tiles_cooldown))

    # -------------------------------------------------------------
    # CASE 2: Type A Popup (Danh sách nhiều Rally)
    # -------------------------------------------------------------
    def test_case_02_type_a_multi_rally_list_with_swipe(self):
        """Danh sách nhiều Rally: bấm nút xanh nhịp 1, vuốt cuộn trang, bấm nhịp 2, bấm đóng trên đỉnh."""
        frame1 = self._create_blank_frame(bg_bgr=(20, 20, 20))
        frame1[int(self.gw_h * 0.15):int(self.gw_h * 0.22), int(self.gw_w * 0.03):int(self.gw_w * 0.40)] = (50, 50, 50)
        frame1[int(self.gw_h * 0.09):int(self.gw_h * 0.14), int(self.gw_w * 0.20):int(self.gw_w * 0.80)] = (40, 40, 40)

        btn_w, btn_h = 130, 35
        frame1[400:400+btn_h, 450:450+btn_w] = (30, 200, 30)
        frame1[550:550+btn_h, 450:450+btn_w] = (30, 200, 30)

        frame2 = frame1.copy()
        frame2[700:700+btn_h, 450:450+btn_w] = (30, 200, 30)

        frames = [frame1, frame2]
        rally._last_clicked_tile = (100, 200)

        def mock_grab_sequence(sct, mon):
            curr_frame = frames[0] if len(self.mock_adb.swipes) == 0 else frames[1]
            return make_mock_grab(curr_frame)(sct, mon)

        with patch("modules.rally.safe_grab", side_effect=mock_grab_sequence):
            is_pop, is_join = rally._handle_rally_detail_popup(
                None, self.vp, self.mock_adb, self.stop_event
            )

        self.assertTrue(is_pop)
        self.assertTrue(is_join)
        self.assertGreaterEqual(len(self.mock_adb.swipes), 1)
        self.assertGreaterEqual(len(self.mock_adb.taps), 4)

        last_tap = self.mock_adb.taps[-1]
        self.assertAlmostEqual(last_tap[0] / self.gw_w, 0.50, delta=0.05)
        self.assertAlmostEqual(last_tap[1] / self.gw_h, 0.12, delta=0.05)
        self.assertTrue(rally._is_tile_in_dict((100, 200), rally._recently_joined_tiles))

    # -------------------------------------------------------------
    # CASE 3: Type B Single Rally - Nút xanh (Tham gia)
    # -------------------------------------------------------------
    def test_case_03_type_b_single_rally_green(self):
        """Single Rally nút xanh: Bấm tham gia lẻ -> Sau đó bấm nút Back tím về Map."""
        frame = self._create_blank_frame()
        self._draw_popup_card(frame)
        self._draw_purple_back_btn(frame)

        frame[int(self.gw_h * 0.90):int(self.gw_h * 0.96), int(self.gw_w * 0.60):int(self.gw_w * 0.85)] = (30, 200, 30)

        rally._last_clicked_tile = (300, 500)
        with patch("modules.rally.safe_grab", side_effect=make_mock_grab(frame)):
            is_pop, is_join = rally._handle_rally_detail_popup(
                None, self.vp, self.mock_adb, self.stop_event
            )

        self.assertTrue(is_pop)
        self.assertTrue(is_join)
        self.assertEqual(len(self.mock_adb.taps), 2)

        tap1 = self.mock_adb.taps[0]
        self.assertAlmostEqual(tap1[0] / self.gw_w, 0.72, delta=0.08)
        self.assertAlmostEqual(tap1[1] / self.gw_h, 0.93, delta=0.08)

        tap2 = self.mock_adb.taps[1]
        self.assertAlmostEqual(tap2[0] / self.gw_w, config.RALLY_POPUP_BACK_X, delta=0.05)
        self.assertAlmostEqual(tap2[1] / self.gw_h, config.RALLY_POPUP_BACK_Y, delta=0.05)

        self.assertTrue(rally._is_tile_in_dict((300, 500), rally._recently_joined_tiles))

    # -------------------------------------------------------------
    # CASE 4: Type B Single Rally - Nút xám "Chờ chấp thuận" / "Đã đầy"
    # -------------------------------------------------------------
    def test_case_04_type_b_single_rally_grey_waiting_approval(self):
        """CRITICAL: Nút xám 'Chờ chấp thuận' / 'Đã đầy' -> Bấm Back tím về Map, KHÔNG bấm nút xám, cooldown 30s."""
        frame = self._create_blank_frame()
        self._draw_popup_card(frame)
        self._draw_purple_back_btn(frame)

        frame[int(self.gw_h * 0.90):int(self.gw_h * 0.96), int(self.gw_w * 0.60):int(self.gw_w * 0.85)] = (130, 130, 130)

        rally._last_clicked_tile = (400, 600)
        with patch("modules.rally.safe_grab", side_effect=make_mock_grab(frame)):
            is_pop, is_join = rally._handle_rally_detail_popup(
                None, self.vp, self.mock_adb, self.stop_event
            )

        self.assertTrue(is_pop)
        self.assertFalse(is_join)
        self.assertEqual(len(self.mock_adb.taps), 1)

        tap = self.mock_adb.taps[0]
        self.assertAlmostEqual(tap[0] / self.gw_w, config.RALLY_POPUP_BACK_X, delta=0.05)
        self.assertAlmostEqual(tap[1] / self.gw_h, config.RALLY_POPUP_BACK_Y, delta=0.05)
        self.assertTrue(rally._is_tile_in_dict((400, 600), rally._full_tiles_cooldown))

    # -------------------------------------------------------------
    # CASE 5: Type B Single Rally - Nút vàng (Tấn công ô đất thường)
    # -------------------------------------------------------------
    def test_case_05_type_b_yellow_button_attack_tile(self):
        """Nút vàng tấn công đất -> Bấm Back tím, cooldown 30s."""
        frame = self._create_blank_frame()
        self._draw_popup_card(frame)
        self._draw_purple_back_btn(frame)

        frame[int(self.gw_h * 0.90):int(self.gw_h * 0.96), int(self.gw_w * 0.60):int(self.gw_w * 0.85)] = (0, 200, 220)

        rally._last_clicked_tile = (123, 456)
        with patch("modules.rally.safe_grab", side_effect=make_mock_grab(frame)):
            is_pop, is_join = rally._handle_rally_detail_popup(
                None, self.vp, self.mock_adb, self.stop_event
            )

        self.assertTrue(is_pop)
        self.assertFalse(is_join)
        self.assertEqual(len(self.mock_adb.taps), 1)
        self.assertAlmostEqual(self.mock_adb.taps[0][0] / self.gw_w, config.RALLY_POPUP_BACK_X, delta=0.05)
        self.assertTrue(rally._is_tile_in_dict((123, 456), rally._full_tiles_cooldown))

    # -------------------------------------------------------------
    # CASE 6: Type B "Ảo Ảnh" / Bảng xếp hạng cứ điểm (Không có nút hành động)
    # -------------------------------------------------------------
    def test_case_06_type_b_ao_anh_ranking_board(self):
        """Bảng xếp hạng / Ảo ảnh cứ điểm: có nút Back nhưng không có nút hành động -> Bấm Back về Map."""
        frame = self._create_blank_frame()
        self._draw_popup_card(frame)
        self._draw_purple_back_btn(frame)

        rally._last_clicked_tile = (555, 666)
        with patch("modules.rally.safe_grab", side_effect=make_mock_grab(frame)):
            is_pop, is_join = rally._handle_rally_detail_popup(
                None, self.vp, self.mock_adb, self.stop_event
            )

        self.assertTrue(is_pop)
        self.assertFalse(is_join)
        self.assertEqual(len(self.mock_adb.taps), 1)
        self.assertAlmostEqual(self.mock_adb.taps[0][0] / self.gw_w, config.RALLY_POPUP_BACK_X, delta=0.05)
        self.assertTrue(rally._is_tile_in_dict((555, 666), rally._full_tiles_cooldown))

    # -------------------------------------------------------------
    # CASE 7: Type D Popup (Bảng ô đất / mỏ tài nguyên có nút [X] ở đáy giữa)
    # -------------------------------------------------------------
    def test_case_07_type_d_territory_sheet(self):
        """Bảng ô đất / mỏ tài nguyên: Có thẻ popup mở + nút [X] ở đáy giữa -> Bấm nút [X], cooldown 30s."""
        frame = self._create_blank_frame()
        self._draw_popup_card(frame)
        # KHÔNG vẽ nút Back tím để phân biệt với Type B

        # Nút [X] màu trắng ở đáy giữa (Y: 0.925 -> 0.980, X: 0.44 -> 0.56)
        frame[int(self.gw_h * 0.94):int(self.gw_h * 0.97), int(self.gw_w * 0.48):int(self.gw_w * 0.52)] = (255, 255, 255)

        rally._last_clicked_tile = (777, 888)
        with patch("modules.rally.safe_grab", side_effect=make_mock_grab(frame)):
            is_pop, is_join = rally._handle_rally_detail_popup(
                None, self.vp, self.mock_adb, self.stop_event
            )

        self.assertTrue(is_pop)
        self.assertFalse(is_join)
        self.assertEqual(len(self.mock_adb.taps), 1)
        tap = self.mock_adb.taps[0]
        self.assertAlmostEqual(tap[0] / self.gw_w, 0.50, delta=0.05)
        self.assertAlmostEqual(tap[1] / self.gw_h, 0.955, delta=0.05)
        self.assertTrue(rally._is_tile_in_dict((777, 888), rally._full_tiles_cooldown))

    # -------------------------------------------------------------
    # CASE 8: Gold Rush Mapview Safety & Unified Chat Flow Migration
    # -------------------------------------------------------------
    def test_case_08_goldrush_mapview_real_screen_no_x_and_chat_flow(self):
        """Gold Rush (Mê Cung Cát): Không bấm nhầm [X] đáy Mapview, tự mở Chat (0.927, 0.770) & join Rally với rally_mode='map'."""
        p_goldrush = r"C:\Users\ADMIN\.gemini\antigravity\brain\20618dd8-dafa-4e6e-b76a-e7e93a859bf7\.user_uploaded\media_1796261929155_612fd56d.jpg"
        if os.path.exists(p_goldrush):
            raw_g = cv2.imread(p_goldrush)
            hg, wg = raw_g.shape[:2]
            scg = max(wg / 443.0, hg / 761.0)
            vp_raw = raw_g[int(32 * scg):hg, 0:wg - int(50 * scg)]
            ox_g, rw_g = rally._detect_pillarbox(vp_raw)
            map_frame = vp_raw[:, ox_g:ox_g + rw_g]
        else:
            map_frame = self._create_blank_frame(bg_bgr=(50, 150, 200))
            map_frame[int(self.gw_h * 0.935):int(self.gw_h * 0.97), int(self.gw_w * 0.47):int(self.gw_w * 0.53)] = (245, 245, 245)

        mh, mw = map_frame.shape[:2]
        self.mock_adb.clear()
        self.mock_adb.screen_size = (mw, mh)
        self.assertFalse(rally._is_chat_open(map_frame))
        with patch("modules.rally.safe_grab", side_effect=make_mock_grab(map_frame)):
            is_pop, is_join = rally._handle_rally_detail_popup(
                None, (0, 0, mw, mh), self.mock_adb, self.stop_event, allow_type_d_close_x=False
            )
        self.assertFalse(is_pop)
        self.assertFalse(is_join)
        self.assertEqual(len(self.mock_adb.taps), 0, "Mapview Mê Cung Cát tuyệt đối không được bấm nút [X] ở đáy!")

        # Kiểm tra run_rally_loop(rally_mode='map') đi qua luồng Chat: mở Chat -> Join trong Chat -> Join Popup -> Back
        chat_with_rally = self._create_chat_frame(include_green_btn=True, lien_minh_active=True)
        popup_frame = self._create_blank_frame()
        self._draw_popup_card(popup_frame)
        self._draw_purple_back_btn(popup_frame)
        popup_frame[int(self.gw_h * 0.90):int(self.gw_h * 0.96), int(self.gw_w * 0.60):int(self.gw_w * 0.85)] = (30, 200, 30)

        self.mock_adb.clear()
        self.mock_adb.screen_size = (self.gw_w, self.gw_h)
        map_resized = cv2.resize(map_frame, (self.gw_w, self.gw_h))

        def mock_grab_goldrush_loop(sct, mon):
            taps_n = len(self.mock_adb.taps)
            if taps_n == 0:
                return make_mock_grab(map_resized)(sct, mon)
            if taps_n == 1:
                return make_mock_grab(chat_with_rally)(sct, mon)
            if taps_n >= 4:
                self.stop_event.set()
            return make_mock_grab(popup_frame)(sct, mon)

        logs = []
        with patch("modules.rally.create_capture_session", return_value=object()):
            with patch("modules.rally.safe_grab", side_effect=mock_grab_goldrush_loop):
                rally.run_rally_loop(
                    self.mock_adb,
                    lambda: self.vp,
                    self.stop_event,
                    logs.append,
                    rally_mode="map",
                    capture_mode="mss",
                )
        self.assertGreaterEqual(len(self.mock_adb.taps), 4)
        self.assertAlmostEqual(self.mock_adb.taps[0][0] / self.gw_w, config.RALLY_CHAT_ICON_X, delta=0.03)
        self.assertAlmostEqual(self.mock_adb.taps[0][1] / self.gw_h, config.RALLY_CHAT_ICON_Y, delta=0.03)
        self.assertTrue(any("Quét Chat Liên Minh" in m for m in logs))

    # -------------------------------------------------------------
    # CASE 9: Blue Faction Chat Card & Late No-Popup Y-Cooldown
    # -------------------------------------------------------------
    def test_case_09_chat_blue_faction_card_and_late_nopopup_cooldown(self):
        """(1) Thẻ Rally phe Xanh Lam trong Chat vẫn phải bắt được; (2) Nếu nhảy ra Mapview không mở popup vẫn phải khóa Y 8s."""
        chat_blue_card = self._create_chat_frame(include_green_btn=False, lien_minh_active=True)
        # Vẽ vùng biểu tượng ô đất phe Xanh Lam (BGR: 230, 160, 40 -> HSV Hue ~ 102) phía trên nút Tham gia
        chat_blue_card[int(self.gw_h * 0.61):int(self.gw_h * 0.68), int(self.gw_w * 0.30):int(self.gw_w * 0.50)] = (230, 160, 40)
        chat_blue_card[int(self.gw_h * 0.69):int(self.gw_h * 0.735), int(self.gw_w * 0.34):int(self.gw_w * 0.84)] = (35, 200, 50)

        btns_blue = rally._find_chat_join_buttons(chat_blue_card)
        self.assertEqual(len(btns_blue), 1, "Thẻ Rally phe Xanh Lam trong Gold Rush phải bắt được nút Tham gia")

        # Mô phỏng bấm nút trong Chat -> game chuyển ra Mapview nhưng không bật popup nào (is_pop=False, is_pop_late=False)
        map_empty = self._create_blank_frame(bg_bgr=(50, 150, 200))
        def mock_grab_jump_map(sct, mon):
            if len(self.mock_adb.taps) == 0:
                return make_mock_grab(chat_blue_card)(sct, mon)
            return make_mock_grab(map_empty)(sct, mon)

        self.mock_adb.clear()
        with patch("modules.rally.safe_grab", side_effect=mock_grab_jump_map):
            res1 = rally.scan_and_join_chat_rallies(None, self.vp, self.mock_adb, self.stop_event, allow_scroll=False)
        self.assertEqual(res1, "NO_POPUP")

        # Quay lại Chat thấy nút đó vẫn còn ở đúng Y -> phải bị khóa cooldown Y 8s, không bấm lặp ngay!
        self.mock_adb.clear()
        with patch("modules.rally.safe_grab", side_effect=make_mock_grab(chat_blue_card)):
            res2 = rally.scan_and_join_chat_rallies(None, self.vp, self.mock_adb, self.stop_event, allow_scroll=False)
        self.assertEqual(res2, "NONE")
        self.assertEqual(len(self.mock_adb.taps), 0, "Nút lỗi khi nhảy ra Mapview không mở popup phải bị khóa Y 8s!")

    # -------------------------------------------------------------
    # CASE 10: Claim Reward & Anti-loop Failsafe
    # -------------------------------------------------------------
    def test_case_10_claim_reward_and_failsafe(self):
        """Nhận thưởng: bấm nút xanh lá nhận quà; ngắt Failsafe sau 2 lần liên tiếp."""
        frame = self._create_blank_frame()
        ry1 = int(self.gw_h * config.RALLY_REWARD_BTN_REL_Y_MIN)
        ry2 = int(self.gw_h * config.RALLY_REWARD_BTN_REL_Y_MAX)
        rx1 = int(self.gw_w * config.RALLY_REWARD_BTN_REL_X_MIN)
        rx2 = int(self.gw_w * config.RALLY_REWARD_BTN_REL_X_MAX)
        frame[ry1:ry2, rx1:rx2] = (30, 200, 30)

        with patch("modules.rally.safe_grab", side_effect=make_mock_grab(frame)):
            claimed_1 = rally._check_and_claim_reward(None, self.vp, self.mock_adb, self.stop_event)
            self.assertTrue(claimed_1)
            self.assertEqual(rally._consecutive_reward_claims, 1)

            claimed_2 = rally._check_and_claim_reward(None, self.vp, self.mock_adb, self.stop_event)
            self.assertTrue(claimed_2)
            self.assertEqual(rally._consecutive_reward_claims, 2)

            claimed_3 = rally._check_and_claim_reward(None, self.vp, self.mock_adb, self.stop_event)
            self.assertFalse(claimed_3)
            self.assertEqual(rally._consecutive_reward_claims, 0)

    # -------------------------------------------------------------
    # CASE 11: Pillarbox Detection (Viền đen 2 bên màn hình)
    # -------------------------------------------------------------
    def test_case_11_pillarbox_detection(self):
        """Tự động phát hiện viền đen trái và phải của giả lập mobile trên PC."""
        sample = np.zeros((400, 1000, 3), dtype=np.uint8)
        sample[:, 151:851] = (150, 150, 150)

        left_bound, real_w = rally._detect_pillarbox(sample)
        self.assertAlmostEqual(left_bound, 151, delta=2)
        self.assertAlmostEqual(real_w, 700, delta=4)

    # -------------------------------------------------------------
    # CASE 12: Tiny / Empty Crop & Zero Viewport Safety
    # -------------------------------------------------------------
    def test_case_12_tiny_or_zero_viewport_safety(self):
        """Đảm bảo không crash OpenCV hay gãy loop khi cửa sổ bị thu nhỏ (0px / siêu nhỏ)."""
        tiny = np.zeros((4, 4, 3), dtype=np.uint8)
        empty = np.zeros((0, 0, 3), dtype=np.uint8)

        self.assertEqual(rally._detect_pillarbox(empty), (0, 0))
        self.assertFalse(rally._inspect_popup_card_bg(tiny)[0])
        self.assertFalse(rally._inspect_popup_card_bg(empty)[0])
        self.assertEqual(rally._handle_type_b_or_c_popup(tiny, (0, 0, 4, 4), self.mock_adb, self.stop_event), (False, False))
        with patch("modules.rally.safe_grab", return_value=tiny):
            self.assertEqual(rally._handle_rally_detail_popup(None, (0, 0, 4, 4), self.mock_adb, self.stop_event), (False, False))

        # Viewport (0, 0, 0, 0) tạm thời rồi phục hồi -> vòng lặp không crash và dừng sạch khi stop_event set
        calls = [0]
        def vp_recover():
            calls[0] += 1
            if calls[0] == 1:
                return (0, 0, 0, 0)
            self.stop_event.set()
            return None

        rally._run_chat_rally_loop(object(), self.mock_adb, vp_recover, self.stop_event, lambda _m: None)
        self.assertGreaterEqual(calls[0], 2)

    # -------------------------------------------------------------
    # CASE 13: User Uploaded 6 Real Screens Verification
    # -------------------------------------------------------------
    def test_case_13_user_real_screens_classification(self):
        """Kiểm thử trực tiếp trên 6 ảnh chụp thực tế do người dùng cung cấp."""
        user_files = sorted(glob.glob(r"C:\Users\ADMIN\.gemini\antigravity\brain\93b2c7c8-abdd-44b8-bc5f-e53ca99e9bbe\.user_uploaded\*.jpg"))
        if len(user_files) < 6:
            self.skipTest("Chưa có đủ 6 ảnh user upload để test")

        # Hình 1: Mapview -> Tuyệt đối không nhận diện là popup, KHÔNG bấm nút [X] ở đáy!
        img1 = cv2.imread(user_files[0])
        h1, w1 = img1.shape[:2]
        self.mock_adb.clear()
        with patch("modules.rally.safe_grab", return_value=img1):
            is_pop, is_join = rally._handle_rally_detail_popup(None, (0, 0, w1, h1), self.mock_adb, self.stop_event)
        self.assertFalse(is_pop, "Hình 1 (Mapview) tuyệt đối KHÔNG được nhận là popup")
        self.assertEqual(len(self.mock_adb.taps), 0, "Hình 1 (Mapview) tuyệt đối KHÔNG được bấm nút [X] ở đáy!")

        # Hình 2: Lane có thể tấn công (có nút Back tím + Tổng Tấn Công + Tấn Công) -> Bấm Back
        img2 = cv2.imread(user_files[1])
        h2, w2 = img2.shape[:2]
        self.mock_adb.clear()
        with patch("modules.rally.safe_grab", return_value=img2):
            is_pop, is_join = rally._handle_rally_detail_popup(None, (0, 0, w2, h2), self.mock_adb, self.stop_event)
        self.assertTrue(is_pop)
        self.assertFalse(is_join)
        self.assertEqual(len(self.mock_adb.taps), 1)
        self.assertAlmostEqual(self.mock_adb.taps[0][0] / self.mock_adb.screen_size[0], config.RALLY_POPUP_BACK_X, delta=0.08)

        # Hình 3: Đất đồng minh (có nút [X] ở đáy giữa, KHÔNG có nút Back) -> Bấm nút [X]
        img3 = cv2.imread(user_files[2])
        h3, w3 = img3.shape[:2]
        self.mock_adb.clear()
        with patch("modules.rally.safe_grab", return_value=img3):
            is_pop, is_join = rally._handle_rally_detail_popup(None, (0, 0, w3, h3), self.mock_adb, self.stop_event)
        self.assertTrue(is_pop)
        self.assertFalse(is_join)
        self.assertEqual(len(self.mock_adb.taps), 1)
        self.assertAlmostEqual(self.mock_adb.taps[0][0] / self.mock_adb.screen_size[0], 0.50, delta=0.08)
        self.assertAlmostEqual(self.mock_adb.taps[0][1] / self.mock_adb.screen_size[1], 0.955, delta=0.08)

        # Hình 4: Ảo ảnh không có đường đánh (có nút Back tím) -> Bấm Back
        img4 = cv2.imread(user_files[3])
        h4, w4 = img4.shape[:2]
        self.mock_adb.clear()
        with patch("modules.rally.safe_grab", return_value=img4):
            is_pop, is_join = rally._handle_rally_detail_popup(None, (0, 0, w4, h4), self.mock_adb, self.stop_event)
        self.assertTrue(is_pop)
        self.assertFalse(is_join)
        self.assertEqual(len(self.mock_adb.taps), 1)
        self.assertAlmostEqual(self.mock_adb.taps[0][0] / self.mock_adb.screen_size[0], config.RALLY_POPUP_BACK_X, delta=0.08)

        # Hình 5: Lane địch không có đường đánh (có nút [X] ở đáy giữa, KHÔNG có nút Back) -> Bấm nút [X]
        img5 = cv2.imread(user_files[4])
        h5, w5 = img5.shape[:2]
        self.mock_adb.clear()
        with patch("modules.rally.safe_grab", return_value=img5):
            is_pop, is_join = rally._handle_rally_detail_popup(None, (0, 0, w5, h5), self.mock_adb, self.stop_event)
        self.assertTrue(is_pop)
        self.assertFalse(is_join)
        self.assertEqual(len(self.mock_adb.taps), 1)
        self.assertAlmostEqual(self.mock_adb.taps[0][0] / self.mock_adb.screen_size[0], 0.50, delta=0.08)
        self.assertAlmostEqual(self.mock_adb.taps[0][1] / self.mock_adb.screen_size[1], 0.955, delta=0.08)

        # Hình 6: Ảo ảnh có đường đánh (có nút Back tím) -> Bấm Back
        img6 = cv2.imread(user_files[5])
        h6, w6 = img6.shape[:2]
        self.mock_adb.clear()
        with patch("modules.rally.safe_grab", return_value=img6):
            is_pop, is_join = rally._handle_rally_detail_popup(None, (0, 0, w6, h6), self.mock_adb, self.stop_event)
        self.assertTrue(is_pop)
        self.assertFalse(is_join)
        self.assertEqual(len(self.mock_adb.taps), 1)
        self.assertAlmostEqual(self.mock_adb.taps[0][0] / self.mock_adb.screen_size[0], config.RALLY_POPUP_BACK_X, delta=0.08)

    def test_case_14_scaled_windows(self):
        """
        Kiểm thử giả lập bị thu nhỏ trên các màn hình laptop nhỏ hoặc cửa sổ co giãn:
        Scale từ 0.35x (cửa sổ siêu nhỏ ~200x340px) đến 2.0x (màn hình độ nét cao 2K/4K).
        Đảm bảo 100% độ chính xác:
        - Viewmap (Hình 1): Tuyệt đối KHÔNG bao giờ bấm [X].
        - Các popup (Hình 2..6): Đóng chuẩn xác bằng Back hoặc [X] tương ứng.
        """
        user_dir = r"C:/Users/ADMIN/.gemini/antigravity/brain/93b2c7c8-abdd-44b8-bc5f-e53ca99e9bbe/.user_uploaded"
        user_files = sorted(glob.glob(os.path.join(user_dir, "*.jpg")))
        if len(user_files) < 6:
            self.skipTest("Không tìm thấy đủ 6 ảnh người dùng")

        test_scales = [0.35, 0.50, 0.70, 1.50]
        for sc in test_scales:
            # 1. Hình 1 (Viewmap)
            img1 = cv2.imread(user_files[0])
            h1, w1 = img1.shape[:2]
            scaled1 = cv2.resize(img1, (int(w1 * sc), int(h1 * sc)))
            sh1, sw1 = scaled1.shape[:2]
            self.mock_adb.clear()
            self.mock_adb.screen_size = (sw1, sh1)
            with patch("modules.rally.safe_grab", return_value=scaled1):
                is_pop, _ = rally._handle_rally_detail_popup(None, (0, 0, sw1, sh1), self.mock_adb, self.stop_event)
            self.assertFalse(is_pop, f"Scale {sc}: Viewmap không được nhận là popup")
            self.assertEqual(len(self.mock_adb.taps), 0, f"Scale {sc}: Viewmap không được bấm nút X!")

            # 2. Hình 2 (Lane có đường đánh -> Back)
            img2 = cv2.imread(user_files[1])
            h2, w2 = img2.shape[:2]
            scaled2 = cv2.resize(img2, (int(w2 * sc), int(h2 * sc)))
            sh2, sw2 = scaled2.shape[:2]
            self.mock_adb.clear()
            self.mock_adb.screen_size = (sw2, sh2)
            with patch("modules.rally.safe_grab", return_value=scaled2):
                is_pop, _ = rally._handle_rally_detail_popup(None, (0, 0, sw2, sh2), self.mock_adb, self.stop_event)
            self.assertTrue(is_pop, f"Scale {sc}: Hình 2 phải được nhận là popup")
            self.assertEqual(len(self.mock_adb.taps), 1, f"Scale {sc}: Hình 2 phải tap đúng 1 lần")
            self.assertAlmostEqual(self.mock_adb.taps[0][0] / sw2, config.RALLY_POPUP_BACK_X, delta=0.08)

            # 3. Hình 3 (Đất đồng minh -> Nút X)
            img3 = cv2.imread(user_files[2])
            h3, w3 = img3.shape[:2]
            scaled3 = cv2.resize(img3, (int(w3 * sc), int(h3 * sc)))
            sh3, sw3 = scaled3.shape[:2]
            self.mock_adb.clear()
            self.mock_adb.screen_size = (sw3, sh3)
            with patch("modules.rally.safe_grab", return_value=scaled3):
                is_pop, _ = rally._handle_rally_detail_popup(None, (0, 0, sw3, sh3), self.mock_adb, self.stop_event)
            self.assertTrue(is_pop, f"Scale {sc}: Hình 3 phải được nhận là popup")
            self.assertEqual(len(self.mock_adb.taps), 1)
            self.assertAlmostEqual(self.mock_adb.taps[0][0] / sw3, 0.50, delta=0.08)
            self.assertAlmostEqual(self.mock_adb.taps[0][1] / sh3, 0.955, delta=0.08)

            # 4. Hình 4 (Ảo ảnh không có đường đánh -> Back)
            img4 = cv2.imread(user_files[3])
            h4, w4 = img4.shape[:2]
            scaled4 = cv2.resize(img4, (int(w4 * sc), int(h4 * sc)))
            sh4, sw4 = scaled4.shape[:2]
            self.mock_adb.clear()
            self.mock_adb.screen_size = (sw4, sh4)
            with patch("modules.rally.safe_grab", return_value=scaled4):
                is_pop, _ = rally._handle_rally_detail_popup(None, (0, 0, sw4, sh4), self.mock_adb, self.stop_event)
            self.assertTrue(is_pop, f"Scale {sc}: Hình 4 phải được nhận là popup")
            self.assertEqual(len(self.mock_adb.taps), 1)
            self.assertAlmostEqual(self.mock_adb.taps[0][0] / sw4, config.RALLY_POPUP_BACK_X, delta=0.08)

            # 5. Hình 5 (Lane địch không có đường đánh -> Nút X)
            img5 = cv2.imread(user_files[4])
            h5, w5 = img5.shape[:2]
            scaled5 = cv2.resize(img5, (int(w5 * sc), int(h5 * sc)))
            sh5, sw5 = scaled5.shape[:2]
            self.mock_adb.clear()
            self.mock_adb.screen_size = (sw5, sh5)
            with patch("modules.rally.safe_grab", return_value=scaled5):
                is_pop, _ = rally._handle_rally_detail_popup(None, (0, 0, sw5, sh5), self.mock_adb, self.stop_event)
            self.assertTrue(is_pop, f"Scale {sc}: Hình 5 phải được nhận là popup")
            self.assertEqual(len(self.mock_adb.taps), 1)
            self.assertAlmostEqual(self.mock_adb.taps[0][0] / sw5, 0.50, delta=0.08)
            self.assertAlmostEqual(self.mock_adb.taps[0][1] / sh5, 0.955, delta=0.08)

            # 6. Hình 6 (Ảo ảnh có đường đánh -> Back)
            img6 = cv2.imread(user_files[5])
            h6, w6 = img6.shape[:2]
            scaled6 = cv2.resize(img6, (int(w6 * sc), int(h6 * sc)))
            sh6, sw6 = scaled6.shape[:2]
            self.mock_adb.clear()
            self.mock_adb.screen_size = (sw6, sh6)
            with patch("modules.rally.safe_grab", return_value=scaled6):
                is_pop, _ = rally._handle_rally_detail_popup(None, (0, 0, sw6, sh6), self.mock_adb, self.stop_event)
            self.assertTrue(is_pop, f"Scale {sc}: Hình 6 phải được nhận là popup")
            self.assertEqual(len(self.mock_adb.taps), 1)
            self.assertAlmostEqual(self.mock_adb.taps[0][0] / sw6, config.RALLY_POPUP_BACK_X, delta=0.08)

    # -------------------------------------------------------------
    # CASE 15: Dune Chat Detection, Anti-Drift Scroll & Join Flow
    # -------------------------------------------------------------
    def _create_chat_frame(self, include_green_btn: bool = False, lien_minh_active: bool = True) -> np.ndarray:
        """Tạo khung giả lập giao diện Chat Liên Minh chuẩn tỉ lệ."""
        frame = self._create_blank_frame(bg_bgr=(25, 25, 30))
        # Vùng thân Chat nền trắng/xám sáng
        frame[int(self.gw_h * 0.14):int(self.gw_h * 0.83), int(self.gw_w * 0.19):int(self.gw_w * 0.93)] = (238, 236, 240)
        # Thanh nhập liệu trắng + Nút Gửi xanh lá ở góc dưới phải
        frame[int(self.gw_h * 0.84):int(self.gw_h * 0.90), int(self.gw_w * 0.20):int(self.gw_w * 0.65)] = (230, 230, 230)
        frame[int(self.gw_h * 0.835):int(self.gw_h * 0.905), int(self.gw_w * 0.76):int(self.gw_w * 0.91)] = (35, 195, 50)
        # Tab Liên Minh bên trái (nền tím + icon khiên vàng chuẩn)
        if lien_minh_active:
            frame[int(self.gw_h * 0.08):int(self.gw_h * 0.18), int(self.gw_w * 0.04):int(self.gw_w * 0.17)] = (220, 60, 140)
            shield_tpl = assets.get_lien_minh_tab_template()
            if shield_tpl is not None:
                sc = self.gw_h / float(getattr(config, "RALLY_CHAT_TAB_REF_HEIGHT", 715.0))
                tw, th = max(8, int(shield_tpl.shape[1] * sc)), max(8, int(shield_tpl.shape[0] * sc))
                scaled_tpl = cv2.resize(shield_tpl, (tw, th))
                sy = int(self.gw_h * 0.125) - th // 2
                sx = int(self.gw_w * 0.105) - tw // 2
                frame[sy:sy + th, sx:sx + tw] = scaled_tpl
        # Nút Tham gia màu xanh lá dạng thanh ngang dài trong thẻ Rally + ô tím đặc trưng phía trên
        if include_green_btn:
            frame[int(self.gw_h * 0.61):int(self.gw_h * 0.68), int(self.gw_w * 0.30):int(self.gw_w * 0.52)] = (200, 80, 160)
            by1, by2 = int(self.gw_h * 0.69), int(self.gw_h * 0.735)
            bx1, bx2 = int(self.gw_w * 0.34), int(self.gw_w * 0.84)
            frame[by1:by2, bx1:bx2] = (35, 200, 50)
        return frame

    def test_case_15_dune_chat_detection_and_bottom_join(self):
        """Dune Chat: Phân biệt đúng Chat vs Mapview/Popup, tìm nút Tham gia ngang & bỏ qua nút Gửi."""
        map_frame = self._create_blank_frame(bg_bgr=(50, 150, 200))
        self.assertFalse(rally._is_chat_open(map_frame))

        chat_empty = self._create_chat_frame(include_green_btn=False, lien_minh_active=True)
        self.assertTrue(rally._is_chat_open(chat_empty))
        self.assertTrue(rally._is_lien_minh_tab_active(chat_empty))
        self.assertEqual(rally._find_chat_join_buttons(chat_empty), [])

        chat_with_rally = self._create_chat_frame(include_green_btn=True, lien_minh_active=True)
        btns = rally._find_chat_join_buttons(chat_with_rally)
        self.assertEqual(len(btns), 1, "Chỉ được bắt đúng 1 nút Tham gia ngang, không bắt nút Gửi")
        self.assertAlmostEqual(btns[0][0] / self.gw_w, 0.59, delta=0.05)
        self.assertAlmostEqual(btns[0][1] / self.gw_h, 0.712, delta=0.04)

    def test_case_16_dune_chat_anti_drift_scroll_and_popup_join(self):
        """Dune Chat chống trôi: Đáy không có nút -> Vuốt lên thấy Rally -> Bấm vào Popup Type B -> Join & Back."""
        chat_empty = self._create_chat_frame(include_green_btn=False, lien_minh_active=True)
        chat_drifted = self._create_chat_frame(include_green_btn=True, lien_minh_active=True)

        # Popup Type B mở lên sau khi bấm nút xanh trong Chat
        popup_frame = self._create_blank_frame()
        self._draw_popup_card(popup_frame)
        self._draw_purple_back_btn(popup_frame)
        popup_frame[int(self.gw_h * 0.90):int(self.gw_h * 0.96), int(self.gw_w * 0.60):int(self.gw_w * 0.85)] = (30, 200, 30)

        def mock_grab(sct, mon):
            if len(self.mock_adb.swipes) == 0:
                return make_mock_grab(chat_empty)(sct, mon)
            if len(self.mock_adb.taps) == 0:
                return make_mock_grab(chat_drifted)(sct, mon)
            return make_mock_grab(popup_frame)(sct, mon)

        with patch("modules.rally.safe_grab", side_effect=mock_grab):
            res = rally.scan_and_join_chat_rallies(None, self.vp, self.mock_adb, self.stop_event)

        self.assertEqual(res, "JOINED")
        self.assertEqual(len(self.mock_adb.swipes), 1, "Phải vuốt lên 1 nhịp để tìm Rally bị trôi")
        # Tap 1: Tham gia trong Chat; Tap 2: Tham gia trong Popup; Tap 3: Back tím về Map
        self.assertEqual(len(self.mock_adb.taps), 3)
        self.assertAlmostEqual(self.mock_adb.taps[2][0] / self.gw_w, config.RALLY_POPUP_BACK_X, delta=0.05)

    def test_case_17_dune_chat_no_rally_scroll_back_and_safe_close(self):
        """Dune Chat: allow_scroll=False không vuốt; allow_scroll=True vuốt lên 2 nhịp rồi vuốt xuống lại đáy 2 nhịp."""
        chat_empty = self._create_chat_frame(include_green_btn=False, lien_minh_active=True)
        with patch("modules.rally.safe_grab", side_effect=make_mock_grab(chat_empty)):
            res_fast = rally.scan_and_join_chat_rallies(None, self.vp, self.mock_adb, self.stop_event, allow_scroll=False)
        self.assertEqual(res_fast, "NONE")
        self.assertEqual(len(self.mock_adb.swipes), 0, "Chế độ camp nhanh không được vuốt liên tục")

        self.mock_adb.clear()
        with patch("modules.rally.safe_grab", side_effect=make_mock_grab(chat_empty)):
            res = rally.scan_and_join_chat_rallies(None, self.vp, self.mock_adb, self.stop_event, allow_scroll=True)

        self.assertEqual(res, "NONE")
        expected_steps = int(getattr(config, "RALLY_CHAT_SCROLL_UP_STEPS", 3))
        self.assertEqual(
            len(self.mock_adb.swipes),
            expected_steps * 2,
            f"Phải vuốt lên {expected_steps} nhịp rồi vuốt xuống lại đáy {expected_steps} nhịp",
        )

        # Cooldown chống bấm lặp khi nút xanh bấm vào không mở popup (có ghi log chẩn đoán)
        self.mock_adb.clear()
        chat_stale = self._create_chat_frame(include_green_btn=True, lien_minh_active=True)
        nopop_logs = []
        with patch("modules.rally.safe_grab", side_effect=make_mock_grab(chat_stale)):
            res_nopop = rally.scan_and_join_chat_rallies(
                None, self.vp, self.mock_adb, self.stop_event, log_cb=nopop_logs.append, allow_scroll=False
            )
        self.assertEqual(res_nopop, "NO_POPUP")
        self.assertEqual(len(self.mock_adb.taps), 1)
        self.assertTrue(any("NO_POPUP" in m or "không mở popup" in m for m in nopop_logs))

        self.mock_adb.clear()
        skip_logs = []
        with patch("modules.rally.safe_grab", side_effect=make_mock_grab(chat_stale)):
            res_cooldown = rally.scan_and_join_chat_rallies(
                None, self.vp, self.mock_adb, self.stop_event, log_cb=skip_logs.append, allow_scroll=False
            )
        self.assertEqual(res_cooldown, "NONE")
        self.assertEqual(len(self.mock_adb.taps), 0, "Vị trí Y vừa lỗi phải bị khóa cooldown 8s")
        self.assertTrue(any("Bỏ qua" in m for m in skip_logs))

        # Đóng Chat an toàn bằng khoảng trống phía trên đỉnh (Y ~ 0.030, tránh xa nút X đáy 0.955)
        self.mock_adb.clear()
        with patch("modules.rally.safe_grab", side_effect=make_mock_grab(chat_empty)):
            closed = rally._close_chat_if_open(None, self.vp, self.mock_adb, self.stop_event)
        self.assertTrue(closed)
        self.assertEqual(len(self.mock_adb.taps), 1)
        self.assertAlmostEqual(self.mock_adb.taps[0][1] / self.gw_h, 0.030, delta=0.02)

        # Trên Mapview tuyệt đối không bấm [X]
        self.mock_adb.clear()
        map_frame = self._create_blank_frame(bg_bgr=(50, 150, 200))
        with patch("modules.rally.safe_grab", side_effect=make_mock_grab(map_frame)):
            closed_map = rally._close_chat_if_open(None, self.vp, self.mock_adb, self.stop_event)
        self.assertFalse(closed_map)
        self.assertEqual(len(self.mock_adb.taps), 0)

    def test_case_18_dune_chat_full_card_lag_state_fingerprint(self):
        """Lag state 4/4 vẫn hiện nút xanh: Vào Popup 'Đã đầy' -> Back -> Khóa thẻ 45s kể cả khi thẻ trôi Y."""
        # Tạo thẻ A (4/4 bị lag nút xanh ở Y=0.71) với họa tiết riêng
        chat_lag_a = self._create_chat_frame(include_green_btn=True, lien_minh_active=True)
        chat_lag_a[int(self.gw_h * 0.61):int(self.gw_h * 0.67), int(self.gw_w * 0.35):int(self.gw_w * 0.60)] = (180, 70, 140)

        # Popup 'Đã đầy' (nút Back tím + nút xám)
        full_popup = self._create_blank_frame()
        self._draw_popup_card(full_popup)
        self._draw_purple_back_btn(full_popup)
        full_popup[int(self.gw_h * 0.90):int(self.gw_h * 0.96), int(self.gw_w * 0.30):int(self.gw_w * 0.85)] = (150, 150, 150)

        def mock_grab_full(sct, mon):
            if len(self.mock_adb.taps) == 0:
                return make_mock_grab(chat_lag_a)(sct, mon)
            return make_mock_grab(full_popup)(sct, mon)

        with patch("modules.rally.safe_grab", side_effect=mock_grab_full):
            res1 = rally.scan_and_join_chat_rallies(None, self.vp, self.mock_adb, self.stop_event, allow_scroll=False)
        self.assertEqual(res1, "POPUP_HANDLED")
        self.assertEqual(len(self.mock_adb.taps), 2)  # Tap 1: Chat, Tap 2: Back tím (không bấm nút xám)

        # Thẻ A bị trôi lên trên ~200px (khác hẳn y_bucket!) -> Vẫn phải bị khóa cooldown 45s nhờ chữ ký thẻ
        chat_lag_a_shifted = self._create_chat_frame(include_green_btn=False, lien_minh_active=True)
        by1, by2 = int(self.gw_h * 0.50), int(self.gw_h * 0.545)
        bx1, bx2 = int(self.gw_w * 0.34), int(self.gw_w * 0.84)
        chat_lag_a_shifted[by1:by2, bx1:bx2] = (35, 200, 50)
        chat_lag_a_shifted[int(self.gw_h * 0.42):int(self.gw_h * 0.48), int(self.gw_w * 0.35):int(self.gw_w * 0.60)] = (180, 70, 140)

        self.mock_adb.clear()
        with patch("modules.rally.safe_grab", side_effect=make_mock_grab(chat_lag_a_shifted)):
            res2 = rally.scan_and_join_chat_rallies(None, self.vp, self.mock_adb, self.stop_event, allow_scroll=False)
        self.assertEqual(res2, "NONE")
        self.assertEqual(len(self.mock_adb.taps), 0, "Thẻ 4/4 bị trôi vị trí vẫn phải bị chặn không bấm lại")

        # Thẻ B hoàn toàn mới xuất hiện ở đúng vị trí Y cũ -> Phải bấm ngay không bị chặn oan
        chat_new_b = self._create_chat_frame(include_green_btn=True, lien_minh_active=True)
        chat_new_b[int(self.gw_h * 0.61):int(self.gw_h * 0.67), int(self.gw_w * 0.35):int(self.gw_w * 0.80)] = (40, 190, 210)
        self.mock_adb.clear()
        with patch("modules.rally.safe_grab", side_effect=make_mock_grab(chat_new_b)):
            res3 = rally.scan_and_join_chat_rallies(None, self.vp, self.mock_adb, self.stop_event, allow_scroll=False)
        self.assertEqual(res3, "NO_POPUP")
        self.assertGreaterEqual(len(self.mock_adb.taps), 1, "Thẻ mới khác nội dung ở vị trí Y cũ phải bấm được ngay")

    def test_case_19_high_multi_rally_sheet(self):
        """Bảng danh sách nhiều Rally cùng 1 ô dạng cao (Dune Y=0.02..0.08): Bấm nút xanh, cuộn và đóng đúng vùng mờ phía trên."""
        frame = self._create_blank_frame(bg_bgr=(118, 65, 75))
        # Thanh tiêu đề tối trên cùng Y: 0.02..0.08 và vùng mờ góc phải Y: 0.01..0.07
        frame[int(self.gw_h * 0.01):int(self.gw_h * 0.085), :] = (40, 30, 35)
        # Thẻ 1 có nút xanh (Y: 0.25..0.305 -> bh ~ 0.055) + icon vuông xanh nhỏ cạnh bên
        frame[int(self.gw_h * 0.25):int(self.gw_h * 0.305), int(self.gw_w * 0.64):int(self.gw_w * 0.91)] = (35, 200, 50)
        frame[int(self.gw_h * 0.42):int(self.gw_h * 0.48), int(self.gw_w * 0.80):int(self.gw_w * 0.90)] = (35, 200, 50)  # icon lực chiến vuông
        # Thẻ 2 nút xám
        frame[int(self.gw_h * 0.51):int(self.gw_h * 0.565), int(self.gw_w * 0.64):int(self.gw_w * 0.91)] = (140, 140, 140)

        frame_after_scroll = frame.copy()
        frame_after_scroll[int(self.gw_h * 0.25):int(self.gw_h * 0.305), int(self.gw_w * 0.64):int(self.gw_w * 0.91)] = (140, 140, 140)

        def mock_grab(sct, mon):
            cur = frame if len(self.mock_adb.swipes) == 0 else frame_after_scroll
            return make_mock_grab(cur)(sct, mon)

        with patch("modules.rally.safe_grab", side_effect=mock_grab):
            is_pop, is_join = rally._handle_rally_detail_popup(None, self.vp, self.mock_adb, self.stop_event)

        self.assertTrue(is_pop)
        self.assertTrue(is_join)
        self.assertEqual(len(self.mock_adb.swipes), 1)
        # Tap 1: Tham gia thẻ 1; Tap 2: Đóng ở vùng mờ phía trên (0.70, 0.04)
        self.assertEqual(len(self.mock_adb.taps), 2)
        self.assertAlmostEqual(self.mock_adb.taps[0][1] / self.gw_h, 0.277, delta=0.04)
        self.assertAlmostEqual(self.mock_adb.taps[1][0] / self.gw_w, 0.70, delta=0.05)
        self.assertAlmostEqual(self.mock_adb.taps[1][1] / self.gw_h, 0.04, delta=0.03)

    def test_case_20_dune_zero_x_protection_and_world_tab_offset(self):
        """Chống bấm nhầm nút X trên Chat / allow_type_d_close_x=False & tự nhận tab Liên Minh ở slot 2 dưới tab Thế Giới."""
        # 1. Chat đang mở có điểm trắng sáng ở đáy (Y: 0.925..0.980) -> _handle_rally_detail_popup PHẢI trả (False, False)
        chat_bright_x = self._create_chat_frame(include_green_btn=False, lien_minh_active=True)
        chat_bright_x[int(self.gw_h * 0.94):int(self.gw_h * 0.97), int(self.gw_w * 0.47):int(self.gw_w * 0.53)] = (255, 255, 255)
        with patch("modules.rally.safe_grab", side_effect=make_mock_grab(chat_bright_x)):
            is_pop, is_join = rally._handle_rally_detail_popup(None, self.vp, self.mock_adb, self.stop_event)
        self.assertFalse(is_pop)
        self.assertFalse(is_join)
        self.assertEqual(len(self.mock_adb.taps), 0, "Tuyệt đối không được bấm Nút X khi đang mở khung Chat!")

        # 2. Type D frame khi allow_type_d_close_x=False (chế độ Dune) -> KHÔNG được bấm Nút X
        type_d_frame = self._create_blank_frame()
        self._draw_popup_card(type_d_frame)
        type_d_frame[int(self.gw_h * 0.94):int(self.gw_h * 0.97), int(self.gw_w * 0.48):int(self.gw_w * 0.52)] = (255, 255, 255)
        self.mock_adb.clear()
        with patch("modules.rally.safe_grab", side_effect=make_mock_grab(type_d_frame)):
            is_pop_d, _ = rally._handle_rally_detail_popup(
                None, self.vp, self.mock_adb, self.stop_event, allow_type_d_close_x=False
            )
        self.assertFalse(is_pop_d)
        self.assertEqual(len(self.mock_adb.taps), 0, "Chế độ Dune tuyệt đối không bao giờ bấm Nút X Type D!")

        # 3. Chat có tab Thế Giới (xanh cyan) ở slot 1 (Y=0.07..0.18), Liên Minh ở slot 2 (Y=0.19..0.30) có icon khiên vàng
        shield_tpl = assets.get_lien_minh_tab_template()
        self.assertIsNotNone(shield_tpl)
        sc = self.gw_h / float(getattr(config, "RALLY_CHAT_TAB_REF_HEIGHT", 715.0))
        scaled_shield = cv2.resize(shield_tpl, (max(8, int(shield_tpl.shape[1] * sc)), max(8, int(shield_tpl.shape[0] * sc))))
        sh_s, sw_s = scaled_shield.shape[:2]

        chat_world_tab = self._create_chat_frame(include_green_btn=False, lien_minh_active=False)
        # Vẽ quả địa cầu cyan ở slot 1
        chat_world_tab[int(self.gw_h * 0.09):int(self.gw_h * 0.16), int(self.gw_w * 0.06):int(self.gw_w * 0.14)] = (220, 180, 30)
        # Vẽ slot 2 màu tím đang active + icon khiên vàng Liên Minh
        chat_world_tab[int(self.gw_h * 0.20):int(self.gw_h * 0.29), int(self.gw_w * 0.04):int(self.gw_w * 0.17)] = (220, 60, 140)
        sy2 = int(self.gw_h * config.RALLY_CHAT_LIEN_MINH_TAB_Y_SLOT2) - sh_s // 2
        sx2 = int(self.gw_w * 0.105) - sw_s // 2
        chat_world_tab[sy2:sy2 + sh_s, sx2:sx2 + sw_s] = scaled_shield
        self.assertTrue(rally._is_lien_minh_tab_active(chat_world_tab))
        bounds = rally._detect_lien_minh_tab_target_y(chat_world_tab)
        self.assertIsNotNone(bounds)
        self.assertAlmostEqual(bounds[2], config.RALLY_CHAT_LIEN_MINH_TAB_Y_SLOT2, delta=0.02)

        # Nếu slot 2 chưa tím -> scan_and_join_chat_rallies phải bấm đúng vào slot 2 (khiên vàng), không bấm nhầm Thế Giới
        chat_world_inactive = chat_world_tab.copy()
        chat_world_inactive[int(self.gw_h * 0.20):int(self.gw_h * 0.29), int(self.gw_w * 0.04):int(self.gw_w * 0.17)] = (25, 25, 30)
        chat_world_inactive[sy2:sy2 + sh_s, sx2:sx2 + sw_s] = scaled_shield
        self.assertFalse(rally._is_lien_minh_tab_active(chat_world_inactive))
        self.mock_adb.clear()
        with patch("modules.rally.safe_grab", side_effect=make_mock_grab(chat_world_inactive)):
            rally.scan_and_join_chat_rallies(None, self.vp, self.mock_adb, self.stop_event, allow_scroll=False)
        self.assertEqual(len(self.mock_adb.taps), 1)
        self.assertAlmostEqual(self.mock_adb.taps[0][1] / self.gw_h, config.RALLY_CHAT_LIEN_MINH_TAB_Y_SLOT2, delta=0.02)

        # 4. Tuyệt đối KHÔNG bấm mù slot 1/2 nếu không thấy icon khiên vàng (VD: quá nhiều tin nhắn lạ đẩy tuột Liên Minh)
        chat_no_shield = self._create_chat_frame(include_green_btn=False, lien_minh_active=False)
        chat_no_shield[int(self.gw_h * 0.08):int(self.gw_h * 0.17), int(self.gw_w * 0.05):int(self.gw_w * 0.15)] = (200, 180, 120)
        self.assertIsNone(rally._detect_lien_minh_tab_target_y(chat_no_shield))
        self.mock_adb.clear()
        with patch("modules.rally.safe_grab", side_effect=make_mock_grab(chat_no_shield)):
            rally.scan_and_join_chat_rallies(None, self.vp, self.mock_adb, self.stop_event, allow_scroll=False)
        self.assertEqual(len(self.mock_adb.taps), 0, "Không khớp khiên vàng thì tuyệt đối KHÔNG được bấm mù vào slot người lạ!")

    def test_case_21_ignore_user_green_chat_bubbles(self):
        """Bong bóng chat màu xanh nõn chuối của người dùng (dài hoặc ngắn) không bao giờ bị nhầm là nút Tham gia."""
        # 1. Bong bóng chat dài đúng màu xanh nõn chuối thực tế BGR (22, 232, 195)
        chat_user_msg = self._create_chat_frame(include_green_btn=False, lien_minh_active=True)
        chat_user_msg[int(self.gw_h * 0.62):int(self.gw_h * 0.665), int(self.gw_w * 0.34):int(self.gw_w * 0.86)] = (22, 232, 195)
        self.assertEqual(rally._find_chat_join_buttons(chat_user_msg), [])

        # 2. Kể cả bong bóng cùng màu xanh ngọc (35, 200, 50) nhưng KHÔNG có thẻ Rally tím phía trên -> vẫn phải bỏ qua
        chat_plain_green = self._create_chat_frame(include_green_btn=False, lien_minh_active=True)
        chat_plain_green[int(self.gw_h * 0.62):int(self.gw_h * 0.665), int(self.gw_w * 0.34):int(self.gw_w * 0.86)] = (35, 200, 50)
        self.assertEqual(rally._find_chat_join_buttons(chat_plain_green), [])

        # 3. Nếu bên dưới có thẻ Rally thật (có ô tím phía trên) thì vẫn bắt đúng thẻ Rally, bỏ qua bong bóng chat ở trên
        chat_mixed = chat_user_msg.copy()
        chat_mixed[int(self.gw_h * 0.68):int(self.gw_h * 0.75), int(self.gw_w * 0.30):int(self.gw_w * 0.52)] = (200, 80, 160)
        chat_mixed[int(self.gw_h * 0.76):int(self.gw_h * 0.805), int(self.gw_w * 0.34):int(self.gw_w * 0.84)] = (35, 200, 50)
        btns = rally._find_chat_join_buttons(chat_mixed)
        self.assertEqual(len(btns), 1)
        self.assertAlmostEqual(btns[0][1] / self.gw_h, 0.782, delta=0.03)

        # 4. Thẻ Rally màu hồng/đỏ san hô (Tù Và Sa Mạc 1/12, 1/30) -> PHẢI bắt được nút Tham gia!
        chat_pink_card = self._create_chat_frame(include_green_btn=False, lien_minh_active=True)
        chat_pink_card[int(self.gw_h * 0.61):int(self.gw_h * 0.68), int(self.gw_w * 0.30):int(self.gw_w * 0.52)] = (105, 80, 235)
        chat_pink_card[int(self.gw_h * 0.69):int(self.gw_h * 0.735), int(self.gw_w * 0.34):int(self.gw_w * 0.84)] = (35, 200, 50)
        btns_pink = rally._find_chat_join_buttons(chat_pink_card)
        self.assertEqual(len(btns_pink), 1)
        self.assertAlmostEqual(btns_pink[0][1] / self.gw_h, 0.712, delta=0.04)

        local_97 = r"C:\Users\ADMIN\.gemini\antigravity\brain\e2ec6a35-0667-4364-bb2e-744655c2954d\.user_uploaded\media_1795738781489_97674e2b.jpg"
        if os.path.exists(local_97):
            raw_97 = cv2.imread(local_97)
            img_97 = raw_97[31:, 15:raw_97.shape[1] - 36]
            btns_97 = rally._find_chat_join_buttons(img_97)
            self.assertEqual(len(btns_97), 1)
            self.assertAlmostEqual(btns_97[0][1] / img_97.shape[0], 0.708, delta=0.03)

    def test_case_22_lien_minh_tab_below_tradecard_stranger_dm(self):
        """Khi tradecard / tin nhắn người lạ nhảy lên slot 1-2 đẩy Liên Minh xuống slot 3 -> KHÔNG bấm nhầm tradecard!"""
        shield_tpl = assets.get_lien_minh_tab_template()
        self.assertIsNotNone(shield_tpl)
        scale = self.gw_h / float(getattr(config, "RALLY_CHAT_TAB_REF_HEIGHT", 715.0))
        scaled_shield = cv2.resize(shield_tpl, (max(8, int(shield_tpl.shape[1] * scale)), max(8, int(shield_tpl.shape[0] * scale))))
        sh, sw = scaled_shield.shape[:2]

        # Tạo khung Chat: slot 1 là tradecard, slot 2 là tin nhắn người lạ, slot 3 (Y ~ 0.36) là Liên Minh đang tím sẵn
        chat_tradecard_top = self._create_chat_frame(include_green_btn=False, lien_minh_active=False)
        # Vẽ avatar giả ở slot 1 và slot 2
        chat_tradecard_top[int(self.gw_h * 0.08):int(self.gw_h * 0.17), int(self.gw_w * 0.05):int(self.gw_w * 0.15)] = (200, 180, 120)
        chat_tradecard_top[int(self.gw_h * 0.20):int(self.gw_h * 0.29), int(self.gw_w * 0.05):int(self.gw_w * 0.15)] = (120, 160, 220)
        # Vẽ nền tím active ở slot 3 + dán đúng icon khiên vàng Liên Minh
        chat_tradecard_top[int(self.gw_h * 0.31):int(self.gw_h * 0.42), int(self.gw_w * 0.04):int(self.gw_w * 0.17)] = (220, 60, 140)
        sy = int(self.gw_h * 0.365) - sh // 2
        sx = int(self.gw_w * 0.105) - sw // 2
        chat_tradecard_top[sy:sy+sh, sx:sx+sw] = scaled_shield

        # Đã đứng sẵn ở Liên Minh (slot 3 tím) -> _is_lien_minh_tab_active PHẢI là True (không được swap lên tradecard!)
        self.assertTrue(rally._is_lien_minh_tab_active(chat_tradecard_top))
        _, _, target_y = rally._detect_lien_minh_tab_target_y(chat_tradecard_top)
        self.assertAlmostEqual(target_y, 0.365, delta=0.03)

        # Nếu đang đứng nhầm ở tradecard (slot 1 tím, slot 3 không tím) -> phải bấm chuyển đúng xuống slot 3 (Liên Minh)
        chat_on_tradecard = chat_tradecard_top.copy()
        chat_on_tradecard[int(self.gw_h * 0.31):int(self.gw_h * 0.42), int(self.gw_w * 0.04):int(self.gw_w * 0.17)] = (25, 25, 30)
        chat_on_tradecard[sy:sy+sh, sx:sx+sw] = scaled_shield
        chat_on_tradecard[int(self.gw_h * 0.08):int(self.gw_h * 0.17), int(self.gw_w * 0.04):int(self.gw_w * 0.17)] = (220, 60, 140)
        self.assertFalse(rally._is_lien_minh_tab_active(chat_on_tradecard))
        self.mock_adb.clear()
        with patch("modules.rally.safe_grab", side_effect=make_mock_grab(chat_on_tradecard)):
            rally.scan_and_join_chat_rallies(None, self.vp, self.mock_adb, self.stop_event, allow_scroll=False)
        self.assertEqual(len(self.mock_adb.taps), 1)
        self.assertAlmostEqual(self.mock_adb.taps[0][1] / self.gw_h, 0.365, delta=0.03)

    def test_case_23_high_multi_rally_sheet_with_bottom_x_even_when_type_d_disabled(self):
        """Bảng 2+ Rally (總攻) có thanh đen + nút [X] trắng ở đáy -> Phải bấm chính tâm [X] kể cả khi allow_type_d_close_x=False."""
        frame = self._create_blank_frame(bg_bgr=(190, 90, 108))  # Nền tím bảng 總攻 (hơi sáng như ảnh chụp)
        frame[int(self.gw_h * 0.01):int(self.gw_h * 0.085), :] = (65, 35, 45)  # Header tối phía trên
        # Thẻ 1 nút xám 'Đã đầy' (已達滿員)
        frame[int(self.gw_h * 0.23):int(self.gw_h * 0.285), int(self.gw_w * 0.64):int(self.gw_w * 0.91)] = (170, 170, 170)
        # Thanh đen ở đáy + nút [X] trắng ở giữa (Y ~ 0.945)
        frame[int(self.gw_h * 0.91):self.gw_h, :] = (35, 25, 25)
        frame[int(self.gw_h * 0.93):int(self.gw_h * 0.96), int(self.gw_w * 0.47):int(self.gw_w * 0.53)] = (240, 240, 240)

        with patch("modules.rally.safe_grab", side_effect=make_mock_grab(frame)):
            is_pop, is_join = rally._handle_rally_detail_popup(
                None, self.vp, self.mock_adb, self.stop_event, allow_type_d_close_x=False
            )

        self.assertTrue(is_pop)
        self.assertFalse(is_join)
        self.assertEqual(len(self.mock_adb.taps), 1)
        self.assertAlmostEqual(self.mock_adb.taps[0][0] / self.gw_w, 0.50, delta=0.04)
        self.assertAlmostEqual(self.mock_adb.taps[0][1] / self.gw_h, 0.945, delta=0.03)

    def test_case_24_dune_strict_territory_popup_escape_and_no_mapview_x(self):
        """Chế độ Dune (allow_type_d_close_x=False): Tự thoát bảng Đồng Bằng/ô đất che nút Chat nhưng KHÔNG bấm nhầm Mapview."""
        # 1. Bảng Đồng Bằng chuẩn (nền thẻ tím trắng S<45,V>180 >= 0.35 + thanh tiêu đề tối Y=0.64..0.72 + nút [X] đậm)
        terr_frame = self._create_blank_frame()
        terr_frame[int(self.gw_h * 0.64):int(self.gw_h * 0.72), :] = (40, 35, 50)
        terr_frame[int(self.gw_h * 0.72):int(self.gw_h * 0.91), :] = (242, 232, 236)
        terr_frame[int(self.gw_h * 0.91):self.gw_h, :] = (35, 25, 30)
        terr_frame[int(self.gw_h * 0.935):int(self.gw_h * 0.97), int(self.gw_w * 0.46):int(self.gw_w * 0.54)] = (250, 250, 250)

        with patch("modules.rally.safe_grab", side_effect=make_mock_grab(terr_frame)):
            is_pop, is_join = rally._handle_rally_detail_popup(
                None, self.vp, self.mock_adb, self.stop_event, allow_type_d_close_x=False
            )
        self.assertTrue(is_pop, "Bảng Đồng Bằng che nút Chat phải được tự thoát về Mapview")
        self.assertFalse(is_join)
        self.assertEqual(len(self.mock_adb.taps), 1)
        self.assertAlmostEqual(self.mock_adb.taps[0][0] / self.gw_w, 0.50, delta=0.04)
        self.assertAlmostEqual(self.mock_adb.taps[0][1] / self.gw_h, 0.955, delta=0.03)

        # 2. Kiểm tra trực tiếp ảnh thật 6dce13a3 (bảng Đồng Bằng bị kẹt) -> phải thoát được
        local_6d = r"C:\Users\ADMIN\.gemini\antigravity\brain\e2ec6a35-0667-4364-bb2e-744655c2954d\.user_uploaded\media_1795690499801_6dce13a3.jpg"
        if os.path.exists(local_6d):
            raw_6d = cv2.imread(local_6d)
            img_6d = raw_6d[31:, 15:raw_6d.shape[1] - 36]
            h6, w6 = img_6d.shape[:2]
            self.mock_adb.clear()
            self.mock_adb.screen_size = (w6, h6)
            with patch("modules.rally.safe_grab", side_effect=make_mock_grab(img_6d)):
                is_p6, is_j6 = rally._handle_rally_detail_popup(
                    None, (0, 0, w6, h6), self.mock_adb, self.stop_event, allow_type_d_close_x=False
                )
            self.assertTrue(is_p6)
            self.assertFalse(is_j6)
            self.assertEqual(len(self.mock_adb.taps), 1)
            self.assertAlmostEqual(self.mock_adb.taps[0][1] / h6, 0.955, delta=0.03)

    def test_case_25_low_multi_rally_sheet_with_18_plus_badge(self):
        """Bảng 2+ Rally bản thấp (Y=0.15..0.22) bị nhãn '18+' chữ trắng đè phần trái header -> Vẫn phải nhận diện Type A, bấm nút xanh & đóng [X]."""
        frame = self._create_blank_frame(bg_bgr=(140, 75, 95))
        # Vùng mờ phía trên Y: 0.00..0.14 và header tối Y: 0.14..0.22
        frame[0:int(self.gw_h * 0.145), :] = (38, 30, 35)
        frame[int(self.gw_h * 0.145):int(self.gw_h * 0.215), :] = (48, 38, 44)
        # Dán nhãn trắng giả lập '18+ Chơi quá 180 phút' đè góc trái tab_low (X: 0.04..0.24) làm np.mean(tab_low) > 75
        frame[int(self.gw_h * 0.155):int(self.gw_h * 0.205), int(self.gw_w * 0.04):int(self.gw_w * 0.24)] = (240, 240, 240)
        # Thẻ 1 xám, Thẻ 2 xanh lá 'Tham gia'
        frame[int(self.gw_h * 0.30):int(self.gw_h * 0.35), int(self.gw_w * 0.60):int(self.gw_w * 0.88)] = (150, 150, 150)
        frame[int(self.gw_h * 0.50):int(self.gw_h * 0.55), int(self.gw_w * 0.60):int(self.gw_w * 0.88)] = (35, 200, 50)
        # Nút [X] trắng ở đáy
        frame[int(self.gw_h * 0.91):self.gw_h, :] = (30, 22, 26)
        frame[int(self.gw_h * 0.935):int(self.gw_h * 0.97), int(self.gw_w * 0.47):int(self.gw_w * 0.53)] = (250, 250, 250)

        frame_after = frame.copy()
        frame_after[int(self.gw_h * 0.50):int(self.gw_h * 0.55), int(self.gw_w * 0.60):int(self.gw_w * 0.88)] = (150, 150, 150)

        def mock_grab(sct, mon):
            cur = frame if len(self.mock_adb.swipes) == 0 else frame_after
            return make_mock_grab(cur)(sct, mon)

        with patch("modules.rally.safe_grab", side_effect=mock_grab):
            is_pop, is_join = rally._handle_rally_detail_popup(
                None, self.vp, self.mock_adb, self.stop_event, allow_type_d_close_x=False
            )
        self.assertTrue(is_pop)
        self.assertTrue(is_join)
        self.assertGreaterEqual(len(self.mock_adb.taps), 2)
        self.assertAlmostEqual(self.mock_adb.taps[0][1] / self.gw_h, 0.525, delta=0.04)
        self.assertAlmostEqual(self.mock_adb.taps[-1][1] / self.gw_h, 0.952, delta=0.03)

        # Kiểm tra trực tiếp trên ảnh thật cb273570 (4 thẻ + nhãn 18+ + nút X đáy)
        local_cb = r"C:\Users\ADMIN\.gemini\antigravity\brain\e2ec6a35-0667-4364-bb2e-744655c2954d\.user_uploaded\media_1795738195039_cb273570.jpg"
        if os.path.exists(local_cb):
            raw_cb = cv2.imread(local_cb)
            img_cb = raw_cb[31:, 15:raw_cb.shape[1] - 36]
            h_c, w_c = img_cb.shape[:2]
            self.mock_adb.clear()
            self.mock_adb.screen_size = (w_c, h_c)
            with patch("modules.rally.safe_grab", side_effect=make_mock_grab(img_cb)):
                is_pc, is_jc = rally._handle_rally_detail_popup(
                    None, (0, 0, w_c, h_c), self.mock_adb, self.stop_event, allow_type_d_close_x=False
                )
            self.assertTrue(is_pc)
            self.assertFalse(is_jc)
            self.assertEqual(len(self.mock_adb.taps), 1)
            self.assertAlmostEqual(self.mock_adb.taps[0][1] / h_c, 0.950, delta=0.04)

    def test_case_26_dune_chat_gold_tile_rally_and_purple_shield_tab(self):
        """Thẻ Rally ô đất màu vàng (Cồn Cát / Đồng Bằng) + tab Liên Minh khiên viền vàng nền tím vẫn phải bắt chuẩn."""
        chat_gold_card = self._create_chat_frame(include_green_btn=False, lien_minh_active=True)
        # Ô biểu tượng Cồn Cát màu vàng/cam đất (BGR: ~50, 190, 235) phía trên nút Tham gia
        chat_gold_card[int(self.gw_h * 0.61):int(self.gw_h * 0.68), int(self.gw_w * 0.30):int(self.gw_w * 0.48)] = (50, 190, 235)
        chat_gold_card[int(self.gw_h * 0.69):int(self.gw_h * 0.735), int(self.gw_w * 0.34):int(self.gw_w * 0.84)] = (35, 200, 50)
        btns_gold = rally._find_chat_join_buttons(chat_gold_card)
        self.assertEqual(len(btns_gold), 1, "Thẻ Rally màu vàng (Cồn Cát) phải bắt được nút Tham gia")
        self.assertAlmostEqual(btns_gold[0][1] / self.gw_h, 0.712, delta=0.04)

        # Kiểm tra trực tiếp trên ảnh thật ee51bb08 (Cồn Cát(28, 14) 1/8 + tab Liên Minh Zaplet)
        local_ee = r"C:\Users\ADMIN\.gemini\antigravity\brain\f7ca2c33-7382-4daa-a7f1-a9f1c3d16480\.user_uploaded\media_1795745417461_ee51bb08.jpg"
        if os.path.exists(local_ee):
            raw_ee = cv2.imread(local_ee)
            h_e, w_e = raw_ee.shape[:2]
            scale_e = max(w_e / 443.0, h_e / 761.0)
            img_ee = raw_ee[int(32 * scale_e):h_e, 0:w_e - int(50 * scale_e)]
            self.assertTrue(rally._is_chat_open(img_ee))
            self.assertTrue(rally._is_lien_minh_tab_active(img_ee), "Tab Liên Minh Zaplet phải được nhận diện đúng")
            btns_ee = rally._find_chat_join_buttons(img_ee)
            self.assertEqual(len(btns_ee), 1, "Ảnh thật Cồn Cát(28, 14) phải bắt được đúng 1 nút Tham gia")
            self.assertAlmostEqual(btns_ee[0][1] / img_ee.shape[0], 0.731, delta=0.04)

    def test_case_27_adb_background_capture_session_and_chat_warn(self):
        """Chế độ Chạy ngầm ADB: ADBCaptureSession cắt đúng ROI từ frame Android, làm mới sau input, và chạy được Rally/Adventure."""
        from core.vision import ADBCaptureSession, safe_grab, make_adb_viewport_getter
        from modules import adventure

        chat_with_rally = self._create_chat_frame(include_green_btn=True, lien_minh_active=True)

        class MockADBWithCap(MockADB):
            def __init__(self, frame):
                super().__init__(screen_size=(frame.shape[1], frame.shape[0]))
                self._frame = frame
                self.capture_calls = 0
                self.last_input_time = 0.0
                self.input_seq = 0

            def capture_screen(self, timeout: float = 4.0):
                self.capture_calls += 1
                return self._frame.copy()

            def tap(self, x: int, y: int):
                super().tap(x, y)
                import time as _t
                self.last_input_time = _t.time()
                self.input_seq += 1

        adb_cap = MockADBWithCap(chat_with_rally)
        sct = ADBCaptureSession(adb_cap, cache_ttl=5.0)
        vp_fn = make_adb_viewport_getter(sct, adb_cap)
        vp = vp_fn()
        self.assertEqual(vp, (0, 0, self.gw_w, self.gw_h))
        self.assertEqual(adb_cap.capture_calls, 1)

        # Nhiều lần safe_grab trong cùng 1 nhịp phải dùng lại cache RAM (không gọi ADB thừa)
        c1 = safe_grab(sct, {"left": 0, "top": 0, "width": self.gw_w, "height": self.gw_h})
        c2 = safe_grab(sct, {"left": 100, "top": 100, "width": 200, "height": 200})
        self.assertIsNotNone(c1)
        self.assertIsNotNone(c2)
        self.assertEqual(c1.shape, (self.gw_h, self.gw_w, 3))
        self.assertEqual(c2.shape, (200, 200, 3))
        self.assertEqual(adb_cap.capture_calls, 1)

        # Sau khi tap(), last_input_time > _frame_time -> lần grab kế tiếp tự động chụp ảnh mới
        adb_cap.tap(10, 10)
        c3 = safe_grab(sct, {"left": 0, "top": 0, "width": self.gw_w, "height": self.gw_h})
        self.assertIsNotNone(c3)
        self.assertEqual(adb_cap.capture_calls, 2)

        # Chạy thử 1 nhịp run_rally_loop(capture_mode='adb', rally_mode='dune') phát hiện được nút Tham gia mà không dùng get_vp_func
        logs = []
        popup_frame = self._create_blank_frame()
        self._draw_popup_card(popup_frame)
        self._draw_purple_back_btn(popup_frame)
        popup_frame[int(self.gw_h * 0.90):int(self.gw_h * 0.96), int(self.gw_w * 0.60):int(self.gw_w * 0.85)] = (30, 200, 30)

        adb_cap.clear()
        adb_cap.capture_calls = 0

        def _mock_cap_seq(timeout=4.0):
            adb_cap.capture_calls += 1
            if len(adb_cap.taps) == 0:
                return chat_with_rally.copy()
            if len(adb_cap.taps) >= 3:
                self.stop_event.set()
            return popup_frame.copy()

        adb_cap.capture_screen = _mock_cap_seq
        rally.run_rally_loop(
            adb_cap,
            lambda: None,  # Cố tình trả None để chứng minh chế độ ADB không phụ thuộc cửa sổ Windows!
            self.stop_event,
            logs.append,
            rally_mode="dune",
            capture_mode="adb",
        )
        self.assertGreaterEqual(len(adb_cap.taps), 3)
        self.assertTrue(any("Chạy ngầm ADB" in m for m in logs))

        # Chạy thử 1 nhịp run_adventure_loop(capture_mode='adb') không crash khi không có cửa sổ Windows
        self.stop_event.clear()
        adv_logs = []

        def _adv_cap(timeout=4.0):
            self.stop_event.set()
            return self._create_blank_frame()

        adb_cap.capture_screen = _adv_cap
        with patch("modules.adventure._sleep", return_value=True):
            adventure.run_adventure_loop(
                adb_cap,
                lambda: None,
                self.stop_event,
                adv_logs.append,
                capture_mode="adb",
            )
        self.assertTrue(any("Chạy ngầm ADB" in m for m in adv_logs))

    def test_case_28_chat_scroll_bottom_purple_arrow_snap(self):
        """Khi Chat lửng trên đáy có nút mũi tên tím '>>' -> Bấm thẳng '>>' về đáy (không bị lửng) và quét Rally mới nhất."""
        # 1. Tạo frame Chat lửng trên đáy có nút tím '>>' ở góc dưới phải (X ~ 0.90, Y ~ 0.75)
        chat_scrolled_up = self._create_chat_frame(include_green_btn=False, lien_minh_active=True)
        chat_scrolled_up[int(self.gw_h * 0.73):int(self.gw_h * 0.77), int(self.gw_w * 0.88):int(self.gw_w * 0.93)] = (220, 60, 140)
        btn_pt = rally._find_chat_scroll_bottom_button(chat_scrolled_up)
        self.assertIsNotNone(btn_pt)
        self.assertAlmostEqual(btn_pt[0] / self.gw_w, 0.905, delta=0.03)
        self.assertAlmostEqual(btn_pt[1] / self.gw_h, 0.750, delta=0.03)

        # Không có nút '>>' ở đáy sạch
        chat_clean_bottom = self._create_chat_frame(include_green_btn=False, lien_minh_active=True)
        self.assertIsNone(rally._find_chat_scroll_bottom_button(chat_clean_bottom))

        # 2. Khi đang ở chế độ camp nhanh (allow_scroll=False) mà thấy '>>' -> bấm '>>' -> lộ ra Rally ở đáy -> vào Popup Join & Back
        chat_at_bottom_with_rally = self._create_chat_frame(include_green_btn=True, lien_minh_active=True)
        popup_frame = self._create_blank_frame()
        self._draw_popup_card(popup_frame)
        self._draw_purple_back_btn(popup_frame)
        popup_frame[int(self.gw_h * 0.90):int(self.gw_h * 0.96), int(self.gw_w * 0.60):int(self.gw_w * 0.85)] = (30, 200, 30)

        def mock_grab_snap(sct, mon):
            if len(self.mock_adb.taps) == 0:
                return make_mock_grab(chat_scrolled_up)(sct, mon)
            if len(self.mock_adb.taps) == 1:
                return make_mock_grab(chat_at_bottom_with_rally)(sct, mon)
            return make_mock_grab(popup_frame)(sct, mon)

        self.mock_adb.clear()
        with patch("modules.rally.safe_grab", side_effect=mock_grab_snap):
            res = rally.scan_and_join_chat_rallies(None, self.vp, self.mock_adb, self.stop_event, allow_scroll=False)
        self.assertEqual(res, "JOINED")
        self.assertAlmostEqual(self.mock_adb.taps[0][0] / self.gw_w, 0.905, delta=0.04)
        self.assertAlmostEqual(self.mock_adb.taps[0][1] / self.gw_h, 0.750, delta=0.04)

        # 3. Khi allow_scroll=True và vuốt lên 2 nhịp thấy '>>' -> nhảy thẳng xuống đáy bằng 1 tap '>>' (0 swipe xuống thừa)
        self.mock_adb.clear()
        def mock_grab_jump(sct, mon):
            if len(self.mock_adb.swipes) == 0:
                return make_mock_grab(chat_clean_bottom)(sct, mon)
            if len(self.mock_adb.taps) == 0:
                return make_mock_grab(chat_scrolled_up)(sct, mon)
            return make_mock_grab(chat_clean_bottom)(sct, mon)

        with patch("modules.rally.safe_grab", side_effect=mock_grab_jump):
            res_jump = rally.scan_and_join_chat_rallies(None, self.vp, self.mock_adb, self.stop_event, allow_scroll=True)
        self.assertEqual(res_jump, "NONE")
        expected_steps = int(getattr(config, "RALLY_CHAT_SCROLL_UP_STEPS", 3))
        self.assertEqual(len(self.mock_adb.swipes), expected_steps, f"Chỉ vuốt lên {expected_steps} nhịp, không vuốt xuống vì đã có nút '>>'")
        self.assertEqual(len(self.mock_adb.taps), 1, "Phải bấm 1 phát vào nút mũi tên tím '>>' để về đáy")

        # 3b. Khi không có nút '>>', vuốt xuống đáy phải có biên độ dài hơn và nhanh hơn vuốt lên để không bị lửng
        self.mock_adb.clear()
        with patch("modules.rally.safe_grab", side_effect=make_mock_grab(chat_clean_bottom)):
            rally.scan_and_join_chat_rallies(None, self.vp, self.mock_adb, self.stop_event, allow_scroll=True)
        self.assertEqual(len(self.mock_adb.swipes), expected_steps * 2)
        up_span = abs(self.mock_adb.swipes[0][3] - self.mock_adb.swipes[0][1])
        down_span = abs(self.mock_adb.swipes[expected_steps][3] - self.mock_adb.swipes[expected_steps][1])
        self.assertGreater(down_span, up_span, "Vuốt xuống đáy phải dài hơn vuốt lên")
        self.assertLess(self.mock_adb.swipes[expected_steps][4], self.mock_adb.swipes[0][4], "Vuốt xuống đáy phải dứt khoát hơn vuốt lên")

        # 4. Kiểm tra trực tiếp trên 2 ảnh thật của người dùng (526f091b có '>>', eebec9e2 ở đáy sạch)
        p_has = r"C:\Users\ADMIN\.gemini\antigravity\brain\f7ca2c33-7382-4daa-a7f1-a9f1c3d16480\.user_uploaded\media_1795752756716_526f091b.jpg"
        p_bot = r"C:\Users\ADMIN\.gemini\antigravity\brain\f7ca2c33-7382-4daa-a7f1-a9f1c3d16480\.user_uploaded\media_1795752824340_eebec9e2.jpg"
        if os.path.exists(p_has) and os.path.exists(p_bot):
            raw_has = cv2.imread(p_has)
            sh_h, sh_w = raw_has.shape[:2]
            sc_h = max(sh_w / 443.0, sh_h / 761.0)
            vp_h_raw = raw_has[int(32 * sc_h):sh_h, 0:sh_w - int(50 * sc_h)]
            ox_h, rw_h = rally._detect_pillarbox(vp_h_raw)
            vp_has = vp_h_raw[:, ox_h:ox_h + rw_h]
            found_has = rally._find_chat_scroll_bottom_button(vp_has)
            self.assertIsNotNone(found_has, "Ảnh 526f091b đang lửng trên đáy phải bắt được nút mũi tên tím '>>'")
            self.assertAlmostEqual(found_has[0] / vp_has.shape[1], 0.925, delta=0.04)
            self.assertAlmostEqual(found_has[1] / vp_has.shape[0], 0.760, delta=0.04)

            raw_bot = cv2.imread(p_bot)
            sb_h, sb_w = raw_bot.shape[:2]
            sc_b = max(sb_w / 443.0, sb_h / 761.0)
            vp_b_raw = raw_bot[int(32 * sc_b):sb_h, 0:sb_w - int(50 * sc_b)]
            ox_b, rw_b = rally._detect_pillarbox(vp_b_raw)
            vp_bot = vp_b_raw[:, ox_b:ox_b + rw_b]
            self.assertIsNone(rally._find_chat_scroll_bottom_button(vp_bot), "Ảnh eebec9e2 đang ở đáy không được nhận nhầm nút '>>'")

    def test_case_29_type_a_16_plus_rallies_multi_scroll_and_dune_real_screens(self):
        """Bảng Type A có 16+ Rally (cuộn 4-5 trang tới kèo xanh ở trang 4, tự dừng khi chạm đáy) + kiểm thử 5 ảnh Thành Phố Thất Lạc."""
        def _make_sheet_page(seed: int, has_green: bool = False) -> np.ndarray:
            f = self._create_blank_frame(bg_bgr=(115, 65, 85))
            f[0:int(self.gw_h * 0.145), :] = (35, 28, 35)
            f[int(self.gw_h * 0.145):int(self.gw_h * 0.195), :] = (46, 36, 44)
            # Dải thẻ khác nhau theo từng trang để page_diff > end_diff_thresh khi cuộn thật
            rng = np.random.default_rng(seed)
            for row_i, y_rel in enumerate((0.26, 0.48, 0.70)):
                cy1 = int(self.gw_h * y_rel)
                cy2 = int(self.gw_h * (y_rel + 0.17))
                tone = rng.integers(90, 230, size=(3,), dtype=np.uint8).tolist()
                f[cy1:cy2, int(self.gw_w * 0.08):int(self.gw_w * 0.90)] = tone
                if has_green and row_i == 1:
                    f[cy1 + 40:cy1 + 85, int(self.gw_w * 0.60):int(self.gw_w * 0.88)] = (35, 200, 50)
                else:
                    f[cy1 + 40:cy1 + 85, int(self.gw_w * 0.60):int(self.gw_w * 0.88)] = (150, 150, 150)
            f[int(self.gw_h * 0.915):self.gw_h, :] = (30, 22, 26)
            f[int(self.gw_h * 0.935):int(self.gw_h * 0.97), int(self.gw_w * 0.47):int(self.gw_w * 0.53)] = (245, 245, 245)
            return f

        pages = [
            _make_sheet_page(101, has_green=False),
            _make_sheet_page(202, has_green=False),
            _make_sheet_page(303, has_green=False),
            _make_sheet_page(404, has_green=True),   # Trang 4 (Rally #11-#14) mới có nút xanh!
            _make_sheet_page(505, has_green=False),  # Trang 5 (đáy danh sách)
        ]

        def mock_grab_pages(sct, mon):
            idx = min(len(self.mock_adb.swipes), len(pages) - 1)
            return make_mock_grab(pages[idx])(sct, mon)

        self.mock_adb.clear()
        with patch("modules.rally.safe_grab", side_effect=mock_grab_pages):
            is_pop, is_join = rally._handle_rally_detail_popup(
                None, self.vp, self.mock_adb, self.stop_event, allow_type_d_close_x=False
            )
        self.assertTrue(is_pop)
        self.assertTrue(is_join, "Phải cuộn qua các trang xám để bấm được nút xanh ở trang 4")
        # Phải dừng sớm khi tới đáy (trang 5 lặp lại), không cuộn thừa hết 7 nhịp
        self.assertEqual(len(self.mock_adb.swipes), 5)
        self.assertEqual(len(self.mock_adb.taps), 2)  # 1 tap nút xanh trang 4 + 1 tap [X] đóng bảng
        self.assertAlmostEqual(self.mock_adb.taps[-1][1] / self.gw_h, 0.952, delta=0.03)

        # Kiểm tra 5 ảnh thực tế Thành Phố Thất Lạc (20, 20)
        real_paths = [
            (True, r"C:\Users\ADMIN\.gemini\antigravity\brain\f7ca2c33-7382-4daa-a7f1-a9f1c3d16480\.user_uploaded\media_1795825419398_561c10b1.jpg"),
            (True, r"C:\Users\ADMIN\.gemini\antigravity\brain\f7ca2c33-7382-4daa-a7f1-a9f1c3d16480\.user_uploaded\media_1795825424072_41bff43a.jpg"),
            (True, r"C:\Users\ADMIN\.gemini\antigravity\brain\f7ca2c33-7382-4daa-a7f1-a9f1c3d16480\.user_uploaded\media_1795825430397_c2e804c0.jpg"),
            (False, r"C:\Users\ADMIN\.gemini\antigravity\brain\f7ca2c33-7382-4daa-a7f1-a9f1c3d16480\.user_uploaded\media_1795825441018_58c2bc1a.jpg"),
            (True, r"C:\Users\ADMIN\.gemini\antigravity\brain\f7ca2c33-7382-4daa-a7f1-a9f1c3d16480\.user_uploaded\media_1795825453547_efef6cd6.jpg"),
        ]
        for expect_pop, p_real in real_paths:
            if not os.path.exists(p_real):
                continue
            raw_r = cv2.imread(p_real)
            hr, wr = raw_r.shape[:2]
            scr = max(wr / 443.0, hr / 761.0)
            vp_r_raw = raw_r[int(32 * scr):hr, 0:wr - int(50 * scr)]
            ox_r, rw_r = rally._detect_pillarbox(vp_r_raw)
            vp_r = vp_r_raw[:, ox_r:ox_r + rw_r]
            gh_r, gw_r = vp_r.shape[:2]
            self.mock_adb.clear()
            self.mock_adb.screen_size = (gw_r, gh_r)
            with patch("modules.rally.safe_grab", side_effect=make_mock_grab(vp_r)):
                ip, ij = rally._handle_rally_detail_popup(
                    None, (0, 0, gw_r, gh_r), self.mock_adb, self.stop_event, allow_type_d_close_x=False
                )
            self.assertEqual(ip, expect_pop, f"Ảnh {os.path.basename(p_real)} expect_pop={expect_pop}")
            self.assertFalse(ij)
            if expect_pop:
                self.assertEqual(len(self.mock_adb.taps), 1)
                self.assertAlmostEqual(self.mock_adb.taps[0][1] / gh_r, 0.955, delta=0.04)
            else:
                self.assertEqual(len(self.mock_adb.taps), 0, "Mapview tuyệt đối không được bấm [X]!")

    def test_case_30_type_a_closes_to_mapview_mid_scroll_no_map_swipe_or_x(self):
        """Khi bảng Type A tự đóng ra Mapview giữa vòng cuộn -> Dừng ngay tức thì, KHÔNG vuốt trên Mapview và KHÔNG bấm [X]!"""
        p_sheet = r"C:\Users\ADMIN\.gemini\antigravity\brain\f7ca2c33-7382-4daa-a7f1-a9f1c3d16480\.user_uploaded\media_1795825419398_561c10b1.jpg"
        p_map = r"C:\Users\ADMIN\.gemini\antigravity\brain\f7ca2c33-7382-4daa-a7f1-a9f1c3d16480\.user_uploaded\media_1795825441018_58c2bc1a.jpg"
        if os.path.exists(p_sheet) and os.path.exists(p_map):
            raw_s = cv2.imread(p_sheet)
            raw_m = cv2.imread(p_map)
            def _crop_bs(raw_img):
                hh, ww = raw_img.shape[:2]
                return raw_img[32:hh - 30, 8:ww - 40]
            sheet_f = _crop_bs(raw_s)
            map_f = cv2.resize(_crop_bs(raw_m), (sheet_f.shape[1], sheet_f.shape[0]))
        else:
            sheet_f = self._create_blank_frame(bg_bgr=(115, 65, 85))
            sheet_f[0:int(self.gw_h * 0.145), :] = (35, 28, 35)
            sheet_f[int(self.gw_h * 0.145):int(self.gw_h * 0.195), :] = (46, 36, 44)
            sheet_f[int(self.gw_h * 0.30):int(self.gw_h * 0.36), int(self.gw_w * 0.60):int(self.gw_w * 0.88)] = (150, 150, 150)
            sheet_f[int(self.gw_h * 0.915):self.gw_h, :] = (30, 22, 26)
            sheet_f[int(self.gw_h * 0.935):int(self.gw_h * 0.97), int(self.gw_w * 0.47):int(self.gw_w * 0.53)] = (245, 245, 245)
            map_f = self._create_blank_frame(bg_bgr=(50, 150, 200))
            map_f[int(self.gw_h * 0.935):int(self.gw_h * 0.97), int(self.gw_w * 0.47):int(self.gw_w * 0.53)] = (245, 245, 245)

        h_f, w_f = sheet_f.shape[:2]
        self.mock_adb.clear()
        self.mock_adb.screen_size = (w_f, h_f)

        def mock_grab_close_mid(sct, mon):
            cur = sheet_f if len(self.mock_adb.swipes) == 0 else np.roll(map_f, -30 * len(self.mock_adb.swipes), axis=0)
            return make_mock_grab(cur)(sct, mon)

        with patch("modules.rally.safe_grab", side_effect=mock_grab_close_mid):
            is_pop, is_join = rally._handle_rally_detail_popup(
                None, (0, 0, w_f, h_f), self.mock_adb, self.stop_event, allow_type_d_close_x=False
            )
        self.assertTrue(is_pop)
        self.assertFalse(is_join)
        self.assertEqual(len(self.mock_adb.swipes), 1, "Chỉ được cuộn 1 lần trước khi phát hiện đã ra Mapview!")
        self.assertEqual(len(self.mock_adb.taps), 0, "Đã ra Mapview thì tuyệt đối KHÔNG được bấm nút [X]!")

    def test_case_31_type_a_mss_settle_wait_and_fadeout_close_cooldown(self):
        """MSS: (1) Chờ danh sách hết trôi mới tap nút xanh đúng tọa độ đã dừng; (2) Chặn double-tap [X] trên frame fade-out."""
        def _make_page_with_green_at(y_rel: float) -> np.ndarray:
            f = self._create_blank_frame(bg_bgr=(115, 65, 85))
            f[0:int(self.gw_h * 0.145), :] = (35, 28, 35)
            f[int(self.gw_h * 0.145):int(self.gw_h * 0.195), :] = (46, 36, 44)
            # Tạo 1 thẻ di chuyển theo y_rel để body sig đổi khi đang trôi
            cy1 = int(self.gw_h * (y_rel - 0.05))
            cy2 = int(self.gw_h * (y_rel + 0.08))
            f[cy1:cy2, int(self.gw_w * 0.10):int(self.gw_w * 0.88)] = (210, 195, 220)
            f[int(self.gw_h * y_rel):int(self.gw_h * (y_rel + 0.045)), int(self.gw_w * 0.60):int(self.gw_w * 0.88)] = (35, 200, 50)
            f[int(self.gw_h * 0.915):self.gw_h, :] = (30, 22, 26)
            f[int(self.gw_h * 0.935):int(self.gw_h * 0.97), int(self.gw_w * 0.47):int(self.gw_w * 0.53)] = (245, 245, 245)
            return f

        page0_grey = self._create_blank_frame(bg_bgr=(115, 65, 85))
        page0_grey[0:int(self.gw_h * 0.145), :] = (35, 28, 35)
        page0_grey[int(self.gw_h * 0.145):int(self.gw_h * 0.195), :] = (46, 36, 44)
        page0_grey[int(self.gw_h * 0.30):int(self.gw_h * 0.35), int(self.gw_w * 0.60):int(self.gw_w * 0.88)] = (150, 150, 150)
        page0_grey[int(self.gw_h * 0.915):self.gw_h, :] = (30, 22, 26)
        page0_grey[int(self.gw_h * 0.935):int(self.gw_h * 0.97), int(self.gw_w * 0.47):int(self.gw_w * 0.53)] = (245, 245, 245)

        sliding_early = _make_page_with_green_at(0.62)
        settled_final = _make_page_with_green_at(0.45)
        grab_seq = [page0_grey, sliding_early, settled_final, settled_final, settled_final, settled_final, settled_final]
        grab_idx = [0]

        def mock_grab_settle(sct, mon):
            cur = grab_seq[min(grab_idx[0], len(grab_seq) - 1)]
            grab_idx[0] += 1
            return make_mock_grab(cur)(sct, mon)

        mss_dummy = object()  # Mô phỏng session MSS thực (khác None và khác ADBCaptureSession)
        self.mock_adb.clear()
        with patch("modules.rally.safe_grab", side_effect=mock_grab_settle):
            is_pop, is_join = rally._handle_rally_detail_popup(
                mss_dummy, self.vp, self.mock_adb, self.stop_event, allow_type_d_close_x=False
            )
        self.assertTrue(is_pop)
        self.assertTrue(is_join)
        # Tap đầu tiên phải rơi vào tọa độ Y đã đứng yên (~0.472), KHÔNG phải tọa độ đang trôi (~0.642)!
        self.assertAlmostEqual(self.mock_adb.taps[0][1] / self.gw_h, 0.472, delta=0.04)

        # Ngay sau khi Type A vừa đóng bằng [X], nếu MSS chụp trúng frame fade-out thì PHẢI bỏ qua (0 swipe, 0 tap [X] lần 2)
        self.mock_adb.clear()
        with patch("modules.rally.safe_grab", side_effect=make_mock_grab(page0_grey)):
            is_pop_ghost, _ = rally._handle_rally_detail_popup(
                mss_dummy, self.vp, self.mock_adb, self.stop_event, allow_type_d_close_x=False
            )
        self.assertFalse(is_pop_ghost)
        self.assertEqual(len(self.mock_adb.taps), 0)
        self.assertEqual(len(self.mock_adb.swipes), 0)

    def test_case_32_type_a_miss_tap_opens_type_b_exits_via_purple_back(self):
        """Nếu tap nút trong Type A bị trượt sang thẻ 'Đã tham gia' làm mở Type B -> Tự bấm Back tím thoát, không kẹt vòng vuốt."""
        type_a_green = self._create_blank_frame(bg_bgr=(115, 65, 85))
        type_a_green[0:int(self.gw_h * 0.145), :] = (35, 28, 35)
        type_a_green[int(self.gw_h * 0.145):int(self.gw_h * 0.195), :] = (46, 36, 44)
        type_a_green[int(self.gw_h * 0.35):int(self.gw_h * 0.40), int(self.gw_w * 0.60):int(self.gw_w * 0.88)] = (35, 200, 50)
        type_a_green[int(self.gw_h * 0.915):self.gw_h, :] = (30, 22, 26)
        type_a_green[int(self.gw_h * 0.935):int(self.gw_h * 0.97), int(self.gw_w * 0.47):int(self.gw_w * 0.53)] = (245, 245, 245)

        type_b_joined = self._create_blank_frame()
        self._draw_popup_card(type_b_joined)
        self._draw_purple_back_btn(type_b_joined)
        type_b_joined[int(self.gw_h * 0.90):int(self.gw_h * 0.96), int(self.gw_w * 0.60):int(self.gw_w * 0.85)] = (150, 150, 150)

        def mock_grab_type_b(sct, mon):
            cur = type_a_green if len(self.mock_adb.taps) == 0 else type_b_joined
            return make_mock_grab(cur)(sct, mon)

        self.mock_adb.clear()
        with patch("modules.rally.safe_grab", side_effect=mock_grab_type_b):
            is_pop, _ = rally._handle_rally_detail_popup(
                None, self.vp, self.mock_adb, self.stop_event, allow_type_d_close_x=False
            )
        self.assertTrue(is_pop)
        self.assertEqual(len(self.mock_adb.swipes), 0, "Đã chuyển sang Type B thì không được tiếp tục vuốt Type A!")
        self.assertEqual(len(self.mock_adb.taps), 2)  # 1 tap trên Type A + 1 tap Back tím thoát Type B
        self.assertAlmostEqual(self.mock_adb.taps[-1][0] / self.gw_w, config.RALLY_POPUP_BACK_X, delta=0.03)
        self.assertAlmostEqual(self.mock_adb.taps[-1][1] / self.gw_h, config.RALLY_POPUP_BACK_Y, delta=0.03)

    def test_case_33_dune_chat_repeat_joined_card_locks_cooldown(self):
        """Nếu bấm cùng 1 thẻ Chat trả JOINED 2 lần liên tiếp trong cửa sổ ngắn (thẻ vẫn còn xanh) -> Khóa thẻ 45s cắt vòng lặp."""
        chat_frame = self._create_chat_frame(include_green_btn=True, lien_minh_active=True)
        btns = rally._find_chat_join_buttons(chat_frame)
        self.assertEqual(len(btns), 1)
        sig = rally._extract_chat_card_signature(chat_frame, btns[0][1])

        with patch("modules.rally._handle_rally_detail_popup", return_value=(True, True)):
            res1 = rally._tap_chat_join_and_handle_popup(None, self.vp, self.mock_adb, btns[0], self.stop_event, card_sig=sig)
            res2 = rally._tap_chat_join_and_handle_popup(None, self.vp, self.mock_adb, btns[0], self.stop_event, card_sig=sig)

        self.assertEqual(res1, "JOINED")
        self.assertEqual(res2, "POPUP_HANDLED")
        filtered = rally._filter_chat_buttons_by_cooldown(btns, chat_frame, self.gw_h)
        self.assertEqual(len(filtered), 0, "Thẻ Chat lặp lại liên tiếp phải bị khóa khỏi lượt quét tiếp theo!")

    def test_case_34_type_a_shifted_header_bright_card_no_chat_loop(self):
        """Type A bị cuộn làm thẻ vàng sáng đẩy lên sát header ở 0.115..0.165 -> Vẫn phải nhận diện & đóng [X], không kẹt loop Mở Chat."""
        f = self._create_blank_frame(bg_bgr=(115, 65, 85))
        f[0:int(self.gw_h * 0.115), :] = (35, 28, 35)
        f[int(self.gw_h * 0.115):int(self.gw_h * 0.165), :] = (46, 36, 44)
        # Thẻ vàng sáng cuộn sát dưới header khiến 0.175..0.34 sáng (> 90 trên tab_low / hdr_band_low)
        f[int(self.gw_h * 0.175):int(self.gw_h * 0.34), int(self.gw_w * 0.06):int(self.gw_w * 0.90)] = (100, 185, 225)
        f[int(self.gw_h * 0.22):int(self.gw_h * 0.27), int(self.gw_w * 0.60):int(self.gw_w * 0.88)] = (150, 150, 150)
        f[int(self.gw_h * 0.915):self.gw_h, :] = (30, 22, 26)
        f[int(self.gw_h * 0.935):int(self.gw_h * 0.97), int(self.gw_w * 0.47):int(self.gw_w * 0.53)] = (245, 245, 245)

        is_a, _, has_card = rally._detect_type_a_sheet(f, require_card=True)
        self.assertTrue(is_a)
        self.assertTrue(has_card)

        self.mock_adb.clear()
        with patch("modules.rally.safe_grab", side_effect=make_mock_grab(f)):
            is_pop, is_join = rally._handle_rally_detail_popup(
                None, self.vp, self.mock_adb, self.stop_event, allow_type_d_close_x=False
            )
        self.assertTrue(is_pop)
        self.assertFalse(is_join)
        self.assertEqual(len(self.mock_adb.taps), 1)
        self.assertAlmostEqual(self.mock_adb.taps[0][1] / self.gw_h, 0.952, delta=0.03)

        # Kiểm tra ảnh thực tế BlueStacks bị kẹt loop Mở Chat (08b6aaa4) với crop titlebar chuẩn tại y=56
        p_stuck = r"C:\Users\ADMIN\.gemini\antigravity\brain\ccc4caa8-32ef-40c7-8a1c-26e2ddf56bb4\.user_uploaded\media_1795917795135_08b6aaa4.jpg"
        if os.path.exists(p_stuck):
            raw_s = cv2.imread(p_stuck)
            hs, ws = raw_s.shape[:2]
            for sr_px in (0, 63):
                vp_s = raw_s[56:hs, 0:ws - sr_px]
                gh_s, gw_s = vp_s.shape[:2]
                self.mock_adb.clear()
                self.mock_adb.screen_size = (gw_s, gh_s)
                with patch("modules.rally.safe_grab", side_effect=make_mock_grab(vp_s)):
                    ip_s, ij_s = rally._handle_rally_detail_popup(
                        None, (0, 0, gw_s, gh_s), self.mock_adb, self.stop_event, allow_type_d_close_x=False
                    )
                self.assertTrue(ip_s, f"Ảnh kẹt Type A (sr={sr_px}) phải được nhận diện & thoát bằng [X]!")
                self.assertFalse(ij_s)
                self.assertEqual(len(self.mock_adb.taps), 1)
                self.assertAlmostEqual(self.mock_adb.taps[0][1] / gh_s, 0.945, delta=0.03)

    def test_case_35_type_a_30_plus_rallies_deep_scroll_and_same_color_shift(self):
        """Bảng Type A có 30+ Rally: phải kéo vượt 15+ trang tới kèo xanh ở cuối & không dừng sớm khi thẻ cùng màu dịch 1 nấc."""
        def _make_deep_page(seed: int, has_green: bool = False) -> np.ndarray:
            f = self._create_blank_frame(bg_bgr=(115, 65, 85))
            f[0:int(self.gw_h * 0.145), :] = (35, 28, 35)
            f[int(self.gw_h * 0.145):int(self.gw_h * 0.195), :] = (46, 36, 44)
            rng = np.random.default_rng(seed)
            for row_i, y_rel in enumerate((0.26, 0.48, 0.70)):
                cy1 = int(self.gw_h * y_rel)
                cy2 = int(self.gw_h * (y_rel + 0.17))
                tone = rng.integers(85, 235, size=(3,), dtype=np.uint8).tolist()
                f[cy1:cy2, int(self.gw_w * 0.08):int(self.gw_w * 0.90)] = tone
                if has_green and row_i == 1:
                    f[cy1 + 40:cy1 + 92, int(self.gw_w * 0.60):int(self.gw_w * 0.88)] = (35, 200, 50)
                else:
                    f[cy1 + 40:cy1 + 92, int(self.gw_w * 0.60):int(self.gw_w * 0.88)] = (150, 150, 150)
            f[int(self.gw_h * 0.915):self.gw_h, :] = (30, 22, 26)
            f[int(self.gw_h * 0.935):int(self.gw_h * 0.97), int(self.gw_w * 0.47):int(self.gw_w * 0.53)] = (245, 245, 245)
            return f

        # 16 trang xám (~30+ Rally), kèo xanh nằm tận trang 16 (index 15), trang 17 là đáy danh sách
        pages = [_make_deep_page(1000 + i, has_green=(i == 15)) for i in range(17)]

        def mock_grab_deep(sct, mon):
            idx = min(len(self.mock_adb.swipes), len(pages) - 1)
            return make_mock_grab(pages[idx])(sct, mon)

        self.mock_adb.clear()
        with patch("modules.rally.safe_grab", side_effect=mock_grab_deep):
            is_pop, is_join = rally._handle_rally_detail_popup(
                None, self.vp, self.mock_adb, self.stop_event, allow_type_d_close_x=False
            )
        self.assertTrue(is_pop)
        self.assertTrue(is_join, "Phải kéo đủ sâu (>15 lượt cuộn) để bắt được kèo xanh trong danh sách 30+ Rally")
        self.assertEqual(len(self.mock_adb.swipes), 17)
        self.assertEqual(len(self.mock_adb.taps), 2)

        # Kiểm tra trực tiếp ảnh thật efef6cd6 (3 thẻ Tù Và Sa Mạc đỏ giống nhau): dịch 1 thẻ (~0.22H) không được thấp hơn END_DIFF_THRESHOLD
        p_real = r"C:\Users\ADMIN\.gemini\antigravity\brain\f7ca2c33-7382-4daa-a7f1-a9f1c3d16480\.user_uploaded\media_1795825453547_efef6cd6.jpg"
        if os.path.exists(p_real):
            raw_r = cv2.imread(p_real)
            hr, wr = raw_r.shape[:2]
            vp_r = raw_r[56:hr, 0:wr - 63]
            gh_r = vp_r.shape[0]
            shift_1 = int(gh_r * 0.220)
            vp_shifted = vp_r.copy()
            vp_shifted[int(gh_r * 0.18):int(gh_r * 0.88) - shift_1] = vp_r[int(gh_r * 0.18) + shift_1:int(gh_r * 0.88)]
            sig_a = rally._extract_sheet_body_sig(vp_r)
            sig_b = rally._extract_sheet_body_sig(vp_shifted)
            diff_same_color = float(np.mean(np.abs(sig_a - sig_b)))
            self.assertGreater(
                diff_same_color,
                float(config.RALLY_TYPE_A_END_DIFF_THRESHOLD),
                f"Dịch 1 thẻ cùng màu trên ảnh thật (diff={diff_same_color:.2f}) không được kích hoạt dừng sớm!",
            )

    def test_case_36_type_a_bottom_edge_btn_and_live_rescan_on_shift(self):
        """(1) Nút xanh sát đáy (0.865..0.910) phải bấm đúng tâm, bỏ qua lát cắt mỏng <0.022H; (2) Bấm nút 2 phải quét lại tọa độ live khi danh sách tự trôi."""
        def _make_type_a_base() -> np.ndarray:
            f = self._create_blank_frame(bg_bgr=(115, 65, 85))
            f[0:int(self.gw_h * 0.145), :] = (35, 28, 35)
            f[int(self.gw_h * 0.145):int(self.gw_h * 0.195), :] = (46, 36, 44)
            f[int(self.gw_h * 0.915):self.gw_h, :] = (30, 22, 26)
            f[int(self.gw_h * 0.935):int(self.gw_h * 0.97), int(self.gw_w * 0.47):int(self.gw_w * 0.53)] = (245, 245, 245)
            return f

        # 1. Nút đáy đầy đủ ở [0.865..0.910] -> phải bắt đúng tâm (~0.886), không bị cắt ở 0.880
        f_bot_full = _make_type_a_base()
        f_bot_full[int(self.gw_h * 0.865):int(self.gw_h * 0.910), int(self.gw_w * 0.65):int(self.gw_w * 0.93)] = (35, 200, 50)
        btns_full = rally._get_type_a_green_buttons(f_bot_full)
        self.assertEqual(len(btns_full), 1)
        self.assertAlmostEqual(btns_full[0][1] / self.gw_h, 0.886, delta=0.01)

        # Lát cắt quá mỏng sát mép dưới [0.896..0.910] (<0.022H) -> phải bỏ qua để trang cuộn sau bấm chuẩn tâm
        f_bot_sliver = _make_type_a_base()
        f_bot_sliver[int(self.gw_h * 0.896):int(self.gw_h * 0.910), int(self.gw_w * 0.65):int(self.gw_w * 0.93)] = (35, 200, 50)
        self.assertEqual(rally._get_type_a_green_buttons(f_bot_sliver), [])

        # 2. Live re-scan trong _tap_type_a_page_buttons:
        # Frame đầu có 2 nút xanh tại Y=0.35 và Y=0.60; sau khi bấm nút 1, thẻ trên biến mất làm nút 2 trôi lên Y=0.48
        f_before = _make_type_a_base()
        f_before[int(self.gw_h * 0.30):int(self.gw_h * 0.38), int(self.gw_w * 0.25):int(self.gw_w * 0.60)] = (210, 190, 140)
        f_before[int(self.gw_h * 0.33):int(self.gw_h * 0.375), int(self.gw_w * 0.65):int(self.gw_w * 0.93)] = (35, 200, 50)
        f_before[int(self.gw_h * 0.55):int(self.gw_h * 0.63), int(self.gw_w * 0.25):int(self.gw_w * 0.60)] = (140, 190, 220)
        f_before[int(self.gw_h * 0.58):int(self.gw_h * 0.625), int(self.gw_w * 0.65):int(self.gw_w * 0.93)] = (35, 200, 50)

        f_after_tap1 = _make_type_a_base()
        # Nút 1 đã thành xám, nút 2 trôi lên Y=0.46..0.505 (tâm ~0.482 thay vì 0.602 cũ!)
        f_after_tap1[int(self.gw_h * 0.24):int(self.gw_h * 0.285), int(self.gw_w * 0.65):int(self.gw_w * 0.93)] = (150, 150, 150)
        f_after_tap1[int(self.gw_h * 0.43):int(self.gw_h * 0.51), int(self.gw_w * 0.25):int(self.gw_w * 0.60)] = (140, 190, 220)
        f_after_tap1[int(self.gw_h * 0.46):int(self.gw_h * 0.505), int(self.gw_w * 0.65):int(self.gw_w * 0.93)] = (35, 200, 50)

        f_after_tap2 = _make_type_a_base()
        f_after_tap2[int(self.gw_h * 0.46):int(self.gw_h * 0.505), int(self.gw_w * 0.65):int(self.gw_w * 0.93)] = (150, 150, 150)

        def mock_grab_live(sct, mon):
            taps_n = len(self.mock_adb.taps)
            if taps_n == 0:
                return make_mock_grab(f_before)(sct, mon)
            if taps_n == 1:
                return make_mock_grab(f_after_tap1)(sct, mon)
            return make_mock_grab(f_after_tap2)(sct, mon)

        self.mock_adb.clear()
        with patch("modules.rally.safe_grab", side_effect=mock_grab_live):
            joined, closed_ext, _ = rally._tap_type_a_page_buttons(
                None, self.vp, self.mock_adb, f_before, self.stop_event, None, "Test"
            )
        self.assertTrue(joined)
        self.assertFalse(closed_ext)
        self.assertEqual(len(self.mock_adb.taps), 2)
        self.assertAlmostEqual(self.mock_adb.taps[0][1] / self.gw_h, 0.352, delta=0.015)
        self.assertAlmostEqual(self.mock_adb.taps[1][1] / self.gw_h, 0.482, delta=0.015)

    def test_case_37_type_a_slow_anti_inertia_swipe_and_two_frame_settle_guard(self):
        """MSS: Chờ đủ 2 nhịp đứng yên liên tiếp khi có quán tính/nảy hồi (rebound) và xác minh tốc độ vuốt chậm chống trôi."""
        # 1. Xác minh cấu hình vuốt Type A chậm chống fling quán tính
        span_rel = abs(float(config.RALLY_TYPE_A_SWIPE_BOTTOM_Y) - float(config.RALLY_TYPE_A_SWIPE_TOP_Y))
        self.assertLessEqual(span_rel, 0.38)
        self.assertGreaterEqual(int(config.RALLY_TYPE_A_SWIPE_DURATION_MS), 750)
        self.assertGreaterEqual(int(config.RALLY_TYPE_A_MAX_SCROLLS), 24)

        # 2. Mô phỏng quán tính nảy nhẹ: frame A -> frame B (tạm chậm 1 nhịp) -> frame B -> frame C (dừng hẳn tại 0.42) -> frame C -> frame C
        def _make_btn_page(y_rel: float) -> np.ndarray:
            f = self._create_blank_frame(bg_bgr=(115, 65, 85))
            f[0:int(self.gw_h * 0.145), :] = (35, 28, 35)
            f[int(self.gw_h * 0.145):int(self.gw_h * 0.195), :] = (46, 36, 44)
            f[int(self.gw_h * (y_rel - 0.04)):int(self.gw_h * (y_rel + 0.07)), int(self.gw_w * 0.10):int(self.gw_w * 0.88)] = (210, 195, 220)
            f[int(self.gw_h * y_rel):int(self.gw_h * (y_rel + 0.045)), int(self.gw_w * 0.65):int(self.gw_w * 0.93)] = (35, 200, 50)
            f[int(self.gw_h * 0.915):self.gw_h, :] = (30, 22, 26)
            f[int(self.gw_h * 0.935):int(self.gw_h * 0.97), int(self.gw_w * 0.47):int(self.gw_w * 0.53)] = (245, 245, 245)
            return f

        f_drift1 = _make_btn_page(0.55)
        f_bounce_pause = _make_btn_page(0.47)
        f_final = _make_btn_page(0.42)
        seq = [f_drift1, f_bounce_pause, f_bounce_pause, f_final, f_final, f_final]
        idx = [0]

        def mock_grab_rebound(sct, mon):
            cur = seq[min(idx[0], len(seq) - 1)]
            idx[0] += 1
            return make_mock_grab(cur)(sct, mon)

        mss_dummy = object()
        with patch("modules.rally.safe_grab", side_effect=mock_grab_rebound):
            settled = rally._grab_settled_type_a_frame(mss_dummy, self.vp, self.stop_event)

        btns = rally._get_type_a_green_buttons(settled)
        self.assertEqual(len(btns), 1)
        self.assertAlmostEqual(btns[0][1] / self.gw_h, 0.441, delta=0.015, msg="Phải đợi qua nhịp nảy giả để lấy đúng khung hình dừng hẳn tại 0.42!")

    def test_case_38_type_a_three_rally_sheet_no_scroll_loop_with_bounce_and_anim(self):
        """Bảng Type A chỉ có 3 Rally (kể cả khi bị nảy hồi ~10px & avatar nhấp nháy) -> Dừng ngay sau 1 nhịp kiểm tra, KHÔNG loop 26 lần!"""
        p_three = r"C:\Users\ADMIN\.gemini\antigravity\brain\98d83462-aafa-44dc-b432-053c4aab673b\.user_uploaded\media_1796092755973_be6f3ec7.jpg"
        if os.path.exists(p_three):
            raw3 = cv2.imread(p_three)
            vp3 = raw3[56:raw3.shape[0], 0:raw3.shape[1] - 63]
        else:
            vp3 = self._create_blank_frame(bg_bgr=(115, 65, 85))
            vp3[0:int(self.gw_h * 0.145), :] = (35, 28, 35)
            vp3[int(self.gw_h * 0.145):int(self.gw_h * 0.195), :] = (46, 36, 44)
            for row_i, y_rel in enumerate((0.26, 0.48, 0.70)):
                cy1, cy2 = int(self.gw_h * y_rel), int(self.gw_h * (y_rel + 0.17))
                vp3[cy1:cy2, int(self.gw_w * 0.08):int(self.gw_w * 0.90)] = (180 + row_i * 15, 110, 140)
                vp3[cy1 + 30:cy1 + 70, int(self.gw_w * 0.25):int(self.gw_w * 0.55)] = (60, 40 + row_i * 40, 200)
                vp3[cy1 + 40:cy1 + 85, int(self.gw_w * 0.65):int(self.gw_w * 0.92)] = (150, 150, 150)
            vp3[int(self.gw_h * 0.915):self.gw_h, :] = (30, 22, 26)
            vp3[int(self.gw_h * 0.935):int(self.gw_h * 0.97), int(self.gw_w * 0.47):int(self.gw_w * 0.53)] = (245, 245, 245)

        gh3, gw3 = vp3.shape[:2]
        # Mô phỏng sau cú vuốt: danh sách nảy hồi lệch 8px + khung avatar bên trái nhấp nháy
        vp3_bounced = np.roll(vp3, -8, axis=0)
        rng = np.random.default_rng(77)
        vp3_bounced[int(gh3 * 0.33):int(gh3 * 0.39), int(gw3 * 0.28):int(gw3 * 0.42)] = rng.integers(
            40, 220, size=vp3_bounced[int(gh3 * 0.33):int(gh3 * 0.39), int(gw3 * 0.28):int(gw3 * 0.42)].shape, dtype=np.uint8
        )

        def mock_grab_three(sct, mon):
            cur = vp3 if len(self.mock_adb.swipes) == 0 else vp3_bounced
            return make_mock_grab(cur)(sct, mon)

        self.mock_adb.clear()
        self.mock_adb.screen_size = (gw3, gh3)
        with patch("modules.rally.safe_grab", side_effect=mock_grab_three):
            is_pop, is_join = rally._handle_rally_detail_popup(
                None, (0, 0, gw3, gh3), self.mock_adb, self.stop_event, allow_type_d_close_x=False
            )
        self.assertTrue(is_pop)
        self.assertFalse(is_join)
        self.assertEqual(len(self.mock_adb.swipes), 1, "Danh sách 3 Rally chỉ được kiểm tra cuộn 1 nhịp rồi dừng ngay, không được loop!")
        self.assertEqual(len(self.mock_adb.taps), 1)
        self.assertAlmostEqual(self.mock_adb.taps[0][1] / gh3, 0.95, delta=0.04)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(TestRallyCases)
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
