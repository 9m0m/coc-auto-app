# COC AutoMaster

Tool hỗ trợ tự động cho **Clash of Critters** trên giả lập Android (**BlueStacks 5, LDPlayer, MuMu, Nox, MEmu**).

- **Tải bản chạy ngay:** [GitHub Releases - COC AutoMaster](https://github.com/9m0m/coc-auto-app/releases/latest)
- Mở trực tiếp `COC_AutoMaster.exe` (đã đóng gói sẵn ADB & thư viện, không cần cài Python).

---

## 1. Bật ADB Trên Giả Lập (Bắt buộc)

Tool dùng kết nối nội bộ `127.0.0.1` để gửi chạm/vuốt ngầm vào giả lập (an toàn, nhẹ máy, không sửa file game). Nếu giả lập đã bật sẵn ADB thì giữ nguyên.

- **BlueStacks 5:** Cài đặt (`Ctrl + Shift + I`) → **Nâng cao** → Bật **Cầu gỡ lỗi Android (ADB)** → **Lưu thay đổi**.
- **LDPlayer 9 / 4:** Cài đặt → **Khác** → Gỡ lỗi ADB chọn **Mở kết nối từ xa (Open remote connection)** → thẻ **Cơ bản** bật **Quyền Root** → Lưu & khởi động lại giả lập. *(Đóng quảng cáo/sidebar trồi ra nếu có).*
- **MuMu 12 / 6:** Cài đặt → **Khác / Cài đặt chung** (MuMu 12) hoặc **Cơ bản** (MuMu 6) → Bật **ADB Debugging** → Lưu & khởi động lại.
- **NoxPlayer:** Cài đặt → **Cài đặt chung** bật **Root** → **Điện thoại & Mạng / Nâng cao** bật **ADB / USB Debugging** → Lưu & khởi động lại.
- **MEmu Play:** Cài đặt → **Nâng cao** → Bật **Root** & **Kết nối ADB** → Lưu & khởi động lại.

> **Độ phân giải khuyến nghị:** Portrait **900x1600** hoặc **720x1280** (Phone mode). Vẫn tự đồng bộ nếu đang để Tablet ngang.

### Cấu hình tài nguyên BlueStacks khuyến nghị (tránh lag / click trượt)

Tool đồng bộ thao tác theo thời gian thực dựa trên khung hình giả lập. Nếu cấp quá ít tài nguyên (ví dụ `1 Core / 2 GB RAM`), giả lập dễ tụt FPS, giật lúc cuộn danh sách Rally hoặc đóng popup trễ dẫn đến chạm lặp / bắt kèo chậm:

- **Tối thiểu:** **2 Core CPU** – **4 GB RAM** *(chế độ Cân bằng hoặc Cao)*.
- **Khuyên dùng:** **4 Core CPU** – **4–8 GB RAM** *(chế độ **Hiệu suất cao / High performance**)*.
- **FPS & Eco Mode:** Giữ **30–60 FPS** ổn định và **tắt Eco Mode** để tránh giả lập tự bóp khung hình.
- **Máy cấu hình thấp:** Nếu dùng `MSS` bị giật khung hình khi chạy Auto Rally hoặc Phiêu Lưu, nên chuyển sang **Chạy ngầm (ADB)** để nhịp quét ổn định hơn.

---

## 2. Hướng Dẫn Nhanh

1. Mở giả lập, vào sẵn màn hình game tương ứng với chế độ cần chạy.
2. Mở `COC_AutoMaster.exe` → kiểm tra trạng thái **xanh lá** (hoặc bấm **Quét Giả Lập**).
3. Chọn chế độ → bấm **▶ BẮT ĐẦU (`F8`)** hoặc **⏸ TẠM DỪNG (`F8`)**.

---

## 3. Các Chế Độ Hoạt Động

### Auto Rally
- **Gold Rush & Sa Hải Dune (Qua Chat Liên Minh):** Mở sẵn Mapview hoặc khung Chat. Tự động mở Chat, chuyển đúng tab **Liên Minh**, lọc thẻ Rally (tím / hồng san hô / vàng / xanh lam), chống trôi tin mỗi `8s`, xử lý cả bảng đơn lẫn bảng nhiều Rally (Type A), nhận thưởng và quay lại Chat camp tiếp.

### Auto Câu Cá
- Mở sẵn hồ câu cá. Tự quăng cần, chờ cá cắn, kéo rãnh vàng và đóng thẻ nhận thưởng.
- **Chiếm chuột:** Phản xạ `0.02s`, tỉ lệ Hoàn Hảo cao nhất (tạm chiếm chuột lúc giật cá).
- **Click ảo:** Chạy ngầm qua ADB, không chiếm chuột (trễ ~300ms).

### Auto Phiêu Lưu (Thông Minh — Hỗ trợ Tiếng Việt & Tiếng Anh)
- **Chuẩn bị & Setup:**
  1. Vào sẵn **Sảnh Phiêu Lưu** (`Bắt Đầu Phiêu Lưu!` / `Start Adventure!`) và chọn trước hệ số nhân (`1x`, `10x`, `50x`...). *(Khuyên đi cùng 1–3 đồng đội online để lấy buff `+5% / +8% / +10%` tỉ lệ thắng; biểu tượng cánh tay `Lv.1..3` ở góc dưới bên phải là cấp đồng đội online, không phải cấp Đuốc).*
  2. Trên `COC_AutoMaster.exe`, chọn tab **Phiêu Lưu** $\rightarrow$ chọn **Chiến lược**, **Nâng đuốc**, và **Đọc ảnh** (`MSS` hoặc `Chạy ngầm ADB`) $\rightarrow$ bấm **▶ BẮT ĐẦU (`F8`)**.
- **Cách chọn Chiến lược gặp Boss Zobo:**
  - **`Tối ưu Bạc (EV)` *(Mặc định — khuyên dùng cày quà cá nhân)*:** Khi gặp Zobo, tool tự đọc Chặng, `Tỷ lệ thắng` (gồm cả `%` đồng đội), tự mở **Ba lô** đếm số món (hỗ trợ cả túi lớn tới 4+ hàng) và tính tổng Xu Bạc, sau đó so sánh:
    - **Lãi kỳ vọng (`Expected Gain`):** $\text{Total\_Gain}(\text{Effective Stage}) \times \text{Multiplier} \times p_{\text{thắng}}$
    - **Rủi ro mất đồ (`Expected Loss`):** $\text{Tổng\_Bạc\_Balo} \times \frac{\max(1, \lfloor 0.30 \times N \rfloor)}{N} \times (1 - p_{\text{thắng}})$
    - Nếu **Lãi > Rủi ro** $\rightarrow$ bấm **Chiến Đấu**; ngược lại $\rightarrow$ bấm **Rút Lui** để bảo toàn 100% cổ vật và được hoàn 1 chặng đuốc.
  - **`EV + Bảo vệ S` *(Dành cho team đua top Xu Vàng)*:** Nếu trong Ba lô đã có cổ vật **hạng `S`** $\rightarrow$ **Rút Lui** ngay; chưa có `S` $\rightarrow$ đánh/rút theo công thức EV Xu Bạc ở trên.
  - **`Bảo vệ Grade S`:** Chỉ cần phát hiện hạng **`S`** trong Ba lô là **Rút Lui**; chưa có `S` $\rightarrow$ tiếp tục **Chiến Đấu**.
  - **`Luôn Đánh`:** Không kiểm tra Ba lô, gặp Zobo là **Chiến Đấu** 100%.
- **Tùy chọn Nâng đuốc (Chọn tay theo mốc Xu Bạc cá nhân):**
  - Biểu tượng `Lv.1..Lv.3` trên màn hình là **đồng đội online**, vì vậy bạn chọn đúng cấp Nâng đuốc hiện tại của mình: **`Lv.1 (+0)`** (mặc định), **`Lv.2 (+2 · 900k Bạc)`**, **`Lv.3 (+4 · 1.9M Bạc)`**, **`Lv.4 (+6 · 5M Bạc)`**, hoặc **`Lv.5 (+8 · 14M Bạc)`** để cộng vào `Effective Stage` (tối đa mốc 28).
- **An toàn & Chống kẹt:**
  - Nếu đang giữ Buff `Golden Touch` / `Rule of Threes` hoặc gặp lỗi đọc màn hình (Fail-safe), tool ưu tiên **Chiến Đấu** để không mất Buff hay rút lui nhầm; chạm đóng popup bảo vật ở góc an toàn tránh nút `X` thoát trận, và tự đóng sạch nút **Ba lô** nếu người chơi mở sẵn khi đang đi ải.

---

## 4. Chế Độ Đọc Màn Hình (MSS vs ADB)

- **Hiển thị (Nhanh - MSS)** *(mặc định, bắt buộc cho Auto Câu Cá)*:
  - Tốc độ ~5ms/frame.
  - **Không thu nhỏ (minimize)** giả lập và **không để cửa sổ khác (kể cả cửa sổ tool) che vùng game**.
- **Chạy ngầm (ADB - Che/Ẩn)** *(chỉ dành cho Auto Rally & Auto Phiêu Lưu)*:
  - Chụp thẳng từ Android (~0.4s/nhịp).
  - **Che cửa sổ khác hoặc thu nhỏ giả lập vẫn chạy.** Nếu minimize BlueStacks, hãy tắt **Eco Mode** để game không bị dừng hình.

---

## 5. Phím Tắt & Hỗ Trợ

- **`F8`:** Bật / Tắt Auto nhanh (toàn cục).
- **`[ ? ]`:** Mở hướng dẫn nhanh ngay trong app.
- **Discord hỗ trợ:** `9m0m`
- **Repo:** https://github.com/9m0m/coc-auto-app
