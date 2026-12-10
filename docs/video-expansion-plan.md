# Kế hoạch mở rộng công cụ Video của MediaKit

Kế hoạch này là đề xuất triển khai và nghiệm thu trên local. Mỗi slice có phần FE, BE và tiêu chí đạt. Kế hoạch giả định nhóm nhỏ có thể triển khai FE và BE song song sau khi chốt hợp đồng API của từng slice.

## 1. Phạm vi và thứ tự

| Sprint | Kết quả người dùng nhận được | Slice | Điều kiện qua sprint |
|---|---|---|---|
| 1 | Chuyển video từ điện thoại, trình duyệt và phần mềm ghi hình sang MP4 để chèn vào slide hoặc chia sẻ | VID-00 đến VID-02 | Mỗi cặp định dạng đầu vào được bật có mẫu chạy đạt. Cắt và Nén MP4 vẫn qua hồi quy. |
| 2 | Ghép nhiều clip thành một MP4 theo thứ tự đã chọn | VID-03 và VID-04 | Đúng thứ tự hình và tiếng. Hủy hoặc ngắt upload không để lại đầu vào dở dang hay giữ slot. |
| 3 | Xoay clip bị sai chiều và tải bản video đã bỏ tiếng | VID-05 và VID-06 | Hình đúng chiều trên cả nguồn có metadata xoay. Video tắt tiếng không có track âm thanh. |
| 4 | Đổi khung 16:9, 9:16, 1:1 với chế độ giữ đủ hình hoặc cắt đầy | VID-07 đến VID-09 | Vùng xem trước khớp với đầu ra. Bộ hồi quy UI và vòng đời job đều đạt trên local. |
| 5 | Nén MP4 theo dung lượng mục tiêu để gửi tệp hoặc nộp hồ sơ | VID-10 đến VID-12 | MP4 tải được phát đủ thời lượng và có số byte không vượt mục tiêu. Hai preset hiện tại qua hồi quy. |
| 6 | Trích xuất toàn bộ track âm thanh từ MP4 ra MP3 hoặc WAV | VID-13 đến VID-15 | Đúng định dạng, phát được trên Chrome, tải có quyền và dọn tệp sau TTL. |

MediaKit hiện có **Cắt Video** và **Nén Video** với hai preset Giữ chất lượng và Tệp nhỏ hơn. Đầu vào hiện tại là MP4 có video H.264 và âm thanh AAC nếu có. Một job nhận một tệp, kiểm tra tối đa 250 MB, 10 phút, 1080p và 60 FPS. Worker xuất MP4 và dùng quota, trạng thái, quyền tải, TTL chung. Xem [kiểm tra và xử lý video hiện tại](../src/features/media/ffmpeg.ts) và [worker video](../src/features/media/worker.ts).

Ưu tiên bốn sprint đầu là **MP4 đầu ra cho cả năm thao tác mới**. Xem Sprint 5 và 6 ở Mục 14 và backlog còn lại ở Mục 8.

## 2. Thiết kế dùng chung

| Thành phần | Repo và phạm vi |
|---|---|
| Workspace và điều hướng | FE `file-tools-frontend`. Mở rộng `src/features/media/`, trang `src/app/video/[tool]/page.tsx` và danh mục `src/features/tool-hub/catalog.ts`. Dùng `ToolWorkspace` cho chọn tệp, preview, tùy chọn, tiến trình, hủy và thẻ tải. Khi dùng mã mời beta, thêm các đường dẫn mới vào danh sách cho phép quay về công cụ sau đăng nhập. |
| API và vòng đời | BE `file-tools-backend`. Giữ `/api/video` cho tạo, đọc trạng thái và hủy job, cùng `/api/video/result` cho kết quả. Cập nhật [OpenAPI v1](../contracts/v1/openapi.yaml) và đồng bộ kiểu TypeScript sang FE bằng script hiện có. |
| Dữ liệu và hàng đợi | Dùng lại queue `video-mp4`, `media-worker` và volume `media-data`. Redis lưu tùy chọn, tham chiếu đầu vào và metadata job. Tệp nhị phân nằm trên volume. Phạm vi này dùng lại phiên và quota, chưa cần bảng PostgreSQL mới hay worker riêng. |
| Xem trước | Dùng video local từ object URL khi trình duyệt phát được. Giải phóng URL khi đổi tệp hoặc rời trang. Với MOV/MKV/AVI hoặc codec trình duyệt không phát được, hiển thị tên, dung lượng và thông báo phù hợp. Người dùng vẫn có thể bấm Chuyển sang MP4. Sau khi tải kết quả, họ có thể mở MP4 để kiểm tra. [MDN về container và codec](https://developer.mozilla.org/en-US/docs/Web/Media/Guides/Formats/Containers) |

```mermaid
flowchart LR
    FE["Workspace · chọn tệp và xem trước local"] -->|Người dùng xác nhận gửi| API["API video · kiểm tra phiên, quota và thông số"]
    API --> Storage["Volume · nguồn và đầu ra tạm"]
    API --> Queue["Redis / BullMQ · trạng thái và tiến trình"]
    Queue --> Worker["Worker FFmpeg · kiểm tra và xuất MP4"]
    Worker --> Storage
    FE -->|Đọc trạng thái, hủy, tải có quyền| API
```

### Hợp đồng đề xuất

| Đường dẫn FE | `POST /api/video` | Nội dung gửi | Tên tệp tải dự kiến |
|---|---|---|---|
| `/video/convert-mp4` | `tool=convert-mp4` | Một tệp qua body nhị phân, cùng header tên tệp như luồng hiện tại | `video-da-chuyen.mp4` |
| `/video/merge` | `tool=merge` | `multipart/form-data`, các phần `files` lặp theo thứ tự hiển thị | `video-da-ghep.mp4` |
| `/video/rotate` | `tool=rotate&degrees=90`, góc hợp lệ 90, 180, 270 theo chiều kim đồng hồ | Một tệp nhị phân | `video-da-xoay.mp4` |
| `/video/mute` | `tool=mute` | Một tệp nhị phân | `video-da-tat-tieng.mp4` |
| `/video/reframe` | `tool=reframe` với tỷ lệ, chế độ và vị trí cắt tùy chọn | Một tệp nhị phân | `video-da-doi-khung.mp4` |

- Cắt và Nén tiếp tục dùng payload, tên tệp và trường kết quả cũ. `POST` trả `202` và `expiresAt`. FE dùng một token cho cùng lần gửi lại, tạo token mới khi đổi tệp hoặc thay thông số. Với thao tác mới, cùng token nhưng thông số khác trả `409`. Nếu phản hồi Redis không rõ thành công hay thất bại, BE tra lại job và dữ liệu đã lưu trước khi nhận lại hoặc trả lỗi.
- Tái sử dụng trạng thái `queued`, `running`, `ready`, `failed`, `cancelled`, `expired`. Chỉ trả phần trăm khi đo được tiến độ. Worker mở lại đầu ra để kiểm tra trước khi chuyển sang `ready`. Tải MP4 dùng `Content-Disposition: attachment` và `Cache-Control: private, no-store`. Tên tệp và MIME lấy từ cấu hình thao tác phía server.
- Giữ quota chung **2 slot upload/chờ/chạy** và **12 lượt gửi trong 60 phút mỗi phiên**. Một lượt Ghép với nhiều tệp tính là một job. Giải phóng slot khi ngắt hoặc lỗi upload. Bài kiểm thử cần phân biệt giải phóng slot đang chạy với lượt gửi đã tính vào quota giờ.
- Thời hạn mặc định một giờ tính từ lúc đầu vào được ghi hoàn tất. Với nguồn ghép, dùng thời điểm công bố manifest sau khi nhận đủ các tệp làm mốc cho cả trạng thái và dọn dẹp. Job một tệp đã có tiếp tục đọc `input/source.mp4` và mốc cũ. Đầu ra chưa sẵn sàng hoặc đã hủy trả `409`, hết hạn trả `410`, phiên khác nhận `404`. Thao tác hủy đang trả `202` trong handler. Chỉnh OpenAPI cho khớp ở VID-01.
- Khi cần đưa các slice lên local lần lượt, bật từng thao tác mới sau khi API và worker cùng hiểu payload của thao tác đó. Dùng tín hiệu khả dụng theo công cụ qua API capabilities để FE hiện thẻ tương ứng. Nếu tính năng tắt, POST từ chối tạo job mới. Kết quả của job đã nhận vẫn theo quyền và thời hạn đã cấp.

### Giới hạn khởi điểm của các thao tác mới

| Mục | Đề xuất trước benchmark |
|---|---|
| Chuyển sang MP4 | Một tệp tối đa 250 MB, 10 phút, tối đa 1080p và 60 FPS. Dùng whitelist theo container và codec. Mở thêm codec khi có mẫu qua kiểm thử. |
| Ghép Video | Từ 2 đến 5 clip MP4, tối đa 250 MB dữ liệu video và 10 phút trên toàn lượt. Parser có giới hạn riêng cho số phần và header multipart. Quyết định trần thực tế sau khi đo clip dài và hỗn hợp. |
| Xoay, tắt tiếng, đổi khung | Một tệp MP4 theo giới hạn hiện hành. Với nguồn khác định dạng, người dùng có thể chuyển sang MP4 trước rồi đưa tệp đã tải vào công cụ tiếp theo. |
| Tài nguyên worker | Giữ concurrency 1, giới hạn Docker hiện tại 2 CPU và 1 GiB RAM mỗi worker, trần encode hiện tại 5 phút hoặc thời gian còn lại của job, tùy mốc nào đến trước. Đo thêm dung lượng tạm và kích thước đầu ra. Hạ giới hạn về mức đã kiểm thử nếu trường hợp biên vượt tài nguyên. |

## 3. Sprint 1 · Chuyển sang MP4

### VID-00 · Bộ mẫu và đường cơ sở

- **FE** — Ghi lại luồng Cắt Video và Nén Video hiện tại. Dùng lại bài kiểm thử Workspace cho kéo thả, upload, tải và hủy. Xác nhận trang danh mục giữ đúng công cụ theo nhóm.
- **BE** — Chạy bộ kiểm thử video hiện tại. Tạo fixture tổng hợp có khung màu, chữ tiếng Việt và tiếng bíp ở các mốc đã biết. Lưu kỳ vọng container, codec, hướng hình, thời lượng, có hoặc không có tiếng vào manifest của bộ test. Đo thời gian xử lý, RAM cao nhất và dung lượng tạm với clip ngắn, clip gần ngưỡng.
- **Nghiệm thu local** — Cắt đúng đoạn, hai preset nén vẫn hoạt động, MP4 tải xuống đọc được. Có kết quả gốc để so sánh trước khi thay đổi probe hoặc encoder.

### VID-01 · Mở rộng hợp đồng và trạng thái job

- **FE** — Tách phần gửi, polling, hủy, tải và reset đủ để chia sẻ giữa Cắt, Nén và công cụ mới. Có trạng thái đang tải lên và thông báo khi trình duyệt không dựng preview được. Khóa nút gửi trong một lần submit đang chạy. Khi đổi nguồn, xóa trạng thái kết quả cũ ở giao diện và thu hồi object URL của nguồn cũ.
- **BE** — Bổ sung kiểu tùy chọn theo thao tác, parser riêng cho tham số mới, bảng ánh xạ tên kết quả và OpenAPI. Giữ kiểm tra `X-Job-Token` kết hợp cookie phiên trên GET, DELETE và download. Dùng tên server tự cấp, thư mục upload tạm và thư mục attempt hiện có. Worker chỉ đọc nguồn cục bộ đã lưu, gọi FFmpeg với tham số do server xây từ whitelist và chặn tiến trình vượt hạn. Cập nhật doc mã hủy `202` và đồng bộ contract FE.
- **Nghiệm thu local** — Khi chưa bật thao tác mới, Cắt/Nén vẫn gửi và tải được bằng API cũ. Một lần gửi lại với cùng token sau khi mất phản hồi trả cùng `expiresAt` và chỉ có một job. Phiên khác nhận `404` khi đọc, hủy hoặc tải dù có token. Lỗi tham số hiển thị đúng ở Workspace.

### VID-02 · Chuyển sang MP4 dùng cho PowerPoint

- **FE** — Thêm công cụ **Chuyển sang MP4** trong MediaKit. Chọn một nguồn từ danh sách đã công bố, hiển thị preset **Dùng cho PowerPoint** và tải `video-da-chuyen.mp4`. Ghi rõ khi nguồn không xem trước được trên trình duyệt nhưng server có thể kiểm tra và chuyển đổi. Giữ thao tác gửi file rõ ràng và cho tải lại kết quả trong TTL.
- **BE** — Mở luồng kiểm tra cho thao tác mới. Đọc container và stream thật bằng ffprobe cục bộ, kiểm tra độ dài, pixel, FPS, codec và track âm thanh. Bắt đầu với MP4/MOV H.264, WebM VP8/VP9, MKV H.264/VP9 và AVI MPEG-4 Part 2 khi có fixture đạt. Thử riêng MOV HEVC SDR trên mẫu điện thoại trước khi công bố. Chỉ dùng codec âm thanh đã kiểm thử theo nguồn, ví dụ AAC cho MOV/MP4, Opus/Vorbis cho WebM. Mọi đầu ra dùng MP4 H.264 `yuv420p`, AAC nếu nguồn có tiếng, `faststart`, giữ hướng hiển thị và tỷ lệ. Nguồn HDR, codec lạ và dữ liệu hỏng có lỗi rõ ràng trong đợt đầu. [Microsoft về định dạng tương thích PowerPoint](https://support.microsoft.com/en-us/powerpoint/powerpoint-cannot-insert-a-video-from-the-selected-file)
- **Nghiệm thu local** — Có ít nhất một mẫu cho mỗi nhóm đầu vào được bật. `ffprobe` đọc đúng MP4, H.264, pixel format và AAC khi có tiếng. Video tải xuống phát được trên Chrome, không xoay hai lần, thời lượng sai lệch không quá 0,1 giây hoặc hai khung hình đầu ra nếu lớn hơn. Test tệp không có âm thanh, giả đuôi, bị cắt cụt và trình duyệt không preview được. Thử chèn vào PowerPoint desktop nếu máy QA có cài và ghi riêng kết quả thử đó.

## 4. Sprint 2 · Ghép Video

### VID-03 · Chọn, sắp xếp và tải nhiều clip

- **FE** — Dropzone nhận 2–5 clip MP4. Danh sách hiển thị tên, dung lượng, thứ tự, tổng dung lượng và thời lượng khi đọc được. Cho kéo thả, nút lên/xuống và bỏ clip. Xem trước clip đang chọn. Khi gửi, append từng `files` theo thứ tự cuối cùng trên màn hình.
- **BE** — Chỉ thao tác `merge` dùng multipart. Đọc stream với giới hạn phần, byte từng tệp và byte tổng, lưu tên theo thứ tự do server cấp. Chốt manifest và chuyển cả thư mục đầu vào từ vùng tạm sang thư mục job bằng một lần công bố. Worker chỉ nhận bộ nguồn hoàn chỉnh. Dùng manifest làm mốc TTL của nhiều đầu vào và xử lý upload bỏ dở bằng vòng dọn tạm hiện có hoặc mở rộng có kiểm thử.
- **Nghiệm thu local** — Kéo thả và nút bàn phím gửi đúng thứ tự. Một tệp, quá số tệp, phần multipart lạ và tổng byte vượt trần đều có lỗi rõ. Upload ngắt giữa clip thứ hai không tạo job khả dụng. Retry cùng token không đếm nhiều lượt hoặc trộn tệp từ hai lần gửi.

### VID-04 · Ghép và chuẩn hóa đầu ra

- **FE** — Cho biết bản đầu ra là **MP4 ngang 16:9** cho slide. Hiển thị thời lượng ước tính, tiến trình, hủy và nút tải. Nếu worker từ chối một clip, chỉ rõ clip theo vị trí trong danh sách để người dùng thay đúng tệp.
- **BE** — Probe từng clip, tính tổng thời lượng rồi mới encode. Chuẩn hóa về 1280 × 720, 30 FPS, giữ đủ hình và thêm viền khi cần. Dùng chung định dạng âm thanh cho các đoạn có tiếng. Với clip không tiếng trong một bộ ghép có âm thanh, bù đoạn im lặng đúng thời lượng. Bộ clip hoàn toàn không tiếng xuất video không track audio. Tính tiến trình trên tổng thời lượng ghép và mở lại đầu ra trước khi cấp kết quả. [FFmpeg Concat](https://ffmpeg.org/ffmpeg-filters.html#concat)
- **Nghiệm thu local** — Ghép ba clip đánh dấu A/B/C rồi đổi thành C/A/B. Đối chiếu khung hình tại giữa mỗi đoạn, điểm chuyển bằng màu và mốc bíp theo kỳ vọng. Kiểm tra clip dọc/ngang, 24/30/60 FPS, clip thiếu âm thanh và tổng thời lượng sau ghép. Hủy khi worker đang chạy, chặn tải và dọn attempt dở. Cắt/Nén không bị thay đổi hợp đồng.

## 5. Sprint 3 · Xoay và tắt tiếng

### VID-05 · Xoay Video

- **FE** — Nút xoay trái/phải 90°, xoay 180° và đặt lại. Xem trước hướng sau chỉnh trên video nguồn. Hiển thị khung ngang/dọc sau xoay và giữ hiển thị nút xuất mà người dùng có thể thao tác bằng bàn phím.
- **BE** — Chấp nhận góc 90°, 180°, 270°. Áp dụng phép xoay trên hướng đang hiển thị của nguồn, gồm cả rotation metadata có sẵn. Ghi hướng mới trực tiếp vào khung hình và xóa rotation metadata dư để player không xoay lại. Giữ tỷ lệ, tiếng và thời lượng. [FFmpeg Transpose](https://ffmpeg.org/ffmpeg-filters.html#transpose)
- **Nghiệm thu local** — Kiểm tra clip ngang, dọc và clip có rotation metadata với vạch chuẩn hoặc chữ ở bốn góc. Đối chiếu từng góc và FFprobe. Góc 90°/270° đổi chiều khung, góc 180° giữ kích thước, audio vẫn có và phát đúng thời điểm.

### VID-06 · Tắt tiếng Video

- **FE** — Một thao tác **Tắt tiếng Video** với preview tắt âm để người dùng nghe thử sự thay đổi. Cho đổi tệp và tải MP4 như các công cụ khác.
- **BE** — Bỏ toàn bộ track audio trong đầu ra. Ưu tiên sao chép stream video khi kết quả giữ đúng hướng và profile MP4. Khi cần encode lại, giữ kích thước, tỷ lệ, hướng và đồng bộ khung hình. Nếu nguồn vốn không có tiếng, trả kết quả hợp lệ với thông báo phù hợp.
- **Nghiệm thu local** — `ffprobe` cho thấy video đầu ra có 0 track audio. Kiểm tra nguồn một và nhiều track, cùng nguồn video đã im lặng. Đối chiếu hướng, thời lượng và khung hình ở các mốc trước/sau.

## 6. Sprint 4 · Đổi khung hình

### VID-07 · Preset và giữ đủ hình

- **FE** — Thêm lựa chọn **16:9**, **9:16**, **1:1**, hiển thị cỡ xuất và khung preview. Chế độ mặc định **Giữ đủ hình** cho người dùng thấy phần viền trước khi xuất. Nhãn gợi ý lần lượt là Slide/YouTube, TikTok/Reels/Shorts và bài đăng vuông.
- **BE** — Một mức xuất ban đầu với **1280 × 720**, **720 × 1280**, **720 × 720**. Scale theo tỷ lệ, căn giữa và thêm viền đen khi canvas và nguồn khác tỷ lệ. Giữ hướng hiển thị, tiếng, thời lượng. Nếu nguồn nhỏ, hiển thị thông tin về việc phóng kích thước trên FE.
- **Nghiệm thu local** — Trên cả ba preset và nguồn ngang/dọc/vuông, kích thước FFprobe đúng tuyệt đối. Chữ hoặc dấu ở bốn góc vùng nội dung vẫn còn, hình không bị kéo méo. Mẫu có rotation metadata cho bố cục khớp preview. [Microsoft về preset tỷ lệ và Fit/Fill](https://support.microsoft.com/en-au/clipchamp/how-to-change-the-aspect-ratio-of-a-video)

### VID-08 · Cắt đầy khung có kiểm soát

- **FE** — Nút **Cắt đầy khung** và cho kéo để chọn vùng giữ lại. Có nút **Căn giữa**, thao tác bằng bàn phím và xem trước trên mobile. Dùng vị trí chuẩn hóa để thay đổi kích thước màn hình không làm trượt điểm neo.
- **BE** — Bổ sung mode `fill` và vị trí chuẩn hóa từ 0 đến 1 theo vùng có thể dịch trên từng trục, mặc định 0,5. Kiểm tra giá trị hữu hạn và phạm vi. Tính hình học từ nguồn đã định hướng, scale đủ phủ canvas, sau đó cắt ở vị trí tương ứng. Khóa ba tỷ lệ xuất của VID-07 ở đợt đầu.
- **Nghiệm thu local** — Với nguồn có lưới và chữ đánh dấu, vùng giữ lại trước/sau khi tải khớp trong sai số tối đa 2 pixel do làm tròn. Thử vị trí giữa, hai mép, đổi tỷ lệ và xoay metadata. API từ chối tỷ lệ không có trong preset, vị trí ngoài phạm vi hoặc giá trị không hữu hạn. Không giãn hình và không có viền trong chế độ Cắt đầy khung.

### VID-09 · Hồi quy tích hợp và chốt ngưỡng

- **FE** — Xác nhận tất cả công cụ mới truy cập được từ **Công cụ Video** và **Tất cả công cụ** theo cờ khả dụng. Rà luồng chọn tệp, preview, trạng thái, hủy và tải trên desktop/mobile. Test mã mời đưa người dùng về đúng công cụ khi bật beta. Chạy lại Cắt Video và cả hai preset Nén Video.
- **BE** — Đo từng thao tác trên clip ngắn, clip hỗn hợp và clip gần ngưỡng công bố. Ghi phiên bản FFmpeg, số giây xử lý, peak RAM, byte đọc/ghi tạm và lỗi. Giữ danh sách định dạng đã qua kiểm thử trong tài liệu và chốt ngưỡng theo kết quả đo.
- **Nghiệm thu local** — Hoàn tất ma trận bên dưới. Mở được kết quả và kiểm tra codec, tỷ lệ, chính xác khung cắt hoặc vị trí cắt, có/không tiếng theo thao tác. Báo rõ cặp codec và môi trường thực sự đã kiểm tra trước khi quyết định mở thử nghiệm rộng hơn.

## 7. Ma trận kiểm thử local

| Ca kiểm thử | Xác nhận đạt |
|---|---|
| **QA-01 · Đầu vào và giới hạn** | File giả đuôi, rỗng, hỏng và codec ngoài whitelist thất bại với thông báo rõ. Thiếu `Content-Length` vẫn bị chặn khi vượt số byte thực. Kiểm tra số clip và tổng thời lượng tại biên. |
| **QA-02 · Tiến trình và đồng thời** | Có trạng thái chờ/đang xử lý/sẵn sàng hoặc lỗi phù hợp. Tiến trình không lùi và 100% chỉ đi cùng kết quả sẵn sàng. Hai job chung phiên chiếm đủ slot, job thứ ba nhận `429`. Job Office vẫn hoàn thành khi video đang xử lý. |
| **QA-03 · Hủy và thử lại** | Thử hủy lúc chờ và lúc encode thật. Kết quả hủy tải không được, các tệp dở trong attempt được dọn. Hủy sát lúc kết thúc phải cho một kết quả nhất quán trên trạng thái và API tải. Gửi lại với token cũ sau lỗi kết nối không tạo trùng. |
| **QA-04 · Quyền tải và hết hạn** | Chủ phiên tải được khi còn hạn. Phiên khác nhận `404` ở trạng thái, hủy và tải. Sau TTL, UI ẩn nút tải và API của chủ phiên trả `410`. Kiểm tra volume đã dọn cả đầu vào, manifest và đầu ra. |
| **QA-05 · Chất lượng media** | Đối chiếu từng bước bằng `ffprobe` và ảnh khung hình ở mốc đã biết. Kiểm tra đồng bộ tiếng bằng mốc bíp, hướng hiển thị, kích thước chẵn, vùng Fit/Fill và số track audio. Mở kết quả đã tải và kiểm tra trên Chrome. |
| **QA-06 · Workspace và hồi quy** | Chrome ở 1360 px và 390 px, thao tác bàn phím cho danh sách ghép và chỉnh khung, không tràn ngang. Preview lỗi có chỉ dẫn thay thế. Cắt MP4 và hai preset nén còn đạt. Có thể bổ sung Safari/iPhone nếu có thiết bị để xác minh preview. |

### Cách chạy

Từ BE, chạy hoặc build lại stack local hiện tại.

```sh
yarn dev --build
```

Từ FE, dùng `BACKEND_API_ORIGIN=http://127.0.0.1:3179` trong `.env.local` và chạy trang web.

```sh
npm run dev
```

Từ BE, đồng bộ hợp đồng sau mỗi thay đổi rồi chạy hồi quy video hiện có. Lệnh đồng bộ cần chạy từ checkout BE với đường dẫn tới FE thực tế.

```sh
node contracts/v1/sync-frontend.mjs ../file-tools-frontend
npm run typecheck
COMPOSE_PROJECT_NAME=file-tools-manual python3 tests/video_mp4.py http://127.0.0.1:3179
```

Từ FE, chạy lại typecheck, build và bài kiểm thử Workspace với đường dẫn MP4 mẫu hợp lệ.

```sh
npm run typecheck
TEST_BASE_URL=http://localhost:3000 TEST_VIDEO=/duong-dan/mau.mp4 node --test tests/tool-hub-workspace.mjs
npm run build
```

Dùng `CHROME_PATH` khi chạy với Chrome cài sẵn thay cho Chromium của Playwright. Mở rộng bộ BE [tests/video_mp4.py](../tests/video_mp4.py) hoặc thêm bài kiểm thử riêng cho ma trận đầu vào và thao tác mới. Mở rộng bộ FE `tests/tool-hub-workspace.mjs` cho upload nhiều tệp, bố cục preview và tải. Khi thử API hết hạn, dùng **stack QA tách biệt** với `JOB_TTL_SECONDS=15`, `JOB_SWEEP_SECONDS=1` và clip ngắn đảm bảo encode xong trước TTL. Với ca hết hạn trong lúc encode, dùng fixture hoặc điểm chờ kiểm thử có kiểm soát để job vượt TTL một cách ổn định. Xem [bộ hồi quy vòng đời hiện có](full-regression-local.md).

Mỗi slice lưu mã ca, fixture, lệnh chạy, phiên bản trình duyệt và kết quả đo vào ghi chú QA. Chỉ đánh dấu hoàn thành khi có bài kiểm thử đọc lại tệp tải xuống cho thao tác tương ứng.

## 8. Backlog sau Sprint 6

| Hướng mở rộng | Phạm vi đợt đầu |
|---|---|
| Phụ đề | Nhúng cứng SRT/VTT và duyệt dấu tiếng Việt. Sau đó thêm trích track phụ đề dạng chữ sang SRT/VTT. OCR chữ dính sẵn vào hình và tự nhận dạng lời nói cần thiết kế và bộ kiểm thử riêng. |
| Âm thanh | Chọn đoạn để trích, chọn track theo ngôn ngữ, nhận tệp audio độc lập, xuất AAC/OGG, chỉnh âm lượng, thêm/thay tiếng và lọc ồn nhẹ có nghe thử. |
| Watermark | Ảnh PNG hoặc chữ ở bốn góc, độ mờ, kiểm tra dấu tiếng Việt và đúng vị trí trên cả ba tỷ lệ. |
| Xuất đa định dạng | Thêm lần lượt WebM, MOV, MKV và AVI theo cặp container/codec đã kiểm thử. Ghi rõ khả năng preview và playback của từng preset. |
| Tùy chọn nâng cao | Đổi tốc độ, lật, FPS, GIF, lặp và đảo ngược. Đặt giới hạn clip ngắn cho GIF/đảo ngược sau benchmark RAM và dung lượng. |
## 9. Chạy thử Chuyển sang MP4 trên local

Bật cờ ở backend khi khởi động stack local. Mở **Công cụ Video → Chuyển sang MP4** sau khi API và worker khỏe.

```sh
VIDEO_CONVERT_ENABLED=1 yarn dev --build
```

Tạo bốn fixture và kiểm tra MP4 đầu ra, codec, thời lượng, quyền tải, đầu vào sai và hướng của clip không có tiếng.

```sh
COMPOSE_PROJECT_NAME=file-tools-manual python3 tests/video_convert.py http://127.0.0.1:3179 /tmp/mediakit-conversion
```

Trong checkout FE, chạy bài kiểm thử tải MP4 qua Workspace trên các fixture vừa tạo.

```sh
TEST_VIDEO_CONVERT_FIXTURES=/tmp/mediakit-conversion node --test tests/video-convert-workspace.mjs
```

## 10. Chạy thử Ghép Video trên local

Bật Ghép Video và Chuyển sang MP4 trên stack local.

```sh
VIDEO_MERGE_ENABLED=1 VIDEO_CONVERT_ENABLED=1 yarn dev --build
COMPOSE_PROJECT_NAME=file-tools-manual python3 tests/video_merge.py http://127.0.0.1:3179 /tmp/mediakit-merge
```

Trong checkout FE, dùng các clip mẫu vừa tạo để kiểm tra kéo thả và MP4 tải xuống.

```sh
TEST_VIDEO_MERGE_FIXTURES=/tmp/mediakit-merge node --test tests/video-merge-workspace.mjs
```

## 11. Chạy thử Xoay và Tắt tiếng Video trên local

```sh
VIDEO_EDITS_ENABLED=1 VIDEO_MERGE_ENABLED=1 VIDEO_CONVERT_ENABLED=1 yarn dev --build
COMPOSE_PROJECT_NAME=file-tools-manual python3 tests/video_edits.py http://127.0.0.1:3179 /tmp/mediakit-edits
```

Trong checkout FE, kiểm tra xem trước và tải MP4 bằng fixture vừa tạo.

```sh
TEST_VIDEO_EDITS_FIXTURES=/tmp/mediakit-edits node --test tests/video-edits-workspace.mjs
```

## 12. Chạy thử Đổi khung hình trên local

Bật các công cụ video trên stack backend rồi mở **Công cụ Video → Đổi khung hình** ở frontend.

```sh
VIDEO_REFRAME_ENABLED=1 VIDEO_EDITS_ENABLED=1 VIDEO_MERGE_ENABLED=1 VIDEO_CONVERT_ENABLED=1 yarn dev --build
```

Trong terminal backend khác, tạo video mẫu và xác minh kích thước, âm thanh, viền, vùng cắt và metadata xoay.

```sh
COMPOSE_PROJECT_NAME=file-tools-manual python3 tests/video_reframe.py http://127.0.0.1:3179 /tmp/mediakit-reframe
```

Trong checkout frontend, chạy bài kiểm thử Chrome với tệp mẫu để kiểm tra xem trước, kéo vùng cắt và đọc lại MP4 đã tải.

```sh
TEST_VIDEO_REFRAME=/tmp/mediakit-reframe/reframe.mp4 node --test tests/video-reframe-workspace.mjs
```

## 13. VID-09 trên local

### Tạo fixture và kiểm tra đầu ra

Chạy từ backend khi API và media-worker test tay đã bật bốn cờ video. Các script dùng `ffprobe` và đọc điểm ảnh hoặc tín hiệu âm thanh để đối chiếu kết quả tải xuống.

```sh
VID09_DIR=/tmp/mediakit-vid09
mkdir -p "$VID09_DIR"
export COMPOSE_PROJECT_NAME=file-tools-manual
for tool in mp4 convert merge edits reframe; do
  python3 "tests/video_$tool.py" http://127.0.0.1:3179 "$VID09_DIR/$tool" || break
done

docker exec -i file-tools-manual-media-worker-1 sh -s > "$VID09_DIR/near.mp4" <<'SH'
set -e
file=$(mktemp --suffix=.mp4)
trap 'rm -f "$file"' EXIT
ffmpeg -y -v error -f lavfi -i 'color=c=navy:s=1920x1080:r=24:d=595' \
  -f lavfi -i 'sine=frequency=440:sample_rate=48000:duration=595' \
  -c:v libx264 -threads 2 -preset ultrafast -c:a aac -movflags +faststart "$file"
cat "$file"
SH
```

### Stack QA cho quota, hủy và hết hạn

Dùng một Compose project riêng từ thư mục backend. File override dưới đây dùng lại image đã build cho local và chỉ khởi động các dịch vụ cần cho video, Word và mã mời.

```sh
VID09_DIR=/tmp/mediakit-vid09
cat > "$VID09_DIR/compose.qa.yaml" <<'YAML'
services:
  api:
    image: file-tools-manual-api
    depends_on: !override
      redis: {condition: service_healthy}
      migrate: {condition: service_completed_successfully}
  media-worker:
    image: file-tools-manual-media-worker
  word-worker:
    image: file-tools-manual-word-worker
YAML

export COMPOSE_PROJECT_NAME=mediakit-vid09
export COMPOSE_FILE="compose.yaml:compose.dev.yaml:$VID09_DIR/compose.qa.yaml"
export FILE_TOOLS_API_PORT=3189 JOB_TTL_SECONDS=25 JOB_SWEEP_SECONDS=1 BETA_INVITES_REQUIRED=0
export VIDEO_REFRAME_ENABLED=1 VIDEO_EDITS_ENABLED=1 VIDEO_MERGE_ENABLED=1 VIDEO_CONVERT_ENABLED=1
docker compose up -d --no-build --wait api media-worker word-worker
python3 -m venv "$VID09_DIR/venv"
"$VID09_DIR/venv/bin/pip" install python-docx pillow pymupdf
"$VID09_DIR/venv/bin/python" tests/video_lifecycle.py http://127.0.0.1:3189 "$VID09_DIR"
```

Trong frontend, chạy các bài kiểm thử Chrome. Đặt `CHROME_PATH` nếu Playwright dùng Chrome đã cài trên máy. Ca hết hạn dùng stack 3189 và fixture vừa tạo.

```sh
VID09_DIR=/tmp/mediakit-vid09
export TEST_VIDEO="$VID09_DIR/mp4/nguon.mp4" TEST_EXPIRY_API=http://127.0.0.1:3189
export TEST_VIDEO_CONVERT_FIXTURES="$VID09_DIR/convert" TEST_VIDEO_MERGE_FIXTURES="$VID09_DIR/merge"
export TEST_VIDEO_EDITS_FIXTURES="$VID09_DIR/edits" TEST_VIDEO_REFRAME="$VID09_DIR/reframe/reframe.mp4"
node --test --test-concurrency=1 tests/tool-hub-workspace.mjs tests/video-*.mjs
```

Để kiểm tra mã mời thật, bật `BETA_INVITES_REQUIRED=1` và tắt `VIDEO_MERGE_ENABLED` ở API QA, khởi động frontend QA với `BETA_INVITES_REQUIRED=1` và `BACKEND_API_ORIGIN=http://127.0.0.1:3189`. Dùng một mã QA mới, truyền qua `TEST_BETA_CODE` cùng địa chỉ frontend QA qua `TEST_BETA_URL`, rồi chạy bài `invited visitor` trong `tests/video-regression.mjs`.

### Benchmark

Chạy tuần tự trên worker có TTL thông thường và để trống hàng đợi trước khi đo. File JSONL lưu thời gian từ lúc bắt đầu upload đến trạng thái cuối, bộ nhớ cgroup lấy mẫu, byte đầu vào/đầu ra và byte đọc/ghi thiết bị theo `io.stat`. Số byte thiết bị có thể bằng 0 khi Linux phục vụ từ cache hoặc chưa ghi xuống thiết bị trong khoảng lấy mẫu.

```sh
MEDIA_WORKER_CONTAINER=file-tools-manual-media-worker-1 \
  python3 -u tests/video_benchmark.py http://127.0.0.1:3179 /tmp/mediakit-vid09 \
  > /tmp/mediakit-vid09/benchmark.jsonl
```

Mẫu kiểm tra gần giới hạn dung lượng là 44 giây, 1080p60, có chuyển động và AAC. Tạo và đo trên worker local như sau.

```sh
VID09_DIR=/tmp/mediakit-vid09
docker exec -i file-tools-manual-media-worker-1 sh -s > "$VID09_DIR/near-bytes.mp4" <<'SH'
set -e
file=$(mktemp --suffix=.mp4)
trap 'rm -f "$file"' EXIT
ffmpeg -y -v error -f lavfi -i 'testsrc2=s=1920x1080:r=60:d=44' \
  -f lavfi -i 'sine=frequency=440:sample_rate=48000:duration=44' \
  -c:v libx264 -threads 2 -preset ultrafast -b:v 44M -minrate 44M -maxrate 44M \
  -bufsize 44M -x264-params nal-hrd=cbr:filler=1 -c:a aac -movflags +faststart "$file"
cat "$file"
SH
MEDIA_WORKER_CONTAINER=file-tools-manual-media-worker-1 \
  python3 -u tests/video_benchmark.py http://127.0.0.1:3179 "$VID09_DIR" --stress \
  > "$VID09_DIR/stress.jsonl"
```

### Kết quả hồi quy ngày 10/12/2026

| Ca | Kết quả trên local |
|---|---|
| QA-01 · Đầu vào | Từ chối tệp rỗng, giả đuôi, MP4 lỗi, codec không hỗ trợ và upload chunked quá 250 MB. Ghép 5 clip thành công, từ chối 6 clip và tổng thời lượng hơn 600 giây. |
| QA-02 · Quota và đồng thời | Hai slot dùng chung giữa Word và video. Sáu yêu cầu Word gửi khi còn một slot chỉ có một yêu cầu được nhận. Word hoàn thành khi FFmpeg còn chạy. Một video chạy và một video chờ chiếm đủ slot, yêu cầu thứ ba trả `429`. Ca 12 lượt/giờ và tái sử dụng slot đều đạt. Ba lượt gửi từ Chrome qua proxy frontend với tệp 3,95 MB trả lần lượt `202`, `202`, `429`. |
| QA-03 · Hủy và thử lại | Hủy khi chờ, khi FFmpeg đang encode và gần lúc kết thúc. Trạng thái và quyền tải khớp kết quả hủy, file encode dở được dọn. Gửi lại cùng token trả về job trước đó. |
| QA-04 · Hết hạn và quyền tải | Chủ phiên tải được trước TTL. Phiên khác nhận `404` khi đọc, hủy hoặc tải job. Sau TTL 25 giây, API trả `410`, UI bỏ kết quả và worker dọn thư mục chứa dữ liệu nguồn/đầu ra. |
| QA-05 · Chất lượng | Đạt luồng trim, hai preset nén, chuyển đổi, ghép clip ngang/dọc có tiếng và im lặng, xoay, tắt tiếng, cả sáu tổ hợp đổi khung. So khớp khung hình, hướng, kích thước và âm thanh bằng FFmpeg/ffprobe. |
| QA-06 · Workspace | Chrome 158 kiểm tra desktop 1360 px và mobile 390 px, kéo thả, bàn phím, chỉ dẫn khi AVI không xem trước được, hai preset nén và tải MP4. Với mã mời thật, trang Đổi khung hình mở lại sau khi nhập mã. Khi tắt cờ Ghép, danh mục ẩn mục đó và URL trực tiếp trả `404`. |

Định dạng chuyển đổi đã thử bằng fixture có âm thanh gồm MP4/H.264/AAC, MOV/H.264/AAC, AVI/MPEG-4 Part 2/MP3, MKV/H.264/Opus và WebM/VP9/Opus. Ca MOV im lặng có metadata xoay cũng đạt. Kết quả chuyển đổi có video H.264 `yuv420p` và AAC nếu nguồn có âm thanh.


Ở một lượt gửi đồng thời trực tiếp tới API, Python `urllib` báo reset kết nối khi vẫn đang ghi tệp 3,95 MB. Ca đồng thời dùng tệp nhỏ nhận được `429` ổn định. Chrome qua frontend nhận đúng mã và thông báo quota với tệp 3,95 MB.

### Kết quả benchmark

Môi trường đo là macOS 15.7.7 ARM64, Docker Engine 29.10.1, FFmpeg 5.1.9. Mỗi container video có 2 CPU, giới hạn RAM 1 GiB và mỗi worker encode một job tại một thời điểm. Một số lượt đo trùng thời gian với hoạt động QA local.

- **Ngắn** dùng MP4 1440 × 810, 30 FPS, 4 giây. Chuyển đổi dùng MOV 2 giây. Ghép dùng ba clip khác tỷ lệ, FPS và cấu hình âm thanh.
- **Dài** dùng MP4 1080p24, 595 giây, cảnh tĩnh có AAC. Ghép thêm hai clip 1 giây, tổng 597 giây. Ca cắt lấy đoạn 1–594 giây.
- **Dung lượng/FPS** dùng MP4 1080p60, có chuyển động và AAC, 44 giây với 243.565.058 byte.

Bộ nhớ là đỉnh cgroup quan sát được, gồm cache. Cột I/O ghi chênh lệch bộ đếm thiết bị tại lúc lấy mẫu, có thể bao gồm ghi trễ từ lượt trước. Đầu vào và đầu ra là dung lượng tệp thực tế trên volume. Thời gian tính từ lúc bắt đầu upload đến khi API trả trạng thái cuối.

| Thao tác | Mẫu | Giây | RAM MiB | Byte nguồn | Byte kết quả | Byte thiết bị đọc | Byte thiết bị ghi |
|---|---|---:|---:|---:|---:|---:|---:|
| Cắt | Ngắn | 0.89 | 301 | 3953311 | 1370214 | 0 | 0 |
| Nén giữ chất lượng | Ngắn | 1.29 | 302 | 3953311 | 2033200 | 0 | 0 |
| Nén tệp nhỏ hơn | Ngắn | 1.13 | 269 | 3953311 | 406613 | 0 | 0 |
| Xoay | Ngắn | 1.27 | 308 | 3953311 | 1969636 | 0 | 0 |
| Tắt tiếng | Ngắn | 0.27 | 95 | 3953311 | 3914831 | 0 | 0 |
| Giữ đủ hình 9:16 | Ngắn | 0.91 | 278 | 3953311 | 393004 | 0 | 0 |
| Cắt đầy khung 9:16 | Ngắn | 1.14 | 281 | 3953311 | 800700 | 0 | 0 |
| Chuyển sang MP4 | Ngắn | 0.25 | 101 | 88681 | 116284 | 0 | 0 |
| Ghép | Ngắn | 0.66 | 262 | 27558 | 51161 | 0 | 0 |
| Cắt | Dài | 80.53 | 466 | 6015300 | 13286665 | 0 | 21856256 |
| Nén giữ chất lượng | Dài | 86.98 | 475 | 6015300 | 8548133 | 0 | 19324928 |
| Nén tệp nhỏ hơn | Dài | 51.62 | 315 | 6015300 | 7165578 | 0 | 15122432 |
| Xoay | Dài | 105.62 | 488 | 6015300 | 8548652 | 9953280 | 14790656 |
| Tắt tiếng | Dài | 2.26 | 294 | 6015300 | 587469 | 28672 | 0 |
| Giữ đủ hình 9:16 | Dài | 92.91 | 280 | 6015300 | 8097679 | 0 | 18178048 |
| Cắt đầy khung 9:16 | Dài | 70.11 | 299 | 6015300 | 8091936 | 0 | 12709888 |
| Chuyển sang MP4 | Dài | 85.08 | 469 | 6015300 | 8548133 | 0 | 13344768 |
| Ghép | Dài | 66.77 | 324 | 6030699 | 8500882 | 0 | 16158720 |
| Nén giữ chất lượng | Dung lượng/FPS | 42.23 | 618 | 243565058 | 60498028 | 315011072 | 17891328 |
| Cắt đầy khung 9:16 | Dung lượng/FPS | 23.00 | 611 | 243565058 | 14623211 | 139264 | 60502016 |

Cả 20 lượt đều ở trạng thái `ready` và tải được MP4. Trên mẫu ngắn có chuyển động, hai preset nén cho tệp 2,03 MB và 0,41 MB từ nguồn 3,95 MB. Trên mẫu dài đã nén cao, hai preset tăng từ 6,02 MB lên 8,55 MB và 7,17 MB. Workspace hiển thị khi kết quả không giảm dung lượng.

Giữ ngưỡng thử nghiệm hiện tại ở 250 MB, 600 giây, 1080p, 60 FPS và tối đa 5 clip cho mỗi lần ghép. Các phép đo chạm gần ngưỡng thời lượng và ngưỡng dung lượng/FPS trên hai mẫu riêng. Chưa đo mẫu nhiều chuyển động gần 600 giây, 250 MB và 60 FPS đồng thời hoặc hiệu năng trên VPS.

## 14. Giai đoạn tiếp theo · Sprint 5 và 6

Hai sprint này triển khai trên local. Sprint 5 bổ sung một chế độ trong **Nén Video**. Sprint 6 thêm công cụ **Trích xuất âm thanh** trong **Công cụ Video** và **Tất cả công cụ**. Mỗi sprint chốt hợp đồng API trước để FE và BE có thể triển khai song song. Dựa vào [bộ số đo VID-09](#kết-quả-benchmark) để so sánh thời gian, RAM và dung lượng đầu ra.

### Hợp đồng và vòng đời dùng chung

| Tính năng | Workspace | `POST /api/video` | Kết quả |
|---|---|---|---|
| Nén theo dung lượng mục tiêu | `/video/compress`, lựa chọn **Theo dung lượng mục tiêu** | `tool=compress&preset=target&targetBytes=10000000` | `video-da-nen.mp4`, `video/mp4` |
| Trích xuất âm thanh | `/video/extract-audio`, mặc định **MP3**, thêm lựa chọn **WAV** | `tool=extract-audio&format=mp3` hoặc `format=wav` | `am-thanh-trich-xuat.mp3` với `audio/mpeg`, hoặc `am-thanh-trich-xuat.wav` với `audio/wav` |

- Cả hai nhận một tệp nhị phân theo luồng upload video hiện tại. Giữ giới hạn nguồn MP4 H.264 tối đa **250 MB, 600 giây, 1080p, 60 FPS**. Nén nhận AAC nếu nguồn có tiếng. Trích âm thanh cần một track AAC hỗ trợ trong MP4.
- Dùng lại `/api/video`, `/api/video/result`, queue `video-mp4`, `media-worker` và volume `media-data`. Giữ quota **2 slot** và **12 lượt/giờ** mỗi phiên, quyền tải theo phiên và TTL mặc định **1 giờ**. Triển khai bằng image media hiện tại sau khi xác nhận encoder cần thiết có sẵn.
- Dùng cờ đề xuất `VIDEO_TARGET_COMPRESSION_ENABLED` và `VIDEO_AUDIO_EXTRACT_ENABLED` qua API capabilities. Khi tắt, UI ẩn tùy chọn hoặc thẻ tương ứng và API từ chối tạo job mới. Job đã nhận vẫn được đọc trạng thái, hủy và tải theo phiên và TTL.
- Mỗi slice cập nhật OpenAPI và đồng bộ contract từ BE sang FE. Lưu preset, số byte mục tiêu hoặc định dạng xuất trong tùy chọn job đã chuẩn hóa. Gửi lại cùng token với cùng tùy chọn trả cùng job. Dùng token đó với mục tiêu hoặc định dạng khác trả `409`. Chạy hồi quy hợp đồng Cắt và Nén hiện tại để xác nhận client cũ vẫn tạo, đọc và tải được job.

### Sprint 5 · Nén theo dung lượng mục tiêu

#### VID-10 · Thêm tùy chọn dung lượng vào Workspace

- **FE** — Giữ **Giữ chất lượng** và **Tệp nhỏ hơn**. Thêm **Theo dung lượng mục tiêu** khi cờ bật, với nút chọn nhanh 10 MB, 25 MB và ô nhập số nguyên 1–250 MB. Hiện dung lượng nguồn và mức tối đa người dùng chọn. Nếu nguồn đã vừa mức đó, thông báo có thể dùng tệp gốc và tắt nút gửi. Đổi mức hoặc đổi tệp tạo token mới cho lần gửi tiếp theo.
- **BE** — Bổ sung biến thể `preset=target` với `targetBytes` là số nguyên thập phân từ 1.000.000 đến 250.000.000. Dùng **1 MB = 1.000.000 byte** ở cả hai repo. Từ chối tham số thiếu, lặp, âm, phân số, ngoài phạm vi hoặc gắn vào preset cũ. Sau khi nhận nguồn, dùng số byte thực đã lưu để kiểm tra mục tiêu thấp hơn kích thước nguồn. Nếu nguồn đã vừa mức, trả lỗi có hướng dẫn dùng tệp gốc, dọn upload dở và giải phóng slot. Giữ trình xử lý upload và giới hạn byte hiện tại.
- **Nghiệm thu local** — Ô nhập, nút nhanh và thông báo hoạt động bằng cả bàn phím lẫn cảm ứng. Mức **10 MB** gửi đúng **10.000.000 byte**. FE và API xử lý nhất quán với mức bằng/lớn hơn tệp nguồn. API từ chối giá trị lỗi trước khi tạo job. Tắt cờ vẫn chạy được hai preset cũ.

#### VID-11 · Encode đủ clip trong ngân sách byte

- **FE** — Hiển thị mức đặt trong lúc xử lý, kích thước MP4 thật khi xong và giữ nút hủy trong mọi giai đoạn. Hiện hướng dẫn tăng mức mục tiêu hoặc cắt ngắn clip nếu worker không thể tạo bản đầy đủ trong giới hạn.
- **BE** — Probe thời lượng và hướng hiển thị, rồi tính ngân sách bitrate từ mục tiêu sau khi dành phần cho AAC và chi phí container. Dùng encoding H.264 hai lượt, với cấu hình scale/FPS nhất quán giữa hai lượt. Xét các mức cạnh ngắn 1080, 720, 540 và 360 px theo ngân sách bitrate đã đo, giữ tỷ lệ và không phóng lớn nguồn. Giữ FPS nguồn và track AAC đầu tiên theo luồng Nén hiện tại. Đầu ra dùng H.264 `yuv420p` và AAC nếu nguồn có tiếng. Ghi thống kê hai lượt và tệp đang encode trong thư mục attempt. [FFmpeg về encoding hai lượt](https://ffmpeg.org/ffmpeg.html#Video-Options)
- **BE** — Kiểm tra MP4 bằng `ffprobe`, đối chiếu hướng, thời lượng, track và dùng `stat` để so số byte thực với mục tiêu. Thử lại tối đa một lần ở ngân sách thấp hơn nếu còn đủ thời gian. Tiến trình theo giai đoạn chỉ tăng, kể cả khi encode lại, và đạt 100% sau khi xác thực đầu ra. Mọi lượt encode và retry của job cùng chia một deadline xử lý tối đa 5 phút kể từ lần bắt đầu, giới hạn thêm bởi `expiresAt`. Nếu vượt hạn hoặc không thể đạt mục tiêu với cấu hình đã kiểm thử, kết thúc bằng lỗi và dọn attempt. Tham số `-fs` có thể làm FFmpeg dừng ghi sớm, nên chỉ dùng ngưỡng bảo vệ dung lượng tạm khi cần. Điều kiện công bố kết quả là clip còn đủ và số byte đã kiểm tra không vượt mục tiêu. [FFmpeg về giới hạn kích thước đầu ra](https://ffmpeg.org/ffmpeg.html#Main-options)
- **Nghiệm thu local** — Với ít nhất hai mức khả thi trên clip ngang và dọc, tải MP4 rồi đo `outputBytes <= targetBytes`. So khung hình đầu/cuối, phát thử, đối chiếu thời lượng video trong sai số tối đa hai khung hình hoặc 100 ms nếu lớn hơn, kèm ca có tiếng và im lặng. Mức quá thấp trả thông báo phù hợp và không có nút tải. Hủy ở lượt phân tích hoặc lượt ghi đầu ra đều trả trạng thái đúng và dọn thống kê lẫn tệp dở.

#### VID-12 · Chốt ngưỡng nén và hồi quy

- **FE** — Kiểm tra cả ba lựa chọn Nén trên Chrome 1360 px và 390 px. Chạy luồng chọn tệp, đổi mức, tải ở trạng thái sẵn sàng và báo khi hết hạn. Kiểm tra nhãn tải và số byte kết quả khớp với tệp tải xuống.
- **BE** — Đo clip chuyển động mạnh, clip ít chuyển động, nguồn dọc có metadata xoay và hai nhóm mẫu gần giới hạn VID-09. Ghi mục tiêu byte, đầu ra byte, codec, thời lượng, số lượt encode, giây xử lý, đỉnh RAM, dung lượng tạm và lỗi. Chốt dải bitrate/độ phân giải theo kết quả, với mẫu chữ nhỏ hoặc bản ghi màn hình để đánh giá chất lượng. Nếu ca biên vượt ngân sách, giới hạn chế độ mục tiêu ở phạm vi đã đạt và hiển thị giới hạn đó trên FE.
- **Nghiệm thu local** — Hai preset cũ và Cắt MP4 vẫn đạt bộ hồi quy. Trường hợp chỉ còn một slot hoạt động có kết quả nhất quán khi gửi đồng thời. API chỉ cho tải MP4 đủ thời lượng, đạt mục tiêu byte và còn hạn. Đủ số đo và ca thất bại có chủ đích trước khi bật cờ ở stack test tay.

### Sprint 6 · Trích xuất âm thanh MP3/WAV

#### VID-13 · Chọn định dạng và xác định track nguồn

- **FE** — Thêm đường dẫn `/video/extract-audio`, thẻ danh mục và đường quay về sau nhập mã mời. Dùng lại dropzone và preview video. Chọn **MP3** để có tệp nhỏ hoặc **WAV** để dùng trong trình chỉnh âm thanh. Ghi rõ công cụ lấy toàn bộ track mặc định. Với video trình duyệt không phát trước được, vẫn cho gửi MP4 để server kiểm tra.
- **BE** — Chỉ nhận `format=mp3` hoặc `format=wav`. Probe container/codec thật và ưu tiên track AAC có cờ mặc định, sau đó dùng track AAC đầu tiên nếu không có. Phạm vi đầu tiên nhận track mono hoặc stereo. Khi nguồn không có audio, codec không hỗ trợ hoặc track đã chọn vượt phạm vi kênh, worker trả mã lỗi ổn định để FE hiển thị thông báo tương ứng.
- **Nghiệm thu local** — UI hiện đúng khi cờ bật và trở về đúng trang sau mã mời beta. Với hai track có tần số khác nhau, test xác nhận chọn đúng track mặc định và đúng track đầu tiên khi bỏ cờ mặc định. MP4 không có track, codec lạ và file giả đuôi đều bị từ chối với lý do đúng. Track chứa im lặng vẫn được xử lý.

#### VID-14 · Xuất và tải MP3/WAV

- **FE** — Hiển thị định dạng đã chọn, dung lượng kết quả, nút tải tương ứng và thời gian còn lại. Đổi định dạng hoặc tệp nguồn đặt lại kết quả hiện trên Workspace. Chọn một định dạng cho mỗi lượt gửi.
- **BE** — Dùng FFmpeg chỉ chọn track đã probe. Xuất MP3 với `libmp3lame` ở 192 kb/s và WAV với PCM 16-bit `pcm_s16le` ở 48 kHz, giữ mono/stereo. Bỏ stream hình, phụ đề và metadata không cần thiết. Giới hạn đầu ra WAV đề xuất **120.000.000 byte**, kiểm tra sớm kích thước ước tính và kiểm tra lại số byte thực. Xác thực bằng `ffprobe` trước khi cấp kết quả và chỉ trả tên tệp, MIME và đường dẫn server ánh xạ từ định dạng trong job. [FFmpeg về chọn stream đầu ra](https://ffmpeg.org/ffmpeg.html#Stream-selection) · [Bộ mã hóa MP3 của FFmpeg](https://ffmpeg.org/ffmpeg-codecs.html#libmp3lame)
- **BE** — Mở rộng danh sách đầu ra hợp lệ của endpoint tải theo từng thao tác. Các job video cũ chỉ đọc `output.mp4`, job mới chỉ đọc `output.mp3` hoặc `output.wav` tương ứng. Giữ kiểm tra thư mục attempt, cookie phiên, `Content-Disposition`, TTL và chính sách cache.
- **Nghiệm thu local** — Tải và phát cả hai tệp trên Chrome. `ffprobe` tìm đúng một track audio, codec và số kênh kỳ vọng, không có video. So thời lượng với track audio nguồn, sai số tối đa 150 ms cho MP3 và 50 ms cho WAV trên bộ mẫu. Dùng mốc tiếng bíp đầu, giữa và cuối để phát hiện mất hoặc đảo đoạn. MIME, tên và số byte khớp với tệp tải xuống.

#### VID-15 · Hồi quy vòng đời và benchmark âm thanh

- **FE** — Kiểm tra điều hướng, tải MP3/WAV desktop/mobile, lỗi nguồn không có track, hủy và hết hạn. Sau TTL, kết quả cũ biến khỏi Workspace. Xác nhận bảy công cụ video đã triển khai vẫn hiện và chạy theo cờ hiện có.
- **BE** — Chạy cùng bộ QA cho nén mục tiêu và trích âm thanh. Đo MP3/WAV riêng trên clip ngắn và clip stereo gần 600 giây, ghi thời gian, RAM, số byte nguồn/kết quả và dung lượng tạm. Dùng stack QA TTL ngắn để kiểm tra thu hồi kết quả. Thử một job nén chạy cùng một job âm thanh chờ để xác nhận slot được giải phóng khi hủy, lỗi hoặc kết thúc.
- **Nghiệm thu local** — Cùng token và cùng tùy chọn trả một job, còn đổi mức hoặc định dạng trả `409`. Phiên khác nhận `404` khi đọc, hủy hoặc tải. Job đã hủy không tải được, job hết hạn trả `410`, và thư mục chứa nguồn lẫn đầu ra được dọn. Cả hai tính năng mới qua kiểm thử ở cờ bật/tắt, bộ VID-09 vẫn đạt và báo cáo benchmark được lưu cùng kế hoạch.

### Cách chạy và ghi nhận kết quả

1. Dùng stack test tay với BE cổng **3179** và FE cổng **3000**. Chạy `yarn dev` ở BE, `npm run dev` ở FE và trỏ `BACKEND_API_ORIGIN=http://127.0.0.1:3179`. Sau khi có hai cờ mới, bật từng cờ trên BE và rebuild local cho slice đang thử.
2. Tái sử dụng [lệnh QA và fixture VID-09](#13-vid-09-trên-local). Bổ sung fixture chữ nhỏ, clip nhiều chuyển động và track AAC mono/stereo có mốc bíp. Thêm một bản hai track khác tần số, ưu tiên track thứ hai bằng cờ mặc định.
3. BE thêm ca encode và kiểm tra artifact cho từng thao tác. Mở rộng [bộ vòng đời](../tests/video_lifecycle.py) và [script benchmark](../tests/video_benchmark.py) để chạy hai thao tác mới. FE thêm ca chọn tùy chọn, gửi job, tải và phát tệp trong bộ Workspace. Chạy lại typecheck ở hai repo, build frontend và kiểm tra hợp đồng đã đồng bộ.
4. Dùng stack QA riêng với TTL **25 giây** cho fixture ngắn đã xác nhận xử lý kịp, sweep **1 giây**. Chạy benchmark trên stack TTL thường để đo cả clip dài. Ghi phiên bản FFmpeg, trình duyệt, thời gian, bộ nhớ, byte và kết quả của từng ca. Tắt stack QA sau khi thử.

Các tính năng phụ đề, watermark, cắt âm thanh và chuyển đổi đa định dạng tiếp tục ở backlog. Sprint 5 và 6 kết thúc ở nghiệm thu local. Triển khai VPS nằm ngoài phạm vi hai sprint này.

### Sprint 5 · Chạy thử bản Nén theo dung lượng mục tiêu

Bật cờ trên backend local, rồi mở **Công cụ Video → Nén Video** ở frontend.

```sh
VIDEO_TARGET_COMPRESSION_ENABLED=1 VIDEO_REFRAME_ENABLED=1 VIDEO_EDITS_ENABLED=1 VIDEO_MERGE_ENABLED=1 VIDEO_CONVERT_ENABLED=1 yarn dev --build
```

```sh
# Backend
COMPOSE_PROJECT_NAME=file-tools-manual python3 tests/video_target.py http://127.0.0.1:3179
COMPOSE_PROJECT_NAME=file-tools-manual python3 tests/video_mp4.py http://127.0.0.1:3179

# Frontend, dùng fixture MP4 lớn hơn 1 MB và nhỏ hơn 25 MB
TEST_VIDEO_TARGET=/tmp/mediakit-vid09/mp4/nguon.mp4 node --test tests/video-target-workspace.mjs
```

Để lặp lại benchmark, dùng thư mục fixture VID-09 có `mp4/nguon.mp4` và `near-bytes.mp4`. Thêm `long.mp4` theo lệnh dưới đây. Bộ đo dùng thời gian upload đến sẵn sàng, RAM nhóm tiến trình lấy mẫu và số byte đọc/ghi thiết bị. So số byte thực tải với mức mục tiêu, rồi chạy `video_target.py` với đường dẫn từng clip để dùng `ffprobe` kiểm tra thời lượng.

```sh
docker exec -i file-tools-manual-media-worker-1 sh -s > /tmp/mediakit-vid09/long.mp4 <<'SH'
set -e
file=$(mktemp --suffix=.mp4)
trap 'rm -f "$file"' EXIT
ffmpeg -y -v error -f lavfi -i 'testsrc2=s=640x360:r=24:d=595' \
  -f lavfi -i 'sine=frequency=440:duration=595' -c:v libx264 -threads 2 \
  -preset ultrafast -crf 17 -pix_fmt yuv420p -c:a aac -movflags +faststart "$file"
cat "$file"
SH
MEDIA_WORKER_CONTAINER=file-tools-manual-media-worker-1 python3 -u tests/video_benchmark.py \
  http://127.0.0.1:3179 /tmp/mediakit-vid09 --target
```

### Kết quả Sprint 5 trên local

| Mẫu | Nguồn (byte) | Mục tiêu (byte) | Kết quả (byte) | Thời lượng đầu ra | Giây xử lý | RAM lấy mẫu (MiB) | Byte thiết bị đọc / ghi |
|---|---:|---:|---:|---|---:|---:|---:|
| Clip ngắn | 3,953,311 | 1,000,000 | 973,917 | 4 giây | 1.38 | 375 | 0 / 0 |
| Clip dài 640 × 360 | 181,538,991 | 25,000,000 | 23,214,185 | 595 giây | 21.14 | 339 | 0 / 35,577,856 |
| Clip 1080p60 | 243,565,058 | 25,000,000 | 23,756,249 | 44 giây | 19.77 | 416 | 0 / 0 |

Chrome thử tải và phát lại MP4 ở mức 1 MB, đối chiếu thời lượng với nguồn. Fixture dọc có metadata xoay giữ đúng hướng và nguồn không có tiếng vẫn không có audio. Đã thử mục tiêu thấp hơn ngân sách tối thiểu, bật/tắt cờ, token dùng lại, hủy trong cả hai lượt nén, quota chung, quyền tải và hết hạn trên stack QA. Cắt MP4 và hai preset cũ đều qua hồi quy.

Các mẫu gần giới hạn kích thước, FPS và thời lượng được đo riêng. Giữ giới hạn thử nghiệm hiện tại và mức sàn bitrate để từ chối mục tiêu quá thấp. Cần bộ mẫu đa dạng hơn để chốt ngưỡng chất lượng cho một lượt công bố rộng hơn.

### Sprint 6 · Chạy thử Trích xuất âm thanh trên local

Bật công cụ tại backend rồi mở **Công cụ Video → Trích xuất âm thanh**. MP3 là lựa chọn ban đầu. WAV 48 kHz, PCM 16-bit dành cho công việc chỉnh âm thanh. Mỗi lượt xuất một định dạng.

```sh
VIDEO_AUDIO_EXTRACT_ENABLED=1 VIDEO_TARGET_COMPRESSION_ENABLED=1 VIDEO_REFRAME_ENABLED=1 VIDEO_EDITS_ENABLED=1 VIDEO_MERGE_ENABLED=1 VIDEO_CONVERT_ENABLED=1 yarn dev --build
```

```sh
# Backend
COMPOSE_PROJECT_NAME=file-tools-manual python3 tests/video_audio.py http://127.0.0.1:3179 /tmp/mediakit-sprint6
COMPOSE_PROJECT_NAME=file-tools-manual python3 tests/video_audio.py http://127.0.0.1:3179 /tmp/mediakit-sprint6 --benchmark-fixture
MEDIA_WORKER_CONTAINER=file-tools-manual-media-worker-1 python3 tests/video_benchmark.py http://127.0.0.1:3179 /tmp/mediakit-sprint6 --audio

# Frontend
TEST_VIDEO_AUDIO=/tmp/mediakit-sprint6/two-tracks.mp4 node --test tests/video-audio-workspace.mjs
```

Bộ fixture dùng tín hiệu 400 Hz cho track đầu tiên và 900 Hz cho track thứ hai. Khi track thứ hai có cờ mặc định, cả MP3 và WAV cho tín hiệu 900 Hz. Bỏ cờ cho kết quả 400 Hz. Test đọc tín hiệu tại ba vị trí, kiểm tra codec và thời lượng, xử lý nguồn AAC mono im lặng và kiểm tra lỗi file sai định dạng, thiếu track hoặc codec ngoài phạm vi. Với MP4 phân mảnh, bộ lọc đồng bộ audio theo timestamp để giữ khoảng nghỉ giữa các frame.

Chrome desktop/mobile đã phát lại MP3 và WAV tải xuống, kiểm tra tên tệp, MIME và thời lượng. Stack QA TTL 25 giây xác nhận hủy job đang chờ và đang chạy, giới hạn hai slot dùng chung với Nén, quyền tải theo phiên, HTTP `410` và dọn dữ liệu. Bài kiểm thử với mã mời thật quay lại đúng trang Trích xuất âm thanh.

| Mẫu stereo | Định dạng | Byte nguồn | Byte đầu ra | Giây từ upload đến sẵn sàng | RAM lấy mẫu (MiB) | Byte thiết bị đọc / ghi |
|---|---|---:|---:|---:|---:|---:|
| 3 giây | MP3 | 104,398 | 73,773 | 0.24 | 72 | 0 / 0 |
| 3 giây | WAV | 104,398 | 577,614 | 0.25 | 68 | 0 / 0 |
| 595 giây | MP3 | 19,956,602 | 14,281,389 | 2.72 | 99 | 0 / 0 |
| 595 giây | WAV | 19,956,602 | 114,241,614 | 0.50 | 195 | 0 / 0 |

Các số đo dùng FFmpeg 5.1.9 trên Docker local, chưa tính thời gian tải tệp về trình duyệt. Mẫu WAV dài nằm dưới giới hạn đầu ra 120.000.000 byte. Nguồn ngoài MP4 AAC mono/stereo và thao tác chọn track thủ công nằm trong backlog.
