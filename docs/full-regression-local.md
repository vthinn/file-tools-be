# Hồi quy hai repo trên Docker local

Chạy qua Caddy tại cổng 3185 cho công cụ, 3187 cho vòng đời job và 3183 cho mã mời. Stack vòng đời có TTL 15 giây và quét dọn mỗi giây. Stack công cụ bật các preset thử nghiệm để kiểm chứng riêng, gồm nén mạnh, OCR bảng scan và PPTX chỉnh sửa. Không tác động VPS.

| Nhóm | Kết quả |
|---|---|
| Frontend | Chrome kiểm tra gộp/tách đúng thứ tự và trang chọn, PDF ↔ JPG/PNG, ZIP và giới hạn ảnh, chữ ký/watermark/số trang trên trang xoay. |
| Office và video | Word/PPTX/Excel → PDF, cắt MP4, hai preset nén, thời lượng và nội dung đầu ra đạt. |
| PDF server | Nén giữ chất lượng, nén mạnh, AES-256, đúng/sai mật khẩu, quyền tải đạt. |
| OCR và PDF → Office | OCR ảnh/PDF, PPTX hai chế độ, DOCX chỉnh sửa, XLSX có lớp chữ và XLSX scan đạt bộ mẫu tiếng Việt. |
| Mã mời | Đổi đồng thời, hết hạn, thu hồi, khôi phục phiên và nhập Redis lặp trên PostgreSQL đạt. |
| Quota và đồng thời | Hai slot chung giữa các hàng đợi, lượt gửi thứ 13 bị chặn, mở lại slot sau khi job hoàn tất. Video đang encode được hủy trong khi Word vẫn hoàn thành. |
| Tải và dọn tệp | Phiên khác nhận 404 khi dò trạng thái/tải. Sau TTL, chín hàng đợi được kiểm tra trả 410 và thư mục job biến mất khỏi volume. |
| Tính tương thích mã nguồn | Hai repo qua TypeScript và hợp đồng dùng chung khớp. |

Các bài vòng đời có thể chạy lại trên stack QA:

```sh
COMPOSE_PROJECT_NAME=xuong-tep-beta-qa-full JOB_TTL_SECONDS=15 python tests/beta_jobs.py http://127.0.0.1:3187
COMPOSE_PROJECT_NAME=xuong-tep-beta-qa-full JOB_TTL_SECONDS=15 python tests/cross_queue_regression.py http://127.0.0.1:3187 /tmp/full-reg
```

Bài thứ hai dùng tệp mẫu từ các bài kiểm thử chức năng trong các thư mục con tương ứng tên script. Tập thử là hồi quy local, chưa bao gồm benchmark tải p95, Safari/iPhone thật, xác minh bằng Microsoft Office desktop, kiểm toán log toàn diện hoặc chủ động ngắt tiến trình worker đang chạy để đo retry. Các mục mở beta và xác minh trên VPS vẫn chờ.
