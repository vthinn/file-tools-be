# Tải video từ liên kết · Kết quả Sprint 1

Phạm vi Sprint 1 gồm tải MP4 trực tiếp trên local và đánh giá khả năng hỗ trợ Facebook, TikTok. Kế hoạch tổng ở [video-link-download-plan.md](video-link-download-plan.md).

## Chạy thử

1. Trong `.env` backend, đặt `VIDEO_LINK_DIRECT_HOSTS=interactive-examples.mdn.mozilla.net` để dùng mẫu CC0 từ MDN. Khi dùng nguồn của bạn, chỉ thêm hostname HTTPS chính xác mà bạn kiểm soát hoặc được phép kết nối. Có thể khai báo nhiều hostname cách nhau bằng dấu phẩy, kể cả CDN đích đã duyệt. Để trống biến để tắt luồng MP4 trực tiếp.
2. Chạy `yarn dev --build` trong backend. Cấu hình Docker local khởi động thêm `video-download-worker` từ cùng image media.
3. Chạy `npm run dev` trong frontend. Dùng `BACKEND_API_ORIGIN=http://127.0.0.1:3179` nếu giữ cổng API mặc định.
4. Mở [Tải video từ liên kết](http://localhost:3000/video/download). Thử bằng [mẫu MP4 CC0](https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4). Mở tệp tải về sau khi nút **Tải MP4** xuất hiện. Mẫu này không có tiếng.
5. Chạy `node --import tsx --test tests/video-link-url.test.ts tests/youtube-progress.test.ts` và `npm run typecheck` trong backend. Đối chiếu hợp đồng với `node contracts/v1/sync-frontend.mjs ../file-tools-frontend --check`.
6. Chạy `TEST_DIRECT_VIDEO_URL=https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4 node --test tests/video-link-download.mjs` trong frontend. Có thể đặt `TEST_BASE_URL` và `CHROME_PATH` theo máy.

## Stack QA riêng

Những lệnh sau tạo stack `file-tools-link-qa` với cổng 3180. Địa chỉ `localhost` chỉ có trong cấu hình QA để kiểm tra rằng DNS loopback vẫn bị chặn ngay cả khi hostname có trong danh sách.

```sh
export VIDEO_LINK_DIRECT_HOSTS=interactive-examples.mdn.mozilla.net,localhost
export FILE_TOOLS_API_PORT=3180 JOB_TTL_SECONDS=45 JOB_SWEEP_SECONDS=1
docker compose -p file-tools-link-qa -f compose.yaml -f compose.dev.yaml up -d --wait postgres migrate redis video-download-runner
docker compose -p file-tools-link-qa -f compose.yaml -f compose.dev.yaml up -d --build --wait --no-deps api media-worker video-download-worker
TEST_VIDEO_LINK_EXPIRY=1 python3 tests/video_link_local.py
```

## Kết quả kiểm tra

- API chạy qua Redis và worker Docker riêng. Đã từ chối HTTP, hostname ngoài danh sách và địa chỉ loopback trả về từ DNS. Mẫu MP4 tải được, SHA-256 khớp với nguồn. Gửi lại cùng token trả job cũ. Đổi URL với token cũ trả 409. Phiên khác không xem, hủy hoặc tải được kết quả. Hủy job còn chờ trả 202, yêu cầu tải trả 409 và worker dọn URL tạm khi tiếp nhận job. Khi hết TTL, API trả 410.
- Với bộ test API `tests/video_link_local.py`, dùng stack QA riêng tại cổng 3180 và khai báo cả hostname mẫu MDN lẫn `localhost` để kiểm chứng việc chặn DNS trong container QA. Bỏ `localhost` khỏi cấu hình chạy thử thông thường.
- Chrome tại viewport 390×844 đã kiểm tra luồng MP4 trực tiếp, tải tệp đúng tên, SHA-256 khớp, thanh tiến trình ẩn khi sẵn sàng. Dán mẫu Facebook và TikTok hiển thị nguồn chưa bật mà không gửi job tải.
- Bộ tải dùng HTTPS của Node. Mỗi kết nối dùng địa chỉ DNS đã kiểm tra với hostname TLS ban đầu. Mỗi redirect được kiểm tra lại và giới hạn ba bước. URL được giữ trong một tệp riêng cho job và Redis chỉ nhận mã nhận diện yêu cầu. FFmpeg và ffprobe chỉ nhận đường dẫn local.
- Cấu hình local dùng kiểm soát kết nối ngay trong bộ tải và giao thức tệp của FFmpeg. Lớp kiểm soát mạng độc lập và bộ mô phỏng TLS/redirect/DNS đầy đủ theo URL-04–10 trong kế hoạch vẫn cần bổ sung trước khi mở rộng bề mặt truy cập.

## Khả năng hỗ trợ Facebook và TikTok

| Dạng link | Bằng chứng trong image local | Mẫu tải thật đã xác minh | Quyết định |
|---|---|---:|---|
| Facebook Video | yt-dlp liệt kê bộ nhận diện `facebook` | 0 | Chưa bật |
| Facebook Reels | yt-dlp liệt kê `facebook:reel` | 0 | Chưa bật |
| Facebook chia sẻ | Có `FacebookRedirectURL`, cần mẫu để đối chiếu đích cuối | 0 | Chưa bật |
| TikTok chuẩn | yt-dlp liệt kê `TikTok` | 0 | Chưa bật |
| TikTok link ngắn | Giao diện nhận diện hostname, cần mẫu để kiểm tra chuyển hướng và quyền tải | 0 | Chưa bật |

Phiên bản yt-dlp trong image được ghim tại `2026.12.6`. Kết quả liệt kê bộ nhận diện xác nhận thư viện có mã xử lý nguồn. Nghiệm thu tải thật cần clip thử được phép và đường truy cập cung cấp tệp. Meta yêu cầu có quyền khi tự động thu thập. Tài liệu Video Object của TikTok mô tả URL chia sẻ và URL nhúng. [Meta](https://about.fb.com/news/2021/04/how-we-combat-scraping/) · [TikTok Video Object](https://developers.tiktok.com/docs/en/tiktok-api-v2-video-object) · [Danh sách yt-dlp](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md#supported-sites).
