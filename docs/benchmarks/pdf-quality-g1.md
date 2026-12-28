# G1 · Bộ phân tích PDF dùng chung

**Trạng thái · Đã xử lý ca dấu ảnh, kiểm chứng hồi quy tổng hợp đạt** · 24/12/2026.

Giữ 11 quyết định đã chốt. Python tự phát triển, Tesseract vẫn là OCR duy nhất, không đưa Firecrawl vào production. G1 chỉ quan sát và đề nghị xử lý, chưa gọi OCR, chỉnh tài liệu hoặc thay đường chuyển đổi của job. Giới hạn upload, quota và TTL hiện hành giữ nguyên.

## Thay đổi

[Thư viện và hợp đồng](../../src/features/pdf_analysis/README.md) tách cấu hình, dữ liệu, chất lượng chữ, hình học, dấu hiệu chữ trong ảnh, phân loại và đề nghị OCR. Có thể nhận trang pdfplumber đã mở, tránh mở lại cho bước quan sát. Cờ `PDF_ANALYSIS_ENABLED` mặc định tắt, hoặc dùng `enabled=True` trong QA. Đường tắt trả về trước khi import parser và mở tệp.

Chất lượng chữ xét Unicode, ký tự thay thế, tỷ lệ chữ/số và placeholder CID lặp. Lớp OCR ẩn tốt không tự động bị nhận dạng lại. Vùng ảnh được so với chữ gốc theo hai chiều và trục đọc, probe hình học ở 0°/90° có chuyển khung ngược lại. Không có từ điển sửa chữ hoặc đoán số.

Khung tọa độ hiển thị dùng gốc trái trên sau rotation và CropBox của pdfplumber. Có ma trận thuận/ngược cho khung trang, pixel ảnh cắt, xoay và deskew. Bộ test kiểm tra vị trí màu trong ảnh render ở 0°, 90°, 180°, 270° cùng CropBox và phép biến đổi affine. G1 chưa tái dựng thứ tự đọc hoặc cấu trúc bảng, các bước này thuộc G3–G6.

Docker đóng gói thư viện vào OCR, DOCX, XLSX, XLSX scan và PPTX chỉnh sửa. OCR QA có môi trường riêng `/opt/pdf-analysis`, system Python chạy OCR hiện tại không đổi. Chế độ PPTX ảnh độc lập. Các image đều không cài Firecrawl. Không sửa API, worker TypeScript hoặc frontend.

## Bằng chứng

- 26 test G1 đạt, gồm cờ tắt không mở tệp, tái sử dụng trang, scan, ảnh minh họa, lớp chữ tốt, font lỗi, ảnh có native title, ảnh thiếu lớp chữ một cột, lớp chữ thiếu một phần khi xoay cả bốn góc, CID placeholder, dấu chữ ngắn, khung màu không chữ và tiêu đề màu phủ thân bài đen.
- 17 test G0 vẫn đạt. Cả hai bộ chạy Docker, mạng tắt, 2 CPU, 768 MiB.
- Sáu target Docker đã build. Năm môi trường phân tích import được module thật, cờ tắt không nạp parser, không có Firecrawl. Hash tất cả file Python trong năm image được so với checkout sau bản sửa cuối.
- Sáu converter cũ đã chạy thành công trên mẫu `ruled.pdf` trong image mới. Đây là smoke đầu ra, chưa thay thế hồi quy API hoặc bộ Office đầy đủ.
- Review độc lập đã tìm thấy lỗi đối chiếu chỉ theo Y, scan xoay và CID, sau đó tìm thêm ca xoay kết hợp lớp chữ thiếu. Đã có test đỏ tái hiện và sửa trục đối chiếu. Bộ test đạt sau sửa. Bản sửa cuối được agent chính tự rà lại, reviewer không hoàn tất một lượt review độc lập mới do giới hạn phiên.

## Đo trên bộ G0

Chạy [g1.py](../../tests/pdf_quality_benchmark/g1.py) với checksum của bộ G0. Mỗi tài liệu một lượt làm nóng và ba lượt đo. Chốt cùng hash mã và cấu hình trước khi mở holdout. Không thay thuật toán sau kết quả holdout này.

| Bộ mẫu | Tài liệu | Trang cần OCR theo đáp án | Đề nghị đúng | Đề nghị thừa | Bỏ sót |
|---|---:|---:|---:|---:|---:|
| Dev | 12 | 4 | 4 | 0 | 0 |
| Holdout | 8 | 3 | 3 | 0 | 0 |

Dev nhận ra scan rõ, scan bóng, ảnh bảng cùng trang có chữ và ToUnicode hỏng. Giữ lớp OCR tốt, các trang native và ảnh minh họa. Holdout nhận ra scan suy giảm và phụ lục scan, giữ trang trống, chữ xoay, danh sách và bảng native.

Ca `stamp_overlap` đã được xử lý sau khi thêm mẫu phát triển độc lập cho chữ ngắn trên dấu và khung màu không chữ. Tách bằng chứng mực màu khỏi chữ đen, giữ cả hai kênh và hướng riêng. Kiểm tra độ chồng ngang/dọc tránh coi hai dòng gần nhau là một. Review độc lập bổ sung ca tiêu đề màu có lớp chữ nhưng thân bài đen chưa có chữ. Các ca này đều đạt. Holdout đã từng được quan sát nên phép đo lại là hồi quy, chưa thay thế tập nghiệm thu độc lập mới. [Bản đo ban đầu](pdf-quality-g1-initial-results.json) được giữ để truy vết.

[Số đo chi tiết và hash mã](pdf-quality-g1-results.json). Artifact QA tại `/tmp/mediakit-g1-results`, smoke đóng gói tại `/tmp/mediakit-g1-packaging`. Những phép đo này chỉ xét đề nghị OCR, không khẳng định chữ OCR đúng, bảng đúng hoặc tài liệu xuất ra tốt hơn. Các kết quả G0 về thứ tự đọc và bảng vẫn là mốc để triển khai các bộ xuất sau này.

## Giới hạn và tiếp tục

Probe là heuristic hình học, ảnh chụp, biểu đồ, chữ ít và encoding sai nhưng vẫn toàn chữ có thể chưa phân biệt đúng. Deadline là hợp tác giữa bước xử lý, không ngắt lời gọi parser đang kẹt. Khi tích hợp phải giữ watchdog ngoài tiến trình và cgroup. Summary có số trang giới hạn nhưng có thể vượt stdout hiện tại của worker, G2 cần envelope nhỏ hoặc sidecar cục bộ.

Bộ G0 vẫn tổng hợp, chưa có tài liệu thật được phép dùng, dữ liệu API/queue và tải VPS. G1 đã có thư viện, đóng gói và kết quả đo để tiếp tục phát triển, nhưng chưa đủ điều kiện bật mặc định hoặc cam kết chất lượng ngoài nhóm đã thử. G2 chưa triển khai, chưa tăng giới hạn, push hoặc deploy. Người dùng đã cho phép commit phần G0/G1 sau kiểm chứng, trên nhánh `feat/pdf-analysis-g1` ở cả hai repo. Bản sửa dấu ảnh đã được review độc lập, bổ sung test và chạy lại toàn bộ bộ kiểm tra.
