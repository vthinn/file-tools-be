# G2 · OCR theo trang

**Trạng thái · Đã tích hợp, kiểm chứng local và giữ cờ mặc định tắt** · 24/12/2026.

Giữ 11 quyết định của kế hoạch. Không bổ sung engine OCR, xử lý vùng G3, tăng giới hạn hay thêm bước duyệt cho người dùng. Cả hai repo tiếp tục ở nhánh `feat/pdf-analysis-g1`.

## Luồng xử lý

API ghi `processingVersion=page-v1` vào job mới khi `OCR_PAGE_ROUTING_ENABLED=1`. Worker dùng phiên bản đã lưu trong job để chọn interpreter. Job thiếu marker vẫn đi đường cũ bằng system Python, kể cả khi cờ vừa được bật. Tắt cờ chỉ ảnh hưởng job mới, worker mới vẫn xử lý được job đã nhận. Các env mẫu đặt cờ bằng 0.

`page_pipeline.py` dùng analyzer G1, giữ nguyên trang có chữ tốt. Trang scan hoặc lớp chữ lỗi được tách thành bản sao một trang, dùng OCRmyPDF và Tesseract để xoay, deskew và oversample. Thử tối đa hai chế độ phân đoạn 1/6, chỉ nhận ứng viên có chữ hữu ích và đúng một trang. Ghi lại vào bản sao PDF, kiểm tra số trang và xuất TXT theo thứ tự. Trang gốc không bị ghi tại chỗ. Nguồn, lớp chữ và pixel của trang tốt được kiểm chứng giữ nguyên.

Trang hỗn hợp có chữ gốc tốt được giữ và trả `deferredPages`, chờ G3 tách vùng an toàn. Nhãn trang chỉ có tối đa bốn chữ số không chặn đường OCR toàn trang scan. Trường hợp không đọc rõ được giữ hình gốc và trả `reviewPages` hoặc lỗi rõ nếu toàn bộ tài liệu không có chữ dùng được. Không đưa lớp chữ hỏng vào TXT khi không sửa được.

Ảnh PNG/JPG giữ kiểm tra 16 MP, một khung và EXIF như trước. Thử bản ảnh gốc với PSM1, khi cần thử autocontrast/median với PSM6. Đọc confidence Tesseract để chọn ứng viên, báo rà soát dưới 70. Lần thử lại lỗi không làm mất ứng viên hợp lệ đã có. Confidence không chứng minh mọi chữ hoặc chữ số đều đúng, cần tiếp tục kiểm tra tài liệu thật.

Metadata chỉ gồm các mảng số trang, giới hạn 15 phần tử, giá trị 1–15 và không trùng. Worker whitelist các trường kết quả, giữ stdout dưới 8 KB. FE chỉ thêm thông tin kết quả Việt/Anh cho trang đã OCR, trang giữ nguyên và trang cần đối chiếu. Hợp đồng OCR được đồng bộ riêng, không ghi đè contract video đang khác giữa hai checkout.

## Timeout và vòng đời

Giữ watchdog ngoài tiến trình 240 giây hoặc thời gian còn lại của TTL, hủy theo nhóm tiến trình và dọn thư mục lần thử khi lỗi. Không tạo session/process group riêng cho OCRmyPDF hoặc Tesseract. Loại timeout chỉ giết một PID bên trong để tránh con bị bỏ lại sau lần thử lại. OCRmyPDF vẫn có timeout Tesseract 45 giây. CLI QA cần timeout ngoài khi chạy độc lập.

Interpreter G2 tại `/opt/pdf-analysis` dùng system-site-packages để truy cập pikepdf hệ thống, với các thư viện analyzer được ghim trong môi trường riêng. Interpreter và mã cũ không thay đổi khi cờ tắt. Không cài Firecrawl production.

## Bằng chứng kiểm chứng

| Kiểm tra | Kết quả |
|---|---|
| 12 integration test Python, subprocess thật, Docker 2 CPU/768 MiB, mạng tắt | Đạt. Gồm scan tiếng Việt, sửa ToUnicode, bảo toàn chữ/pixel, thứ tự trang, trang trống, hoãn vùng hỗn hợp, PNG/JPG, giới hạn, khóa PDF và đầu vào hỏng. SHA nguồn không đổi. |
| Test hồi quy lỗi lần thử lại ảnh | Đạt. Giữ kết quả hợp lệ trước đó và thông tin cần rà soát. |
| 3 test version và metadata Node | Đạt. Job cũ, job mới, version không hỗ trợ và mảng số trang sai. |
| Typecheck hai repo | Đạt. |
| Build API backend và frontend | Đạt. |
| API → Redis → worker thật | Đạt. Metadata, TXT/PDF, quyền giữa phiên, hủy job đang chạy và hết hạn. |
| Vòng đời local | TTL thử 20 giây, sweep 1 giây. Tệp hết hạn đã dọn, không còn tiến trình OCR con sau bài kiểm tra. |
| Chrome với FE và API thật | Đạt. Hiển thị trang đã OCR và trang hỗn hợp giữ gốc, tải PDF thật có chữ ký định dạng PDF. Không mock backend. |

Review độc lập đã chỉ ra và sửa hai lỗi trước commit, gồm timeout bỏ lại tiến trình con và lần thử ảnh thất bại làm mất kết quả trước. Bài test hồi quy cho lần thử lại có trong `tests/ocr_page_retry_test.py`.

Các bài test tại `tests/ocr_page_pipeline_test.py`, `tests/ocr_page_jobs.py`, `tests/ocr-processing.test.ts` ở BE và `tests/ocr-page-routing-workspace.mjs` ở FE. Artifact HTTP và job metadata tổng hợp ở `/tmp/mediakit-g2-http-final`, dữ liệu tạm QA ở `/tmp/mediakit-g2-jobs`. Không lưu token phiên vào báo cáo.

## Giới hạn và bàn giao

Chỉ có mẫu tổng hợp và local, chưa đo p95 production hoặc VPS. Chưa có bộ nghiệm thu độc lập mới sau G1. OCR trả chữ có thể sửa được nhưng không đảm bảo số tiền hay mã trên mọi scan, đặc biệt scan mờ và bóng. Bộ xuất giữ tài liệu nguồn khi không đọc được, không đoán phần thiếu. G3 sẽ bổ sung OCR vùng và hợp nhất, hiện các trang đó được thông báo giữ bản gốc.

G2 vẫn mặc định tắt. Sau khi bật cờ, API và worker phải cùng phiên bản mới. Khi cần quay lại, tắt nhận job page-v1 mới và để worker mới xử lý xong hoặc dừng an toàn job đã nhận trước khi hạ image. Chưa push hay deploy. Người dùng đã cho phép commit sau kiểm chứng.
