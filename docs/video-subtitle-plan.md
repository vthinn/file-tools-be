# MediaKit · Kế hoạch tạo và dịch phụ đề video tự động

**Bản 1.0 · 18/12/2026 · Đã triển khai và kiểm thử local · Chờ duyệt commit**
**Phạm vi** · Một kế hoạch chung cho Backend, dịch vụ dịch nội bộ và Frontend. Nghiệm thu local trên laptop.
**Mốc tiếp theo** · Chủ dự án đã duyệt triển khai v1.0. Mã nằm trên nhánh feat/video-subtitles ở cả hai repo và đang chờ duyệt commit riêng.

## 1. Kết quả cần đạt

Người dùng tải lên một video, chọn tiếng Việt hoặc tiếng Anh và nhận một MP4 đã in phụ đề. MediaKit hỏi thêm khi cần chọn track hoặc xác nhận ngôn ngữ. Mọi xử lý nội dung chạy trên máy do chủ dự án quản lý. Dịch vụ dịch văn bản có thể phục vụ dự án khác qua API riêng.

### Quyết định đã chốt qua 19 câu hỏi

| Tình huống | Hành vi MVP |
|---|---|
| Đầu vào | Một file MP4 hoặc MKV và `target_language` là `vi` hoặc `en`, độc lập với ngôn ngữ giao diện. Giới hạn thử 250.000.000 byte, 600 giây, cạnh dài ≤ 1920, cạnh ngắn ≤ 1080, tối đa 60 fps. Mọi điều chỉnh dựa trên số đo và cần thống nhất lại. |
| Có track văn bản | Ưu tiên track chữ. Nhiều track thì cho chọn theo tên, ngôn ngữ, số thứ tự. Nhận diện ngôn ngữ từ nội dung track đã chọn. Nếu quá ít chữ, giữ file và lựa chọn, hỏi ngôn ngữ gốc. Nếu trùng đích, kết thúc và giải thích. Nếu khác và hỗ trợ, in câu gốc ở trên, bản dịch ở dưới. |
| Âm thanh khi dịch track chữ | Nhiều track thì cho chọn một, chọn sẵn track mặc định phù hợp. Gộp lựa chọn với track chữ trên cùng màn hình. Một track thì tự giữ. Nếu video vốn im lặng, xuất MP4 im lặng. |
| Thiếu track phụ đề hoặc chỉ có track ảnh | Dùng Faster-Whisper trên lời nói. Với track ảnh, báo rõ phụ đề mới lấy từ lời nói. Nhiều track audio phù hợp thì yêu cầu chọn một, đánh dấu mặc định. Một track thì tự chọn. Chỉ giữ track được dùng cho STT. Thiếu audio hoặc không có lời nói thì dừng trước dịch. |
| Kết quả STT | Lời nói cùng đích thì in bản chép lời, bỏ qua dịch. Khác đích thì chỉ in bản dịch. |
| Phạm vi dịch | Anh → Việt, Việt → Anh, Nhật → Việt, Nhật → Anh. Cặp khác thì dừng, nêu nguồn và đích trước khi dịch. Dịch nội bộ bằng mô hình có sẵn, có thể thay hoặc tinh chỉnh về sau. Chỉ dùng trọng số và thư viện cho phép dùng thương mại. Quyết định này thay phương án API ngoài trước đó. |
| Vị trí và thời gian | Kiểm tra chữ in sẵn trong cả hai nhánh. Ưu tiên dưới, chuyển lên trên khi dưới bị che. Dừng trước dịch nếu chưa xác định được vùng an toàn. Câu dài chia theo ý thành từng cặp trong thời gian gốc, mỗi lượt một dòng gốc trên một dòng dịch, không lấn câu sau. |
| Vòng đời | Hạn 1 giờ từ lúc tải xong, gồm cả thời gian chờ, xử lý và tải kết quả. Hiển thị giờ hết hạn cạnh **Tiếp tục**. Khi chờ, giữ quota và nhường worker. Tiếp tục cùng file và job. |
| Đầu ra | Một MP4 có chữ in trực tiếp bằng FFmpeg/libass. Giữ giao diện Việt/Anh, quyền tải, hủy và dọn file của MediaKit. |

**Sau MVP** · Phụ đề bật/tắt, tải SRT riêng, OCR để dịch track ảnh, dịch nhiều ngôn ngữ trong cùng track, trình sửa câu, lưu bộ nhớ dịch dài hạn, tinh chỉnh, huấn luyện, mở rộng cặp dịch, triển khai VPS. Công việc tải video từ URL có vòng đời riêng.

## 2. Dữ kiện và điểm tích hợp

- **BE** ở `file-tools-backend`, nhánh `feat/video-download-options` tại `e7a47b8`. Cây làm việc sạch trước khi thêm kế hoạch. **FE** ở `file-tools-frontend`, cùng tên nhánh tại `4261de1`. FE có thay đổi local `next-env.d.ts`. Cả hai có stash `Local changes before download UX`. Hai mốc mới hơn file bàn giao. Giữ nguyên index, stash và công việc URL. Sau duyệt, xác định nền nhánh chứa các phụ thuộc cần dùng và tạo nhánh tính năng riêng nếu cần. Kiểm tra diff từng repo so với nền đó.
- Đã đọc `AGENTS.md` của cả hai repo. Trước chỉnh code, đọc hướng dẫn Next.js tương ứng trong `node_modules/next/dist/docs/`. Dùng npm và lockfile của dự án cho dependencies. BE chạy stack local qua `yarn dev`, FE qua `npm run dev`. Đối chiếu [kế hoạch video](video-expansion-plan.md), [kế hoạch Việt/Anh](vi-en-language-plan.md) và [quy ước UI](../../file-tools-frontend/docs/ux-design.md).
- Đồ thị AST Graphify cục bộ trong thư mục tạm bao phủ 74 file FE và 78 file BE. Đã đối chiếu trực tiếp luồng upload tại [VideoTool](../../file-tools-frontend/src/features/media/video-tool.tsx), [API video](../src/app/api/video/route.ts), [upload](../src/features/media/upload.ts), [worker](../src/features/media/worker.ts) và [quyền nhận kết quả](../src/app/api/video/result/route.ts). FE mở phiên, tạo token, POST file, GET khoảng 1,25 giây/lần, DELETE để hủy và tải khi sẵn sàng.
- [jobs.ts](../src/features/media/jobs.ts) tìm trong `video-mp4` và `video-download`. [quota.ts](../src/features/job-runtime/quota.ts) dùng chính hàm tìm này để đối soát. [queue.ts](../src/features/job-runtime/queue.ts) mặc định thử hai lần, ánh xạ mọi job completed thành ready. [ffmpeg.ts](../src/features/media/ffmpeg.ts) đã đọc streams nhưng `inspectInput` chỉ trả thông tin video/audio. Hai bản `media/contract.ts` đang gắn stage với luồng tải URL. Phải mở rộng đủ cả bốn điểm.
- Cấu hình [Compose](../compose.yaml) hiện giới hạn media-worker 2 CPU, 1 GiB RAM, concurrency 1. Redis, API và worker dùng mạng jobs, volume media-data. Giới hạn phiên hiện tại 2 job đang hoạt động, 12 lượt gửi/giờ. Đầu vào proxy FE và Caddy đã đủ cho 250 MB.
- Hai tài liệu ngoài repo [LinguaKit v2](../../LinguaKit-Implementation-Plan.md) và [thiết kế phụ đề](../../LinguaKit-Subtitle-Blueprint.md) gợi ý API văn bản, xử lý theo lô và đánh giá từng chiều. Chỉ đưa phần dịch văn bản nội bộ cần cho MediaKit vào lần duyệt này. Các lựa chọn kỹ thuật ở phần sau là đề xuất chờ duyệt.

## 3. Backend và Queue/Worker

### Luồng đề xuất

```mermaid
flowchart TD
  FE["FE gửi file và ngôn ngữ đích"] --> API["API xác minh phiên, quota, ghi input"]
  API --> Q["BullMQ video-subtitles trên Redis"]
  Q --> P["Worker đọc checkpoint và FFprobe"]
  P --> T{"Có track văn bản?"}
  T -->|Có| X["Chọn track chữ và audio nếu cần"]
  T -->|Không| A["Chọn audio nếu cần, báo nguồn STT"]
  X --> L["Trích câu và nhận diện ngôn ngữ từ chữ"]
  L -->|Ít chữ| W["Chờ xác nhận ngôn ngữ"]
  W --> D{"Đối chiếu nguồn với đích"}
  L -->|Đủ chữ| D
  A --> S["Tách audio, phát hiện lời nói, STT"]
  S -->|Có lời| D
  S -->|Thiếu âm thanh hoặc lời nói| N["Dừng có lý do"]
  D -->|Track chữ cùng đích hoặc cặp ngoài phạm vi| N
  D -->|STT cùng đích hoặc cần dịch| B{"Có vùng trống dưới hoặc trên?"}
  B -->|Không chắc| N
  B -->|Có| M{"Cần dịch?"}
  M -->|Có| G["Dịch nội bộ theo lô và kiểm tra ID"]
  M -->|Không| R["Dựng ASS, in chữ vào MP4"]
  G --> R
  R --> V["FFprobe kiểm tra, cấp quyền tải"]
```

| Tổ chức | Đánh đổi | Quyết định đề xuất |
|---|---|---|
| Dùng chung `video-mp4` | Ít tiến trình, nhưng một job STT hoặc render dài giữ khe duy nhất của cắt và nén | Loại cho MVP |
| Một queue phụ đề riêng với một worker điều phối tuần tự | Cách ly hàng đợi, dùng một mã job và một thư mục. Vẫn chia sẻ tài nguyên vật lý với Docker và ứng dụng khác | Chọn cho laptop, concurrency 1. Chỉ một bước AI nặng mỗi lần. Đo khi có hai yêu cầu. |
| Tách queue STT, dịch và render | Có thể điều chỉnh số worker theo bước. Phải đồng bộ hủy, hạn và kết quả nhiều job con | Xem xét khi số liệu cho thấy nghẽn ở một bước và máy còn tài nguyên |

Worker Node/TypeScript chạy trong Compose, truy cập cùng volume. FFmpeg, FFprobe, Python và Faster-Whisper chạy trong image chuyên cho phụ đề. Dịch vụ dịch tách tiến trình, chỉ nhận văn bản trên mạng nội bộ, concurrency 1. Đề xuất chạy CPU ARM64 qua Compose trước để tái hiện dễ dàng. Đo khả năng chạy INT8 thực tế của CTranslate2 và bộ nhớ Docker. Nếu CPU dịch quá chậm, thử llama.cpp native trên Mac với tăng tốc phần cứng và kết nối nội bộ được giới hạn, đo lại cùng mẫu rồi mới chọn cấu hình. Giới hạn CPU/RAM của worker video hiện có chỉ là mốc tham chiếu.

### Trạng thái công khai và cách chờ

```mermaid
stateDiagram-v2
  [*] --> queued
  queued --> running
  running --> needs_input : Cần lựa chọn
  needs_input --> queued : Tiếp tục hợp lệ
  running --> queued : Thử lại có giới hạn
  running --> ready : Tệp đã kiểm tra
  running --> stopped : Dừng nghiệp vụ
  running --> failed : Lỗi kỹ thuật
  queued --> cancelled
  running --> cancelled
  needs_input --> cancelled
  queued --> expired
  running --> expired
  needs_input --> expired
  ready --> expired
```

1. **Một lần gửi, một quota.** Dùng token 64 ký tự hex, `jobId` hiện có và thành viên `video:<id>`. Phiên phải hợp lệ. Ghi upload theo luồng, giới hạn cả khi thiếu Content-Length, kiểm tra container, lưu lựa chọn, phiên sở hữu và dấu vân tay file vào vùng tạm rồi công bố input nguyên tử. Đặt `expiresAt` bằng thời điểm hoàn tất upload cộng 3.600.000 ms. Retry cùng token, cùng chủ và nội dung trả lại job. Sai file, tool hoặc đích trả 409. Không ghi đè file đã có khi hai POST đua nhau.
2. **Chờ lựa chọn.** Ghi yêu cầu và số phiên bản `revision` vào Redis. Chuyển job sang delayed với mốc hết hạn bằng `moveToDelayed(expiresAt, token)` rồi thoát bằng `DelayedError`. Chỉ trả `needs_input` khi đã nhường worker. Khi khởi động lại, khôi phục bước từ dữ liệu đã lưu. Giữ cùng job chưa hoàn thành để đối soát quota đúng. [BullMQ về luồng nhiều bước](https://docs.bullmq.io/patterns/process-step-jobs)
3. **Tiếp tục.** Kiểm tra chủ, hạn, trạng thái và ID trong manifest. Ghi lựa chọn bằng thao tác Redis nguyên tử có kiểm tra revision. Đánh dấu cần đánh thức rồi gọi `promote()`. Nếu tiến trình chết giữa hai bước, tác vụ đối soát khôi phục các lần đánh thức còn thiếu. Cùng revision và cùng câu trả lời trả trạng thái hiện tại, câu trả lời xung đột trả 409. Tiếp tục không tính lại quota, không tăng bộ đếm lỗi. Track đã chọn vẫn giữ khi hỏi thêm ngôn ngữ.
4. **Kết thúc.** Kết quả BullMQ có nhánh `file` hoặc `stopped`. Ánh xạ riêng cho phụ đề trước quy tắc completed → ready. Lỗi dữ liệu vĩnh viễn kết thúc ngay. Lỗi tạm thời cho phép tối đa một lần thử lại sau 2 giây nếu còn hạn. Kiểm tra lại checkpoint trước mỗi bước. Bảo đảm `DelayedError` không bị xử lý như lỗi render. Giải phóng quota hoạt động khi kết thúc, giữ số lượt theo giờ.
5. **Hủy và hết hạn.** DELETE ghi dấu hủy theo cơ chế hiện có và chốt trạng thái một lần, đánh thức job đang chờ để kết thúc, ngắt tiến trình con và yêu cầu dịch. Kiểm tra hủy, hạn và quyền ghi của lần chạy trước khi xuất từng checkpoint cũng như công bố kết quả. Hủy và hoàn tất đồng thời chỉ một phía thắng. Từ hạn trở đi chặn tải ngay, dọn input, audio, transcript, ASS, bản dịch, file lỗi và output ở lượt quét kế tiếp. Dùng chung bộ dọn với mốc upload bất biến cho cả MKV. Xóa cả dữ liệu lựa chọn, tên track và cache dịch có nội dung theo hạn. Redis chỉ giữ metadata tối thiểu cho phản hồi hết hạn.

## 4. Hợp đồng API và lưu trữ

### FE ↔ BE

Các route video dùng cookie phiên và `X-Job-Token`, trả `no-store`. Bảo toàn hợp đồng của công cụ cũ. Tách kiểu trạng thái phụ đề có trường phân biệt để FE kiểm tra đúng tập stage và kết quả. Hai repo dùng cùng bộ mẫu JSON để phát hiện lệch kiểu.

| Yêu cầu | Phản hồi và quy tắc |
|---|---|
| `GET /api/capabilities` | Thêm `videoSubtitles`, mặc định tắt. Bật local sau khi kiểm tra phụ thuộc. Khi đóng nhận mới vẫn cho truy vấn, hủy và tải job còn hạn. |
| `POST /api/video?tool=subtitles&target_language=vi` | Một body `application/octet-stream` và `X-File-Name` mã hóa như FE hiện tại. Chỉ nhận vi/en và đúng một file. Trả 202 kèm `state` và `expiresAt`. Nếu nhận lại yêu cầu đã thành công, FE đồng bộ bằng GET. |
| `GET /api/video` | `state`, `expiresAt` theo Unix ms và `revision`. Khi chạy thêm `stage`, `progress?`, `sourceKind?`, `sourceLanguage?`, `noticeCode?`. Khi chờ có `input`. Khi dừng có `reasonCode`, khi lỗi có `errorCode`, `errorParams?`. Khi sẵn sàng có dung lượng, loại nguồn và ngôn ngữ. |
| `POST /api/video/continue` | JSON chỉ gồm revision và trường đang được hỏi. Xác thực bằng danh sách ID của job. Trả 202 khi nhận lựa chọn, GET lấy bước hiện hành. Cho phép vòng chờ thứ hai để xác nhận ngôn ngữ. |
| `DELETE /api/video` | Hủy khi queued, running hoặc needs_input. Hủy lại trả trạng thái đã hủy. Nếu đã hoàn thành trả 409 để FE cập nhật. |
| `GET /api/video/result` | Chỉ chủ phiên, đúng token, còn hạn, trạng thái ready, đường dẫn do server tạo `attempt-…/output.mp4`. Trả `video/mp4` dưới dạng tệp đính kèm. Kiểm tra tương đương với luồng tải POST sẵn có. |

Ví dụ một phản hồi khi cần chọn hai track và nội dung gửi tiếp tương ứng. ID là chỉ số stream FFprobe của chính file này. Tên và nhãn metadata chỉ dùng để gợi ý.

```json
{
  "state": "needs_input",
  "revision": 1,
  "expiresAt": 1797577200000,
  "input": {
    "kind": "tracks",
    "subtitleTracks": [
      {"id": 3, "language": "en", "title": "English"},
      {"id": 4, "language": "ja", "title": "日本語"}
    ],
    "audioTracks": [
      {"id": 1, "language": "ja", "default": true},
      {"id": 2, "language": "en", "default": false}
    ]
  }
}
```

```json
{"revision": 1, "subtitleTrackId": 3, "audioTrackId": 1}
```

Khi `input.kind` là `source_language`, gửi `revision` mới và `sourceLanguage`. Hiển thị Việt, Anh, Nhật và lựa chọn ngôn ngữ khác để người dùng có thể báo trường hợp ngoài phạm vi. Lựa chọn khác dẫn tới dừng có giải thích. Trả lỗi 400 cho tham số sai, 401 khi cần phiên, 404 khi job không thuộc phiên hoặc công cụ tắt lúc tạo, 409 nếu xung đột hoặc chưa có kết quả, 410 khi tiếp tục/tải quá hạn, 413 quá dung lượng, 422 tệp hoặc lựa chọn không hợp lệ, 429 vượt quota, 503 khi hạ tầng tạm gián đoạn. GET trạng thái của job đã nhận trả trạng thái nghiệp vụ kể cả khi job thất bại.

| Nhóm | Mã đề xuất và hành động |
|---|---|
| Dừng hợp lệ | `ALREADY_TARGET`, `UNSUPPORTED_PAIR`, `NO_AUDIO`, `NO_SPEECH`, `NO_SAFE_POSITION`, `NO_USABLE_TEXT`. Hiển thị lý do theo locale, cho chọn video mới. Không gọi dịch, không cấp file, không retry. |
| Dữ liệu không xử lý được | `UNSUPPORTED_CODEC`, `VIDEO_LIMIT`, `INVALID_TIMELINE`, `LAYOUT_UNREADABLE`. Chỉ rõ track hoặc giới hạn. Giữ nguyên video gốc. |
| Lỗi vận hành | `STT_FAILED`, `TRANSLATION_UNAVAILABLE`, `TRANSLATION_INVALID`, `RENDER_FAILED`, `OUTPUT_INVALID`. Chỉ retry lỗi tạm thời. Tách mất kết nối khi thăm dò khỏi thất bại của job. |
| Thông báo | `IMAGE_TRACK_USING_SPEECH` và `SPEECH_SOURCE` cho biết nguồn phụ đề. Trường hợp thiếu hoặc sai codec khác với video vốn không có audio. |

### Tiến độ và dữ liệu trung gian

- Đề xuất khoảng tiến độ `probe` 0–5%, `extract` 5–15%, `transcribe` hoặc `detect_language` 15–40%, `placement` 40–50%, `translate` 50–75%, `layout` 75–80%, `render` 80–97%, `verify` 97–99%. Dựa trên thời gian audio đã xử lý, số khung đã xét, số câu đã xác nhận và mốc encode FFmpeg. Chuyển qua bước đã bỏ qua, bảo đảm đơn điệu qua retry. Bước chưa đo được dùng chỉ báo chờ. Khi ready thay thanh tiến độ bằng nút tải.
- Trong `MEDIA_DIR/<id>/`, dùng `input/source.mp4` hoặc `input/source.mkv` cùng `options.json`, `probe.json`, `checkpoints/`, `attempt-*/`. Bộ dọn phải hiểu hai tên input. Lưu dấu mốc mỗi lần kiểm tra xong một bước bằng ghi file tạm rồi đổi tên. Đặt quyền riêng cho thư mục, xóa audio và khung tạm ngay khi có thể. Chỉ trả danh sách track cần thiết cho chủ phiên.
- Mỗi câu có `id` ổn định theo track và thứ tự, `startMs`, `endMs`, `sourceText`, `translatedText?`, `sourceKind`, `language`. Mốc thời gian tính bằng số nguyên theo trục phát video sau hiệu chỉnh offset. Lưu kết quả mỗi lô đã xác thực bên ngoài thư mục của lần render. Ràng buộc cache với job, dấu vân tay input, track, cặp dịch, phiên bản model, mẫu lệnh, quy tắc phân đoạn và nội dung lô.
- Khi worker chạy lại, xác minh dấu vân tay và tệp hoàn chỉnh. Khóa theo job và lần chạy để chặn ghi muộn sau mất lock. Nếu render lỗi, dùng lại bản dịch hợp lệ. Tách khóa yêu cầu dịch khỏi token tải. Log chỉ gồm mã bước, thời gian, kích thước, số câu và lỗi đã lọc. Không đưa văn bản, đường dẫn riêng, token hay khóa ứng dụng vào log.

## 5. Máy thử, mô hình và dịch vụ dịch dùng chung

**Đã kiểm tra tại máy** · Apple M4, 10 CPU logic, arm64, bộ nhớ hợp nhất 16 GiB, macOS 15.7.7, ổ dữ liệu còn khoảng 104 GiB khi khảo sát. Docker CLI đã có, daemon chưa kết nối được. Cần đo hạn mức máy ảo, áp lực bộ nhớ và swap khi stack thực sự chạy. FFmpeg, FFprobe, Tesseract và llama-server chưa có trên PATH của host lúc kiểm tra. Ưu tiên đóng gói theo image. Hai tệp trọng số chính chiếm khoảng 2,98 GB trên đĩa. RAM còn phụ thuộc runtime, bộ nhớ ngữ cảnh, giải mã video và các container khác.

### Các ứng viên đã kiểm tra giấy phép

| Thành phần | Bằng chứng | Lựa chọn thử |
|---|---|---|
| STT đa ngôn ngữ | [Systran/faster-whisper-small](https://huggingface.co/Systran/faster-whisper-small/tree/536b0662742c02347bc0e980a01041f333bce120) và [trọng số Whisper gốc](https://github.com/openai/whisper#license) theo MIT. [Faster-Whisper](https://github.com/SYSTRAN/faster-whisper/blob/master/LICENSE) và [CTranslate2](https://github.com/OpenNMT/CTranslate2/blob/master/LICENSE) theo MIT. | `model.bin` 483.546.902 byte. Thử CPU INT8, `task=transcribe`, giữ từng đoạn và đo thời gian từ khi nạp. |
| Dịch nội bộ | [Qwen3-4B-GGUF](https://huggingface.co/Qwen/Qwen3-4B-GGUF/tree/bc640142c66e1fdd12af0bd68f40445458f3869b) có [LICENSE Apache 2.0](https://huggingface.co/Qwen/Qwen3-4B-GGUF/blob/bc640142c66e1fdd12af0bd68f40445458f3869b/LICENSE). [llama.cpp](https://github.com/ggml-org/llama.cpp/blob/master/LICENSE) theo MIT. | `Qwen3-4B-Q4_K_M.gguf` 2.497.280.256 byte. Thử chế độ tắt suy luận dài, giới hạn ngữ cảnh và đầu ra theo lô. Đo riêng bốn chiều. |
| Phát hiện lời nói, ngôn ngữ và chữ trên hình | [Silero VAD](https://github.com/snakers4/silero-vad/blob/master/LICENSE) và [ONNX Runtime](https://github.com/microsoft/onnxruntime/blob/main/LICENSE) theo MIT. [Lingua](https://github.com/pemistahl/lingua-py), [Tesseract](https://github.com/tesseract-ocr/tesseract) và [tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast) công bố Apache 2.0. | Đối chiếu thêm nguồn gốc dữ liệu ngôn ngữ, VAD đóng gói, bộ OCR eng/vie/jpn và font cụ thể tại phiên bản sẽ khóa trước khi dùng. |

Hai giấy phép chính cho phép sử dụng thương mại theo các điều kiện tương ứng. Khi phân phối, giữ bản quyền và văn bản giấy phép, kèm thông báo áp dụng, ghi thay đổi và giữ NOTICE nếu có theo từng giấy phép. Chốt danh mục phiên bản thư viện, dữ liệu phụ trợ, font và cấu hình bản dựng FFmpeg/libass trước đóng gói. Chỉ đưa bản phân phối đạt điều kiện vào MVP. [MIT](https://opensource.org/license/mit) · [Apache 2.0, mục 2–4](https://www.apache.org/licenses/LICENSE-2.0)

**Dấu kiểm tra từ metadata kho trọng số** · SHA-256 dự kiến cho `model.bin` là `3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671`, cho GGUF là `7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5`. Sau duyệt mới tải, kiểm tra từng tệp thực, khóa revision và tokenizer, lưu ngoài Git, mount chỉ đọc. Thử toàn bộ luồng khi ngắt Internet. Khi thiếu mô hình thì báo chưa sẵn sàng.

**So sánh STT** · Faster-Whisper dùng tài nguyên máy và cần đo tốc độ nạp, chất lượng, RAM, thời gian xếp hàng. Dịch vụ Whisper qua API có thể giảm phần tính toán cục bộ nhưng cần gửi audio, chịu độ trễ mạng, hạn mức và phí theo sử dụng. Quyết định xử lý nội bộ loại phương án đó và mọi đường chuyển sang dịch vụ bên ngoài khi lỗi. [Tài liệu Faster-Whisper](https://github.com/SYSTRAN/faster-whisper) · [API nhận dạng giọng nói](https://developers.openai.com/api/docs/guides/speech-to-text)

### Giao diện dịch đề xuất

Đặt gói độc lập tại `services/linguakit/` của BE trong MVP để hai repo có thể chạy local cùng nhau. Gói có manifest, cấu hình, test và image riêng. Tách khỏi mã Next.js và BullMQ của MediaKit để có thể đưa sang dự án LinguaKit độc lập sau này. Giao diện đồng bộ theo lô nhỏ, dùng mạng nội bộ và khóa ứng dụng. Dịch vụ chỉ thấy văn bản đã chuẩn hóa kèm ID, hướng dịch và ngữ cảnh cần thiết.

- `GET /v1/capabilities` trả phiên bản API, trạng thái sẵn sàng, phiên bản model, cặp ngôn ngữ và giới hạn lô. `POST /v1/translations` nhận `sourceLanguage`, `targetLanguage`, `items[{id,text}]`, `context?`, `style` và header `Idempotency-Key`. Trả `requestId`, `modelRevision`, `items[{id,text}]` và cảnh báo. Ví dụ `id=s17`, “See you tomorrow” → `id=s17`, “Hẹn gặp bạn ngày mai”. MediaKit giữ timestamp và thông tin video.
- Chia theo lượt thoại và khoảng ngắt, bắt đầu thử 8–12 câu/lô, hạ số câu theo ngân sách token. Giữ tên riêng, số, phủ định, xưng hô và câu lân cận khi cần. Đánh dấu ngữ cảnh chỉ đọc. Đầu vào là dữ liệu văn bản, chặn chỉ dẫn nhúng thay đổi nhiệm vụ và giới hạn độ dài. Chỉ nhận cấu trúc JSON đã định.
- Đối chiếu đúng tập ID, đủ số câu, duy nhất, văn bản hợp lệ và đúng ngôn ngữ khi đủ bằng chứng. Ghép bằng ID kể cả khi phản hồi đảo thứ tự. Kiểm tra số và ký hiệu quan trọng. Với lỗi, giữ câu hợp lệ, dịch lại phần lỗi bằng lô nhỏ một lần. Nếu vẫn sai thì trả lỗi có mã, không công bố video thiếu câu.
- Khóa theo ứng dụng và yêu cầu ổn định. Cùng khóa khác dữ liệu trả 409. Hợp nhất yêu cầu đang chạy và giữ kết quả tạm đến hạn của job, xóa khi hủy. Timeout sau khi gửi thì truy vấn lại qua cùng khóa. Nếu mất cả tiến trình lẫn checkpoint trước lúc ghi, có thể phải tính lại lô chưa xác nhận. Chỉ chấp nhận một kết quả hợp lệ mỗi lô. Không có phí API ngoài. Tách quota người dùng khỏi số lần worker thử lại.

## 6. Xử lý video, bố cục và đồng bộ

1. **FFprobe.** Chỉ đọc file do server tạo, ép demuxer theo container đã kiểm tra, giới hạn thời gian và kích thước metadata. Lấy stream index, codec, language, title, default, forced, thời lượng, điểm bắt đầu, time base, tỷ lệ điểm ảnh và rotation. Bỏ ảnh bìa. Đề xuất thử trước MP4 H.264/AAC, MKV H.264 hoặc VP9 với AAC/Opus theo profile chuyển đổi hiện có, cùng video im lặng. Phụ đề chữ thử `mov_text`, SubRip, ASS/SSA và WebVTT khi container hỗ trợ. Phân biệt PGS/DVD/DVB dạng ảnh với codec lạ. Báo chính xác track chưa hỗ trợ, tránh biến lỗi đọc track thành quyết định chạy STT. Không chọn nhầm audio đầu tiên khi track sau mới phù hợp.
2. **Chuẩn hóa.** Trích đúng stream index đã xác thực, bỏ chỉ thị định dạng ASS/HTML của nguồn, giữ văn bản Unicode, dấu và ngắt ý. Dùng mẫu đầu, giữa, cuối để phát hiện ngôn ngữ ngoài ba nguồn dự kiến. Nhãn track chỉ là gợi ý. Track trắng hoàn toàn thì dừng với lý do, track ngắn hoặc mơ hồ thì hỏi. Với STT, tách PCM mono 16 kHz cho nhận dạng, giữ audio gốc riêng để xuất. Dùng VAD, bảo toàn độ lệch và khoảng lặng, kiểm tra transcript trắng hoặc lời giả trên nhạc nền. Nếu STT thiếu chắc chắn về ngôn ngữ dù có lời, đề xuất dùng lại màn hình xác nhận.
3. **Tránh đè chữ trước dịch.** Tính vùng đặt trên/dưới đủ cho một hoặc hai dòng sau rotation. Trên các khoảng có câu, kiểm tra khung ở đầu, giữa, cuối, chuyển cảnh và mẫu định kỳ. Kết hợp vùng nét chữ với hộp OCR, thử quét nhanh dải trên/dưới ở độ phân giải thấp và tăng mật độ nơi thay đổi. Thử trước một vị trí ổn định cho cả video. Chỉ chọn dưới khi đủ trống trên mọi khoảng cần in, sau đó thử trên. Nếu chưa đủ bằng chứng, dừng `NO_SAFE_POSITION`. Đo cả bỏ sót chữ thoáng qua và dừng nhầm trên nền nhiều chi tiết. Lấy mẫu có thể bỏ sót chữ ngắn. Kiểm tra lại hộp chữ thực khi dựng, chặn xuất nếu vượt vùng đã duyệt.
4. **Dàn câu.** Tính độ rộng theo font, kích thước hiển thị và lề an toàn. Mốc thử ban đầu là rộng tối đa 90% khung, khoảng 42 ký tự Latin hoặc 20 ký tự Nhật mỗi dòng, ưu tiên độ rộng đo thực. Thử mục tiêu ≤ 17 ký tự Latin/giây và ≤ 9 ký tự Nhật/giây, lấy thời gian cần đọc dài hơn của hai dòng làm mốc. Đây là ngưỡng hiệu chỉnh qua video mẫu. Với câu dài, ghép các cụm gốc và dịch theo ý, xác thực khi ghép lại đủ nội dung. Dùng mốc từ nếu có, nếu thiếu thì chia theo tỉ trọng thời gian đọc trong khoảng gốc. Tránh cắt tên riêng, số và cụm dấu tiếng Việt.
5. **Trục thời gian.** Sắp theo thời gian, xử lý mốc âm, trùng, khoảng rỗng và cue chồng. Giới hạn cuối bằng mốc câu kế và độ dài video. Với lời đồng thời, thử gom trong cùng khoảng nếu vẫn đọc được. Khi lượng tử hóa sang ASS, kiểm tra lại `0 ≤ start < end ≤ nextStart`. Nếu không thể giữ nghĩa, cỡ chữ và thời gian, báo lỗi bố cục cụ thể. Không âm thầm bỏ câu hoặc kéo dài sang câu khác.
6. **Xuất.** Sinh ASS từ dữ liệu sạch, escape ký tự điều khiển, dùng font đủ dấu Việt và chữ Nhật, xử lý xoay đúng một lần. Ánh xạ video và đúng một audio đã chọn nếu có. In chữ bằng libass, xuất MP4 H.264, yuv420p, AAC nếu có tiếng, faststart, không kèm track nhúng cũ. Kiểm tra image có filter, encoder và font khi khởi động. Soft-sub cho phép bật/tắt và có thể tránh mã hóa lại, nhưng trình phát quyết định cách hiện kiểu chữ, vị trí và ngắt dòng. Hard-sub đã chốt giữ bố cục khi phát lại với chi phí encode và chữ cố định. [Bộ lọc FFmpeg](https://ffmpeg.org/ffmpeg-filters.html#subtitles-1)
7. **Xác minh.** FFprobe kiểm tra container, số stream, codec, hướng, kích thước, thời lượng và audio phù hợp. Đối chiếu tiếng với track đã chọn bằng mẫu âm thanh phân biệt. Xem khung trước, trong, sau các cue và phát lại trên QuickTime cùng trình duyệt. Chỉ cấp quyền tải sau khi kiểm tra tự động đạt. FFprobe riêng lẻ không xác nhận được nội dung chữ đã in.

## 7. Trải nghiệm Frontend

- **Vào công cụ.** Thẻ “Tạo và dịch phụ đề” trong nhóm Video, trang `/video/subtitles` theo capability. Tái sử dụng điều hướng, ToolHeading, ToolWorkspace, JobProgress và hệ thống ngôn ngữ. Tạo component riêng cho trạng thái chờ. Giữ giao diện mặc định tiếng Việt và lựa chọn giao diện đã lưu.
- **Trước gửi.** Một file, giới hạn rõ, chọn ngôn ngữ đích độc lập. Nêu phụ đề được in cố định, nội dung xử lý trên hạ tầng MediaKit và giờ hết hạn tính từ khi tải xong. Nếu trình duyệt không phát được MKV, hiển thị tên và dung lượng, cho tiếp tục để BE kiểm tra. Đổi tệp hoặc đích tạo yêu cầu mới. Mất phản hồi upload thì dùng lại token cũ.
- **Chờ và chạy.** Dùng nhãn từng giai đoạn. Chỉ hiện thanh và phần trăm khi running có số đo. Khi cần chọn, hiển thị danh sách track đã lọc, đánh dấu mặc định, gộp các lựa chọn liên quan, giờ hết hạn theo giờ máy, **Tiếp tục** và **Hủy**. Khóa gửi lặp. Dùng revision để bỏ phản hồi cũ, kiểm tra lại khi tab hoạt động trở lại. Token giữ trong bộ nhớ theo quy ước FE. Việc quay lại sau khi đóng hoặc tải lại tab nằm ngoài cam kết tiếp tục trong cùng màn hình.
- **Kết thúc.** Hiển thị thông báo riêng cho dừng hợp lệ, lỗi có thể xử lý, đã hủy và hết hạn. Ready hiển thị file MP4, giờ hết hạn và nút tải. Bỏ nút ngay khi hết hạn. Kết nối gián đoạn thì tiếp tục thăm dò cùng token. Đồng bộ lại quota sau chuyển trạng thái. Mọi nhãn, mã lỗi, hướng dẫn và thông báo nguồn STT có bản Việt/Anh.
- **Khả năng sử dụng.** Thử bàn phím, focus sau mỗi lần đổi bước, thông báo trạng thái cho trình đọc màn hình, tên track dài, ký tự Nhật và không tràn ở 320, 390, 1280 px.

## 8. Công việc và file dự kiến

Mỗi đường dẫn dưới đây tính từ repo ghi ở cột phụ trách. Tên module mới là dự kiến. Ưu tiên tái sử dụng phần chung đã có và thu hẹp diff. T1–T8 đã có thay đổi local. T9 ghi kết quả đã đo ở mục 11. Review độc lập T10 đã thực hiện cho phần điều phối Backend.

| Mã | Phụ trách và phụ thuộc | File dự kiến thêm hoặc sửa | Đầu ra kiểm chứng |
|---|---|---|---|
| T1 | BE · sau duyệt | `tests/video_subtitles.py`, `tests/video_subtitle_lifecycle.py`, `tests/fixtures/subtitles/`, `docs/benchmarks/` | Ghi baseline stack, phiên bản, giấy phép, chuẩn bị mẫu hợp lệ và lỗi, test phân nhánh và giới hạn. Đo sơ bộ STT/dịch trước khi chốt runtime. |
| T2 | BE · T1 | `src/features/media/{contract,jobs,upload}.ts`, `src/features/media/subtitles/contract.ts`, `src/app/api/capabilities/route.ts`, `.env.example` | Feature flag, query, phản hồi, queue riêng, upload MP4/MKV, đối chiếu token, file và chủ phiên. |
| T3 | BE · T2 | `src/features/media/subtitles/{worker,state,checkpoint}.ts`, `src/app/api/video/{route,continue/route,result/route}.ts`, `src/features/job-runtime/{quota,storage,queue}.ts` khi cần | Job giả lập qua đủ trạng thái. Tiếp tục, quota, hủy, TTL, trả kết quả và khôi phục sau crash được kiểm tra trước khi nối model. |
| T4 | BE · T3 | `src/features/media/ffmpeg.ts`, `src/features/media/subtitles/{probe,extract,placement}.ts`, `src/features/media/subtitles/python/`, `Dockerfile` | Inventory track, phân loại chữ/ảnh, STT/VAD, ngôn ngữ, kiểm tra vùng chữ và dừng đúng trước dịch. |
| T5 | Dịch vụ · T1 và hợp đồng T2 | `services/linguakit/` gồm manifest, API, adapter llama.cpp, test, image, danh mục giấy phép và cấu hình. `src/features/media/subtitles/translate.ts` | API độc lập chạy offline, kiểm tra bốn chiều, lô sai ID, timeout và yêu cầu trùng. Dùng lại qua client mẫu chỉ gửi văn bản. |
| T6 | BE · T4, T5 | `src/features/media/subtitles/{timeline,layout,render,verify}.ts`, `worker.ts` trong cùng thư mục, `compose.yaml`, `compose.dev.yaml`, `scripts/dev.sh` | Nối chuỗi hoàn chỉnh. Cấu hình local bật theo lựa chọn, volume model chỉ đọc, kiểm tra sức khỏe, không mở cổng dịch ra Internet. Chạy file thật và xác minh kết quả. |
| T7 | FE · T2, T3 | `src/features/media/{contract,tool-names}.ts`, `src/features/tool-hub/{catalog.ts,tool-hub.tsx}`, `src/app/video/[tool]/page.tsx`, `src/features/media/subtitle-tool.tsx` | Đồng bộ contract, cờ công cụ và trang mới. Tách nhánh subtitle trước khi gọi VideoTool hiện hữu để giữ kiểu của công cụ cũ. |
| T8 | FE · T7 | `src/features/media/subtitle-tool.module.css`, `src/i18n/{catalog,messages,api-errors}.ts`, `src/components/tool-workspace.tsx` nếu thiếu trạng thái, `tests/video-subtitles-workspace.mjs` | Chọn tệp, chọn track, xác nhận ngôn ngữ, tiếp tục, lỗi, hủy, tải, tiến độ và hết hạn đầy đủ ở hai locale. |
| T9 | BE + FE · T6, T8 | `tests/video_subtitle_benchmark.py`, `tests/video_subtitle_lifecycle.py`, `tests/video-subtitles-workspace.mjs`, tài liệu kết quả local | Chạy ma trận dưới đây, đo tải, xem phát lại, regression, cập nhật kế hoạch với bằng chứng. |
| T10 | Review độc lập · T9 | Diff theo repo, kế hoạch và báo cáo kiểm tra | Review chỉ đọc sau tích hợp, sửa các phát hiện xác minh được, chạy lại kiểm tra liên quan. Tổng hợp giới hạn, đề xuất commit từng repo để duyệt riêng. |

## 9. Nghiệm thu local

### Ma trận video và hành vi

| Mẫu | Kết quả bắt buộc |
|---|---|
| MP4 chưa có sub, giọng Việt → Việt hoặc Anh → Anh | Một dòng từ STT đúng lời, số lần gọi dịch bằng 0. |
| MP4/MKV chưa có sub, đủ bốn chiều | Mỗi chiều có mẫu riêng. Chỉ hiện bản dịch, nghe đúng track, thời gian theo STT. |
| MKV có track chữ khác đích, gồm tiếng Nhật | Hai dòng gốc trên, dịch dưới. Dấu Việt và chữ Nhật đầy đủ. STT chạy 0 lần. Thử riêng cả bốn chiều. |
| Track chữ cùng đích, metadata gắn nhãn sai | Dừng theo nội dung xác định được, thông báo đúng locale, 0 lần dịch, không có kết quả tải. |
| Nhiều track chữ và tiếng, có cả track ảnh | Chọn gộp, chỉ dùng track chữ và tiếng đã chọn. Có thể dịch track Anh → Việt và giữ tiếng Nhật. Track cùng đích khác không làm job dừng sớm. |
| Track ít chữ, track rỗng | Câu “OK” dẫn tới xác nhận rồi tiếp tục cùng ID. Thử cả trùng, khác đích và ngoài phạm vi. Track rỗng thông báo riêng. |
| Chỉ phụ đề ảnh, có lời | Thông báo dùng lời nói, chọn tiếng trước STT, kết quả theo nhánh lời nói. |
| Thiếu audio, im lặng hoặc chỉ nhạc | Có track chữ khác đích và thiếu audio thì xuất video im lặng song ngữ. Nhánh cần STT thì dừng đúng lý do, 0 lần dịch. |
| Nhiều audio ở nhánh STT | Người dùng chọn track khác mặc định. Chỉ giữ track đã chọn. Một track phù hợp tự tiếp tục. |
| Nguồn ngoài bốn chiều, ví dụ Hàn → Việt | Dừng có tên nguồn/đích, 0 lần dịch kể cả khi model có thể sinh văn bản. |
| Chữ in sẵn ở dưới, ở cả hai vùng, chữ xuất hiện ngắn | Thử cả hai nhánh. Chuyển lên trên khi đủ trống. Hai vùng bị vướng hoặc kết quả không tin cậy thì dừng trước dịch. Kiểm tra thêm video sạch để phát hiện dừng nhầm. |
| Khung dọc, xoay, câu dài, cue trùng, audio bắt đầu trễ | Đúng hướng, không cắt chữ, phân cặp đúng ý, không chồng hoặc trôi ở đầu/giữa/cuối. Mốc dịch khớp thời gian nguồn. |
| Sai magic bytes, file cắt cụt, codec lạ, sát và vượt từng giới hạn | Chấp nhận mẫu hợp lệ ở biên, báo đúng giới hạn khi vượt, giải phóng quota theo chính sách hiện tại, không để file mồ côi. |

### Độ tin cậy, tải và chất lượng

- **Vòng đời** · Chạy Redis/BullMQ thật trên stack kiểm thử riêng, TTL rút ngắn chỉ cho test. Chờ lựa chọn rồi gửi job khác chứng minh worker rảnh. Thử job thứ ba bị giới hạn, lượt thứ 13 trong giờ, tiếp tục hai lần, mất mạng, đổi phiên, token sai, hủy ở từng bước, đóng worker giữa lô, hết hạn khi chờ, đang render và đã sẵn sàng. Đối chiếu cả API, Redis và thư mục sau quét. Không tác động hàng đợi làm việc của người dùng.
- **Dịch** · Bắt đầu ít nhất 20 mẫu tự tạo hoặc có quyền dùng cho mỗi chiều, gồm tên riêng, số, phủ định, đại từ, hội thoại nhiều lượt và câu ngắn. Chấm theo nghĩa, tự nhiên, xưng hô và đủ ý với người hiểu cặp ngôn ngữ. Ghi riêng lỗi STT, dịch và canh thời gian. Yêu cầu 100% ID hợp lệ, không bỏ hoặc lặp câu, không đảo nghĩa quan trọng trên bộ nghiệm thu. Kiểm tra lô rỗng, trùng, thiếu, sai ngôn ngữ, đổi thứ tự, text chứa chỉ dẫn và ký tự ASS. Ghi rõ chiều còn thiếu người đánh giá.
- **Đồng bộ** · Với fixture có timestamp chuẩn, so sánh biên in với timeline đã làm tròn, dung sai thử tối đa một frame cộng 10 ms. Kiểm tra riêng độ lệch STT bằng mốc lời nói gán tay và xem phát lại. Mục tiêu thử chênh thời lượng video ≤ max(0,1 giây, 2 frame). Lưu khung mẫu và log đã lọc. So sánh file có/không tiếng và mẫu gần 10 phút.
- **Tải M4** · Chạy lạnh rồi nóng, một job và hai job gần giới hạn gửi đồng thời, thêm tác vụ cắt để kiểm tra queue riêng. Đo chờ queue, thời gian từng bước, tổng thời gian, RAM đỉnh mỗi tiến trình/container, swap, CPU, dung lượng tạm, bytes đầu ra, số lần dịch và số lần dùng lại checkpoint. Thử cả 1080p/60 và clip dọc. Với dữ liệu hợp lệ và chọn ngay, hai job phải có thể tải trước hạn một giờ của từng job. Nếu trễ hoặc hết RAM, ghi số đo, thử cấu hình nhẹ hơn rồi trình điều chỉnh nếu cần.
- **Kiểm tra thực thi** · Cả hai repo chạy `npm run typecheck` và `npm run build`. BE chạy các script Python mới với API local và fixture riêng, hồi quy `tests/video_lifecycle.py`, `tests/video_audio.py`, `tests/video_convert.py` và quota beta. FE chạy `node --test tests/video-subtitles-workspace.mjs`, kiểm tra công cụ video hiện có, `tests/localized-job-lifecycle.mjs` theo điều kiện fixture, Playwright và thao tác thật qua trình duyệt. Ghi lệnh thực tế, phiên bản, kết quả và nguyên nhân phần chưa chạy.
- **Bật và thu hồi** · Bật `VIDEO_SUBTITLES_ENABLED` local khi worker, model, font và dịch vụ đã sẵn sàng. Thử ngắt Internet, tắt dịch vụ giữa chừng và xác minh không gửi dữ liệu ra ngoài. Khi thu hồi, chặn job mới, xử lý hết hoặc hủy job cũ có kiểm soát, giữ route trạng thái và tải đến hết TTL rồi dừng riêng worker/dịch vụ. Không xóa volume chung.

## 10. Bằng chứng và bàn giao

| Mốc | Trạng thái tại bản 1.0 | Bước kế tiếp |
|---|---|---|
| Khảo sát và quyết định | Đã đọc hai tài liệu yêu cầu, hướng dẫn, kế hoạch liên quan, mã FE/BE và các bài test hiện hữu. Đã chốt phạm vi qua 19 câu. | Duyệt phương án triển khai và tiêu chí thử trong tài liệu này. |
| Máy và giấy phép | Đã đọc cấu hình host, metadata trọng số, giấy phép nguồn và runtime chính. Docker daemon chưa kết nối được. | Khi triển khai, kiểm tra tài nguyên thực, bản tải, dependencies, codec và font ở đúng phiên bản. |
| Code, test, kết quả video | Đã có kết quả MP4, kiểm thử đầu cuối Backend và số đo thử mô hình. Chưa kết luận chất lượng bốn chiều. | T1–T9, bổ sung bảng số đo, bằng chứng phát lại và các sai lệch. |
| Review và Git | Đã review phần Queue/Worker, API, quota và Compose. | Chờ duyệt commit riêng. Push, PR, merge và deploy theo yêu cầu riêng. |

## 11. Triển khai và chạy local

- Chủ dự án đã duyệt v1.0. Hai repo dùng nhánh `feat/video-subtitles` trên các mốc khảo sát. Triển khai dịch vụ ở `services/linguakit/` và worker riêng trong profile `subtitles` của Compose local.
- Docker Desktop đã chạy, cấp 10 CPU và khoảng 7,75 GiB cho máy ảo. Cả hai tệp trọng số chính ngoài Git đã khớp SHA-256. Image worker dùng Python 3.11 và Lingua 2.1.1 vì bản 2.2.0 thiếu gói tương thích ARM64 trong lần build. Runtime của mỗi thành phần mới được kiểm tra trong các container riêng.
- Đặt trọng số kiểm tra vào `SUBTITLE_MODELS_DIR` theo cấu trúc bên dưới. Đặt `SUBTITLE_TRANSLATION_KEY` riêng, dài ít nhất 16 ký tự. Đặt `VIDEO_SUBTITLES_ENABLED=1` trong `.env` của BE hoặc trong môi trường shell khi gọi `yarn dev --build`. Script dev đọc cờ đã được Compose áp dụng để khởi động worker phụ đề. Frontend dùng `BACKEND_API_ORIGIN=http://127.0.0.1:3179`, chạy `npm run dev` và mở `/video/subtitles`. Khi chạy production build local, đặt cùng biến trước `npm run build` vì Next.js cố định rewrite API lúc build.
- Dịch vụ và mô hình nhận yêu cầu trên mạng Docker nội bộ. Cặp dịch không có fallback ra ngoài. Khi chạy nhiều công cụ cùng lúc, theo dõi RAM của máy ảo và swap. Thử nghiệm local ban đầu đã cho thấy llama.cpp có thể dùng khoảng 3,7 GiB với context 8192.

```text
SUBTITLE_MODELS_DIR/
  Qwen3-4B-Q4_K_M.gguf
  faster-whisper-small/
    config.json
    model.bin
    tokenizer.json
    vocabulary.txt
```

### Kiểm tra đã chạy

| Kiểm tra | Kết quả |
|---|---|
| Typecheck và Next.js build hai repo | Đạt |
| Kiểm thử đơn vị Backend | Đạt nhóm lựa chọn, phân tích cue và dựng ASS |
| LinguaKit | 6 kiểm thử API đạt. Mô hình thật trả HTTP 200 và giữ ID ở cả bốn chiều trong smoke test. Mỗi chiều mới đo một mục khoảng 5,7–24,5 giây. Bản Anh → Việt còn gượng và có trường hợp đổi số sang chữ. |
| Frontend | Hai test Playwright với API mô phỏng đạt. Đã kiểm tra trạng thái chờ, tiếp tục, hủy, tải và hết hạn ở hai locale. Đã kiểm tra bố cục 320, 390 và 1280 px. |
| Media | Docker không mạng xử lý MKV có chữ ở vùng dưới, chọn vùng trên, in phụ đề song ngữ và xuất MP4 im lặng. Kiểm tra khung hình trong cue đạt. Chạy lại dùng lô dịch đã lưu. |
| Review vòng đời | Đã thêm điều kiện khóa BullMQ khi ghi trạng thái, dọn yêu cầu đánh thức khi worker tiếp nhận, kiểm tra lại quota khi khôi phục lần đưa vào hàng đợi và healthcheck local. |

Giữ cờ tính năng mặc định tắt trong cấu hình repo. Các mục dưới ghi kết quả thử ở biên thời lượng, độ phân giải và đánh giá chất lượng dịch.

### Bằng chứng bổ sung

- Redis/BullMQ thật cùng worker và LinguaKit trên mạng Docker nội bộ đã chạy bài `tests/subtitle-lifecycle.test.ts` với `SUBTITLE_TEST_RENDER=1`. Bài thử khoảng 44 giây, bao gồm trùng token, quyền sở hữu, từ chối track sai, dừng trùng ngôn ngữ, hủy khi chờ và tải MP4 đã dịch. Fixture MKV 8 giây có hai track văn bản và không audio. FFprobe xác nhận H.264 640×360, đúng 8 giây.
- Faster-Whisper thật trên M4 xử lý clip tiếng Anh tạo bằng giọng tổng hợp dài 9,6 giây trong 20,38 giây, gồm nạp model. FFprobe xác nhận H.264 640×360 và một track AAC mono. Nhánh cùng đích bỏ qua dịch.
- Giới hạn đã biết của bản thử gồm dò chữ tại 2 khung/giây và chia cặp song ngữ theo dấu câu cùng tốc độ đọc. Chữ thoáng qua giữa hai khung lấy mẫu có thể bị bỏ sót. Mốc giữa các cụm của cùng một cue là ước lượng. Cần thêm hội thoại thật và nhiều kiểu bố cục để nghiệm thu chất lượng.
- Chrome ở viewport 390 px đã gửi MKV qua Frontend và API thật, chọn track tiếng Anh, nhận kết quả dịch và tải MP4. Hai test giao diện mô phỏng hướng khác cũng đạt.
- Kiểm thử TTL 7 giây trên Redis và volume thử riêng đã xác minh job chờ hết hạn, từ chối tiếp tục/tải, trả lại quota và dọn tệp. Bài vòng đời cũng xác minh job thứ hai vào được worker khi job đầu đang chờ và lượt thứ ba bị chặn. Công cụ nén MP4 cũ qua API local vẫn tạo và tải được kết quả.
- Kiểm thử MediaKit offline bổ sung hai vùng đều vướng chữ, cặp dịch ngoài phạm vi và thiếu audio. Cả ba dừng đúng lý do trước khi gọi dịch, với bộ đếm lượt dịch giữ nguyên.

### Bộ đánh giá bản dịch

Bộ [20 câu hội thoại có tham chiếu Anh, Việt, Nhật](../tests/fixtures/subtitles/translation-dialogue.json) do dự án tự tạo. Dùng [benchmark LinguaKit](../services/linguakit/benchmark.mjs) qua API nội bộ để đo từng cặp, gồm các trường hợp xưng hô, phủ định, số giờ, số lượng và câu ngắn. Tách các chỉ số trả đủ ID khỏi chất lượng nghĩa. Chạy với mỗi phiên bản mẫu lệnh có thể cho kết quả khác nhau, vì vậy cache của worker khóa cả phiên bản mẫu lệnh và revision trọng số.
- Chrome cũng đã phát file tải xuống và giải mã tới giây 1. Báo đúng 640×360, 8 giây.

### Đo tải trên M4

Hai yêu cầu cùng phiên gửi đồng thời một MKV tổng hợp dài đúng 600 giây, 1920×1080 ở 60 fps, dung lượng đầu vào 4.726.998 byte. Video có hai cue tiếng Anh ở gần đầu và thiếu audio. Dùng worker concurrency 1 và dịch Anh → Việt qua llama.cpp chạy CPU trong Docker.

| Job | Bắt đầu xử lý | Bắt đầu render | Sẵn sàng | Dung lượng MP4 |
|---|---:|---:|---:|---:|
| 1 | 0,35 giây | 97,70 giây | 357,83 giây | 2.982.051 byte |
| 2 | khoảng 357,45 giây | 465,14 giây | 860,64 giây | 2.982.051 byte |

Cả hai hoàn thành trong hạn một giờ. Trong lần đo có thêm kiểm thử, một đợt dịch đánh giá và một lần thử lại do dịch vụ dịch đang bận. Bộ nhớ quan sát trong lúc render xấp xỉ 0,33 GiB cho worker và 3,66 GiB cho llama.cpp, đây là số đo tức thời. Bài thử xác nhận giới hạn độ phân giải, fps, thời lượng và xếp hàng với video tổng hợp. Chưa có số đo với tệp gần 250 MB, nội dung hình chuyển động phức tạp hoặc STT cho 10 phút lời nói liên tục. Tối ưu sau lần đo giới hạn khung OCR đến hết cue cuối, nên các mốc trên giữ nguyên điều kiện phép đo ban đầu.

Hai lượt đánh giá dùng cùng trọng số trên llama.cpp b13435 native ARM64 với Metal. Phiên bản mẫu lệnh trong mã hiện tại là `subtitle-2`. Cả bốn chiều đều trả 20/20 ID hợp lệ trong lần chạy này.

| Chiều | Tổng thời gian 4 lô | Kết quả rà soát mẫu |
|---|---:|---|
| Anh → Việt | 50,4 giây | Sửa được trường hợp “window” bị dịch thành “cửa”. “See you tomorrow” vẫn ra “Tạm biệt mai”. |
| Việt → Anh | 33,2 giây | Giữ các dữ kiện chính trong phần lớn mẫu. Một số câu còn gượng, như “Meeting you tomorrow”. |
| Nhật → Việt | 33,7 giây | “また明日” ra “Một ngày nữa”. Có trường hợp đổi vai người nói và diễn đạt sai hành động khóa cửa. |
| Nhật → Anh | 30,8 giây | Có trường hợp đổi người thực hiện hành động và đổi câu hỏi hỏi đường thành câu hỏi xác định bệnh viện. |

Kết quả xác nhận công nghệ chạy và hợp đồng theo ID. Qwen3-4B hiện còn lỗi đổi nghĩa trong bộ mẫu, vì vậy chưa đạt tiêu chí chất lượng để bật cho người dùng beta. Đợt này giữ Docker CPU làm cấu hình mặc định và Metal là phép thử. Quyền quyết định chọn model khác hoặc mở beta vẫn ở chủ dự án.

### Sửa nhận nhầm vị trí trên MV khi thử local

Tệp người dùng thử không có track phụ đề, STT cho 28 đoạn và nhận diện tiếng Việt. Worker dừng ở bước đặt chữ cho cả đích Việt và Anh. Dò lại tại khoảng giây 35 thấy vùng trên có chữ in sẵn, còn OCR gán một hộp gần hết chiều cao vùng dưới vào chi tiết của cảnh quay. Bản sửa chỉ xét hộp giao vùng in dự kiến, bỏ hộp bị cắt ở mép và bỏ tín hiệu cạnh đứng đơn lẻ. Một dòng nhiều từ đọc rõ có thể chặn ngay. Hộp OCR đơn lẻ cần lặp lại gần cùng vị trí trên khung kế cận. Nếu không dò được đáng tin cậy do lỗi công cụ hoặc cả hai vùng có bằng chứng chữ, job vẫn dừng trước bước dịch. Giữ giới hạn lấy mẫu 2 khung/giây.

Kiểm thử thêm hộp lớn bị cắt, nhiễu OCR chữ đơn và chữ thật lặp lại. Kiểm thử video trong Docker vẫn tránh vùng dưới khi có banner và dừng khi cả hai vùng bị vướng. Bộ dò đã chọn vùng dưới khi chạy lại trên checkpoint STT của MV.

Đã chạy lại cả hai job qua `localhost:3000`. Bản Tiếng Việt và Tiếng Anh đều render và tải MP4 thành công. FFprobe xác nhận H.264 1920×960, AAC và thời lượng 312,193 giây cho cả hai. Ở khung hình 35,52 giây, phụ đề hiển thị dưới và chữ quảng bá trên vẫn đọc được. Kiểm tra này xác nhận vị trí và đầu ra. Độ chính xác của lời hát và bản dịch còn tùy đoạn.

### Chế độ Video ca nhạc

Tùy chọn Video ca nhạc được chủ dự án đồng ý để thử local. FE mặc định tắt và gửi `music_video=1` khi bật. Backend lưu tùy chọn trong job, kiểm tra khi gửi lại token và đưa vào dấu vân tay checkpoint. Với nguồn lời nói, Faster-Whisper chạy không dùng VAD và chỉ giữ đoạn có điểm nhận dạng cao khi xác suất không có lời vượt ngưỡng. Track văn bản vẫn đi qua nhánh trích xuất như trước. Chế độ này có thể chạy lâu hơn và vẫn cần rà lời hát trên video đầu ra.
Khi chọn Video ca nhạc, worker hỏi ngôn ngữ lời hát trước khi nhận dạng. Phần nhạc mở đầu của MV thử làm nhận diện ngôn ngữ tự động thiếu tin cậy. Lựa chọn được truyền thẳng cho Faster-Whisper và đưa vào khóa checkpoint.

### Tự nhận diện lời hát

Giao diện bỏ ô Video ca nhạc. Khi chọn tệp, người dùng thấy Ngôn ngữ gốc và Ngôn ngữ phụ đề đầu ra. Ngôn ngữ gốc mặc định nhận diện tự động. Khi chọn cụ thể, giao diện gửi mã ngôn ngữ cùng upload và API giữ lựa chọn đó khi job tạm dừng hoặc chạy lại.

Worker ưu tiên track văn bản. Với track âm thanh, worker kết hợp khoảng thời gian phát hiện giọng và mức âm lượng giữa các đoạn để chọn chế độ nhận dạng. Khi phát hiện dấu hiệu lời hát, worker lấy mẫu ưu tiên các đoạn có giọng để nhận diện ngôn ngữ, chạy Faster-Whisper không cắt theo VAD và gửi phong cách Lyrics sang LinguaKit. Nếu thiếu căn cứ, worker dùng chế độ hội thoại. Khi nhận diện ngôn ngữ không đủ tin cậy, job chờ xác nhận như trước. Phép đo âm thanh chỉ là quy tắc ước lượng nên có thể nhầm khi nhạc nền lấn át hội thoại hoặc lời hát không có nhạc đệm.

Kiểm thử qua Chromium tại cổng 3000 với Backend cổng 3179 và LinguaKit local đã tải được MP4 cho cả ba mẫu. Video hội thoại Anh → Việt có 6 đoạn nhận dạng và sử dụng phong cách Subtitle. MKV có track văn bản dùng nguồn Nhật đã chọn và xuất Nhật–Anh với 20 đoạn. Đoạn 65 giây của MV nhận diện tiếng Việt, dùng phong cách Lyrics và xuất tiếng Anh với 12 đoạn. Bộ phân loại cũng nhận diện bản MV gốc dài 312 giây là ca nhạc. Kiểm thử xuất video ca nhạc dùng đoạn trích. LinguaKit cảnh báo hạn chế ngữ cảnh ở mẫu Nhật–Anh và có câu cần rà lại ở mẫu lời hát.

### Dịch bất đồng bộ với LinguaKit độc lập

Để dùng [LinguaKit](https://github.com/vthinn/linguakit) trên laptop, khởi động LinguaKit trước rồi đặt `VIDEO_SUBTITLES_ENABLED=1`, `SUBTITLE_TRANSLATION_MODE=async` và `SUBTITLE_TRANSLATION_URL=http://host.docker.internal:8080` trong `.env` của Backend. Đặt khóa của ứng dụng MediaKit vào `SUBTITLE_TRANSLATION_KEY` và trỏ `SUBTITLE_MODELS_DIR` đến thư mục mô hình nhận dạng đã kiểm chứng. Chạy `npm run dev` trong Backend. Cấu hình Compose local mặc định vẫn cung cấp dịch đồng bộ qua dịch vụ tích hợp khi dùng chế độ `legacy`.
