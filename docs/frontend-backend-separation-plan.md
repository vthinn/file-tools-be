# Kế hoạch tách repo Frontend và Backend

## Trạng thái triển khai local

- SPLIT-00, BE-01, FE-01 và BE-02 đã có mã trong hai repo Git local `file-tools-frontend` và `file-tools-backend`. Cả hai image chạy qua Caddy tại cổng thử 3180.
- Repo gốc tiếp tục là bản tham chiếu trong đợt chuyển đổi. Chưa đưa hai repo lên remote và chưa chuyển traffic hoặc dữ liệu VPS.
- BE-03 đã triển khai và kiểm thử trên stack QA riêng ở cổng 3183. PostgreSQL giữ dữ liệu mã mời và Redis tiếp tục giữ phiên. Đợt chuyển VPS vẫn nằm trong backlog.

## 1. Kết quả cần đạt

Tách dự án hiện tại thành hai repo độc lập. Tên đề xuất là `file-tools-frontend` và `file-tools-backend`. Mỗi repo có dependency, quy trình build, bộ kiểm thử và phiên bản image riêng.

- **Frontend** sở hữu giao diện Next.js, trải nghiệm chọn tệp, form, xem trước, trạng thái và tải kết quả. Merge/Split, PDF ↔ ảnh, chèn hình chữ ký, watermark và đánh số trang tiếp tục xử lý tệp trên thiết bị.
- **Backend** sở hữu API, mã mời, phiên, quota, job, worker, kết nối Redis/database, thư mục tệp tạm và hạ tầng triển khai Docker.
- **Git lưu mã nguồn và cấu hình mẫu.** Dữ liệu chạy thật nằm trong database, Redis hoặc Docker volume. Tệp người dùng, mật khẩu PDF, khóa mã hóa, dữ liệu database, bản sao lưu và `.env` thật nằm ngoài Git.
- Giữ URL công cụ, luồng thao tác và hợp đồng API đang dùng trong lần tách đầu. Không mở rộng sang tài khoản, lịch sử xử lý hay lưu tài liệu lâu dài trong đợt tách repo.

## 2. Ranh giới mã nguồn

| Thành phần hiện tại | Repo đích | Cách tách |
|---|---|---|
| Trang Next.js, layout, CSS, font, PDF.js assets | Frontend | Giữ `src/app` phần giao diện, `public/` và script tạo PDF.js assets. |
| `src/features/pdf`, `pdf-images`, `pdf-marks` | Frontend | Chạy hoàn toàn trên trình duyệt. Giữ các kiểm thử thao tác và kiểm tra lưu lượng mạng. |
| Form Office, video, PDF server và mã mời | Frontend | Giữ thành phần hiển thị, upload client, polling và tải xuống. Chỉ import kiểu dữ liệu giao tiếp và nội dung hiển thị. |
| `src/app/api/*` | Backend | Giữ API với Next.js ở chế độ API-only để giảm phạm vi thay đổi. Giữ `/api/session`, `/api/invite`, `/api/office`, `/api/word`, `/api/video`, `/api/pdf` và các đường dẫn tải kết quả. |
| `src/features/job-runtime`, `beta`, phần máy chủ của `word`, `media`, `pdf-server` | Backend | Chuyển queue, upload, xác thực, quota, quản lý tệp, mật khẩu tạm và worker. Tách client HTTP ra khỏi các module này. |
| Hợp đồng API gồm kiểu job, tham số và mã lỗi | Backend quản lý, Frontend dùng | Backend lưu OpenAPI và xuất hợp đồng có phiên bản. Frontend lưu bản kiểu đã sinh tương ứng và gọi API qua client. CI phát hiện sai lệch. Không cần repo thứ ba hay import đường dẫn giữa hai repo. |
| Dockerfile, Compose, Caddy, migration | Backend | Backend build API và worker, sở hữu Compose cho stack. Frontend có Dockerfile riêng cho image UI. Compose nhận phiên bản image frontend qua biến cấu hình. |
| CLI quản lý mã mời, kiểm thử Redis/quota/worker | Backend | Chạy với môi trường backend. Bộ kiểm thử xuyên hai repo chạy trên cặp image đã chọn. |

## 3. Kiến trúc triển khai

```mermaid
flowchart LR
    Browser["Trình duyệt"] --> Gateway["Caddy · HTTPS"]
    Browser --- Local["Công cụ PDF chạy tại thiết bị"]
    Gateway -->|"/ và trang công cụ"| UI["Image Frontend"]
    Gateway -->|"/api/*"| API["Image Backend API"]
    UI -->|"Kiểm tra quyền beta phía máy chủ"| API
    API --> Redis["Redis · phiên, quota, hàng đợi"]
    API --> Files["Volume · tệp tạm và kết quả"]
    Redis --> Workers["Worker Office, video, PDF"]
    Workers --> Files
    API --> DB["PostgreSQL · mã mời bền vững"]
```

- **VPS.** Một tên miền. Caddy chuyển trang và asset frontend đến UI, `/api/*` đến API. Upload đi thẳng từ Caddy đến API, tránh qua tiến trình Next.js của frontend. Giữ giới hạn upload, timeout và cách xác định IP qua proxy. Redis, PostgreSQL, API nội bộ và worker không mở cổng công khai.
- **Local.** Chạy backend bằng Compose. Frontend chạy bằng `npm run dev` với cấu hình proxy nội bộ cho `/api/*`, hoặc chạy cả hai qua Caddy local để kiểm thử giống VPS. Frontend gửi yêu cầu bằng URL tương đối. Địa chỉ API nội bộ chỉ dùng trong cấu hình phía máy chủ.
- **Phiên và beta.** Backend đặt và xác thực cookie `xuong_tep_session`. Giữ `HttpOnly`, `SameSite=Lax`, `Path=/` và `Secure` trên HTTPS. Thay việc kiểm tra Redis trong frontend proxy bằng một endpoint backend nội bộ nhận cookie của yêu cầu, trả trạng thái quyền truy cập và dùng `no-store`. Phân biệt chưa có quyền với backend không khả dụng. API tiếp tục tự kiểm tra quyền cho từng job, kể cả khi gọi trực tiếp. Giữ giới hạn đường dẫn chuyển về sau khi nhập mã mời.
- **Cấu hình tính năng.** Backend sở hữu trạng thái bật/tắt preset Nén mạnh và giới hạn thực tế. Frontend đọc cấu hình khả dụng theo hợp đồng API để tránh hiện một lựa chọn mà worker chưa hỗ trợ.
- **Mạng Docker.** Caddy, UI và API tham gia mạng định tuyến riêng. API và các worker tham gia mạng nội bộ cho Redis/volume. Chỉ API cần kết nối PostgreSQL. Frontend không có thông tin đăng nhập database hoặc quyền đọc volume job.

## 4. Dữ liệu và quyền sở hữu

Hiện tại Redis giữ phiên, mã mời, quota và hàng đợi. Tệp đầu vào/đầu ra nằm trên volume Docker. Dự án chưa có database quan hệ. Đề xuất bổ sung PostgreSQL **sau khi hai repo chạy ổn định**, với phạm vi đầu tiên là mã mời beta cần quản lý lâu dài.

| Dữ liệu | Nơi lưu | Quy tắc |
|---|---|---|
| Phiên, quota, trạng thái BullMQ, yêu cầu hủy | Redis | Giữ TTL và giới hạn hiện tại. Giữ Redis làm nguồn trạng thái cho job để tránh đồng bộ hai chiều với database. |
| Mã mời beta | PostgreSQL sau slice BE-03 | Lưu ID, hash mã, thời điểm tạo/hết hạn, lượt xác nhận còn lại và thời điểm thu hồi nếu có. Mã rõ chỉ trả khi tạo. |
| Tệp nhập, tệp kết quả | Volume backend theo từng nhóm công cụ | API và worker dùng chung volume tương ứng. Giữ thời hạn tải mặc định một giờ và tác vụ dọn tệp. Binary không ghi vào database. |
| Mật khẩu PDF và khóa mã hóa | Redis TTL ngắn cho bản mã. Volume khóa riêng theo cấu hình hiện tại | Duy trì thời hạn tối đa năm phút, xóa khi job kết thúc và không ghi thông tin bí mật vào log hoặc Git. |
| PDF, ảnh và chữ ký dùng trong công cụ trình duyệt | Bộ nhớ và dữ liệu tải xuống của thiết bị | Không gửi lên backend và không đưa vào quota job. |

### Thiết kế bước đầu cho PostgreSQL

- Dùng migration có thứ tự trong repo backend. Bảng `invites` lưu trạng thái mã. Một bảng lượt xác nhận có khóa duy nhất theo ID phiên hoặc yêu cầu để tránh tiêu hao thêm lượt khi thử lại cùng giao dịch.
- Xác nhận mã bằng giao dịch duy nhất. Kiểm tra hash, hạn và lượt còn lại, rồi trừ lượt và ghi nhận giao dịch. Chỉ trả cookie sau khi tạo phiên Redis thành công. Khi ghi Redis thất bại sau khi giao dịch đã lưu, thử lại cùng định danh để hoàn tất việc cấp phiên mà không trừ thêm lượt.
- Khi cấp hoặc kiểm tra phiên beta, giữ nguyên nguyên tắc hết hạn theo mã mời. Sau khi chuyển nguồn dữ liệu, kiểm tra hết hạn và thu hồi dựa vào bản ghi PostgreSQL. Kiểm thử để thao tác thu hồi có hiệu lực với cả phiên đã cấp.
- Dùng tài khoản database có quyền tối thiểu, tách quyền chạy migration và quyền chạy ứng dụng. Có bài kiểm thử khôi phục snapshot database. Giữ tính năng lịch sử và lưu file lâu dài ngoài phạm vi hiện tại.

## 5. Backlog triển khai theo slice

| Slice | Công việc | Nghiệm thu |
|---|---|---|
| **SPLIT-00 · Chốt đường cơ sở** | Lập danh sách URL, hợp đồng upload, giới hạn tệp, trạng thái job, cookie, lỗi và tính năng beta. Ghi lại image hiện tại, tên volume và cách dựng stack QA. Chốt cách giữ lịch sử Git nếu workspace có lịch sử cần mang sang hai repo. | Chạy và ghi kết quả bộ test hiện tại. Xác định đúng các volume đang chứa Redis, tệp công việc và khóa PDF. |
| **BE-01 · Backend API và worker** | Tách API, queue, access control và worker sang repo backend. Giữ tên queue, kiểu upload, mã job, đường dẫn kết quả, TTL và biến cấu hình tương thích. Tạo cấu hình local và health check. Xuất hợp đồng API có phiên bản. | API chạy độc lập không có frontend. Test Office/video/PDF server, quota, job đồng thời, hủy, hết hạn, retry và tải chéo phiên đều đạt. |
| **FE-01 · Frontend và client API** | Tách giao diện và các công cụ local sang repo frontend. Tạo client dùng URL tương đối, tách kiểu giao tiếp khỏi code Redis/worker. Thay kiểm tra beta bằng endpoint của backend. | Frontend build độc lập không cần database hoặc Redis. Giao diện hoạt động với backend QA. Công cụ local xuất tệp được khi API tắt trong cấu hình không bật beta và không gửi nội dung tệp qua mạng. |
| **BE-02 · Docker hai image** | Build frontend và backend riêng. Dùng Compose trong repo backend để ghép image frontend, API, worker, Redis và Caddy. Cấu hình secret, volume, mạng, tuyến `/api/*` và health check. | Một tên miền phục vụ UI và API. Login mã mời, cookie HTTPS, upload video, hủy và tải tệp đạt qua Caddy. Kiểm tra frontend container không có secret hay mount volume backend. |
| **BE-03 · PostgreSQL cho mã mời** | Thêm database, migration, CLI quản lý mã mời và lớp truy cập dữ liệu. Kiểm thử giao dịch đồng thời, retry khi Redis lỗi, thu hồi, sao lưu và khôi phục. Lập quy trình chuyển mã mời từ Redis. | Không phát quá số lượt khi nhiều người đổi mã đồng thời. Thử lại không trừ thêm lượt. Hết hạn và thu hồi xử lý đúng. Dịch vụ phục hồi được từ bản sao lưu đã kiểm thử. |
| **RELEASE-01 · Chuyển beta** | Chạy cả hai repo trên stack QA và kiểm tra bản build đã chọn. Chuyển VPS sang cặp image đã xác minh, theo dõi job rồi mới chuyển nguồn lưu mã mời nếu dùng PostgreSQL. | Toàn bộ công cụ đang có chạy qua URL cũ. Quota, mã mời, quyền tải và thời hạn tệp đúng. Bản quay lui đã chạy thử trên QA. |

**Thứ tự đề xuất:** SPLIT-00 → BE-01 → FE-01 và BE-02 → xác minh stack QA → RELEASE-01 cho tách repo → BE-03 và một lượt phát hành riêng cho PostgreSQL. Có thể phát triển BE-03 trên QA sớm, nhưng tách thời điểm đổi database khỏi thời điểm đổi kiến trúc triển khai để dễ khoanh lỗi và quay lui.

## 6. Chuyển dữ liệu và quay lui

### Đợt tách repo

1. Dựng stack QA riêng bằng hai image đã ghim phiên bản. Chạy test trực tiếp API, qua Caddy và qua trình duyệt.
2. Trên VPS, ngừng nhận job mới và đợi job đang chờ/chạy kết thúc. Ghi nhận những kết quả vẫn còn quyền tải và thời hạn còn lại.
3. Dừng tiến trình ghi cũ trước khi gắn volume vào stack mới. Nếu chuyển stack Compose, chỉ định đúng tên volume hiện có để giữ Redis, tệp kết quả và khóa PDF. Tạo snapshot nhất quán và xác minh khả năng khôi phục. Không chạy hai nhóm worker cùng lúc trên cùng dữ liệu thật.
4. Chuyển định tuyến, kiểm tra quyền tải của các kết quả còn TTL, tạo job tổng hợp theo từng nhóm, rồi mở lại việc nhận job.
5. Nếu cần quay lui, ngừng nhận job, để stack mới dừng ghi rồi khôi phục cặp image và cấu hình Caddy trước đó. Dùng lại dữ liệu hiện tại nếu hợp đồng Redis và volume còn tương thích. Chỉ phục hồi snapshot khi cần, vì snapshot không có job phát sinh sau mốc chụp.

### Đợt chuyển mã mời sang PostgreSQL

1. Tạm ngừng tạo và đổi mã trong lúc chuyển. Xuất mã chưa hết hạn với ID, hash, lượt còn lại và mốc hết hạn tuyệt đối. Không xuất mã rõ.
2. Import theo ID để chạy lại không tạo bản ghi trùng. Đối soát số lượng, thời hạn và lượt còn lại. Kiểm tra các phiên Redis hiện có vẫn xác thực qua đúng ID mã mời trong PostgreSQL.
3. Chuyển đồng thời CLI tạo mã và API xác nhận sang PostgreSQL. Mở lại lưu lượng sau smoke test.
4. Nếu phải quay lui sau khi đã nhận lượt mới, tạm dừng xác nhận và đối soát mã mới, lượt còn lại, thu hồi và thời hạn từ PostgreSQL trước khi cho Redis làm nguồn lại. Không bật lại bản ghi Redis cũ còn số lượt đã bị tiêu hao.

## 7. Ma trận nghiệm thu trước khi mở lại beta

| Kiểm tra | Kết quả yêu cầu |
|---|---|
| PDF chạy tại thiết bị | Gộp/tách, PDF ↔ ảnh, chèn chữ ký, watermark và số trang xuất đúng. Không có request chứa tệp nguồn hoặc dấu. |
| Luồng job máy chủ | Word/PPTX/Excel → PDF, Trim/Compress MP4, Compress/Protect/Unlock PDF đều đi đủ upload → trạng thái → tải kết quả. |
| Tải, hủy và hết hạn | Phiên khác không truy cập được kết quả. Hủy khi đang chờ/đang chạy theo hành vi hiện tại của video. Tệp hết hạn mất quyền tải và được dọn khỏi volume. |
| Quota và nhiều job đồng thời | Giữ quy tắc hiện tại giữa các nhóm công cụ. Gửi lại cùng mã job không tạo bản sao ngoài dự kiến. |
| Truy cập qua Caddy | Cookie HTTPS dùng được cho các API cùng tên miền. Người chưa có mã mời vẫn được chuyển đúng đến trang nhập mã. Không lộ cổng Redis/database. |
| Phát hành và quay lui | Build hai repo độc lập, kiểm thử cặp phiên bản image trước khi lên VPS, chạy thử quay lui trên QA. |
