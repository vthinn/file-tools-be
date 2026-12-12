# MediaKit · Thanh tiến trình tải video YouTube

**Mục tiêu** — Sau khi bấm **Lấy video MP4** tại `/video/youtube`, người dùng thấy một thanh tiến trình ngay dưới nút, kèm nhãn như **Đang tải từ YouTube · 42%**. Khi MP4 đã sẵn sàng, thanh đạt **100%** và nút **Tải MP4** xuất hiện. Sau cú bấm này, trình duyệt theo dõi việc lưu tệp xuống máy.

## Vì sao API hiện trả 0%

- Trong backend, `src/features/media/worker.ts` gọi `job.updateProgress(0)` nhưng nhánh YouTube chưa chuyển callback báo tiến trình vào `downloadYoutube`. Tệp `youtube.ts` đặt `stdio: 'ignore'` nên worker bỏ qua toàn bộ tiến trình tải.
- Trong `ffmpeg.ts`, bước chuyển mã ở `prepareYoutubeMp4` truyền callback rỗng và thiếu tham số xuất tiến trình. API `GET /api/video` hiện chỉ chuyển tiếp giá trị số của `job.progress` khi job đang chạy.
- Trong frontend, `src/features/media/youtube-download.tsx` hỏi API mỗi 1,5 giây nhưng chỉ hiển thị nhãn theo `state`.

## Các bước thực hiện

1. **Backend · Đo tiến trình tải.** Trong `youtube.ts`, cấu hình yt-dlp xuất dữ liệu từng dòng bằng `--newline` và `--progress-template`. Đọc mã luồng, số byte đã nhận và tổng byte qua pipe. Lấy danh sách luồng đã chọn cùng dung lượng trước khi tính phần trăm. Bỏ qua dòng hỏng hoặc trùng. Khi tải lại một đoạn, cập nhật số byte của chính luồng đó để tránh cộng hai lần.
2. **Backend · Tính chung hình và tiếng.** Nếu biết tổng dung lượng, tính `floor(100 × tổng byte đã nhận / tổng byte cần tải)`. Ví dụ hình 90 MB và tiếng 10 MB, tải xong hình là 90%, thêm 5 MB tiếng là 95%. Khi thiếu tổng chính xác, dùng ước tính có nhãn “khoảng” nếu đủ dữ liệu cho mọi luồng. Nếu vẫn thiếu, hiện thanh chạy vô định kèm số MB đã tải. Tránh để thanh quay về 0 khi chuyển sang tải tiếng.
3. **Backend · Cập nhật Redis và API.** Truyền callback từ worker qua các bước xử lý. Dùng `job.updateProgress` để lưu công đoạn và số đo cùng nhau, giới hạn khoảng hai lần ghi mỗi giây, ghi ngay khi đổi công đoạn. Trong `src/app/api/video/route.ts`, đọc cả tiến trình dạng số của job cũ và dữ liệu mới. Trả `state`, `stage` và các trường tùy chọn `progress`, `estimated`, `downloadedBytes`. Đồng bộ `VideoStatus` ở hai repo. Ví dụ một lần gọi khi đang tải trả `{"state":"running","stage":"download","progress":42,"expiresAt":…}`.
4. **Backend · Hoàn tất MP4.** Khi ghép hình tiếng hoặc kiểm tra tệp, chuyển sang nhãn **Đang tạo MP4** và thanh vô định. Nếu phải chuyển mã, bật `-progress pipe:1`, dùng callback của `runEncode` và thời lượng video để hiện **Đang chuyển mã · 35%**. Phần trăm thuộc công đoạn ghi trên nhãn. Giới hạn ở 99% khi đang chạy. Chỉ trả 100% khi `state=ready` sau khi kiểm tra tệp thành công.
5. **Frontend · Hiển thị thanh và số.** Dùng lại kiểu thanh `<progress>` của `src/components/tool-workspace.tsx`. Khi gửi yêu cầu, xếp hàng hoặc chưa có số đo, bỏ thuộc tính `value` và hiện nhãn tương ứng. Khi có số đo, cập nhật thanh và chữ từ cùng giá trị API. Giữ nút **Hủy job**. Dừng thanh khi hủy, lỗi hoặc hết hạn. Đổi ngôn ngữ giữ nguyên job và phần trăm. Khi mất mạng, giữ số gần nhất, báo đang kết nối lại và tiếp tục hỏi cùng job.

## Giới hạn xử lý

- Worker dùng chung một thời hạn tối đa 5 phút cho tải, ghép và chuyển mã, hoặc thời gian còn lại của job nếu ngắn hơn.
- Giới hạn nguồn tải và MP4 đầu ra là 500 MB mỗi tệp kết hợp. Worker theo dõi tổng dung lượng thư mục tạm với ngưỡng 1 GB để chừa chỗ cho bước ghép hoặc chuyển mã.

## Kiểm tra đạt yêu cầu trên local

Sau khi sửa, chạy `yarn dev --build` ở backend và `npm run dev` ở frontend. Mở [trang tải YouTube](http://localhost:3000/video/youtube), bật DevTools → Network, lọc `/api/video`, dán [link mẫu](https://www.youtube.com/watch?v=A4njmFNlAfU) và bấm **Lấy video MP4**.

| Ca kiểm tra | Điều kiện đạt |
|---|---|
| Đối chiếu API và UI | Với nguồn có tổng byte và tải đủ lâu, quan sát ít nhất hai giá trị tăng dần trong khoảng 1–99 ở các phản hồi GET cùng job. Sau mỗi phản hồi, số trên thanh khớp với API. Nếu link mẫu tải quá nhanh, dùng dữ liệu mô phỏng có nhịp chậm để kiểm tra các mốc. |
| Tải riêng hình và tiếng | Mô phỏng ví dụ 90 MB + 10 MB ở bước 2. Thanh đi qua 90% rồi 95%, không tụt khi đổi luồng. Khi thiếu tổng byte, UI hiện số MB hoặc phần trăm có nhãn ước tính. |
| Hoàn tất và tải tệp | Thử cả nguồn H.264/AAC và nguồn cần chuyển mã. Chỉ hiện 100% cùng nút tải khi API trả ready. Tải MP4, mở phát kiểm tra hình và tiếng. |
| Hủy, lỗi và thử lại | Hủy giữa lúc tải, thử link không khả dụng và ngắt mạng tạm thời. Hủy hoặc lỗi cuối cùng phải dừng thanh. Kết nối lại tiếp tục đúng job. Lượt mới không dùng số của lượt cũ. |
| Desktop và mobile | Kiểm tra ở 1360 px và 390 px. Đổi Việt–Anh khi đang tải. Thanh, số và nút hủy vẫn nhìn thấy, không phát sinh lượt gửi mới. |

**Kiểm thử tự động cần bổ sung** — Kiểm tra phép tính nhiều luồng ở backend. Mở rộng `tests/youtube-download.mjs` ở frontend để ghi nhận các phản hồi GET và đối chiếu với thanh tiến trình, giữ ca tải và phát MP4 hiện có. Chạy lại từ repo frontend bằng lệnh sau.

```sh
TEST_YOUTUBE_URL='https://www.youtube.com/watch?v=A4njmFNlAfU' node --test tests/youtube-download.mjs
```
