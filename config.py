"""
Cấu hình toạ độ và thông số nhận diện cho Auto Câu Cá Đa Giả Lập.
Đo đạc chính xác theo tỉ lệ chuẩn màn hình dọc (Portrait 9:16) trên BlueStacks, LDPlayer, Nox, MuMu.
- Nút câu cá: Rel X = 0.406, Rel Y = 0.814 (Tâm nút câu)
- Nút Nhận Ngay: Rel X = 0.465, Rel Y = 0.870 (Nút nhận thưởng an toàn, tránh nút X)
- Thanh trượt minigame: X [0.200 -> 0.710], Y [0.660 -> 0.710]
"""

# ==============================================================================
# 1. TOẠ ĐỘ TỈ LỆ (THEO CHIỀU RỘNG & CAO CỦA CỬA SỔ GIẢ LẬP)
# ==============================================================================
# Tâm nút câu cá (Trên bờ / Dưới nước / Khi cá cắn) - Tọa độ mặc định / Fallback
BUTTON_REL_X: float = 0.500
BUTTON_REL_Y: float = 0.824

# Vùng quét tìm nút câu cá thích ứng (Smart Adaptive Button cho BlueStacks, LDPlayer, Nox, MuMu)
BUTTON_SCAN_REL_X_MIN: float = 0.350
BUTTON_SCAN_REL_X_MAX: float = 0.650
BUTTON_SCAN_REL_Y_MIN: float = 0.740
BUTTON_SCAN_REL_Y_MAX: float = 0.900

# Vùng thanh trượt mini-game kéo cá (Bao trọn 100% thanh trượt, đường ray và phao câu)
SLIDER_REL_X_MIN: float = 0.165
SLIDER_REL_X_MAX: float = 0.835
SLIDER_REL_Y_MIN: float = 0.605
SLIDER_REL_Y_MAX: float = 0.730

# Vị trí nút "Nhận Ngay" & vùng an toàn đóng popup
# (Nằm ngoài popup kỷ lục, trúng nút nhận thưởng cá thường, tuyệt đối không chạm nút X)
CLAIM_REL_X: float = 0.500
CLAIM_REL_Y: float = 0.870

# Vị trí tâm thẻ bài (Đóng popup "Kỷ Lục Đội Mới", "Cá Mới", "Kỷ Lục Cá Nhân")
CARD_REL_X: float = 0.500
CARD_REL_Y: float = 0.480

# Vị trí nút xác nhận giữa màn hình (Nút "Tiếp tục" / "Chia sẻ" / xác nhận thẻ bài đặc biệt)
CARD_CONFIRM_REL_Y: float = 0.720

# ==============================================================================
# 2. BÙ SAI SỐ VIỀN CỬA SỔ THEO TỪNG GIẢ LẬP
# ==============================================================================
# Thông số bù trừ viền: (title_bar_px, sidebar_left_px, sidebar_right_px)
# Tất cả các giả lập Android phổ biến trên Windows đều đặt thanh công cụ ở bên PHẢI (bên trái = 0px).
EMULATOR_VIEWPORT_OFFSETS: dict = {
    "bluestacks": (32, 0, 50),   # BlueStacks 5: thanh công cụ nằm bên phải ~50px
    "app player": (32, 0, 50),   # BlueStacks App Player
    "hd-player":  (32, 0, 50),   # BlueStacks 5 process
    "coc":        (32, 0, 50),   # Clash of Critters / coc multi-instance
    "critters":   (32, 0, 50),   # Clash of Critters
    "ldplayer":   (34, 0, 44),   # LDPlayer 9: thanh công cụ nằm bên phải ~44px
    "dnplayer":   (34, 0, 44),   # LDPlayer process
    "nox":        (32, 0, 46),   # NoxPlayer: thanh công cụ nằm bên phải ~46px
    "mumu":       (32, 0,  0),   # MuMu Player: không có sidebar cố định, thanh tab ~32px
    "nemu":       (32, 0,  0),   # MuMu Player process (NemuPlayer)
    "memu":       (32, 0, 44),   # MEmu: thanh công cụ nằm bên phải ~44px
}

# ==============================================================================
# 3. DẢI MÀU HSV & NGƯỠNG NHẬN DIỆN
# ==============================================================================
# Trạng thái 1: Nút xanh lá sẵn sàng thả cần (Trên bờ)
HSV_READY_GREEN_LOWER = [35, 70, 70]
HSV_READY_GREEN_UPPER = [85, 255, 255]
GREEN_PX_THRESHOLD: int = 400

# Trạng thái 2: Nút xám dưới nước (Cần đã thả, đang chờ cá đớp)
# Màu xám có độ bão hòa rất thấp (S < 50) và độ sáng vừa phải (80 <= V <= 220)
GREY_SATURATION_MAX: int = 50
GREY_VALUE_MIN: int = 80
GREY_VALUE_MAX: int = 220
GREY_PX_THRESHOLD: int = 600

# Trạng thái 3: Nút tím rực khi cá cắn câu thật sự & trong trận kéo cá
HSV_BITE_PURPLE_LOWER = [125, 70, 90]
HSV_BITE_PURPLE_UPPER = [175, 255, 255]
PURPLE_PX_THRESHOLD: int = 700

# Trạng thái 4: Ô vàng mục tiêu trên thanh trượt
HSV_YELLOW_LOWER = [15, 70, 90]
HSV_YELLOW_UPPER = [38, 255, 255]

# Phao đỏ di chuyển trên thanh trượt (quét 2 dải đỏ của HSV)
HSV_RED_LOWER1 = [0, 90, 90]
HSV_RED_UPPER1 = [12, 255, 255]
HSV_RED_LOWER2 = [168, 90, 90]
HSV_RED_UPPER2 = [180, 255, 255]

# ==============================================================================
# 4. GIỚI HẠN THỜI GIAN AN TOÀN
# ==============================================================================
# Timeout tối đa cho 1 ván kéo cá (MINIGAME_SLIDER).
# Nếu vượt quá giới hạn này mà vẫn chưa kết thúc -> tự động thu cần và nhận thưởng.
# Giá trị 45s là phao cứu sinh an toàn đủ cho cả cá kỷ lục kéo dài 30s trong game.
MINIGAME_MAX_DURATION: int = 45

# ==============================================================================
# 4B. CẤU HÌNH CLICK NGẦM WIN32 (POSTMESSAGE) & CHUẨN HÓA QUÉT PHAO CÂU CÁ
# ==============================================================================
FISHING_WIN32_BG_FAST_HOLD_RANGE: tuple = (0.014, 0.022)
FISHING_WIN32_BG_TOUCH_HOLD_RANGE: tuple = (0.045, 0.065)
FISHING_WIN32_BG_JITTER_PX: int = 2
WIN32_BG_TAP_HOLD_RANGE: tuple = (0.065, 0.085)
WIN32_BG_SWIPE_STEP_MS: int = 16
WIN32_BG_SWIPE_SETTLE_MS: int = 50
FISHING_RENDER_CHILD_CLASSES: tuple = (
    "RenderWindow",
    "BlueStacksApp",
    "BlueStacks Android PluginAndroid",
    "nemuwin",
    "subwin",
    "Qt5QWindowIcon",
    "Qt5152QWindowIcon",
    "Qt5154QWindowIcon",
    "ScreenBoardClassWindow",
)
FISHING_RENDER_CHILD_TITLES: tuple = (
    "TheRender",
    "BlueStacks Android PluginAndroid",
    "_ctl.Window",
    "HD-Player",
    "nemuwin",
    "subwin",
)

# Ngưỡng nhận diện thanh trượt câu cá chuẩn hóa theo tỉ lệ kích thước vùng slider (rw, rh)
FISHING_YELLOW_MIN_AREA_RATIO: float = 0.00028
FISHING_YELLOW_MIN_H_RATIO: float = 0.085
FISHING_YELLOW_MAX_W_RATIO: float = 0.435
FISHING_YELLOW_MIN_W_RATIO: float = 0.025
FISHING_YELLOW_MERGE_GAP_RATIO: float = 0.087
FISHING_SLIDER_MARGIN_LEFT_RATIO: float = 0.040
FISHING_SLIDER_MARGIN_RIGHT_RATIO: float = 0.027
FISHING_BOBBER_MIN_AREA_RATIO: float = 0.00140
FISHING_BOBBER_MIN_W_RATIO: float = 0.030
FISHING_BOBBER_MIN_H_RATIO: float = 0.055
FISHING_BOBBER_MAX_JUMP_RATIO: float = 0.285
FISHING_YELLOW_LOCK_MAX_SHIFT_RATIO: float = 0.080
FISHING_YELLOW_LOCK_MIN_OVERLAP_RATIO: float = 0.45
FISHING_CLAIM_CHECK_INTERVAL_ACTIVE: float = 0.35
FISHING_CLAIM_CHECK_INTERVAL_IDLE: float = 0.15
FISHING_BTN_MIN_AREA_RATIO: float = 0.060
FISHING_BTN_MIN_DIM_RATIO: float = 0.250

# ==============================================================================
# 4C. CẤU HÌNH TỰ ĐỘNG RẢI MỒI CÂU CÁ (AUTO BAIT / LUCK LEVEL 1..8)
# ==============================================================================
# Vùng đọc số Cấp Vận May (1..8) trên biểu tượng Cỏ 4 lá (góc dưới trái)
FISHING_CLOVER_ROI_REL = (0.055, 0.725, 0.160, 0.795)
FISHING_CLOVER_DIGIT_MAX_SAT: int = 130
FISHING_CLOVER_DIGIT_MIN_VAL: int = 230
FISHING_CLOVER_DIGIT_MATCH_THRESHOLD: float = 0.55

# Tọa độ bấm Túi mồi & vùng đọc số lượng mồi trong kho (góc dưới phải)
FISHING_BAIT_BTN_REL_X: float = 0.885
FISHING_BAIT_BTN_REL_Y: float = 0.760
FISHING_BAIT_COUNT_ROI_REL = (0.815, 0.775, 0.955, 0.815)
FISHING_BAIT_COUNT_MAX_SAT: int = 65
FISHING_BAIT_COUNT_MIN_VAL: int = 200
FISHING_BAIT_COUNT_MATCH_THRESHOLD: float = 0.48

# Popup rải mồi: khung trắng xác nhận popup + nút xanh 'Rải Mồi' (tránh tuyệt đối nút vàng 'Báo cho đội' ở dưới)
FISHING_BAIT_POPUP_WHITE_ROI_REL = (0.620, 0.445, 0.950, 0.560)
FISHING_BAIT_POPUP_WHITE_MIN_RATIO: float = 0.40
FISHING_BAIT_SCATTER_ROI_REL = (0.640, 0.565, 0.940, 0.628)
FISHING_BAIT_SCATTER_GREEN_MIN_RATIO: float = 0.30
FISHING_BAIT_SCATTER_BTN_REL_X: float = 0.790
FISHING_BAIT_SCATTER_BTN_REL_Y: float = 0.596
FISHING_BAIT_DISMISS_REL_X: float = 0.300
FISHING_BAIT_DISMISS_REL_Y: float = 0.550

# Thời gian chờ & giới hạn an toàn chống phí mồi
FISHING_BAIT_RETRY_READ_WAIT_SEC: float = 0.25
FISHING_BAIT_POPUP_OPEN_WAIT_SEC: float = 0.45
FISHING_BAIT_POPUP_OPEN_RETRIES: int = 3
FISHING_BAIT_POPUP_RETRY_WAIT_SEC: float = 0.60
FISHING_BAIT_ANIM_WAIT_SEC: float = 2.60
FISHING_BAIT_NEXT_BAG_DELAY_SEC: float = 0.85
FISHING_BAIT_RETRY_COOLDOWN_SEC: float = 60.0
FISHING_BAIT_MAX_PER_PASS: int = 4

# ==============================================================================
# 5. TOẠ ĐỘ & CẤU HÌNH CHO AUTO RALLY (SA HẢI MÊ THÀNH - GOLDRUSH)
# ==============================================================================
# A. Toạ độ tỉ lệ trong Popup Chi Tiết Rally ("Đơn Vị Tiêu Chuẩn / Xung Kích")
# Tâm nút Back nhỏ kế bên nút tham gia (góc dưới bên trái) để đóng popup về Mapview (tránh xa nút X ở giữa)
RALLY_POPUP_BACK_X: float = 0.085
RALLY_POPUP_BACK_Y: float = 0.940

# Vùng kiểm tra nút lớn ở đáy popup: (Rel X: 0.20 -> 0.95, Rel Y: 0.90 -> 0.97)
RALLY_MAIN_BTN_REL_X_MIN: float = 0.200
RALLY_MAIN_BTN_REL_X_MAX: float = 0.950
RALLY_MAIN_BTN_REL_Y_MIN: float = 0.900
RALLY_MAIN_BTN_REL_Y_MAX: float = 0.970

# B. Toạ độ tỉ lệ Popup Nhận Quà ("Tổng Tấn Công đã hoàn tất!")
# Tâm nút "Xác Nhận" màu xanh lá
RALLY_CLAIM_REWARD_X: float = 0.500
RALLY_CLAIM_REWARD_Y: float = 0.838

# Vùng kiểm tra nút "Xác Nhận" nhận quà
RALLY_REWARD_BTN_REL_X_MIN: float = 0.350
RALLY_REWARD_BTN_REL_X_MAX: float = 0.650
RALLY_REWARD_BTN_REL_Y_MIN: float = 0.800
RALLY_REWARD_BTN_REL_Y_MAX: float = 0.880

# Ngưỡng pixel & dải màu cho nút "Xác Nhận" nhận quà (Chống nhận diện nhầm viền thẻ/thanh máu)
HSV_RALLY_REWARD_GREEN_LOWER = [40, 110, 110]
HSV_RALLY_REWARD_GREEN_UPPER = [80, 255, 255]
RALLY_REWARD_GREEN_RATIO: float = 0.22

# C. Toạ độ tỉ lệ Màn hình Chat & Chế độ Sa Hải Dune (Chat Liên Minh)
# Nút bong bóng Chat trên Mapview (góc dưới bên phải) và vùng kiểm tra badge đỏ
RALLY_CHAT_ICON_X: float = 0.927
RALLY_CHAT_ICON_Y: float = 0.770
RALLY_CHAT_BADGE_REL_X_MIN: float = 0.880
RALLY_CHAT_BADGE_REL_X_MAX: float = 0.990
RALLY_CHAT_BADGE_REL_Y_MIN: float = 0.710
RALLY_CHAT_BADGE_REL_Y_MAX: float = 0.800
RALLY_CHAT_BADGE_MIN_RATIO: float = 0.008

# Tab "Liên Minh" bên trái khung Chat (hỗ trợ cả trường hợp có tab Thế Giới ở trên cùng đẩy Liên Minh xuống slot 2)
RALLY_CHAT_LIEN_MINH_TAB_X: float = 0.110
RALLY_CHAT_LIEN_MINH_TAB_Y: float = 0.119
RALLY_CHAT_LIEN_MINH_TAB_Y_SLOT2: float = 0.245
RALLY_CHAT_TAB_REL_X_MIN: float = 0.030
RALLY_CHAT_TAB_REL_X_MAX: float = 0.180
RALLY_CHAT_TAB_PURPLE_RATIO: float = 0.28
RALLY_CHAT_TAB_MATCH_THRESHOLD: float = 0.68
RALLY_CHAT_TAB_GRAY_MATCH_THRESHOLD: float = 0.78
RALLY_CHAT_TAB_GOLD_MIN_RATIO: float = 0.15
RALLY_CHAT_TAB_REF_HEIGHT: float = 715.0
RALLY_CHAT_TAB_SCAN_Y_MAX: float = 0.850

# Tọa độ khoảng trống phía trên đỉnh khung Chat để đóng Chat an toàn (tránh xa nút [X] ở đáy Y=0.955)
RALLY_CHAT_CLOSE_X: float = 0.500
RALLY_CHAT_CLOSE_Y: float = 0.030

# Nhận diện khung Chat đang mở (Send button xanh + nền trắng tin nhắn + đáy tối)
RALLY_CHAT_SEND_REL_X_MIN: float = 0.720
RALLY_CHAT_SEND_REL_X_MAX: float = 0.960
RALLY_CHAT_SEND_REL_Y_MIN: float = 0.820
RALLY_CHAT_SEND_REL_Y_MAX: float = 0.920
RALLY_CHAT_SEND_GREEN_RATIO: float = 0.18

RALLY_CHAT_BODY_REL_X_MIN: float = 0.220
RALLY_CHAT_BODY_REL_X_MAX: float = 0.900
RALLY_CHAT_BODY_REL_Y_MIN: float = 0.150
RALLY_CHAT_BODY_REL_Y_MAX: float = 0.800
RALLY_CHAT_BODY_LIGHT_RATIO: float = 0.42

# Vùng quét các nút "Tham gia" màu xanh lá trong khung chat
CHAT_MESSAGES_REL_X_MIN: float = 0.280
CHAT_MESSAGES_REL_X_MAX: float = 0.900
CHAT_MESSAGES_REL_Y_MIN: float = 0.140
CHAT_MESSAGES_REL_Y_MAX: float = 0.820

# Lọc hình học nút "Tham gia" nằm ngang trong Chat (loại nút Gửi hình tròn, icon nhỏ & bong bóng chat xanh nõn chuối)
HSV_CHAT_JOIN_GREEN_LOWER = [39, 70, 70]
HSV_CHAT_JOIN_GREEN_UPPER = [85, 255, 255]
RALLY_CHAT_BTN_MIN_W_RATIO: float = 0.250
RALLY_CHAT_BTN_MIN_H_RATIO: float = 0.015
RALLY_CHAT_BTN_MAX_H_RATIO: float = 0.065
RALLY_CHAT_BTN_MIN_ASPECT: float = 2.5
RALLY_CHAT_BTN_TAP_Y_RATIO: float = 0.44
RALLY_CHAT_CARD_PURPLE_MIN_RATIO: float = 0.12
HSV_CHAT_CARD_GOLD_LOWER = [12, 80, 100]
HSV_CHAT_CARD_GOLD_UPPER = [34, 255, 255]
HSV_CHAT_CARD_BLUE_LOWER = [92, 80, 90]
HSV_CHAT_CARD_BLUE_UPPER = [119, 255, 255]

# Thông số vuốt chống trôi tin nhắn trong Chat:
# - Vuốt lên: êm và vừa phải (tránh fling nhảy cóc thẻ Rally)
# - Vuốt xuống đáy: quãng dài & dứt khoát hơn để luôn chạm tận đáy kể cả khi có tin mới hoặc chưa hiện nút '>>'
RALLY_CHAT_SWIPE_X: float = 0.560
RALLY_CHAT_SWIPE_TOP_Y: float = 0.300
RALLY_CHAT_SWIPE_BOTTOM_Y: float = 0.660
RALLY_CHAT_SWIPE_DURATION_MS: int = 600
RALLY_CHAT_SWIPE_DOWN_TOP_Y: float = 0.160
RALLY_CHAT_SWIPE_DOWN_BOTTOM_Y: float = 0.800
RALLY_CHAT_SWIPE_DOWN_DURATION_MS: int = 140
RALLY_CHAT_SCROLL_UP_STEPS: int = 3

# Vùng quét nút mũi tên tím cuộn xuống tin nhắn mới nhất trong Chat (góc dưới phải)
CHAT_SCROLL_BTN_REL_X_MIN: float = 0.840
CHAT_SCROLL_BTN_REL_X_MAX: float = 0.960
CHAT_SCROLL_BTN_REL_Y_MIN: float = 0.700
CHAT_SCROLL_BTN_REL_Y_MAX: float = 0.785
HSV_CHAT_SCROLL_PURPLE_LOWER = [125, 80, 100]
HSV_CHAT_SCROLL_PURPLE_UPPER = [160, 255, 255]

# Chu kỳ & độ trễ riêng cho chế độ Dune (Camp cố định trong Chat Liên Minh)
RALLY_DELAY_AFTER_CHAT_OPEN: float = 1.15
RALLY_DELAY_AFTER_TAB_CLICK: float = 0.75
RALLY_DELAY_AFTER_CHAT_SCROLL: float = 0.75
RALLY_DELAY_AFTER_CHAT_CLOSE: float = 0.45
RALLY_DUNE_DRIFT_SCROLL_INTERVAL: float = 8.0
RALLY_DUNE_TAP_COOLDOWN: float = 8.0
RALLY_DUNE_FULL_CARD_COOLDOWN: float = 45.0
RALLY_DUNE_CARD_DIFF_THRESHOLD: float = 12.0
RALLY_DUNE_CHAT_OPEN_WARN_STREAK: int = 5
RALLY_DUNE_SKIP_LOG_INTERVAL: float = 4.0

# Chế độ chụp ngầm ADB (cho Auto Rally & Auto Phiêu Lưu khi che/minimize giả lập)
ADB_SCREENCAP_TIMEOUT: float = 4.0
ADB_CAPTURE_CACHE_TTL: float = 0.35

# D. Dải màu & ngưỡng nhận diện cho Rally
HSV_RALLY_GREEN_LOWER = [35, 70, 70]
HSV_RALLY_GREEN_UPPER = [85, 255, 255]
RALLY_SCALE_FACTORS = [1.00, 1.04, 0.96, 1.08, 0.92, 0.88, 0.84, 0.80, 1.15]
RALLY_FULL_TILE_RADIUS: int = 30
RALLY_TIMER_MATCH_THRESHOLD: float = 0.55
RALLY_TIMER_AVATAR_OFFSET_Y: float = 0.85

# F. Cấu hình thời gian chờ (Delays - Đơn vị: Giây)
# Ngưỡng bảng danh sách nhiều Rally (Type A - hỗ trợ 30+ Rally tại Dune)
# Vuốt quãng ngắn (~0.34 chiều cao) & êm (780ms) để hạn chế quán tính fling mà vẫn gối đầu >1 thẻ và kéo hết 30+ Rally
RALLY_TYPE_A_MAX_SCROLLS: int = 26
RALLY_TYPE_A_SWIPE_TOP_Y: float = 0.330
RALLY_TYPE_A_SWIPE_BOTTOM_Y: float = 0.670
RALLY_TYPE_A_SWIPE_DURATION_MS: int = 780
RALLY_TYPE_A_END_DIFF_THRESHOLD: float = 2.2
RALLY_TYPE_A_END_ALIGNED_DIFF_THRESHOLD: float = 4.5
RALLY_TYPE_A_BTN_Y_MIN: float = 0.200
RALLY_TYPE_A_BTN_Y_MAX: float = 0.910
RALLY_TYPE_A_BTN_TAP_Y_RATIO: float = 0.48
HSV_RALLY_TYPE_A_GREEN_LOWER = [35, 85, 85]
HSV_RALLY_TYPE_A_GREEN_UPPER = [85, 255, 255]
RALLY_TYPE_A_LOW_HDR_MID_Y1: float = 0.115
RALLY_TYPE_A_LOW_HDR_MID_Y2: float = 0.160
RALLY_TYPE_A_SETTLE_DELAY: float = 0.45
RALLY_TYPE_A_SETTLE_STEP_DELAY: float = 0.12
RALLY_TYPE_A_SETTLE_DIFF_THRESHOLD: float = 1.0
RALLY_TYPE_A_SETTLE_MAX_CHECKS: int = 6
RALLY_TYPE_A_CLOSE_COOLDOWN: float = 1.5
RALLY_DUNE_REPEAT_CARD_WINDOW: float = 15.0

RALLY_DELAY_AFTER_BACK_CLICK: float = 0.80
RALLY_DELAY_AFTER_CLAIM_REWARD: float = 2.20
RALLY_DELAY_AFTER_CHAT_CLICK: float = 1.20
RALLY_DELAY_AFTER_SCROLL_CLICK: float = 0.40
RALLY_DELAY_IDLE_SLEEP: float = 0.40
RALLY_SCAN_INTERVAL: float = 0.40
RALLY_FULL_TILE_COOLDOWN: float = 20.0
RALLY_JOINED_COOLDOWN: float = 20.0

# ==============================================================================
# 6. CẤU HÌNH CHO AUTO PHIÊU LƯU CỔ VẬT (RELIC ADVENTURE)
# ==============================================================================
# Toạ độ tỉ lệ chuẩn (Game Viewport 9:16)
# Nút "Bắt Đầu Phiêu Lưu!" tại sảnh chính (Hình 6)
PHIEULUU_START_REL_X: float = 0.570
PHIEULUU_START_REL_Y: float = 0.855

# Nút "Tiến Lên" trong mê cung (Hình 3, 4)
PHIEULUU_ADVANCE_REL_X: float = 0.505
PHIEULUU_ADVANCE_REL_Y: float = 0.820

# Nút "Chiến Đấu" khi gặp quái vật (Hình 2)
PHIEULUU_FIGHT_REL_X: float = 0.700
PHIEULUU_FIGHT_REL_Y: float = 0.795

# Nút "Rút Lui" / "Retreat" khi gặp quái vật Zobo (góc dưới bên trái)
PHIEULUU_FLEE_REL_X: float = 0.255
PHIEULUU_FLEE_REL_Y: float = 0.785

# Nút "Ba lô" / "Backpack" để kiểm tra cổ vật trước khi quyết định
PHIEULUU_BAG_BTN_REL_X: float = 0.095
PHIEULUU_BAG_BTN_REL_Y: float = 0.502

# Nút "Chấp Nhận" khi kết toán / thất bại (Hình 7)
PHIEULUU_SETTLE_REL_X: float = 0.500
PHIEULUU_SETTLE_REL_Y: float = 0.925

# Nút "Mở Tất Cả" khi mở nhộng quà mốc (Hình 22 - nút vàng bên phải)
PHIEULUU_UNBOX_REL_X: float = 0.735
PHIEULUU_UNBOX_REL_Y: float = 0.880

# Nút "OK" khi nhận thưởng quà mốc hoàn tất (Hình 23 - nút xanh lá ở giữa)
PHIEULUU_OK_REL_X: float = 0.500
PHIEULUU_OK_REL_Y: float = 0.895

# Nút "Xác Nhận" bảng nhận thưởng Pet (nút xanh lá rộng ngang ở đáy màn hình)
PHIEULUU_CONFIRM_REL_X: float = 0.500
PHIEULUU_CONFIRM_REL_Y: float = 0.897
PHIEULUU_CONFIRM_ROI_REL = (0.04, 0.82, 0.96, 0.96)
HSV_PHIEULUU_CONFIRM_GREEN_LOWER = [35, 100, 120]
HSV_PHIEULUU_CONFIRM_GREEN_UPPER = [80, 255, 255]
PHIEULUU_CONFIRM_MIN_W_RATIO: float = 0.55
PHIEULUU_CONFIRM_MIN_H_RATIO: float = 0.035
PHIEULUU_CONFIRM_MAX_H_RATIO: float = 0.120
PHIEULUU_CONFIRM_MIN_ASPECT: float = 4.0
PHIEULUU_CONFIRM_MIN_FILL: float = 0.75
PHIEULUU_CONFIRM_CENTER_X_MIN: float = 0.40
PHIEULUU_CONFIRM_CENTER_X_MAX: float = 0.60

# Vị trí an toàn đóng popup bảo vật & giải phóng giao diện
# Lưu ý: Tuyệt đối KHÔNG chạm tại Y >= 0.88 ở giữa màn hình (X=0.50) vì đó là vị trí nút 'X' thoát trận của mê cung!
# Đặt lệch sang lề trái trên (X=0.15, Y=0.35) đảm bảo đóng popup an toàn 100% mà không bao giờ bấm trúng nút 'X'.
PHIEULUU_DISMISS_REL_X: float = 0.150
PHIEULUU_DISMISS_REL_Y: float = 0.350

# Thời gian chờ (Delays - giây)
# Chờ hoạt ảnh bước đi khi bấm Tiến Lên (~2s theo yêu cầu)
PHIEULUU_DELAY_AFTER_ADVANCE: float = 2.00

# Chờ 1s timing trước khi chạm đóng popup bảo vật (yêu cầu: "timing 1s để nó bảo là chạm vào màn hình để tiếp tục")
PHIEULUU_DELAY_POPUP_TIMING: float = 1.05

# Chờ sau khi đóng popup bảo vật
PHIEULUU_DELAY_AFTER_DISMISS: float = 0.60

# Chờ hoạt ảnh chiến đấu kết thúc
PHIEULUU_DELAY_AFTER_FIGHT: float = 1.80

# Chờ sau khi bấm Bắt Đầu Phiêu Lưu vào màn
PHIEULUU_DELAY_AFTER_START: float = 2.00

# Chờ sau khi bấm Chấp Nhận kết toán thoát ra ngoài để lặp lại từ đầu (~2s theo yêu cầu)
PHIEULUU_DELAY_AFTER_RESET: float = 2.00

# Chờ hoạt ảnh mở nhộng quà mốc (~3.5s theo yêu cầu người dùng)
PHIEULUU_DELAY_AFTER_UNBOX: float = 3.60

# Chờ sau khi bấm OK đóng bảng quà mốc
PHIEULUU_DELAY_AFTER_OK: float = 1.30
# Chờ sau khi bấm Xác Nhận đóng bảng nhận thưởng Pet
PHIEULUU_DELAY_AFTER_CONFIRM: float = 1.30

# Cơ chế Chống Treo (Watchdog / Anti-stuck)
PHIEULUU_WATCHDOG_UNKNOWN_TIMEOUT: float = 3.50    # Chạm an toàn nếu không rõ trạng thái sau 3.5s
PHIEULUU_SAME_STATE_MAX_RETRIES: int = 4           # Số lần bấm lại tối đa nếu trạng thái không đổi

# Độ trễ thao tác với Balo & Rút lui
PHIEULUU_DELAY_AFTER_MONSTER_SETTLE: float = 0.35
PHIEULUU_DELAY_AFTER_BAG_OPEN: float = 0.75
PHIEULUU_DELAY_AFTER_BAG_SCROLL: float = 0.45
PHIEULUU_DELAY_AFTER_BAG_CLOSE: float = 0.30
PHIEULUU_DELAY_AFTER_FLEE: float = 1.60

# Chiến lược & Quy tắc EV (Expected Value) cho Smart Artifact Adventure
PHIEULUU_DEFAULT_STRATEGY: str = "silver_ev"
PHIEULUU_STRATEGIES = ("silver_ev", "smart_hybrid", "protect_s", "always_fight")
PHIEULUU_VALID_MULTIPLIERS = (1, 2, 5, 10, 20, 50, 100, 200, 500)
PHIEULUU_DEFAULT_TORCH_BONUS: int = 0
PHIEULUU_MAX_EFFECTIVE_STAGE: int = 28
PHIEULUU_LOSS_DROP_RATIO: float = 0.30
PHIEULUU_LOSS_MIN_ITEMS: int = 1
PHIEULUU_BUFF_ALWAYS_FIGHT: bool = True
PHIEULUU_FAILSAFE_ACTION: str = "FIGHT"
PHIEULUU_ADVANCE_CYAN_MIN_H_RATIO: float = 0.60
PHIEULUU_ADVANCE_CYAN_ASPECT_MIN: float = 0.55
PHIEULUU_ADVANCE_CYAN_ASPECT_MAX: float = 1.65
PHIEULUU_BAG_ICON_MATCH_THRESHOLD: float = 0.55

# Bảng kỳ vọng tổng xu bạc thu được tới lần gặp Zobo tiếp theo (theo Effective Stage 2..28+, mốc 1x)
PHIEULUU_TOTAL_GAIN_BY_STAGE = {
    2: 1542.1047,
    3: 1659.0872,
    4: 1896.5996,
    5: 2187.5420,
    6: 2456.4708,
    7: 2732.0216,
    8: 3024.3976,
    9: 3360.7980,
    10: 3776.0856,
    11: 4267.1020,
    12: 4779.7288,
    13: 5291.9020,
    14: 5841.9172,
    15: 6344.6516,
    16: 6779.4160,
    17: 7132.5632,
    18: 7544.0064,
    19: 8018.6176,
    20: 8432.9896,
    21: 8850.0216,
    22: 9264.7996,
    23: 9725.1336,
    24: 10161.5696,
    25: 10483.8496,
    26: 10803.0496,
    27: 11004.6496,
    28: 11094.2496,
}

# Giá trị ước lượng fallback (mốc 1x) theo màu độ hiếm nếu không đọc được số xu dưới thẻ
PHIEULUU_RARITY_FALLBACK_VALUES = {
    "blue": 480.0,
    "purple": 1800.0,
    "gold": 3150.0,
    "red": 7500.0,
    "unknown": 1000.0,
}

# ROIs tỉ lệ chuẩn (Game Viewport 9:16) cho nhận diện đa ngôn ngữ & đọc chỉ số
PHIEULUU_STAGE_ROI_REL = (0.150, 0.006, 0.880, 0.055)
PHIEULUU_DUNGEON_MULT_ROI_REL = (0.380, 0.050, 0.620, 0.110)
PHIEULUU_LOBBY_MULT_ROI_REL = (0.680, 0.765, 0.900, 0.822)
PHIEULUU_TORCH_LV_ROI_REL = (0.760, 0.860, 0.970, 0.935)
PHIEULUU_WINRATE_ROI_REL = (0.500, 0.780, 0.970, 0.925)
PHIEULUU_WINRATE_CORE_X_MIN: float = 0.10
PHIEULUU_WINRATE_CORE_X_MAX: float = 0.88
PHIEULUU_WINRATE_DARK_V_MAX: int = 130
PHIEULUU_WINRATE_MIN_DARK_FRAC: float = 0.35
PHIEULUU_WINRATE_BRIGHT_V_MIN: int = 165
PHIEULUU_WINRATE_MIN_BRIGHT_FRAC: float = 0.05
PHIEULUU_WINRATE_TEXT_THRESHOLDS = (160, 180, 145)
PHIEULUU_WINRATE_PCT_MATCH_THRESHOLD: float = 0.42
PHIEULUU_WINRATE_DIGIT_MATCH_THRESHOLD: float = 0.48

# Lưới ô cổ vật trong Popup Balo (tự mở rộng 1..9 hàng x 4 cột neo ngay trên nút Ba lô)
PHIEULUU_BAG_POPUP_ROI_REL = (0.025, 0.130, 0.620, 0.430)
PHIEULUU_BAG_ROW_Y_RELS = ((0.123, 0.156), (0.209, 0.242), (0.295, 0.328), (0.382, 0.415))
PHIEULUU_BAG_COL_X_RELS = ((0.055, 0.170), (0.200, 0.315), (0.350, 0.465), (0.495, 0.610))
PHIEULUU_BAG_CARD_Y_RELS = ((0.066, 0.156), (0.152, 0.242), (0.238, 0.328), (0.324, 0.415))
PHIEULUU_BAG_CARD_X_RELS = ((0.030, 0.160), (0.175, 0.305), (0.322, 0.452), (0.468, 0.598))
PHIEULUU_BAG_ROW_STRIDE_Y: float = 0.086
PHIEULUU_BAG_MAX_ROWS: int = 9
PHIEULUU_BAG_MIN_VISIBLE_ROW_Y2: float = 0.035
PHIEULUU_BAG_TOP_CLIPPED_Y_THRESHOLD: float = 0.015
PHIEULUU_BAG_DUNGEON_BTN_REL_Y: float = 0.867
PHIEULUU_PILL_WHITE_MIN_V: int = 150
PHIEULUU_BAG_RETRY_WHITE_MIN_V: int = 130
PHIEULUU_PILL_WHITE_MAX_S: int = 85
PHIEULUU_PILL_MIN_DARK_RATIO: float = 0.12
PHIEULUU_BAG_ANCHOR_REF_X: float = 0.092
PHIEULUU_BAG_MAX_X_SHIFT: float = 0.030
PHIEULUU_BAG_ANCHOR_REF_Y: float = 0.504
PHIEULUU_BAG_DUNGEON_MIN_Y: float = 0.650

# Thông số vuốt cuộn Balo khi có > 12..16 món
PHIEULUU_BAG_SWIPE_X_REL: float = 0.315
PHIEULUU_BAG_SWIPE_TOP_Y_REL: float = 0.220
PHIEULUU_BAG_SWIPE_BOTTOM_Y_REL: float = 0.395
PHIEULUU_BAG_SWIPE_DURATION_MS: int = 450
PHIEULUU_BAG_MAX_SCROLLS: int = 5
PHIEULUU_BAG_SCROLL_DIFF_THRESHOLD: float = 4.5

# Ngưỡng HSV nhận diện độ hiếm (Blue, Purple, Gold, Red) & huy hiệu Grade S
HSV_PHIEULUU_RARITY_BLUE_LOWER = [95, 95, 110]
HSV_PHIEULUU_RARITY_BLUE_UPPER = [118, 255, 255]
HSV_PHIEULUU_RARITY_PURPLE_LOWER = [130, 110, 95]
HSV_PHIEULUU_RARITY_PURPLE_UPPER = [155, 255, 255]
HSV_PHIEULUU_RARITY_GOLD_LOWER = [15, 115, 150]
HSV_PHIEULUU_RARITY_GOLD_UPPER = [32, 255, 255]
HSV_PHIEULUU_RARITY_RED_LOWER1 = [0, 120, 140]
HSV_PHIEULUU_RARITY_RED_UPPER1 = [10, 255, 255]
HSV_PHIEULUU_RARITY_RED_LOWER2 = [170, 120, 140]
HSV_PHIEULUU_RARITY_RED_UPPER2 = [180, 255, 255]

HSV_PHIEULUU_GRADE_S_LOWER1 = [150, 75, 100]
HSV_PHIEULUU_GRADE_S_UPPER1 = [180, 255, 255]
HSV_PHIEULUU_GRADE_S_LOWER2 = [150, 75, 100]
HSV_PHIEULUU_GRADE_S_UPPER2 = [180, 255, 255]
PHIEULUU_GRADE_S_BADGE_Y_RATIO: float = 0.46
PHIEULUU_GRADE_S_BADGE_X_RATIO: float = 0.54
PHIEULUU_GRADE_S_MIN_PX: int = 18
PHIEULUU_GRADE_S_MATCH_THRESHOLD: float = 0.58
PHIEULUU_DIGIT_MATCH_THRESHOLD: float = 0.48
PHIEULUU_DIGIT_MIN_SCORE_LOWRES: float = 0.42
PHIEULUU_MULT_MIN_COMP_HEIGHT_RATIO: float = 0.22
PHIEULUU_COIN_MAX_LEFT_RATIO: float = 0.44
PHIEULUU_DIGIT_MERGE_ASPECT_THRESHOLD: float = 1.08
PHIEULUU_STAGE_BADGE18_X_MIN: float = 0.670
PHIEULUU_STAGE_PLUS_GAP_RATIO: float = 1.60

# ==============================================================================
# 7. CẤU HÌNH ĐA GIẢ LẬP (MULTI-INSTANCE ADB & HOTKEY)
# ==============================================================================
ADB_SOCKET_PING_TIMEOUT: float = 0.08
ADB_CONNECT_TIMEOUT: float = 2.0
ADB_COMMON_PORTS = [
    ("LDPlayer", "5555"),
    ("LDPlayer 2", "5557"),
    ("LDPlayer 3", "5559"),
    ("LDPlayer 4", "5561"),
    ("LDPlayer 5", "5563"),
    ("MuMu Player", "7555"),
    ("MuMu Player 12", "16384"),
    ("MuMu Player 12 #2", "16416"),
    ("MuMu Player 12 #3", "16448"),
    ("MuMu Player 12 #4", "16480"),
    ("NoxPlayer", "62001"),
    ("NoxPlayer 2", "62025"),
    ("NoxPlayer 3", "62026"),
    ("NoxPlayer 4", "62027"),
    ("MEmu", "21503"),
    ("MEmu 2", "21513"),
    ("MEmu 3", "21523"),
    ("MEmu 4", "21533"),
]
AVAILABLE_HOTKEYS = ["F8", "F9", "F10", "F11", "Tắt"]
DEFAULT_HOTKEY: str = "F8"

# ==============================================================================
# 8. CẤU HÌNH AUTO ZOBO SHOOTER (SĂN BẮN ZOBO - 1× FARM & 200× SHAMAN)
# ==============================================================================
# Chế độ con hỗ trợ: "dry_run", "farm_1x", "hunt_200x", "auto_full"
ZOBO_DEFAULT_SUBMODE: str = "farm_1x"
ZOBO_USE_ENRAGE_IN_200X_DEFAULT: bool = False
ZOBO_USE_ENRAGE_IN_1X: bool = True
ZOBO_ENRAGE_DURATION_SEC: float = 20.0
ZOBO_DEFAULT_MAX_FIRE_SEC: float = 8.0
ZOBO_200X_EST_COINS_PER_SEC: float = 686.0
ZOBO_200X_ENRAGE_SPEED_MULT: float = 2.5
ZOBO_FARM_1X_DURATION_SEC: float = 180.0
ZOBO_SCAN_DURATION_SEC: float = 3.50
ZOBO_CONFIRM_FRAMES: int = 2
ZOBO_MISSING_FRAMES_TO_EXIT: int = 2
ZOBO_MIN_FIGHT_BEFORE_KS_CHECK_SEC: float = 1.00
ZOBO_SHAMAN_MISSING_EXIT_SEC: float = 0.95
ZOBO_SHAMAN_MISSING_EXIT_SEC_MSS: float = 1.80
ZOBO_LOCAL_ROI_HALF_PX: int = 165
ZOBO_MONITOR_POLL_INTERVAL_MSS: float = 0.015
ZOBO_MONITOR_POLL_INTERVAL_ADB: float = 0.080
ZOBO_ARENA_ENTER_WAIT_SEC: float = 0.45
ZOBO_ARENA_ENTER_MAX_WAIT_SEC: float = 2.80
ZOBO_ARENA_SETTLE_AFTER_ENTER_SEC: float = 0.35
ZOBO_EXIT_WAIT_SEC: float = 0.55
ZOBO_LOBBY_SETTLE_AFTER_EXIT_SEC: float = 0.55
ZOBO_LOBBY_EXIT_MAX_WAIT_SEC: float = 2.50
ZOBO_BUFF_TAP_DELAY_SEC: float = 0.15
ZOBO_UNKNOWN_SCREEN_PAUSE_SEC: float = 3.0
ZOBO_FARM_HOLD_SEC: float = 0.65
ZOBO_FARM_FLOOR_REL = (0.280, 0.365, 0.640, 0.655)
ZOBO_FARM_CLUSTER_BLUR_PX: int = 55
# 4 vùng cấm bấm (bệ đứng 3 người chơi khác + bản thân) + vùng 2 nút Buff góc phải dưới (tránh bấm nhầm Cuồng Nộ)
ZOBO_PEDESTAL_EXCLUSION_ZONES = [
    (0.240, 0.130, 0.680, 0.360),  # Bệ trên (Top player)
    (0.000, 0.410, 0.275, 0.655),  # Bệ trái (Left player + tên)
    (0.645, 0.410, 1.000, 0.655),  # Bệ phải (Right player + tên)
    (0.220, 0.670, 0.740, 0.900),  # Bệ dưới (Bản thân)
    (0.770, 0.650, 1.000, 0.920),  # Khu vực nút Cuồng Nộ & Khóa Mục Tiêu (tránh kích nhầm khi Shaman ở góc phải dưới)
]
# Nhận diện & đóng tự động Popup Profile người chơi / Tooltip hết buff (x0)
ZOBO_PROFILE_POPUP_ROI_REL = (0.050, 0.280, 0.850, 0.950)
ZOBO_BUFF_TOOLTIP_ROI_REL = (0.440, 0.460, 0.950, 0.710)
HSV_ZOBO_PROFILE_PURPLE_LOWER = [115, 90, 180]
HSV_ZOBO_PROFILE_PURPLE_UPPER = [140, 195, 255]
ZOBO_PROFILE_PURPLE_MIN_RATIO: float = 0.100
ZOBO_PROFILE_WHITE_MIN_RATIO: float = 0.045
ZOBO_BUFF_TOOLTIP_WHITE_MIN_RATIO: float = 0.250
ZOBO_ENRAGE_EMPTY_COOLDOWN_SEC: float = 45.0
ZOBO_PROFILE_DISMISS_X: float = 0.860
ZOBO_PROFILE_DISMISS_Y: float = 0.340
ZOBO_FARM_ZOBO_MIN_SAT: int = 55
ZOBO_FARM_ZOBO_MAX_VAL: int = 95
ZOBO_FARM_MIN_CLUSTER_DENSITY: float = 0.14
ZOBO_FARM_EMPTY_WAIT_SEC: float = 0.20
ZOBO_LOBBY_SWITCH_STEP_DELAY_SEC: float = 0.40
ZOBO_LOBBY_DOT_1X_MAX_X: float = 0.21
ZOBO_LOBBY_DOT_200X_MIN_X: float = 0.84
ZOBO_LOBBY_DOT_MIN_PX: int = 12

# Tọa độ tỉ lệ chuẩn (đo trên BlueStacks portrait 9:16 sau khi trừ viền cửa sổ)
ZOBO_LOBBY_START_X: float = 0.540
ZOBO_LOBBY_START_Y: float = 0.945
ZOBO_LOBBY_PREV_X: float = 0.130
ZOBO_LOBBY_PREV_Y: float = 0.595
ZOBO_LOBBY_NEXT_X: float = 0.860
ZOBO_LOBBY_NEXT_Y: float = 0.595
ZOBO_ARENA_EXIT_X: float = 0.500
ZOBO_ARENA_EXIT_Y: float = 0.950
ZOBO_ENRAGE_BTN_X: float = 0.905
ZOBO_ENRAGE_BTN_Y: float = 0.725
ZOBO_LOCKON_BTN_X: float = 0.905
ZOBO_LOCKON_BTN_Y: float = 0.830

# Vùng cắt tỉ lệ cho nhận diện UI & Shaman
ZOBO_LOBBY_START_BTN_REL = (0.200, 0.900, 0.880, 0.985)
ZOBO_LOBBY_DOTS_REL = (0.180, 0.618, 0.820, 0.672)
ZOBO_LOBBY_LEFT_ARROW_ROI_REL = (0.030, 0.545, 0.220, 0.650)
ZOBO_LOBBY_RIGHT_ARROW_ROI_REL = (0.740, 0.545, 0.960, 0.650)
ZOBO_LOBBY_ARROW_MIN_AREA: int = 80
ZOBO_LOBBY_ARROW_MAX_AREA: int = 1800
ZOBO_LOBBY_DOT_DARK_VAL_MAX: int = 70
ZOBO_LOBBY_DOT_MERGE_PX: float = 10.0
ZOBO_LOBBY_200X_DOT_INDEX: int = 7
ZOBO_LOBBY_500X_DOT_INDEX: int = 8
ZOBO_LOBBY_1000X_DOT_INDEX: int = 9
ZOBO_LOBBY_PILL_REL = (0.580, 0.570, 0.790, 0.625)
ZOBO_ARENA_PILL_REL = (0.550, 0.015, 0.720, 0.065)
ZOBO_LOCKON_ROI_REL = (0.810, 0.765, 0.990, 0.895)
ZOBO_ENRAGE_ROI_REL = (0.810, 0.660, 0.990, 0.790)
ZOBO_ARENA_X_ROI_REL = (0.420, 0.910, 0.580, 0.985)
ZOBO_ARENA_X_DARK_MIN_RATIO: float = 0.55
ZOBO_ARENA_X_WHITE_MIN_RATIO: float = 0.03
ZOBO_ARENA_SCAN_REL = (0.005, 0.200, 0.995, 0.810)

# Ngưỡng màu HSV & nhận diện template Zobo
HSV_ZOBO_LOBBY_YELLOW_LOWER = [18, 130, 170]
HSV_ZOBO_LOBBY_YELLOW_UPPER = [36, 255, 255]
ZOBO_LOBBY_YELLOW_MIN_RATIO: float = 0.35

HSV_ZOBO_PILL_1X_YELLOW_LOWER = [18, 120, 170]
HSV_ZOBO_PILL_1X_YELLOW_UPPER = [36, 255, 255]
ZOBO_PILL_1X_YELLOW_MIN_RATIO: float = 0.15

HSV_ZOBO_PILL_200X_CYAN_LOWER = [80, 45, 160]
HSV_ZOBO_PILL_200X_CYAN_UPPER = [135, 255, 255]
ZOBO_PILL_200X_CYAN_MIN_RATIO: float = 0.18
ZOBO_PILL_200X_MAX_YELLOW_RATIO: float = 0.08

HSV_ZOBO_SHAMAN_GREEN_LOWER = [36, 90, 90]
HSV_ZOBO_SHAMAN_GREEN_UPPER = [82, 255, 255]
HSV_ZOBO_SHAMAN_PURPLE_LOWER = [125, 60, 70]
HSV_ZOBO_SHAMAN_PURPLE_UPPER = [165, 255, 255]
ZOBO_SHAMAN_COLOR_GUARD_MIN_GREEN: float = 0.015
ZOBO_SHAMAN_COLOR_GUARD_MIN_PURPLE: float = 0.015
ZOBO_SHAMAN_RED_BUBBLE_MIN_RATIO: float = 0.080

ZOBO_REF_VIEWPORT_WIDTH: float = 484.0
ZOBO_LOCKON_MATCH_THRESHOLD: float = 0.56
ZOBO_ENRAGE_MATCH_THRESHOLD: float = 0.52
ZOBO_SHAMAN_BUBBLE_THRESHOLD: float = 0.52
ZOBO_SHAMAN_SPRITE_THRESHOLD: float = 0.58
ZOBO_SHAMAN_TRACK_THRESHOLD: float = 0.47
ZOBO_SHAMAN_HITFLASH_TRACK_THRESHOLD: float = 0.54
ZOBO_SHAMAN_HITFLASH_RED_MIN_RATIO: float = 0.12
ZOBO_SHAMAN_HITFLASH_RED_MIN_SAT: int = 170
ZOBO_SHAMAN_HITFLASH_RED_MIN_VAL: int = 130
ZOBO_BUFF_AVAILABLE_MIN_SAT: float = 55.0
ZOBO_BUFF_SCALES = [0.50, 0.62, 0.76, 0.92, 1.10, 1.30]
ZOBO_SHAMAN_SCALES = [0.50, 0.62, 0.76, 0.90, 1.06]
ZOBO_SHAMAN_SPRITE_SCALES = [0.48, 0.58, 0.70, 0.84]

# ==============================================================================
# 9. CẤU HÌNH AUTO XẾP GẠCH 8×8 (BLOCK PUZZLE EVENT - HUMAN-LIKE AIM 5K..8K)
# ==============================================================================
# Kích thước lưới chuẩn đo từ video event thực tế (8 cột × 8 hàng, khay 3 mảnh nạp lại 1-by-1)
BLOCK_GRID_SIZE: int = 8
BLOCK_TRAY_SLOT_COUNT: int = 3

# Vùng tỉ lệ chuẩn đo trực tiếp từ video BlueStacks 9:16 thật (390×694)
BLOCK_BOARD_ROI_REL = (0.092, 0.311, 0.910, 0.777)
BLOCK_TRAY_ROI_REL = (0.092, 0.827, 0.910, 0.987)
BLOCK_SCORE_ROI_REL = (0.277, 0.228, 0.723, 0.285)

# Tỉ lệ khung nhận diện động cho bảng gỗ nâu & thanh điểm xanh tím
BLOCK_SCORE_SEARCH_ROI_REL = (0.14, 0.16, 0.86, 0.33)
BLOCK_SCORE_BANNER_W_RATIO_RANGE = (0.34, 0.64)
BLOCK_SCORE_BANNER_H_RATIO_RANGE = (0.030, 0.095)
BLOCK_SCORE_BANNER_ASPECT_RANGE = (2.8, 7.5)
BLOCK_BOARD_SEARCH_Y_REL = (0.29, 0.80)
BLOCK_BOARD_WOOD_H_MAX: int = 22
BLOCK_BOARD_WOOD_V_MAX: int = 114
BLOCK_BOARD_MIN_WIDTH_RATIO: float = 0.72
BLOCK_BOARD_MAX_WIDTH_RATIO: float = 0.94
BLOCK_BOARD_MIN_ASPECT: float = 0.90
BLOCK_BOARD_MAX_ASPECT: float = 1.10
BLOCK_BOARD_MAX_SHIFT_X_RATIO: float = 0.12
BLOCK_BOARD_MAX_SHIFT_Y_RATIO: float = 0.06
BLOCK_TRAY_GAP_BELOW_BOARD_RATIO: float = 0.050
BLOCK_TRAY_HEIGHT_RATIO: float = 0.158
BLOCK_TRAY_DARK_MIN_RATIO: float = 0.35
BLOCK_TRAY_DIM_MIN_MEAN_V: float = 52.0
BLOCK_SCORE_BANNER_BLUE_LOWER = [95, 50, 95]
BLOCK_SCORE_BANNER_BLUE_UPPER = [138, 255, 230]
BLOCK_SCORE_BANNER_MIN_BLUE_RATIO: float = 0.18

# Ngưỡng phân biệt ô đã đặt gạch vs ô nền nâu trống trên bảng 8×8
BLOCK_CELL_INNER_MARGIN: float = 0.24
BLOCK_CELL_EMPTY_V_MAX: int = 115
BLOCK_CELL_OCCUPIED_V_MIN: int = 126
BLOCK_CELL_OCCUPIED_DIFF_MIN: float = 28.0
BLOCK_CELL_FLASH_V_MIN: int = 235
BLOCK_CELL_FLASH_S_MAX: int = 24
BLOCK_CELL_FLASH_MAX_RATIO: float = 0.72

# Ngưỡng tách mảnh gạch mini trong khay 3 ô (đo thực tế 17.5px / 39.875px ≈ 0.44 ô bảng)
BLOCK_TRAY_MINI_CELL_RATIO: float = 0.44
BLOCK_TRAY_SLOT_PAD_X: float = 0.03
BLOCK_TRAY_SLOT_PAD_Y: float = 0.08
BLOCK_TRAY_BRIGHT_V_MIN: int = 135
BLOCK_TRAY_BRIGHT_DIFF_MIN: float = 36.0
BLOCK_TRAY_RING_OPEN_RATIO: float = 0.40
BLOCK_TRAY_MIN_PIXEL_AREA_RATIO: float = 0.014
BLOCK_TRAY_MIN_CELL_AREA_RATIO: float = 0.55
BLOCK_TRAY_CELL_FILL_THRESHOLD: float = 0.34
BLOCK_TRAY_MAX_PIECE_DIM: int = 5

# Đọc chữ số điểm số trên thanh điểm xanh tím (tái sử dụng font chuẩn 24×16)
BLOCK_SCORE_WHITE_S_MAX: int = 70
BLOCK_SCORE_WHITE_V_MIN: int = 185
BLOCK_SCORE_DIGIT_MIN_H_RATIO: float = 0.36
BLOCK_SCORE_DIGIT_MAX_H_RATIO: float = 0.90
BLOCK_SCORE_EDGE_PAD_RATIO: float = 0.04
BLOCK_SCORE_DIGIT_ALIGN_H_TOL: float = 0.30
BLOCK_SCORE_DIGIT_ALIGN_Y_TOL: float = 0.32
BLOCK_SCORE_DIGIT_MAX_GAP_RATIO: float = 1.15
BLOCK_SCORE_DIGIT_SPLIT_WIDTH_RATIO: float = 0.62
BLOCK_SCORE_DIGIT_MATCH_THRESHOLD: float = 0.45
BLOCK_SCORE_INIT_MAX_DIRECT: int = 25000
BLOCK_SCORE_MAX_SINGLE_JUMP: int = 4500
BLOCK_SCORE_CONFIRM_DIFF_TOL: int = 600

# Mục tiêu điểm mặc định & độ lệch ngẫu nhiên giống người chơi thật
BLOCK_DEFAULT_TARGET_SCORE: int = 8000
BLOCK_TARGET_SCORE_JITTER_LOW: int = 180
BLOCK_TARGET_SCORE_JITTER_HIGH: int = 360

# Hồ sơ tốc độ thao tác giống người cho ván 30 giây (tối ưu đủ nhanh để cán 8,000đ chỉ trong ~17-20s rồi tự dừng đẹp)
BLOCK_DEFAULT_PACE_PROFILE: str = "human_fast"
BLOCK_PACE_PROFILES = {
    "human_relaxed": {
        "label": "Thoải mái (Aim 5k–6.5k / 30s)",
        "drag_ms": (90, 125),
        "pause_sec": (0.04, 0.08),
        "jitter_px": 3,
        "bezier_arc_px": 9,
        "settle_ms": 36,
    },
    "human_fast": {
        "label": "Giống người nhanh (Aim 8k / 30s · Khuyên dùng)",
        "drag_ms": (60, 88),
        "pause_sec": (0.02, 0.045),
        "jitter_px": 2,
        "bezier_arc_px": 7,
        "settle_ms": 30,
    },
    "turbo_test": {
        "label": "Nhanh (Test / 10k+ / 30s)",
        "drag_ms": (38, 56),
        "pause_sec": (0.008, 0.020),
        "jitter_px": 2,
        "bezier_arc_px": 4,
        "settle_ms": 22,
    },
}

# Bù độ nâng ngón tay hiệu chỉnh từ video chạy thật trên BlueStacks:
# +0.25 ô nằm chính giữa vùng snap an toàn (+0.00..+0.40 ô), tránh vượt biên 0.50 ô gây kẹt ở mép bàn
BLOCK_DEFAULT_LIFT_OFFSET_CELLS: float = 0.25
BLOCK_LIFT_OFFSET_OPTIONS = (0.25, 0.0, 0.50, 0.85, -0.25)

# Trọng số Heuristic tối ưu cho luật điểm thật (chỉ xóa dòng + chuỗi Liên đòn mới có điểm, giữ bàn cực sạch cho 2×4 & 3×3)
BLOCK_HEURISTIC_WEIGHT_LINE_CLEAR: float = 38.0
BLOCK_HEURISTIC_WEIGHT_MULTI_CLEAR_BONUS: float = 32.0
BLOCK_HEURISTIC_WEIGHT_COMBO_BONUS: float = 30.0
BLOCK_HEURISTIC_WEIGHT_PIECE_CELLS: float = 1.6
BLOCK_HEURISTIC_WEIGHT_HOLES: float = -16.5
BLOCK_HEURISTIC_WEIGHT_ROW_TRANSITIONS: float = -3.0
BLOCK_HEURISTIC_WEIGHT_COL_TRANSITIONS: float = -3.0
BLOCK_HEURISTIC_WEIGHT_NEAR_FULL_LINE: float = 4.6
BLOCK_HEURISTIC_WEIGHT_EMPTY_CENTER: float = 1.4
BLOCK_HEURISTIC_WEIGHT_3X3_ROOM: float = 9.5
BLOCK_LOOKAHEAD_TOP_K: int = 8
BLOCK_LOOKAHEAD_FOLLOWUP_WEIGHT: float = 0.65
BLOCK_LOOKAHEAD_DEADEND_PENALTY: float = -180.0

# Bộ đếm an toàn, chống kẹt & chống đọc sai lúc nổ hạt / nảy ngược về khay (tối ưu cho ván 30 giây)
BLOCK_POLL_INTERVAL_SEC: float = 0.025
BLOCK_ANIM_SETTLE_WAIT_SEC: float = 0.045
BLOCK_VERIFY_RETRY_WAIT_SEC: float = 0.11
BLOCK_DRAG_RETRY_WAIT_SEC: float = 0.15
BLOCK_COMBO_EXTRA_PAUSE_RANGE = (0.015, 0.035)
BLOCK_LIFT_PROBE_MISS_THRESHOLD: int = 1
BLOCK_MOVE_FAIL_BAN_THRESHOLD: int = 2
BLOCK_WIN32_FALLBACK_MISS_THRESHOLD: int = 4
BLOCK_TRAY_OVERSIZE_DIM_CELLS: float = 4.2
BLOCK_MAX_CONSECUTIVE_MISSES: int = 6
BLOCK_UNKNOWN_SCREEN_SLEEP_SEC: float = 0.35
BLOCK_NO_MOVE_RETRY_LIMIT: int = 4

# Thông số trình mô phỏng khớp luật thật (0đ khi chỉ đặt, +100/dòng, +300/2 dòng, nhân Liên đòn X1..X5)
BLOCK_SIM_WIDTH: int = 450
BLOCK_SIM_HEIGHT: int = 800
BLOCK_SIM_ROUND_DURATION_SEC: float = 30.0
BLOCK_SIM_POINTS_PER_CELL: int = 0
BLOCK_SIM_POINTS_PER_LINE: int = 100
BLOCK_SIM_COMBO_STEP_BONUS: int = 120
BLOCK_SIM_PARTICLE_DURATION_SEC: float = 0.32



