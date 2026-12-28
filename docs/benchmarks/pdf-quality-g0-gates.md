# Tiêu chí chất lượng sau G0

Phiên bản 1, ngày 24/12/2026. Đây là tiêu chí kỹ thuật đề xuất từ quyết định bảo toàn dữ liệu và kết quả dev G0. Cố định trước khi phát triển G1–G7, không phải ngưỡng confidence đã được huấn luyện. Baseline hiện tại chưa đạt toàn bộ tiêu chí này. Không dùng các giá trị dưới đây làm bộ phân loại production.

| Nhóm | Điều kiện đánh giá ở mốc liên quan |
|---|---|
| Nguồn còn tốt | Không thay đổi chuỗi gốc trên mẫu chữ điện tử, giữ 100% mã, số tiền và dấu. Mẫu lớp OCR tốt không bị OCR lại chỉ vì lớp chữ vô hình. |
| Định tuyến G1–G3 | Không bỏ sót trang scan, vùng bảng scan hoặc trang font hỏng trong bộ bắt buộc. Trang trắng và hình minh họa không được tạo chữ giả. Không ghép trùng đoạn tại cùng tọa độ. |
| Chữ scan G2–G3 | Trên nhóm dev scan rõ, CER không quá 2%. Trên nhóm suy giảm/bóng, CER không quá 5%. Các mức này là mục tiêu ban đầu, cần báo riêng kết quả nhóm holdout và tài liệu thật. Không vượt giới hạn bằng việc sửa đoán mã hoặc chữ số. |
| Word G4 | Trên mẫu bắt buộc, thứ tự cột, đoạn và danh sách đúng đáp án, bảng có viền giữ 12/12 ô. Vùng giữ ảnh phải chứa đủ nội dung nguồn, không xuất đồng thời ảnh chữ và chữ trùng. Không giảm nội dung sửa được trên nhóm đã hỗ trợ. |
| Excel G5 | Bảng dev có viền, không viền và bảng scan rõ phải đạt đúng 12/12 ô cả giá trị và vị trí. Mẫu gộp phải đúng vùng gộp và nhiều dòng. Cặp bảng độc lập không bị nối. Mã, số dài và công thức giả giữ chuỗi. Nối bảng không mất hàng hoặc lặp tiêu đề. |
| PPTX G6 | Đúng số và thứ tự slide, sửa và lưu lại được đối tượng đủ tin cậy. Chế độ ảnh không giảm chất lượng so với baseline cùng mẫu, không mất ảnh hoặc sai tỷ lệ. Không dùng một điểm MAE thấp để bỏ qua mất chữ, cần xem thêm Ink IoU và render bằng Office. |
| Vận hành G7 | Không OOM, hết hạn hoặc vượt trần cấu hình trên tập được nhận. Giữ quyền, quota và dọn tệp. Mốc 768 MiB ở G0 là trần thí nghiệm cho cả container. Chưa có p95 production và chưa xác lập hệ số chậm cho tính năng mới, đo tải API/queue trước khi tăng trần. |

Chấm đầy đủ mọi mẫu bắt buộc, giữ lần từ chối hoặc lỗi trong mẫu số. Báo riêng tỷ lệ đủ điều kiện và tỷ lệ dùng ảnh, tránh đạt điểm bằng từ chối toàn bộ. Điều chỉnh tiêu chí cần ghi phiên bản, lý do và chạy lại baseline. Các ngưỡng heuristic như mật độ chữ hoặc confidence OCR phải được hiệu chỉnh trên nhóm dev, không dựa vào kết quả nhóm holdout.

Bộ holdout hiện có vẫn là tổng hợp. Chưa có bộ tài liệu thật được phép dùng, nên chưa dùng các kết quả này để đảm bảo độ chính xác ngoài nhóm đã thử hoặc mở mặc định cho người dùng.
