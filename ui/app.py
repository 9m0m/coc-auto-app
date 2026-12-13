"""
Giao diện người dùng COC AutoMaster - Thiết kế tối giản, gọn nhẹ & dễ thao tác.
"""

import time
import threading
from typing import Optional, Tuple, List, Dict, Any

import customtkinter as ctk

try:
    import pywinstyles
except ImportError:
    pywinstyles = None

import config
from core.viewport import (
    setup_windows_environment,
    find_all_emulator_windows,
    get_viewport_by_hwnd,
    match_window_to_adb_serial,
    screen_to_android,
    post_background_click,
    ERROR_ACCESS_DENIED,
)
from core.adb_manager import ADBManager
from modules.rally import run_rally_loop
from modules.fishing import run_fishing_loop
from modules.adventure import run_adventure_loop
from modules.zobo import run_zobo_loop
from modules.block_puzzle import run_block_puzzle_loop
from modules.block_puzzle_sim import launch_simulator_window

ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")

# Bảng màu Slate đồng nhất (1 màu nhấn xanh dương, hạn chế màu chói)
BG_CANVAS = "#0b0f17"
BG_SURFACE = "#131924"
BG_INSET = "#090d14"
BORDER_SUBTLE = "#1e293b"
BTN_GHOST_BG = "#1b2434"
BTN_GHOST_HOVER = "#263348"
BTN_GHOST_BORDER = "#2d3b52"
ACCENT_BLUE = "#0284c7"
ACCENT_BLUE_HOVER = "#0369a1"
TEXT_PRIMARY = "#f1f5f9"
TEXT_MUTED = "#94a3b8"
TEXT_SUBTLE = "#64748b"


class HelpDialog(ctk.CTkToplevel):
    """Cửa sổ tóm tắt cách thiết lập ADB và phân biệt các chế độ chạy."""

    def __init__(self, parent):
        super().__init__(parent)
        self.withdraw()
        self.title("Hướng Dẫn Nhanh")
        self.resizable(False, False)
        self.configure(fg_color=BG_CANVAS)

        self._build_content()

        width, height = 455, 665
        try:
            x = max(0, parent.winfo_x() + (parent.winfo_width() - width) // 2)
            y = max(0, parent.winfo_y() + (parent.winfo_height() - height) // 2)
            self.geometry(f"{width}x{height}+{x}+{y}")
        except Exception:
            self.geometry(f"{width}x{height}")

        self.transient(parent)

        if pywinstyles is not None:
            try:
                pywinstyles.change_header_color(self, color=BG_CANVAS)
                pywinstyles.change_border_color(self, color=BORDER_SUBTLE)
            except Exception:
                pass

        self.after(15, self._show_smooth)

    def _show_smooth(self):
        try:
            self.deiconify()
            self.grab_set()
            self.focus_force()
        except Exception:
            pass

    def _add_section(self, title: str, body: str) -> None:
        card = ctk.CTkFrame(self, fg_color=BG_SURFACE, border_width=1, border_color=BORDER_SUBTLE, corner_radius=10)
        card.pack(fill="x", padx=16, pady=4)
        ctk.CTkLabel(
            card,
            text=title,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color="#38bdf8",
        ).pack(anchor="w", padx=12, pady=(8, 2))
        ctk.CTkLabel(
            card,
            text=body,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=TEXT_MUTED,
            justify="left",
        ).pack(anchor="w", padx=12, pady=(0, 8))

    def _build_content(self):
        ctk.CTkLabel(
            self,
            text="HƯỚNG DẪN SỬ DỤNG",
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).pack(pady=(12, 6))

        self._add_section(
            "1. Bật ADB & Khổ màn hình",
            "• BlueStacks 5: Cài đặt -> Nâng cao -> Bật Cầu gỡ lỗi Android (ADB)\n"
            "• LDPlayer: Chọn 'Mở kết nối từ xa' + Bật Root rồi khởi động lại\n"
            "• Khổ dọc khuyến nghị: 900x1600 hoặc 720x1280 (Phone mode)",
        )
        self._add_section(
            "2. Chọn Hiển thị (MSS) hay Chạy ngầm (ADB)?",
            "• Hiển thị (MSS + Win32 Ngầm): Không chiếm chuột, không cần bật ADB,\n"
            "  nhẹ RAM/CPU và phản xạ tức thì. Để cửa sổ giả lập hiện trên màn hình.\n"
            "  -> Khuyên dùng cho cả 4 chế độ khi mở màn hình giả lập ở góc.\n"
            "• Chạy ngầm (ADB): Không chiếm chuột, thu nhỏ/che kín giả lập vẫn chạy\n"
            "  (tắt Eco Mode trên BlueStacks), nhưng cần bật ADB và trễ ~0.3s.\n"
            "  -> Dùng khi muốn ẩn hẳn giả lập (Rally, Phiêu Lưu, Zobo 1×).",
        )
        self._add_section(
            "3. Chế độ, Auto Zobo & Treo 2 Acc",
            "• Rally / Câu Cá / Phiêu Lưu: Mở sẵn màn tương ứng rồi bấm Bắt Đầu.\n"
            "• Zobo: 'Farm Buff 1×' để tích buff · 'Săn Shaman 200×' (MSS) để cày\n"
            "  điểm · Mới chạy thử nên chọn 'Test 200× (0 xu)' trước.\n"
            "• Nếu giả lập chạy quyền Admin thì mở app bằng Run as Administrator.\n"
            "• Treo 2 giả lập: Mở 2 cửa sổ app, chọn riêng từng Giả lập và đổi\n"
            "  phím tắt (F8 / F9) để điều khiển độc lập · Discord: 9m0m",
        )
        self._add_section(
            "4. Auto Phiêu Lưu & Auto Xếp Gạch 8×8",
            "• Phiêu Lưu (EV): Tự đọc % Thắng & Ba lô để đánh/rút tối ưu Bạc hoặc bảo vệ S.\n"
            "• Xếp Gạch 8×8: Nhịp kéo Bezier giống người, tự dừng chuẩn quanh mốc 5k–8k điểm.\n"
            "• Bấm nút 'Mô phỏng' ở tab Xếp Gạch để chạy thử trực quan offline trước khi có Event.",
        )

        ctk.CTkButton(
            self,
            text="Đóng",
            height=32,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            fg_color=ACCENT_BLUE,
            hover_color=ACCENT_BLUE_HOVER,
            corner_radius=8,
            text_color="#ffffff",
            command=self.destroy,
        ).pack(fill="x", padx=16, pady=(8, 12))


NO_TARGET_LABEL = "Chưa tìm thấy giả lập"
NO_ADB_LABEL = "Chưa tìm thấy cổng ADB"


class AutoApp(ctk.CTk):
    """Cửa sổ điều khiển chính của COC AutoMaster."""

    def __init__(self):
        super().__init__()

        self.title("COC AutoMaster")
        self.geometry("470x670")
        self.minsize(430, 580)
        self.resizable(True, True)
        self.configure(fg_color=BG_CANVAS)

        if pywinstyles is not None:
            try:
                self.update()
                pywinstyles.change_header_color(self, color=BG_CANVAS)
                pywinstyles.change_border_color(self, color=BORDER_SUBTLE)
            except Exception:
                pass

        self.adb = ADBManager()
        self.emulator_win = None
        self.selected_win_info: Optional[Dict[str, Any]] = None
        self.selected_hwnd: Optional[int] = None
        self.game_vp: Optional[Tuple[int, int, int, int]] = None

        self.detected_windows: List[Dict[str, Any]] = []
        self.detected_adb_devices: List[Dict[str, str]] = []
        self._target_label_to_pair: Dict[str, Tuple[Optional[Dict[str, Any]], Optional[str]]] = {}
        self._adb_label_to_serial: Dict[str, str] = {}
        self._show_adb_override: bool = False

        self.worker_thread: Optional[threading.Thread] = None
        self.stop_event = threading.Event()
        self.is_running = False
        self.selected_mode = "rally"
        self.capture_mode = "mss"
        self.fishing_click_mode = "win32_bg"
        self._fishing_mode_map: Dict[str, str] = {
            "Ngầm siêu tốc (Win32 · Không chiếm chuột)": "win32_bg",
            "Chiếm chuột (0.02s · Dự phòng)": "mouse",
            "Click ảo (ADB · Trễ ~300ms)": "adb",
        }
        self.fishing_target_luck: int = 0
        self._fishing_bait_map: Dict[str, int] = {
            "Tắt (Không rải mồi)": 0,
            "Bật · Giữ Luck 8 (Max 4 mồi)": 8,
            "Bật · Giữ Luck 7": 7,
            "Bật · Giữ Luck 6": 6,
            "Bật · Giữ Luck 5": 5,
        }
        self.adventure_strategy: str = getattr(config, "PHIEULUU_DEFAULT_STRATEGY", "silver_ev")
        self.adventure_torch_override: int = int(getattr(config, "PHIEULUU_DEFAULT_TORCH_BONUS", 0))
        self._adv_strategy_map: Dict[str, str] = {
            "Tối ưu Bạc (EV)": "silver_ev",
            "EV + Bảo vệ S": "smart_hybrid",
            "Bảo vệ Grade S": "protect_s",
            "Luôn Đánh": "always_fight",
        }
        self._adv_torch_map: Dict[str, int] = {
            "Lv.1 (+0 · Mặc định)": 0,
            "Lv.2 (+2 · 900k Bạc)": 2,
            "Lv.3 (+4 · 1.9M Bạc)": 4,
            "Lv.4 (+6 · 5M Bạc)": 6,
            "Lv.5 (+8 · 14M Bạc)": 8,
        }
        self.zobo_submode: str = "farm_1x"
        self.zobo_max_fire_sec: float = float(getattr(config, "ZOBO_DEFAULT_MAX_FIRE_SEC", 8.0))
        self.zobo_use_enrage: bool = True
        self._zobo_submode_map: Dict[str, str] = {
            "Farm Buff 1×": "farm_1x",
            "Săn Shaman 200×": "hunt_200x",
            "Săn Shaman 500×": "hunt_500x",
            "Săn Shaman 1000×": "hunt_1000x",
            "Test 200× (0 xu)": "dry_run",
        }
        self._zobo_fire_sec_map: Dict[str, float] = self._build_zobo_fire_sec_map(200)
        self.block_target_score: int = int(getattr(config, "BLOCK_DEFAULT_TARGET_SCORE", 8000))
        self.block_pace_profile: str = str(getattr(config, "BLOCK_DEFAULT_PACE_PROFILE", "human_fast"))
        self.block_lift_offset: float = float(getattr(config, "BLOCK_DEFAULT_LIFT_OFFSET_CELLS", 0.0))
        self._block_target_map: Dict[str, int] = {
            "8,000 điểm (Khuyên dùng)": 8000,
            "6,500 điểm": 6500,
            "5,000 điểm": 5000,
            "10,000 điểm": 10000,
            "Không giới hạn": 0,
        }
        self._block_pace_map: Dict[str, str] = {
            "Giống người nhanh (Aim 8k)": "human_fast",
            "Thoải mái (Aim 5k–6.5k)": "human_relaxed",
            "Nhanh (Test / 10k+)": "turbo_test",
        }
        self._block_lift_map: Dict[str, float] = {
            "Tự dò (0.0 ô)": 0.0,
            "+0.75 ô (Nâng nhẹ)": 0.75,
            "+1.25 ô (Nâng vừa)": 1.25,
            "+1.75 ô (Nâng cao)": 1.75,
        }
        self.selected_hotkey: str = getattr(config, "DEFAULT_HOTKEY", "F8")
        self._hotkey_handle = None

        self._build_header()
        self._build_device_card()
        self._build_control_card()
        self._build_action_button()
        self._build_log_card()

        self._last_toggle_time: float = 0.0
        self._apply_global_hotkey(self.selected_hotkey)
        self.protocol("WM_DELETE_WINDOW", self.on_closing)

        self._refresh_option_rows()
        self.after(300, self.refresh_connection)

    def _build_header(self) -> None:
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=18, pady=(12, 6))

        ctk.CTkLabel(
            header,
            text="Bảng Điều Khiển",
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).pack(side="left")

        ctk.CTkButton(
            header,
            text="?",
            width=26,
            height=26,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            fg_color=BTN_GHOST_BG,
            hover_color=BTN_GHOST_HOVER,
            border_width=1,
            border_color=BTN_GHOST_BORDER,
            corner_radius=8,
            text_color=TEXT_MUTED,
            command=self.open_help_dialog,
        ).pack(side="right")

        hotkey_values = list(getattr(config, "AVAILABLE_HOTKEYS", ["F8", "F9", "F10", "F11", "Tắt"]))
        self.opt_hotkey = ctk.CTkOptionMenu(
            header,
            values=hotkey_values,
            width=68,
            height=26,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color=BTN_GHOST_BG,
            button_color=BTN_GHOST_BORDER,
            button_hover_color=BTN_GHOST_HOVER,
            dropdown_fg_color=BG_SURFACE,
            dropdown_hover_color=BTN_GHOST_HOVER,
            dropdown_text_color=TEXT_PRIMARY,
            text_color=TEXT_PRIMARY,
            corner_radius=7,
            command=self._on_hotkey_changed,
        )
        self.opt_hotkey.set(self.selected_hotkey)
        self.opt_hotkey.pack(side="right", padx=(4, 6))

        ctk.CTkLabel(
            header,
            text="Phím:",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=TEXT_SUBTLE,
        ).pack(side="right")

    def open_help_dialog(self) -> None:
        if hasattr(self, "_help_dlg") and self._help_dlg is not None and self._help_dlg.winfo_exists():
            self._help_dlg.focus_force()
            return
        self._help_dlg = HelpDialog(self)

    def _clear_global_hotkey(self) -> None:
        try:
            import keyboard
            if self._hotkey_handle is not None:
                keyboard.remove_hotkey(self._hotkey_handle)
                self._hotkey_handle = None
        except Exception:
            self._hotkey_handle = None
        for key_name in ("F8", "F9", "F10", "F11"):
            try:
                self.unbind(f"<{key_name}>")
            except Exception:
                pass

    def _apply_global_hotkey(self, key_name: str) -> None:
        self._clear_global_hotkey()
        self.selected_hotkey = key_name
        if key_name == "Tắt":
            return
        try:
            import keyboard
            self._hotkey_handle = keyboard.add_hotkey(key_name, lambda: self.after(0, self.toggle_auto))
        except Exception:
            self.bind(f"<{key_name}>", lambda e: self.toggle_auto())

    def _toggle_btn_label(self, running: bool) -> str:
        hk_suffix = f" ({self.selected_hotkey})" if self.selected_hotkey != "Tắt" else ""
        if running:
            return f"ĐANG CHẠY — DỪNG{hk_suffix}"
        return f"BẮT ĐẦU{hk_suffix}"

    def _on_hotkey_changed(self, choice: str) -> None:
        if self.is_running:
            self.opt_hotkey.set(self.selected_hotkey)
            return
        self._apply_global_hotkey(choice)
        self.btn_toggle.configure(text=self._toggle_btn_label(self.is_running))
        if choice == "Tắt":
            self.log("Đã tắt phím tắt toàn cục cho cửa sổ app này.")
        else:
            self.log(f"Phím tắt cửa sổ này: {choice}")

    def toggle_auto(self) -> None:
        now = time.time()
        if now - getattr(self, "_last_toggle_time", 0.0) < 0.5:
            return
        self._last_toggle_time = now
        if self.is_running:
            self.stop_auto()
        else:
            self.start_auto()

    def _build_device_card(self) -> None:
        card = ctk.CTkFrame(
            self,
            corner_radius=10,
            fg_color=BG_SURFACE,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        card.pack(fill="x", padx=18, pady=(0, 8))

        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=10)

        # Thông tin giả lập bên trái
        info_col = ctk.CTkFrame(row, fg_color="transparent")
        info_col.pack(side="left", fill="x", expand=True)

        title_line = ctk.CTkFrame(info_col, fg_color="transparent")
        title_line.pack(fill="x")

        self.lbl_status_dot = ctk.CTkLabel(
            title_line,
            text="●",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#f59e0b",
        )
        self.lbl_status_dot.pack(side="left", padx=(0, 6))

        self.lbl_emulator_name = ctk.CTkLabel(
            title_line,
            text="Đang tìm giả lập...",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
        )
        self.lbl_emulator_name.pack(side="left", fill="x", expand=True)

        self.lbl_details = ctk.CTkLabel(
            info_col,
            text="Đang quét cổng ADB...",
            font=ctk.CTkFont(family="Consolas", size=11),
            text_color=TEXT_MUTED,
            anchor="w",
        )
        self.lbl_details.pack(fill="x", pady=(1, 0))

        # Nút thao tác gọn bên phải
        btn_col = ctk.CTkFrame(row, fg_color="transparent")
        btn_col.pack(side="right", padx=(8, 0))

        self.btn_rescan = ctk.CTkButton(
            btn_col,
            text="Quét lại",
            width=66,
            height=28,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color=BTN_GHOST_BG,
            hover_color=BTN_GHOST_HOVER,
            border_width=1,
            border_color=BTN_GHOST_BORDER,
            corner_radius=7,
            text_color=TEXT_PRIMARY,
            command=self.refresh_connection,
        )
        self.btn_rescan.pack(side="left", padx=(0, 5))

        self.btn_test = ctk.CTkButton(
            btn_col,
            text="Test click",
            width=72,
            height=28,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color=BTN_GHOST_BG,
            hover_color=BTN_GHOST_HOVER,
            border_width=1,
            border_color=BTN_GHOST_BORDER,
            corner_radius=7,
            text_color=TEXT_MUTED,
            command=self.test_single_click,
        )
        self.btn_test.pack(side="left")

        # Đường kẻ phân cách mảnh
        ctk.CTkFrame(card, height=1, fg_color=BORDER_SUBTLE).pack(fill="x", padx=12, pady=(0, 8))

        # Khu vực chọn giả lập (1 dòng gọn tự ghép Cửa sổ + ADB; nút 'ADB' để chỉnh tay khi cần)
        selector_box = ctk.CTkFrame(card, fg_color="transparent")
        selector_box.pack(fill="x", padx=12, pady=(0, 10))

        target_row = ctk.CTkFrame(selector_box, fg_color="transparent")
        target_row.pack(fill="x")
        ctk.CTkLabel(
            target_row,
            text="Giả lập",
            width=52,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=TEXT_SUBTLE,
            anchor="w",
        ).pack(side="left")
        self.opt_target = ctk.CTkOptionMenu(
            target_row,
            values=[NO_TARGET_LABEL],
            height=26,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            fg_color=BG_INSET,
            button_color=BTN_GHOST_BG,
            button_hover_color=BTN_GHOST_HOVER,
            dropdown_fg_color=BG_SURFACE,
            dropdown_hover_color=BTN_GHOST_HOVER,
            dropdown_text_color=TEXT_PRIMARY,
            text_color=TEXT_PRIMARY,
            corner_radius=7,
            dynamic_resizing=False,
            command=self._on_target_selected,
        )
        self.opt_target.pack(side="left", fill="x", expand=True, padx=(0, 6))

        self.btn_adb_override = ctk.CTkButton(
            target_row,
            text="ADB",
            width=42,
            height=26,
            font=ctk.CTkFont(family="Segoe UI", size=10, weight="bold"),
            fg_color=BTN_GHOST_BG,
            hover_color=BTN_GHOST_HOVER,
            border_width=1,
            border_color=BTN_GHOST_BORDER,
            corner_radius=7,
            text_color=TEXT_MUTED,
            command=self._toggle_adb_override,
        )
        self.btn_adb_override.pack(side="right")

        # Dòng chọn tay Cổng ADB (mặc định ẩn, chỉ hiện khi bấm nút ADB hoặc khi không tự ghép được)
        self.adb_override_row = ctk.CTkFrame(selector_box, fg_color="transparent")
        ctk.CTkLabel(
            self.adb_override_row,
            text="Cổng ADB",
            width=52,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=TEXT_SUBTLE,
            anchor="w",
        ).pack(side="left")
        self.opt_adb = ctk.CTkOptionMenu(
            self.adb_override_row,
            values=[NO_ADB_LABEL],
            height=26,
            font=ctk.CTkFont(family="Consolas", size=11),
            fg_color=BG_INSET,
            button_color=BTN_GHOST_BG,
            button_hover_color=BTN_GHOST_HOVER,
            dropdown_fg_color=BG_SURFACE,
            dropdown_hover_color=BTN_GHOST_HOVER,
            dropdown_text_color=TEXT_PRIMARY,
            text_color=TEXT_PRIMARY,
            corner_radius=7,
            dynamic_resizing=False,
            command=self._on_adb_selected,
        )
        self.opt_adb.pack(side="left", fill="x", expand=True)

    def _make_segmented_row(self, parent, label_text: str, left_text: str, right_text: str, on_left, on_right):
        """Tạo một hàng tùy chọn 2 cột gọn gàng: Nhãn bên trái + 2 nút chuyển bên phải."""
        row = ctk.CTkFrame(parent, fg_color="transparent")

        ctk.CTkLabel(
            row,
            text=label_text,
            width=64,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=TEXT_SUBTLE,
            anchor="w",
        ).pack(side="left")

        pill = ctk.CTkFrame(
            row,
            corner_radius=7,
            fg_color=BG_INSET,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        pill.pack(side="left", fill="x", expand=True)

        inner = ctk.CTkFrame(pill, fg_color="transparent")
        inner.pack(fill="x", padx=2, pady=2)

        btn_l = ctk.CTkButton(
            inner,
            text=left_text,
            height=26,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color=ACCENT_BLUE,
            hover_color=ACCENT_BLUE_HOVER,
            corner_radius=5,
            text_color="#ffffff",
            command=on_left,
        )
        btn_l.pack(side="left", fill="x", expand=True, padx=(0, 2))

        btn_r = ctk.CTkButton(
            inner,
            text=right_text,
            height=26,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color="transparent",
            hover_color="#182030",
            corner_radius=5,
            text_color=TEXT_MUTED,
            command=on_right,
        )
        btn_r.pack(side="left", fill="x", expand=True)

        return row, btn_l, btn_r

    def _build_control_card(self) -> None:
        """Gộp chọn chế độ và các tùy chọn phụ vào 1 card duy nhất gọn gàng."""
        self.card_control = ctk.CTkFrame(
            self,
            corner_radius=10,
            fg_color=BG_SURFACE,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        self.card_control.pack(fill="x", padx=18, pady=(0, 8))

        # Thanh chọn chế độ chính
        mode_track = ctk.CTkFrame(
            self.card_control,
            corner_radius=8,
            fg_color=BG_INSET,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        mode_track.pack(fill="x", padx=12, pady=(10, 8))

        mode_inner = ctk.CTkFrame(mode_track, fg_color="transparent")
        mode_inner.pack(fill="x", padx=3, pady=3)
        mode_inner.grid_columnconfigure((0, 1, 2, 3, 4), weight=1, uniform="mode_tab")

        self.btn_mode_rally = ctk.CTkButton(
            mode_inner,
            text="Rally",
            width=10,
            height=30,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color=ACCENT_BLUE,
            hover_color=ACCENT_BLUE_HOVER,
            corner_radius=6,
            text_color="#ffffff",
            command=lambda: self._select_mode("rally"),
        )
        self.btn_mode_rally.grid(row=0, column=0, sticky="ew", padx=(0, 2))

        self.btn_mode_fishing = ctk.CTkButton(
            mode_inner,
            text="Câu Cá",
            width=10,
            height=30,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color="transparent",
            hover_color="#182030",
            corner_radius=6,
            text_color=TEXT_MUTED,
            command=lambda: self._select_mode("fishing"),
        )
        self.btn_mode_fishing.grid(row=0, column=1, sticky="ew", padx=(0, 2))

        self.btn_mode_adventure = ctk.CTkButton(
            mode_inner,
            text="Phiêu Lưu",
            width=10,
            height=30,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color="transparent",
            hover_color="#182030",
            corner_radius=6,
            text_color=TEXT_MUTED,
            command=lambda: self._select_mode("adventure"),
        )
        self.btn_mode_adventure.grid(row=0, column=2, sticky="ew", padx=(0, 2))

        self.btn_mode_zobo = ctk.CTkButton(
            mode_inner,
            text="Zobo",
            width=10,
            height=30,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color="transparent",
            hover_color="#182030",
            corner_radius=6,
            text_color=TEXT_MUTED,
            command=lambda: self._select_mode("zobo"),
        )
        self.btn_mode_zobo.grid(row=0, column=3, sticky="ew", padx=(0, 2))

        self.btn_mode_block = ctk.CTkButton(
            mode_inner,
            text="Xếp Gạch",
            width=10,
            height=30,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color="transparent",
            hover_color="#182030",
            corner_radius=6,
            text_color=TEXT_MUTED,
            command=lambda: self._select_mode("block"),
        )
        self.btn_mode_block.grid(row=0, column=4, sticky="ew")

        # Đường kẻ phân cách mảnh
        ctk.CTkFrame(self.card_control, height=1, fg_color=BORDER_SUBTLE).pack(fill="x", padx=12, pady=(0, 8))

        # Các hàng tùy chọn theo ngữ cảnh
        self.options_container = ctk.CTkFrame(self.card_control, fg_color="transparent")
        self.options_container.pack(fill="x", padx=12)

        self.row_capture, self.btn_cap_mss, self.btn_cap_adb = self._make_segmented_row(
            self.options_container,
            "Đọc ảnh",
            "Hiển thị (MSS)",
            "Chạy ngầm (ADB)",
            lambda: self._set_capture_mode("mss"),
            lambda: self._set_capture_mode("adb"),
        )
        self.row_fishing = ctk.CTkFrame(self.options_container, fg_color="transparent")
        ctk.CTkLabel(
            self.row_fishing,
            text="Thao tác",
            width=64,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=TEXT_SUBTLE,
            anchor="w",
        ).pack(side="left", padx=(0, 8))
        self.opt_fishing_mode = ctk.CTkOptionMenu(
            self.row_fishing,
            values=list(self._fishing_mode_map.keys()),
            height=28,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color=BG_INSET,
            button_color=BTN_GHOST_BORDER,
            button_hover_color=BTN_GHOST_HOVER,
            dropdown_fg_color=BG_SURFACE,
            dropdown_hover_color=BTN_GHOST_HOVER,
            dropdown_text_color=TEXT_PRIMARY,
            text_color=TEXT_PRIMARY,
            corner_radius=7,
            dynamic_resizing=False,
            command=self._on_fishing_mode_changed,
        )
        self.opt_fishing_mode.set(next(iter(self._fishing_mode_map.keys())))
        self.opt_fishing_mode.pack(side="left", fill="x", expand=True)

        self.row_fishing_bait = ctk.CTkFrame(self.options_container, fg_color="transparent")
        ctk.CTkLabel(
            self.row_fishing_bait,
            text="Rải mồi",
            width=64,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=TEXT_SUBTLE,
            anchor="w",
        ).pack(side="left", padx=(0, 8))
        self.opt_fishing_bait = ctk.CTkOptionMenu(
            self.row_fishing_bait,
            values=list(self._fishing_bait_map.keys()),
            height=28,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color=BG_INSET,
            button_color=BTN_GHOST_BORDER,
            button_hover_color=BTN_GHOST_HOVER,
            dropdown_fg_color=BG_SURFACE,
            dropdown_hover_color=BTN_GHOST_HOVER,
            dropdown_text_color=TEXT_PRIMARY,
            text_color=TEXT_PRIMARY,
            corner_radius=7,
            dynamic_resizing=False,
            command=self._on_fishing_bait_changed,
        )
        self.opt_fishing_bait.set(next(iter(self._fishing_bait_map.keys())))
        self.opt_fishing_bait.pack(side="left", fill="x", expand=True)

        # Tùy chọn riêng cho Auto Phiêu Lưu: Chiến lược Zobo & Nâng Đuốc
        self.row_adv_strategy = ctk.CTkFrame(self.options_container, fg_color="transparent")
        ctk.CTkLabel(
            self.row_adv_strategy,
            text="Chiến lược",
            width=64,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=TEXT_SUBTLE,
            anchor="w",
        ).pack(side="left")
        self.opt_adv_strategy = ctk.CTkOptionMenu(
            self.row_adv_strategy,
            values=list(self._adv_strategy_map.keys()),
            height=28,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color=BTN_GHOST_BG,
            button_color=BTN_GHOST_BORDER,
            button_hover_color=BTN_GHOST_HOVER,
            dropdown_fg_color=BG_SURFACE,
            dropdown_hover_color=BTN_GHOST_HOVER,
            dropdown_text_color=TEXT_PRIMARY,
            text_color=TEXT_PRIMARY,
            corner_radius=7,
            dynamic_resizing=False,
            command=self._on_adventure_strategy_changed,
        )
        self.opt_adv_strategy.set("Tối ưu Bạc (EV)")
        self.opt_adv_strategy.pack(side="left", fill="x", expand=True)

        self.row_adv_torch = ctk.CTkFrame(self.options_container, fg_color="transparent")
        ctk.CTkLabel(
            self.row_adv_torch,
            text="Nâng đuốc",
            width=64,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=TEXT_SUBTLE,
            anchor="w",
        ).pack(side="left")
        self.opt_adv_torch = ctk.CTkOptionMenu(
            self.row_adv_torch,
            values=list(self._adv_torch_map.keys()),
            height=28,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color=BTN_GHOST_BG,
            button_color=BTN_GHOST_BORDER,
            button_hover_color=BTN_GHOST_HOVER,
            dropdown_fg_color=BG_SURFACE,
            dropdown_hover_color=BTN_GHOST_HOVER,
            dropdown_text_color=TEXT_PRIMARY,
            text_color=TEXT_PRIMARY,
            corner_radius=7,
            dynamic_resizing=False,
            command=self._on_adventure_torch_changed,
        )
        self.opt_adv_torch.set("Lv.1 (+0 · Mặc định)")
        self.opt_adv_torch.pack(side="left", fill="x", expand=True)

        # Tùy chọn riêng cho Auto Zobo Shooter
        self.row_zobo_submode = ctk.CTkFrame(self.options_container, fg_color="transparent")
        ctk.CTkLabel(
            self.row_zobo_submode,
            text="Chế độ",
            width=64,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=TEXT_SUBTLE,
            anchor="w",
        ).pack(side="left")
        self.opt_zobo_submode = ctk.CTkOptionMenu(
            self.row_zobo_submode,
            values=list(self._zobo_submode_map.keys()),
            height=28,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color=BTN_GHOST_BG,
            button_color=BTN_GHOST_BORDER,
            button_hover_color=BTN_GHOST_HOVER,
            dropdown_fg_color=BG_SURFACE,
            dropdown_hover_color=BTN_GHOST_HOVER,
            dropdown_text_color=TEXT_PRIMARY,
            text_color=TEXT_PRIMARY,
            corner_radius=7,
            dynamic_resizing=False,
            command=self._on_zobo_submode_changed,
        )
        self.opt_zobo_submode.set("Farm Buff 1×")
        self.opt_zobo_submode.pack(side="left", fill="x", expand=True)

        self.row_zobo_fire = ctk.CTkFrame(self.options_container, fg_color="transparent")
        ctk.CTkLabel(
            self.row_zobo_fire,
            text="Bắn tối đa",
            width=64,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=TEXT_SUBTLE,
            anchor="w",
        ).pack(side="left")
        self.opt_zobo_fire = ctk.CTkOptionMenu(
            self.row_zobo_fire,
            values=list(self._zobo_fire_sec_map.keys()),
            height=28,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color=BTN_GHOST_BG,
            button_color=BTN_GHOST_BORDER,
            button_hover_color=BTN_GHOST_HOVER,
            dropdown_fg_color=BG_SURFACE,
            dropdown_hover_color=BTN_GHOST_HOVER,
            dropdown_text_color=TEXT_PRIMARY,
            text_color=TEXT_PRIMARY,
            corner_radius=7,
            dynamic_resizing=False,
            command=self._on_zobo_fire_changed,
        )
        self.opt_zobo_fire.set("8s (~5.5K xu · Mặc định)")
        self.opt_zobo_fire.pack(side="left", fill="x", expand=True)

        self.row_zobo_enrage, self.btn_zobo_enrage_on, self.btn_zobo_enrage_off = self._make_segmented_row(
            self.options_container,
            "Cuồng Nộ",
            "Tự bật",
            "Tắt",
            lambda: self._set_zobo_enrage(True),
            lambda: self._set_zobo_enrage(False),
        )

        # Tùy chọn riêng cho Auto Xếp Gạch 8×8 (Block Puzzle Event)
        self.row_block_target = ctk.CTkFrame(self.options_container, fg_color="transparent")
        ctk.CTkLabel(
            self.row_block_target,
            text="Mục tiêu",
            width=64,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=TEXT_SUBTLE,
            anchor="w",
        ).pack(side="left")
        self.opt_block_target = ctk.CTkOptionMenu(
            self.row_block_target,
            values=list(self._block_target_map.keys()),
            height=28,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color=BTN_GHOST_BG,
            button_color=BTN_GHOST_BORDER,
            button_hover_color=BTN_GHOST_HOVER,
            dropdown_fg_color=BG_SURFACE,
            dropdown_hover_color=BTN_GHOST_HOVER,
            dropdown_text_color=TEXT_PRIMARY,
            text_color=TEXT_PRIMARY,
            corner_radius=7,
            dynamic_resizing=False,
            command=self._on_block_target_changed,
        )
        self.opt_block_target.set("8,000 điểm (Khuyên dùng)")
        self.opt_block_target.pack(side="left", fill="x", expand=True)

        self.row_block_pace = ctk.CTkFrame(self.options_container, fg_color="transparent")
        ctk.CTkLabel(
            self.row_block_pace,
            text="Nhịp kéo",
            width=64,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=TEXT_SUBTLE,
            anchor="w",
        ).pack(side="left")
        self.opt_block_pace = ctk.CTkOptionMenu(
            self.row_block_pace,
            values=list(self._block_pace_map.keys()),
            height=28,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color=BTN_GHOST_BG,
            button_color=BTN_GHOST_BORDER,
            button_hover_color=BTN_GHOST_HOVER,
            dropdown_fg_color=BG_SURFACE,
            dropdown_hover_color=BTN_GHOST_HOVER,
            dropdown_text_color=TEXT_PRIMARY,
            text_color=TEXT_PRIMARY,
            corner_radius=7,
            dynamic_resizing=False,
            command=self._on_block_pace_changed,
        )
        self.opt_block_pace.set("Giống người nhanh (Aim 8k)")
        self.opt_block_pace.pack(side="left", fill="x", expand=True)

        self.row_block_lift = ctk.CTkFrame(self.options_container, fg_color="transparent")
        ctk.CTkLabel(
            self.row_block_lift,
            text="Nâng tay",
            width=64,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=TEXT_SUBTLE,
            anchor="w",
        ).pack(side="left")
        self.opt_block_lift = ctk.CTkOptionMenu(
            self.row_block_lift,
            values=list(self._block_lift_map.keys()),
            height=28,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color=BTN_GHOST_BG,
            button_color=BTN_GHOST_BORDER,
            button_hover_color=BTN_GHOST_HOVER,
            dropdown_fg_color=BG_SURFACE,
            dropdown_hover_color=BTN_GHOST_HOVER,
            dropdown_text_color=TEXT_PRIMARY,
            text_color=TEXT_PRIMARY,
            corner_radius=7,
            dynamic_resizing=False,
            command=self._on_block_lift_changed,
        )
        self.opt_block_lift.set("Tự dò (0.0 ô)")
        self.opt_block_lift.pack(side="left", fill="x", expand=True, padx=(0, 6))

        self.btn_block_sim = ctk.CTkButton(
            self.row_block_lift,
            text="Mô phỏng",
            width=82,
            height=28,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color="#0f766e",
            hover_color="#115e59",
            corner_radius=7,
            text_color="#ffffff",
            command=self.open_block_simulator,
        )
        self.btn_block_sim.pack(side="right")

        # 1 dòng gợi ý ngắn gọn duy nhất
        self.lbl_mode_hint = ctk.CTkLabel(
            self.card_control,
            text="",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=TEXT_SUBTLE,
            anchor="w",
            justify="left",
        )
        self.lbl_mode_hint.pack(fill="x", padx=12, pady=(4, 10))

    def _update_pair_style(self, btn_active, btn_inactive) -> None:
        btn_active.configure(fg_color=ACCENT_BLUE, hover_color=ACCENT_BLUE_HOVER, text_color="#ffffff")
        btn_inactive.configure(fg_color="transparent", hover_color="#182030", text_color=TEXT_MUTED)

    def _update_mode_hint(self) -> None:
        if self.selected_mode == "rally":
            cap_txt = (
                "ADB ngầm (thu nhỏ/che vẫn chạy, tắt Eco Mode)"
                if self.capture_mode == "adb"
                else "MSS + Win32 Ngầm (không chiếm chuột, không cần ADB)"
            )
            self.lbl_mode_hint.configure(text=f"Canh Chat Liên Minh · {cap_txt}")
        elif self.selected_mode == "fishing":
            if self.fishing_click_mode == "win32_bg":
                click_txt = "Win32 Ngầm (~1-5ms, không chiếm chuột, không cần ADB)"
            elif self.fishing_click_mode == "mouse":
                click_txt = "Chuột 0.02s (dự phòng, không cần ADB)"
            else:
                click_txt = "ADB ngầm (trễ ~300ms, cần bật ADB)"
            bait_hint = f" · Tự giữ Luck {self.fishing_target_luck}" if self.fishing_target_luck > 0 else ""
            self.lbl_mode_hint.configure(text=f"{click_txt}{bait_hint}")
        elif self.selected_mode == "zobo":
            if self.zobo_submode == "farm_1x":
                tip = (
                    "MSS + Win32 Ngầm (không chiếm chuột, không cần ADB) · Đổi ADB nếu muốn thu nhỏ game"
                    if self.capture_mode == "mss"
                    else "ADB ngầm (không chiếm chuột, thu nhỏ/che giả lập vẫn chạy)"
                )
            elif self.zobo_submode in ("hunt_200x", "hunt_500x", "hunt_1000x"):
                tip = (
                    "MSS + Win32 Ngầm (không chiếm chuột, thoát nhanh khi KS/Kill)"
                    if self.capture_mode == "mss"
                    else "ADB ngầm (thu nhỏ/che game vẫn chạy, thoát phòng trễ ~300ms)"
                )
            else:
                tip = "Test 200× quét Shaman & ghi log (0 xu, không bắn)"
            self.lbl_mode_hint.configure(text=tip)
        elif self.selected_mode == "block":
            cap_txt = (
                "ADB ngầm"
                if self.capture_mode == "adb"
                else "MSS + Win32 Ngầm (không chiếm chuột)"
            )
            t_txt = f"~{self.block_target_score:,}đ" if self.block_target_score > 0 else "Không giới hạn"
            self.lbl_mode_hint.configure(
                text=f"Aim {t_txt} · Bấm 'Mô phỏng' để test offline giống video · {cap_txt}"
            )
        else:
            cap_txt = (
                "ADB ngầm (thu nhỏ/che vẫn chạy, tắt Eco Mode)"
                if self.capture_mode == "adb"
                else "MSS + Win32 Ngầm (không chiếm chuột, không cần ADB)"
            )
            strat_label = self.opt_adv_strategy.get() if hasattr(self, "opt_adv_strategy") else "Tối ưu Bạc (EV)"
            self.lbl_mode_hint.configure(text=f"{strat_label} · {cap_txt}")

    def _refresh_option_rows(self) -> None:
        self.row_capture.pack_forget()
        self.row_fishing.pack_forget()
        self.row_fishing_bait.pack_forget()
        self.row_adv_strategy.pack_forget()
        self.row_adv_torch.pack_forget()
        self.row_zobo_submode.pack_forget()
        self.row_zobo_fire.pack_forget()
        self.row_zobo_enrage.pack_forget()
        self.row_block_target.pack_forget()
        self.row_block_pace.pack_forget()
        self.row_block_lift.pack_forget()

        if self.selected_mode == "rally":
            self.row_capture.pack(fill="x", pady=(0, 4))
        elif self.selected_mode == "fishing":
            self.row_fishing.pack(fill="x", pady=(0, 6))
            self.row_fishing_bait.pack(fill="x", pady=(0, 4))
        elif self.selected_mode == "adventure":
            self.row_adv_strategy.pack(fill="x", pady=(0, 6))
            self.row_adv_torch.pack(fill="x", pady=(0, 6))
            self.row_capture.pack(fill="x", pady=(0, 4))
        elif self.selected_mode == "zobo":
            self.row_zobo_submode.pack(fill="x", pady=(0, 6))
            if self.zobo_submode in ("hunt_200x", "hunt_500x", "hunt_1000x"):
                self.row_zobo_fire.pack(fill="x", pady=(0, 6))
            if self.zobo_submode in ("farm_1x", "hunt_200x", "hunt_500x", "hunt_1000x"):
                self.row_zobo_enrage.pack(fill="x", pady=(0, 6))
            self.row_capture.pack(fill="x", pady=(0, 4))
        elif self.selected_mode == "block":
            self.row_block_target.pack(fill="x", pady=(0, 5))
            self.row_block_pace.pack(fill="x", pady=(0, 5))
            self.row_block_lift.pack(fill="x", pady=(0, 5))
            self.row_capture.pack(fill="x", pady=(0, 4))

        self._update_mode_hint()

    def _build_zobo_fire_sec_map(self, mult: int, use_enrage: bool = False) -> Dict[str, float]:
        """Tạo nhãn thời gian bắn tối đa kèm ước tính xu chuẩn theo hệ số 200×/500×/1000× & Cuồng Nộ."""
        enrage_mult = float(getattr(config, "ZOBO_200X_ENRAGE_SPEED_MULT", 2.5)) if use_enrage else 1.0
        scale = (float(mult) / 200.0) * enrage_mult
        k8 = 5.5 * scale
        k12 = 8.2 * scale
        k14 = 10.0 * scale
        suffix14 = "Có Cuồng Nộ" if use_enrage else "Chỉ Lock On"
        return {
            f"8s (~{k8:.1f}K xu · Mặc định)": 8.0,
            f"12s (Còn 8s · ~{k12:.1f}K xu)": 12.0,
            f"14.5s (~{k14:.1f}K xu · {suffix14})": 14.5,
        }

    def _refresh_zobo_fire_labels(self) -> None:
        """Cập nhật lại nhãn ước tính xu trên dropdown Bắn tối đa khi đổi phòng hoặc bật/tắt Cuồng Nộ."""
        if self.zobo_submode not in ("hunt_200x", "hunt_500x", "hunt_1000x"):
            return
        mult = 500 if self.zobo_submode == "hunt_500x" else (1000 if self.zobo_submode == "hunt_1000x" else 200)
        self._zobo_fire_sec_map = self._build_zobo_fire_sec_map(mult, use_enrage=self.zobo_use_enrage)
        keys = list(self._zobo_fire_sec_map.keys())
        self.opt_zobo_fire.configure(values=keys)
        matched_key = next(
            (k for k, v in self._zobo_fire_sec_map.items() if abs(v - self.zobo_max_fire_sec) < 0.1),
            keys[0],
        )
        self.opt_zobo_fire.set(matched_key)

    def _on_zobo_submode_changed(self, label: str) -> None:
        if self.is_running:
            return
        self.zobo_submode = self._zobo_submode_map.get(label, "farm_1x")
        # Tự chọn mặc định Cuồng Nộ an toàn theo chế độ (1× = Tự bật, 200×/500×/1000× = Tắt để tránh đốt xu)
        if self.zobo_submode == "farm_1x":
            self.zobo_use_enrage = True
            self._update_pair_style(self.btn_zobo_enrage_on, self.btn_zobo_enrage_off)
        elif self.zobo_submode in ("hunt_200x", "hunt_500x", "hunt_1000x"):
            self.zobo_use_enrage = False
            self._update_pair_style(self.btn_zobo_enrage_off, self.btn_zobo_enrage_on)
            self._refresh_zobo_fire_labels()
        self.log(f"Zobo: Chế độ -> {label}")
        self._refresh_option_rows()

    def _on_zobo_fire_changed(self, label: str) -> None:
        if self.is_running:
            return
        self.zobo_max_fire_sec = float(
            self._zobo_fire_sec_map.get(label, getattr(config, "ZOBO_DEFAULT_MAX_FIRE_SEC", 8.0))
        )
        self.log(f"Zobo: Bắn tối đa -> {self.zobo_max_fire_sec:.1f}s")
        self._update_mode_hint()

    def _set_zobo_enrage(self, enabled: bool) -> None:
        if self.is_running:
            return
        self.zobo_use_enrage = bool(enabled)
        if enabled:
            self._update_pair_style(self.btn_zobo_enrage_on, self.btn_zobo_enrage_off)
            self.log("Zobo: Cuồng Nộ -> Tự bật")
        else:
            self._update_pair_style(self.btn_zobo_enrage_off, self.btn_zobo_enrage_on)
            self.log("Zobo: Cuồng Nộ -> Tắt hẳn")
        self._refresh_zobo_fire_labels()
        self._update_mode_hint()

    def _on_block_target_changed(self, label: str) -> None:
        if self.is_running:
            return
        self.block_target_score = int(
            self._block_target_map.get(label, getattr(config, "BLOCK_DEFAULT_TARGET_SCORE", 8000))
        )
        self.log(f"Xếp Gạch: Mục tiêu -> {label}")
        self._update_mode_hint()

    def _on_block_pace_changed(self, label: str) -> None:
        if self.is_running:
            return
        self.block_pace_profile = str(
            self._block_pace_map.get(label, getattr(config, "BLOCK_DEFAULT_PACE_PROFILE", "human_fast"))
        )
        self.log(f"Xếp Gạch: Nhịp kéo -> {label}")
        self._update_mode_hint()

    def _on_block_lift_changed(self, label: str) -> None:
        if self.is_running:
            return
        self.block_lift_offset = float(
            self._block_lift_map.get(label, getattr(config, "BLOCK_DEFAULT_LIFT_OFFSET_CELLS", 0.0))
        )
        self.log(f"Xếp Gạch: Nâng tay -> {label}")
        self._update_mode_hint()

    def open_block_simulator(self) -> None:
        """Mở cửa sổ mô phỏng Event Xếp Gạch 8×8 để kiểm thử trực quan offline."""
        self.log(
            f"Mở Mô Phỏng Xếp Gạch 8×8 · Mục tiêu: {self.block_target_score:,}đ · Nhịp: {self.block_pace_profile}"
        )
        launch_simulator_window(
            parent=self,
            target_score=self.block_target_score,
            pace_profile=self.block_pace_profile,
            log_cb=self.log,
        )

    def _on_adventure_strategy_changed(self, label: str) -> None:
        if self.is_running:
            return
        self.adventure_strategy = self._adv_strategy_map.get(label, "silver_ev")
        self.log(f"Phiêu lưu: Chiến lược -> {label}")
        self._update_mode_hint()

    def _on_adventure_torch_changed(self, label: str) -> None:
        if self.is_running:
            return
        self.adventure_torch_override = int(
            self._adv_torch_map.get(label, getattr(config, "PHIEULUU_DEFAULT_TORCH_BONUS", 0))
        )
        self.log(f"Phiêu lưu: Nâng đuốc -> {label}")
        self._update_mode_hint()

    def _set_capture_mode(self, cmode: str) -> None:
        if self.is_running:
            return
        self.capture_mode = cmode
        if cmode == "mss":
            self._update_pair_style(self.btn_cap_mss, self.btn_cap_adb)
            self.log("Đọc ảnh: Hiển thị (MSS)")
        else:
            self._update_pair_style(self.btn_cap_adb, self.btn_cap_mss)
            self.log("Đọc ảnh: Chạy ngầm (ADB)")
        self._update_mode_hint()

    def _on_fishing_mode_changed(self, label: str) -> None:
        if self.is_running:
            return
        mode = self._fishing_mode_map.get(label, "win32_bg")
        self._set_fishing_click_mode(mode)

    def _on_fishing_bait_changed(self, label: str) -> None:
        if self.is_running:
            return
        self.fishing_target_luck = int(self._fishing_bait_map.get(label, 0))
        self.log(f"Câu cá: Rải mồi -> {label}")
        self._update_mode_hint()

    def _set_fishing_click_mode(self, mode: str) -> None:
        if self.is_running:
            return
        self.fishing_click_mode = mode
        mode_labels = {
            "win32_bg": "Ngầm siêu tốc (Win32)",
            "mouse": "Chiếm chuột (0.02s)",
            "adb": "Click ảo (ADB)",
        }
        self.log(f"Câu cá: {mode_labels.get(mode, mode)}")
        self._update_mode_hint()

    def _select_mode(self, mode: str) -> None:
        if self.is_running:
            return
        self.selected_mode = mode

        inactive_cfg = {"fg_color": "transparent", "hover_color": "#182030", "text_color": TEXT_MUTED}
        active_cfg = {"fg_color": ACCENT_BLUE, "hover_color": ACCENT_BLUE_HOVER, "text_color": "#ffffff"}
        self.btn_mode_rally.configure(**inactive_cfg)
        self.btn_mode_fishing.configure(**inactive_cfg)
        self.btn_mode_adventure.configure(**inactive_cfg)
        self.btn_mode_zobo.configure(**inactive_cfg)
        self.btn_mode_block.configure(**inactive_cfg)

        if mode == "rally":
            self.btn_mode_rally.configure(**active_cfg)
            self.log("Chế độ: Auto Rally")
        elif mode == "fishing":
            self.btn_mode_fishing.configure(**active_cfg)
            self.log("Chế độ: Auto Câu Cá")
        elif mode == "adventure":
            self.btn_mode_adventure.configure(**active_cfg)
            self.log("Chế độ: Auto Phiêu Lưu")
        elif mode == "zobo":
            self.btn_mode_zobo.configure(**active_cfg)
            self.log("Chế độ: Auto Zobo Shooter")
        elif mode == "block":
            self.btn_mode_block.configure(**active_cfg)
            self.log("Chế độ: Auto Xếp Gạch 8×8 (Human-like)")

        self._refresh_option_rows()

    def _build_action_button(self) -> None:
        """1 nút điều khiển chính duy nhất (Bắt đầu / Dừng), đồng bộ với phím tắt."""
        self.btn_toggle = ctk.CTkButton(
            self,
            text=self._toggle_btn_label(False),
            height=42,
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            fg_color="#059669",
            hover_color="#047857",
            corner_radius=10,
            text_color="#ffffff",
            command=self.toggle_auto,
        )
        self.btn_toggle.pack(fill="x", padx=18, pady=(0, 8))

    def _build_log_card(self) -> None:
        log_box = ctk.CTkFrame(
            self,
            corner_radius=10,
            fg_color=BG_SURFACE,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        log_box.pack(fill="both", expand=True, padx=18, pady=(0, 14))

        log_top = ctk.CTkFrame(log_box, fg_color="transparent")
        log_top.pack(fill="x", padx=12, pady=(8, 4))

        ctk.CTkLabel(
            log_top,
            text="NHẬT KÝ",
            font=ctk.CTkFont(family="Segoe UI", size=10, weight="bold"),
            text_color=TEXT_SUBTLE,
        ).pack(side="left")

        ctk.CTkButton(
            log_top,
            text="Xóa",
            width=44,
            height=20,
            font=ctk.CTkFont(family="Segoe UI", size=10, weight="bold"),
            fg_color=BTN_GHOST_BG,
            hover_color=BTN_GHOST_HOVER,
            border_width=1,
            border_color=BTN_GHOST_BORDER,
            corner_radius=5,
            text_color=TEXT_MUTED,
            command=self.clear_log,
        ).pack(side="right")

        self.txt_log = ctk.CTkTextbox(
            log_box,
            font=ctk.CTkFont(family="Consolas", size=11),
            fg_color=BG_INSET,
            text_color="#cbd5e1",
            corner_radius=7,
            wrap="word",
        )
        self.txt_log.pack(fill="both", expand=True, padx=10, pady=(0, 10))

    def _append_log(self, line: str) -> None:
        try:
            self.txt_log.insert("end", line)
            self.txt_log.see("end")
        except Exception:
            pass

    def log(self, msg: str) -> None:
        """Ghi log an toàn từ cả main thread lẫn background worker thread."""
        line = f"[{time.strftime('%H:%M:%S')}] {msg}\n"
        if threading.current_thread() is threading.main_thread():
            self._append_log(line)
        else:
            try:
                self.after(0, lambda text=line: self._append_log(text))
            except Exception:
                pass

    def clear_log(self) -> None:
        self.txt_log.delete("1.0", "end")

    def _build_target_options(
        self,
        windows: List[Dict[str, Any]],
        devices: List[Dict[str, str]],
    ) -> List[str]:
        """Gộp Cửa sổ giả lập + Cổng ADB tương ứng thành 1 danh sách chọn duy nhất."""
        self._target_label_to_pair.clear()
        labels: List[str] = []
        used_labels: set = set()
        paired_serials: set = set()

        for win in windows:
            matched_serial = match_window_to_adb_serial(win, devices)
            if matched_serial:
                paired_serials.add(matched_serial)

            base = win["title"]
            if win.get("is_minimized"):
                base = f"{base} [Thu nhỏ]"
            if matched_serial:
                base = f"{base} · {matched_serial}"

            label = base
            if label in used_labels:
                label = f"{base} (#{win['hwnd']})"
            used_labels.add(label)
            self._target_label_to_pair[label] = (win, matched_serial)
            labels.append(label)

        # Thêm các thiết bị ADB chưa ghép được với cửa sổ nào (hữu ích khi chạy ngầm ADB thuần)
        for dev in devices:
            serial = dev["serial"]
            if serial in paired_serials:
                continue
            label = f"ADB ngầm · {dev['label']}"
            if label in used_labels:
                label = f"ADB ngầm · {serial}"
            used_labels.add(label)
            self._target_label_to_pair[label] = (None, serial)
            labels.append(label)

        if not labels:
            self._target_label_to_pair[NO_TARGET_LABEL] = (None, None)
            labels.append(NO_TARGET_LABEL)

        return labels

    def _build_adb_options(self, devices: List[Dict[str, str]]) -> List[str]:
        """Tạo danh sách nhãn duy nhất cho dropdown Cổng ADB (chế độ chỉnh tay)."""
        self._adb_label_to_serial.clear()
        if not devices:
            return [NO_ADB_LABEL]

        labels: List[str] = []
        for dev in devices:
            label = dev["label"]
            if label in self._adb_label_to_serial:
                label = f"{dev['serial']}"
            self._adb_label_to_serial[label] = dev["serial"]
            labels.append(label)
        return labels

    def _set_adb_override_visible(self, visible: bool) -> None:
        """Ẩn/hiện dòng chọn tay Cổng ADB khi cần thiết."""
        self._show_adb_override = visible
        if visible:
            self.adb_override_row.pack(fill="x", pady=(6, 0))
            self.btn_adb_override.configure(
                fg_color=ACCENT_BLUE,
                hover_color=ACCENT_BLUE_HOVER,
                border_color=ACCENT_BLUE,
                text_color="#ffffff",
            )
        else:
            self.adb_override_row.pack_forget()
            self.btn_adb_override.configure(
                fg_color=BTN_GHOST_BG,
                hover_color=BTN_GHOST_HOVER,
                border_color=BTN_GHOST_BORDER,
                text_color=TEXT_MUTED,
            )

    def _toggle_adb_override(self) -> None:
        if self.is_running:
            return
        self._set_adb_override_visible(not self._show_adb_override)

    def _apply_window_selection(self, win_info: Optional[Dict[str, Any]]) -> None:
        """Cập nhật cửa sổ giả lập đang gắn với phiên app hiện tại."""
        self.selected_win_info = win_info
        if win_info is None:
            self.selected_hwnd = None
            self.emulator_win = None
            self.game_vp = None
            return

        self.selected_hwnd = int(win_info["hwnd"])
        self.emulator_win = win_info.get("window")
        self.game_vp = get_viewport_by_hwnd(self.selected_hwnd, win_info.get("title", ""))

    def _sync_screen_size_orientation(self) -> None:
        if not self.adb.screen_size or not self.game_vp:
            return
        sw, sh = self.adb.screen_size
        vw, vh = self.game_vp[2], self.game_vp[3]
        if (vw < vh and sw > sh) or (vw > vh and sw < sh):
            self.adb.screen_size = (sh, sw)

    def _update_device_card_summary(self) -> None:
        """Cập nhật đèn trạng thái, thông tin tóm tắt và tiêu đề cửa sổ app."""
        serial = self.adb.active_serial
        win_title = self.selected_win_info["title"] if self.selected_win_info else ""

        if self.selected_hwnd and not self.game_vp:
            self.game_vp = get_viewport_by_hwnd(self.selected_hwnd, win_title)
        self._sync_screen_size_orientation()

        if serial and self.adb.screen_size and self.adb.screen_size[0] > 0:
            sw, sh = self.adb.screen_size
            if self.game_vp:
                vw, vh = self.game_vp[2], self.game_vp[3]
                vp_txt = f"VP {vw}x{vh}"
            elif self.selected_win_info and self.selected_win_info.get("is_minimized"):
                vp_txt = "Thu nhỏ (ADB)"
            else:
                vp_txt = "Chạy ngầm ADB"

            display_name = win_title or "Chế độ chạy ngầm ADB"
            details = f"{serial} · {sw}x{sh} · {vp_txt}"
            self._set_device_status("#10b981", display_name, details)
            short_title = win_title if win_title else serial
            self.title(f"COC AutoMaster — {short_title} ({serial})")
        elif serial:
            display_name = win_title or "Thiết bị ADB"
            self._set_device_status("#f59e0b", f"{display_name} (Đang lấy kích thước)", f"{serial} · Thử quét lại nếu cần")
            self.title(f"COC AutoMaster — {serial}")
        elif self.selected_win_info:
            self._set_device_status("#f59e0b", f"{win_title} (Cần bật ADB)", "Bật Cầu gỡ lỗi Android (ADB) trong Cài đặt")
            self.title(f"COC AutoMaster — {win_title}")
        else:
            self._set_device_status("#ef4444", "Chưa tìm thấy giả lập", "Hãy mở giả lập và bật ADB rồi bấm Quét lại")
            self.title("COC AutoMaster")

    def _connect_serial_async(self, serial: str, reason: str = "") -> None:
        """Kết nối tới một ADB serial chỉ định trên luồng ngầm."""
        def _worker():
            ok = self.adb.connect_device(serial)
            def _on_done():
                self._update_device_card_summary()
                if ok:
                    msg = f"Đã kết nối ADB: {serial}"
                    if reason:
                        msg = f"{msg} ({reason})"
                    self.log(msg)
                else:
                    self.log(f"[Cảnh báo] Không kết nối được ADB {serial}: {self.adb.last_error}")
            self.after(0, _on_done)

        threading.Thread(target=_worker, daemon=True).start()

    def _sync_adb_dropdown_selection(self, serial: Optional[str]) -> None:
        if not serial:
            self.opt_adb.set(NO_ADB_LABEL)
            return
        for lbl, ser in self._adb_label_to_serial.items():
            if ser == serial:
                self.opt_adb.set(lbl)
                return

    def _on_target_selected(self, choice: str) -> None:
        if self.is_running:
            return
        win_info, matched_serial = self._target_label_to_pair.get(choice, (None, None))
        self._apply_window_selection(win_info)

        if win_info is None and matched_serial is None:
            self._update_device_card_summary()
            return

        target_name = win_info["title"] if win_info is not None else "Chế độ chạy ngầm ADB"
        self.log(f"Đã chọn giả lập: {target_name}")

        if matched_serial:
            self._sync_adb_dropdown_selection(matched_serial)
            if matched_serial != self.adb.active_serial:
                self._connect_serial_async(matched_serial)
                return
        elif len(self.detected_adb_devices) > 1:
            # Không tự ghép được -> tự mở dòng Cổng ADB để người dùng chọn tay
            self._set_adb_override_visible(True)
            self.log("[Gợi ý] Chưa tự ghép được cổng ADB — vui lòng chọn ở mục Cổng ADB bên dưới.")

        self._update_device_card_summary()

    def _on_adb_selected(self, choice: str) -> None:
        if self.is_running:
            return
        serial = self._adb_label_to_serial.get(choice)
        if not serial:
            return
        self._connect_serial_async(serial, reason="chọn tay")

    def refresh_connection(self) -> None:
        """Quét toàn bộ cửa sổ giả lập và các cổng ADB đang mở trên luồng ngầm."""
        def _worker():
            self.log("Đang quét danh sách giả lập và cổng ADB...")
            windows = find_all_emulator_windows(include_minimized=True)
            devices = self.adb.scan_all_devices()

            def _apply_scan_results():
                prev_hwnd = self.selected_hwnd
                prev_serial = self.adb.active_serial

                self.detected_windows = windows
                self.detected_adb_devices = devices

                target_labels = self._build_target_options(windows, devices)
                self.opt_target.configure(values=target_labels)

                adb_labels = self._build_adb_options(devices)
                self.opt_adb.configure(values=adb_labels)

                # Chọn lại mục trước đó nếu còn tồn tại, ngược lại chọn giả lập đầu tiên
                chosen_label = target_labels[0]
                chosen_win_info: Optional[Dict[str, Any]] = None
                chosen_serial: Optional[str] = None
                matched_prev = False

                if prev_hwnd is not None:
                    for lbl, (w_info, m_ser) in self._target_label_to_pair.items():
                        if w_info is not None and w_info["hwnd"] == prev_hwnd:
                            chosen_label = lbl
                            chosen_win_info = w_info
                            chosen_serial = m_ser
                            matched_prev = True
                            break

                if not matched_prev and prev_serial:
                    for lbl, (w_info, m_ser) in self._target_label_to_pair.items():
                        if m_ser == prev_serial:
                            chosen_label = lbl
                            chosen_win_info = w_info
                            chosen_serial = m_ser
                            matched_prev = True
                            break

                if not matched_prev:
                    chosen_win_info, chosen_serial = self._target_label_to_pair.get(chosen_label, (None, None))

                self.opt_target.set(chosen_label)
                self._apply_window_selection(chosen_win_info)

                # Giữ serial đang chọn tay nếu còn online và không bị thay thế khi mới quét lần đầu
                available_serials = {d["serial"] for d in devices}
                if prev_serial and prev_serial in available_serials and (chosen_serial is None or self._show_adb_override):
                    chosen_serial = prev_serial
                elif not chosen_serial and devices:
                    chosen_serial = devices[0]["serial"]

                if chosen_serial:
                    self._sync_adb_dropdown_selection(chosen_serial)
                    self._connect_serial_async(chosen_serial)
                else:
                    self._sync_adb_dropdown_selection(None)
                    self.adb.active_serial = None
                    self.adb.screen_size = None
                    self._update_device_card_summary()
                    self.log("[Cảnh báo] Chưa thấy cổng ADB nào mở. Hãy bật ADB trong cài đặt giả lập.")

                # Nếu cửa sổ không tự ghép được ADB khi có nhiều thiết bị -> mở sẵn dòng chọn tay
                if chosen_win_info is not None and match_window_to_adb_serial(chosen_win_info, devices) is None and len(devices) > 1:
                    self._set_adb_override_visible(True)

                if len(windows) > 1 or len(devices) > 1:
                    self.log(
                        f"Phát hiện {len(windows)} cửa sổ & {len(devices)} thiết bị ADB. "
                        "Chọn giả lập ở mục 'Giả lập' (nếu ghép nhầm bấm nút 'ADB' để chỉnh tay)."
                    )

            self.after(0, _apply_scan_results)

        threading.Thread(target=_worker, daemon=True).start()

    def _set_device_status(self, dot_color: str, name: str, details: str) -> None:
        self.lbl_status_dot.configure(text_color=dot_color)
        self.lbl_emulator_name.configure(text=name)
        self.lbl_details.configure(text=details)

    def test_single_click(self) -> None:
        use_win32_test = (
            (self.selected_mode == "fishing" and self.fishing_click_mode == "win32_bg")
            or (self.selected_mode in ("rally", "adventure", "zobo", "block") and self.capture_mode == "mss")
        )
        if use_win32_test:
            if self.selected_hwnd is None:
                self.log("Chưa chọn cửa sổ giả lập để test click Win32.")
                return
            vp = self.get_current_viewport()
            if vp is None:
                self.log("Cửa sổ giả lập đang bị thu nhỏ, mở lên rồi test lại.")
                return
            hwnd = self.selected_hwnd

            def _win32_worker():
                self.log("Test click ngầm Win32 sau 1s...")
                time.sleep(1)
                cx = vp[0] + vp[2] // 2
                cy = vp[1] + vp[3] // 2
                ok, err = post_background_click(hwnd, cx, cy, hold_sec=0.04, jitter_px=0, expected_vp=vp)
                if ok:
                    self.log(f"[OK] Test click Win32 xong ({cx}, {cy}).")
                elif err == ERROR_ACCESS_DENIED:
                    self.log("Windows chặn click ngầm (ERROR_ACCESS_DENIED), hãy mở app bằng Run as Administrator.")
                else:
                    self.log(f"Không gửi được click Win32 (mã lỗi: {err}).")

            threading.Thread(target=_win32_worker, daemon=True).start()
            return

        if not self.adb.active_serial or not self.adb.screen_size:
            self.log("Chưa kết nối ADB để test click.")
            return

        vp = self.get_current_viewport()
        screen_sz = self.adb.screen_size

        def _worker():
            self.log("Test click ADB sau 1s...")
            time.sleep(1)
            if vp:
                cx = vp[0] + vp[2] // 2
                cy = vp[1] + vp[3] // 2
                ax, ay = screen_to_android(cx, cy, vp, screen_sz)
            else:
                ax, ay = screen_sz[0] // 2, screen_sz[1] // 2
            ok = self.adb.tap(ax, ay)
            if ok:
                self.log(f"[OK] Test click ADB xong ({ax}, {ay}).")
            else:
                err_detail = f" ({self.adb.last_error})" if self.adb.last_error else ""
                self.log(f"Không gửi được lệnh chạm ADB{err_detail}. Kiểm tra cài đặt ADB/Root.")

        threading.Thread(target=_worker, daemon=True).start()

    def get_current_viewport(self) -> Optional[Tuple[int, int, int, int]]:
        """Lấy viewport theo đúng cửa sổ giả lập đã chọn (không tự nhảy sang giả lập khác)."""
        if self.selected_hwnd is None:
            return None
        fallback_title = self.selected_win_info.get("title", "") if self.selected_win_info else ""
        vp = get_viewport_by_hwnd(self.selected_hwnd, fallback_title)
        if vp is not None:
            self.game_vp = vp
        return vp

    def _set_controls_state(self, state: str) -> None:
        for widget in (
            self.btn_rescan,
            self.opt_target,
            self.btn_adb_override,
            self.opt_adb,
            self.opt_hotkey,
            self.btn_mode_rally,
            self.btn_mode_fishing,
            self.btn_mode_adventure,
            self.btn_mode_zobo,
            self.btn_mode_block,
            self.btn_cap_mss,
            self.btn_cap_adb,
            self.opt_fishing_mode,
            self.opt_fishing_bait,
            self.opt_adv_strategy,
            self.opt_adv_torch,
            self.opt_zobo_submode,
            self.opt_zobo_fire,
            self.btn_zobo_enrage_on,
            self.btn_zobo_enrage_off,
            self.opt_block_target,
            self.opt_block_pace,
            self.opt_block_lift,
            self.btn_block_sim,
        ):
            widget.configure(state=state)

    def start_auto(self) -> None:
        if self.is_running:
            return

        mode = self.selected_mode
        needs_adb = (
            (mode == "fishing" and self.fishing_click_mode == "adb")
            or (mode in ("rally", "adventure", "zobo", "block") and self.capture_mode == "adb")
        )
        if needs_adb and not self.adb.active_serial:
            self.log("Chưa kết nối ADB. Bấm Quét lại hoặc chọn cổng ADB.")
            return

        needs_visible_window = (mode == "fishing") or (
            mode in ("rally", "adventure", "zobo", "block") and self.capture_mode == "mss"
        )
        if needs_visible_window and self.selected_hwnd is None:
            self.log("Chưa chọn cửa sổ giả lập (hoặc chuyển sang Chạy ngầm ADB).")
            return
        if needs_visible_window and self.get_current_viewport() is None:
            self.log("Cửa sổ giả lập đang bị thu nhỏ, hãy mở lên để MSS đọc ảnh.")

        self.is_running = True
        self.stop_event.clear()
        self._set_controls_state("disabled")
        self.btn_toggle.configure(
            text=self._toggle_btn_label(True),
            fg_color="#dc2626",
            hover_color="#b91c1c",
        )

        mode_names = {
            "rally": "Auto Rally",
            "fishing": "Auto Câu Cá",
            "adventure": "Auto Phiêu Lưu",
            "zobo": "Auto Zobo",
            "block": "Auto Xếp Gạch 8×8",
        }
        conn_info = (
            f"ADB ({self.adb.active_serial})"
            if needs_adb
            else (
                "Chuột 0.02s"
                if (mode == "fishing" and self.fishing_click_mode == "mouse")
                else "MSS + Win32 Ngầm"
            )
        )
        self.log(f"Bắt đầu {mode_names.get(mode, mode)} · {conn_info}")

        def _runner():
            try:
                if mode == "rally":
                    run_rally_loop(
                        self.adb,
                        self.get_current_viewport,
                        self.stop_event,
                        self.log,
                        capture_mode=self.capture_mode,
                        get_hwnd_func=lambda: self.selected_hwnd,
                    )
                elif mode == "fishing":
                    run_fishing_loop(
                        self.adb,
                        self.get_current_viewport,
                        self.stop_event,
                        self.log,
                        click_mode=self.fishing_click_mode,
                        get_hwnd_func=lambda: self.selected_hwnd,
                        target_luck=self.fishing_target_luck,
                    )
                elif mode == "adventure":
                    run_adventure_loop(
                        self.adb,
                        self.get_current_viewport,
                        self.stop_event,
                        self.log,
                        capture_mode=self.capture_mode,
                        strategy=self.adventure_strategy,
                        torch_bonus_override=self.adventure_torch_override,
                        get_hwnd_func=lambda: self.selected_hwnd,
                    )
                elif mode == "zobo":
                    run_zobo_loop(
                        self.adb,
                        self.get_current_viewport,
                        self.stop_event,
                        self.log,
                        capture_mode=self.capture_mode,
                        click_mode="win32_bg" if self.capture_mode == "mss" else "adb",
                        submode=self.zobo_submode,
                        max_fire_sec=self.zobo_max_fire_sec,
                        use_enrage_200x=self.zobo_use_enrage,
                        use_enrage_1x=self.zobo_use_enrage,
                        get_hwnd_func=lambda: self.selected_hwnd,
                    )
                elif mode == "block":
                    run_block_puzzle_loop(
                        self.adb,
                        self.get_current_viewport,
                        self.stop_event,
                        self.log,
                        capture_mode=self.capture_mode,
                        target_score=self.block_target_score,
                        pace_profile=self.block_pace_profile,
                        lift_offset_cells=self.block_lift_offset,
                        get_hwnd_func=lambda: self.selected_hwnd,
                    )
            except Exception as e:
                self.log(f"[Lỗi tiến trình] {e}")
            finally:
                self.after(0, self._on_worker_finished)

        self.worker_thread = threading.Thread(target=_runner, daemon=True)
        self.worker_thread.start()

    def stop_auto(self) -> None:
        if not self.is_running:
            return
        self.log("Đang dừng tiến trình...")
        self.stop_event.set()

    def _on_worker_finished(self) -> None:
        self.is_running = False
        self._set_controls_state("normal")
        self.btn_toggle.configure(
            text=self._toggle_btn_label(False),
            fg_color="#059669",
            hover_color="#047857",
        )
        self.log("Đã dừng.")

    def on_closing(self) -> None:
        self.stop_event.set()
        self._clear_global_hotkey()
        # Không gọi 'adb kill-server' khi đóng app vì các cửa sổ COC AutoMaster khác
        # đang dùng chung tiến trình ADB server trên Windows.
        self.destroy()


def run() -> None:
    setup_windows_environment()
    app = AutoApp()
    app.mainloop()


if __name__ == "__main__":
    run()
