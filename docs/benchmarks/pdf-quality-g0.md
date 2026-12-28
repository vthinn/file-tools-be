# G0 · Baseline chất lượng PDF và Office

**Ngày đo · 24/12/2026** · Mã production BE `d67663c`. Nhánh làm việc `feat/pdf-quality-g0`. FE `08a8b70` không đổi. Chỉ bổ sung công cụ benchmark và tài liệu.

Đã xây dựng và chạy baseline tổng hợp. G0 còn giới hạn về tài liệu thật, tải API/queue và cấu hình VPS. Chưa có kết luận đủ điều kiện phát hành hoặc tăng giới hạn production.

## Bộ đo và bằng chứng

- 20 PDF, 23 trang, 12 họ dev và 8 họ holdout. Nguồn đều tự sinh, không chứa dữ liệu người dùng. Đáp án ghi nội dung đọc, tọa độ, trang/vùng OCR, bảng, ô gộp, kiểu dự kiến và trường hợp không được nối bảng.
- 8 luồng gồm adapter pdfplumber, Firecrawl không OCR, OCR hiện tại, DOCX, XLSX, XLSX scan, PPTX ảnh và PPTX chỉnh sửa. Mỗi cặp mẫu/luồng có một lượt làm nóng và ba lượt đo, xoay thứ tự luồng. Tổng 640 lần chạy, 480 lần ghi nhận, 160 cặp mẫu/luồng. `produced` là đọc lại được định dạng, không phải kết luận chất lượng.
- Chạy Linux ARM64 trong Docker, giới hạn 2 CPU, 768 MiB, mạng tắt. Gọi trực tiếp script Python production từ checkout chỉ đọc. Đo wall time tới khi script kết thúc, giữ cả import và ghi tệp, loại thời gian đọc lại/chấm điểm. Không có độ trễ API, Redis hoặc BullMQ.
- Firecrawl dùng wheel PyPI 1.27.2. Commit tham khảo là `fb599f2ff4637d96c09aa5cbdeaff6893e40bcbc`, cùng phiên bản khai báo. Hash binary đã lưu, chưa xác minh wheel được build từ đúng commit đó. Không gọi model hoặc engine OCR của Firecrawl.
- RSS tối đa một tiến trình của mỗi lần chạy được ghi trong kết quả. Giá trị `memory.peak` quan sát cho cả container vào khoảng 362,8 MiB, gồm cả tạo mẫu, xử lý và chấm điểm. Đây không phải đỉnh RAM của một worker hay số đo VPS.

[Số liệu và môi trường](pdf-quality-g0-results.json) · [Manifest và đáp án](pdf-quality-g0-manifest.json) · [Cách chạy lại](../../tests/pdf_quality_benchmark/README.md) · [Tiêu chí cho các mốc tiếp theo](pdf-quality-g0-gates.md).

Artifact đầy đủ nằm ngoài Git ở `/tmp/mediakit-g0-final`, gồm PDF, Office, stdout/stderr, dữ liệu đọc lại, manifest, hash mã nguồn, dữ liệu ngôn ngữ, font, cgroup và binary đối chứng. `pip-freeze.txt` lưu dependency thực tế. Các thư mục `/tmp/mediakit-g0-native` và `/tmp/mediakit-g0-conversions` là các lượt thăm dò trước khi mở rộng đủ bộ mẫu, không trộn vào số liệu chính thức.

Rà soát cuối phát hiện `mixed_pages` dùng lại toàn bộ chữ một trang dev. Đã thay trang này bằng phụ lục có nội dung và vị trí riêng, đo lại đủ 32 lượt cho tám luồng. Bộ số liệu giữ 640 lượt hợp lệ, tổng thực thi gồm lượt bị thay là 672. Bản cũ được giữ trong `superseded/`, provenance ghi trong `replacement-provenance.json`. Có test ngăn nội dung đầy đủ của trang dev xuất hiện trong holdout. Các mẫu vẫn có chung font và một số mô-típ bảng, vì vậy chưa tương đương bộ nghiệm thu thực tế độc lập.

## Những hạn chế đã tái hiện

| Mẫu | Kết quả quan sát | Ý nghĩa cho kế hoạch |
|---|---|---|
| `ruled` | DOCX, XLSX và XLSX scan giữ đúng 12/12 ô. | Giữ làm mẫu bảo vệ hành vi hiện tại khi mở rộng nhận diện. |
| `borderless` | XLSX thường từ chối, không tạo ô. Firecrawl phát hiện bảng ở trang này. | G5a cần khai thác căn chữ, có ca âm chống nhận nhầm. |
| `columns_prose` | DOCX và adapter hiện tại có CER 41,79% do xen dòng hai cột. Firecrawl đọc đúng chuỗi, CER 0%, nhưng gắn cờ có bảng trên trang chỉ có đoạn văn. | Học cách xác định thứ tự đọc, không sao chép nguyên bộ phân loại bảng. |
| `mixed_region` | OCR và DOCX chỉ trích tiêu đề, chân trang, thiếu chữ trong bảng ảnh. CER 77,27%. XLSX thường từ chối, XLSX scan giữ đúng 12/12 ô. Firecrawl đề nghị OCR nhưng không tự đọc scan khi OCR tắt. | G1–G3 phải phát hiện thiếu nội dung dù có chữ gốc. Tận dụng kết quả scan thay vì viết lại engine. |
| `damaged_tounicode` | OCR và Word vẫn xuất tệp nhưng CER khoảng 97,94%. Chúng giữ lớp chữ hỏng. Firecrawl có đề nghị OCR. | Bổ sung đánh giá chất lượng lớp chữ trước khi quyết định bỏ OCR. |
| `shadow_scan` | OCR và DOCX từ chối vì không đọc được chữ, chế độ scan Excel cũng không tạo bảng. | Giữ lỗi rõ và thử tiền xử lý bóng ở G2, không ép đầu ra sai. |
| `existing_ocr`, `blank`, `illustration` | Firecrawl đề nghị OCR cả lớp OCR tốt và những trang không cần thêm chữ. Adapter có-chữ/không-chữ cũng đề nghị OCR trang trắng hoặc hình minh họa. | Phân biệt hành động OCR với chỉ loại trang. Lớp chữ vô hình cần được đánh giá trước khi nhận dạng lại. |
| `mixed_pages`, `rotated_text`, `cropbox` | PPTX chỉnh sửa từ chối những mẫu chưa hỗ trợ. Chế độ ảnh giữ đủ số slide trên toàn bộ bộ mẫu. | Giữ đường ảnh và bổ sung fallback theo vùng/trang cho chế độ chỉnh sửa. |

Chế độ ảnh PPTX có MAE từng trang tối đa khoảng 0,1665% và Ink IoU thấp nhất khoảng 0,7869 trên bộ mẫu này. So sánh được dựng từ ảnh nhúng và vị trí shape với render PDF độc lập. Chưa kiểm tra render trong Microsoft PowerPoint. CER, số ô hay MAE đều cần đọc cùng ca cụ thể. Ô gộp có thể đúng chuỗi phẳng nhưng sai cấu trúc, vì thế G5b phải chấm vùng gộp riêng.

Firecrawl chạy `process_pdf` và `extract_text`, trong khi adapter pdfplumber mở PDF một lần. Không dùng thời gian hai adapter để tuyên bố parser nào nhanh hơn. Native OCR bị tắt ở cả hai, nên chữ thiếu trên scan trong nhóm này không có nghĩa OCR tiếng Việt kém. Không so CER của adapter không OCR với OCR đầy đủ để xếp hạng chất lượng engine.

## Kiểm chứng và review

- 17 bài kiểm tra tự động đã đạt, gồm kiểm tra bộ mẫu tái lập, checksum, CropBox, lớp OCR, font hỏng có hình thức giữ nguyên, các chỉ số NFC/mã số/thứ tự và mẫu số của lần thất bại.
- Review độc lập đã phát hiện và sửa lỗi tổng hợp loại các lần thất bại khỏi mẫu số, mất kết quả đếm trang và bỏ sót mẫu số định tuyến trên adapter lỗi. Bộ tổng hợp từ chối ghép hai thí nghiệm trùng cặp mẫu, engine và lượt.
- Chạy kiểm tra cú pháp Python và kiểm tra diff. Không thay đổi mã worker, API, dependency production hoặc UI. FE vẫn có thay đổi sẵn ở `next-env.d.ts`.

## Trạng thái kết thúc G0

Đã có baseline tái lập và tiêu chí kỹ thuật để bắt đầu xây dựng G1 theo phê duyệt tương ứng. Trước khi đóng đầy đủ điều kiện nghiệm thu G0 và mở mặc định tính năng, cần bổ sung tài liệu thật được phép dùng, đánh giá đầu ra bằng Office, đo pipeline API/queue và tải đồng thời trên cấu hình triển khai. Những phần này chưa được đo trong đợt này. Chưa hiệu chỉnh ngưỡng heuristic production và chưa triển khai G1.

Tiêu chí chữ scan rõ CER ≤2% và nhóm suy giảm ≤5% trong tài liệu gates là mục tiêu đề xuất để cố định trước phát triển, cần xác nhận trên từng nhóm. Các mục tiêu dung lượng và số trang ở kế hoạch vẫn chưa được mở. Toàn bộ bản thay đổi đang ở working tree, chưa commit, push hoặc deploy.
