# PDF/OCR · Cổng phát hành sau G8

Ngày 27/12/2026. Đây là bàn giao vận hành, không phải lệnh bật production. Kế hoạch chuẩn và 11 quyết định giữ tại [mediakit-pdf-office-upgrade.md](mediakit-pdf-office-upgrade.md); bằng chứng mới ở [báo cáo G8](../benchmarks/pdf-quality-g8.md).

| Khả năng | Cờ cho job mới | Kết luận local và phần cần bảo toàn |
|---|---|---|
| OCR theo trang | `OCR_PAGE_ROUTING_ENABLED` | Mẫu chuẩn, lớp chữ tốt và ca thứ tự ngôn ngữ đã hồi quy; giữ bản gốc nơi thiếu bằng chứng. |
| OCR theo vùng | Cờ trang + `OCR_REGION_ROUTING_ENABLED` | Lớp chữ vô hình, vị trí, loại trùng và pixel guard đã đo; không nhận dạng mọi hình minh họa. |
| Word | `DOCX_SMART_ENABLED` | Văn bản/bảng native sửa được; vùng khó giữ ảnh. |
| Excel bảng | `XLSX_SMART_ENABLED` | Native có viền/căn cột rõ; scan vẫn là công cụ riêng. |
| Excel cấu trúc | Cờ bảng + `XLSX_STRUCTURE_ENABLED` | Lưới/gộp hình chữ nhật đủ tin cậy, nhiều dòng; không suy đoán gộp từ khoảng trắng. |
| Excel nối và kiểu | Hai cờ trước + `XLSX_DATA_ENABLED` | Chỉ nối khi ngữ cảnh/biên/tiêu đề/kiểu khớp; lưu chuỗi trước đổi kiểu và trang nguồn. |
| PPTX đối tượng | `EDITABLE_PPTX_ENABLED` + `PPTX_SMART_ENABLED` | Textbox/bảng/hình đơn giản; scan/vùng phức tạp giữ ảnh, chưa OCR thành đối tượng. Chế độ ảnh độc lập. |
| Ngân sách tài nguyên | `PDF_RESOURCE_LIMITS_ENABLED` | Snapshot riêng `resource-v1`, streaming upload, giới hạn chỉ hạ; không nâng trần dựa trên số đo local. |

## Trước một đợt bật có kiểm soát

1. Dùng đúng commit/image đã kiểm chứng; đối chiếu hash helper và executable Tesseract wrapper có quyền chạy. Giữ Tesseract `vie`, `eng`, `osd` hiện có; không đổi engine/provider.
2. Đo trên cấu hình tương đương VPS: cgroup RAM/CPU, đĩa tạm, concurrency chéo video/Office, peak qua save, thời gian chờ/chạy và OOM. Giữ trần hiện tại và quota 2 active/12 lượt mỗi giờ/TTL 3.600 giây cho đến khi bằng chứng cho phép khác.
3. Bổ sung tài liệu thật được phép dùng và tập nghiệm thu độc lập mới. Tập tổng hợp đã xem không còn là holdout mù. Xác minh trường hợp Office cần Microsoft Word/Excel/PowerPoint nếu phải cam kết hỗ trợ các ứng dụng đó.
4. Thử API v1, quyền phiên, job cũ, FE cũ/BE mới và ngược lại, lỗi/expiry/download, tiếng Việt/Anh và mobile ở cùng image cuối. Không coi việc chỉ mở được ZIP là kiểm chứng dữ liệu.
5. Người có quyền phát hành chỉ định môi trường, phạm vi và khả năng được mở. Mở từng khả năng đã đủ điều kiện; giữ các cờ phụ thuộc nhất quán. Không chạy hai pipeline nặng song song trên mọi tài liệu thật.

## Khi phát hiện sai dữ liệu hoặc quá ngân sách

1. Tắt cờ nhỏ nhất của khả năng bị ảnh hưởng và các cờ phụ thuộc để **job mới** dùng phiên bản cũ. Hạ cấu hình byte/trang/ô/timeout nếu cần, không tăng timeout để che nghẽn.
2. Job đã nhận giữ `processingVersion` và `resourcePolicy` đã lưu. Giữ worker mới hỗ trợ các marker này; chưa hạ image khi còn job đang chờ/chạy cần code mới. Cờ tắt không được dùng để diễn giải lại marker cũ.
3. Nếu đầu ra có nguy cơ sai, dừng nhận/chạy job bị ảnh hưởng có kiểm soát. Kiểm tra không phát hành tệp dở, xóa attempt sau lỗi, quyền tải, hủy OCR và TTL. Không sửa dữ liệu người dùng hoặc tự tái chạy để đoán giá trị.
4. Đối chiếu lại corpus bắt buộc và nguồn được phép; ghi số mất/trùng/chuyển ảnh, giá trị/kiểu/ô, số trang, thời gian và tài nguyên. Lưu cả lần thất bại, không chỉ rerun thành công.
5. Chỉ đề xuất bật lại sau review bằng chứng. Push/merge/deploy là quyền riêng, không được cấp bởi việc G8 local đã đạt.

Sửa thứ tự ngôn ngữ G8 là bugfix của lệnh OCRmyPDF/Tesseract, giữ cách chọn pipeline và contract legacy. Khi quay image cũ, lưu ý ca mất dấu do thứ tự `vie+eng` có thể xuất hiện lại; không coi image cũ là phương án chất lượng tương đương đã chứng minh.
