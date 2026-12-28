# G3 · OCR theo vùng và hợp nhất nội dung

**Trạng thái · Kiểm chứng local đạt, mặc định tắt** · 24/12/2026.

Giữ 11 quyết định đã chốt, cùng nhánh `feat/pdf-analysis-g1`. Không thêm engine OCR, bước xác nhận hoặc giới hạn upload. G4 và các bộ xuất Office chưa được triển khai trong đợt này.

## Tích hợp và bảo toàn

Job mới được gắn `region-v1` khi cả `OCR_PAGE_ROUTING_ENABLED=1` và `OCR_REGION_ROUTING_ENABLED=1`. Cờ vùng mặc định 0. Job thiếu marker hoặc mang `page-v1` vẫn dùng đúng phiên bản đã lưu, không tự nâng cấp sau khi thay cờ.

G3 nhận các vùng ảnh có chữ từ analyzer. Render có giới hạn, cắt ảnh đúng tọa độ, thêm viền trắng và loại đường lưới trên bản ảnh làm việc. Tesseract TSV cung cấp chữ, khung và confidence. Chỉ giữ chữ/số đạt ngưỡng 70–100 và hữu hạn. Confidence là tín hiệu heuristic, không phải xác suất đúng đã hiệu chỉnh trên tài liệu thật.

Đối chiếu cả chữ chuẩn hóa và vị trí với lớp chữ gốc và ứng viên đã nhận. Cùng câu ở vị trí khác nhau vẫn được giữ. Khi OCR xung đột với chữ tốt tại cùng vị trí, giữ chữ tốt và đánh dấu phần chưa chắc. Nhóm bảng có đường kẻ tách khỏi đoạn văn để tránh đọc bảng thành hai cột báo. Gutter hỗ trợ các trường hợp nhiều cột đã thử, chưa phải bộ phân tích bố cục tổng quát.

Nguồn có `/Rotate` được phân tích trên bản sao về hướng canonical, rồi ánh xạ lớp chữ về tọa độ PDF gốc. Giữ `/Rotate`, CropBox và MediaBox trên đầu ra. `UserUnit` khác 1 hiện được giữ bản gốc và hoãn vùng, tránh đặt chữ sai đơn vị. Ảnh có chữ xoay bên trong, chữ viết tay, bố cục phức tạp hoặc confidence thấp có thể chưa được hợp nhất đầy đủ.

Lớp chữ mới dùng font TrueType có Unicode, chế độ vẽ vô hình, không chứa ảnh nền mới. Form được đặt trong stream `q…cm…Do…Q` trước content gốc để không kế thừa CTM cuối của producer. Không sửa stream ảnh hoặc chữ gốc. Mỗi trang có backup trước khi thử, kiểm tra pixel ở 72 DPI và kiểm tra Unicode bằng PDFium trước khi nhận. Nếu lỗi, khôi phục trang và báo cần đối chiếu/hoãn. Test độc lập còn so pixel ở 108 DPI và đọc chữ qua Poppler.

TXT ghép theo vùng và thứ tự đọc. Mẫu native tiêu đề + ảnh bảng + chân trang khớp toàn bộ chuỗi chuẩn, gồm mã có số 0 đầu và số tiền. G3 không tự chuyển kiểu dữ liệu hay phục hồi ô Excel.

## Dữ liệu và vòng đời

`regionPages` chỉ có nghĩa trang đã thêm ít nhất một phần chữ OCR vùng. Một trang có thể đồng thời nằm trong `regionPages`, `deferredPages` và `reviewPages` nếu còn phần chưa chắc. FE hiển thị metadata Việt/Anh và giữ một nút chuyển đổi như cũ.

Handoff `region-text-N.json` giữ chữ gốc, chữ OCR, bbox, confidence, thứ tự TXT và ma trận chuyển từ word top-left sang overlay bottom-left rồi sang PDF gốc. Chỉ ghi sau xác minh, bằng thao tác thay file tạm. Nó nằm trong thư mục attempt cùng tệp PDF/TXT và được dọn theo hủy/TTL. Không đưa chữ hoặc tọa độ chi tiết vào Redis hay stdout. API chỉ cho tải TXT/PDF, truy vấn định dạng sidecar bị từ chối.

Giữ watchdog 240 giây hoặc TTL còn lại, hủy cả process group. Không tạo nhóm con thoát khỏi watchdog. Render tối đa 4200 pixel cạnh dài. Rule mask dùng bytearray thay set Python để giữ bộ nhớ tỷ lệ tuyến tính với ảnh. Các giới hạn container và kiểm tra trang của G2 vẫn áp dụng.

## Bằng chứng

| Nhóm | Kết quả |
|---|---|
| G3 integration và safety/order | 18 test đạt trên Docker 2 CPU, 768 MiB, không mạng. |
| Hồi quy G2 | 13 test pipeline/retry đạt. |
| Hồi quy G1 | 26 test đạt sau đổi cấu trúc rule mask. |
| Bộ benchmark G0 | 17 test đạt. |
| Version/metadata Node | 5 test đạt, gồm cả hai cờ, job cũ, `page-v1` và `region-v1`. |
| Typecheck và build | FE/BE đạt, image API và worker OCR build đạt. |
| API/Redis/worker thật | TXT/PDF có nội dung vùng, quyền giữa phiên, hủy đang chạy, hết hạn và chặn tải sidecar đạt. TTL QA 20 giây, sweep 1 giây. |
| Chrome với API thật | Hiển thị đã hợp nhất vùng, tải PDF thật đạt. |

Test G3 bao gồm hai ảnh tách rời quanh đoạn native, lớp OCR chỉ phủ một cột, nhiều cột và bảng native, cùng câu ở ba vị trí, chạy lại đầu ra không lặp chữ, `/Rotate` 90/180/270, CropBox và MediaBox có gốc khác 0, Unicode Poppler/PDFium, vị trí từ OCR, ảnh nguồn không đổi và khôi phục khi cố tình chèn dấu vẽ làm đổi pixel.

Ca dấu ảnh chồng nội dung giữ nguyên chữ native và pixel, nhận được `ĐÃ TIẾP NHẬN` trên mẫu đã thử nhưng vẫn báo cần đối chiếu khi các từ chồng nhau chưa chắc. Đây là bảo toàn có chủ đích, không ép coi toàn vùng đã hoàn tất.

Review độc lập đã phát hiện và sửa ba nhóm lỗi trước commit, gồm đảo thứ tự cột/bảng, hướng OCR trên trang xoay và cấp phát set pixel lớn. Đặt form trước source và kiểm tra pixel/rollback giữ an toàn graphics state. Ma trận sidecar được mô tả riêng, không dùng nhầm tọa độ top-left với PDF bottom-left.

Artifact QA ở `/tmp/mediakit-g3-http-verified` và bộ mẫu tự sinh `/tmp/mediakit-g3-fixtures`. Các bài test tự dựng mẫu nên không phụ thuộc tồn tại các thư mục tạm đó. JSON checks giữ hash mã thực kiểm chứng. Bộ hiện tại là tổng hợp và local, chưa có nghiệm thu tài liệu thật độc lập, tải VPS hoặc SLA p95. Chưa bật production, push hay deploy.
