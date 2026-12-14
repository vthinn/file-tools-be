# Xưởng Tệp Backend

API Next.js, Redis, worker Office/video/PDF và hạ tầng Docker. Repo frontend được build thành image riêng.

## Test tay với frontend chạy riêng

1. Mở Docker Desktop. Cần Node.js và Yarn để gọi lệnh trong repo. Nếu máy có Corepack mà chưa có lệnh `yarn`, chạy `corepack enable yarn` một lần.
2. Từ thư mục backend:

```sh
cp -n .env.example .env
yarn dev
```

`yarn dev` tự tạo `.env` từ mẫu nếu thiếu, rồi chạy API, PostgreSQL, migration, Redis và worker bằng Docker Compose. Lần đầu Compose build các image chưa có. Sau khi sửa mã backend, chạy `yarn dev --build` để build lại. Khi chỉ đổi cấu hình, chạy lại `yarn dev`. Cổng API mặc định là **3179**, chỉ mở trên loopback. Khi hiện `Healthy`, có thể kiểm tra tại [API health](http://127.0.0.1:3179/api/health). Mở giao diện ở **http://localhost:3000**, theo README của repo frontend.

Sau khi API sẵn sàng, terminal tự hiện log API. Nhấn `Ctrl+C` để thoát xem log. Các container vẫn chạy nền và bạn có thể chạy lại `yarn dev` để xem tiếp.

| Biến trong `.env` | Vai trò |
|---|---|
| `FILE_TOOLS_API_PORT` | Cổng API trên máy. Nếu đổi, sửa `BACKEND_API_ORIGIN` trong `.env.local` của frontend và khởi động lại FE. |
| `POSTGRES_DB`, `POSTGRES_ADMIN_USER`, `POSTGRES_ADMIN_PASSWORD` | Tên database và tài khoản quản trị dành cho khởi tạo/migration. |
| `POSTGRES_APP_USER`, `POSTGRES_APP_PASSWORD` | Tài khoản giới hạn quyền dùng bởi API. PostgreSQL và Redis dùng địa chỉ nội bộ Docker. |
| `PDF_STRONG_COMPRESSION`, `PDF_WORKER_TARGET` | Mẫu bật nén mạnh bằng worker `pdf-worker-strong`. |
| `SCAN_XLSX_ENABLED`, `EDITABLE_PPTX_ENABLED` | Mẫu bật OCR bảng scan và PPTX chỉnh sửa. Lệnh dev tự chạy worker tương ứng. |
| `BETA_INVITES_REQUIRED` | Mặc định `0` để vào thẳng công cụ. Đặt `1` ở cả hai repo khi thử mã mời. |
| `JOB_TTL_SECONDS`, `JOB_SWEEP_SECONDS` | Mặc định 3.600 giây và 60 giây. Có thể đặt 15 và 1 để thử hết hạn với tệp nhỏ. |

Các mật khẩu trong mẫu dành cho local. PostgreSQL chỉ áp dụng tài khoản admin và tên database khi khởi tạo volume mới. Cấu hình VPS dùng riêng `.env.vps`. Để dừng stack local và giữ dữ liệu:

```sh
docker compose --env-file .env -p file-tools-manual \
  -f compose.yaml -f compose.dev.yaml \
  --profile scan-xlsx --profile editable-pptx down
```

Kiểm tra hợp đồng hai checkout:

```sh
node contracts/v1/sync-frontend.mjs ../file-tools-frontend --check
```

Xem [OpenAPI v1](contracts/v1/openapi.yaml) và [kế hoạch](docs/frontend-backend-separation-plan.md).

## OCR tiếng Việt

OCR chạy trên worker riêng. Tesseract nhận dạng JPG/PNG hoặc PDF scan với `vie` và `vie+eng`. Ảnh xuất TXT, PDF xuất TXT và PDF tìm kiếm. Giới hạn 20 MB, 16 MP với ảnh và 15 trang với PDF. OCRmyPDF giữ nguyên lớp chữ ở trang đã có chữ. Một trang có cả lớp chữ và vùng ảnh chứa chữ được bỏ qua để bảo toàn lớp chữ gốc. OCR dùng quota chung, kiểm tra quyền tải và áp dụng TTL của job.

Chạy bộ mẫu tổng hợp trên stack local:

```sh
python tests/ocr_vi.py http://127.0.0.1:3185 /tmp/ocr-vi ../file-tools-frontend/public/fonts/DejaVuSans.ttf
python tests/ocr_benchmark.py xuong-tep-ocr-qa-ocr-worker-1 /tmp/ocr-vi /path/to/best/vie.traineddata
```

Dùng Python có PyMuPDF và Pillow. Benchmark với model best chính thức của Tesseract. Cả hai model đọc đúng chữ và dấu trên hai ảnh tổng hợp (một ảnh rõ, một ảnh JPG mờ và nghiêng 2,7°). Trung vị ba lượt fast khoảng 0,17–0,18 s, best khoảng 0,24–0,26 s trong môi trường thử. Dùng fast mặc định. Kết quả mẫu không đại diện cho mọi bản scan thực tế.

## PDF sang PowerPoint giữ bố cục

Worker `pptx-worker` dùng PDFium (`pypdfium2`) và `python-pptx` theo benchmark Sprint 1. Mỗi trang được render lên một ảnh PNG và căn giữa trên slide. Hỗ trợ 16:9, 4:3 và 3:4. Giữ tỷ lệ và thứ tự trang. Độ phân giải tối đa 160 DPI hoặc 2.200 pixel cạnh dài. Giới hạn 30 MB đầu vào, 30 trang và 40 MB tổng ảnh. Chữ, ảnh và bảng trở thành một hình trên slide.

```sh
python tests/pdf_to_pptx.py http://127.0.0.1:3185 /tmp/pdf-pptx ../file-tools-frontend/public/fonts/DejaVuSans.ttf
```

Bài kiểm thử dùng PyMuPDF, Pillow và python-pptx. Stack test cần cả worker PPTX và LibreOffice Impress để mở và xuất ngược sang PDF.

## PDF sang Word chỉnh sửa được

Worker `docx-worker` sử dụng pdfplumber và python-docx cho tài liệu một cột, bảng có đường kẻ và ảnh trên trang có lớp chữ. PDFium render vùng ảnh. Trang scan dùng Tesseract `vie+eng` để xuất chữ thành đoạn Word. Giới hạn 30 MB, 15 trang. Tài liệu nhiều cột, bảng không viền, bảng scan và vùng ảnh xen lẫn lớp chữ có thể mất cấu trúc hoặc thiếu nội dung.

```sh
python tests/pdf_to_docx.py http://127.0.0.1:3185 /tmp/qa-docx ../file-tools-frontend/public/fonts/DejaVuSans.ttf
```

Bài kiểm thử cần PyMuPDF, Pillow, python-docx và stack local có cả worker DOCX và LibreOffice.

## PDF sang Excel cho bảng có lớp chữ

Worker `xlsx-worker` dùng pdfplumber và openpyxl. Chọn một trang hoặc khoảng trang và tải mỗi bảng có đường kẻ thành một sheet. Sheet `Nguồn` ghi trang gốc và thứ tự bảng. Các ô trích xuất là văn bản, kể cả mã có số 0 ở đầu và chuỗi giống công thức. Giới hạn 30 MB và 30 trang/lượt. Tệp scan, bảng không viền và lưới phức tạp nằm ngoài phạm vi tự động.

```sh
python tests/pdf_to_xlsx.py http://127.0.0.1:3185 /tmp/xlsx-test ../file-tools-frontend/public/fonts/DejaVuSans.ttf
```

## PDF scan sang Excel (thử nghiệm)

Worker riêng `scan-xlsx-worker` phát hiện lưới bằng OpenCV và OCR theo từng ô bằng Tesseract `vie`. Kết quả giữ ô dưới dạng chuỗi để bảo toàn định dạng OCR nhận được. File có sheet `Nguồn` để đối chiếu số trang và sheet `Cần rà soát` ghi các ô có độ tin cậy thấp. Chỉ hỗ trợ lưới kín, chữ một dòng mỗi ô, tối đa 6 trang và 120 ô mỗi lượt. Dùng OCR sang TXT cho bảng không viền hoặc lưới không nhận ra.

Cờ mặc định tắt. Chạy thử trên stack local:

```sh
SCAN_XLSX_ENABLED=1 FILE_TOOLS_PORT=3185 FRONTEND_IMAGE=file-tools-frontend:sprint6-scan-xlsx \
  docker compose --profile scan-xlsx -p xuong-tep-ocr-qa up -d --build --wait
python tests/pdf_scan_to_xlsx.py http://127.0.0.1:3185 /tmp/scan-xlsx-test ../file-tools-frontend/public/fonts/DejaVuSans.ttf
```

### PPTX có đối tượng chỉnh sửa được (thử nghiệm)

LibreOffice Impress PDF Import được dùng làm đối chứng. Với mẫu nghiệm thu, Impress giữ slide nhưng không tạo bảng PowerPoint native. Chế độ thử nghiệm dùng pdfplumber, PDFium và python-pptx để tạo hộp chữ, ảnh và bảng có lưới đều. Chỉ hỗ trợ PDF có lớp chữ, tối đa 15 trang. Font được ánh xạ sang DejaVu Sans. Bản scan, trang xoay/cắt đặc biệt, bảng gộp ô và đồ họa phức tạp nên dùng chế độ ảnh.

```sh
EDITABLE_PPTX_ENABLED=1 FILE_TOOLS_PORT=3185 FRONTEND_IMAGE=file-tools-frontend:pdf18 \
  docker compose --profile editable-pptx -p xuong-tep-ocr-qa up -d --build --wait
python tests/pdf_to_editable_pptx.py http://127.0.0.1:3185 /tmp/pdf18-test ../file-tools-frontend/public/fonts/DejaVuSans.ttf
```

## Tải video từ liên kết trên local

Xem [cách bật MP4 trực tiếp và kết quả Sprint 1](docs/video-link-sprint-1-local.md), [cấu hình nguồn Facebook](docs/video-link-sprint-2-local.md) và [cấu hình nguồn TikTok](docs/video-link-sprint-3-local.md).

### Tự tìm MP4 từ trang Facebook hoặc TikTok trên local

Đặt `VIDEO_LINK_AUTO_EXTRACT=1` cùng các cờ cho nguồn cần thử trong `.env` (`VIDEO_LINK_FACEBOOK_REELS=1`, `VIDEO_LINK_TIKTOK=1`), rồi chạy `yarn dev --build`. Worker ưu tiên URL MP4 trong danh mục đã cấu hình. Link chia sẻ Facebook cần alias trong danh mục để xác định và kiểm tra cờ của video hoặc Reel đích. Với URL video hoặc Reel trực tiếp ngoài danh mục, yt-dlp chạy trong container riêng và đi qua proxy Unix socket giới hạn hostname và địa chỉ IP công khai. Facebook hỗ trợ MP4 có sẵn hình và tiếng hoặc hai luồng MP4/M4A qua HTTPS. Nếu CDN TikTok trả 403 khi tải định dạng đã chọn, worker thử một định dạng HTTPS khác mà TikTok công bố. Worker kiểm tra cả hình lẫn tiếng và chuẩn hóa sang H.264/AAC trước khi trả kết quả.

Chạy kiểm thử qua API local với hai mẫu dưới đây. Script xác nhận chữ ký MP4, kiểm tra codec và giải mã toàn bộ hình và tiếng bằng FFmpeg trong container.

```sh
python3 tests/social_download_local.py \
  'https://www.facebook.com/reel/2405044800267387' \
  'https://www.tiktok.com/@scout2015/video/6718335390845095173'
```

### Instagram Reels và Video

Trong `.env`, đặt `VIDEO_LINK_INSTAGRAM=1` và `VIDEO_LINK_AUTO_EXTRACT=1`. Chạy lại `yarn dev --build` để cập nhật API và worker, rồi mở trang Tải video từ liên kết. Có thể dán URL HTTPS của một Reel, một bài đăng video hoặc một video IGTV trên Instagram. Worker dùng yt-dlp để kiểm tra các định dạng HTTPS được Instagram công bố trước khi chọn tệp hoặc cặp luồng. Nếu lỗi 5xx hoặc timeout xảy ra sau khi đã chọn định dạng, worker thử lại một lần với MP4 có sẵn hình tiếng được ưu tiên. Kết quả là MP4 H.264/AAC khi tải được cả hai track.

Kiểm tra một Reel và một bài đăng có âm thanh mà bạn được phép tải bằng lệnh `python3 tests/social_download_local.py '<link-reel>' '<link-video>'`. Nếu Instagram yêu cầu đăng nhập hoặc CDN từ chối tải, giao diện sẽ báo lỗi nguồn.

Lệnh dưới đây dùng hai mẫu đã tải thành công qua API local.

```sh
python3 tests/social_download_local.py \
  'https://www.instagram.com/reel/DfF3eqGSKKc/' \
  'https://www.instagram.com/p/De7XCa_TJ4h/'
```

### Bài đăng video công khai trên X (Twitter)

Đặt `VIDEO_LINK_TWITTER=1` và `VIDEO_LINK_AUTO_EXTRACT=1` trong `.env` của backend rồi chạy `yarn dev --build`. Dán link bài đăng HTTPS từ `x.com` hoặc `twitter.com` vào công cụ Tải video từ liên kết. Worker hiện hỗ trợ một video được X phục vụ dưới dạng MP4 HTTPS có hình và tiếng. Link hồ sơ, Spaces, livestream, playlist và video nhúng từ nền tảng khác nằm ngoài phạm vi này.

Lệnh kiểm thử qua API local tải hai mẫu công khai và giải mã đầy đủ đầu ra.

```sh
python3 tests/social_download_local.py \
  'https://x.com/historyinmemes/status/1790637656616943991' \
  'https://twitter.com/oshtru/status/1577855540407197696'
```

### Video công khai trên Vimeo

Đặt `VIDEO_LINK_VIMEO=1` và `VIDEO_LINK_AUTO_EXTRACT=1` trong `.env` backend rồi chạy `yarn dev --build`. Công cụ Tải video từ liên kết nhận URL của một video trên `vimeo.com` hoặc `player.vimeo.com`. Worker dùng trình phát công khai của Vimeo, tải MP4 qua HTTPS hoặc ghép hai luồng HLS qua yt-dlp và FFmpeg. Video yêu cầu mật khẩu, link unlisted có mã truy cập, nội dung DRM, livestream và album nằm ngoài phạm vi.

Chạy lệnh dưới đây để thử mẫu Vimeo qua API local và kiểm tra toàn bộ hình và tiếng của kết quả.

```sh
python3 tests/social_download_local.py 'https://vimeo.com/22439234'
```

### Video công khai trên Dailymotion

Đặt `VIDEO_LINK_DAILYMOTION=1` và `VIDEO_LINK_AUTO_EXTRACT=1` trong `.env` backend rồi chạy `yarn dev --build`. Công cụ Tải video từ liên kết nhận URL của một video hoặc link rút gọn `dai.ly`. Worker tải MP4 hoặc HLS qua các máy chủ Dailymotion đã duyệt và xuất MP4 H.264/AAC. Playlist, livestream và nội dung cần đăng nhập nằm ngoài phạm vi.

```sh
python3 tests/social_download_local.py 'https://dai.ly/x94cnnk'
```
