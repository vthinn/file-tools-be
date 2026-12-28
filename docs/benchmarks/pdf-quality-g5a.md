# G5a · PDF sang Excel với bảng có viền, không viền và scan

G5a thêm converter native `smart-v1` sau cờ `XLSX_SMART_ENABLED=0`. Chỉ job native mới được gắn marker khi cờ bật. Job cũ và chế độ scan tiếp tục đường hiện có. Worker dùng marker đã lưu, không tự nâng cấp job theo môi trường lúc chạy. Scan vẫn cần `SCAN_XLSX_ENABLED` và queue riêng, chế độ native không tự gọi OCR.

## Phạm vi

Bảng có đường kẻ là đường ưu tiên. Vùng bảng đã phát hiện được loại khỏi phép căn chữ để tránh xuất hai lần. Với bảng không viền, G5a nhận nhóm có header, ít nhất hai hàng dữ liệu, số cột và điểm bắt đầu cột ổn định, đồng thời có ít nhất một cột dữ liệu dạng số rõ. Đây là phạm vi có chủ đích, chưa hỗ trợ mọi bảng toàn chữ hoặc bố cục tự do.

Bảng nghi có hàng thiếu ô hoặc căn cột không nhất quán bị từ chối toàn nhóm. Không xuất một phần đầu bảng rồi bỏ hàng cuối. Khi tài liệu còn bảng khác xuất được, nhóm nghi ngờ được tính vào `skipped`. Chữ lỗi rõ như ký tự thay thế, CID lặp hoặc mapping gần toàn dấu được đánh dấu bằng bộ đánh giá G1 và không xuất như dữ liệu tin cậy.

Giữ chuỗi cho mọi ô, gồm mã số 0 đầu, số điện thoại, số tiền và chuỗi giống công thức. Không đổi kiểu, nối bảng, tự gộp ô hoặc suy đoán nội dung thiếu. Sheet Nguồn giữ số trang gốc và thứ tự bảng. G5b/G5c sẽ xử lý các bước cấu trúc và kiểu sau.

Scan dùng lưới OpenCV và Tesseract hiện có. Cột, hàng và giá trị được kiểm chứng trên mẫu scan rõ. Scan không viền hoặc không có lưới chắc vẫn bị từ chối, ô OCR độ tin cậy thấp vẫn được đánh dấu theo cơ chế Cần rà soát hiện có.

## Kiểm chứng backend

Sáu test Python thực chạy Docker 2 CPU, 768 MiB, mạng tắt đạt. Các ca gồm đúng đủ 12/12 ô của bảng native có viền, native không viền và scan; giữ mã `0012`; mở, sửa rồi lưu/mở lại XLSX; chuỗi `=1+1` là dữ liệu không thực thi; phạm vi trang 2 giữ provenance 2; SHA nguồn không đổi; loại đoạn hai cột, font hỏng, bảng gộp; từ chối hàng ragged thay vì cắt cụt; bảng tốt không che việc bỏ qua vùng nghi ngờ khác.

Hai test Node cho marker/default-off/legacy, whitelist và giới hạn metadata đạt. Typecheck backend và diff-check đạt. Worker dừng cả process group khi quá deadline, giữ thời gian 90 giây native và 160 giây scan, cùng quota, TTL và dọn attempt. Metadata mới `borderlessTables` không chứa chữ tài liệu và không vượt tổng bảng.

Kết quả trên mẫu tổng hợp chưa thay thế tài liệu thật độc lập, tải VPS hoặc đảm bảo mọi bảng đều đọc chính xác. Cờ vẫn mặc định tắt. Chưa tăng giới hạn hay triển khai G5b/G5c. Bằng chứng API/Chrome và mở lại bằng ứng dụng Office được bổ sung bởi bước tích hợp trước commit.

## Kiểm chứng tích hợp cuối

Chrome thật với API, Redis, native worker và scan worker đã đạt cả năm ca có viền, không viền, scan, dữ liệu cần bảo toàn và giao diện tiếng Anh. Toàn bộ 12 ô và kiểu chuỗi được đối chiếu, không có công thức thực thi. Hash worker cuối khớp checkout, contract XLSX hai repo khớp. Typecheck/build FE/BE đạt. LibreOffice Calc mở bản XLSX không viền đã sửa ô, lưu lại XLSX, openpyxl xác nhận mã 0012, ô EditedG5a và literal =1+1 vẫn là chuỗi. Artifact /tmp/mediakit-g5a-office. Review độc lập không còn blocker đã xác nhận. Chưa xác minh Microsoft Excel hoặc tài liệu thật độc lập.
