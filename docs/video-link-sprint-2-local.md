# Facebook Video, Reels và link chia sẻ · Sprint 2

Workspace `/video/download` hỗ trợ link Facebook Video, Reels, `fb.watch`, `/share/v/` và `/share/r/` đã đăng ký. Frontend lấy trạng thái bật từng dạng từ API. Worker đối chiếu ID hoặc alias với danh mục nguồn có quyền rồi tải tệp MP4 HTTPS qua cơ chế kiểm tra DNS, địa chỉ IP, redirect và dung lượng của Sprint 1.

Link chia sẻ được giải quyết bằng alias đã đăng ký cùng video. Worker không yêu cầu Facebook mở link chia sẻ. Mỗi alias có đúng một video đích. Khi nhiều mục khớp, worker trả `MULTIPLE_VIDEOS`. Video ngoài danh mục trả `ACCESS_REQUIRED`. Tắt Reels sẽ chặn cả alias về Reel đó. MP4 dùng tên cố định `facebook-video.mp4`.

## Cấu hình local

Trong `.env` backend, khai báo các hostname lưu MP4 bạn đã duyệt. Chỉ đưa vào danh mục video được phép phân phối cho các phiên người dùng MediaKit. Giữ URL ký hoặc URL riêng trên worker, tránh đưa chúng vào Git. Các biến mặc định tắt.

Ví dụ sau sử dụng **ID và alias Facebook giả lập** cùng hai tệp MP4 mẫu công khai. Chúng dùng để kiểm tra MediaKit mà không truy cập Facebook.

```dotenv
VIDEO_LINK_DIRECT_HOSTS=media.w3.org,interactive-examples.mdn.mozilla.net
VIDEO_LINK_FACEBOOK_VIDEO=1
VIDEO_LINK_FACEBOOK_REELS=1
VIDEO_LINK_FACEBOOK_SHARE=1
VIDEO_LINK_FACEBOOK_SOURCES='[{"url":"https://www.facebook.com/watch/?v=1001","aliases":["https://fb.watch/VideoQA1/"],"source":"https://media.w3.org/2010/05/sintel/trailer.mp4"},{"url":"https://www.facebook.com/reel/1002/","aliases":["https://www.facebook.com/share/r/ReelQA2/"],"source":"https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4"}]'
```

1. Chạy `yarn dev --build` ở backend và `npm run dev` ở frontend.
2. Mở [Tải video từ liên kết](http://localhost:3000/video/download). Dán từng link từ ví dụ, bấm **Lấy video MP4** rồi **Tải MP4**.
3. Để thử video của bạn, thay link giả, alias và URL tệp bằng một bộ bạn được phép dùng. Khai báo các hostname HTTPS của tệp và CDN được duyệt. Nếu URL ký hết hạn, cấp lại URL rồi khởi động lại worker để đọc cấu hình mới.

## Kiểm thử

- Backend: `node --import tsx --test tests/facebook-link.test.ts tests/video-link-url.test.ts tests/youtube-progress.test.ts`. Kiểm tra định dạng link, ID, cấu hình bật/tắt, chữ ký URL và redirect.
- API tích hợp: `TEST_API_ORIGIN=http://127.0.0.1:3179 python3 tests/facebook_link_local.py`. Dùng cấu hình test ở trên trong stack QA riêng. Chỉ ở stack QA thêm `localhost` vào cuối danh sách host, đồng thời thêm mục `{"url":"https://www.facebook.com/reel/1003/","source":"https://localhost/fixture.mp4"}` vào mảng JSON. Mục này kiểm tra chặn loopback trong worker. Có thể đặt `TEST_MP4_OUTPUT_DIR` đến một thư mục đã tồn tại để lưu kết quả kiểm chứng.
- Frontend: `TEST_FACEBOOK_FIXTURES=1 node --test tests/facebook-link-download.mjs`. Dùng `TEST_BASE_URL` và `CHROME_PATH` khi chạy app ở cổng riêng hoặc dùng Chrome có sẵn.
- Tắt Reel bằng `VIDEO_LINK_FACEBOOK_REELS=0`, khởi động lại API và worker với cấu hình mới, rồi chạy lại test API với `TEST_REELS_DISABLED=1`.

## Kết quả trên local

- 11 test backend đạt. Typecheck hai repo và đối chiếu hợp đồng đều đạt.
- Docker API tải hai nguồn mẫu qua bốn dạng link. Bản tải qua alias trùng byte với kết quả của link chính. Worker chặn loopback và trả lỗi cho alias chưa duyệt.
- Chrome ở viewport 390 × 844 tải cả bốn link và nhận tệp `facebook-video.mp4`. Khi tắt Reels trên stack QA, link trực tiếp tới Reel và alias của Reel bị chặn. Facebook Video và MP4 trực tiếp vẫn hoạt động.
- Hai MP4 đầu ra đều giải mã hết bằng FFmpeg với kiểm tra lỗi. ffprobe ghi H.264/AAC ở 854×480 với 52,209 giây và 960×540 với 5,055 giây. Mẫu W3C ban đầu có khung lỗi ngay trong nguồn. Sau khi bổ sung kiểm tra giải mã cho luồng sao chép Facebook, dùng mẫu Sintel để nghiệm thu.

## Giới hạn nghiệm thu

MVP dùng danh mục do người vận hành cung cấp. Việc tự phân giải link chia sẻ từ Meta, gọi Graph API, xử lý luồng hình/tiếng rời và nghiệm thu mỗi dạng bằng nội dung thật đã cấp quyền trên Facebook vẫn còn mở. Hai tệp công khai kiểm chứng đường tải MP4 và đối chiếu alias trên local. Quyền tự động truy cập Facebook và quyền phân phối nội dung cần được kiểm tra riêng cho từng nguồn thật.

Tệp mẫu dùng từ [W3C · Video Events and API](https://www.w3.org/2010/05/video/mediaevents.html) và [MDN · HTML video](https://developer.mozilla.org/en-US/docs/Web/HTML/Reference/Elements/video). Tham khảo quy định tự động truy cập tại [Meta · How We Combat Scraping](https://about.fb.com/news/2021/04/how-we-combat-scraping/).
