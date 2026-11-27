# YEP Music Controller - CHỈ NHẠC NỀN (giữ nhạc game, bỏ mục game)

App này CHỈ để điều khiển nhạc nền. Đã bỏ hoàn toàn MỤC GAME:
không còn bảng Quiz, Bingo, Quay thưởng, Game Center, điểm số.
Nhưng VẪN GIỮ NHẠC cho phần chơi game.

## Chạy
```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

## Đóng gói cho Windows
Trong PowerShell, kích hoạt môi trường ảo ở trên rồi chạy. Nếu máy chặn chạy
script theo Execution Policy, lệnh dưới chỉ áp dụng `Bypass` cho tiến trình
PowerShell này, không thay đổi policy lưu trên máy:
```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```
Quy trình cài dependencies, chạy kiểm thử chọn video ngắn, kiểm tra ffmpeg và
quyền ghi dữ liệu, đóng gói bằng PyInstaller, rồi kiểm tra runtime, giao diện,
âm thanh MCI với tên file Unicode, và phát một video mẫu trên file EXE.
File phát hành ở
`dist\YEP-Music-Controller.exe`. Dữ liệu được lưu trong thư mục `media` tại
working directory khi chạy app: `media\music` và `media\videos`. Vì vậy app cần
quyền ghi ở thư mục chạy; có thể chạy từ thư mục khác để dùng một bộ media riêng.

Build nên dùng cùng phiên bản Windows/Python cho từng đợt phát hành; kiểm thử
EXE trên máy Windows sạch trước khi gửi cho khách hàng.

## Cấu trúc mã nguồn
- `app.py`: entry point mỏng, khởi chạy UI hoặc chuyển lệnh smoke-test.
- `config.py`: xác định thư mục media theo working directory lúc chạy app.
- `ui/main_window.py`: dựng giao diện, nhận thao tác và cập nhật trạng thái hiển thị.
- `domain.py`: cấu hình session, kiểu dữ liệu và quy tắc playlist/thời lượng.
- `controllers/playback_controller.py`: xử lý lệnh phát/tạm dừng/dừng và thời điểm hết bài.
- `controllers/download_controller.py`: điều phối các nút tải và chuyển cập nhật về giao diện.
- `controllers/video_controller.py`: quản lý luồng frame và vòng đời phát video.
- `services/audio_service.py`: giao tiếp MCI với Windows.
- `services/music_library.py`: đọc thời lượng và ánh xạ file nhạc theo session.
- `services/music_download_service.py`: tìm và tải nhạc qua yt-dlp.
- `services/video_service.py`: khởi chạy ffmpeg và đọc frame video.
- `tests/`: unit tests và smoke tests chạy độc lập khỏi app core.

## 6 Session - CHỈ NHẠC NỀN
1. **KHAI MẠC - Leader phát biểu** (30%) - Piano nhẹ, không lời
2. **TRAO THƯỞNG** (55%) - Epic, Award, Victory
3. **GAME 1 - NHẠC NỀN CHƠI GAME** (60%) - Gameshow sôi động, Quiz - CHỈ NHẠC, không có bảng Quiz
4. **GAME 2 - NHẠC NỀN CHƠI GAME** (60%) - Party vui vẻ, Bingo / Đoán nhạc - CHỈ NHẠC, không có bảng Bingo
5. **QUAY THƯỞNG - NHẠC NỀN** (60%) - Hồi hộp -> vỡ òa - CHỈ NHẠC, không có vòng quay
6. **HÔ KHẨU HIỆU & NÂNG LY - KHAI TIỆC** (75%) - Countdown, EDM, Cheers

## Cách dùng phần game
Khi tới phần chơi game, bạn tự tổ chức game ở ngoài (MC / PowerPoint / Kahoot...).
Trong app này chỉ cần:
- Tới Game 1 -> bấm nút **3. GAME 1 - NHẠC** (phím `3`) -> nhạc game chạy nền
- Tới Game 2 -> bấm nút **4. GAME 2 - NHẠC** (phím `4`)
- Tới Quay thưởng -> bấm nút **5. QUAY THƯỞNG - NHẠC** (phím `5`) -> nhạc hồi hộp chạy nền
- Hết game -> bấm **6. KHAI TIỆC** (phím `6`)

## Đổi nhạc trong cùng 1 session
- Double-click vào bài trong Playlist bên trái
- Hoặc bấm nút ⏭ / ⏮ ở panel ĐIỀU KHIỂN
- Hoặc phím `←` / `→` trên laptop

## Chỉnh volume nấc 5%
- Nút `- 5%` / `+ 5%` trên app
- Phím `↑` / `+` = +5%, `↓` / `-` = -5%
- Phím `M` = Tắt tiếng, `Space` = Phát / Dừng, `S` = Dừng nhạc, `Esc` = Dừng VIDEO

## Tải nhạc tự động
- Bấm `Tải nhạc Session này` hoặc `Tải TẤT CẢ 6 Session`
- Mỗi session có 6 bài, mỗi bài 3-5 phút; tổng playlist mục tiêu là 18-30 phút.
- Nếu không tìm thấy kết quả trong khoảng chuẩn, app mở rộng tìm kiếm đến tối đa
  6 phút cho track đó, nhưng luôn giữ tổng playlist trong giới hạn 30 phút.
- App hiển thị tên file/thời lượng thực tế và ánh xạ tiền tố `01`-`06` vào đúng thứ tự bài trong thư mục session.
- Bài cũ không đạt thời lượng sẽ được tải lại; file cũ vẫn được giữ và app ưu tiên bản hợp lệ mới.
- Nhạc được lưu vào `media/music/khai_mac`, `media/music/trao_thuong`, `media/music/game1`, `media/music/game2`, `media/music/quay_thuong`, `media/music/khai_tiec`
- Lần sau mở app là phát offline.

## Video nền
- Bấm `Mở Video Nền` để chọn file MP4
- Bấm `DỪNG VIDEO (Esc)` để cắt video khi Leader nói.
