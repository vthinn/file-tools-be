# G4 · PDF sang Word chỉnh sửa được

G4 bổ sung converter `smart-v1` sau cờ `DOCX_SMART_ENABLED=0`. API chỉ gắn marker cho job mới khi bật cờ. Job cũ tiếp tục converter cũ, cùng giới hạn 30 MB và 15 trang. Không đổi phiên, quota hay thời hạn tải.

## Phạm vi đã triển khai

Trang native được chia dòng theo khoảng trống giữa cột, đọc hết cột trái trước cột phải trong các mẫu đã kiểm chứng. Tiêu đề được phân cấp Heading 1–3 theo nhóm cỡ chữ tương đối với body. Danh sách được xuất thành kiểu List Number hoặc List Bullet của Word. Bảng có lưới đều trở thành bảng Word thực sự.

Ảnh và vùng bảng gộp chưa thể tái dựng an toàn được giữ thành ảnh vùng, loại chữ trong vùng đó khỏi luồng đoạn văn để tránh lặp. Văn bản quanh ảnh vẫn sửa được. Trang xoay, font lỗi hoặc ảnh toàn trang kèm lớp chữ dùng fallback cả trang. Với lớp OCR cũ còn đọc được, phiên bản này vẫn có thể giữ cả trang thành ảnh để bảo toàn đồ họa, chưa tối ưu khả năng chỉnh sửa nhóm đó. Đây là bảo toàn nội dung, không đảm bảo giữ mọi thành phần đều sửa được.

Scan rõ không có lớp chữ được thử Tesseract tiếng Việt/Anh để xuất đoạn văn. Nếu không nhận được chữ thì giữ ảnh và đánh dấu cần đối chiếu. G4 hiện chưa gọi pipeline G3 hoặc trích lại chữ trong ảnh bảng hỗn hợp. Với ảnh bảng, vùng được giữ nguyên dạng ảnh theo quyết định C, không quảng bá như bảng chỉnh sửa được. G5 phụ trách mở rộng nhận diện bảng.

Metadata mới gồm `fallbackPages` và `reviewPages`, là các mảng số trang không chứa nội dung tài liệu. FE chỉ thêm thông tin kết quả Việt/Anh, không có lựa chọn mới.

## Kiểm chứng Python

`tests/pdf_docx_smart_test.py` có bốn bài kiểm tra thực tế trong Docker benchmark, mạng tắt. Các bài này kiểm tra đọc hai cột theo thứ tự, giữ dấu tiếng Việt và khoảng trắng, bảng 12 ô có thể mở/sửa/lưu rồi mở lại, scan rõ tạo đoạn văn chỉnh sửa được, ảnh bảng hỗn hợp vẫn giữ tiêu đề native chỉnh sửa được, bảng gộp giữ vùng ảnh, các style Heading 1–3 và danh sách Word thực sự. Kết quả đạt trong lần chạy cuối 1,75 giây.

Các kết quả này giới hạn trên mẫu tổng hợp. Chưa dùng điểm này để khẳng định độ chính xác trên tài liệu thật, giữ hình thức hoàn toàn như PDF hoặc tương thích đầy đủ Microsoft Word. Thử qua API, trình duyệt và LibreOffice, khi thực hiện, cần được ghi bổ sung với môi trường cụ thể trước khi phát hành.

Chưa tăng giới hạn, bật mặc định, push hay deploy. Xem kế hoạch chính cho các quyết định đã chốt và điều kiện phát hành.

## Bằng chứng tích hợp cuối

Typecheck và build FE/BE đạt. Chrome Việt/Anh với API, Redis và worker thật đạt sau bản sửa ghép đoạn văn cuối. Hash smart.py, convert.py và worker.ts trong image khớp checkout. LibreOffice mở bản DOCX đã sửa tiêu đề và ô bảng, xuất PDF, Poppler đọc lại xác nhận EditedTitleG4 và EditedCellG4. Artifact ở /tmp/mediakit-g4-office. Worker dùng process group để dừng cả cây tiến trình khi quá deadline và kiểm tra các mảng số trang. Review độc lập cuối không còn blocker đã tái hiện. Chưa kiểm chứng Microsoft Word hoặc tài liệu thật độc lập.
