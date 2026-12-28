# G7 · Ngân sách tài nguyên PDF/OCR

Ngày 27/12/2026, nhánh `feat/pdf-analysis-g1`. `PDF_RESOURCE_LIMITS_ENABLED=0` mặc định. Chỉ job mới khi bật cờ lưu snapshot `resourcePolicy.version=resource-v1`; trường này độc lập với `processingVersion` G2–G6. Job cũ không có snapshot không đọc cờ hoặc cấu hình hạn mức hiện tại của worker và vẫn đi đường chuyển đổi cũ.

## Phạm vi và giới hạn

Không tăng trần sản phẩm trong G7 local: OCR 20 MB/15 trang/240 giây; Word 30 MB/15 trang/180 giây; Excel native 30 MB/30 trang/60 bảng/40.000 ô/90 giây; Excel scan 30 MB/6 trang/120 ô/160 giây; PPTX editable 30 MB/15 trang/90 giây và ảnh 30 MB/30 trang/90 giây. Ảnh OCR vẫn tối đa 16 MP/một frame. Các mục tiêu 50 MB/50–100 trang/1.000 ô trong kế hoạch vẫn là mục tiêu thử tải, không công bố là khả năng đã đạt. Giữ concurrency một job mỗi worker, quota hai job hoạt động và 12 lượt/giờ mỗi phiên, TTL mặc định 3.600 giây.

API opt-in ghi upload trực tiếp vào tệp stage độc quyền, giữ tối đa tám byte signature cùng chunk đang ghi và các buffer của HTTP/runtime; không ghép toàn bộ tài liệu thành một Buffer. Content-Length và tổng byte thực nhận đều áp cùng trần; không có Content-Length vẫn bị chặn. Abort, reader/I/O lỗi hoặc vượt trần hủy reader, đóng/xóa stage và trả slot active theo cơ chế quota hiện có, không hoàn lượt hourly. `readUpload` của các công cụ media không thay đổi. Chưa bật cờ thì PDF/OCR dùng nhánh nhận Buffer cũ; upload stage và output chưa hoàn thành không được công bố là kết quả.

`PDF_RESOURCE_MAX_BYTES`, `PDF_RESOURCE_MAX_PAGES`, `PDF_RESOURCE_MAX_CELLS`, `PDF_RESOURCE_TIMEOUT_MS` chỉ hạ hạn mức từng loại, không vượt trần cũ. Cấu hình không phải số nguyên dương dùng trần an toàn hiện có; snapshot sai phiên bản/kind/trường/biên bị từ chối. Capability tùy chọn `pdfResources` công bố bytes/pages/cells/timeout đã hạ; FE cũ bỏ qua trường này, FE mới dùng giá trị cũ nếu BE không có capability hoặc dữ liệu không hợp lệ. API v1 và contract kết quả G2–G6 giữ nguyên.

Các ngân sách riêng của snapshot mặc định gồm 120 triệu pixel dự toán/kiểm tra, RSS nhóm tiến trình 512 MiB, tệp tạm 256 triệu byte, checkpoint nhóm hai lượt trang. Biến hạ riêng là `PDF_RESOURCE_MAX_RENDER_PIXELS`, `PDF_RESOURCE_MEMORY_MB`, `PDF_RESOURCE_MAX_DISK_BYTES`, `PDF_RESOURCE_GROUP_PAGES`. Hạn bytes/pages không bảo đảm nhận mọi tài liệu nằm dưới trần: tệp ít trang nhưng ảnh nhúng rất lớn hoặc nhiều lần render có thể bị dừng sớm và yêu cầu chia nhỏ.

## Cơ chế bảo toàn

- Preflight dùng metadata PDFium, phạm vi trang thực chọn, kích thước frame và ảnh nhúng `get_px_size` trước decode. Giới hạn số đối tượng 10.000 và độ sâu form tám, ước tính hai buffer RGBA cùng 32 MiB headroom. OCR tính cả UserUnit vật lý; JPG/PNG vẫn giữ 16 MP riêng. Đây là dự toán bảo thủ, không phải bảo đảm tuyệt đối về bộ nhớ decoder hoặc mọi PDF độc hại.
- Mỗi job có một deadline tuyệt đối trước preflight; converter chỉ nhận thời gian còn lại, luôn thấp hơn TTL và timeout cũ. OCR cũ dùng Python hệ thống như trước; chỉ probe dùng môi trường PDFium riêng. Chế độ PPTX ảnh chỉ thêm helper stdlib, không nạp analyzer/OCR.
- Trước mỗi pha mới, worker hạ trần RAM snapshot xuống phần còn lại của cgroup `memory.max`/`memory.current` (v2 hoặc v1), chừa 32 MiB; không sửa snapshot đã lưu hoặc tăng vượt nó. Thiếu cgroup/unlimited/non-Linux dùng trần RSS đã lưu; cgroup hữu hạn thiếu headroom bị từ chối, lỗi đọc không bị bỏ qua. Mức dùng cgroup từ 90% trần cũng kích hoạt dừng.
- Guard ngoài theo dõi RSS của converter và hậu duệ cùng disk stage mỗi 100 ms, tiếp tục qua save cuối. Hết thời gian, quá RAM/disk, mất khả năng theo dõi, hủy OCR hoặc worker nhận stop sẽ kill process group và xóa attempt. Kể cả parent thoát sạch vẫn reap hậu duệ; disk còn được kiểm lại trước báo thành công. Symlink tạm OCRmyPDF chỉ tính inode, không đi theo ra ngoài thư mục.
- Checkpoint Python theo trang/ô/lần raster và trước–sau lưu Office, kiểm `ru_maxrss` để bắt peak ngắn trong Python. Các render nội bộ, probe analyzer, G3 raster/so ảnh và OCR retry có bộ đếm; OCRmyPDF ngoài dùng dự toán 300 dpi cùng timeout/RSS/disk và trần engine hiện có. Không tuyên bố đếm chính xác mọi allocation bên trong OCRmyPDF/PDFium.
- GC chạy theo số lượt checkpoint trang, kể cả pha xử lý lặp lại số trang đã validation; tập trang riêng vẫn kiểm số trang được chọn. G5c giữ trạng thái nối và provenance qua checkpoint một/hai trang. Đây là checkpoint/giải phóng dữ liệu trung gian của các vòng trang hiện có, không phải workbook/Office streaming hoàn toàn; bước serialize cuối vẫn được guard. RSS poll đặt timer 100 ms, thời gian thực tế phụ thuộc tải/event loop; cgroup hard limit của Docker vẫn là lớp bảo vệ cuối.

## Kiểm chứng mã local

Test trước triển khai fail vì thiếu module policy/streaming. Sau triển khai:

- `node --import tsx --test tests/pdf-resources.test.ts tests/pdf-stream-upload.test.ts`: 5 test đạt; cgroup hạ ngân sách nhưng không sửa snapshot, opt-in/lower-only/snapshot, malformed policy/config, đúng byte, overflow, pre-abort/mid-abort và reader failure cleanup.
- `pdf_resource_budget_test.py`: 7 test đạt; đúng/trên trần bytes/pages/pixels/cells, phạm vi chọn trang, UserUnit, ảnh PDF 20 MP so với OCR image 16 MP, deadline/no-policy no-op, GC khi lặp số trang và G5c sáu trang nối đúng qua nhóm một/hai trang. Không có file đầu ra khi vượt ô.
- Hồi quy cuối root: **114/115 test Python đạt**, gồm 7 G7, 26 analyzer, 30 XLSX, 4 DOCX, 17 PPTX và 30/31 OCR. Một ca OCR nền không ổn định được ghi riêng bên dưới; không tính skip, đổi đáp án, nới ngưỡng hoặc dùng rerun thành công để che lần thất bại. Log từng suite: `/tmp/mediakit-g7/python-regression.json`.
- Bộ Node policy/stream cùng OCR/XLSX/PPTX processing: 16 test đạt. `npm run typecheck`, Python compile và `git diff --check` đạt.

## Tải đồng thời và RAM

Stack QA riêng dùng Docker Desktop 10 CPU, 8.319.430.656 byte RAM. API/sáu worker PDF/Office đặt giới hạn 2 CPU và 768 MiB mỗi container; media 2 CPU/1.024 MiB, Redis 128 MiB. Đây là trần chia sẻ trên máy local, không phải lõi CPU dành riêng hoặc cấu hình VPS đã nghiệm thu.

**16/16 job gửi đồng thời thành công**, hai job mỗi hàng đợi của sáu luồng PDF, FFmpeg và LibreOffice; cao nhất tám job active. Sáu PDF lớn đạt đúng trần hiện tại (OCR 20 MB, năm loại khác 30 MB), tổng 170.000.000 byte; cộng toàn bộ input của 16 job là 190.793.397 byte. Một nửa request dùng chunked, không có Content-Length. Có thời gian chờ thực vì mỗi queue giữ concurrency 1. XLSX native/scan giữ đủ sáu trang, nối năm phần, bỏ năm tiêu đề và đổi đúng 18 ô, có hàng cuối và chuỗi nguồn. Video đủ 12 giây, Office xuất đủ 12 trang. Marker chất lượng G2–G6 và snapshot tài nguyên độc lập; video/Office không bị gắn policy PDF.

| Số đo | Kết quả local |
|---|---|
| Tổng thời gian p50 / p95 | 3.353 / 29.612 ms |
| Chờ queue p50 / p95 | 4 / 14.889 ms |
| Chạy worker p50 / p95 | 1.583 / 16.356 ms |
| Max tổng memory.current ở cùng mẫu | 2.276.769.792 byte, khoảng 2,12 GiB |
| Tổng các đỉnh lấy mẫu riêng lẻ | 2.900.074.496 byte, là phép đo khác với đỉnh đồng thời |
| API kernel peak / max lấy mẫu | 349.130.752 / 285.200.384 byte, khoảng 332,96 / 271,99 MiB |
| OCR kernel peak | 534.319.104 byte, khoảng 509,57 MiB |
| OOM / oom_kill | Không tăng ở cả mười cgroup |

N=16 gồm nhiều loại công việc khác nhau; p95 này gần trường hợp lâu nhất của mẫu nhỏ, không phải SLA hay năng lực tải liên tục. Có 88 mẫu: timer mục tiêu 250 ms, khoảng thực tế 342–529 ms, trung vị 364 ms. Kernel memory.peak ghi thêm đỉnh giữa mẫu. memory.current/peak gồm cả cache/kernel, không gọi là RSS. API anon peak 170.856.448 byte và file peak 93.302.784 byte được đo riêng. API current baseline 99.659.776 byte, sau idle ba giây 177.455.104 byte: không khẳng định RAM trở về baseline, không coi ba giây là chứng minh không rò bộ nhớ, và chưa đo mức giảm so với nhánh Buffer cũ. Dữ liệu thô `/tmp/mediakit-g7/load.json` có queue/run/total, từng container, cache/anon, CPU, policy và kết quả.

## Biên giới hạn, vòng đời và trình duyệt

- Sáu ca HTTP ở 999.999 / 1.000.000 / 1.000.001 byte, có và không có Content-Length: hai mức đầu nhận và chuyển đổi, mức trên trả 413. Upload ngắt giữa chừng và sai signature không giữ source/stage/active quota, không tải được kết quả. Bằng chứng `/tmp/mediakit-g7/{byte-boundaries.json,abort.json}`.
- Chrome production: 12 lượt chuyển đổi thành công (sáu loại × Việt/Anh) với capability 1 MB/2 trang/24 ô; client chặn trên byte, server từ chối hai PDF quá trang với lỗi dịch đúng và result 409. Thêm 12 lượt kiểm tra giao diện khi tắt cờ thực, capability vắng quay về trần cũ. Tổng 26 luồng trình duyệt; mobile 390 px không tràn ngang. Hai unit FE, typecheck và build đạt.
- `tests/pdf_resource_faults.py` chạy năm ca Linux trực tiếp trên guard: reap hậu duệ khi parent thoát 0, kill cây khi timeout, RSS vượt 64 MiB, disk lớn phát sinh ngay trước exit, callback cancel. Lượt cuối tương ứng 27/408/108/20/318 ms; ba ca có hậu duệ đều xác nhận không còn chạy. Đây là test guard, không thay cho API thật hoặc bằng chứng dọn attempt của worker.
- Cùng harness chạy **15 tình huống API thật** trong sandbox Redis/API/OCR riêng: job đã lưu policy vẫn chạy đủ sáu trang sau tắt cờ API và khi env worker thấp hơn; job không snapshot vẫn dùng nhánh cũ; kết quả hoàn thành tải nguyên byte qua đổi cờ. Hạ pages/pixels/timeout/RAM/disk và policy tương lai đều bị từ chối đúng, không có attempt hoặc kết quả dở. Chỉ inject snapshot thấp hơn trong Redis QA, không thêm endpoint điều khiển policy từ client.
- PDF một trang chứa ảnh 20 MP bị chặn ở ngân sách pixel 10 triệu trước decode; PNG 20 MP vẫn bị chặn bởi trần 16 MP; OCR UserUnit=2 bị chặn ở ngân sách ba triệu pixel. Container worker **256 MiB** nhận job có snapshot 512 MiB vẫn hạ ngân sách và từ chối an toàn, kernel peak 90.398.720 byte, OOM/oom_kill bằng 0. Đây là kiểm chứng cấu hình thấp hơn, không phải tăng trần.
- OCR DELETE thật dừng job, tiến trình converter/OCR không còn chạy, attempt bị xóa và result trả 409. Stop worker trong job loại có policy cũng xóa attempt trước TTL; sau restart, source và thư mục hết hạn bị xóa, status expired và result 410. Sandbox dùng TTL 600 giây; mtime/saved expiry mẫu được tạo già đồng bộ để còn ba giây, không thay TTL production 3.600 giây. Bằng chứng `/tmp/mediakit-g7-faults/{api-faults.json,runtime/runtime-faults.json}`.
- API và sáu worker khớp hash checkout của 56 file liên quan; `/tmp/mediakit-g7/hashes.json`. Runtime `pdf-resource-execute.ts` cuối SHA-256 `bd2a240ee66245f3e46429c36f2ee79ff3051b2ac214b2af5b4d4fc47d7f30fb`. Cấu hình QA không được đưa vào env production. FE `next-env.d.ts` giữ đúng bản có sẵn và nằm ngoài commit.

Tái lập: dựng input bằng `tests/pdf-resource-fixtures.py` ở FE trong image benchmark BE, build/start stack QA rồi chạy `node tests/pdf-resource-load.mjs load`, `bytes`, `abort` từ FE. Chạy fault riêng sau benchmark để tránh làm sai thời gian: `python3 tests/pdf_resource_faults.py --image mediakit-g7-api --ocr-image mediakit-g7-ocr --api-fixtures /tmp/mediakit-g7/fixtures`. Harness tự dựng fixture pixel lớn bằng `mediakit-g0-bench`, chỉ tạo/xóa các container/network mang prefix riêng và ghi bằng chứng synthetic vào `/tmp/mediakit-g7-faults`.

## Điểm chất lượng nền chưa đóng cho G8

Hai lượt chạy nhóm OCR 31 test ở root đều gặp `test_mixed_document_keeps_order_and_native_page` có CER 0,09333, vượt ngưỡng 0,02. Một lượt chạy riêng suite 12 test sau đó đạt 12/12. Đối chứng cùng PDF, image, language, OMP=1 và 2 CPU/768 MiB, không bật policy: ba lượt dùng các file OCR HEAD cũ có hai lỗi, hiện tại một lỗi. Kiểm tra bổ sung bằng **toàn bộ cây features của HEAD `bba6e10`** trên đúng PDF đó: baseline một lỗi/ba lượt, hiện tại hai lỗi/ba lượt; lỗi có cùng nội dung/CER, các lượt còn lại CER 0. Bằng chứng giữ đủ ở `/tmp/mediakit-g7-ocr-compare/{comparison.json,comparison-full-head.json}`, PDF/text/stdout/stderr mỗi lượt và hash nguồn.

Kết quả xác nhận bất ổn đã xuất hiện ở baseline, chưa xác định nguyên nhân gốc trong pipeline OCR và không chứng minh chất lượng phiên bản mới tốt hơn hay tương đương thống kê. G7 không đổi đáp án/ngưỡng CER hoặc sửa thuật toán chọn OCR để che lỗi. Không gọi toàn bộ hồi quy Python là xanh. **G8/trước phát hành phải xử lý hoặc chốt rõ vấn đề này**, cùng tài liệu thật được phép dùng, kiểm thử dài hạn và VPS tương đương.

Review độc lập phần tài nguyên và bằng chứng không có blocker riêng G7. Giữ cờ mới mặc định tắt, trần sản phẩm hiện hành và chưa phát hành production; không công bố mục tiêu 50 MB/50–100 trang/1.000 ô là năng lực đã đạt. G8 chưa triển khai.
