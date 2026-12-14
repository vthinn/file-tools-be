# MediaKit · Kế hoạch Tải video từ liên kết

**Trạng thái** — Đề xuất cho hai repo, nghiệm thu trên local. Các route, mã lỗi, giới hạn mới và bộ test bên dưới là thiết kế dự kiến. Tiêu chí nghiệm thu đầy đủ được giữ để theo dõi. Xem phần đã triển khai và kết quả thực tế trong [biên bản Sprint 1](video-link-sprint-1-local.md).

**Mục tiêu** — Người dùng dán một liên kết, thấy nguồn được nhận diện, lấy đúng một video MP4, theo dõi tiến trình, hủy hoặc tải kết quả. Ưu tiên Facebook Video/Reels, TikTok và URL tệp video trực tiếp. Giữ trải nghiệm YouTube hiện tại.

## 1. Phạm vi và thứ tự

| Sprint | Slice | Kết quả cần chứng minh trên local |
|---|---|---|
| 1 · Nền tảng và MP4 trực tiếp | VDL-01–04 | Đánh giá ngay khả năng lấy tệp Facebook và TikTok. Chạy trọn luồng MP4 trên nguồn kiểm soát được, kiểm chứng cách ly mạng. |
| 2 · Facebook | VDL-05–06 | Kiểm tra riêng Video, Reels và link chia sẻ. Cho phép tải từng dạng đã xác minh quyền truy cập và kết quả thực tế. |
| 3 · TikTok | VDL-07–08 | Kiểm tra link chuẩn và link ngắn, video dọc, tiếng và watermark nguồn. Thông báo rõ khi chỉ xem được. |
| 4 · Hồi quy đa nguồn | VDL-09–11 | Đo thời gian, kiểm tra quota dùng chung, tải đồng thời, hủy, hết hạn, giao diện Việt–Anh và hồi quy YouTube. |

**Vì sao chạy MP4 trước** — Một tệp do nhóm quản lý cho phép đối chiếu chính xác số byte, thời lượng và nội dung. Nếu Facebook hoặc TikTok đổi cách trả dữ liệu, nhóm vẫn có mẫu ổn định để xác định lỗi ở bộ tải, ở giao diện hay tại nền tảng.

**Quyết định phạm vi MVP**

- Nhận một URL HTTPS cho mỗi lần gửi. Link trực tiếp giới hạn ở các máy chủ được duyệt, có thể là URL có chữ ký hoặc không có đuôi tệp. Mở rộng danh sách qua cấu hình backend sau khi kiểm thử.
- Chỉ xử lý nguồn có quyền lấy tệp qua phương thức được phép. Tách ba mức kết quả cho từng dạng link gồm tải được MP4, chỉ có thông tin/xem trên nền tảng, hoặc chưa hỗ trợ. Chỉ mức đầu được đánh dấu hoàn thành chức năng tải.
- Chưa làm quét trang bất kỳ, chọn nhiều video, live, playlist, tải hàng loạt, nhập cookie, truy cập nhóm kín, nội dung có DRM hoặc vượt hạn chế tải. Hoãn MP3, chọn độ phân giải, tải tiếp và các định dạng trực tiếp khác đến khi MVP ổn định.
- Đề xuất các công tắc độc lập cho MP4 trực tiếp, Facebook Video, Facebook Reels và TikTok. Backend quyết định khả năng thực tế. FE ẩn nguồn chưa bật khỏi danh sách hỗ trợ và giải thích nếu người dùng dán link tương ứng.

## 2. Kiến trúc và trách nhiệm

### Điểm tích hợp hiện tại

| Repo | Điểm cần làm việc |
|---|---|
| FE · `file-tools-frontend` | Mở rộng `src/features/media/youtube-download.tsx` thành form dùng chung. Giữ link cũ `/video/youtube`. Thêm `/video/download` làm trang chính, cập nhật Tool Hub, tìm kiếm, bản dịch và đường dẫn quay lại sau nhập mã mời. Dùng chung `JobProgress` và cơ chế tải bằng form. |
| BE · `file-tools-backend` | `src/features/media/upload.ts` hiện nhận `videoId` YouTube 11 ký tự. Giữ nhánh này cho client cũ. Mở rộng `contract.ts`, `jobs.ts`, API video, route kết quả, quota và xử lý tệp tạm. Tái sử dụng logic FFmpeg, ffprobe và tổng hợp tiến trình. |
| Hợp đồng | Cập nhật [OpenAPI v1](../contracts/v1/openapi.yaml) và kiểu trong BE, đồng bộ qua [script có sẵn](../contracts/v1/sync-frontend.mjs). Kiểm tra cả ví dụ lỗi, idempotency và tương thích với FE cũ. |

### Luồng đề xuất

```mermaid
flowchart TD
    A["FE · dán URL và bấm Lấy video MP4"] --> B["API · phiên, loại URL, quota, token"]
    B --> C["Redis / BullMQ · video-download"]
    C --> D["Download worker · chọn bộ xử lý nguồn"]
    D --> E["Tiến trình tải cách ly · chỉ kết nối qua cổng kiểm soát mạng"]
    E --> F["Nguồn đã duyệt và CDN được phép"]
    F --> E
    E --> G["Tệp tạm của job"]
    G --> H["ffprobe và FFmpeg · chỉ đọc tệp local"]
    H --> I["Kiểm tra MP4 và công bố kết quả"]
    D --> J["API trạng thái, hủy và kiểm tra quyền"]
    I --> J
    J --> K["FE · tiến trình hoặc nút tải"]
```

- **Queue** — Với link mới, đề xuất `video-download` và một worker riêng dùng lại image media, ban đầu chạy một job mỗi lần. Giữ `video-mp4` cho công cụ hiện có và YouTube cũ. Cách này giúp một nguồn tải chậm không chiếm lượt duy nhất của worker cắt/nén. Hai tiến trình vẫn cạnh tranh CPU, mạng và đĩa, cần đo ở Sprint 4.
- **Mạng và dữ liệu** — Tiến trình điều phối cần Redis. Tiến trình trực tiếp xử lý URL chạy trong môi trường cách ly, chỉ có đường ra qua lớp kiểm soát mạng, chỉ nhận dữ liệu của lượt tải và thư mục tạm cần dùng. Không cấp thông tin Redis, PostgreSQL, Docker socket hoặc quyền đọc tệp các job khác. Kiểm tra ở lúc kết nối thực tế, kể cả khi thư viện tự mở kết nối. Nếu chưa chứng minh được cách ly, chỉ cho chạy với nguồn mô phỏng.
- **Lưu trữ** — Đề xuất vùng dữ liệu riêng cho job tải và một tác vụ dọn chịu trách nhiệm vùng này. API cần đọc kết quả và ghi dấu hủy. Redis chỉ lưu định danh, trạng thái và số liệu. Với URL có chữ ký, lưu tạm trong vùng riêng có quyền truy cập hạn chế, xóa ngay khi hết nhu cầu. Dọn cả khi enqueue lỗi, worker dừng hoặc hết hạn. Không cần bảng PostgreSQL mới cho MVP.
- **Chọn nguồn** — Backend chọn module YouTube, Facebook, TikTok hoặc tệp trực tiếp. Mỗi module khai báo dạng link, đích được phép, cách lấy dữ liệu và lỗi đặc thù. Chỉ dùng yt-dlp khi phù hợp với quyền truy cập. Cấu hình tăng tốc YouTube áp dụng riêng cho YouTube. Nguồn bị từ chối phải dừng, tránh chuyển ngầm sang bộ tải tổng quát.

### Hợp đồng API dự kiến

| Thao tác | Quy ước | Kết quả cần kiểm tra |
|---|---|---|
| Tạo | `POST /api/video?tool=download-link`, JSON gồm `url`, phiên hiện có và `X-Job-Token`. Đề xuất body tối đa 8 KiB, URL tối đa 4096 ký tự. | `202` kèm `expiresAt`, nguồn và loại job. Không trả URL gốc. Cùng token và cùng yêu cầu trả lại job cũ. Cùng token đổi nguồn trả `409`. |
| Trạng thái | `GET /api/video` với cùng token. Dùng ánh xạ ID → queue ở BE, kiểm tra quyền sau khi tìm job. | `queued → running → ready` hoặc `cancelled / failed / expired`. Các bước `resolve / download / mux / encode` chỉ xuất hiện khi cần. |
| Hủy | `DELETE /api/video` với cùng token. | `202` khi còn chờ hoặc đang chạy. Dừng mọi tiến trình con, đóng kết nối, xóa tệp dở và kết thúc giữ suất xử lý. Job đã kết thúc trả `409`. |
| Tải | Dùng lại `/api/video/result` qua POST form hoặc GET có token, kiểm tra phiên ở cả hai đường. | `200` với `video/mp4` và tên an toàn khi sẵn sàng. Sai phiên trả `404`, chưa sẵn sàng hoặc đã hủy trả `409`, hết hạn trả `410` khi còn metadata. Sau dọn metadata có thể trả `404`. |

- Đặt chỗ theo token một cách nguyên tử trên mọi queue. So sánh yêu cầu bằng dấu vân tay có khóa phía server, gồm cả phần truy vấn có ý nghĩa. Không bỏ chữ ký hay sắp lại tham số của URL đã ký. Lưu ánh xạ queue ít nhất đến khi metadata job bị dọn. Có đường tra cứu job cũ trong queue hiện tại.
- Kiểm tra cú pháp và quyền trước khi tính quota. Gắn queue mới vào `src/features/job-runtime/quota.ts`, đối soát suất đang dùng và giới hạn theo giờ. Nếu tạo job thất bại trước enqueue, hoàn tác phần đặt chỗ tương ứng. Khi đã chạy, giải phóng suất đồng thời lúc kết thúc, giữ lượt theo giờ theo chính sách chung.
- Mã lỗi dự kiến gồm `INVALID_URL`, `SOURCE_BLOCKED`, `UNSUPPORTED_SOURCE`, `ACCESS_REQUIRED`, `SOURCE_EXPIRED`, `NO_VIDEO`, `MULTIPLE_VIDEOS`, `DOWNLOAD_LIMIT`, `SOURCE_TIMEOUT`, `OUTPUT_INVALID`. Trả lỗi nhập đồng bộ bằng 400/413/422, quota bằng 429. Lỗi sau khi nhận job đi qua `state=failed` và `errorCode`. FE dịch VI/EN, chỉ đưa nút thử lại khi lỗi có thể phục hồi. Không đẩy stderr hoặc URL nguồn ra UI.

## 3. Backlog theo sprint

Mỗi slice có thể review riêng. FE dùng phản hồi mô phỏng theo hợp đồng lúc BE đang phát triển. Nghiệm thu tích hợp cần đi qua API và worker thật trên local.

### Sprint 1 · Xác minh nguồn, bảo mật URL và tải MP4 trực tiếp

**VDL-01 · Kiểm chứng khả năng Facebook và TikTok** — Bắt đầu ngay, song song với VDL-02.

- [ ] **BE** — Với từng loại link, ghi nguồn tài liệu, phương thức truy cập được phép, quyền cần thiết, khả năng lấy tệp thật, tên miền chuyển hướng/CDN và trường hợp chỉ trả thông tin nhúng. Dùng mẫu do nhóm quản lý. Chỉ thử tải thật khi có quyền phù hợp.
- [ ] **FE** — Chốt ba trạng thái hiển thị cho từng nguồn. Nếu chỉ xem được, đưa người dùng về trang chính thức đã xác minh hoặc hướng dẫn dùng công cụ tải tệp lên của MediaKit.
- [ ] **Đạt** — Có bảng kết quả riêng cho Facebook Video, Reels, link chia sẻ Facebook, TikTok chuẩn và link ngắn. Ghi ngày, phiên bản thư viện, số mẫu đạt/tổng, lỗi và quyết định bật/tắt. Phân biệt chứng cứ trên mô phỏng với tải thật. Nếu thiếu nguồn hợp lệ, ghi rõ phần còn chặn và tiếp tục MP4 trực tiếp.

**VDL-02 · Form, hợp đồng và kiểm soát URL** — Điều kiện trước khi kết nối nguồn ngoài.

- [ ] **FE** — Tạo trang dùng chung, nhận diện sơ bộ khi dán, cho phép sửa/xóa, chỉ gửi khi người dùng xác nhận. Không tự gọi website hoặc tải ảnh từ URL vừa nhập. Link YouTube đi theo luồng tương thích cũ.
- [ ] **BE** — Kiểm tra đầu vào theo mục 4, thiết lập lớp kiểm soát kết nối và bộ nguồn mô phỏng. Chốt schema, mã lỗi, cờ theo nguồn, xác thực phiên và giới hạn tần suất. Gửi URL trong body để giảm lộ qua access log.
- [ ] **Đạt** — Toàn bộ ca URL-01 đến URL-10 đạt, kể cả khi gửi thẳng tới API. Chạy được ca đối chứng hợp lệ qua cùng đường mạng.

**VDL-03 · Queue, quota và vòng đời tải**

- [ ] **BE** — Thêm queue, worker, ánh xạ token và vùng lưu tệp theo mục 2. Áp dụng mốc ban đầu theo YouTube hiện tại gồm 500.000.000 byte đầu vào cộng dồn, 500.000.000 byte đầu ra, 1.000.000.000 byte tạm mỗi lượt, thời gian xử lý tối đa 5 phút hoặc TTL còn lại nếu ngắn hơn. Kiểm tra byte thực nhận kể cả thiếu kích thước. Giới hạn thời gian chờ kết nối và chờ dữ liệu.
- [ ] **FE** — Dùng lại polling, hủy và tải bằng trình duyệt. Giữ token khi mất phản hồi tạo job, đổi token khi người dùng đổi yêu cầu. Khóa gửi kép. Dừng polling khi kết thúc.
- [ ] **Đạt** — Hai yêu cầu đồng thời cùng token tạo đúng một job và tính một lượt. Kiểm tra hủy ở hàng đợi, khi tải và khi tạo MP4. Job tải và job cắt video có thể chạy cùng lúc trong quota.

**VDL-04 · Tệp trực tiếp từ máy chủ đã duyệt**

- [ ] **BE** — Đọc theo luồng xuống đĩa, giới hạn byte trong lúc đọc. Đối chiếu loại phản hồi, cấu trúc tệp và ffprobe. Kiểm tra luồng hình thật, loại ảnh bìa, thời lượng hữu hạn và độ phân giải hợp lý. Dùng FFmpeg với tệp local, sao chép luồng tương thích, chỉ chuyển mã phần cần đổi. Kiểm tra lại trước khi công bố.
- [ ] **FE** — Khi biết tổng byte, hiển thị phần trăm. Khi chỉ có ước tính, thêm nhãn “khoảng”. Khi chưa biết, hiện số MB đã tải. Khi sẵn sàng, ẩn progress và hiện nút tải MP4. Báo rõ trường hợp video gốc không có tiếng.
- [ ] **Đạt** — Đúng nội dung cho MP4 thường, URL không có đuôi và URL ký còn hạn. Nguồn có tiếng phải giữ tiếng. Nguồn thực sự im lặng được phép xuất video im lặng. Từ chối phản hồi HTML, audio đơn, tệp hỏng hoặc đứt giữa chừng. Kiểm tra bằng mẫu ở mục 5.

### Sprint 2 · Facebook Video và Reels

Kết quả triển khai local, nguồn mẫu và các hạng mục còn mở được ghi trong [biên bản Sprint 2](video-link-sprint-2-local.md).

**VDL-05 · Facebook Video, Reels và link chia sẻ** — Phụ thuộc VDL-01–04.

- [ ] **BE** — Tách bộ nhận diện link trang video, Reel và link chia sẻ. Kiểm tra từng chuyển hướng và ID cuối. Nếu bài có nhiều video, trả `MULTIPLE_VIDEOS` và đề nghị link của một video cụ thể. Giới hạn một mục. Không gộp trang cá nhân, nhóm và bài viết chung vào bộ tải tệp.
- [ ] **FE** — Hiện nhãn Facebook Video hoặc Reels khi xác định được. Với link chia sẻ, hiện “Đang kiểm tra liên kết…” đến khi có kết quả. Cho phép dán lại khi link hết hạn hoặc cần quyền.
- [ ] **Đạt** — Mỗi dạng dự kiến bật có ít nhất hai mẫu thật được phép, gồm video ngang và dọc trong bộ mẫu. Mẫu chia sẻ phải dẫn đúng clip. Ca riêng tư, bài đã xóa, yêu cầu đăng nhập và chuyển hướng ngoài phạm vi đều kết thúc rõ ràng.

**VDL-06 · Kết quả Facebook và khả năng tắt riêng từng dạng**

- [ ] **BE** — Tải nguồn hợp lệ, xử lý trường hợp hình và tiếng tách riêng. Tổng hợp tiến trình theo luồng, giữ số liệu tăng dần khi retry. Nếu thiếu luồng tiếng đã công bố, dừng bằng lỗi. Phân loại lỗi nguồn và lỗi chuyển mã.
- [ ] **FE** — Dùng tiêu đề đã làm sạch khi có. Mặc định tên tệp an toàn theo nguồn. Kiểm tra nhãn hướng dọc, thông báo lỗi và nút tải trên điện thoại. Cho phép tắt Reels độc lập với Video.
- [ ] **Đạt** — Phát đầu, giữa, cuối clip, xác minh đúng nội dung, hướng, tỷ lệ và đồng bộ hình tiếng. Tắt Reels rồi thử lại Facebook Video, MP4 trực tiếp và YouTube. Chỉ công bố hỗ trợ dạng đã đạt VDL-05 và VDL-06.

### Sprint 3 · TikTok

Xem cấu hình và kết quả thực tế trong [biên bản Sprint 3](video-link-sprint-3-local.md).

**VDL-07 · Link chuẩn và link rút gọn** — Dùng lại VDL-02–04. Có thể làm trước nếu Facebook đang chờ quyền truy cập.

- [ ] **BE** — Phân biệt link video chuẩn, link ngắn, trang hồ sơ, live và bài ảnh. Chỉ theo các bước chuyển hướng đã kiểm tra. Đối chiếu ID đích trước tải. Xử lý riêng trường hợp nền tảng chỉ cho nhúng hoặc người tạo giới hạn tải.
- [ ] **FE** — Hiện nguồn TikTok, thông báo yêu cầu dán link một video khi gặp hồ sơ, album hoặc live. Nếu nguồn chỉ cho xem, hiển thị lựa chọn phù hợp theo VDL-01.
- [ ] **Đạt** — Hai cặp link chuẩn/ngắn hợp lệ trỏ về đúng hai clip tương ứng. Link ngắn vòng lặp, hết hạn hoặc đổi sang nguồn chưa duyệt bị chặn. Mẫu chỉ nhúng không sinh tệp MP4 giả.

**VDL-08 · Video dọc và âm thanh TikTok**

- [ ] **BE** — Giữ tỷ lệ khung hình, hướng hiển thị, âm thanh và watermark có trong bản được cung cấp. Kiểm tra metadata xoay và thời lượng sau xử lý. Giới hạn đúng một kết quả.
- [ ] **FE** — Kiểm tra clip 9:16, tên tác giả dài, tiếng Việt có dấu, tên chứa ký tự đặc biệt và tải trên mobile. Xóa kết quả cũ khi đổi link.
- [ ] **Đạt** — Tải được mẫu thật có quyền, phát đủ đầu/giữa/cuối, đúng hướng và tiếng. Đổi ngôn ngữ lúc tải giữ tiến trình. Chỉ bật các dạng có bằng chứng tải thật.

### Sprint 4 · Hồi quy và đánh giá khả năng vận hành

Xem [biên bản Sprint 4](video-link-sprint-4-local.md) để đối chiếu kết quả và các ca còn mở.

**VDL-09 · Trạng thái, hủy và quyền truy cập**

- [ ] **BE** — Kiểm tra lỗi mạng, mất phản hồi sau enqueue, hủy sát lúc hoàn tất, worker dừng giữa lượt, TTL và dọn tệp. Chặn công bố đầu ra sau khi nhận hủy hoặc hết hạn. Đảm bảo chỉ chủ phiên có quyền xem, hủy và tải.
- [ ] **FE** — Bỏ qua phản hồi cũ đến trễ sau hủy hoặc đổi job. Dừng loading ở mọi trạng thái cuối. Kiểm tra lỗi hết hạn ngay sau khi người dùng nhấn tải, giữ người dùng trong Workspace.
- [ ] **Đạt** — Qua các ca LIFE ở mục 5, cả khi thao tác trực tiếp API và khi đi qua FE.

**VDL-10 · Tải đồng thời và đo hiệu năng**

- [ ] **BE** — Chạy ba lượt trên cùng một mẫu từ nguồn kiểm soát, đo thời gian chờ queue, byte đầu, tải, ghép/chuyển mã, sẵn sàng và tải về máy. Lặp khi có job cắt/nén. Ghi CPU, RAM, dung lượng đĩa đỉnh, số kết nối và lỗi theo nguồn.
- [ ] **FE** — Đo riêng từ bấm gửi đến hiện nút tải và từ bấm tải đến tệp lưu xong. Ghi lại phản hồi trạng thái để so với UI. Kiểm tra thao tác hủy trong lúc có job khác.
- [ ] **Đạt** — Hai worker tiến triển đồng thời, không trao nhầm tệp hoặc vượt quota. So sánh trung vị với mốc trước thay đổi trên cùng máy và mẫu. Điều tra khi YouTube chậm hơn trên 20% ở điều kiện mạng kiểm soát. Báo riêng số liệu Internet thực tế.

**VDL-11 · Nghiệm thu và quyết định bật nguồn**

- [ ] **BE** — Chạy lại toàn bộ kiểm thử URL trên cấu hình mạng cuối. Đối chiếu OpenAPI, kiểu dùng chung, quota và khả năng tắt từng nguồn. Ghi phiên bản yt-dlp, FFmpeg, ngày và tỷ lệ đạt theo từng loại link.
- [ ] **FE** — Hồi quy YouTube, tìm kiếm VI/EN, quay lại từ mã mời, tải file và công cụ video cũ. Kiểm tra desktop/mobile và lưu ảnh các trạng thái chính bằng mẫu đã ẩn dữ liệu riêng.
- [ ] **Đạt** — Hoàn tất checklist mục 6. Nguồn chỉ qua mô phỏng vẫn ở trạng thái thử nghiệm. Quyết định phát hành hoặc triển khai nằm ngoài kế hoạch local.

## 4. Kiểm tra bảo mật URL

**Rủi ro chính** — Khi nhận URL đầy đủ, dịch vụ có thể bị lợi dụng để gửi yêu cầu từ mạng backend tới tài nguyên nội bộ (SSRF). Kiểm tra phải bao phủ trình tải, redirect, URL CDN, playlist và từng phân đoạn mà công cụ tự lấy.

### Chuẩn bị môi trường kiểm thử

1. Dùng môi trường QA cục bộ tách khỏi dữ liệu test tay. Chuẩn bị máy chủ HTTPS mô phỏng nguồn được duyệt, máy chủ mô phỏng đích cấm có bộ đếm lượt gọi, DNS giả lập và nhật ký quyết định của lớp kiểm soát mạng. Mọi địa chỉ nhạy cảm trong bộ test chỉ là dữ liệu giả, không kết nối dịch vụ nội bộ hoặc metadata thật.
2. Dùng miền dành cho kiểm thử, chứng chỉ test và CA riêng trong QA. Mô phỏng phân giải và đường ra trong mạng cô lập. Giữ nguyên quy tắc chặn của ứng dụng. Không thêm ngoại lệ cho mạng riêng trong cấu hình thật.
3. Trước từng ca, đặt lại bộ đếm. Gửi một URL được phép và xác nhận máy chủ mẫu có nhận yêu cầu. Chạy ca âm qua cả form và API trực tiếp để xác nhận BE tự kiểm tra. Với redirect, nguồn đầu hợp lệ có thể nhận yêu cầu, đích cấm phải nhận **0**.
4. Lưu bằng chứng gồm mã ca, loại nguồn, quyết định cho phép/chặn, mã lỗi, số kết nối tới đích cấm, số byte và tệp còn lại. Dùng chuỗi đánh dấu giả cho thông tin nhạy cảm để tìm rò rỉ. Che URL, token và chữ ký trong ảnh, log và báo cáo.

### Ma trận bắt buộc

| ID | Cách thử trên mô hình local | Tiêu chí đạt |
|---|---|---|
| URL-01 | Gửi HTTPS hợp lệ, hostname viết hoa, URL ký hợp lệ, rồi thử chuỗi rỗng, URL tương đối, ký tự điều khiển và quá giới hạn. | Dùng bộ phân tích URL chuẩn. Chấp nhận đúng mẫu hợp lệ và giữ nguyên truy vấn có chữ ký. Dữ liệu sai bị chặn trước enqueue. |
| URL-02 | Thử các scheme ngoài HTTPS, URL chứa tên đăng nhập/mật khẩu, cổng ngoài 443, hostname rỗng và địa chỉ IP nhập trực tiếp. | Từ chối trước truy cập mạng. Không gọi trình tải. |
| URL-03 | Thử tên miền gần giống, tên miền được duyệt nằm trong truy vấn, tên Unicode tương tự, subdomain chưa duyệt và hostname có dấu chấm cuối. | Chuẩn hóa hostname và đối chiếu theo toàn bộ tên đã duyệt. Không chấp nhận vì trùng một phần chuỗi. |
| URL-04 | DNS mô phỏng trả IPv4/IPv6 thuộc loopback, mạng riêng, link-local, địa chỉ dành riêng, IPv4 ánh xạ IPv6 hoặc tập kết quả trộn địa chỉ công khai và nội bộ. | Kiểm tra mọi bản ghi A/AAAA tại điểm kết nối. Chặn cả tập có địa chỉ cấm. Đích cấm nhận 0 kết nối. |
| URL-05 | DNS giả lập thay đổi câu trả lời giữa lúc kiểm tra và lúc kết nối hoặc khi thử lại. | Chỉ kết nối IP đã duyệt với đúng hostname và TLS. Kiểm tra lại cho lần kết nối mới. Không có kết nối đến IP bị cấm. |
| URL-06 | Mô phỏng chuyển hướng tới CDN được phép, sang miền lạ, xuống HTTP, chuỗi vòng lặp và quá ba bước. | Kiểm tra từng đích trước khi theo. Đề xuất giới hạn ba bước. Không chuyển tiếp cookie, token MediaKit hoặc header xác thực đến nguồn. |
| URL-07 | Mẫu nguồn trả URL con trỏ đến đích cấm trong video, âm thanh, phân đoạn, playlist hoặc ảnh. Thử đường tải trực tiếp và đường đi qua thư viện. | Quy tắc mạng có hiệu lực với mọi tiến trình. Từ chối tài nguyên bắt buộc bị cấm, bỏ qua ảnh không cần thiết. Không để FE tự tải URL phụ chưa duyệt. |
| URL-08 | Máy chủ mô phỏng trả HTML mang tên MP4, tệp rỗng, âm thanh đơn, dữ liệu lỗi, chứng chỉ sai, byte vượt giới hạn hoặc gửi chậm không kết thúc. | Dừng đúng hạn mức, kiểm tra TLS, không công bố tệp lỗi. Dọn tệp và suất xử lý. |
| URL-09 | Gắn dấu nhận diện giả vào query, token và thông báo lỗi của nguồn. Kiểm tra access log FE/BE, Redis, lỗi job, stdout/stderr, tên tệp và UI sau khi kết thúc. | Không lưu URL nhạy cảm trong các kênh trên. Không còn tệp chứa URL sau khi hoàn tất, hủy, lỗi hoặc dọn TTL. |
| URL-10 | Tắt lớp kiểm soát kết nối hoặc DNS mô phỏng, thử bằng tiến trình tải thật trong QA. Xác minh quy tắc cách ly với dịch vụ giả trên mạng riêng. | Lượt tải dừng an toàn, không tự đi qua đường mạng khác. Đích cấm nhận 0 kết nối. |

**Điều kiện chặn bật nguồn** — Một lần truy cập đích cấm, lộ dữ liệu nhạy cảm hoặc trả kết quả cho sai phiên đều phải được sửa và chạy lại cả nhóm ca liên quan. Mã lỗi hiển thị trên giao diện cần đi kèm bằng chứng từ bộ đếm mạng.

## 5. Cách nghiệm thu local

### Khởi động và kiểm tra cơ sở

Các lệnh dưới đây dùng khi triển khai. Trong giai đoạn lập kế hoạch chỉ tạo tài liệu. Khi đã thêm queue, cập nhật script dev để khởi động cả worker tải. Dùng cấu hình QA riêng cho thử TTL, mạng và dừng worker.

**Terminal backend** — Chạy từ repo backend với Docker đang hoạt động. Dùng `yarn dev --build` khi mã trong image thay đổi.

```sh
cd /Users/vanthinh/Documents/Codex/file-tools-backend
npm run typecheck
node --import tsx --test tests/youtube-progress.test.ts
node contracts/v1/sync-frontend.mjs ../file-tools-frontend --check
yarn dev
```

**Terminal frontend** — Đặt `BACKEND_API_ORIGIN=http://127.0.0.1:3179` trong `.env.local`. Kiểm tra sức khỏe API trước khi mở UI.

```sh
cd /Users/vanthinh/Documents/Codex/file-tools-frontend
curl -fsS http://127.0.0.1:3179/api/health
npm run typecheck
npm run dev
```

**Terminal kiểm thử FE** — Bộ YouTube hiện có dùng Playwright. Chỉ đặt `TEST_YOUTUBE_URL` khi có nguồn được phép để chạy ca tải thật. Đặt thêm `TEST_YOUTUBE_EXPECT_PROGRESS=1` với mẫu đủ dài để quan sát nhiều lần cập nhật.

```sh
cd /Users/vanthinh/Documents/Codex/file-tools-frontend
CHROME_PATH="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" node --test tests/youtube-download.mjs
```

Mở [trang mới dự kiến](http://localhost:3000/video/download) và [trang YouTube hiện có](http://localhost:3000/video/youtube). Trong DevTools theo dõi trạng thái, mã HTTP và số lần POST. Không xuất HAR chứa thông tin xác thực.

### Bộ mẫu và phép đo

| Mẫu | Cách kiểm tra | Kết quả mong đợi |
|---|---|---|
| MP4 H.264/AAC có tổng byte | Mẫu tự tạo 30 giây, có mốc hình và tiếng ở đầu, giữa, cuối. Giới hạn tốc độ nguồn giả để tải ít nhất 8 giây. | Ít nhất hai cập nhật tăng trong khoảng 1–99%. Nếu chỉ sao chép tệp, đối chiếu SHA-256 toàn tệp. Nếu đóng gói lại, đối chiếu luồng đã sao chép. |
| MP4 thiếu tổng byte, chỉ có ước lượng hoặc nhiều luồng | Mô phỏng lần lượt từng trường hợp, xen kẽ sự kiện tải và lặp lại một phần dữ liệu. | Hiện MB hoặc nhãn ước tính phù hợp. Byte không cộng trùng, phần trăm tải không giảm và không báo hoàn tất sớm. |
| Nguồn khác codec, video dọc, có/không có tiếng | Dùng ffprobe đối chiếu codec, số track, độ phân giải, thời lượng và hướng. Mở trên Chrome, kiểm tra ba mốc hình/tiếng. | MP4 phát được, hình H.264 yuv420p, AAC nếu có tiếng. Chênh thời lượng tối đa 1 giây. Với mẫu đồng bộ tự tạo, sai lệch hình tiếng tối đa 100 ms. |
| Facebook Video/Reels, TikTok chuẩn/ngắn | Với từng loại, đối chiếu ID nguồn, ảnh mốc, thời lượng, tiếng và file tải được. Chạy ca bị từ chối riêng bằng mô phỏng. | Mỗi loại bật có bằng chứng tải thật. Ghi riêng nguồn chỉ cho xem, thiếu quyền hoặc chưa có mẫu. |
| Biên dung lượng và thời gian | Kiểm tra dưới, đúng và trên ngưỡng một byte bằng test logic. Dùng giới hạn nhỏ trong QA để mô phỏng vượt khi đang tải, lúc ghép và lúc ghi đầu ra. | Bằng ngưỡng hợp lệ nếu thỏa điều kiện còn lại. Vượt ngưỡng hoặc hết thời gian phải dừng và dọn tệp. |

### Vòng đời, giao diện và hồi quy

| ID | Thao tác | Tiêu chí đạt |
|---|---|---|
| LIFE-01 | Mở hai phiên A/B độc lập. A tạo job. B thử xem, hủy, tải cả GET và POST với token thử nghiệm của A. | B nhận 404, không lộ thông tin. A vẫn tải thành công trước hạn. |
| LIFE-02 | Gửi song song hai lần cùng token. Sau đó dùng các token mới với job video và tài liệu đến khi chạm giới hạn phiên. | Lần gửi trùng chỉ tạo một job. Đúng giới hạn trong `session-limits.ts`, lượt vượt trả 429. Đối soát quota chính xác khi job kết thúc. |
| LIFE-03 | Hủy lần lượt khi chờ, khi tải chậm, khi ghép và sát lúc sẵn sàng. Lặp với mất mạng khi gửi và khi polling. | Sau khi API xác nhận hủy, mục tiêu dừng ghi trong 2 giây trên local. Không xuất bản tệp đã hủy. Nếu hoàn tất trước, trả trạng thái cuối đúng. Kết nối lại không tạo job trùng. |
| LIFE-04 | Trong QA đặt `JOB_TTL_SECONDS=15`, `JOB_SWEEP_SECONDS=1`. Dùng clip nhỏ hoàn tất sớm và một nguồn chậm quá hạn. Thử tải trước và sau hạn, kiểm tra thư mục job. | Đúng hạn, phiên chủ nhận 410 khi metadata còn tồn tại. Dọn tệp kết quả, tệp dở và URL tạm trong tối đa hai chu kỳ quét sau khi tiến trình dừng. |
| LIFE-05 | Dừng worker QA giữa tải rồi khởi động lại. Thử nguồn timeout và enqueue lỗi. | Sau khi queue phát hiện job bị gián đoạn, job kết thúc hoặc khôi phục theo chính sách đã chọn. Không có hai kết quả, suất mồ côi hay tệp tồn quá TTL. |
| LIFE-06 | Desktop 1366×768, mobile 390×844 và 360×800. Dán URL dài, đổi VI/EN, dùng bàn phím, thử thành công, lỗi, hủy và hết hạn. | Không tràn ngang. Có thể thao tác nút chính, nhãn và focus rõ. Đổi ngôn ngữ giữ job. Trạng thái cuối ẩn thanh tiến trình, chỉ `ready` hiện nút tải. |
| LIFE-07 | Chạy lại YouTube chuẩn, Shorts, URL rút gọn, cắt/nén video. Tắt từng nguồn mới và lặp lại trên FE/API. | Luồng cũ hoạt động, nguồn tắt bị từ chối cả khi gọi thẳng API. Tên tệp, MIME, quyền tải và quota đúng từng công cụ. |

**Test cần bổ sung khi code** — BE dự kiến có `tests/video-link-url.test.ts` cho URL và tùy chọn, bộ tích hợp mạng Docker cho URL-04–10 và bộ vòng đời job. FE dự kiến thêm `tests/video-link-download.mjs` dùng Playwright. Giữ bộ test YouTube và chạy `tests/youtube-codecs.test.ts` trong môi trường có FFmpeg/ffprobe. Khi ghi kết quả phải tách số ca đạt, lỗi và bỏ qua do thiếu mẫu hoặc phụ thuộc.

## 6. Checklist chốt MVP

- [ ] Mỗi slice ghi người kiểm tra, commit FE/BE, ngày, môi trường và bằng chứng. Cả hai repo qua typecheck, hợp đồng đã đồng bộ.
- [ ] URL-01–10 và LIFE-01–07 đạt. Đích cấm nhận 0 kết nối. Kiểm tra cả qua giao diện và request trực tiếp.
- [ ] MP4 trực tiếp qua mẫu thật do nhóm quản lý. Facebook và TikTok ghi kết quả riêng từng loại link. Nếu chưa tải thật được, để mở hạng mục đó và ghi lý do.
- [ ] Đã kiểm tra đầu ra bằng ffprobe, phát trên trình duyệt, hủy, quota, quyền tải và dọn tệp. Ghi số liệu hiệu năng theo từng nguồn.
- [ ] Mỗi nguồn có công tắc tắt riêng. Thử tắt một nguồn và xác nhận những nguồn còn lại vẫn đạt.
- [ ] Có biên bản local theo mẫu sau. Mốc hoàn thành tài liệu này không bao gồm merge hay deploy VPS.

| Nguồn / dạng link | Mẫu thật đạt/tổng | Mô phỏng đạt/tổng | Ca URL và LIFE | Thời gian trung vị | Lỗi còn mở | Quyết định |
|---|---|---|---|---|---|---|
| MP4 trực tiếp | — | — | — | — | — | Chờ kiểm tra |
| Facebook Video | — | — | — | — | — | Chờ kiểm tra |
| Facebook Reels | — | — | — | — | — | Chờ kiểm tra |
| Facebook chia sẻ | — | — | — | — | — | Chờ kiểm tra |
| TikTok chuẩn | — | — | — | — | — | Chờ kiểm tra |
| TikTok link ngắn | — | — | — | — | — | Chờ kiểm tra |
| YouTube hồi quy | — | — | — | — | — | Chờ kiểm tra |

## Tài liệu đối chiếu khi triển khai

- [OWASP · Phòng chống SSRF](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html) hướng dẫn kiểm soát URL, DNS, đích đến và chuyển hướng.
- [Meta · How We Combat Scraping](https://about.fb.com/news/2021/04/how-we-combat-scraping/) nêu yêu cầu về quyền thu thập tự động. Kiểm tra lại phương thức và điều khoản áp dụng trước khi thử nguồn thật.
- [TikTok · Video Object](https://developers.tiktok.com/docs/en/tiktok-api-v2-video-object) mô tả dữ liệu chia sẻ và nhúng. Xác minh quyền lấy tệp riêng ở VDL-01.
- [yt-dlp · Danh sách nguồn](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md) và [FAQ](https://github.com/yt-dlp/yt-dlp/wiki/FAQ) giúp chọn bộ xử lý để thử nghiệm. Kiểm tra lại với bản cài trong image media và từng mẫu cụ thể.
