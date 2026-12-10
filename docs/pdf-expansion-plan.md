# Kế hoạch triển khai bộ công cụ PDF theo slice

Kế hoạch này tách các chức năng PDF của Xưởng Tệp thành những lát cắt có thể giao, kiểm thử và mở beta riêng. Mỗi slice đi từ thao tác của người dùng đến đầu ra tải về. Ước tính ban đầu là **7 sprint, mỗi sprint 2 tuần, với 2 kỹ sư**. Các chế độ cần tái dựng bố cục hoặc nhận diện bảng scan có điều kiện phát hành riêng.

## 1. Phạm vi và hiện trạng

[README dự án](../README.md) mô tả bản đang chạy. **Word DOCX → PDF** đã có trong beta và cần kiểm thử hồi quy khi mở rộng worker Office. Gộp và Tách PDF đang chạy local bằng `pdf-lib`. Các job Word và video đang dùng Next.js, BullMQ/Redis, worker Docker, volume riêng, quyền theo phiên, quota và thời hạn tải một giờ.

| Nhóm | Đầu ra trong kế hoạch |
|---|---|
| Chuyển đổi sang PDF | DOCX → PDF hiện có, PPTX → PDF, XLSX → PDF, JPG/JPEG → PDF, PNG → PDF. |
| Chuyển đổi từ PDF | PDF → JPG, PNG, DOCX, XLSX, PPTX. DOCX ưu tiên nội dung sửa được. XLSX ưu tiên bảng thành ô. PPTX có chế độ slide ảnh trước, chế độ sửa từng đối tượng sau khi đạt benchmark. |
| Tối ưu và bảo mật | Nén giữ chất lượng, nén mạnh, đặt mật khẩu mở tệp, gỡ mật khẩu với mật khẩu do người có quyền cung cấp. |
| Ký và đóng dấu | Chữ ký hiển thị từ nét vẽ hoặc ảnh, watermark chữ hoặc ảnh, đánh số trang. |
| OCR tiếng Việt | Ảnh → TXT, PDF scan hoặc hỗn hợp → TXT và PDF có lớp text. DOCX chỉnh sửa được tận dụng kết quả OCR ở slice chuyển đổi Word. |

Phạm vi chữ ký ở đây là **chèn hình chữ ký lên trang**. Ký số bằng chứng thư và các định dạng Office cũ như `.doc`, `.ppt`, `.xls` nằm ngoài lộ trình này.

## 2. Ranh giới triển khai

| Vị trí | Chức năng | Hướng tích hợp |
|---|---|---|
| Trình duyệt | PDF ↔ JPG/PNG, chữ ký ảnh, watermark, số trang | PDF.js để preview và render. Canvas để vẽ và xuất ảnh. `pdf-lib` để ghi PDF. Dùng Web Worker cho công việc phù hợp và giải phóng canvas, object URL, buffer sau khi dùng. |
| Worker Office | DOCX/PPTX/XLSX → PDF | Mở rộng worker LibreOffice. Giữ hợp đồng và đường dẫn Word hiện có, thêm lựa chọn engine theo định dạng và cài Impress/Calc. |
| Worker PDF | Nén, Protect, Unlock | qpdf cho thao tác cấu trúc và mã hóa. pikepdf/Pillow cho preset giảm dung lượng ảnh. Tách khỏi hàng đợi video và Office. |
| Worker OCR và trích xuất | OCR, PDF → DOCX/XLSX/PPTX | Tesseract với `vie` và `eng`, OCRmyPDF cho pipeline PDF, engine chuyển đổi theo kết quả benchmark. Tách tải OCR khỏi Office và video. |
| API và Redis | Upload, quyền, quota, trạng thái và tải kết quả | Dùng lại cơ chế phiên, mã job, giới hạn và vòng đời tệp. Redis lưu trạng thái và tham chiếu job. Tệp đầu vào, tệp tạm và kết quả nằm trong volume riêng. |

### Các điểm cần tích hợp trong mã hiện tại

- [Danh mục PDF](../src/features/pdf/tools.ts) và [route công cụ PDF](../src/app/pdf/%5Btool%5D/page.tsx) sẽ khai báo slug, đầu vào và chế độ xử lý cho từng công cụ. Cập nhật [danh sách đường dẫn sau khi nhập mã mời](../src/app/invite/page.tsx) để người dùng được trả về đúng công cụ khi mở liên kết trực tiếp.
- [Worker PDF local](../src/features/pdf/pdf.worker.ts) là điểm tái sử dụng kiểm tra PDF và quy trình xuất tệp cho editor. PDF.js dùng cho phần dựng ảnh và preview. Ghim PDF.js và mã worker cùng phiên bản. Phục vụ CMap và font bổ trợ từ ứng dụng.
- [API Word](../src/features/word/api.ts) và [worker Word](../src/features/word/worker.ts) là mẫu upload, chạy engine và xác nhận đầu ra cho Office. Giữ `/word-to-pdf` và `/api/word` tương thích với beta hiện tại.
- [Đối soát quota](../src/features/job-runtime/quota.ts) hiện chỉ phân biệt queue Word và video. Khi thêm queue PDF đầu tiên, thay nhánh đó bằng ánh xạ tường minh từ loại job đến queue. Kiểm thử cùng một phiên gửi job trên nhiều queue vẫn dùng chung giới hạn.
- [Compose](../compose.yaml), [Dockerfile](../Dockerfile) và [cấu hình VPS](../compose.vps.yaml) cần cập nhật khi thêm image hoặc worker. Mỗi worker server có giới hạn CPU, RAM, dung lượng tạm và số job chạy đồng thời. Chạy engine với quyền tối thiểu và chặn truy cập mạng ngoài của tiến trình đọc tệp. Nếu dùng adapter được chấp thuận, chỉ adapter đó có kết nối tới dịch vụ chuyển đổi. Bắt đầu với một job mỗi worker, sau đó đo để quyết định số worker có thể bật đồng thời trên VPS.

### Hợp đồng cho các job server mới

- Job gồm `toolId`, phiên sở hữu, phiên bản schema, mã tệp đầu vào do server cấp, thông số đã validate và `expiresAt`. Dùng mã job để chống gửi lặp. Cùng mã và cùng thao tác trả job cũ. Cùng mã với thao tác hoặc thông số xung đột trả lỗi.
- Giữ các trạng thái `queued`, `running`, `ready`, `failed`, `expired`, và `cancelled` cho tool hỗ trợ hủy. Hiển thị tiến trình OCR theo trang. Với Office và các engine thiếu số liệu phần trăm, hiển thị bước đang chạy.
- Worker xuất vào thư mục riêng của lần thử. API chỉ công bố kết quả sau khi worker mở lại và xác nhận đầu ra. Lỗi đầu vào, mật khẩu sai và hủy là lỗi kết thúc. Lỗi hạ tầng phù hợp được thử lại tối đa một lần theo mặc định hiện tại.
- Dùng lại hai giới hạn beta là **2 job đang upload/chờ/chạy và 12 lượt gửi trong 60 phút** trên mỗi phiên. Các công cụ local áp dụng giới hạn tệp và tài nguyên trình duyệt.
- Kiểm tra phiên, quyền sở hữu và thời hạn trước khi tải. Mặc định giữ mốc một giờ kể từ lúc lưu đầu vào. Sau mốc đó API chặn tải và lượt quét xóa tệp nguồn, đầu ra, thư mục tạm. Nếu hết hạn khi job đang chạy, worker phải dừng theo deadline và chặn công bố kết quả.
- Mỗi nhóm thử nghiệm có cờ phát hành. Với tool server, kiểm tra cờ ở API ngoài việc ẩn hoặc hiện mục trong danh mục. Cờ tắt chặn job mới, các job đã nhận đi đến trạng thái cuối và dọn theo chính sách hiện tại.

### Tình huống cần kiểm chứng khi nối API và worker

| Ranh giới | Hành vi cần triển khai và kiểm thử |
|---|---|
| API nhận upload và giữ quota | Lấy phiên từ cookie đã xác thực và kiểm tra cờ phát hành ở server. Giữ slot trước khi đọc nội dung. Đếm byte thực khi nhận luồng, kiểm tra header định dạng và cho parser đọc với giới hạn giải nén/pixel tương ứng. Server tự đặt tên lưu trữ và chỉ sử dụng các preset đã validate khi gọi engine. Thử một upload vượt giới hạn khi thiếu `Content-Length` và một tệp đổi phần mở rộng. |
| API ghi tệp và đưa job vào Redis | Ghi vào vùng tạm, chuyển đầu vào đã hợp lệ vào thư mục job rồi mới thêm vào queue. Nếu Redis timeout sau khi gửi lệnh thêm job, đối soát lại bằng mã job trước khi xử lý payload lần nữa. Kiểm thử tình huống Redis đã nhận lệnh nhưng API mất phản hồi. Lần gửi lại phải nhận cùng job, giữ thông số đã chốt và chỉ tính một lượt quota. |
| Worker ghi kết quả và API cấp quyền tải | Tệp dở nằm trong thư mục riêng của lần thử. Khi công bố kết quả, dùng trạng thái chính thức của BullMQ và kiểm tra lại hủy/hết hạn. API kiểm tra phiên và quyền sở hữu mỗi lần đọc trạng thái, hủy hay tải, kể cả khi người gọi đã biết mã job. Thử tải trực tiếp bằng mã đã biết sau khi thu hồi mã mời. Dùng helper tải `attachment` và `private, no-store` hiện có. |
| Mã lỗi và hồi quy các endpoint cũ | Giữ định dạng phản hồi đang dùng cho Word và video. Với endpoint mới, kiểm thử `404` cho job ngoài quyền, `409` khi kết quả chưa sẵn sàng, `410` cho kết quả đã hết hạn của phiên sở hữu, `413` cho upload quá lớn và `429` khi thiếu quota. |

### Giới hạn khởi điểm để benchmark

| Nhóm | Ngưỡng beta đề xuất |
|---|---|
| PDF → ảnh local | 30 MB đầu vào, tối đa 10 trang xuất mỗi lượt, 12 MP mỗi trang và 60 MP mỗi lượt. Thử các mức 150/200/300 DPI. Áp dụng giới hạn chạm trước. |
| Ảnh → PDF local | 30 MB tổng đầu vào, tối đa 10 ảnh, 16 MP mỗi ảnh và 60 MP tổng. Tính pixel sau khi đọc kích thước thực. |
| Editor local | Giữ mức 30 MB, 100 trang của nhóm PDF hiện tại. Chỉ dựng thumbnail cho vùng đang xem và giải phóng ảnh ngoài vùng. |
| PPTX/XLSX → PDF | Bắt đầu với 20 MB đầu vào cho mỗi tệp, giới hạn số mục và dung lượng giải nén OOXML, đề xuất tối đa 60 trang PDF đầu ra. |
| Nén và mật khẩu | Khởi điểm 30 MB, 100 trang. Benchmark riêng PDF nhiều ảnh và PDF chứa cấu trúc phức tạp. |
| OCR và PDF → Office | Khởi điểm 20 MB, tối đa 20 trang. Thêm trần pixel giải mã, deadline và dung lượng tạm. Các job quá giới hạn trả lỗi rõ trước khi đưa vào xử lý nặng. |

## 3. Các slice triển khai

### PDF-00 — Bộ mẫu và benchmark đầu ra

**Phụ thuộc.** Beta hiện tại và một bộ tệp mẫu được phép dùng.

- [x] Dựng manifest mẫu tổng hợp có tiếng Việt, bảng có/không có viền, bố cục hai cột, scan rõ và PDF trộn trang chữ với scan giảm chất lượng.
- [x] So sánh engine local theo chữ chỉnh sửa được, ô đúng vị trí, độ khớp khi render, thời gian chuyển đổi và dung lượng đầu ra. Benchmark chạy offline với điều kiện Docker tái lập được.
- [x] **Nghiệm thu Sprint 1.** Có bộ chạy benchmark và ma trận chọn engine trong [báo cáo PDF → Office](benchmarks/pdf-office.md). Kết quả hồi quy Merge/Split và DOCX → PDF thuộc bộ kiểm thử beta hiện có.
- [ ] **Điều kiện trước khi mở từng tool beta.** Bổ sung bộ tệp nghiệm thu độc lập, gồm bố cục phức tạp và các trường hợp xoay, khóa hoặc chữ ký theo slice liên quan. Đo RAM riêng từng engine và chi phí nếu đánh giá phương án thương mại. So sánh dịch vụ bên ngoài bằng mẫu được phép gửi nếu chất lượng local chưa đạt yêu cầu.

### PDF-01 — PDF → JPG và PNG

**Phụ thuộc.** PDF-00. **Nơi chạy.** Trình duyệt.

- [x] Thêm hai mục công cụ dùng chung màn hình chọn phạm vi trang, DPI và preview. Hiện dung lượng pixel ước tính. JPG có tùy chọn chất lượng và mặc định nền trắng.
- [x] Render tuần tự bằng PDF.js và Canvas. Dùng tên theo số trang gốc. Xuất một trang thành một tệp, nhiều trang thành ZIP. Giải phóng canvas và buffer sau từng trang.
- [x] **Nghiệm thu.** Đúng số ảnh, thứ tự, kích thước pixel và hướng trên mẫu xoay. ZIP mở được. Tệp khóa hoặc lượt render vượt giới hạn trả lỗi cụ thể. Network không phát sinh upload tệp nguồn.

**Xác minh Sprint 1.** Ca Chrome trong `tests/pdf-images.mjs` kiểm tra PNG, JPG, ZIP, trang xoay, giới hạn pixel và yêu cầu mạng. Safari và iPhone thật còn trong kiểm thử phát hành.

### PDF-02 — JPG và PNG → PDF

**Phụ thuộc.** PDF-00. Có thể làm song song PDF-01. **Nơi chạy.** Trình duyệt.

- [x] Chọn nhiều ảnh JPG/JPEG hoặc PNG, đổi thứ tự, chọn A4 hoặc theo ảnh, hướng giấy và lề. Dùng bố trí giữ tỷ lệ ảnh nằm trong trang cho mặc định.
- [x] Kiểm tra dữ liệu ảnh, kích thước và hướng EXIF. Nhúng ảnh bằng `pdf-lib`, giải mã tuần tự nếu cần chuẩn hóa hướng. Kiểm tra PNG có alpha và hiển thị nhất quán với nền đã chọn.
- [x] **Nghiệm thu.** Một ảnh thành một trang đúng thứ tự, ảnh xoay từ điện thoại hiển thị đúng, ảnh có alpha không tạo nền đen khi xuất với nền trắng. Kiểm thử batch và ảnh vượt giới hạn pixel.

**Xác minh Sprint 1.** Ca Chrome mở PDF đầu ra và kiểm tra kích thước trang theo thứ tự, JPEG EXIF, PNG alpha và đầu vào giả.

### PDF-03 — PPTX → PDF

**Phụ thuộc.** PDF-00 và worker Office đang có. **Nơi chạy.** LibreOffice Impress.

- [x] Cài Impress, validate OOXML theo loại trình chiếu, giới hạn phần dữ liệu giải nén và tài nguyên nhúng. Đưa vào cùng hợp đồng job Office với handler riêng.
- [x] Mặc định xuất slide hiển thị, giữ kích thước slide và định nghĩa rõ cách xử lý slide ẩn. Kiểm tra font có dấu và cấu hình thay thế font trong image.
- [x] **Nghiệm thu.** Bộ mẫu xác nhận đúng số trang, thứ tự và tỷ lệ slide, chữ tiếng Việt, hình ảnh, biểu đồ và chính sách slide ẩn. Bài kiểm thử Word hiện hữu vẫn qua.

**Xác minh Sprint 2.** Ca Docker xác nhận slide 16:9 và slide dọc, thứ tự, tiếng Việt, ảnh, biểu đồ và slide ẩn. Kiểm thử Word hiện hữu cũng qua. [Kiểm thử tích hợp](../tests/office_to_pdf.py)

### PDF-04 — XLSX → PDF

**Phụ thuộc.** PDF-00, dùng nền Office từ PDF-03. **Nơi chạy.** LibreOffice Calc.

- [x] Cài Calc, validate OOXML và thêm chọn sheet hiển thị. Mặc định tôn trọng vùng in, thiết lập giấy và phân trang của workbook.
- [x] Thêm chế độ vừa chiều ngang cho bảng rộng, giữ nhiều trang theo chiều dọc khi cần. Kiểm tra chính xác sheet nào được xuất và cách xử lý các sheet ẩn trước khi bật tùy chọn.
- [x] **Nghiệm thu.** Đúng sheet, vùng in, ngắt trang và thứ tự ở bộ mẫu gồm ô gộp, cột rộng, ngày/số có định dạng, biểu đồ và sheet ẩn. Thử xuất một sheet và nhiều sheet.

**Xác minh Sprint 2.** Ca Docker xác nhận vùng in, ô gộp, biểu đồ, số định dạng, sheet ẩn và chọn một hoặc nhiều sheet. Mẫu mặc định 22 trang, chọn bảng rộng và vừa ngang còn 2 trang. Kết quả đã được mở lại và render để kiểm tra. [Kiểm thử tích hợp](../tests/office_to_pdf.py)

### PDF-05 — Compress PDF giữ chất lượng

**Phụ thuộc.** PDF-00 và hợp đồng job server. **Nơi chạy.** Worker qpdf.

- [x] Thêm queue PDF và ánh xạ quota, cũng như upload, trạng thái và tải qua cùng cơ chế quyền hiện tại. Tích hợp tối ưu stream/cấu trúc PDF và mở lại đầu ra để kiểm tra.
- [x] Hiển thị dung lượng trước/sau. Nếu tối ưu tạo tệp cùng kích thước hoặc lớn hơn, báo đúng kết quả và cung cấp bản gốc thay cho bản lớn hơn trong chế độ này. Với tài liệu đã ký số, yêu cầu bản nguồn phù hợp trước khi ghi lại PDF.
- [x] **Nghiệm thu.** Đúng số trang, text và bố cục trên bộ mẫu thông thường. Kiểm tra API hết hạn, quota xuyên queue và đầu vào không thể nén thêm. Ghi số liệu theo PDF có text và PDF nhiều ảnh.

**Kiểm thử Sprint 3.** Xem [bài kiểm thử tích hợp](../tests/pdf_security.py).

### PDF-06 — Compress PDF nén mạnh

**Phụ thuộc.** PDF-05. **Nơi chạy.** Worker PDF với preset giảm ảnh đã kiểm thử.

- [x] Thử Ghostscript `pdfwrite` trên mẫu scan tiếng Việt. Bản Ghostscript trong Docker làm sai một số ký tự có dấu của lớp chữ tìm kiếm. Chọn pikepdf (MPL-2.0) và Pillow (MIT-CMU) để sửa trực tiếp luồng ảnh, giữ lớp chữ và bố cục. Giữ thông báo giấy phép trong gói Debian và kiểm tra điều kiện phân phối khi xuất bản image.
- [x] Giữ preset **Nén mạnh** sau cờ `PDF_STRONG_COMPRESSION` và target Docker `pdf-worker-strong`. Mục tiêu gần 180 dpi cho scan phủ trang, JPEG chất lượng 86. Chỉ giảm ảnh RGB/xám 8 bit phù hợp, không phóng lớn và trả bản gốc nếu đầu ra không nhỏ hơn. Mục tiêu dung lượng theo yêu cầu chưa nằm trong preset này.
- [x] **Nghiệm thu local.** Mẫu scan A4 tổng hợp 300 dpi, hai trang: bản gốc 1.931.563 byte, Giữ chất lượng 1.918.570 byte, Nén mạnh 329.328 byte (giảm 82,8% so với Giữ chất lượng). Ảnh scan rộng 2.480 → 1.488 px. Hai preset giữ kích thước và số trang, lớp tìm kiếm giữ nguyên tiếng Việt, OCR đọc đúng ba dòng chữ khoảng 8 pt, giải mã được QR và Code 128. Vùng ảnh so với Giữ chất lượng đạt 32,2 dB PSNR. Bài kiểm thử `tests/pdf_strong.py` tạo PDF và ảnh đối chiếu, đồng thời xác minh quyền tải theo phiên.

### PDF-07 — Protect PDF

**Phụ thuộc.** PDF-05 cho worker và queue. **Nơi chạy.** Worker qpdf.

- [x] Tạo màn hình nhập và xác nhận mật khẩu mở tệp. Mã hóa AES-256. Kiểm tra byte length và tương thích Unicode theo khả năng thực tế của engine/trình đọc.
- [x] API nhận mật khẩu qua HTTPS, lưu mã hóa với TTL ngắn và gắn tham chiếu với đúng phiên, mã job và thao tác Protect/Unlock. Giữ khóa ứng dụng ngoài Redis. Chỉ worker PDF lấy và giải mã bí mật sau khi nhận job. Cấp mật khẩu qua phương thức của engine tránh lộ trong argv. Nếu cần tệp tạm cho engine, giới hạn quyền đọc trong thư mục lần chạy và dọn khi engine kết thúc. Xóa bản ghi bí mật khi job hoàn tất, hủy hoặc hết hạn.
- [x] **Nghiệm thu.** Từ chối xác nhận sai. Tệp đầu ra yêu cầu mật khẩu, mở được bằng mật khẩu đúng, từ chối mật khẩu sai. Không thấy mật khẩu trong log, URL, payload job Redis hoặc đối số tiến trình. Kiểm thử hết hạn và thử lại có kiểm soát.

**Kiểm thử Sprint 3.** Xem [bài kiểm thử tích hợp](../tests/pdf_security.py).

### PDF-08 — Unlock PDF

**Phụ thuộc.** PDF-07 cho vòng đời bí mật. **Nơi chạy.** Worker qpdf.

- [x] Nhận tệp mã hóa và mật khẩu do người có quyền cung cấp. Phân biệt mật khẩu sai, PDF hỏng, tệp vốn chưa mã hóa và định dạng bảo vệ ngoài phạm vi. Sai mật khẩu kết thúc mà không tiêu tốn lần retry engine.
- [x] Kiểm tra PDF đầu ra mở được và giữ đúng số trang. Chặn quyền truy cập và tải của phiên khác. Kiểm thử secret hết TTL trước khi worker nhận job hoặc giữa hai lần thử. Job kết thúc với mã lỗi riêng và giao diện yêu cầu người dùng nhập lại mật khẩu.
- [x] **Nghiệm thu.** Vòng tròn Protect → Unlock bảo toàn số trang và nội dung mẫu. Tệp đã Unlock mở được khi không nhập mật khẩu. Kiểm tra log và việc dọn bí mật sau mọi trạng thái cuối.

**Kiểm thử Sprint 3.** Xem [bài kiểm thử tích hợp](../tests/pdf_security.py).

### PDF-09 — Chèn chữ ký bằng nét vẽ hoặc ảnh

**Phụ thuộc.** PDF-01 cho preview PDF.js. **Nơi chạy.** Trình duyệt.

- [x] Chọn trang, vẽ chữ ký bằng chuột hoặc cảm ứng, hoặc chọn ảnh JPG/PNG. Cho kéo vị trí, thay kích thước và xóa dấu đã đặt trước khi xuất.
- [x] Định nghĩa phép đổi tọa độ giữa viewport và PDF theo zoom, góc xoay và CropBox. Dùng chung mô hình tọa độ cho watermark và số trang. Lưu dấu hiển thị bằng `pdf-lib`. Hiển thị rõ tính năng là chèn hình chữ ký.
- [x] **Nghiệm thu.** Cả nét vẽ lẫn ảnh xuất đúng vị trí trên A4, trang ngang và trang xoay; thay zoom không đổi vị trí xuất. Kiểm tra Network không tải PDF hay chữ ký lên máy chủ.

### PDF-10 — Watermark chữ và ảnh

**Phụ thuộc.** PDF-09 cho editor và tọa độ. **Nơi chạy.** Trình duyệt.

- [x] Chọn chữ hoặc ảnh, độ mờ, góc, cỡ, vị trí và phạm vi trang. Cố định font nhúng có đủ glyph tiếng Việt. Preview dùng cùng phép biến đổi với bản xuất.
- [x] **Nghiệm thu.** Đúng dấu tiếng Việt, mức mờ, góc và trang đích. Watermark trên tài liệu có khổ trang khác nhau nằm đúng vùng đã chọn. Tệp nguồn và dấu ở trên thiết bị.

### PDF-11 — Đánh số trang

**Phụ thuộc.** PDF-09 cho editor và PDF-10 cho font nếu dùng nhãn có dấu. **Nơi chạy.** Trình duyệt.

- [x] Thêm vị trí, số bắt đầu, phạm vi, bỏ bìa và định dạng số đơn hoặc `Trang X / Y`. Xác định mẫu số theo tập trang được đánh số và hiển thị preview trước khi xuất.
- [x] **Nghiệm thu.** Số tăng đúng theo thứ tự đầu ra, bỏ bìa đúng, nhãn không cắt mép trên trang xoay. Kiểm tra trường hợp bắt đầu từ số khác 1 và phạm vi kết thúc trước trang cuối.

Kiểm thử Sprint 4 dùng Chrome và PDF.js để đo dấu trên PDF đã tải. Bộ mẫu gồm trang dọc, ngang và xoay 90°, 180°, 270°, có CropBox lệch gốc. Đo vị trí, độ mờ, góc watermark và kiểm tra các yêu cầu mạng. Xem [bài kiểm thử Sprint 4](../tests/pdf-marks.mjs).

### PDF-12 — OCR ảnh tiếng Việt → TXT

**Phụ thuộc.** PDF-00 và hợp đồng job server. **Nơi chạy.** Worker Tesseract.

- [x] Nhận JPG/PNG. Kiểm tra pixel giải mã trước xử lý. Thêm chế độ `vie` và `vie+eng`, chuẩn hóa EXIF và dùng Tesseract OSD cho ảnh, xuất TXT UTF-8.
- [x] Benchmark `tessdata_fast` và `tessdata_best` theo tỷ lệ lỗi ký tự, lỗi dấu và thời gian xử lý. Đặt lựa chọn mặc định theo kết quả trên tập nghiệm thu.
- [x] **Nghiệm thu.** TXT mở và chỉnh sửa được, giữ dấu tiếng Việt và đúng thứ tự đọc trên mẫu một cột. Tệp vượt giới hạn, ảnh mờ và timeout trả trạng thái có thể hiểu được. Báo chất lượng theo nhóm scan thay vì một số trung bình chung.

### PDF-13 — OCR PDF scan → TXT và PDF tìm kiếm được

**Phụ thuộc.** PDF-12. **Nơi chạy.** Worker OCRmyPDF và Tesseract.

- [x] Phân loại từng trang có text, scan hoặc hỗn hợp. Giữ lớp text gốc ở trang điện tử, nhận dạng trang scan và xuất PDF có lớp text. Với một trang chứa cả text và vùng ảnh có chữ, giữ lớp chữ gốc và báo trang bỏ qua. OCR vùng ảnh xen vào cùng trang nằm ngoài phạm vi hỗ trợ.
- [x] Xuất TXT gồm cả text gốc lẫn text OCR theo thứ tự trang. Trích từ PDF kết quả hoặc ghép theo trang đã nhận dạng. Cập nhật tiến trình theo bước hoặc theo trang và ghi danh sách trang bị bỏ qua nếu xử lý một phần.
- [x] **Nghiệm thu.** PDF sau OCR giữ đúng trang và tìm được chữ có dấu. TXT chứa cả hai loại text ở tài liệu hỗn hợp. Hủy hoặc hết hạn dừng xử lý, chặn tải và dọn tệp tạm.

Nghiệm thu local dùng mẫu tổng hợp tiếng Việt rõ, ảnh JPG mờ/nghiêng và PDF hai trang gồm scan + chữ gốc. Cả ba đầu ra đạt 0% lỗi ký tự và lỗi dấu theo bộ mẫu. Fast và best đồng hạng về độ chính xác trên hai ảnh thử. Giữ fast vì nhanh hơn.

### PDF-14 — PDF → PPTX giữ hình thức

**Phụ thuộc.** PDF-00 và renderer PDF đã được đối chiếu. **Nơi chạy.** Worker chuyển đổi.

- [x] Render mỗi trang bằng PDFium qua `pypdfium2` và tạo một slide bằng `python-pptx` theo đúng thứ tự. Dùng kích thước slide đồng nhất theo lựa chọn của người dùng, căn giữa trang và giữ tỷ lệ khi tài liệu có nhiều khổ.
- [x] Hiện nhãn **Mỗi trang là một ảnh trên slide** trước khi chạy. Chọn độ phân giải phù hợp và hạn chế dung lượng ảnh trong deck.
- [x] **Nghiệm thu local.** Mẫu tiếng Việt ba trang có bảng, ảnh màu, trang dọc, trang ngang và trang xoay 90°. Ba khổ slide 16:9, 4:3 và 3:4 giữ thứ tự, tỷ lệ và căn giữa. Sai lệch màu trung bình của ảnh nhúng so với bản render tham chiếu là 0,11–0,19%. LibreOffice Impress mở và xuất ngược PDF đủ ba slide. Chrome tải được PPTX.
- [ ] Xác nhận mở bằng Microsoft PowerPoint trên máy có cài ứng dụng.

### PDF-15 — PDF → DOCX chỉnh sửa được

**Phụ thuộc.** PDF-00 cho lựa chọn engine. PDF-13 cung cấp cấu hình Tesseract tiếng Việt đã kiểm chứng. **Nơi chạy.** Worker chuyển đổi riêng.

- [x] Dùng `pdfplumber` và `python-docx` để tái dựng văn bản một cột, tiêu đề, đoạn văn, hình và bảng có viền. PDFium render vùng ảnh nguồn. Mức giới hạn 30 MB, 15 trang và 25 MB ảnh đầu ra.
- [x] Trang chỉ có ảnh được xử lý với Tesseract `vie+eng` và xuất chữ thành đoạn Word. Không tái dựng bảng hoặc ảnh trang scan. Trang có lớp chữ gốc dùng luồng trích xuất text. Bố cục nhiều cột, bảng không viền và trang kết hợp text với vùng ảnh chứa chữ ngoài phạm vi bảo đảm. Luồng xử lý self-hosted.
- [x] **Nghiệm thu local.** Mẫu hỗn hợp tiếng Việt giữ tiêu đề, thứ tự đoạn, sáu ô bảng và ảnh. Mẫu scan riêng và trang scan trong mẫu hỗn hợp khớp văn bản tham chiếu sau khi chuẩn hóa khoảng trắng. Đã sửa tiêu đề và ô bảng, lưu lại, mở và xuất PDF qua LibreOffice Writer. Kiểm tra quyền truy cập chéo phiên và tệp đầu vào sai.
- [ ] Xác minh trên Microsoft Word desktop khi có môi trường phù hợp.

### PDF-16 — PDF → XLSX cho bảng có lớp text

**Nơi chạy.** Worker `xlsx-worker`, dùng pdfplumber và openpyxl theo kết quả benchmark.

- [x] Chọn một trang, khoảng liên tục hoặc cả tệp trong giới hạn 30 trang/lượt. Bảng văn bản có đường kẻ được xuất mỗi bảng một sheet. Sheet `Nguồn` ghi tên sheet, trang PDF, thứ tự bảng và kích thước.
- [x] Ghi các ô trích xuất dưới dạng văn bản để giữ mã có số 0 ở đầu, dấu tiếng Việt và chuỗi trông như ngày hoặc công thức. Các bảng qua nhiều trang xuất riêng để đối chiếu.
- [x] Kiểm thử ba bảng tiếng Việt 3×3 đạt 27/27 ô, đúng hàng/cột, giữ mã `000123` và `0019`, sửa và lưu được. Kiểm tra lỗi bảng không viền, phạm vi không hợp lệ và quyền tải giữa các phiên.
- [ ] Bảng không viền, ô gộp phức tạp, nối bảng qua nhiều trang và nhận dạng bảng scan nằm ngoài bản tự động hiện tại.

### PDF-17 — PDF scan → XLSX

**Phụ thuộc.** PDF-13 và PDF-16. **Trạng thái.** Đã chạy thử local dưới cờ `SCAN_XLSX_ENABLED=1` và profile Compose `scan-xlsx`. Cờ mặc định tắt.

- [x] OpenCV dò đường kẻ và kiểm tra các cạnh lưới, Tesseract `vie` nhận dạng từng ô. Giữ dữ liệu dạng văn bản. Sheet `Nguồn` ghi trang gốc, sheet `Cần rà soát` ghi địa chỉ ô và độ tin cậy thấp.
- [x] Nghiệm thu hai mẫu tổng hợp có lưới rõ: bản rõ và bản JPG mờ, nghiêng 1,9°. Mỗi mẫu đạt 12/12 ô, không sai 25 dấu theo thước đo và giữ đúng ba mã có số 0 đầu, ba chuỗi thập phân. Đã kiểm tra tài liệu không viền và quyền tải.
- [ ] Đánh giá thêm tài liệu scan thực tế trước khi mở rộng beta. Bảng không viền, ô gộp và chữ nhiều dòng nằm ngoài phạm vi thử nghiệm; giao diện dẫn sang OCR TXT/PDF tìm kiếm.

### PDF-18 — PDF → PPTX chỉnh sửa đối tượng

**Phụ thuộc.** PDF-00 và PDF-14. **Trạng thái.** Thử nghiệm local, cờ mặc định tắt.

- [x] Đối chiếu LibreOffice Impress PDF Import trên bộ mẫu mới. Hai slide mở được, nhưng bảng nguồn không trở thành bảng PowerPoint. Chế độ chỉnh sửa dùng pdfplumber để đọc chữ và lưới, PDFium để lấy ảnh có alpha, python-pptx để tạo hộp chữ, ảnh và bảng native.
- [x] Giữ chế độ ảnh mặc định. Bật chế độ chỉnh sửa cho PDF có lớp chữ, tối đa 15 trang, không xoay/cắt đặc biệt và bảng lưới đều. Dùng DejaVu Sans, các hình vector ngoài bảng và thứ tự chồng phức tạp không nằm trong độ trung thực đã nghiệm thu.
- [x] Hai trang tiếng Việt dọc và ngang giữ chữ có dấu, bảng 3×2 và hai ảnh riêng. Kiểm tra vị trí chữ khi xuất qua LibreOffice Impress, sửa rồi lưu lại hộp chữ và ô bảng, kiểm tra alpha ảnh và tải qua Chrome.
- [ ] Kiểm chứng trong Microsoft PowerPoint desktop và mở rộng tập PDF thực tế trước khi bật rộng rãi.

## 4. Thứ tự giao theo sprint

| Sprint | Slice | Mốc bàn giao |
|---|---|---|
| 1 | PDF-00, PDF-01, PDF-02 | Bốn chiều chuyển đổi ảnh chạy local. Benchmark chiều ngược PDF → Office đã có mẫu và kết quả ban đầu. |
| 2 | PDF-03, PDF-04 | Đủ Word, PPTX và XLSX → PDF trên worker Office. |
| 3 | PDF-05, PDF-06, PDF-07, PDF-08 | Nén giữ chất lượng và mật khẩu sẵn sàng cho beta. Nén mạnh đi sau nếu còn lỗi về bố cục hoặc độ đọc. |
| 4 | PDF-09, PDF-10, PDF-11 | Ký hiển thị, watermark và đánh số trang trong editor local. |
| 5 | PDF-12, PDF-13 | OCR tiếng Việt có TXT và PDF tìm kiếm được, đo tách theo chất lượng scan. |
| 6 | PDF-14, PDF-15 | PPTX giữ hình thức và DOCX chỉnh sửa được cho phạm vi đã nghiệm thu. |
| 7 | PDF-16, kiểm thử toàn hệ thống | XLSX cho bảng có text, kiểm thử hồi quy, tải chéo queue, quota và dọn tệp. |
| Mở rộng sau nghiệm thu | PDF-17, PDF-18 | XLSX từ bảng scan và PPTX chỉnh sửa đối tượng theo chất lượng đã đo. |

## 5. Kiểm thử và điều kiện phát hành chung

Hồi quy chức năng và vòng đời local đã chạy qua hai repo. Báo cáo: `file-tools-backend/docs/full-regression-local.md`. Các kiểm tra phát hành trên thiết bị thật và VPS vẫn chờ.

- [ ] **Đầu ra dùng được.** Mở lại PDF, xem từng trang mẫu; mở DOCX, XLSX, PPTX bằng ứng dụng đích; kiểm tra ảnh/ZIP đúng thứ tự. Dùng so sánh render cho trường hợp cần giữ hình thức và kiểm tra cấu trúc cho trường hợp cần chỉnh sửa.
- [ ] **Chất lượng theo loại tệp.** OCR đo tỷ lệ lỗi ký tự và dấu tiếng Việt. DOCX đo thứ tự đọc và cấu trúc tài liệu. XLSX đo tỷ lệ ô đúng, kiểu dữ liệu và lỗi dịch hàng/cột. PPTX đo tỷ lệ slide đúng hình thức hoặc đối tượng sửa được theo từng chế độ. Chốt ngưỡng beta sau PDF-00 trên tập nghiệm thu riêng.
- [ ] **Quyền và vòng đời.** Kiểm thử phiên A đọc trạng thái, tải hoặc hủy job của phiên B bị từ chối. Gửi đồng thời ở Office, PDF, OCR và video vẫn giới hạn quota. Thử timeout, worker bị dừng giữa job, retry, hủy và hết hạn. Xác nhận tệp nguồn, tệp kết quả và tệp tạm đã được dọn trên ổ.
- [ ] **Hiệu năng.** Đo p95 thời gian chờ/chạy, RAM/đĩa đỉnh và tỷ lệ thành công trên mẫu. Thử Chrome, Safari và ít nhất một iPhone thật cho nhóm local. Thử hai nhóm worker nặng chạy đồng thời với Word và FFmpeg trên cấu hình beta dự kiến.
- [ ] **Dữ liệu nhạy cảm.** Kiểm tra log và telemetry chỉ chứa loại tool, thời gian, dung lượng theo nhóm và mã lỗi. Loại tên tệp, mật khẩu, chữ ký và văn bản OCR khỏi log.
- [ ] **Mở beta theo đợt.** Chạy stack QA riêng, bật cờ từng nhóm cho phiên nội bộ và theo dõi lỗi/độ trễ. Tắt cờ nhóm mới nếu sai đầu ra hoặc gây nghẽn các job hiện tại. Kiểm thử lại qua Caddy và mã mời trên VPS sau khi có môi trường triển khai.

## 6. Tài liệu tham chiếu

- [PDF.js và hệ tọa độ viewport](https://mozilla.github.io/pdf.js/examples/index.html)
- [pdf-lib PDFPage API](https://pdf-lib.js.org/docs/api/classes/pdfpage)
- [Tùy chọn xuất PDF của LibreOffice](https://help.libreoffice.org/latest/en-US/text/shared/guide/pdf_params.html)
- [qpdf và các tùy chọn mật khẩu](https://qpdf.readthedocs.io/en/stable/cli.html)
- [Ghostscript pdfwrite](https://ghostscript.readthedocs.io/en/latest/VectorDevices.html)
- [Dữ liệu tiếng Việt của Tesseract](https://tesseract-ocr.github.io/tessdoc/Data-Files.html) và [OCRmyPDF Cookbook](https://ocrmypdf.readthedocs.io/en/stable/cookbook.html)
- [pdfplumber](https://github.com/jsvine/pdfplumber), [pdf2docx](https://github.com/ArtifexSoftware/pdf2docx) và [Adobe Export PDF](https://developer.adobe.com/document-services/docs/overview/pdf-services-api/howtos/export-pdf)
