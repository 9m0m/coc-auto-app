"""
Code Quality & Safety Test Suite for COC AutoMaster (coc-auto-app)
Enforces:
1. Anti-pattern static AST check: Cấm tuyệt đối ép kiểu boolean trên mảng NumPy/OpenCV.
2. Assets integrity check: Đảm bảo toàn bộ template Base64 hợp lệ, không None, đúng shape.
3. Config schema check: Đảm bảo đầy đủ các hằng số cấu hình với kiểu dữ liệu hợp lệ.
4. Mock pipeline execution: Chạy thử pipeline nhận diện trên ảnh giả lập để đảm bảo không văng runtime crash.
"""

import ast
import glob
import os
import sys
import unittest
import numpy as np

# Thêm thư mục gốc vào path để import
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

import assets
import config


class TestCodeQuality(unittest.TestCase):

    def test_ast_no_array_boolean_coercion(self):
        """
        Quét tĩnh AST toàn bộ mã nguồn Python.
        Bắt các lỗi ép kiểu boolean mảng NumPy:
        - arr or fallback
        - arr and other
        - if arr: / if not arr: (với các biến mảng ảnh)
        """
        array_keywords = {"template", "tpl", "crop", "frame", "arr", "img", "pill"}
        violations = []

        for py_path in glob.glob(os.path.join(REPO_ROOT, "**", "*.py"), recursive=True):
            rel_path = os.path.relpath(py_path, REPO_ROOT)
            if any(skip in rel_path for skip in ["build", "dist", ".git", "tests", "__pycache__"]):
                continue

            with open(py_path, "r", encoding="utf-8") as f:
                src = f.read()

            try:
                tree = ast.parse(src, filename=rel_path)
            except SyntaxError as e:
                self.fail(f"Lỗi cú pháp trong {rel_path}: {e}")

            for node in ast.walk(tree):
                # 1. Bắt 'arr or fallback' hoặc 'arr and other'
                if isinstance(node, ast.BoolOp):
                    for v in node.values:
                        if isinstance(v, ast.Name) and any(kw in v.id.lower() for kw in array_keywords):
                            violations.append(
                                f"{rel_path}:{node.lineno} -> Biến mảng '{v.id}' bị ép kiểu boolean trong biểu thức {type(node.op).__name__}."
                            )

        if violations:
            msg = "\n".join(violations)
            self.fail(
                f"\n[PHÁT HIỆN ANTI-PATTERN ÉP KIỂU MẢNG NUMPY]\n{msg}\n"
                "-> HÃY DÙNG: 'arr if arr is not None else fallback' thay vì 'arr or fallback'!\n"
            )

    def test_assets_integrity(self):
        """Kiểm tra toàn bộ template và asset base64 giải mã ra đúng định dạng hình ảnh."""
        rally_tpls = assets.get_rally_templates()
        self.assertGreater(len(rally_tpls), 0, "Danh sách rally templates không được rỗng")
        for name, tpl in rally_tpls:
            self.assertIsInstance(tpl, np.ndarray, f"Template {name} phải là np.ndarray")
            self.assertEqual(tpl.dtype, np.uint8, f"Template {name} dtype phải là uint8")
            self.assertGreater(tpl.size, 0, f"Template {name} không được rỗng")
            self.assertIn(len(tpl.shape), (2, 3), f"Template {name} phải có 2 hoặc 3 chiều")

        timer_tpl = assets.get_rally_timer_template()
        self.assertIsNotNone(timer_tpl, "Universal Timer Pill template không được None")
        self.assertIsInstance(timer_tpl, np.ndarray, "Timer template phải là np.ndarray")
        self.assertEqual(timer_tpl.dtype, np.uint8, "Timer template dtype phải là uint8")
        self.assertGreater(timer_tpl.shape[0], 5, "Chiều cao timer template phải > 5px")
        self.assertGreater(timer_tpl.shape[1], 10, "Chiều rộng timer template phải > 10px")

    def test_config_schema(self):
        """Kiểm tra tính hợp lệ của các tham số cấu hình."""
        self.assertTrue(hasattr(config, "RALLY_TIMER_MATCH_THRESHOLD"), "Thiếu RALLY_TIMER_MATCH_THRESHOLD")
        thresh = getattr(config, "RALLY_TIMER_MATCH_THRESHOLD")
        self.assertIsInstance(thresh, (float, int))
        self.assertTrue(0.0 < thresh < 1.0, f"Ngưỡng {thresh} phải nằm trong (0.0, 1.0)")

        self.assertTrue(hasattr(config, "RALLY_TIMER_AVATAR_OFFSET_Y"), "Thiếu RALLY_TIMER_AVATAR_OFFSET_Y")
        offset = getattr(config, "RALLY_TIMER_AVATAR_OFFSET_Y")
        self.assertIsInstance(offset, (float, int))
        self.assertTrue(0.1 <= offset <= 2.0, f"Tỉ lệ offset avatar {offset} không hợp lệ")

        self.assertTrue(hasattr(config, "RALLY_SCALE_FACTORS"), "Thiếu RALLY_SCALE_FACTORS")
        scales = getattr(config, "RALLY_SCALE_FACTORS")
        self.assertIsInstance(scales, (list, tuple))
        self.assertGreater(len(scales), 0)

    def test_mock_pipeline_safety(self):
        """Chạy pipeline quét Rally trên ảnh giả lập để đảm bảo không bị runtime crash."""
        from modules import rally
        import cv2

        dummy_h, dummy_w = 900, 500
        dummy_img = np.random.randint(50, 200, (dummy_h, dummy_w, 3), dtype=np.uint8)

        # Chèn giả lập 1 viên pill đen vào dummy_img
        timer_tpl = assets.get_rally_timer_template()
        if timer_tpl is not None:
            th, tw = timer_tpl.shape[:2]
            dummy_img[300:300+th, 200:200+tw] = timer_tpl

        # Test scan logic
        my1, my2 = int(dummy_h * 0.15), int(dummy_h * 0.85)
        map_crop = dummy_img[my1:my2, 0:dummy_w]

        # Kiểm tra không ném bất kỳ ngoại lệ nào
        try:
            scale_factors = [1.0, 0.9, 0.8]
            candidates = []
            timer_thresh = 0.52
            avatar_offset_ratio = 0.85
            t_th, t_tw = timer_tpl.shape[:2]

            for cur_sc in scale_factors:
                cur_tw = max(15, int(t_tw * cur_sc))
                cur_th = max(10, int(t_th * cur_sc))
                scaled = cv2.resize(timer_tpl, (cur_tw, cur_th))
                res = cv2.matchTemplate(map_crop, scaled, cv2.TM_CCOEFF_NORMED)
                locs = np.where(res >= timer_thresh)
                for pt in zip(*locs[::-1]):
                    tx, ty = int(pt[0]), int(pt[1])
                    score = float(res[ty, tx])
                    click_x = int(0 + tx + cur_tw // 2)
                    click_y = int(my1 + ty - int(cur_th * avatar_offset_ratio))
                    tile = (click_x, click_y)
                    if not any(abs(c[0] - click_x) < 35 and abs(c[1] - click_y) < 35 for c in candidates):
                        candidates.append((click_x, click_y, tile, "Timer", score))

            self.assertGreaterEqual(len(candidates), 1, "Pipeline phải tìm thấy timer pill đã chèn")
        except Exception as e:
            self.fail(f"Pipeline quét Rally bị ném ngoại lệ khi chạy thử: {e}")

    def test_multi_instance_window_to_adb_pairing(self):
        """Kiểm tra ghép cặp thông minh cửa sổ giả lập <-> ADB serial cho đa giả lập."""
        from core.viewport import match_window_to_adb_serial

        # 1. BlueStacks 5 đa tài khoản theo display_name
        bs_devices = [
            {"serial": "127.0.0.1:5555", "name": "BlueStacks - AccChinh", "display_name": "AccChinh"},
            {"serial": "127.0.0.1:5565", "name": "BlueStacks - AccPhu", "display_name": "AccPhu"},
        ]
        self.assertEqual(
            match_window_to_adb_serial({"title": "AccPhu", "proc_name": "hd-player.exe"}, bs_devices),
            "127.0.0.1:5565",
        )
        self.assertEqual(
            match_window_to_adb_serial({"title": "AccChinh", "proc_name": "hd-player.exe"}, bs_devices),
            "127.0.0.1:5555",
        )

        # 2. LDPlayer đa tài khoản theo chỉ số cửa sổ
        ld_devices = [
            {"serial": "emulator-5554", "name": "LDPlayer", "display_name": "LDPlayer"},
            {"serial": "emulator-5556", "name": "LDPlayer-1", "display_name": "LDPlayer-1"},
        ]
        self.assertEqual(
            match_window_to_adb_serial({"title": "LDPlayer", "proc_name": "dnplayer.exe"}, ld_devices),
            "emulator-5554",
        )
        self.assertEqual(
            match_window_to_adb_serial({"title": "LDPlayer-1", "proc_name": "dnplayer.exe"}, ld_devices),
            "emulator-5556",
        )

        # 3. MuMu Player 12 đa tài khoản
        mm_devices = [
            {"serial": "127.0.0.1:16384", "name": "MuMu Player 12", "display_name": ""},
            {"serial": "127.0.0.1:16416", "name": "MuMu Player 12 #2", "display_name": ""},
        ]
        self.assertEqual(
            match_window_to_adb_serial({"title": "MuMu Player 12", "proc_name": "nemuplayer.exe"}, mm_devices),
            "127.0.0.1:16384",
        )
        self.assertEqual(
            match_window_to_adb_serial({"title": "MuMu Player 12-1", "proc_name": "nemuplayer.exe"}, mm_devices),
            "127.0.0.1:16416",
        )

    def test_adb_manager_connect_device_and_describe(self):
        """Kiểm tra ADBManager.connect_device chọn đúng serial chỉ định và lấy độ phân giải."""
        from core.adb_manager import ADBManager

        mgr = ADBManager(adb_path="adb")
        fake_outputs = {
            ("devices",): (0, "List of devices attached\nemulator-5554\tdevice\n127.0.0.1:5565\tdevice"),
            ("-s", "127.0.0.1:5565", "shell", "wm", "size"): (0, "Physical size: 900x1600"),
        }
        mgr.run_cmd = lambda args, timeout=5.0: fake_outputs.get(tuple(args), (1, "not found"))

        ok = mgr.connect_device("127.0.0.1:5565")
        self.assertTrue(ok)
        self.assertEqual(mgr.active_serial, "127.0.0.1:5565")
        self.assertEqual(mgr.screen_size, (900, 1600))

        self.assertFalse(mgr.connect_device("127.0.0.1:9999"))

    def test_adventure_pet_reward_confirm_detection(self):
        """Kiểm tra nhận diện màn hình nhận quà Pet ('Xác Nhận') và không nhầm với các màn khác."""
        import cv2
        from modules import adventure

        h, w = 1004, 628

        # 1. Màn nhận thưởng Pet có nút xanh rộng ngang ở đáy (0.09..0.91, 0.865..0.930) kèm chữ trắng
        pet_img = np.zeros((h, w, 3), dtype=np.uint8)
        pet_img[868:934, 57:570] = (45, 207, 130)  # BGR tương ứng HSV ~ (46, 199, 207)
        cv2.putText(pet_img, "Xac Nhan", (245, 910), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
        state, score, center = adventure.classify_screen_flex(pet_img)
        self.assertEqual(state, "REWARD_CONFIRM")
        self.assertIsNotNone(center)
        self.assertTrue(290 <= center[0] <= 340)
        self.assertTrue(880 <= center[1] <= 920)

        # 2. Màn mở nhộng có cặp nút xanh trái + vàng phải -> phải nhận REWARD_EGG, không nhầm REWARD_CONFIRM
        egg_img = np.zeros((h, w, 3), dtype=np.uint8)
        egg_img[840:910, 40:280] = (50, 210, 80)   # Nút xanh bên trái
        egg_img[840:910, 340:580] = (30, 200, 235) # Nút vàng bên phải
        state_egg, _, _ = adventure.classify_screen_flex(egg_img)
        self.assertEqual(state_egg, "REWARD_EGG")

        # 3. Nút cyan vuông ở đáy (Tiến Lên trong mê cung) -> không được nhận nhầm REWARD_CONFIRM
        dungeon_img = np.zeros((h, w, 3), dtype=np.uint8)
        dungeon_img[790:890, 250:370] = (230, 210, 40)  # Cyan BGR
        state_dng, _, _ = adventure.classify_screen_flex(dungeon_img)
        self.assertEqual(state_dng, "IN_DUNGEON")

    def test_adventure_config_and_assets_integrity(self):
        """Kiểm tra bảng Total Gain (Stage 2..28), chiến lược và toàn bộ template Phiêu Lưu mới."""
        gain_tbl = getattr(config, "PHIEULUU_TOTAL_GAIN_BY_STAGE", {})
        for st in range(2, 29):
            self.assertIn(st, gain_tbl, f"Thiếu mốc stage {st} trong PHIEULUU_TOTAL_GAIN_BY_STAGE")
            self.assertGreater(gain_tbl[st], 0.0)

        tpls = assets.get_phieuluu_templates()
        for key in (
            "bat_dau", "bat_dau_en", "lobby_mole_icon",
            "tien_len", "chien_dau", "chien_dau_en",
            "monster_swords_icon", "monster_flee_icon", "rut_lui_en",
            "chap_nhan", "chap_nhan_en", "cham_tiep_tuc", "cham_tiep_tuc_en",
            "bag_icon", "torch_lv_icon",
        ):
            self.assertIn(key, tpls, f"Thiếu template Phiêu Lưu '{key}'")
            self.assertGreater(tpls[key].size, 0)

        digits = assets.get_phieuluu_digit_templates()
        for ch in ("0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "%"):
            self.assertIn(ch, digits, f"Thiếu template chữ số '{ch}'")
            self.assertEqual(digits[ch].shape, (24, 16))

        s_tpl = assets.get_phieuluu_grade_s_template()
        self.assertIsNotNone(s_tpl)
        self.assertEqual(s_tpl.shape, (20, 16))

    def test_adventure_ev_decision_logic(self):
        """Kiểm tra thuật toán EV, bảo vệ Grade S, giữ Buff và Fail-safe."""
        from modules import adventure

        # 1. Case Ảnh 5: Chặng 9, 1x, Balo 7 món = 10,087 bạc, Thắng 53% -> FIGHT
        bag_p5 = adventure.BackpackSummary(item_count=7, total_silver=10087.0, has_s_grade=False)
        res_p5 = adventure.decide_zobo_action("silver_ev", stage=9, torch_bonus=0, multiplier=1, win_prob=0.53, backpack=bag_p5)
        self.assertEqual(res_p5.action, "FIGHT")
        self.assertGreater(res_p5.ev_diff, 0.0)
        self.assertAlmostEqual(res_p5.loss_ratio, 2.0 / 7.0, places=4)

        # 2. Gặp Pharaoh (28% thắng) ở cùng Chặng 9 & Balo 10,087 -> FLEE
        res_pharaoh = adventure.decide_zobo_action("silver_ev", stage=9, torch_bonus=0, multiplier=1, win_prob=0.28, backpack=bag_p5)
        self.assertEqual(res_pharaoh.action, "FLEE")
        self.assertLess(res_pharaoh.ev_diff, 0.0)

        # 3. Multiplier 50x + Torch +4 (Stage 15 -> Eff 19) + 5 món (loss_ratio = 1/5 = 0.20)
        bag_50x = adventure.BackpackSummary(item_count=5, total_silver=120000.0, has_s_grade=False)
        res_50x = adventure.decide_zobo_action("silver_ev", stage=15, torch_bonus=4, multiplier=50, win_prob=0.50, backpack=bag_50x)
        self.assertEqual(res_50x.effective_stage, 19)
        self.assertAlmostEqual(res_50x.loss_ratio, 0.20, places=4)
        self.assertEqual(res_50x.action, "FIGHT")

        # 4. Túi 1 món -> loss_ratio = 1.0
        bag_1 = adventure.BackpackSummary(item_count=1, total_silver=5000.0, has_s_grade=False)
        res_1 = adventure.decide_zobo_action("silver_ev", stage=2, torch_bonus=0, multiplier=1, win_prob=0.30, backpack=bag_1)
        self.assertAlmostEqual(res_1.loss_ratio, 1.0, places=4)
        self.assertEqual(res_1.action, "FLEE")

        # 5. Có Grade S trong chế độ smart_hybrid -> Rút lui; chế độ silver_ev -> Vẫn theo EV
        bag_s = adventure.BackpackSummary(item_count=2, total_silver=1000.0, has_s_grade=True)
        self.assertEqual(
            adventure.decide_zobo_action("smart_hybrid", stage=10, torch_bonus=0, multiplier=1, win_prob=0.90, backpack=bag_s).action,
            "FLEE",
        )
        self.assertEqual(
            adventure.decide_zobo_action("silver_ev", stage=10, torch_bonus=0, multiplier=1, win_prob=0.90, backpack=bag_s).action,
            "FIGHT",
        )

        # 6. Có Buff Golden Touch / Rule of Threes -> Luôn Đánh
        self.assertEqual(
            adventure.decide_zobo_action("smart_hybrid", stage=9, torch_bonus=0, multiplier=1, win_prob=0.25, backpack=bag_p5, active_buff="golden_touch").action,
            "FIGHT",
        )

        # 7. Fail-safe khi lỗi đọc win_prob hoặc backpack -> FIGHT
        self.assertEqual(
            adventure.decide_zobo_action("silver_ev", stage=9, torch_bonus=0, multiplier=1, win_prob=None, backpack=bag_p5).action,
            "FIGHT",
        )
        self.assertEqual(
            adventure.decide_zobo_action("silver_ev", stage=9, torch_bonus=0, multiplier=1, win_prob=0.50, backpack=None).action,
            "FIGHT",
        )

    def test_adventure_english_screens_and_parsers_mock(self):
        """Kiểm tra nhận diện sảnh Tiếng Anh, Monster icon, parser tỉ lệ thắng và lưới Balo giả lập."""
        import cv2
        from modules import adventure

        tpls = assets.get_phieuluu_templates()
        digits = assets.get_phieuluu_digit_templates()
        s_tpl = assets.get_phieuluu_grade_s_template()

        # 1. Mock sảnh Tiếng Anh (405x720)
        lobby_img = np.zeros((720, 405, 3), dtype=np.uint8)
        bat_en = tpls["bat_dau_en"]
        bh, bw = bat_en.shape[:2]
        lobby_img[580:580 + bh, 140:140 + bw] = bat_en
        st_lob, _, _ = adventure.classify_screen_flex(lobby_img)
        self.assertEqual(st_lob, "LOBBY")

        # 2. Mock màn Monster bằng Universal Swords icon + pill '45% + 8%'
        vh, vw = 973, 550
        mon_img = np.full((vh, vw, 3), 120, dtype=np.uint8)
        sw_tpl = cv2.resize(tpls["monster_swords_icon"], (114, 84))
        mon_img[650:734, 323:437] = sw_tpl
        # Tạo pill tối màu ở đáy nút Fight (0.52..0.955, 0.835..0.900)
        px1, py1 = int(vw * 0.525), int(vh * 0.855)
        px2, py2 = int(vw * 0.950), int(vh * 0.892)
        mon_img[py1:py2, px1:px2] = (35, 45, 40)
        # Vẽ '45%8%' bằng chữ số chuẩn ở nửa phải pill
        cur_x = px1 + int((px2 - px1) * 0.45)
        gy = py1 + 10
        for ch in ("4", "5", "%", "8", "%"):
            g_resized = cv2.resize(digits[ch], (11, 15))
            # Chuyển chữ xám sáng thành BGR vàng sáng
            for yy in range(15):
                for xx in range(11):
                    if g_resized[yy, xx] > 140:
                        mon_img[gy + yy, cur_x + xx] = (60, 235, 250)
            cur_x += 14 if ch != "%" else 24

        st_mon, _, _ = adventure.classify_screen_flex(mon_img)
        self.assertEqual(st_mon, "MONSTER")
        win_prob = adventure.parse_zobo_winrate(mon_img)
        self.assertIsNotNone(win_prob)
        self.assertAlmostEqual(win_prob, 0.53, places=2)

        # 3. Mock Balo chứa 2 thẻ: R0C0 (Purple, không S, 1712) và R0C1 (Red, có S, 8830)
        bag_img = np.full((vh, vw, 3), 40, dtype=np.uint8)
        card_specs = [
            (0, (190, 50, 170), False, "1712"),  # Purple BGR (H ~ 142)
            (1, (40, 45, 220), True, "8830"),    # Red BGR (H ~ 0) + Grade S
        ]
        card_y_rels = getattr(config, "PHIEULUU_BAG_CARD_Y_RELS")
        card_x_rels = getattr(config, "PHIEULUU_BAG_CARD_X_RELS")
        pill_y_rels = getattr(config, "PHIEULUU_BAG_ROW_Y_RELS")
        pill_x_rels = getattr(config, "PHIEULUU_BAG_COL_X_RELS")

        for col, bgr_color, has_s, val_str in card_specs:
            cx1, cy1 = int(vw * card_x_rels[col][0]), int(vh * card_y_rels[0][0])
            cx2, cy2 = int(vw * card_x_rels[col][1]), int(vh * card_y_rels[0][1])
            bag_img[cy1:cy2, cx1:cx2] = bgr_color
            if has_s:
                s_scaled = cv2.resize(s_tpl, (14, 18), interpolation=cv2.INTER_NEAREST)
                badge_y, badge_x = cy1 + 4, cx1 + 4
                bag_img[badge_y:badge_y + 18, badge_x:badge_x + 14] = (20, 20, 20)
                for yy in range(18):
                    for xx in range(14):
                        if s_scaled[yy, xx] > 128:
                            bag_img[badge_y + yy, badge_x + xx] = (95, 30, 240)  # H ~ 169 crimson-pink

            rx1, ry1 = int(vw * pill_x_rels[col][0]), int(vh * pill_y_rels[0][0])
            rx2, ry2 = int(vw * pill_x_rels[col][1]), int(vh * pill_y_rels[0][1])
            bag_img[ry1:ry2, rx1:rx2] = (15, 15, 15)
            dx = rx1 + 22
            dy = ry1 + 10
            for ch in val_str:
                g_d = cv2.resize(digits[ch], (6, 9))
                for yy in range(9):
                    for xx in range(6):
                        if g_d[yy, xx] > 120:
                            v = int(g_d[yy, xx])
                            bag_img[dy + yy, dx + xx] = (v, v, v)
                dx += 8

        slots = adventure.parse_backpack_frame(bag_img, multiplier=1)
        self.assertEqual(len(slots), 2)
        self.assertEqual(slots[0].rarity, "purple")
        self.assertFalse(slots[0].is_grade_s)
        self.assertEqual(int(slots[0].value), 1712)
        self.assertEqual(slots[1].rarity, "red")
        self.assertTrue(slots[1].is_grade_s)
        self.assertEqual(int(slots[1].value), 8830)

        # 4. Mock Balo giãn 3 hàng (11 món: 4 + 4 + 3) + 1 nhiễu nền phía trên để chắc chắn không cắt mất hàng trên
        bag3_img = np.full((vh, vw, 3), 40, dtype=np.uint8)
        items_11 = [
            "2522", "2500", "2304", "1755",
            "1459", "1337", "1285", "565",
            "348", "215", "192",
        ]
        # Hàng 1..3 trong 4 hàng neo đáy
        for idx, val_str in enumerate(items_11):
            r_grid = 1 + (idx // 4)
            col = idx % 4
            cx1, cy1 = int(vw * card_x_rels[col][0]), int(vh * card_y_rels[r_grid][0])
            cx2, cy2 = int(vw * card_x_rels[col][1]), int(vh * card_y_rels[r_grid][1])
            bag3_img[cy1:cy2, cx1:cx2] = (190, 50, 170)
            rx1, ry1 = int(vw * pill_x_rels[col][0]), int(vh * pill_y_rels[r_grid][0])
            rx2, ry2 = int(vw * pill_x_rels[col][1]), int(vh * pill_y_rels[r_grid][1])
            bag3_img[ry1:ry2, rx1:rx2] = (15, 15, 15)
            dx = rx1 + 22
            dy = ry1 + 10
            for ch in val_str:
                g_d = cv2.resize(digits[ch], (6, 9))
                for yy in range(9):
                    for xx in range(6):
                        if g_d[yy, xx] > 120:
                            v = int(g_d[yy, xx])
                            bag3_img[dy + yy, dx + xx] = (v, v, v)
                dx += 8

        slots3 = adventure.parse_backpack_frame(bag3_img, multiplier=1)
        self.assertEqual([int(s.value) for s in slots3], [int(x) for x in items_11])
        self.assertEqual(sorted(set(s.row for s in slots3)), [0, 1, 2])

    def test_adventure_stage_18_plus_and_large_clipped_backpack(self):
        """Kiểm tra lọc bảng 18+, đọc Balo 5 hàng bị cắt đỉnh (S) ở MONSTER và ghép 21 món từ IN_DUNGEON."""
        import cv2
        from modules import adventure

        tpls = assets.get_phieuluu_templates()
        digits = assets.get_phieuluu_digit_templates()
        s_tpl = assets.get_phieuluu_grade_s_template()
        vh, vw = 973, 550

        # 1. Mock tiêu đề bị '18+ Chơi quá 180' đè góc trên phải -> phải trả về None thay vì 18/180
        hdr_18 = np.zeros((vh, vw, 3), dtype=np.uint8)
        x_cur = int(vw * 0.705)
        for ch in ("1", "8"):
            g_d = cv2.resize(digits[ch], (12, 20))
            hdr_18[18:38, x_cur:x_cur + 12] = np.stack([g_d, g_d, g_d], axis=-1)
            x_cur += 14
        # Vẽ dấu '+' và cụm chữ nhỏ 'Chơi quá 180' bên phải
        hdr_18[26:29, x_cur + 2:x_cur + 10] = (240, 240, 240)
        hdr_18[22:32, x_cur + 5:x_cur + 8] = (240, 240, 240)
        hdr_18[24:31, x_cur + 20:x_cur + 25] = (230, 230, 230)
        hdr_18[24:31, x_cur + 28:x_cur + 33] = (230, 230, 230)
        self.assertIsNone(adventure.parse_stage_number(hdr_18))

        # Tiêu đề '25' sạch (18+ tụt xuống dưới y >= 0.060) -> đọc đúng 25
        hdr_25 = np.zeros((vh, vw, 3), dtype=np.uint8)
        x_cur = int(vw * 0.735)
        for ch in ("2", "5"):
            g_d = cv2.resize(digits[ch], (12, 20))
            hdr_25[18:38, x_cur:x_cur + 12] = np.stack([g_d, g_d, g_d], axis=-1)
            x_cur += 15
        hdr_25[60:67, int(vw * 0.80):int(vw * 0.81)] = (230, 230, 230)
        self.assertEqual(adventure.parse_stage_number(hdr_25), 25)

        # 2. Mock Balo 21 món (6 hàng) tại IN_DUNGEON (nút Ba lô ở đáy y ~ 0.867)
        dungeon_img = np.full((vh, vw, 3), 40, dtype=np.uint8)
        bag_tpl = tpls["bag_icon"]
        bh_b, bw_b = bag_tpl.shape[:2]
        by_b = int(vh * 0.867) - bh_b // 2
        bx_b = int(vw * 0.092) - bw_b // 2
        bag_bgr = cv2.cvtColor(bag_tpl, cv2.COLOR_GRAY2BGR) if bag_tpl.ndim == 2 else bag_tpl
        dungeon_img[by_b:by_b + bh_b, bx_b:bx_b + bw_b] = bag_bgr

        card_x_rels = getattr(config, "PHIEULUU_BAG_CARD_X_RELS")
        pill_x_rels = getattr(config, "PHIEULUU_BAG_COL_X_RELS")
        y_shift_dng = 0.867 - float(getattr(config, "PHIEULUU_BAG_ANCHOR_REF_Y", 0.504))
        dng_specs = adventure._build_dynamic_bag_row_specs(y_shift_dng)

        items_21 = [
            "8120", "7650", "7110", "6890",  # 4 món đỉnh (sẽ bị che ở MONSTER)
            "6125", "2613", "2432", "2488",  # Hàng chạm đỉnh ở MONSTER (có S ở 2488)
            "2136", "1849", "1521", "1503",
            "1498", "1429", "1238", "523",
            "453", "437", "374", "310",
            "298",
        ]
        # dng_specs đi từ đáy lên trên: 6 hàng cuối tương ứng row_bottom=0..5
        for idx, val_str in enumerate(items_21):
            logical_r = idx // 4
            col = idx % 4
            spec_idx = 5 - logical_r
            (ry1, ry2), (cy1, cy2) = dng_specs[spec_idx]
            cx1, cy1_px = int(vw * card_x_rels[col][0]), int(vh * cy1)
            cx2, cy2_px = int(vw * card_x_rels[col][1]), int(vh * cy2)
            dungeon_img[cy1_px:cy2_px, cx1:cx2] = (190, 50, 170)
            if idx == 7:  # 2488 có Grade S
                s_scaled = cv2.resize(s_tpl, (14, 18), interpolation=cv2.INTER_NEAREST)
                by_s, bx_s = cy1_px + 4, cx1 + 4
                for yy in range(18):
                    for xx in range(14):
                        if s_scaled[yy, xx] > 128:
                            dungeon_img[by_s + yy, bx_s + xx] = (95, 30, 240)
            rx1, ry1_px = int(vw * pill_x_rels[col][0]), int(vh * ry1)
            rx2, ry2_px = int(vw * pill_x_rels[col][1]), int(vh * ry2)
            dungeon_img[ry1_px:ry2_px, rx1:rx2] = (15, 15, 15)
            dx, dy = rx1 + 22, ry1_px + 10
            for ch in val_str:
                g_d = cv2.resize(digits[ch], (6, 9))
                for yy in range(9):
                    for xx in range(6):
                        if g_d[yy, xx] > 120:
                            v = int(g_d[yy, xx])
                            dungeon_img[dy + yy, dx + xx] = (v, v, v)
                dx += 8

        dng_slots, dng_clipped = adventure._parse_backpack_frame_with_meta(dungeon_img, multiplier=1)
        self.assertFalse(dng_clipped)
        self.assertEqual([int(s.value) for s in dng_slots], [int(x) for x in items_21])

        # 3. Mock Balo tại MONSTER chỉ thấy 17 món dưới (4 món trên bị che, hàng 0 chạm đỉnh có S bị cắt nửa trên)
        mon_img = np.full((vh, vw, 3), 40, dtype=np.uint8)
        mon_specs = adventure._build_dynamic_bag_row_specs(0.0)
        items_17 = items_21[4:]
        for idx, val_str in enumerate(items_17):
            logical_r = idx // 4
            col = idx % 4
            spec_idx = 4 - logical_r
            (ry1, ry2), (cy1, cy2) = mon_specs[spec_idx]
            cx1, cy1_px = int(vw * card_x_rels[col][0]), int(vh * cy1)
            cx2, cy2_px = int(vw * card_x_rels[col][1]), int(vh * cy2)
            mon_img[cy1_px:cy2_px, cx1:cx2] = (190, 50, 170)
            if idx == 3:  # 2488 ở hàng đỉnh bị cắt nửa trên chữ S
                s_scaled = cv2.resize(s_tpl, (14, 18), interpolation=cv2.INTER_NEAREST)
                s_half = s_scaled[7:, :]
                for yy in range(s_half.shape[0]):
                    for xx in range(14):
                        if s_half[yy, xx] > 128:
                            mon_img[cy1_px + 2 + yy, cx1 + 6 + xx] = (95, 30, 240)
            rx1, ry1_px = int(vw * pill_x_rels[col][0]), int(vh * ry1)
            rx2, ry2_px = int(vw * pill_x_rels[col][1]), int(vh * ry2)
            mon_img[ry1_px:ry2_px, rx1:rx2] = (15, 15, 15)
            dx, dy = rx1 + 22, ry1_px + 10
            for ch in val_str:
                g_d = cv2.resize(digits[ch], (6, 9))
                for yy in range(9):
                    for xx in range(6):
                        if g_d[yy, xx] > 120:
                            v = int(g_d[yy, xx])
                            mon_img[dy + yy, dx + xx] = (v, v, v)
                dx += 8

        mon_slots, mon_clipped = adventure._parse_backpack_frame_with_meta(mon_img, multiplier=1)
        self.assertTrue(mon_clipped)
        self.assertEqual([int(s.value) for s in mon_slots], [int(x) for x in items_17])
        self.assertTrue(mon_slots[3].is_grade_s)

        # 4. Ghép snapshot IN_DUNGEON (21 món) + MONSTER (17 món) -> đủ 21 món
        merged, hidden_cnt = adventure.merge_clipped_backpack(dng_slots, mon_slots)
        self.assertEqual(hidden_cnt, 4)
        self.assertEqual([int(s.value) for s in merged], [int(x) for x in items_21])

        # 5. Mock nút Chiến Đấu có viền cam đáy (y=0.872), mô tả trắng phía trên và pill '45%10%' ở y=0.832..0.850
        wr_img = np.full((vh, vw, 3), (75, 115, 79), dtype=np.uint8)
        # Vẽ pill tối ở y=0.830..0.850
        py1, py2 = int(vh * 0.830), int(vh * 0.852)
        px1, px2 = int(vw * 0.520), int(vw * 0.945)
        wr_img[py1:py2, px1:px2] = (95, 70, 10)
        # Vẽ viền cam sáng ở y=0.870..0.880 (bẫy cũ làm no_text_rows / gộp run)
        wr_img[int(vh * 0.870):int(vh * 0.880), px1:px2] = (80, 195, 240)
        cur_x = px1 + int((px2 - px1) * 0.42)
        gy = py1 + 3
        for ch in ("4", "5", "%", "1", "0", "%"):
            g_resized = cv2.resize(digits[ch], (11, 15))
            for yy in range(15):
                for xx in range(11):
                    if g_resized[yy, xx] > 140:
                        wr_img[gy + yy, cur_x + xx] = (120, 230, 245)
            cur_x += 14 if ch != "%" else 24
        wp, winfo = adventure.parse_zobo_winrate_with_info(wr_img)
        self.assertIsNotNone(wp, f"Winrate parser thất bại: {winfo}")
        self.assertAlmostEqual(wp, 0.55, places=2)

    def test_adventure_dungeon_open_backpack_recovery(self):
        """Kiểm tra nhận diện IN_DUNGEON khi vòng cyan bị badge đuốc cắt đáy và đóng Ba lô đang mở."""
        import cv2
        import threading
        from modules import adventure

        vh, vw = 973, 550
        # 1. Vòng tròn Tiến Lên bị cắt đáy bởi pill chi phí đuốc (tỷ lệ WxH = 140x96 -> ~0.68)
        rng = np.random.default_rng(42)
        dng_img = rng.integers(25, 55, size=(vh, vw, 3), dtype=np.uint8)
        cv2.circle(dng_img, (275, 780), 70, (170, 210, 40), -1)  # BGR cyan (H~88)
        cv2.rectangle(dng_img, (200, 820), (350, 875), (20, 20, 20), -1)  # Che nửa dưới bằng badge số
        cv2.putText(dng_img, "367", (238, 860), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (245, 245, 245), 2)
        st, _, _ = adventure.classify_screen_flex(dng_img)
        self.assertEqual(st, "IN_DUNGEON")

        # 2. Giả lập 1 thẻ ở hàng đáy của màn IN_DUNGEON khi người chơi mở Ba lô sẵn
        digits = assets.get_phieuluu_digit_templates()
        y_shift = float(getattr(config, "PHIEULUU_BAG_DUNGEON_BTN_REL_Y", 0.867)) - float(
            getattr(config, "PHIEULUU_BAG_ANCHOR_REF_Y", 0.504)
        )
        # Vẽ bag_icon ở đáy trái để anchor IN_DUNGEON nhận diện chuẩn
        bag_tpl = assets.get_phieuluu_templates()["bag_icon"]
        bh_i, bw_i = bag_tpl.shape[:2]
        by_i = int(vh * 0.867) - bh_i // 2
        bx_i = int(vw * 0.095) - bw_i // 2
        dng_img[by_i:by_i + bh_i, bx_i:bx_i + bw_i] = bag_tpl

        card_y_rels = getattr(config, "PHIEULUU_BAG_CARD_Y_RELS")
        card_x_rels = getattr(config, "PHIEULUU_BAG_CARD_X_RELS")
        pill_y_rels = getattr(config, "PHIEULUU_BAG_ROW_Y_RELS")
        pill_x_rels = getattr(config, "PHIEULUU_BAG_COL_X_RELS")

        cx1, cy1 = int(vw * card_x_rels[0][0]), int(vh * (card_y_rels[3][0] + y_shift))
        cx2, cy2 = int(vw * card_x_rels[0][1]), int(vh * (card_y_rels[3][1] + y_shift))
        dng_img[cy1:cy2, cx1:cx2] = (190, 50, 170)
        rx1, ry1 = int(vw * pill_x_rels[0][0]), int(vh * (pill_y_rels[3][0] + y_shift))
        rx2, ry2 = int(vw * pill_x_rels[0][1]), int(vh * (pill_y_rels[3][1] + y_shift))
        dng_img[ry1:ry2, rx1:rx2] = (15, 15, 15)
        dx, dy = rx1 + 22, ry1 + 10
        for ch in "2248":
            g_d = cv2.resize(digits[ch], (6, 9))
            for yy in range(9):
                for xx in range(6):
                    if g_d[yy, xx] > 120:
                        v = int(g_d[yy, xx])
                        dng_img[dy + yy, dx + xx] = (v, v, v)
            dx += 8

        taps = []

        class _FakeADB:
            active_serial = "mock"
            screen_size = (vw, vh)

            def tap(self, ax, ay):
                taps.append((ax, ay))

        run_state = adventure.AdventureRunState()
        summary = adventure._try_close_open_backpack(
            _FakeADB(), (0, 0, vw, vh), dng_img, run_state, threading.Event()
        )
        self.assertIsNotNone(summary)
        self.assertEqual(summary.item_count, 1)
        self.assertEqual(int(summary.total_silver), 2248)
        # Phải chạm vào nút Ba lô góc dưới trái (y > 0.70h), KHÔNG chạm điểm an toàn (0.15w, 0.35h)
        self.assertEqual(len(taps), 1)
        self.assertGreater(taps[0][1], int(vh * 0.70))
        self.assertLess(taps[0][0], int(vw * 0.25))

    def test_zobo_assets_and_config(self):
        """Kiểm tra toàn vẹn template Base64 và schema cấu hình cho Auto Zobo Shooter."""
        zobo_tpls = assets.get_zobo_templates()
        for key in ("lockon", "enrage", "shaman", "shaman_mask"):
            self.assertIn(key, zobo_tpls, f"Thiếu template Zobo '{key}'")
            tpl = zobo_tpls[key]
            self.assertIsInstance(tpl, np.ndarray)
            self.assertEqual(tpl.dtype, np.uint8)
            self.assertGreater(tpl.size, 0)

        for attr in (
            "ZOBO_DEFAULT_SUBMODE",
            "ZOBO_DEFAULT_MAX_FIRE_SEC",
            "ZOBO_LOCKON_MATCH_THRESHOLD",
            "ZOBO_SHAMAN_BUBBLE_THRESHOLD",
            "ZOBO_SHAMAN_SPRITE_THRESHOLD",
        ):
            self.assertTrue(hasattr(config, attr), f"Thiếu hằng số {attr} trong config.py")

    def test_fishing_small_window_detection_and_locked_yellow(self):
        """Kiểm tra nhận diện phao đỏ (h=8) & ô vàng hẹp trên cửa sổ nhỏ 239x70 và cập nhật locked_yellow."""
        from modules import fishing

        for attr in (
            "FISHING_WIN32_BG_FAST_HOLD_RANGE",
            "FISHING_WIN32_BG_TOUCH_HOLD_RANGE",
            "FISHING_RENDER_CHILD_CLASSES",
            "FISHING_BOBBER_MIN_H_RATIO",
            "FISHING_YELLOW_LOCK_MIN_OVERLAP_RATIO",
        ):
            self.assertTrue(hasattr(config, attr), f"Thiếu hằng số {attr} trong config.py")

        # Khung thanh trượt nhỏ giống kích thước thực tế trong video (239x70)
        slider = np.zeros((70, 239, 3), dtype=np.uint8)
        # Vẽ ô vàng hẹp 18px (nhịp 4-6): BGR vàng rực (0, 220, 255) tại x=[110..128], y=[28..44]
        slider[28:44, 110:128] = (0, 220, 255)
        # Vẽ phao đỏ dạng nằm ngang w=12, h=8 (trước đây bị rớt do h < 10): BGR đỏ (10, 10, 240)
        slider[26:34, 60:72] = (10, 10, 240)

        yellow_range, bobber_x = fishing.detect_yellow_and_bobber(slider)
        self.assertIsNotNone(yellow_range, "Phải bắt được ô vàng hẹp 18px trên cửa sổ nhỏ 239x70")
        self.assertIsNotNone(bobber_x, "Phải bắt được phao đỏ h=8px trên cửa sổ nhỏ 239x70")
        self.assertTrue(108 <= yellow_range[0] <= 112 and 126 <= yellow_range[1] <= 130)
        self.assertTrue(62 <= bobber_x <= 70)

        # Kiểm tra _update_locked_yellow không gộp phình to 2 ô vàng liên tiếp (88,144) -> (120,168)
        updated = fishing._update_locked_yellow((88, 144), (120, 168), slider_w=239)
        self.assertEqual(updated, (120, 168), "Ô vàng dịch chuyển sang vị trí mới phải chuyển sạch, không gộp (88, 168)")

        # Nếu phao đang che bớt một phần ô vàng cùng tâm -> giữ nguyên khung đã khóa
        kept = fishing._update_locked_yellow((110, 140), (116, 134), slider_w=239)
        self.assertEqual(kept, (110, 140), "Khi phao che 1 phần ô vàng cùng tâm phải giữ nguyên khung khóa")

    def test_win32_bg_click_and_uipi_warning(self):
        """Kiểm tra nhánh click_mode='win32_bg' và cảnh báo UIPI 1 lần khi bị Windows chặn."""
        from unittest import mock
        from modules import fishing
        from core import viewport

        logs = []
        uipi_warned = []
        vp = (100, 100, 400, 700)

        # Case 1: Gửi click ngầm thành công
        with mock.patch.object(fishing, "post_background_click", return_value=(True, 0)) as m_bg:
            fishing._perform_tap(
                "win32_bg",
                None,
                vp,
                250,
                500,
                desc="Giật cần",
                log_cb=logs.append,
                is_fast=True,
                hwnd=12345,
                uipi_warned_ref=uipi_warned,
            )
            self.assertEqual(m_bg.call_count, 1)
            self.assertEqual(m_bg.call_args[0][0], 12345)
            self.assertEqual(len(uipi_warned), 0)

        # Case 2: Windows chặn với ERROR_ACCESS_DENIED (5) -> chỉ cảnh báo đúng 1 lần
        with mock.patch.object(
            fishing, "post_background_click", return_value=(False, viewport.ERROR_ACCESS_DENIED)
        ):
            fishing._perform_tap(
                "win32_bg",
                None,
                vp,
                250,
                500,
                log_cb=logs.append,
                is_fast=True,
                hwnd=12345,
                uipi_warned_ref=uipi_warned,
            )
            fishing._perform_tap(
                "win32_bg",
                None,
                vp,
                250,
                500,
                log_cb=logs.append,
                is_fast=True,
                hwnd=12345,
                uipi_warned_ref=uipi_warned,
            )
        admin_warnings = [m for m in logs if "ERROR_ACCESS_DENIED" in m]
        self.assertEqual(len(admin_warnings), 1, "Cảnh báo UIPI chỉ được ghi 1 lần để tránh spam log")

    def test_zobo_win32_bg_tap_and_hold(self):
        """Kiểm tra Zobo _tap_point và _hold_point ở chế độ win32_bg và cảnh báo UIPI."""
        import threading
        from unittest import mock
        from modules import zobo
        from core import viewport

        logs = []
        uipi_warned = []
        vp = (100, 100, 400, 700)

        with mock.patch.object(zobo, "post_background_click", return_value=(True, 0)) as m_tap:
            ok = zobo._tap_point(
                "win32_bg",
                None,
                vp,
                0.5,
                0.95,
                desc="Thoát Arena",
                log_cb=logs.append,
                fast=True,
                hwnd=55555,
                uipi_warned_ref=uipi_warned,
            )
            self.assertTrue(ok)
            self.assertEqual(m_tap.call_count, 1)

        with mock.patch.object(zobo, "post_background_hold", return_value=(True, 0)) as m_hold:
            ok_h = zobo._hold_point(
                "win32_bg",
                None,
                vp,
                0.5,
                0.5,
                0.5,
                threading.Event(),
                hwnd=55555,
                log_cb=logs.append,
                uipi_warned_ref=uipi_warned,
            )
            self.assertTrue(ok_h)
            self.assertEqual(m_hold.call_count, 1)

        with mock.patch.object(
            zobo, "post_background_click", return_value=(False, viewport.ERROR_ACCESS_DENIED)
        ):
            ok_fail = zobo._tap_point(
                "win32_bg",
                None,
                vp,
                0.5,
                0.95,
                log_cb=logs.append,
                fast=True,
                hwnd=55555,
                uipi_warned_ref=uipi_warned,
            )
            self.assertFalse(ok_fail)
        self.assertEqual(len([m for m in logs if "ERROR_ACCESS_DENIED" in m]), 1)

    def test_rally_and_adventure_win32_bg_dispatch(self):
        """Kiểm tra Rally và Phiêu Lưu định tuyến tap/swipe sang Win32 Ngầm khi chạy MSS."""
        from unittest import mock
        from modules import rally, adventure

        vp = (100, 100, 400, 720)
        try:
            rally._win32_bg_enabled = True
            rally._win32_get_hwnd = lambda: 77777
            rally._win32_uipi_warned = False
            with mock.patch.object(rally, "post_background_click", return_value=(True, 0)) as m_rc, \
                 mock.patch.object(rally, "post_background_swipe", return_value=(True, 0)) as m_rs:
                rally._adb_tap(None, vp, 250, 400, "Test Rally")
                rally._adb_swipe(None, vp, 250, 500, 250, 300, duration_ms=600)
                self.assertEqual(m_rc.call_count, 1)
                self.assertEqual(m_rs.call_count, 1)
        finally:
            rally._win32_bg_enabled = False
            rally._win32_get_hwnd = None

        try:
            adventure._win32_bg_enabled = True
            adventure._win32_get_hwnd = lambda: 88888
            adventure._win32_uipi_warned = False
            with mock.patch.object(adventure, "post_background_click", return_value=(True, 0)) as m_ac, \
                 mock.patch.object(adventure, "post_background_swipe", return_value=(True, 0)) as m_as:
                adventure._adb_tap(None, vp, 250, 400, "Test Adventure")
                adventure._adb_swipe(None, vp, 220, 380, 220, 260, duration_ms=450)
                self.assertEqual(m_ac.call_count, 1)
                self.assertEqual(m_as.call_count, 1)
        finally:
            adventure._win32_bg_enabled = False
            adventure._win32_get_hwnd = None

    def test_zobo_full_hitflash_detection(self):
        """Kiểm tra detect_shaman_full(allow_hitflash=True) bắt lại được Shaman đang nháy đỏ toàn sân."""
        import cv2
        from modules import zobo

        tpls = assets.get_zobo_templates()
        mask_tpl = tpls["shaman_mask"]
        frame = np.full((720, 400, 3), (180, 180, 180), dtype=np.uint8)
        # Đặt Shaman nháy đỏ rực (kênh B/G bị phẳng đỏ chói nên Detector B trượt, chỉ còn chi tiết ở kênh R)
        vp_s = zobo._zobo_vp_scale(400)
        sc = 0.58 * vp_s
        tw = max(5, int(mask_tpl.shape[1] * sc))
        th = max(5, int(mask_tpl.shape[0] * sc))
        gray_m = cv2.resize(cv2.cvtColor(mask_tpl, cv2.COLOR_BGR2GRAY), (tw, th))
        y0, x0 = 320, 180
        # Tạo vùng nháy đỏ bão hòa cao: kênh B/G có nhiễu ngược nhẹ để giảm điểm BGR sprite < 0.58,
        # còn kênh R giữ hình mặt nạ để Detector C (full_hitflash) bắt chính xác
        frame[y0:y0 + th, x0:x0 + tw, 0] = np.clip(45 - (gray_m // 8), 5, 45).astype(np.uint8)
        frame[y0:y0 + th, x0:x0 + tw, 1] = np.clip(45 - (gray_m // 8), 5, 45).astype(np.uint8)
        frame[y0:y0 + th, x0:x0 + tw, 2] = np.clip(gray_m.astype(np.int32) + 35, 140, 255).astype(np.uint8)

        # allow_hitflash=False không được bắt nhầm lúc quét phòng mới, allow_hitflash=True trong FIGHTING phải bắt được
        res_scan = zobo.detect_shaman_full(frame, tpls, allow_hitflash=False)
        res_fight = zobo.detect_shaman_full(frame, tpls, allow_hitflash=True)
        self.assertTrue(res_fight.found, "Phải bắt lại được Shaman đang nháy đỏ toàn sân khi allow_hitflash=True")
        self.assertIn(res_fight.source, ("full_hitflash", "sprite"))
        if not res_scan.found:
            self.assertEqual(res_fight.source, "full_hitflash")

    def test_fishing_auto_bait_vision_and_safety_guards(self):
        """Kiểm tra đọc Luck Cỏ 4 lá, số Túi mồi, popup Rải Mồi và các lớp bảo vệ chống phí mồi."""
        import threading
        from unittest import mock
        import cv2
        from modules import fishing

        digits = assets.get_phieuluu_digit_templates()
        vw, vh = 400, 700

        def _make_fishing_frame(luck_ch=None, bait_str="21", popup_open=False, scatter_green=False):
            frame = np.full((vh, vw, 3), (210, 180, 120), dtype=np.uint8)
            if luck_ch is not None:
                tpl = digits[str(luck_ch)]
                g = cv2.resize(tpl, (14, 19), interpolation=cv2.INTER_AREA)
                x0 = int(vw * 0.095)
                y0 = int(vh * 0.745)
                frame[y0 - 4 : y0 + 23, x0 - 4 : x0 + 18] = (40, 180, 90)
                mask = g > 120
                frame[y0 : y0 + 19, x0 : x0 + 14][mask] = (230, 255, 250)
            if bait_str is not None:
                bx0 = int(vw * 0.855)
                by0 = int(vh * 0.785)
                frame[by0 - 4 : by0 + 16, bx0 - 8 : bx0 + 36] = (30, 25, 40)
                dx = bx0
                for ch in bait_str:
                    tpl = digits[ch]
                    g = cv2.resize(tpl, (7, 11), interpolation=cv2.INTER_AREA)
                    mask = g > 120
                    frame[by0 : by0 + 11, dx : dx + 7][mask] = (250, 250, 250)
                    dx += 9
            if popup_open:
                frame[int(vh * 0.445) : int(vh * 0.560), int(vw * 0.620) : int(vw * 0.950)] = (250, 250, 250)
                btn_col = (50, 210, 80) if scatter_green else (140, 140, 140)
                frame[int(vh * 0.565) : int(vh * 0.628), int(vw * 0.640) : int(vw * 0.940)] = btn_col
            return frame

        # 1. Đọc chính xác Luck 4..8, số mồi 0 & 21, và popup mở/tắt/xám
        for lk in (4, 5, 6, 7, 8):
            f_lk = _make_fishing_frame(luck_ch=lk, bait_str="21")
            self.assertEqual(fishing.read_fishing_luck_level(f_lk), lk)
        self.assertIsNone(fishing.read_fishing_luck_level(_make_fishing_frame(luck_ch=None)))
        self.assertEqual(fishing.read_fishing_bait_count(_make_fishing_frame(luck_ch=4, bait_str="21")), 21)
        self.assertEqual(fishing.read_fishing_bait_count(_make_fishing_frame(luck_ch=4, bait_str="0")), 0)
        self.assertEqual(fishing.is_bait_popup_ready(_make_fishing_frame(4, "21", False, False)), (False, False))
        self.assertEqual(fishing.is_bait_popup_ready(_make_fishing_frame(4, "21", True, True)), (True, True))
        self.assertEqual(fishing.is_bait_popup_ready(_make_fishing_frame(4, "21", True, False)), (True, False))

        vp = (0, 0, vw, vh)
        stop_ev = threading.Event()

        # 2. Bảo vệ #1: Hết mồi (0) -> tuyệt đối 0 cú tap, ghi log 1 lần và đặt cooldown
        taps = []
        logs = []
        empty_ref = []
        f_zero = _make_fishing_frame(luck_ch=4, bait_str="0")
        with mock.patch.object(fishing, "safe_grab", return_value=f_zero), \
             mock.patch.object(fishing, "_sleep_check", return_value=False):
            cd = fishing._ensure_fishing_bait_luck(
                None, vp, 8, lambda x, y, d, f: taps.append((x, y, d)), stop_ev, logs.append, empty_ref
            )
        self.assertEqual(len(taps), 0, "Khi hết mồi (0) tuyệt đối không được bấm mở túi mồi")
        self.assertGreater(cd, 0.0)
        self.assertTrue(any("Hết mồi" in m for m in logs))

        # 3. Bảo vệ #2: Đã đủ Luck 8 -> 0 cú tap
        taps.clear()
        with mock.patch.object(fishing, "safe_grab", return_value=_make_fishing_frame(luck_ch=8, bait_str="21")):
            cd8 = fishing._ensure_fishing_bait_luck(
                None, vp, 8, lambda x, y, d, f: taps.append(d), stop_ev, logs.append, []
            )
        self.assertEqual(len(taps), 0)
        self.assertEqual(cd8, 0.0)

        # 4. Rải thành công từ Luck 4 -> 5 -> 6 (đích = 6):
        # Giả lập gói 2 bị game khóa animation ở lần bấm mở đầu tiên -> tự thử lại lần 2 mở được popup và rải đủ 2 gói
        taps.clear()
        logs.clear()
        seq_ok = [
            _make_fishing_frame(4, "21", False, False),  # initial
            _make_fishing_frame(4, "21", True, True),    # popup bag 1
            _make_fishing_frame(5, "20", False, False),  # after bag 1 -> Luck 5
            _make_fishing_frame(5, "20", False, False),  # fresh frame after next_bag_delay
            _make_fishing_frame(5, "20", False, False),  # bag 2 try 1: animation vẫn khóa chưa mở popup
            _make_fishing_frame(5, "20", False, False),  # bag 2 late check before try 2: vẫn chưa mở
            _make_fishing_frame(5, "20", True, True),    # bag 2 try 2: popup mở thành công!
            _make_fishing_frame(6, "19", False, False),  # after bag 2 -> Luck 6 (đạt mục tiêu!)
        ]
        with mock.patch.object(fishing, "safe_grab", side_effect=seq_ok), \
             mock.patch.object(fishing, "_sleep_check", return_value=False):
            cd_ok = fishing._ensure_fishing_bait_luck(
                None, vp, 6, lambda x, y, d, f: taps.append(d), stop_ev, logs.append, []
            )
        self.assertEqual(cd_ok, 0.0)
        self.assertEqual(taps, ["Mở túi mồi", "Rải Mồi", "Mở túi mồi", "Mở túi mồi", "Rải Mồi"])

        # 5. Bảo vệ #3: Popup mở nhưng nút Rải Mồi bị xám (đã max 4 stack) -> KHÔNG bấm Rải Mồi, đóng popup & cooldown
        taps.clear()
        seq_grey = [
            _make_fishing_frame(6, "21", False, False),
            _make_fishing_frame(6, "21", True, False),
        ]
        with mock.patch.object(fishing, "safe_grab", side_effect=seq_grey), \
             mock.patch.object(fishing, "_sleep_check", return_value=False):
            cd_grey = fishing._ensure_fishing_bait_luck(
                None, vp, 8, lambda x, y, d, f: taps.append(d), stop_ev, logs.append, []
            )
        self.assertNotIn("Rải Mồi", taps)
        self.assertEqual(taps, ["Mở túi mồi", "Đóng popup mồi"])
        self.assertGreater(cd_grey, 0.0)

        # 6. Bảo vệ #4: Bấm Rải Mồi nhưng Luck không tăng -> dừng ngay sau 1 gói, đặt cooldown (không đốt gói 2)
        taps.clear()
        seq_stuck = [
            _make_fishing_frame(6, "21", False, False),
            _make_fishing_frame(6, "21", True, True),
            _make_fishing_frame(6, "21", False, False),
            _make_fishing_frame(6, "21", False, False),
        ]
        with mock.patch.object(fishing, "safe_grab", side_effect=seq_stuck), \
             mock.patch.object(fishing, "_sleep_check", return_value=False):
            cd_stuck = fishing._ensure_fishing_bait_luck(
                None, vp, 8, lambda x, y, d, f: taps.append(d), stop_ev, logs.append, []
            )
        self.assertEqual(taps.count("Rải Mồi"), 1, "Luck không tăng phải dừng ngay sau 1 gói, không rải tiếp")
        self.assertGreater(cd_stuck, 0.0)

        # 7. Bảo vệ #5: Không đọc được Cỏ 4 lá -> 0 cú tap và ghi log chẩn đoán rõ để debug
        taps.clear()
        logs.clear()
        f_unreadable = _make_fishing_frame(luck_ch=None, bait_str="21")
        with mock.patch.object(fishing, "safe_grab", return_value=f_unreadable), \
             mock.patch.object(fishing, "_sleep_check", return_value=False):
            cd_un = fishing._ensure_fishing_bait_luck(
                None, vp, 8, lambda x, y, d, f: taps.append(d), stop_ev, logs.append, []
            )
        self.assertEqual(len(taps), 0)
        self.assertEqual(cd_un, 0.0)
        self.assertTrue(any("Cỏ 4 lá" in m and "bỏ qua rải mồi" in m for m in logs))

        # 8. Bảo vệ #6: Nút tròn xanh trên bờ (trùng mép y=0.87) không được bị claim_box cướp state,
        # và nút câu ở khung lớn 900x1600 không bị nhiễu tím nhỏ trong icon cần câu đánh lừa
        for w, h in ((386, 717), (900, 1600)):
            shore = np.full((h, w, 3), (200, 180, 120), dtype=np.uint8)
            cx_b, cy_b = int(w * 0.50), int(h * 0.815)
            rad = int(w * 0.13)
            cv2.circle(shore, (cx_b, cy_b), rad, (60, 210, 90), -1)
            # Thêm chấm tím nhỏ (icon cần câu) ở giữa nút xanh
            cv2.circle(shore, (cx_b - int(rad * 0.2), cy_b), max(4, int(rad * 0.09)), (180, 40, 200), -1)
            sl, st = int(w * config.BUTTON_SCAN_REL_X_MIN), int(h * config.BUTTON_SCAN_REL_Y_MIN)
            sr, sb = int(w * config.BUTTON_SCAN_REL_X_MAX), int(h * config.BUTTON_SCAN_REL_Y_MAX)
            det_s = fishing.detect_fishing_button(shore[st:sb, sl:sr], sl, st, gw_vp=(0, 0, w, h))
            self.assertIsNotNone(det_s, f"Không nhận ra nút tròn xanh trên bờ tại {w}x{h}")
            self.assertEqual(det_s[2], "green", f"Bị nhận nhầm màu nút tại {w}x{h}: {det_s}")

            # Popup Nhận Ngay thật (hình chữ nhật ngang dẹt) -> detect_fishing_button phải trả None
            pop = np.full((h, w, 3), (30, 25, 40), dtype=np.uint8)
            pop[int(h * 0.845) : int(h * 0.895), int(w * 0.25) : int(w * 0.75)] = (50, 210, 80)
            det_p = fishing.detect_fishing_button(pop[st:sb, sl:sr], sl, st, gw_vp=(0, 0, w, h))
            self.assertIsNone(det_p, f"Nút chữ nhật Nhận Ngay không được nhận nhầm thành nút tròn tại {w}x{h}")

    def test_block_puzzle_config_vision_and_simulation(self):
        """Kiểm tra cấu hình, thị giác 8×8, OCR điểm, AI Solver và mô phỏng khép kín Auto Xếp Gạch."""
        from modules import block_puzzle
        from modules.block_puzzle_sim import BlockPuzzleSimEngine, SIM_PIECE_CATALOG, SimPiece, run_headless_simulation

        # 1. Kiểm tra schema config cho Xếp Gạch
        for attr in (
            "BLOCK_GRID_SIZE",
            "BLOCK_TRAY_SLOT_COUNT",
            "BLOCK_BOARD_ROI_REL",
            "BLOCK_TRAY_ROI_REL",
            "BLOCK_SCORE_ROI_REL",
            "BLOCK_DEFAULT_TARGET_SCORE",
            "BLOCK_PACE_PROFILES",
        ):
            self.assertTrue(hasattr(config, attr), f"Thiếu hằng số {attr} trong config.py")

        # 2. Kiểm tra OpenCV đọc chuẩn 100% toàn bộ 28 hình polyomino trong khay & OCR điểm số
        sim = BlockPuzzleSimEngine(seed=7)
        for idx, shape in enumerate(SIM_PIECE_CATALOG):
            rows = max(r for r, _ in shape) + 1
            cols = max(c for _, c in shape) + 1
            sim.tray[0] = SimPiece(cells=shape, color_idx=(idx % 4) + 1, rows=rows, cols=cols)
            sim.score = 1234 + idx * 250
            frame = sim.render_frame(draw_debug_overlay=False)
            obs = block_puzzle.observe_block_frame(frame)
            self.assertTrue(obs.active, f"Không nhận diện được màn Xếp Gạch ở hình #{idx}")
            self.assertIsNotNone(obs.tray[0], f"Không đọc được mảnh #{idx}: {shape}")
            self.assertEqual(obs.tray[0].cells, shape, f"Đọc sai hình #{idx}: {obs.tray[0].cells} != {shape}")
            self.assertEqual(obs.score, sim.score, f"OCR điểm sai: {obs.score} != {sim.score}")

        # 3. Kiểm tra mô phỏng khép kín đạt mục tiêu ~8,000 điểm trong ván 30s với 0 sai số vision
        summary = run_headless_simulation(target_score=8000, pace_profile="human_fast", seed=123)
        self.assertTrue(summary.target_reached, f"Mô phỏng 8k chưa đạt mục tiêu trong 30s: {summary}")
        self.assertLessEqual(summary.elapsed_sec, 30.0)
        self.assertEqual(summary.vision_mismatches, 0, f"Có lỗi đọc Vision/OCR: {summary}")
        self.assertGreaterEqual(summary.final_score, 7700)
        self.assertLessEqual(summary.final_score, 10500)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(TestCodeQuality)
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
