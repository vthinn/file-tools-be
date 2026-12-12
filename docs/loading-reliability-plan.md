# Kế hoạch cải thiện loading MediaKit

Ngày lập 12/12/2026. Phạm vi gồm frontend và backend trên local. Bắt đầu với Tải video YouTube, sau đó áp dụng cho các công cụ dùng worker và các công cụ chạy trong trình duyệt.

## 1. Hiện trạng cần xử lý

- **Tải video YouTube.** Sau khi bấm, trang khóa nút gửi nhưng chỉ hiện trạng thái khi API trả job. Worker có thể mất thời gian lấy nguồn, ghép hình tiếng hoặc đổi codec trong cùng trạng thái đang chạy. UI hiện có một nhãn chung cho cả quá trình. Khi nhấn tải, trình duyệt tiếp quản bằng form POST. UI có thể báo đã giao yêu cầu cho trình duyệt, còn tiến trình tải thuộc trình quản lý tải xuống của trình duyệt.
- **Công cụ dùng worker.** Video, PDF phía server, OCR và Office có polling riêng. Các trang đang dùng khoảng 1,1–1,5 giây giữa những lần hỏi trạng thái. Cần rà từng đường thoát khi request chậm, lỗi mạng, người dùng rời trang, hủy hoặc job hết hạn. Một số công cụ tạo Blob từ toàn bộ phản hồi trước khi mở lượt tải.
- **Hiển thị tiến trình.** `ToolWorkspace` hiện cấp giá trị cho thanh tiến trình cả khi chưa có số phần trăm. Worker video có thể báo tiến trình mã hóa, còn các mốc OCR hiện tại thưa và mang tính giai đoạn. Các bước thiếu số liệu nên dùng thanh chạy vô định và nhãn cụ thể.

Các điểm trên là quan sát từ mã. Slice LOAD-01 ghi lại đường tái hiện lỗi xảy ra trên trình duyệt và API trước khi phân loại nguyên nhân từng ca.

## 2. Trạng thái người dùng cần thấy

| Trạng thái | Nội dung và hành vi |
|---|---|
| Đang gửi yêu cầu | Hiện ngay sau khi bấm. Khóa nút gửi và giữ nguyên tệp/link đã chọn. |
| Đang tải tệp lên | Dùng phần trăm khi đo được số byte đã gửi và biết tổng dung lượng. Dùng thanh vô định khi thiếu số liệu. |
| Đang chờ lượt | Job đã được nhận. Hiện nhãn chờ và nút hủy ở công cụ hỗ trợ hủy. |
| Đang lấy video / Đang ghép và chuẩn hóa MP4 | Hiện theo công đoạn worker thực sự đang làm. Nếu có phần trăm, ghi rõ phần trăm của công đoạn hiện tại. |
| Đang xử lý | Hiện tên tác vụ như nén, OCR, chuyển đổi hoặc ghép PDF. Hiện phần trăm khi có dữ liệu tương ứng. |
| Mất kết nối, đang thử lại | Giữ job và trạng thái gần nhất. Tự hỏi lại sau khi mạng phục hồi. |
| Đang hủy / Đã hủy | Khóa nút hủy trong lúc chờ phản hồi. Nếu job vừa hoàn tất, đồng bộ lại kết quả từ API. |
| Sẵn sàng tải | Hiện nút tải và thời hạn kết quả. Với download native, dùng nhãn ngắn khi gửi lượt tải, trình duyệt hiển thị tiến trình tải tệp. |
| Thất bại / Hết hạn | Dừng loading. Hiện nguyên nhân và hành động rõ ràng như thử lại hoặc tạo kết quả mới. |

## 3. Sprint 1 · Sửa luồng YouTube trước

| Slice | Việc thực hiện | Tiêu chí hoàn thành |
|---|---|---|
| **LOAD-01 · FE + BE** | Tái hiện với một link YouTube đã biết tải được. Ghi thời điểm bấm, API nhận job, worker bắt đầu lấy nguồn, sẵn sàng tải và trình duyệt nhận kết quả. Thử thêm nguồn lỗi và mạng chậm. | Có các bước tái hiện, khung thời gian và trạng thái mong đợi cho từng lỗi. Phân biệt được UI không phản hồi, request chậm và worker đang làm việc. |
| **LOAD-02 · BE** | Cho job YouTube báo công đoạn lấy nguồn và ghép/chuẩn hóa MP4 qua BullMQ. Giữ các trường API hiện tại và bổ sung trường công đoạn tùy chọn. Chỉ báo phần trăm khi nguồn có tổng lượng đáng tin cậy. Chốt trạng thái thành công sau khi tệp MP4 vượt kiểm tra codec. | API phân biệt được chờ, lấy nguồn, xử lý MP4 và hoàn tất. Job cũ hoặc worker chưa có công đoạn mới vẫn đọc được. Hủy và hết hạn giải phóng tiến trình con. |
| **LOAD-03 · FE** | Hiện trạng thái ngay khi bấm Lấy video MP4, rồi chuyển theo tín hiệu API. Thêm khóa chống gửi trùng, giới hạn thời gian cho từng lần poll và tăng khoảng chờ khi mất mạng. Bảo toàn phiên và mã job khi thử lại lỗi kết nối. | Bấm liên tiếp chỉ tạo một job. Ngắt mạng rồi kết nối lại vẫn theo dõi đúng job. Đổi Việt–Anh vẫn giữ link, công đoạn và tiến trình. |
| **LOAD-04 · FE + BE** | Làm rõ bước tải kết quả. Giữ download native cho MP4 lớn. Xử lý nút tải khi job hết hạn hoặc lỗi truy cập, và phân biệt “đã yêu cầu tải” với “đã lưu xong”. | Link mẫu tạo được MP4 có hình và tiếng. Trình duyệt bắt đầu tải tệp trên 250 MB. Hủy và hết hạn kết thúc loading, lượt tải không hợp lệ có thông báo phù hợp. |

## 4. Sprint 2 · Dùng chung hành vi cho các công cụ có worker

| Slice | Việc thực hiện | Tiêu chí hoàn thành |
|---|---|---|
| **LOAD-05 · FE** | Chuẩn hóa component trạng thái và luồng polling dùng chung sau khi YouTube ổn định. Đồng bộ theo một request đang chờ, hủy poll khi đổi/rời công cụ, bỏ phản hồi đã cũ, dừng polling khi job kết thúc. | Mock API chậm, lỗi mạng, lỗi phiên, quota và hết hạn. UI không gửi trùng request hoặc kẹt loading. Kiểm tra loading vô định, nhãn hỗ trợ đọc màn hình và nhãn Việt–Anh. |
| **LOAD-06 · BE** | Kiểm tra các worker Video, PDF, OCR, Word và Office. Ánh xạ công đoạn hoặc phần trăm thật theo khả năng mỗi công cụ. Thống nhất trạng thái lỗi, hủy và hết hạn trên API. | Job có phần trăm hiển thị đúng theo dữ liệu worker. Job có mốc thô hoặc thiếu dữ liệu hiển thị đúng công đoạn. Client hiện tại vẫn đọc được phản hồi. |
| **LOAD-07 · FE + BE** | Áp dụng lần lượt cho nén/cắt video, nén/bảo vệ PDF, Office rồi OCR. Kiểm tra cả tải Blob ở công cụ hiện tại và tải native cho đầu ra lớn khi cần. | Mỗi nhóm đạt ca thành công, lỗi, mất mạng, hết hạn và hủy nếu công cụ hỗ trợ. Tệp đầu ra mở được và UI trở về trạng thái cho phép thao tác tiếp. |

## 5. Sprint 3 · Công cụ chạy trong trình duyệt và hồi quy

| Slice | Việc thực hiện | Tiêu chí hoàn thành |
|---|---|---|
| **LOAD-08 · FE** | Rà Ghép/Tách PDF, đóng dấu và chuyển đổi ảnh. Hiện loading trước bước đọc hoặc xuất tệp. Ca xử lý nặng chặn giao diện sẽ được đo và chuyển sang Web Worker nếu cần. | UI phản hồi ngay, giữ được thông tin tệp, hiển thị công đoạn hoặc số trang đã xử lý nếu đo được. Ca lỗi đưa UI về trạng thái có thể thao tác lại. |
| **LOAD-09 · FE + BE** | Chạy lại các test UI, API và worker trên local. Ghi riêng lỗi giao diện, lỗi kết nối và lỗi xử lý bằng mã lỗi hoặc mốc thời gian của job. | Desktop, mobile và hai ngôn ngữ đều đạt. Qua tình huống tệp/link lỗi, mạng chậm, nhiều tab, hết quota, hủy, tải lớn và hết hạn. |

## 6. Cách kiểm thử local

- Dùng Playwright chặn và trì hoãn phản hồi nhận job, sau đó mô phỏng mất mạng hoặc phản hồi đến muộn. Xác nhận nhãn xuất hiện ngay sau lần bấm và trạng thái kết thúc không bị phản hồi cũ ghi đè.
- Chạy ca thực với `tests/youtube-download.mjs`, `tests/video-regression.mjs`, `tests/workspace-regression.mjs` và `tests/locale-workspace.mjs` ở repo frontend. Dùng link video có sẵn để xác minh đầu ra MP4 và thêm fixture PDF, Office, OCR theo bộ test hiện tại.
- Dùng stack Docker local với worker và Redis thật để xác nhận trạng thái chờ, nhiều job, hủy và TTL. Với tệp tải lớn, kiểm tra trình duyệt nhận lượt tải stream và worker dọn tệp tạm sau khi hết hạn.
- Báo cáo per scenario gồm thao tác, kỳ vọng, kết quả, HTTP status và mã lỗi nếu có. Sprint 1 ưu tiên xử lý màn hình im lặng sau khi bấm và vòng loading không thoát.
