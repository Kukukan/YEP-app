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
Quy trình cài runtime/build dependencies vào môi trường build, chạy unit và
source smoke tests, đóng gói bằng PyInstaller, rồi kiểm tra archive để bảo đảm
tests/dev tools, backend truststore không dành cho Windows và tài liệu FFmpeg
không bị đóng gói. Artifact phát hành duy nhất là
`dist\YEP-Music-Controller.exe`. Định dạng production ưu tiên MP3/WAV và video
MP4 H.264/AAC.
Dữ liệu mặc định nằm trong `media` cạnh file EXE (khi chạy source thì cạnh
`app.py`), không phụ thuộc shortcut mở app từ working directory nào. Nếu chưa
có media cạnh app nhưng phát hiện thư viện cũ trong working directory, app tiếp
tục dùng thư viện cũ đó. App tự tạo đầy đủ cây thư mục khi khởi chạy, gồm
`media\music\<session>` cho sáu session và `media\videos`. Người dùng có thể
chép nhạc MP3/WAV vào thư mục session tương ứng và video vào `media\videos`
trước hoặc sau khi mở app; nhạc đặt thủ công được nhận theo thư mục session,
còn video được quét cả thư mục con. App cần quyền ghi ở thư mục chứa EXE.

Build nên dùng cùng phiên bản Windows/Python cho từng đợt phát hành; kiểm thử
EXE trên máy Windows sạch trước khi gửi cho khách hàng.

## Cấu trúc mã nguồn
- `app.py`: composition root, nối các service với UI và khởi chạy app.
- `config.py`: xác định thư mục media cạnh app và tương thích với thư viện cũ.
- `ui/main_window.py`: dựng giao diện, nhận thao tác và cập nhật trạng thái hiển thị.
- `ui/components/`: các panel giao diện độc lập cho session, media, điều khiển,
  tải nhạc và footer.
- `ui/download_view.py`: hiển thị tiến độ, kết quả và lỗi của quy trình tải nhạc.
- `ui/keyboard_shortcuts.py`: gắn hotkey ứng dụng vào các thao tác UI.
- `ui/music_playlist_view.py`: trình bày playlist theo session và ánh xạ hàng hiển
  thị về đúng vị trí track trong thư viện.
- `ui/video_state_view.py`: trình bày trạng thái phát và nút lặp video.
- `domain.py`: cấu hình session, kiểu dữ liệu và quy tắc playlist/thời lượng.
- `controllers/download_controller.py`: điều phối quy trình tải nhạc và cập nhật
  tiến độ qua view.
- `controllers/media_playback_controller.py`: điều phối video, tạm dừng/khôi
  phục nhạc và định tuyến âm lượng.
- `controllers/music_library_scan_controller.py`: quét thư viện nhạc nền và
  bỏ qua kết quả quét đã cũ.
- `controllers/playback_controller.py`: xử lý lệnh phát/tạm dừng/dừng và thời điểm hết bài.
- `services/audio_service.py`: phát nhạc streaming bằng libVLC, không giải mã
  toàn bộ MP3 vào RAM.
- `services/music_download_service.py`: tìm nguồn, chọn và tải nhạc vào session.
- `services/media_volume_service.py`: giữ volume Nhạc/Video độc lập, chuẩn hóa
  mức volume và định tuyến thay đổi tới đúng audio/video output.
- `services/music_library.py`: đọc thời lượng và ánh xạ file nhạc theo session.
- `services/video_library.py`: quét, import và sao chép video vào thư viện.
- `services/vlc_runtime.py`: phát hiện và khởi tạo một runtime VLC dùng chung.
- `services/video_renderer.py`: phát video lên màn hình phụ đồng thời giữ
  preview trong app; nếu không có màn hình phụ thì phát trong app, không chuyển
  frame RGB qua Python.
- `services/display_service.py`: phát hiện màn hình phụ trên Windows.
- `tests/`: unit tests và smoke tests chạy độc lập khỏi app core.

Runtime VLC 3.0.21 Windows x64 được lưu tại `vendor/vlc/vlc-3.0.21`. Build chỉ
đóng gói `libvlc.dll`, `libvlccore.dll`, `COPYING.txt` và allowlist plugin đã
được kiểm chứng bằng probe MP3 cùng MP4 H.264/AAC; máy đích không cần cài VLC
riêng. `python-vlc` được pin ở phiên bản 3.0.21203. Production đóng gói đúng một
binary FFmpeg từ `imageio-ffmpeg`, không đưa video RGB qua Python. Self-test
xác minh FFmpeg bằng một conversion WAV sang MP3 trong thư mục tạm và dùng video
local có sẵn. Việc phân phối
VLC phải tuân thủ giấy phép trong `COPYING.txt` và các nghĩa vụ cung cấp source
tương ứng của VideoLAN/các thư viện đi kèm.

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
- Để dùng file nhạc khác có sẵn trên máy: chọn bài trong Playlist rồi bấm
  **📂 Thay bằng file nhạc có sẵn** và chọn file MP3/WAV. App sao chép file vào
  đúng thư mục session, thay file đang liên kết ở slot đó và giữ file cũ làm dự
  phòng. App kiểm tra thời lượng và giới hạn tổng session 30 phút; vì bạn chủ
  động chọn file nên bộ lọc tên bài/genre tự động không áp dụng cho file này.
- Nhạc MP3/WAV tự chép vào `media\music\<session>` cũng hiện trong Playlist theo
  đúng session và có thể phát bằng các nút điều khiển. Với file đặt thủ công,
  thư mục quyết định session; app vẫn kiểm tra thời lượng và từ khóa nội dung bị
  loại. File tải tự động có tiền tố `NN_auto_` và bắt buộc khớp từ khóa session.

## Phím tắt
- `←` / `→`: chọn bài trước / bài kế tiếp trong session; không tự phát.
- `↑` / `↓`: tăng / giảm âm lượng 5%. `+` / `-` và phím cộng/trừ số cũng
  thực hiện đúng chức năng âm lượng này.
- `Space`: phát / tạm dừng nhạc; `S`: dừng nhạc; `M`: bật / tắt tiếng.
- `Esc`: dừng video; `1`-`6`: chuyển session tương ứng.
- Tạm dừng / tiếp tục video bằng nút điều khiển video trong app. `Space` chỉ
  điều khiển nhạc, không đổi chức năng theo cửa sổ đang được focus.

## Tải nhạc tự động
- Bấm `Tải nhạc Session này` hoặc `Tải TẤT CẢ 6 Session`
- Mỗi session có 6 bài, mỗi bài 3-5 phút; tổng playlist mục tiêu là 18-30 phút.
- App tìm toàn bộ kết quả tải được trong khoảng chuẩn 3-5 phút trước. Chỉ khi
  không có kết quả nào tải được, app mới mở rộng từng bước 30 giây (5:01-5:30,
  rồi 5:31-6:00), tối đa 6 phút và vẫn giữ tổng playlist trong giới hạn 30 phút.
- Truy vấn được tinh chỉnh theo từng session (chào mừng, vinh danh, trò chơi,
  quay thưởng, khai tiệc). Chỉ tải khi tiêu đề kết quả khớp từ khóa riêng của
  session; không có lượt fallback nhận tiêu đề chung chung. Podcast, talk show,
  phỏng vấn, spoken word, audiobook, âm thanh hiệu ứng, karaoke, nội dung thiếu
  nhi, nhạc ngủ/thiền và nội dung phản cảm bị loại. Nhạc có lời vẫn được phép
  nếu tiêu đề khớp session; từ “lyrics” không còn là lý do loại bài.
- Tìm kiếm còn mở rộng tới Wikimedia Commons và Internet Archive, sau đó mới
  chọn ứng viên theo thời lượng, mức liên quan và từ khóa loại trừ. Chỉ nhận
  file có giấy phép Public Domain, CC0 hoặc CC BY; không nhận giấy phép
  NonCommercial, ShareAlike, NoDerivatives hoặc không xác định. File CC BY có
  file `.attribution.txt` đi kèm để giữ thông tin tác giả và giấy phép. Kết quả
  YouTube hiện vẫn dựa vào tiêu đề tìm kiếm; trạng thái giấy phép của YouTube
  chưa được xác minh tự động.
- Bộ lọc tải tự động dựa trên tiêu đề file/kết quả tìm kiếm; app không phân tích
  âm thanh bằng mô hình nhận diện thể loại, nên hãy nghe thử trước khi sử dụng
  sự kiện. Có thể chọn file riêng cho từng bài bằng nút thay file.
- File cũ không phù hợp sẽ được ẩn khỏi playlist và không bị xóa; bấm tải lại
  để tìm bài thay thế phù hợp.
- App hiển thị tên file/thời lượng thực tế và ánh xạ tiền tố `01`-`06` vào đúng thứ tự bài trong thư mục session.
- Tên bài dài được rút gọn trong nhãn ĐIỀU KHIỂN để giữ bố cục ổn định; tên đầy đủ vẫn có trong Playlist.
- Playlist trên giao diện chỉ hiện file hợp lệ đã có; bài chưa tải hoặc không đạt thời lượng sẽ không xuất hiện.
- Bài cũ không đạt thời lượng sẽ được tải lại; file cũ vẫn được giữ và app ưu tiên bản hợp lệ mới.
- File thay thủ công được ưu tiên cho đúng slot và được giữ nguyên qua các lần tải session.
- Nhạc được lưu vào `media/music/khai_mac`, `media/music/trao_thuong`, `media/music/game1`, `media/music/game2`, `media/music/quay_thuong`, `media/music/khai_tiec`
- Lần sau mở app là phát offline.

## Video nền
- Bấm `Import Video` để chọn nhiều file cùng lúc; app chép chúng vào
  `media/videos` và đưa vào danh sách, không tự phát. App cũng tự quét video đã
  có sẵn trong thư mục này và các thư mục con, với định dạng
  `MP4/MOV/MKV/AVI/M4V/WEBM/WMV/MPEG/MPG`.
- Chọn video trong danh sách rồi bấm `▶ Phát Video`. Khi Windows dùng chế độ
  Extend và có màn hình phụ, video tự phát toàn màn hình trên màn hình phụ,
  đồng thời preview vẫn hiển thị trong app. Nếu không có màn hình phụ, video
  chỉ hiển thị trong preview của app. Dừng video sẽ đóng đầu ra màn hình phụ.
- Khung trạng thái trong bảng điều khiển đổi theo media đang chọn; nút phát
  nhạc luôn ghi rõ `PHÁT NHẠC`, còn điều khiển video nằm dưới khung preview.
- Tiếng video phát qua đầu ra âm thanh mặc định Windows. Hãy đặt loa kéo làm
  thiết bị phát mặc định trong Windows trước khi chạy video; thanh âm lượng
  trong app điều chỉnh tiếng video.
- Nhạc nền đang phát sẽ tạm dừng khi video bắt đầu và tự tiếp tục khi video
  dừng hoặc kết thúc. Trong lúc một clip đang chiếu, chọn clip khác chỉ chuẩn
  bị clip đó; clip hiện tại không bị ngắt. Bấm nút phát để chuyển sang clip đã
  chọn. Video hết sẽ chờ thao tác; dùng `⏭ Kế tiếp` để chọn clip sau,
  `⏮ Trước` để quay lại, `⏸ Tạm dừng Video` để tạm dừng/tiếp tục.
- Bấm `DỪNG VIDEO (Esc)` để dừng video và trở về màn hình app.
- Nhạc YEP và âm thanh từ ứng dụng khác có thể phát đồng thời qua Windows
  shared audio output. Để MC nói trên nhạc, nối laptop vào LINE/AUX của mixer
  hoặc loa PA, cắm mic vào ngõ MIC riêng và bật chức năng Talkover/Auto Ducking
  trên mixer/loa nếu có. YEP không nhận tín hiệu mic nên không tự duck theo
  giọng nói; việc này thuộc mixer/loa. Nếu cần ducking bằng phần mềm, OBS có
  thể dùng Compressor với microphone làm Sidechain/Ducking Source
  ([OBS Compressor](https://obsproject.com/kb/compressor-filter)).
- Cửa sổ preview nổi dùng một VLC player không tiếng riêng để giữ nguyên video
  và âm thanh đang phát trong app; khi đóng cửa sổ nổi, app tiếp tục phát như
  cũ.
