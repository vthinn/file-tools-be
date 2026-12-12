# Kế hoạch chuyển ngôn ngữ Việt–Anh cho MediaKit

## 1. Phạm vi và thứ tự

Tiếng Việt là mặc định khi truy cập lần đầu. Người dùng chọn **Tiếng Việt** hoặc **English** trong sidebar. MediaKit ghi nhớ lựa chọn trên trình duyệt và áp dụng cho trang hiện tại, 29 công cụ, trang nhập mã mời và các thông báo trong luồng xử lý.

| Sprint | Kết quả người dùng nhận được | Slice | Điều kiện qua sprint |
|---|---|---|---|
| 1 | Chọn ngôn ngữ ở sidebar, xem danh mục và thử hai luồng mẫu | I18N-01 đến I18N-03 | Lựa chọn tồn tại sau khi tải lại. Đổi ngôn ngữ trong Ghép PDF và Nén Video vẫn giữ được tệp và tiến trình. |
| 2 | Sử dụng toàn bộ 29 công cụ bằng tiếng Việt hoặc tiếng Anh | I18N-04 đến I18N-07 | Các workspace và trang danh mục hiển thị đúng thứ tiếng. Tìm kiếm được bằng từ khóa Việt có dấu, bỏ dấu và tiếng Anh. |
| 3 | Đọc được thông báo lỗi và theo dõi job bằng ngôn ngữ đã chọn | I18N-08 đến I18N-09 | Qua ma trận hồi quy hai ngôn ngữ trên local, gồm quota, mã mời, hủy, tải và hết hạn. |

FE là repo `file-tools-frontend`. BE là repo `file-tools-backend`. Các bước nghiệm thu dùng môi trường local trong cả ba sprint.

## 2. Trải nghiệm và thiết kế kỹ thuật

### Điều hướng và bộ chọn

- Desktop dùng sidebar bên trái. Tái sử dụng bốn mục **Tất cả công cụ**, **Công cụ PDF**, **Công cụ Video**, **Chuyển đổi định dạng** từ `src/components/site-navigation.tsx`. Đặt bộ chọn ngôn ngữ ở cuối sidebar, hiển thị lựa chọn hiện tại.
- Mobile mở cùng sidebar bằng nút menu ở header. Khi mở, focus đi vào menu. Phím Escape đóng menu và trả focus cho nút mở. Bộ chọn dùng nhãn đọc được bằng trình đọc màn hình và hỗ trợ bàn phím.
- Hiển thị tên lựa chọn theo cách viết bản địa **Tiếng Việt** và **English**. Các trang dùng chung URL giữa hai ngôn ngữ. Đổi lựa chọn ngay trên trang giữ đường dẫn, query string, tệp đang chọn, vị trí đang chỉnh và phiên xử lý.

### Lưu ngôn ngữ và dựng trang

| Thành phần | Thiết kế đề xuất |
|---|---|
| Giá trị | Dùng kiểu `vi \| en`. Cookie thiếu hoặc mang giá trị ngoài hai ngôn ngữ được xử lý như `vi`. |
| Lưu lựa chọn | Server Action của FE kiểm tra giá trị, ghi cookie riêng `mediakit_locale` với `Path=/`, `SameSite=Lax` và `HttpOnly`. Dùng `Secure` khi chạy HTTPS. Thời hạn đề xuất là một năm. |
| SSR và client | `src/app/layout.tsx` đọc cookie để xác định nội dung, metadata và `<html lang>`. Dùng dictionary tương ứng ở các Server Component và cơ chế truy cập bản dịch dùng chung cho Client Component. Server Action làm mới nội dung ngay trên trang. Giữ định danh component của workspace ổn định để React bảo toàn trạng thái. |
| Từ điển | Đặt mã bản dịch theo tính năng dưới `src/i18n/`. Hai bộ từ điển dùng chung kiểu khóa và tham số. Dùng mã công cụ, mã nhóm, đường dẫn và capability làm định danh cho điều hướng, tìm kiếm và quản lý quyền khả dụng. |
| Văn bản động | Định dạng số, dung lượng và thời gian qua `Intl` với locale phù hợp. Truyền dữ liệu thô vào bản dịch và dựng chuỗi lúc hiển thị, kể cả lỗi đã được nhận trước khi đổi ngôn ngữ. |
| Phiên và worker | Cookie ngôn ngữ thuộc FE. Cookie phiên, quota, token và thời hạn job tiếp tục qua luồng hiện hành. Lựa chọn ngôn ngữ OCR và ngôn ngữ giao diện được lưu và áp dụng độc lập. |

Việc đọc cookie tại layout chuyển các trang liên quan sang dựng theo yêu cầu trên cấu hình hiện tại. Sprint 1 kiểm tra cả `npm run dev` và `npm run build` để xác nhận tải trực tiếp đúng ngôn ngữ và giao diện không nháy sang tiếng khác trước khi hydrate. [Next.js về đọc và ghi cookie](https://nextjs.org/docs/app/api-reference/functions/cookies)

### Hợp đồng lỗi FE/BE

- Giữ trường `error` tiếng Việt cho client hiện tại, bổ sung `errorCode` và `errorParams` tùy chọn vào phản hồi lỗi hoặc trạng thái `failed`. Giữ HTTP status và trạng thái job làm tín hiệu xử lý của client.
- Ưu tiên mã có ngữ nghĩa ổn định cho tệp sai định dạng, giới hạn kích thước, quota, quyền tải, hủy, hết hạn, lỗi chuyển đổi và mã mời. Ví dụ `QUOTA_ACTIVE_LIMIT` kèm `{ "limit": 2 }`. Dùng tham số có kiểu rõ ràng, chẳng hạn số byte, số clip và thời hạn.
- FE hiển thị thông báo theo mã và locale hiện hành. Chuẩn bị thông báo tổng quát bản địa hóa khi API cũ chưa có mã hoặc trả mã chưa nhận biết. Các chỗ cần thông tin sửa lỗi cụ thể phải nằm trong ma trận dịch trước khi nghiệm thu.
- Giữ tương thích với job tồn tại trước khi bổ sung mã. API ánh xạ lý do lỗi cũ mà dự án đã công bố hoặc trả mã lỗi tổng quát. Cập nhật [OpenAPI](../contracts/v1/openapi.yaml) và dùng script đồng bộ contract với FE.

## 3. Sprint 1 · Sidebar và hai luồng mẫu

### I18N-01 · Lưu ngôn ngữ và đồng bộ trang

- **FE** — Thêm bộ phân giải locale, cookie, Server Action và dictionary có kiểu tham số. Đọc lựa chọn ở layout, truyền locale cho component và nội dung trên máy chủ. Đặt cơ chế cập nhật ngôn ngữ ở phía trên các workspace để giữ trạng thái.
- **BE** — Dùng API phiên và capabilities hiện hành làm dữ liệu để xác minh việc đổi ngôn ngữ vẫn dùng đúng phiên local.
- **Nghiệm thu local** — Browser context mới và cookie sai cho `lang="vi"`. Chọn English, tải lại và truy cập URL trực tiếp đều được `lang="en"` cùng metadata tiếng Anh. Hai browser context lưu lựa chọn riêng. Phản hồi thao tác lỗi giữ lựa chọn đã lưu và cho thử lại.

### I18N-02 · Sidebar desktop và menu mobile

- **FE** — Chuyển điều hướng hiện tại vào sidebar có trạng thái mục đang chọn. Tạo nút mở trên mobile. Đặt bộ chọn ngôn ngữ ở cuối và dịch cả nhãn đọc bằng trình đọc màn hình. Đổi ngôn ngữ trên trang chi tiết giữ URL và query string.
- **BE** — Kiểm tra luồng nhập mã mời và URL quay về trang công cụ với cùng phiên trên stack QA.
- **Nghiệm thu local** — Ở 1360 px và 390 px, người dùng tìm thấy bộ chọn và chuyển được bằng bàn phím. Menu đóng bằng Escape, focus trở lại nút mở. Trang có `?mode=editable` giữ chế độ sau khi đổi ngôn ngữ. Luồng nhập mã mời giữ lựa chọn và quay về đúng trang.

### I18N-03 · Danh mục, quota và hai luồng đại diện

- **FE** — Dịch trang chủ, thẻ công cụ, bộ lọc, trạng thái trống, quota và màn hình nhập mã mời. Áp dụng dictionary cho **Ghép PDF** chạy trên trình duyệt và **Nén Video** chạy qua worker. Lưu mã lỗi và tham số ở state để có thể dựng lại thông báo khi đổi locale.
- **BE** — Chốt cấu trúc `errorCode` / `errorParams`. Bổ sung trước các mã cần cho upload video và quota của luồng thí điểm, rồi cập nhật OpenAPI và contract liên quan.
- **Nghiệm thu local** — Đổi Việt → Anh khi hai PDF đã chọn vẫn giữ thứ tự và ghép được. Đổi ngôn ngữ trong lúc nén giữ preset, token, tiến trình và quyền tải của cùng job. Khi đổi ở màn hình kết quả, nhãn tải và thời hạn hiển thị đúng ngôn ngữ.

## 4. Sprint 2 · Dịch đủ 29 công cụ

### I18N-04 · Thành phần Workspace dùng chung và tìm kiếm

- **FE** — Dịch dropzone, xem trước, tùy chọn, tiến trình, hủy, kết quả, hết hạn, tải và làm tiếp. Dùng danh mục bản dịch cho cả tên trang, thẻ và sidebar. Lập chỉ mục tìm kiếm với tên và từ khóa của cả hai ngôn ngữ.
- **BE** — Đối chiếu dữ liệu quota, khả dụng và thời hạn theo hai locale để bảo đảm FE dùng đúng giá trị từ API.
- **Nghiệm thu local** — `ghep pdf`, `ghép pdf` và `merge pdf` tìm được Ghép PDF ở cả hai chế độ. Bật đủ capability cho phép thấy 29 thẻ ở chế độ dev. Dùng số lượng và thời hạn từ cùng dữ liệu API để thử cả định dạng số Việt lẫn Anh.

### I18N-05 · PDF và công cụ ảnh

- **FE** — Dịch ghép, tách, nén, bảo vệ, mở khóa, chữ ký, watermark, đánh số trang và chuyển đổi PDF–ảnh. Bao phủ thông báo kéo thả, phạm vi trang, mật khẩu và cảnh báo do thao tác trên trình duyệt sinh ra.
- **BE** — Bổ sung mã lỗi PDF phía máy chủ cho giới hạn kích thước, mật khẩu, thao tác và xử lý thất bại. Giữ cách hiển thị lỗi tương thích cho client cũ.
- **Nghiệm thu local** — Dùng PDF nhiều trang và PDF khóa mật khẩu thử tách, xem trước, mật khẩu sai và tải kết quả. Chữ ký hoặc watermark do người dùng nhập được lưu đúng theo nội dung họ đã nhập khi đổi ngôn ngữ.

### I18N-06 · Office và OCR

- **FE** — Dịch Word/Excel/PowerPoint sang PDF, PDF sang Office, OCR tiếng Việt và PDF scan sang Excel. Dịch chế độ giữ bố cục hoặc chỉnh sửa, hướng dẫn bảng và các thông báo chất lượng OCR. Hiển thị rõ lựa chọn ngôn ngữ nhận dạng.
- **BE** — Bổ sung mã lỗi Office/OCR cho tệp thiếu, tệp sai định dạng, lỗi nhận dạng hoặc chuyển đổi và các tùy chọn ngoài phạm vi.
- **Nghiệm thu local** — Chọn giao diện English và OCR tiếng Việt trên cùng lượt xử lý. Tải được tài liệu chứa tiếng Việt có dấu. Kiểm tra cả hai chế độ PDF sang slide, gồm URL có query và trạng thái tải.

### I18N-07 · Video và âm thanh

- **FE** — Dịch cắt, nén, nén theo dung lượng mục tiêu, chuyển sang MP4, ghép, xoay, tắt tiếng, đổi khung hình và trích xuất âm thanh. Dịch preset, timeline, hướng dẫn Fit/Fill, chọn track mặc định, thông báo sai kích thước và nhãn tải MP3/WAV.
- **BE** — Mở rộng mã lỗi video cho các ca thời lượng, dung lượng mục tiêu quá thấp, nguồn thiếu track hoặc lỗi xuất. Dùng số byte và thời lượng từ kết quả worker làm dữ liệu cho bản dịch.
- **Nghiệm thu local** — Bộ kiểm thử mở 29 đường dẫn trong cả hai ngôn ngữ với các cờ local bật. Kiểm tra video preview, preset nén, đổi khung, nút tải MP4/MP3/WAV và bố cục ở 1360 px và 390 px.

## 5. Sprint 3 · Lỗi hệ thống và hồi quy tích hợp

### I18N-08 · Hoàn thiện mã lỗi và tương thích

- **FE** — Ánh xạ lỗi từ API, lỗi kết nối và fallback theo locale. Rà nhãn hỗ trợ tiếp cận, trạng thái thông báo, tiêu đề trang và màn hình mã mời. Kiểm tra dictionary đủ khóa và tham số trùng nhau ở cả hai ngôn ngữ.
- **BE** — Hoàn thiện mã lỗi quota, phiên, mã mời, quyền tải, hủy và hết hạn trong API dùng chung. Kiểm tra client chỉ đọc `error` vẫn hoạt động. Giữ cách đọc trạng thái job cũ khi worker đã được cập nhật.
- **Nghiệm thu local** — Cùng một lỗi có cùng HTTP status và mã ở hai phiên. FE hiển thị nội dung đúng ngôn ngữ cho tệp sai, quá kích thước, hết quota, thiếu phiên, job thất bại và hết hạn. Lỗi đang hiển thị đổi theo lựa chọn mà không cần gửi lại job.

### I18N-09 · Nghiệm thu local

- **FE** — Mở rộng Playwright trong `tests/tool-hub-workspace.mjs` và `tests/workspace-regression.mjs`. Thêm ca đổi ngôn ngữ trước khi gửi, khi chờ, khi đang chạy và khi đã có kết quả. Tránh dựa vào một nhãn tiếng Việt cố định trong ca kiểm thử cả hai locale.
- **BE** — Chạy lại quota, lỗi worker và quyền tải trên stack QA riêng. Kiểm tra mã lỗi theo OpenAPI, lỗi thiếu hoặc lạ và các tham số được dùng trong từ điển.
- **Nghiệm thu local** — Qua toàn bộ ma trận bên dưới. Ghi phiên bản trình duyệt, lệnh chạy, fixture và kết quả từng ca. Xác nhận cả hai repo qua typecheck, contract đồng bộ và frontend build thành công.

## 6. Ma trận kiểm thử local

| Ca | Xác nhận đạt |
|---|---|
| **LANG-01 · Mặc định và lưu lựa chọn** | Context mới dùng tiếng Việt. Sau khi chọn English, refresh, mở tab mới cùng trình duyệt và mở trang trực tiếp đều hiện tiếng Anh. Cookie lỗi về tiếng Việt. |
| **LANG-02 · Sidebar và điều hướng** | Menu dùng được ở 1360 px, 390 px và bằng bàn phím. Đúng mục đang chọn, `aria-current`, focus và `html lang`. URL và query của trang không đổi khi đổi ngôn ngữ. |
| **LANG-03 · Danh mục và tìm kiếm** | 29 công cụ truy cập được ở cả hai locale khi bật đủ capability. Tiêu đề thẻ, metadata, từ khóa, bộ lọc và trạng thái trống đều đúng. |
| **LANG-04 · Trạng thái đang thao tác** | Ghép PDF giữ tệp và thứ tự. Nén Video giữ clip, preset, token và song song chỉ có một job được tạo khi đổi Việt → Anh → Việt. Tiến trình và quyền tải vẫn theo cùng job. |
| **LANG-05 · Lỗi và quyền tải** | Bao phủ lỗi tệp đầu vào, quota, phiên, quyền sở hữu, hủy, thất bại và hết hạn. Với tệp hết hạn, FE bỏ nút tải và API trả `410`. Xác nhận mã ổn định và văn bản dịch đúng. |
| **LANG-06 · Dữ liệu do người dùng nhập** | Tên và nội dung tệp nguồn, chữ ký, watermark cùng lựa chọn OCR được bảo toàn khi đổi ngôn ngữ. Tệp kết quả vẫn đọc được. |
| **LANG-07 · Tương thích và tiếp cận** | Client cũ đọc `error` được, client mới có bản dịch khi gặp mã lạ, trình đọc màn hình nhận đúng ngôn ngữ. Kiểm tra màn hình mã mời, tải trực tiếp và không có lỗi hydration. |

## 7. Cách chạy

1. Ở backend chạy `yarn dev`. Khi đã thay đổi mã BE, dùng `yarn dev --build`. Xác nhận API trên `http://127.0.0.1:3179` và bật đầy đủ capability cho bộ 29 công cụ.
2. Ở frontend đặt `BACKEND_API_ORIGIN=http://127.0.0.1:3179` trong `.env.local`, rồi chạy `npm run dev`. Mở `http://localhost:3000`. Dùng hai browser context độc lập để thử mặc định và lưu lựa chọn.
3. Dùng lại fixture PDF nhiều trang, PDF khóa, Word tiếng Việt, PDF scan có bảng, MP4 có audio và MP4 nén mục tiêu từ [kế hoạch PDF](pdf-expansion-plan.md), [kế hoạch Video](video-expansion-plan.md) và [bộ hồi quy hiện tại](full-regression-local.md). Với ca hết hạn, dùng backend QA TTL ngắn và fixture nhỏ để kiểm thử tải trước và sau TTL.
4. Sau mỗi sprint, chạy typecheck và kiểm tra công cụ đại diện ở cả hai ngôn ngữ. Sprint 3 chạy toàn bộ ma trận và tổng hợp kết quả theo từng ca.

```sh
# Backend
npm run typecheck
node contracts/v1/sync-frontend.mjs ../file-tools-frontend --check

# Frontend
npm run typecheck
npm run build
TEST_BASE_URL=http://localhost:3000 node --test tests/tool-hub-workspace.mjs tests/workspace-regression.mjs
```

Cấp các biến đường dẫn fixture theo từng bộ test để chạy đầy đủ các ca cần tệp. Kết thúc Sprint 3 khi toàn bộ 29 công cụ, sidebar, luồng mã mời và các lỗi trong ma trận đã được xác nhận trên local.

### Kiểm thử hai luồng Sprint 1

Chạy từ repo frontend khi frontend và backend local đang hoạt động. Ca PDF tự sinh hai tệp một trang. Cấp một clip MP4 H.264 đủ dài để worker còn chạy lúc đổi ngôn ngữ.

```sh
TEST_I18N_VIDEO=/tmp/mediakit-i18n-pilot.mp4 node --test tests/locale-workspace.mjs
```

### Kết quả Sprint 2 trên local

- Kiểm tra đủ 29 đường dẫn ở cả hai ngôn ngữ, gồm đặt tệp mẫu vào Workspace ở desktop 1360 px và mobile 390 px. Đối chiếu thẻ công cụ, tiêu đề và tiêu đề tab tiếng Anh. Bộ kiểm thử rà nội dung hiển thị sau khi chọn tệp và kiểm tra trang vừa chiều ngang.
- Tìm bằng `ghép pdf`, `ghep pdf` và `merge pdf` ở cả hai ngôn ngữ và kích thước màn hình. Ba truy vấn đều tìm được Ghép PDF.
- Giao diện English nhận dạng và tải TXT chứa câu tiếng Việt có dấu. Luồng đặt mật khẩu rồi mở bằng mật khẩu sai hiển thị thông báo tiếng Anh ở mobile.
- API bổ sung mã lỗi đầu vào và giới hạn tệp ở các nhóm đã cập nhật. Kết quả job PDF/video cũng có mã lỗi cho các trường hợp đã biết. Hồi quy đầy đủ mã lỗi hệ thống, mã mời và hết hạn nằm trong Sprint 3.

Chạy từ repo frontend. Thư mục `TEST_LOCALE_FIXTURES` chứa `sample.docx`, `sample.xlsx`, `sample.pptx`, `sample.jpg` và `sample.png`. Bộ test tự tạo PDF và ảnh OCR tiếng Việt. Bật đủ capability trên backend local trước khi chạy ma trận.

```sh
TEST_LOCALE_FIXTURES=/tmp/mediakit-i18n-sprint2 TEST_VIDEO=/tmp/mediakit-i18n-pilot.mp4 \
  TEST_I18N_VIDEO=/tmp/mediakit-i18n-pilot.mp4 \
  node --test --test-concurrency=1 tests/localized-catalog.mjs tests/locale-workspace.mjs tests/tool-hub-workspace.mjs
```

### Kết quả Sprint 3 trên local

| Kiểm tra | Kết quả |
|---|---|
| Workspace và tìm kiếm | Mở đủ 29 công cụ bằng tiếng Việt và tiếng Anh trên Chrome ở 1360 px và 390 px. Tìm được Ghép PDF bằng từ khóa có dấu, bỏ dấu và tiếng Anh. |
| Trạng thái khi đổi ngôn ngữ | Ghép PDF giữ tệp và thứ tự. Nén Video giữ tệp, preset và token khi đang chờ hoặc đang xử lý. MP4 tải về đọc được. |
| Mã mời | Phiên mới mặc định tiếng Việt. Mã sai trả `403 INVITE_INVALID`, đổi bản dịch ngay trên form. Mã hợp lệ mở đúng Workspace. Kiểm tra redirect giữ query `mode=editable`. |
| Quota và lỗi tệp | Quota hoạt động dùng chung giữa các tab và quota theo giờ trả `429`, kèm thông số giới hạn. API từ chối header video vượt 250 MB bằng `413 VIDEO_TOO_LARGE`. Clip hỏng bị FFmpeg từ chối và giao diện hiển thị lỗi theo ngôn ngữ đang dùng. |
| Hủy, quyền tải và hết hạn | Hủy job đang chờ và chặn tải sau hủy bằng `409`. Chủ phiên tải MP4 khi còn hạn, phiên khác nhận `404`. Sau TTL, nút tải biến mất, API trả `410 EXPIRED` và worker dọn thư mục tệp. |
| Tương thích và fallback | API tiếp tục trả trường `error`. Playwright kiểm tra frontend với phản hồi chỉ có `error`, mã mới chưa nhận diện và lỗi kết nối. |
| Kiểm tra kỹ thuật | Typecheck hai repo, kiểm tra đồng bộ contract API v1 và build frontend. |

Chạy lại bộ hồi quy vòng đời từ repo frontend với một stack Compose **riêng** có tên `mediakit-i18n-qa`. Trong stack này, bật `BETA_INVITES_REQUIRED=1`, đặt `JOB_TTL_SECONDS=25`, `JOB_SWEEP_SECONDS=1` và chạy API, Redis, PostgreSQL cùng worker media. Trỏ frontend local thứ hai về API QA và bật mã mời ở frontend. Bộ test tạm dừng rồi tiếp tục hàng đợi media để kiểm tra quota và hủy job đang chờ.

Dùng clip MP4 H.264 khoảng ba giây và tạo mã mời QA có ít nhất hai lượt. Ghi kết quả JSON của lệnh tạo mã vào tệp chỉ tài khoản hiện tại đọc được, ngoài repo. Phiên Chrome kiểm thử là 158.0.8127.108.

```sh
TEST_I18N_QA_URL=http://localhost:3019 \
  TEST_I18N_QA_CONTAINER=mediakit-i18n-qa-media-worker-1 \
  TEST_I18N_QA_VIDEO=/path/to/sample.mp4 \
  TEST_I18N_QA_INVITE_FILE=/path/to/private-invite.json \
  node --test tests/localized-job-lifecycle.mjs

TEST_BASE_URL=http://localhost:3019 \
  node --test --test-name-pattern=legacy tests/locale-workspace.mjs
```

Đặt `CHROME_PATH` nếu chạy bằng Chrome hệ thống thay cho Chromium của Playwright. Dùng lệnh ở phần Sprint 2 để chạy lại bộ danh mục với backend local đã bật đủ công cụ.
