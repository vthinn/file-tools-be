# Kế hoạch nâng cấp PDF, OCR và Office của MediaKit

**Trạng thái · G8 đã sửa ca OCR nền và kiểm chứng local; cờ mặc định tắt, chưa phát hành** · 27/12/2026
**Mốc đối chiếu** · `file-tools-backend` (BE) `d67663c` và `file-tools-frontend` (FE) `08a8b70`, cùng nhánh `feat/video-subtitles`. Đây là mốc khảo sát, chưa chọn nhánh triển khai.
**Lần tiếp theo** · Đọc báo cáo G8 và playbook phát hành; bổ sung tài liệu thật được phép dùng, cấu hình tương đương VPS và kiểm chứng Microsoft Office trước quyết định mở production. Giữ trần hiện tại. Hai repo dùng nhánh `feat/pdf-analysis-g1`; giữ nguyên 11 quyết định đã chốt và cờ mặc định tắt.

## Kết quả cần đạt

Người dùng chọn tệp và tùy chọn đầu ra vốn có, bấm chuyển đổi một lần rồi tải kết quả. MediaKit nhận biết trang và vùng cần OCR, giữ được chữ tiếng Việt, thứ tự đọc và dữ liệu gốc. Những phần có thể tái dựng đáng tin cậy phải sửa được trong Office. Khi hai mục tiêu xung đột, giữ nội dung gốc được ưu tiên.

**Ví dụ nghiệm thu xuyên suốt** · Một PDF có trang văn bản hai cột, một trang scan, một trang có tiêu đề thật và ảnh bảng, một trang lỗi font và một trang minh họa. Phải đọc cột theo thứ tự, nhận dạng ảnh bảng đúng một lần, giữ tiêu đề, không tự sửa số tiền, không thêm chữ vào hình minh họa. Word giữ vùng khó dưới dạng ảnh, Excel giữ đúng hàng và mã, PowerPoint có đủ năm slide ở cả hai chế độ. Đối chiếu TXT và lớp chữ PDF với từng trang nguồn.

## 11 quyết định đã chốt

Chốt yêu cầu ngày 24/12/2026. Các lựa chọn trong bảng là căn cứ sản phẩm. Tên module, cờ, cách đo và xử lý ngoại lệ bên dưới là đề xuất kỹ thuật để duyệt.

| Câu | Chọn | Phạm vi và cam kết |
|---|---|---|
| 1 | B | Nâng chất lượng OCR và PDF → Word, Excel, PowerPoint. Phát hiện vấn đề chất lượng trong quá trình xử lý. PDF → Markdown và công cụ phân tích mới trên trình duyệt nằm ngoài đợt này. |
| 2 | A | Viết bộ phân tích chung bằng Python, tận dụng thư viện hiện có. Chỉ dùng Firecrawl `pdf-inspector` trong môi trường benchmark đối chứng. |
| 3 | C | Hai bước OCR, trước hết chọn trang, sau đó chọn vùng trên cùng trang, hợp nhất theo thứ tự đọc và loại trùng. |
| 4 | A | Tự động hoàn toàn sau khi bấm chuyển đổi. Giữ tùy chọn đầu ra, xem trước nguồn và trạng thái hiện có. Không thêm bước duyệt trang, màn hình phân tích hay báo cáo chất lượng bắt buộc. |
| 5 | C | DOCX ưu tiên đoạn, Heading 1–3, danh sách, bảng sửa được và thứ tự nhiều cột. Giữ ảnh, dấu, chữ ký và vùng phức tạp. |
| 6 | C | XLSX theo ba bước gồm bảng có viền, không viền và scan, tiếp theo là ô gộp, nhiều dòng và tiêu đề nhiều cấp, cuối cùng nối bảng, xử lý tiêu đề lặp và kiểu dữ liệu Việt Nam. |
| 7 | C + A | PPTX tái dựng thông minh từng vùng. Giữ chế độ mỗi slide một ảnh, tỷ lệ trang và tùy chọn khổ slide hiện có. |
| 8 | A | Tesseract là engine OCR duy nhất, hỗ trợ `vie` và `vie+eng`. Tối ưu ảnh, độ phân giải và chế độ nhận dạng. Tiếp tục dùng OCRmyPDF khi phù hợp. |
| 9 | C | Giới hạn thích ứng theo tải, xử lý theo nhóm trang, giữ trần an toàn. Các con số nâng cấp là mục tiêu thử tải. |
| 10 | B | Bảo toàn nội dung gốc khi thiếu tin cậy. Không thay chữ tốt, đoán số hoặc ép cấu trúc. Quyết định này ưu tiên hơn việc chuyển đổi tối đa ở câu 5–7. |
| 11 | C | Duy trì luồng cũ trong quá trình phát triển, đo trên cùng mẫu, bật từng khả năng có kiểm soát và có phương án quay lại. |

## Hiện trạng và giải pháp

| Khu vực | Bằng chứng ở mốc khảo sát | Thay đổi cần kiểm chứng |
|---|---|---|
| OCR | [recognize.py](../../src/features/ocr/recognize.py) đọc chữ bằng Poppler, dùng `--skip-text`. Có chữ số trang vẫn có thể bỏ qua phần scan chính. | Phân biệt chữ hữu ích, chữ ít, chữ lỗi và vùng ảnh chưa có chữ tương ứng. |
| Word | [convert.py](../../src/features/pdf-docx/convert.py) kiểm tra ký tự không rỗng, sắp theo trên rồi trái, một cấp tiêu đề. | Phân vùng trước khi ghép dòng, tách cột văn bản khỏi cột bảng. |
| Excel | [convert.py](../../src/features/pdf-xlsx/convert.py) dựa trên đường kẻ, ghi chuỗi. [scan.py](../../src/features/pdf-xlsx/scan.py) dùng OpenCV và Tesseract từng ô, có sheet Cần rà soát. | Phân tích hình học và căn chữ, giữ nguồn từng ô. Kiểm tra chi phí gọi Tesseract nhiều lần. |
| PowerPoint | [editable.py](../../src/features/pdf-pptx/editable.py) có thể từ chối cả tệp khi một trang thiếu chữ, xoay hoặc có bảng phức tạp. [render.py](../../src/features/pdf-pptx/render.py) xuất ảnh. | Giữ vùng phức tạp bằng ảnh trong chế độ sửa được. Kiểm thử riêng chế độ ảnh. |
| Vận hành | [Dockerfile](../../Dockerfile) dùng Python hệ thống cho OCR và môi trường riêng cho Office. [Compose](../../compose.yaml) đặt 2 CPU, 768 MiB cho từng worker liên quan. [Upload](../../src/features/job-runtime/upload.ts) gom các phần thành Buffer. | Đóng gói module cho từng môi trường. Đo đỉnh RAM cả API và worker, kể cả bước xuất tệp cuối. |

Giữ kiến trúc Next.js, BullMQ, Redis và các worker Docker hiện có. Tách thư viện chung trong BE tại `src/features/pdf_analysis/` để import được bằng Python. Mỗi worker chỉ nạp phần cần thiết. Cách này tận dụng dữ liệu trang đã mở và cho phép hiệu chỉnh theo tài liệu tiếng Việt. Chi phí là MediaKit phải duy trì quy tắc nhận diện và bộ mẫu hồi quy. Phương án tích hợp Firecrawl vào production đã được loại ở câu 2.

```mermaid
flowchart TD
    A[Chọn tệp và bấm chuyển đổi] --> B[API kiểm tra phiên, quota và dung lượng]
    B --> C[Job ghi phiên bản xử lý và chính sách giới hạn]
    C --> D{Chế độ xử lý}
    D -->|Cờ tắt hoặc job cũ| E[Luồng hiện tại]
    D -->|PPTX ảnh| F[Render slide ảnh]
    D -->|Luồng mới| G[Kiểm tra ngân sách và phân tích từng nhóm trang]
    G --> H[Giữ chữ gốc hoặc OCR trang hay vùng]
    H --> I[Hợp nhất, kiểm tra nguồn và xuất đúng định dạng]
    E --> J[Kiểm tra kết quả trước khi cho tải]
    F --> J
    I --> J
    G -->|Vượt trần| K[Dừng an toàn và dọn tệp tạm]
    J -->|Không hợp lệ| K
    J -->|Hợp lệ| L[Tải kết quả trong thời hạn]
```

### Dữ liệu dùng chung và quy tắc bảo toàn

- `models.py` và `analyzer.py` nhận trang đã mở qua bộ chuyển đổi của từng worker. Dùng số trang bắt đầu từ 1, tọa độ theo điểm PDF tính từ góc trái trên vùng hiển thị. Lưu phép đổi tọa độ hai chiều cho CropBox, xoay, DPI và chỉnh nghiêng. Kiểm thử đưa một vùng sang ảnh rồi chiếu ngược đúng vị trí.
- `classifier.py`, `text_quality.py`, `layout.py`, `reading_order.py`, `tables.py`, `ocr_router.py` và `config.py` tách nhận diện khỏi quyết định xuất. Mỗi vùng có loại, khung, thứ tự, nguồn chữ, lý do, tín hiệu chất lượng chữ, OCR và cấu trúc riêng. Ô có vị trí, độ gộp, chuỗi gốc và kiểu suy ra nếu đủ bằng chứng. Không cộng các tín hiệu thành một điểm duy nhất.
- Chỉ giữ dữ liệu chi tiết trong bộ nhớ theo nhóm hoặc thư mục lần chạy của job. Không ghi văn bản, ảnh, tên tệp hay token vào log hoặc Redis. Giao tiếp Python → Node bằng JSON tóm tắt có giới hạn. Kiểm tra giới hạn stdout hiện tại của OCR và Office trước khi thêm trường. Dùng lại đối tượng trang nếu cùng thư viện, giải phóng bitmap ngay sau xử lý.
- Đánh giá đủ mọi trang được chọn. Lấy mẫu chỉ phục vụ ước lượng tải. Lớp chữ ẩn có thể là OCR cũ còn tốt. Kiểm tra độ phủ và chất lượng trước khi nhận dạng lại. Không suy ra lỗi mất dấu chỉ vì câu không có dấu.

| Tình huống thiếu tin cậy | Cách bảo toàn đề xuất để nghiệm thu câu 10 |
|---|---|
| OCR PDF và TXT | Bảo toàn hình thức PDF và lớp chữ gốc còn dùng được. Chỉ thêm chữ đã xác minh, không chồng hai lớp cho cùng nội dung. TXT giữ chữ nguồn nếu có, báo phần không đọc được bằng trạng thái sẵn có hoặc lỗi rõ nếu không thể biểu đạt kết quả trung thực. Không tự bịa chữ thay vùng ảnh. |
| DOCX và PPTX | Dùng ảnh cắt từ nguồn cho vùng khó, mở rộng tới toàn trang nếu không tách vùng an toàn. Loại đối tượng trùng ở cùng vị trí. |
| XLSX | Giữ chuỗi khi kiểu chưa chắc. Nếu bản thân giá trị scan hoặc cấu trúc không đáng tin, giữ ảnh vùng nguồn để đối chiếu trong sheet rà soát, không điền số đoán vào ô dữ liệu. Nếu không trích được bảng nào dùng được, trả lỗi rõ. |
| Vượt ngân sách, lỗi đọc hoặc mất trang | Dừng có kiểm soát, không phát hành tệp thiếu trang dưới trạng thái thành công. Không lách giới hạn bằng cách chạy lại toàn bộ theo luồng cũ. |

## Công việc theo giai đoạn

G0 đã triển khai bộ đo và baseline tổng hợp. G1 đã có thư viện dùng chung, đóng gói và đo QA, đã sửa dấu ảnh và đạt hồi quy tổng hợp. G2 đã nối analyzer vào OCR theo marker của job. G3 đã bổ sung hợp nhất vùng và lớp chữ vô hình, kiểm chứng local đạt, cả hai cờ mới mặc định tắt. G4, G5a và G5b đã triển khai và kiểm chứng local sau cờ mặc định tắt. G5c đã kiểm chứng local. G6 đã kiểm chứng local. G7 đã kiểm chứng tài nguyên local. G8 đã xử lý ca thứ tự ngôn ngữ OCR và hoàn thành ma trận local; các điều kiện tài liệu thật/VPS/Microsoft Office và quyền phát hành vẫn tách riêng. Mỗi mốc chỉ mở khi bằng chứng của mốc phụ thuộc đạt yêu cầu. Thứ tự 0–8 là thứ tự đánh giá và bật tính năng. Các bộ xuất có thể phát triển độc lập khi hợp đồng vùng ở G3 đã ổn định.

| Mốc | Phụ thuộc | Đầu mối | Bàn giao và điều kiện chuyển tiếp |
|---|---|---|---|
| G0 | Duyệt kế hoạch | QA và BE | Bộ mẫu có đáp án, số đo gốc, đối chứng và ngưỡng được ghi trước khi tinh chỉnh. |
| G1 | G0 | BE phân tích | Thư viện Python và kết quả theo trang chạy thử riêng, kiểm tra được lý do chọn OCR. |
| G2 | G1 | BE OCR | OCR theo trang, bảo toàn lớp chữ tốt, phân biệt trang ảnh và trang scan. |
| G3 | G2 | BE OCR và bố cục | OCR theo vùng, gộp đúng thứ tự, không lặp hoặc mất chữ tại ranh giới. |
| G4 | G3 | BE Word | DOCX mở, sửa và lưu lại được. Kiểm tra định dạng, thứ tự đọc và ảnh dự phòng. |
| G5a → G5b → G5c | G3, mỗi bước sau phụ thuộc bước trước | BE Excel | Bảng → cấu trúc → nối trang và kiểu. Đánh giá, bật và tắt từng bước riêng. |
| G6 | G3, dùng kết quả G5b cho bảng phức tạp | BE PowerPoint | Hai chế độ chạy độc lập. Kiểm tra đối tượng, ảnh và bản render sau xuất. |
| G7 | G2–G6 có số đo | BE vận hành và FE | Công bố giới hạn theo cấu hình đã đo, kiểm thử tải đồng thời và trường hợp vượt trần. |
| G8 | G0–G7 | QA, FE, BE và người review độc lập | Hồi quy, diễn tập tắt cờ, báo cáo sẵn sàng theo tính năng. Phát hành thực tế cần chỉ định riêng. |

### G0 · Đo hiện trạng và thiết lập đối chứng

1. Mở rộng [bộ benchmark](../../tests/pdf_office_benchmark/benchmark.py) và [báo cáo cũ](../benchmarks/pdf-office.md). Bốn PDF tổng hợp, năm trang của lần đo cũ chỉ là mốc tham khảo. Mẫu bảng có viền đạt 12/12 ô và mẫu hai cột không viền đạt 0/12 ô với pdfplumber. Đo lại luồng worker thực tế ở phiên bản gốc.
2. Lập danh mục mẫu tổng hợp và tài liệu thật được phép dùng, tách bộ phát triển và bộ nghiệm thu theo họ tài liệu. Đáp án gồm vùng chữ và thứ tự, trang phải OCR, bảng và tọa độ ô, kiểu, vùng cần giữ ảnh. Có cặp đối chứng âm như văn bản hai cột trông giống bảng, logo, trang trắng và hai bảng khác nhau có cùng tiêu đề. Giữ tài liệu riêng tư ngoài Git.
3. Bổ sung mẫu tiếng Việt có dấu dạng Unicode tổ hợp và dựng sẵn, tiếng Anh xen kẽ, font lỗi, lớp OCR cũ, trang chỉ có số trang trên ảnh, scan mờ, bóng, nghiêng, xoay/cắt và bảng qua ranh giới nhóm trang. Kiểm tra mã số, số tiền, ngày, tỷ lệ, ký tự giống công thức và số dài.
4. Ghim [pdf-inspector tại fb599f2](https://github.com/firecrawl/pdf-inspector/tree/fb599f2ff4637d96c09aa5cbdeaff6893e40bcbc) trong môi trường benchmark riêng. Ghi lại phiên bản thực chạy, cách đánh số trang và chế độ trích xuất. Chỉ so những đầu ra tương đương như phân loại, trang đề nghị OCR, chữ, thứ tự đọc và phát hiện bảng. Tắt OCR của Firecrawl. Chấm DOCX/XLSX/PPTX của MediaKit theo đáp án và luồng cũ. Không dùng Markdown làm đáp án chuẩn, không đưa package, model hay binary đối chứng vào image phục vụ người dùng.
5. Chạy cùng tập tin, giới hạn CPU/RAM, phiên bản font và dữ liệu ngôn ngữ. Tách thời gian chờ, phân tích, OCR, xuất, tổng job và RAM/đĩa đỉnh. Đề xuất một lượt làm nóng, tối thiểu ba lượt đo ghép cặp cho mỗi mẫu để lấy trung vị. Đo p95 trên đợt tải đủ lớn, công bố cỡ mẫu. Tách số liệu benchmark 2 CPU/3 GB cũ khỏi cấu hình worker thực tế.
6. Lưu manifest, phiên bản, thống kê theo nhóm, chênh lệch và danh sách lỗi trong `docs/benchmarks/`. Chốt ngưỡng định lượng theo từng nhóm trên bộ phát triển trước khi mở tập nghiệm thu. Nếu thiếu tài liệu thật, ghi rõ giới hạn và chưa bật mặc định cho nhóm chưa kiểm chứng.

### G1 · Bộ phân tích chung

- Tạo module theo thiết kế trên, cập nhật Dockerfile để OCR, DOCX, XLSX, scan XLSX và PPTX chỉnh sửa import được đúng môi trường. Kiểm tra thư viện sẵn có trong từng image. Không buộc chế độ PPTX ảnh nạp OCR.
- Đo độ phủ ảnh, vị trí và mật độ chữ hữu ích, ký tự thay thế, dấu hiệu lỗi giải mã và chữ chỉ ở đầu/chân trang. Phân loại text, scan, hỗn hợp, ảnh minh họa, trống hoặc chưa chắc. Phân biệt loại trang với hành động OCR. Trang bìa ít chữ có thể hoàn toàn hợp lệ.
- Lần đầu chỉ chạy trên mẫu QA, đối chiếu với quyết định cũ. Báo số trang bỏ sót OCR và số trang OCR thừa. Tắt cờ phải đi đường cũ, không chạy thêm một lần phân tích.

### G2 · OCR theo trang

- Sửa [luồng OCR](../../src/features/ocr/recognize.py) và [worker](../../src/features/ocr/worker.ts). Giữ trang có chữ tốt. Với trang cần OCR, thử có giới hạn các bước xoay, chỉnh nghiêng, khử nhiễu, tăng tương phản, điều chỉnh DPI và chế độ phân đoạn Tesseract. Đo riêng ảnh JPG/PNG và PDF.
- Tách việc chọn trang khỏi `--skip-text` để xử lý được trang có vài ký tự nhưng phần chính là scan. Thử trên bản sao, không ghi đè nguồn. Đối chiếu chữ gốc và ứng viên OCR, số trang, thứ tự, dấu và số. Trang hỗn hợp chưa tách vùng an toàn giữ đường bảo toàn đến G3.
- Kiểm tra hủy, hết hạn, ảnh vượt giới hạn, PDF khóa và OCR hết giờ. Chỉ công bố các định dạng đầu ra hợp lệ. Kiểm tra TXT và PDF tìm kiếm bằng công cụ đọc độc lập.

### G3 · OCR theo vùng và hợp nhất

- Xác định vùng ảnh chứa chữ, loại vùng đã có lớp chữ tương ứng. Dùng Tesseract trên phần cắt, đưa hộp chữ về hệ tọa độ nguồn. Kiểm tra trùng theo cả vị trí và văn bản chuẩn hóa. Hai dòng giống nhau tại hai vị trí khác nhau phải được giữ.
- Thử chèn lớp chữ vô hình có Unicode vào đúng vùng PDF mà vẫn giữ nguyên ảnh và chữ gốc. Đây là thử nghiệm kỹ thuật quan trọng. So sánh render trước/sau và tìm kiếm, sao chép, vị trí chữ trên trang xoay. Nếu chưa đạt, giữ G2 cho PDF tìm kiếm và không bật xử lý vùng cho đầu ra đó.
- Kiểm tra tiêu đề thật trên nền scan, ảnh bảng nằm giữa hai đoạn, nhiều cột, lớp OCR cũ và con dấu chồng chữ. Kiểm tra cả thứ tự TXT và nội dung vùng chuyển cho Office.

### G4 · Word

- Trong [bộ xuất DOCX](../../src/features/pdf-docx/convert.py), tách tiêu đề phủ ngang trước khi chia cột, phân biệt bảng khỏi đoạn văn. Nhóm dòng thành đoạn theo khoảng cách, căn lề, kiểu chữ. Dùng vai trò cấu trúc nếu đáng tin, bổ sung phân cấp tiêu đề và danh sách Word thực sự.
- Loại chữ thuộc bảng hoặc ảnh dự phòng khỏi luồng đoạn văn. Giữ ảnh, biểu đồ, dấu và chữ ký đúng vùng. Kiểm tra không lặp ảnh scan toàn trang sau khi đã xuất nội dung.
- Nghiệm thu bằng đọc cấu trúc DOCX, mở lại, sửa và lưu, đối chiếu đoạn, cột, danh sách, ô và ảnh. Mẫu đơn giản phải còn sửa được, không dùng ảnh toàn trang để đạt điểm hình thức.

### G5 · Excel theo ba bước

| Bước | Thực hiện tại `src/features/pdf-xlsx/` và module chung | Kiểm chứng riêng |
|---|---|---|
| G5a | Giữ lưới rõ làm đường ưu tiên. Thử căn chữ theo hàng/cột khi không có viền. Dùng lưới OpenCV hoặc hộp chữ OCR cho scan. Xếp hạng theo độ đều, vùng chồng lấn và dữ liệu thực. | Giữ 12/12 ô ở bảng có viền chuẩn. Mục tiêu 12/12 cho mẫu không viền 4×3 đã biết. Không nhận nhầm đoạn hai cột. Kiểm tra mã và dấu ở mẫu scan. |
| G5b | Biểu diễn hàng, cột, ô gộp ngang/dọc, nhiều dòng và tiêu đề nhiều tầng. Kiểm tra ô chồng, ô thiếu và biên lưới trước khi ghi bằng openpyxl. | So vị trí, giá trị, vùng gộp, xuống dòng, hàng rỗng và số cột sau mở lại. Không tự điền ô trống. |
| G5c | Chỉ nối bảng liên tiếp khi biên cột, tiêu đề, ngữ cảnh và kiểu nhất quán. Chỉ loại tiêu đề lặp đã xác nhận. Ghi các trang nguồn vào sheet Nguồn. Nhận diện số, phần trăm và ngày theo ngữ cảnh cả cột. | Kiểm tra qua ranh giới nhóm trang, không nối hai bảng độc lập. Giữ nguyên tổng tiền, hàng cuối, mã và chuỗi giống công thức. Ô không chắc phải tuân theo câu 10. |

Ví dụ nghiệm thu kiểu dữ liệu gồm `00123456`, mã số thuế, điện thoại, số dài và `=1+1` phải là chuỗi an toàn. `1.250.000,50`, `12,5%` và `24/12/2026` được ghi theo kiểu tương ứng khi ngữ cảnh rõ và có thể hiển thị đúng. `01/02/03` thiếu ngữ cảnh giữ nguyên. Giữ được chuỗi nguồn để đối chiếu nếu đổi kiểu. Không suy diễn phần chữ số chưa nhận dạng.

Giữ cả đường dẫn Excel hiện có, xử lý tự động trong từng chế độ. Khi cần OCR trong job Excel thường, phải có worker đủ năng lực và cờ scan được phép. Đề xuất dùng cùng mã phân tích trong worker đã đóng gói đủ phụ thuộc, không chuyển tệp giữa các phiên hoặc tính quota hai lần.

### G6 · PowerPoint

- Giữ nguyên đường ảnh trong `render.py`. Với `editable.py`, dựng textbox theo khối, ảnh riêng, bảng PowerPoint và shape đơn giản. Ánh xạ kích thước, tỷ lệ, lề, màu và tọa độ. Không dựng chữ lần hai lên ảnh chứa cùng chữ.
- Đóng gói Tesseract và dữ liệu ngôn ngữ cho worker chỉnh sửa nếu bật OCR trang scan. Chọn ảnh vùng cho biểu đồ, chữ khó và bố cục phức tạp. Kiểm tra trang hỗn hợp trong cùng bộ slide.
- Mở lại bằng python-pptx, sửa chữ và ô, xuất ngược bằng Impress để so vị trí và hình thức ở 16:9, 4:3, 3:4. Ghi riêng kết quả xác minh bằng Microsoft PowerPoint khi có môi trường.

### G7 · Giới hạn thích ứng và tài nguyên

| Luồng | Giới hạn hiện tại | Mục tiêu thử tải cho PDF, chưa cam kết |
|---|---|---|
| OCR | 20 MB, 15 trang, 240 giây | 50 MB, 50 trang. Ảnh đơn vẫn kiểm tra 16 MP. |
| Word | 30 MB, 15 trang, 180 giây | 50 MB, 50 trang |
| Excel text | 30 MB, 30 trang, 90 giây | 50 MB, 100 trang. Đo riêng trần 60 bảng và 40.000 ô hiện có. |
| Excel scan | 30 MB, 6 trang, 120 ô, 160 giây | 50 MB, 30 trang, 1.000 ô |
| PPTX chỉnh sửa | 30 MB, 15 trang, 90 giây | 50 MB, 50 trang |
| PPTX ảnh | 30 MB, 30 trang, 90 giây | Giữ đường hiện hành làm đối chứng. Đánh giá riêng trước khi thay trần. |

1. API áp trần byte cho cả Content-Length và luồng thực nhận. Đo RAM khi nhiều phiên cùng tải lên vì `readUpload` hiện ghép Buffer. Chỉ tăng trần sau khi kiểm tra API, proxy, bộ nhớ và tệp tạm. Giữ quota mặc định 2 job đang hoạt động, 12 lượt/giờ mỗi phiên và TTL mặc định 3.600 giây.
2. Worker ước lượng chi phí theo số trang được chọn, tổng pixel cần render, số vùng/ô OCR, độ phức tạp và thời gian còn lại. G0 cung cấp dữ liệu để hiệu chỉnh. Thử tải gần trần, ngay trần, trên trần và tài liệu ít trang nhưng nhiều pixel. Không tự tăng timeout hoặc bỏ bảo vệ kích thước ảnh.
3. Xử lý theo nhóm, giải phóng ảnh trung gian và giữ trạng thái tối thiểu để nối bảng qua nhóm. Đo lại chi phí sau mỗi nhóm, kiểm tra hủy OCR, TTL, đĩa, RAM, số tiến trình và thời gian. Tính cả việc dựng DOCX/XLSX/PPTX trong bộ nhớ. Quá ngân sách thì dừng, dọn tệp, trả thông báo chia nhỏ tài liệu.
4. Kiểm tra đồng thời với job video và Office. Thử cả tải lên khi thiếu Content-Length, worker bị dừng và giới hạn thấp hơn ở môi trường đích. Chỉ công bố mức đã đo đạt trên cấu hình tương đương VPS. Nếu chưa đạt, giữ các trần an toàn hiện hành.

### G8 · Tích hợp, kiểm thử hồi quy và chuẩn bị phát hành

**Hợp đồng hai repo**

- BE cập nhật `src/features/{ocr,pdf-docx,pdf-xlsx,pdf-pptx}/` gồm worker, jobs, contract và các route `src/app/api/{ocr,pdf-to-docx,pdf-to-xlsx,pdf-to-pptx}/` tương ứng. Giữ API v1, đường tải, quyền phiên, trạng thái, lựa chọn ngôn ngữ, phạm vi trang và khổ slide. Giữ ý nghĩa các trường cũ. Chỉ thêm trường tùy chọn khi cần, mô tả trong [OpenAPI](../../contracts/v1/openapi.yaml). Không thêm API tải tài liệu lên trước khi bấm chuyển đổi.
- FE cập nhật `src/features/ocr/ocr-tool.tsx`, `pdf-office/workspace.tsx`, `pdf-docx/docx-tool.tsx`, `pdf-xlsx/xlsx-tool.tsx` và `pdf-pptx/pptx-tool.tsx` dưới `src/features/`. Đồng bộ giới hạn, hướng dẫn, thông tin kết quả sẵn có và lỗi Việt/Anh. Nếu mức cấu hình thay đổi, lấy giới hạn công bố từ [capabilities](../../src/app/api/capabilities/route.ts), dùng giá trị cũ khi API cũ. Không yêu cầu người dùng chọn trang OCR hoặc duyệt kết quả phân tích.
- Kiểm tra hợp đồng ngay từ mốc có thay đổi. [Script đồng bộ](../../contracts/v1/sync-frontend.mjs) ghi nhiều module khi chạy thiếu `--check`. So từng file PDF, chỉ đồng bộ file thuộc phạm vi. Không ghi đè khác biệt của video. Thử FE cũ với BE mới và chiều ngược lại.

**Ma trận nghiệm thu**

| Nhóm | Chỉ số và điều kiện mở |
|---|---|
| Chất lượng nhận diện | Đo tỷ lệ chọn đúng và bỏ sót trang/vùng cần OCR, tỷ lệ OCR thừa, lỗi ký tự (CER), lỗi dấu sau chuẩn hóa NFC, tỷ lệ mất/trùng đoạn. Tách kết quả theo loại tài liệu. Trang chuẩn đã có chữ tốt không bị ghi đè. |
| Đầu ra dùng được | Đo thứ tự đoạn, heading, số bảng/ô đúng cả giá trị lẫn vị trí và kiểu, tỷ lệ vùng còn sửa được, số slide, sai lệch hình ảnh và tỷ lệ dùng ảnh dự phòng. Mở, sửa, lưu lại bằng ứng dụng đích. Ghi rõ nếu mới kiểm tra được qua LibreOffice. |
| Bảo toàn dữ liệu | Không chấp nhận lỗi đã biết trên mẫu bắt buộc như mất trang, sai mã/số tiền, tự tạo công thức, mất dấu ở chữ nguồn tốt, tráo hàng hoặc chồng chữ. Báo cả số vùng phải giữ ảnh hoặc bỏ chuyển đổi, tránh đạt điểm bằng cách từ chối mọi mẫu khó. |
| Hiệu năng | So sánh theo cặp với luồng cũ. Đo thời gian chờ và chạy p50/p95, RAM, đĩa, tỷ lệ timeout và thành công. Ghi riêng mẫu vượt khả năng cũ. Không bật nếu vượt ngân sách G0 hoặc gây nghẽn hàng đợi khác. |
| Quyền và vòng đời | Phiên khác không xem hoặc tải được, đúng quota, hủy OCR có hiệu lực, không phát hành tệp dở, dọn đủ sau lỗi và hết hạn. Log chỉ có số liệu tổng hợp và mã lỗi. |
| Trải nghiệm | Kiểm tra desktop, mobile, tiếng Việt và Anh. Chọn tệp, xem trước tại máy, chuyển đổi, chờ, tải và làm lại. Kiểm tra lỗi, hết hạn, hai chế độ PPTX và các cờ tắt. |

Mỗi đợt cần cải thiện chỉ số mục tiêu trên tập độc lập, giữ các mẫu bắt buộc và đạt ngưỡng đã khóa ở G0. Nếu chỉ số xung đột, ưu tiên bảo toàn nội dung. Ghi số mẫu, sai lệch và trường hợp thất bại, không dùng một điểm trung bình để quyết định toàn bộ.

**Cách chạy sau khi triển khai**

Dùng stack QA tách biệt, cổng minh họa 3185, bật profile `scan-xlsx`, `editable-pptx` và các cờ tương ứng khi chạy ca mở. Chuẩn bị Python, trình duyệt và các phụ thuộc theo [README](../../README.md). Chạy từng bộ trên phiên QA phù hợp quota. Đặt `QA_DIR` tới thư mục đầu ra riêng ngoài Git và `QA_URL` tới địa chỉ stack. Lệnh BE dự kiến từ gốc backend.

```sh
npm run typecheck
npm run build
node contracts/v1/sync-frontend.mjs ../file-tools-frontend --check
QA_FONT=../file-tools-frontend/public/fonts/DejaVuSans.ttf
python3 tests/ocr_vi.py "$QA_URL" "$QA_DIR/ocr" "$QA_FONT"
python3 tests/pdf_scan_to_xlsx.py "$QA_URL" "$QA_DIR/ocr" "$QA_FONT"
python3 tests/pdf_to_docx.py "$QA_URL" "$QA_DIR/docx" "$QA_FONT"
python3 tests/pdf_to_xlsx.py "$QA_URL" "$QA_DIR/xlsx" "$QA_FONT"
python3 tests/pdf_to_pptx.py "$QA_URL" "$QA_DIR/pptx" "$QA_FONT"
python3 tests/pdf_to_editable_pptx.py "$QA_URL" "$QA_DIR/editable_pptx" "$QA_FONT"
```

Mở rộng các bài trên và thêm kiểm thử riêng cho module Python. [Test Excel](../../tests/pdf_to_xlsx.py) đang kỳ vọng từ chối bảng không viền, [test PPTX](../../tests/pdf_to_editable_pptx.py) đang kỳ vọng lỗi với scan. Giữ những kỳ vọng này ở cấu hình cũ. Cờ mới phải có ca chứng minh kết quả đúng trên mẫu đủ điều kiện và ca bảo toàn khi thiếu tin cậy. Chạy [hồi quy liên hàng đợi](../../tests/cross_queue_regression.py) và kiểm tra vòng đời theo [báo cáo local](../full-regression-local.md).

Lệnh FE dự kiến từ gốc frontend, dùng cùng giá trị `QA_DIR` tuyệt đối và `QA_URL`. Kiểm tra bộ mẫu nguồn đã được tạo, không tính test bị bỏ qua là đạt.

```sh
npm run typecheck
npm run build
TEST_BASE_URL="$QA_URL" TEST_OCR_FIXTURES="$QA_DIR/ocr" node --test tests/ocr-workspace.mjs
TEST_BASE_URL="$QA_URL" TEST_PDF_OFFICE_FIXTURES="$QA_DIR" node --test tests/pdf-office-workspace.mjs
TEST_BASE_URL="$QA_URL" node --test tests/locale-workspace.mjs
```

### Bật có kiểm soát và quay lại phiên bản cũ

1. Cấu hình mới mặc định tắt. Đề xuất cờ riêng cho phân tích, OCR trang, OCR vùng, Word, từng bước Excel, PPTX chỉnh sửa và giới hạn thích ứng. Giữ `SCAN_XLSX_ENABLED` và `EDITABLE_PPTX_ENABLED` làm điều kiện mở công cụ. Kiểm tra phụ thuộc cờ ngay lúc cấu hình, cả profile Docker và khả năng worker. Chế độ PPTX ảnh hoạt động độc lập.
2. Kiểm chứng cờ tắt → so sánh ngoại tuyến trên cùng bộ mẫu → QA bật từng phần → thử nội bộ trong phạm vi được phép → đề xuất mở rộng. Không chạy song song hai luồng nặng cho mọi tệp thật. Chỉ đổi phiên bản cho job mới. Lưu phiên bản xử lý tại lúc tạo job, job cũ thiếu trường đi luồng cũ.
3. Khi sai dữ liệu, vượt ngân sách hoặc tăng lỗi, tắt cờ nhỏ nhất liên quan cùng tính năng phụ thuộc và đưa trần nhận job mới về mức cũ. Giữ worker tương thích cho job đã nhận, dừng an toàn job bị ảnh hưởng nếu có nguy cơ sai đầu ra. Kiểm tra quyền tải, kết quả đã hoàn thành, dọn tệp và thử lại mẫu chuẩn. Chỉ hạ image sau khi xử lý xong job cần phiên bản mới.
4. Review độc lập phần tích hợp và bằng chứng, sửa lỗi rồi chạy lại nhóm liên quan. Ghi lý do, phiên bản, số liệu và kết quả diễn tập trước khi đề xuất phát hành. Kế hoạch này không cấp quyền commit, push, tạo PR hay deploy.

## Bằng chứng và bàn giao

| Ngày / mốc | Đã xác minh | Kết quả và giới hạn |
|---|---|---|
| 24/12/2026 · v1.0 | Đọc hai repo, kế hoạch PDF cũ, benchmark, mã chuyển đổi, Docker, API và test | BE ban đầu sạch. FE có thay đổi sẵn ở `next-env.d.ts`. Chỉ lập kế hoạch. |
| 24/12/2026 · Hợp đồng | Chạy kiểm tra đồng bộ chỉ đọc và so từng tệp | Bốn contract OCR, DOCX, XLSX, PPTX khớp. Kiểm tra toàn bộ dừng tại `src/features/media/contract.ts` đã khác giữa hai checkout. Ghi nhận riêng, chưa sửa. |
| 24/12/2026 · G0 | [Baseline tổng hợp và đối chứng Firecrawl](../benchmarks/pdf-quality-g0.md) | 20 PDF, 23 trang, 640 lần chạy gồm 480 lần đo. 17 test đạt. G0 còn giới hạn tài liệu thật, API/queue, render Office và cấu hình VPS. |
| 24/12/2026 · G1 | [Bộ phân tích và kết quả QA](../benchmarks/pdf-quality-g1.md) | 26 test G1 và 17 test G0 đạt. Dev TP4/FP0/FN0, holdout TP3/FP0/FN0. Năm môi trường analyzer khớp hash mã, sáu converter smoke đạt. Chưa bật vào job. |
| 24/12/2026 · G2 | [OCR theo trang](../benchmarks/pdf-quality-g2.md) | 13 test pipeline/retry, 3 test version/metadata đạt. API/Redis/worker và Chrome thật đạt, hủy và TTL/dọn tệp đạt. Cờ mặc định tắt. |
| 24/12/2026 · G3 | [OCR vùng và hợp nhất](../benchmarks/pdf-quality-g3.md) | 18 test G3, 13 G2, 26 G1, 17 G0, 5 Node và Chrome/API thật đạt. Lớp chữ vô hình, pixel guard và rollback, cờ mặc định tắt. |
| G4–G8 · ghi nhận tại mốc G3 | Khi đó chưa chạy; xem các bàn giao phía dưới để biết trạng thái hiện tại | Chưa tăng giới hạn hoặc phát hành production. |

Mỗi lần bàn giao bổ sung một hàng gồm mốc, phiên bản hai repo, cờ, tập mẫu, lệnh đã chạy, chênh lệch với bản cũ, giới hạn, người review và bước tiếp theo. Duyệt kế hoạch, duyệt triển khai, duyệt commit và quyền phát hành được ghi riêng.

## Bàn giao G4

G4 smart-v1 đã hoàn tất trên nhánh feat/pdf-analysis-g1, cờ DOCX_SMART_ENABLED mặc định 0. Bốn test Python thực tế, typecheck/build, Chrome Việt/Anh và LibreOffice edit-roundtrip đạt. Xem docs/benchmarks/pdf-quality-g4.md. Mixed ảnh bảng giữ ảnh vùng theo lựa chọn bảo toàn, chưa tích hợp chữ G3 vào bảng Word. Người dùng đã cho phép commit FE/BE sau kiểm chứng. G5 chưa triển khai.

## Bàn giao G5a

G5a đã thêm smart-v1 native sau cờ XLSX_SMART_ENABLED mặc định 0, giữ scan ở đường riêng. Sáu test Python kiểm chứng đủ 12/12 ô có viền, không viền và scan, giá trị, hàng/cột, công thức dạng chuỗi, provenance và vùng nghi ngờ; hai test Node version/metadata và typecheck BE đạt. Xem docs/benchmarks/pdf-quality-g5a.md. Chưa triển khai G5b/G5c hoặc tăng giới hạn.

## Bàn giao G5b · 26/12/2026

G5b `structured-v1` native và scan đã kiểm chứng local sau hai cờ `XLSX_SMART_ENABLED` + `XLSX_STRUCTURE_ENABLED` mặc định 0. Giữ marker cũ và đường scan cũ; kiểm tra phủ kín lưới, ô gộp ngang/dọc/2×2, nhiều dòng, tiêu đề nhiều tầng, hàng/cột trống và chuỗi nguyên bản. 14 test Python G5a/G5b, 3 test Node, typecheck, tám ca Chrome G5b, năm ca hồi quy G5a và tám tệp roundtrip độc lập LibreOffice Calc đạt. Scan chỉ hợp nhất khi đường ngăn được xác định vắng theo ngưỡng trong khung đóng; từ chối cấu trúc mơ hồ. Kiểm tra bốn tổ hợp cờ và marker job đạt. Xem [báo cáo G5b](../benchmarks/pdf-quality-g5b.md). Chưa triển khai G5c hoặc tăng giới hạn. Người dùng đã cho phép commit FE/BE sau kiểm chứng; chưa cho phép phát hành production.


## Bàn giao G5c · 26/12/2026

Đã triển khai `data-v1` sau ba cờ XLSX mặc định tắt, giữ các marker cũ và giới hạn. Native và scan nối bảng chỉ khi cùng ngữ cảnh, có dấu tiếp nối rõ, lưới/tiêu đề/kiểu nhất quán; nếu thiếu bằng chứng giữ sheet riêng. Tiêu đề lặp được loại có kiểm tra vùng gộp; số, phần trăm và ngày Việt Nam chỉ ép kiểu theo toàn cột đáng tin, có chuỗi trước chuyển kiểu trong sheet Dữ liệu gốc và toàn bộ trang trong Nguồn. G0 cột hỗn hợp giữ chuỗi. Xem [báo cáo G5c](../benchmarks/pdf-quality-g5c.md). Đã đạt 30 test Python, 4 test Node, 11 ca Chrome G5c và 13 ca hồi quy G5a/G5b, 16 kiểm tra marker qua tám tổ hợp cờ, cùng 11 tệp mở–sửa–lưu qua LibreOffice Calc. Mã API/worker cuối khớp checkout và review độc lập không còn blocker. Người dùng đã cho phép commit FE/BE sau kiểm chứng; chưa phát hành production.


## Bàn giao G6 · 26/12/2026

Đã triển khai `smart-v1` sau cờ `PPTX_SMART_ENABLED` mặc định tắt, chỉ dành job chỉnh sửa mới khi công cụ chỉnh sửa đã bật. Giữ đường ảnh và job cũ; tái dựng textbox/bảng gộp/shape đơn giản khi đáng tin, bảo toàn vùng/trang phức tạp bằng ảnh nguồn, không OCR scan trong mốc này. Giữ đủ slide, ba tỷ lệ và giới hạn. 17 test Python và 2 Node, typecheck đạt; root Impress 52 anchor trên tệp tải cuối đạt sai lệch ngang ≤0,113 pt/dọc ≤0,689 pt. Xem [báo cáo G6](../benchmarks/pdf-quality-g6.md). Đã đạt 21 ca Chrome qua API/Redis/hai worker cuối, 21 tệp mở–sửa–lưu bằng LibreOffice và 53 trang render; bốn tổ hợp cờ cùng marker/rollback đã kiểm tra. Review độc lập không còn blocker. Người dùng đã cho phép commit FE/BE sau kiểm chứng. Chưa phát hành production hoặc triển khai G7/G8.


## Bàn giao G7 · 27/12/2026

Đã thêm snapshot `resource-v1` độc lập phiên bản chuyển đổi, streaming upload opt-in, preflight metadata và guard RAM/disk/deadline, checkpoint trang/ô/pixel và save cuối. Cờ `PDF_RESOURCE_LIMITS_ENABLED` mặc định tắt; chỉ cho phép hạ cấu hình, không tăng trần hiện tại hoặc thay concurrency/quota. Job cũ giữ hành vi và G5c giữ nối bảng qua checkpoint. 7 test Python G7 và 16 Node đạt; lượt hồi quy Python cuối đạt 114/115, một ca OCR không ổn định cũng tái hiện trên toàn bộ HEAD cũ. Không đổi ngưỡng; ghi là điểm G8/trước phát hành phải đóng. Typecheck/compile/diff-check đạt. Xem [báo cáo G7](../benchmarks/pdf-quality-g7.md). Đã đạt 16 job đồng thời/8 queue không OOM, 26 luồng Chrome, biên byte/abort, 5 guard Linux và 15 tình huống API fault/stop/TTL; review tài nguyên không có blocker riêng G7. Người dùng đã cho phép commit FE/BE sau kiểm chứng; chưa công bố mục tiêu 50 MB/50–100 trang/1.000 ô là mức sản phẩm đã đạt hoặc nghiệm thu VPS.


## Bàn giao G8 · 27/12/2026

Đã xác định và sửa ca OCR nền G7: OCRmyPDF lưu ngôn ngữ trong set làm thứ tự `vie+eng`/`eng+vie` thay đổi theo hash seed. Launcher chỉ áp thứ tự yêu cầu tại Tesseract, không sửa chữ/đáp án/ngưỡng hoặc thay engine. Ba test mới gồm 12 lượt OCR ở seed cố định/random trên legacy/page/region đạt; vòng cuối 135/135 Python và 16 Node đạt. Giữ lịch sử G7 114/115 và đối chứng thất bại; bằng chứng G8 mới đóng đúng ca lỗi đã tái hiện, không xóa lịch sử.

Word, Excel, hai chế độ PowerPoint, OCR, các marker job và `resource-v1` được kiểm chứng cùng API/Redis/worker cuối; 34 tệp Office mở–sửa–lưu qua LibreOffice giữ dữ liệu, 21 PPTX render đủ 53 trang/52 anchor. Tải đồng thời 16 job và 5 guard/15 fault API đạt; cờ và trần giữ nguyên. Ma trận cuối, tương thích và giới hạn xem [báo cáo G8](../benchmarks/pdf-quality-g8.md), [bằng chứng tổng hợp](../benchmarks/pdf-quality-g8-evidence.json) và [playbook phát hành](pdf-office-rollout.md).

G8 là nghiệm thu local của phạm vi đã triển khai, chưa thay thế tập tài liệu thật mới/VPS/Microsoft Office hoặc cấp quyền phát hành. Người dùng đã cho phép commit FE/BE sau kiểm chứng; không push/deploy trong mốc này.
