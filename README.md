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

### Auto Phiêu Lưu
- **Cách bật:** Vào sẵn **Sảnh Phiêu Lưu** (chọn trước hệ số `1x`, `10x`...) hoặc bật luôn khi đang đi trong Mê Cung; hỗ trợ cả tiếng Việt lẫn tiếng Anh. *(Khuyên đi cùng 1–3 đồng đội đang online để lấy thêm `+5% / +8% / +10%` tỉ lệ thắng).*
- **Chọn Chiến lược khi gặp Zobo:**
  - **`Tối ưu Bạc (EV)` *(mặc định — hợp cày mốc cá nhân)*:** Gặp Zobo, tool tự đọc % thắng và mở Ba lô cộng tổng bạc đang cầm. Thấy kèo đánh có lời (lãi kỳ vọng lớn hơn rủi ro mất 30% đồ) thì **Đánh**, thấy dễ lỗ thì **Rút Lui** mang toàn bộ cổ vật về và lấy lại 1 bước đuốc.
  - **`EV + Bảo vệ S` *(hợp đua top team)*:** Trong Ba lô có món **hạng `S`** là **Rút Lui** ngay giữ Xu Vàng cho đội; chưa có `S` thì vẫn tính lời/lỗ như trên để tránh đánh kèo lỗ nặng.
  - **`Bảo vệ Grade S`:** Chưa có đồ **`S`** thì cứ đánh, có **`S`** mới rút.
  - **`Luôn Đánh`:** Gặp Zobo là đánh luôn, không cần mở Ba lô kiểm tra.
- **Chọn Nâng đuốc:** Chọn đúng cấp Đuốc của bạn theo mốc Xu Bạc cá nhân (`Lv.1` `+0`, `Lv.2` `900k`, `Lv.3` `1.9M`, `Lv.4` `5M`, `Lv.5` `14M`). *(Lưu ý: icon cánh tay `Lv.1..3` góc dưới màn hình là số đồng đội online, không phải cấp Đuốc).*
- *(Tool tự ưu tiên Đánh nếu đang giữ Buff ngon, và tự đóng Ba lô hộ nếu bạn lỡ mở sẵn giữa đường để khỏi bị kẹt).*

### Auto Zobo Shooter
- **Farm Buff `1×`:** Tự lùi về phòng `1×`, tự nhắm và nhấn giữ vào cụm quái đông nhất (ngừng bắn khi sân trống, né 4 bệ người chơi và tự đóng popup nếu lỡ bật). Có thể chọn **Tự bật** hoặc **Tắt** `Cuồng Nộ` (nếu hết `Cuồng Nộ x0` sẽ tự nghỉ `45s` rồi mới thử lại). **Khuyên dùng `Chạy ngầm (ADB)`** để treo thoải mái không chiếm chuột.
- **Săn Shaman `200×`:** Tự ra vào Lobby `200×` liên tục; không có Shaman thoát ngay (`0 xu`). Thấy Shaman sẽ bật `Khóa Mục Tiêu` *(mặc định tắt `Cuồng Nộ` để tránh đốt xu quá nhanh)* → khóa bắn Shaman và thoát ngay khi Shaman chết/bị KS hoặc hết thời gian bắn tối đa (`8s / 12s / 14.5s`). **Khuyên dùng `Hiển thị (MSS)`** để thoát nhanh `~0.12s` tránh bắn thừa xu.
- **Test `200×` (`0 xu`):** Chỉ ra vào `200×` quét Shaman và ghi log, không bấm buff và không bắn — nên chạy thử 1–2 phút trước khi săn thật.

---

## 4. Chế Độ Đọc Màn Hình (MSS vs ADB) & Khuyên Dùng

| Chế độ | Tốc độ | Chiếm chuột? | Che / Thu nhỏ | Khuyên dùng cho |
| :--- | :---: | :---: | :--- | :--- |
| **Hiển thị (MSS)** | ~15ms/frame | **Có** *(ở Câu Cá & Zobo để phản xạ tức thì)* | Không che / không minimize | **Câu Cá**, **Zobo (Săn `200×`)** |
| **Chạy ngầm (ADB)** | ~0.3–0.4s/nhịp | **Không** | Che hoặc minimize vẫn chạy | **Rally**, **Phiêu Lưu**, **Zobo (`Farm 1×`)** |

### Hiển thị (Nhanh - MSS)
- **Cách dùng:** Để cửa sổ giả lập mở bình thường trên màn hình (có thể đặt gọn 1 góc hoặc chuyển sang màn hình phụ), miễn là **không bị thu nhỏ (minimize)** và **không để cửa sổ khác (kể cả app Auto hay popup thông báo) che lên vùng game**.
- **Điều chỉnh để không gặp lỗi nhận diện:**
  - **Tắt Night Light (Ánh sáng ban đêm), f.lux, bộ lọc ánh sáng xanh và HDR** của Windows — MSS chụp trực tiếp màn hình hiển thị nên ám vàng/lệch màu sẽ làm bot nhận sai thẻ Rally hoặc rãnh vàng Câu Cá.
  - **Không kéo giả lập tràn ra ngoài mép màn hình** (tránh bị cắt khung hình) và đóng thanh quảng cáo/sidebar nếu nó che vùng game.
  - **Không khóa màn hình (`Win + L`)** và không để Windows tự vào chế độ **Sleep** khi đang treo máy.

### Chạy ngầm (ADB - Che/Ẩn)
- **Cách dùng:** Chụp thẳng khung hình từ bên trong Android nên bạn có thể **mở cửa sổ khác đè lên hoặc thu nhỏ (minimize) giả lập xuống taskbar** mà bot vẫn chạy ngầm bình thường.
- **Điều chỉnh để không gặp lỗi khi chạy ngầm:**
  - **Tắt Eco Mode** trên BlueStacks *(hoặc tắt giới hạn FPS nền trên LDPlayer/MuMu)* để game không bị đóng băng hình khi thu nhỏ.
  - **Tắt chế độ Sleep của Windows** (tắt màn hình thì vẫn chạy được, nhưng máy vào Sleep sẽ ngắt kết nối ADB).
  - Nếu dùng nhiều cửa sổ giả lập cùng lúc, bấm nút **`ADB`** trên app để kiểm tra/chọn đúng cổng của từng giả lập.

### Lưu ý chung cho cả 2 chế độ
- **Khởi động lại giả lập sau khi bật ADB** (đặc biệt trên LDPlayer, Nox, MuMu, MEmu) rồi mới bấm **Quét Giả Lập**.
- **Độ phân giải & tài nguyên:** Nên để khổ dọc **900×1600** hoặc **720×1280** (Phone mode), cấp tối thiểu **2 Core / 4 GB RAM** (khuyên dùng **4 Core / 4–8 GB RAM**, 30–60 FPS) để tránh giật hình, click trượt.
- **Tải file từ GitHub bị Edge/Chrome chặn** (*"isn't commonly downloaded"*): Di chuột vào file ở mục **Downloads** → bấm **`...`** → **Keep (Giữ)** → **Show more** → **Keep anyway (Vẫn giữ)**.

---

## 5. Phím Tắt & Hỗ Trợ

- **`F8`:** Bật / Tắt Auto nhanh (toàn cục).
- **`[ ? ]`:** Mở hướng dẫn nhanh ngay trong app.
- **Discord hỗ trợ:** `9m0m`
- **Repo:** https://github.com/9m0m/coc-auto-app
