# Sprint 4 · Hồi quy video từ liên kết trên local

Dùng stack Docker QA riêng tại API 3180 và frontend 3003. Bật các cấu hình mẫu từ Sprint 1–3, đặt TTL 55 giây và chu kỳ dọn 1 giây. Các nguồn Facebook và TikTok là link mô phỏng ánh xạ tới MP4 được phép.

## Kết quả

- Backend qua 13 test, typecheck và kiểm tra đồng bộ hợp đồng với frontend. Typecheck frontend đạt.
- Chrome qua 8 ca YouTube, Facebook và TikTok, gồm tải YouTube thật, tiến trình, đổi ngôn ngữ, lỗi và hết hạn. Ca riêng trên desktop tải thành công MP4 trực tiếp.
- API tải đúng các cặp link Facebook/TikTok và MP4 trực tiếp. Kiểm tra quyền giữa hai phiên, giữ token với yêu cầu lặp và tải sau TTL trả 410.
- Kiểm thử URL chặn hostname ngoài danh sách, nội dung sai dạng link, địa chỉ localhost, kết quả DNS hỗn hợp và redirect ngoài phạm vi. Ca redirect được kiểm tra ở mức logic. Chưa chạy toàn bộ ma trận giả lập TLS/DNS và kiểm tra kết nối ra ngoài ở cấp mạng.

- Chạy `python3 tests/video_link_lifecycle_local.py` với đúng stack QA. Hai job ở hai queue cùng chiếm quota phiên, job thứ ba trả 429. Hủy job đang chờ và YouTube đang tải trả 202, trạng thái chuyển cancelled và tải trả 409. Khi cố ý tạm dừng worker YouTube trong lúc job đang chạy, worker MP4 vẫn hoàn tất job riêng. Lượt quan sát ban đầu không bắt được mốc MP4 hoàn tất trong lúc YouTube vẫn chạy tự nhiên, nên kết quả này chỉ xác nhận khả năng tiến triển độc lập khi một worker bị giữ lại.

## Benchmark

Chạy `python3 -u tests/video_link_benchmark.py`. Mỗi nguồn chạy ba lượt. Tính trung vị thời gian từ lúc gửi API đến trạng thái sẵn sàng, sau đó đo riêng thời gian đọc toàn bộ tệp từ backend. API được đọc trạng thái mỗi 100 ms nên thời điểm quan sát có độ trễ lấy mẫu.

| Nguồn | Dung lượng | Đến sẵn sàng | Byte đầu quan sát được | Tải kết quả qua API |
|---|---:|---:|---:|---:|
| MP4 trực tiếp | 4,37 MB | 0,677 s | 0,237 s | 0,021 s |
| Alias Facebook | 4,37 MB | 1,358 s | 0,228 s | 0,017 s |
| Link TikTok rút gọn | 4,37 MB | 1,186 s | 0,229 s | 0,016 s |
| YouTube | 269,23 MB | 8,957 s | 3,125 s | 1,009 s |

Ba nguồn đầu dùng cùng MP4 Sintel. Hai luồng qua danh mục mạng xã hội có thêm bước kiểm tra giải mã trước khi công bố tệp. YouTube dùng clip có kích thước khác. Số liệu đo trên máy local, có lưu lượng hồi quy song song trong một phần phiên đo. Các số này không xác định chi phí riêng của từng công đoạn, và chưa có phép đo đối chứng cùng điều kiện trước thay đổi.

## Phạm vi còn mở

Nguồn Facebook và TikTok thật, sandbox mạng đầy đủ, đo CPU/RAM/đĩa và kiểm thử gián đoạn worker hoặc hồi phục lỗi kết nối vẫn cần nghiệm thu riêng. Chưa có kết luận sẵn sàng phát hành.
