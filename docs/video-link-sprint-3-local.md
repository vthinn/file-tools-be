# Tải TikTok từ liên kết · Sprint 3

Trang `/video/download` nhận link video TikTok chuẩn và link rút gọn đã đăng ký. Dạng chuẩn là `/@tac-gia/video/ID`. Dạng ngắn gồm `vm.tiktok.com`, `vt.tiktok.com` và `/t/` trên các hostname TikTok được hỗ trợ. Giao diện từ chối link hồ sơ, bài ảnh và live.

Worker dùng ID video hoặc alias khớp chính xác trong danh mục được cấp quyền. Mỗi alias phải trỏ về một mục chuẩn. Link chưa duyệt trả `ACCESS_REQUIRED`. Alias trùng nhiều mục trả `MULTIPLE_VIDEOS`. Worker chỉ kết nối tới URL MP4 HTTPS được cấp quyền và kiểm tra lại DNS, IP, TLS và từng redirect trong đường tải tệp. Không gửi yêu cầu đến URL TikTok do người dùng nhập. Khi hoàn tất, nút tải trả `tiktok-video.mp4`.

## Bật trên local

Hai ID và hai alias dưới đây là mẫu mô phỏng. Chúng ánh xạ tới tệp trình diễn công khai của W3C và MDN.

```dotenv
VIDEO_LINK_DIRECT_HOSTS=media.w3.org,interactive-examples.mdn.mozilla.net
VIDEO_LINK_TIKTOK=1
VIDEO_LINK_TIKTOK_SOURCES='[{"url":"https://www.tiktok.com/@fixture.one/video/1001","aliases":["https://vm.tiktok.com/Fixture01/"],"source":"https://media.w3.org/2010/05/sintel/trailer.mp4"},{"url":"https://www.tiktok.com/@fixture.two/video/1002","aliases":["https://vt.tiktok.com/Fixture02/"],"source":"https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4"}]'
```

1. Thêm các biến vào `.env` backend. Giữ URL nguồn ký hoặc riêng tư ngoài Git. Chỉ đưa vào danh mục video được phép cấp cho các phiên MediaKit.
2. Chạy `yarn dev --build` ở backend và `npm run dev` ở frontend.
3. Mở [Tải video từ liên kết](http://localhost:3000/video/download). Nhập từng cặp link ở trên, bấm **Lấy video MP4**, rồi bấm **Tải MP4**.
4. Khi thử link thật, đăng ký link chuẩn, alias và MP4 được cấp quyền tương ứng. Chỉ thêm hostname tệp hoặc CDN đã duyệt. Đặt `VIDEO_LINK_TIKTOK=0` để tắt trên API và giao diện.

## Kiểm thử local

- Backend. Chạy `node --import tsx --test tests/tiktok-link.test.ts tests/facebook-link.test.ts tests/video-link-url.test.ts tests/youtube-progress.test.ts`. Bao phủ định dạng link, khớp ID và alias, hostname sai, HTTPS, DNS hỗn hợp và giới hạn redirect.
- API tích hợp. Chạy `TEST_API_ORIGIN=http://127.0.0.1:3180 python3 tests/tiktok_link_local.py` trên stack QA. Chỉ ở QA, thêm `localhost` vào danh sách hostname và thêm mục `{"url":"https://www.tiktok.com/@fixture.one/video/1003","source":"https://localhost/fixture.mp4"}` vào mảng JSON. Test xác nhận worker chặn địa chỉ loopback ngay cả khi hostname được cấu hình.
- Frontend. Chạy `TEST_TIKTOK_FIXTURES=1 node --test tests/tiktok-link-download.mjs`. Thêm `TEST_BASE_URL` và `CHROME_PATH` nếu dùng cổng riêng hoặc Chrome có sẵn.
- Video dọc. Chạy `node --import tsx --test tests/tiktok-portrait.test.ts` trong môi trường có FFmpeg và ffprobe. Test tạo mẫu dọc 360×640, H.264/AAC, 72 khung hình trong 3 giây và một tone 440 Hz. Đối chiếu toàn bộ byte, tỷ lệ 9:16, thời lượng, số khung và mức đỉnh âm thanh của MP4.

## Phạm vi đã xác minh

13 kiểm thử backend, typecheck hai repo và đồng bộ hợp đồng đều đạt. Chrome ở viewport 390×844 tải được link chuẩn và link ngắn, rồi ẩn thanh tiến trình. Luồng MP4 trực tiếp qua kiểm thử hồi quy API.

Hai cặp link chuẩn/ngắn trả về hai tệp khác nhau. Trong từng cặp, kết quả từ alias và link chuẩn trùng byte. Hai mẫu tích hợp có track âm thanh. Kiểm tra dọc 9:16 dùng clip tự sinh trong Docker, độc lập với hai mẫu HTTP.

Nguồn TikTok thật, tự phân giải link ngắn qua mạng TikTok và trường hợp chủ video chỉ cho xem hoặc nhúng vẫn cần nghiệm thu riêng. Display API mô tả link chia sẻ và nhúng. Tính năng này dùng tệp MP4 đã được cấp quyền từ danh mục. Tệp tương thích giữ nguyên dữ liệu hình và âm thanh, gồm watermark nếu có trong hình.

[TikTok Video Object](https://developers.tiktok.com/docs/en/tiktok-api-v2-video-object) · [Mẫu W3C](https://www.w3.org/2010/05/video/mediaevents.html) · [Mẫu MDN](https://developer.mozilla.org/en-US/docs/Web/HTML/Reference/Elements/video)
