# Kế hoạch mở rộng công cụ Video của MediaKit

Kế hoạch này là đề xuất triển khai và nghiệm thu trên local. Mỗi slice có phần FE, BE và tiêu chí đạt. Kế hoạch giả định nhóm nhỏ có thể triển khai FE và BE song song sau khi chốt hợp đồng API của từng slice.

## 1. Phạm vi và thứ tự

| Sprint | Kết quả người dùng nhận được | Slice | Điều kiện qua sprint |
|---|---|---|---|
| 1 | Chuyển video từ điện thoại, trình duyệt và phần mềm ghi hình sang MP4 để chèn vào slide hoặc chia sẻ | VID-00 đến VID-02 | Mỗi cặp định dạng đầu vào được bật có mẫu chạy đạt. Cắt và Nén MP4 vẫn qua hồi quy. |
| 2 | Ghép nhiều clip thành một MP4 theo thứ tự đã chọn | VID-03 và VID-04 | Đúng thứ tự hình và tiếng. Hủy hoặc ngắt upload không để lại đầu vào dở dang hay giữ slot. |
| 3 | Xoay clip bị sai chiều và tải bản video đã bỏ tiếng | VID-05 và VID-06 | Hình đúng chiều trên cả nguồn có metadata xoay. Video tắt tiếng không có track âm thanh. |
| 4 | Đổi khung 16:9, 9:16, 1:1 với chế độ giữ đủ hình hoặc cắt đầy | VID-07 đến VID-09 | Vùng xem trước khớp với đầu ra. Bộ hồi quy UI và vòng đời job đều đạt trên local. |

MediaKit hiện có **Cắt Video** và **Nén Video** với hai preset Giữ chất lượng và Tệp nhỏ hơn. Đầu vào hiện tại là MP4 có video H.264 và âm thanh AAC nếu có. Một job nhận một tệp, kiểm tra tối đa 250 MB, 10 phút, 1080p và 60 FPS. Worker xuất MP4 và dùng quota, trạng thái, quyền tải, TTL chung. Xem [kiểm tra và xử lý video hiện tại](../src/features/media/ffmpeg.ts) và [worker video](../src/features/media/worker.ts).

Ưu tiên bốn sprint đầu là **MP4 đầu ra cho cả năm thao tác mới**. Xuất MOV/AVI/MKV/WebM, GIF, phụ đề và công cụ âm thanh có backlog riêng ở cuối kế hoạch.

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

## 8. Backlog sau Sprint 4

| Hướng mở rộng | Phạm vi đợt đầu |
|---|---|
| Phụ đề | Nhúng cứng SRT/VTT và duyệt dấu tiếng Việt. Sau đó thêm trích track phụ đề dạng chữ sang SRT/VTT. OCR chữ dính sẵn vào hình và tự nhận dạng lời nói cần thiết kế và bộ kiểm thử riêng. |
| Âm thanh | Trích/cắt MP3 và WAV trước. Tiếp theo là AAC/OGG, âm lượng, thêm/thay tiếng và lọc ồn nhẹ có nghe thử. |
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
