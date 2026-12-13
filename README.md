# COC AutoMaster

Tool hỗ trợ tự động cho **Clash of Critters** trên giả lập Android (**BlueStacks 5, LDPlayer, MuMu, Nox, MEmu**).

- **Tải bản chạy ngay:** [GitHub Releases - COC AutoMaster](https://github.com/9m0m/coc-auto-app/releases/latest)
- Chạy trực tiếp `COC_AutoMaster.exe` — đã đóng gói sẵn mọi thứ, không cần cài Python hay thư viện ngoài.

---

## 1. Bắt Đầu Nhanh (Không Cần Setup)

Với chế độ mặc định **Hiển thị (MSS + Win32 Ngầm)**, bạn **không cần bật ADB** và **không bị chiếm chuột**:

1. Mở giả lập và vào sẵn màn hình game tương ứng (Chat Liên Minh, Hồ Câu Cá, Phiêu Lưu, Săn Bắn Zobo hoặc Event Xếp Gạch 8×8).
2. Mở `COC_AutoMaster.exe` → chọn đúng cửa sổ ở mục **Giả lập**.
3. Chọn chế độ → bấm **Test click** (nếu muốn kiểm tra nhanh) → bấm **Bắt Đầu (`F8`)**.

> **Lưu ý quyền Admin:** Nếu bạn mở giả lập bằng *Run as Administrator*, hãy mở `COC_AutoMaster.exe` bằng **Run as Administrator** để Windows không chặn click ngầm (nếu lệch quyền, app sẽ tự báo trong Nhật ký).

---

## 2. Hai Chế Độ Hoạt Động (Đều Không Chiếm Chuột)

| Chế độ | Đọc ảnh & Bấm | Cần bật ADB? | Chiếm chuột? | Che / Thu nhỏ giả lập | Khuyên dùng |
| :--- | :--- | :---: | :---: | :---: | :--- |
| **Hiển thị (MSS + Win32 Ngầm)** | Đọc MSS (~15 ms) + Click Win32 (~1–5 ms) | **Không** | **Không** | Không che / không minimize | **Mặc định cho cả 5 chế độ** (nhẹ RAM/CPU khi treo lâu) |
| **Chạy ngầm (ADB)** | Chụp & chạm qua ADB (~0.3–0.4s/nhịp) | **Có** | **Không** | **Thu nhỏ hoặc che kín vẫn chạy** | Khi muốn ẩn hẳn giả lập (**Rally**, **Phiêu Lưu**, **Zobo `1×`**) |

### Khi dùng Hiển thị (MSS + Win32 Ngầm)
- Đặt giả lập gọn ở một góc màn hình (hoặc màn phụ), **không thu nhỏ** và **không để cửa sổ khác che lên vùng game**; chuột vẫn dùng làm việc khác bình thường.
- **Tắt Night Light (Ánh sáng ban đêm), f.lux, bộ lọc ánh sáng xanh và HDR** của Windows để tránh sai màu nhận diện.
- **Tắt Eco Mode** trên BlueStacks để giả lập không hạ FPS nền quá sâu khi bạn đang thao tác ở cửa sổ khác.
- Không khóa màn hình (`Win + L`) và không để máy tự vào chế độ **Sleep**.

### Khi dùng Chạy ngầm (ADB — Thu nhỏ / Che kín)
Chỉ cần bật ADB nếu bạn muốn thu nhỏ/che kín giả lập:
- **BlueStacks 5:** Cài đặt (`Ctrl + Shift + I`) → **Nâng cao** → Bật **Cầu gỡ lỗi Android (ADB)** → Lưu. Nhớ **tắt Eco Mode** để game không đứng hình khi thu nhỏ.
- **LDPlayer 9 / 4:** Cài đặt → **Khác** → Gỡ lỗi ADB chọn **Mở kết nối từ xa** → thẻ **Cơ bản** bật **Quyền Root** → Lưu & khởi động lại giả lập.
- **MuMu 12 / 6:** Cài đặt → **Khác / Cơ bản** → Bật **ADB Debugging** → Khởi động lại.
- **NoxPlayer / MEmu:** Bật **Root** & **ADB / USB Debugging** trong Cài đặt → Khởi động lại.
- Treo nhiều giả lập cùng lúc: bấm nút **`ADB`** trên app để kiểm tra hoặc ghép tay đúng cổng từng giả lập.

---

## 3. Các Chế Độ Tự Động

### Auto Rally (Gold Rush & Sa Hải Dune)
- Mở sẵn Mapview hoặc khung Chat.
- Tự động mở Chat, chọn đúng tab **Liên Minh**, nhận diện thẻ Rally (tím / hồng san hô / vàng / xanh lam), tự cuộn chống trôi tin mỗi `8s`, xử lý cả bảng đơn lẫn danh sách nhiều Rally (Type A), tự nhận thưởng rồi quay lại canh Chat.

### Auto Câu Cá
- Mở sẵn hồ câu cá. Tự thả cần, chờ cá cắn, kéo rãnh vàng và đóng thẻ nhận thưởng.
- **Ngầm siêu tốc (Win32 — mặc định):** Không chiếm chuột, không cần ADB, phản xạ nhanh, bắt tốt cả các nhịp ô vàng hẹp (`nhịp 4–6`).
- **Chiếm chuột (`0.02s`) / Click ảo (`ADB`):** Chế độ dự phòng đổi trực tiếp trên giao diện nếu giả lập của bạn không nhận click Win32 khi mất focus.
- **Rải mồi tự động (tùy chọn):** Chọn `Bật · Giữ Luck 5 / 6 / 7 / 8` ở dòng **Rải mồi**. Tool đọc chỉ số Luck (Cỏ 4 lá) và số Túi mồi, tự mở popup **Rải Mồi** để giữ Luck không thấp hơn mốc đã chọn. Mặc định là `Tắt (Không rải mồi)`.
  - Có các lớp bảo vệ chống phí mồi (đọc lại Luck và số mồi trước khi rải, thử lại mở popup giữa các gói mồi mới). Nên theo dõi Nhật ký ở lần dùng đầu.

### Auto Phiêu Lưu
- Vào sẵn **Sảnh Phiêu Lưu** (chọn trước hệ số `1x`, `10x`...) hoặc bật ngay trong Mê Cung; hỗ trợ cả tiếng Việt lẫn tiếng Anh. *(Đi cùng 1–3 đồng đội online sẽ tăng thêm `+5% / +8% / +10%` tỉ lệ thắng).*
- **Chiến lược khi gặp Zobo:**
  - **`Tối ưu Bạc (EV)` *(mặc định)*:** Tự đọc `% thắng` và mở Balo cộng tổng bạc đang cầm — lãi kỳ vọng lớn hơn rủi ro mất 30% đồ thì **Đánh**, ngược lại thì **Rút Lui** giữ đồ và lấy lại 1 bước đuốc.
  - **`EV + Bảo vệ S`:** Có món **hạng `S`** là **Rút Lui** ngay; chưa có `S` thì tính EV như trên.
  - **`Bảo vệ Grade S`:** Chưa có `S` thì đánh, có `S` mới rút.
  - **`Luôn Đánh`:** Gặp Zobo đánh luôn, bỏ qua kiểm tra Balo.
- **Nâng đuốc:** Chọn đúng cấp Đuốc theo mốc Xu Bạc cá nhân (`Lv.1` `+0`, `Lv.2` `900k`, `Lv.3` `1.9M`, `Lv.4` `5M`, `Lv.5` `14M`). *(Icon cánh tay góc dưới màn hình là số đồng đội online, không phải cấp Đuốc).*

### Auto Xếp Gạch 8×8 (Event 30 giây)
- Dành cho Event xếp gạch bảng **8×8** với khay 3 mảnh, mỗi ván **30 giây**. Mở sẵn màn chơi rồi bấm `F8` (có thể bấm ngay khi còn banner intro, tool tự chờ).
- Tool đọc bảng, khay và điểm bằng nhận diện ảnh, chọn nước đi bằng AI (xóa nhiều dòng, nối **Liên đòn**, giữ bảng thoáng), rồi kéo mảnh thả theo đường cong giống người. Tự dừng quanh mốc điểm đã chọn.
- **Tùy chọn:**
  - **Mục tiêu:** `5,000` / `6,500` / `8,000` *(mặc định)* / `10,000` / `Không giới hạn`.
  - **Nhịp kéo:** `Thoải mái`, `Giống người nhanh` *(mặc định)*, `Nhanh (Test)`.
  - **Nâng tay:** mặc định `+0.25 ô`. Game nâng mảnh lên cao hơn ngón tay một chút, nếu mảnh rơi lệch ô thì đổi mức này. Tool cũng tự dò mức khác khi bị trượt.
  - **Mô phỏng:** mở bộ mô phỏng offline giống video để xem thử cách chạy, không cần có Event.
- **Chống kẹt:** chỉ tính là đặt thành công khi bảng 8×8 thực sự đổi. Nước bị trượt 2 lần sẽ được bỏ qua để thử mảnh hoặc vị trí khác. Nếu kéo ngầm Win32 trượt liên tiếp, tool tự chuyển sang kéo bằng **ADB** (vẫn đọc ảnh bằng MSS).
- **Setup khuyến nghị:** BlueStacks khung dọc 9:16 (`900×1600`), đặt ở **màn chính (DPI 100%)**, không thu nhỏ hay che khung game, nên bật ADB làm đường dự phòng.
- **Lưu ý:** tính năng được hiệu chỉnh từ video chơi thật trên **BlueStacks 5**, các giả lập khác chưa được kiểm chứng riêng. Điểm cuối cùng phụ thuộc tốc độ máy và độ ổn định của thao tác kéo, bản này chưa có số liệu chạy trọn ván Event thật.

### Auto Zobo Shooter
- **Farm Buff `1×`:** Tự về phòng `1×`, nhắm và giữ bắn cụm quái đông nhất (tự dừng khi sân trống, né 4 bệ người chơi, tự đóng popup nếu lỡ bật). Hỗ trợ bật/tắt `Cuồng Nộ` (hết `x0` tự nghỉ `45s`).
- **Săn Shaman `200× / 500× / 1000×`:** Tự ra vào phòng săn Shaman (`0 xu` khi không thấy boss). Gặp Shaman sẽ bật `Khóa Mục Tiêu` (tùy chọn kèm `Cuồng Nộ`), bám boss kể cả khi nháy đỏ và thoát ngay khi Shaman chết/bị KS hoặc chạm trần thời gian (`8s / 12s / 14.5s`).
- **Test `200× (0 xu)`:** Chỉ ra vào quét Shaman và ghi log, không bắn, không tốn xu — nên chạy thử 1–2 phút trước khi săn thật.

---

## 4. Khuyến Nghị Cấu Hình & Mẹo Dùng Ổn Định

- **Khổ màn hình giả lập:** Portrait **900×1600** hoặc **720×1280** (Phone mode).
- **Tài nguyên giả lập (BlueStacks 5):** Tối thiểu **2 Core / 4 GB RAM**, khuyên dùng **4 Core / 4–8 GB RAM** (chế độ *High performance*, **30–60 FPS**, **tắt Eco Mode**). Dùng **MSS + Win32 Ngầm** giúp giảm hẳn tải RAM và tránh crash giả lập khi treo nhiều giờ so với chạy ADB liên tục.
- **Treo nhiều acc cùng lúc:** Mở nhiều cửa sổ `COC_AutoMaster.exe`, chọn riêng từng giả lập và đổi phím tắt (`F8` / `F9` / `F10` / `F11`) ở góc trên bên phải để điều khiển độc lập.
- **Trình duyệt cảnh báo khi tải từ GitHub** (*"isn't commonly downloaded"*): Ở mục **Downloads**, bấm **`...`** → **Keep (Giữ)** → **Show more** → **Keep anyway (Vẫn giữ)**.

---

## 5. Phím Tắt & Liên Hệ

- **`F8` (mặc định):** Bật / Dừng Auto nhanh toàn cục (đổi được sang `F9`, `F10`, `F11` hoặc tắt).
- **`[ ? ]`:** Mở hướng dẫn nhanh ngay trong ứng dụng.
- **Discord hỗ trợ:** `9m0m`
- **Mã nguồn:** https://github.com/9m0m/coc-auto-app
