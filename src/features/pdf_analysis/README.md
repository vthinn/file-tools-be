# Bộ phân tích PDF dùng chung · G1

G1 cung cấp quan sát và khuyến nghị OCR. G2 gọi bộ phân tích trong job OCR có marker `page-v1`, được gắn khi `OCR_PAGE_ROUTING_ENABLED=1`. Job cũ giữ đường OCR cũ, cờ mới mặc định tắt. Quota, thời hạn và giới hạn production giữ nguyên. Firecrawl chỉ dùng ở benchmark G0.

## Gọi và đóng gói

```python
from pdf_analysis import analyze_pdf, analyze_page

result = analyze_pdf(path, enabled=True)  # G1 QA opt-in
for page in result.pages:
    print(page.summary())  # chỉ thông số, loại và lý do, không có chữ nguồn

# Tái sử dụng trang pdfplumber đã mở.
observation = analyze_page(open_page, renderer=render_visible_page)
```

`analyze_pdf` mặc định tắt, chỉ mở khi truyền `enabled=True` hoặc đặt `PDF_ANALYSIS_ENABLED=1`. Truyền `enabled=False` luôn tắt. Khi tắt trả `None` trước khi mở tệp hay import parser. `analyze_page` là hàm cấp thấp thực thi trực tiếp trên trang có sẵn. Hàm renderer trả một ảnh PIL thuộc quyền sở hữu analyzer, chứa toàn trang hiển thị theo góc xoay hiện hành. Analyzer đóng ảnh sau khi dùng. Không có renderer thì vùng ảnh chưa được quan sát giữ trạng thái chưa chắc, không suy ra đó là ảnh không chứa chữ.

Module được copy và có `PYTHONPATH=/app/src/features` trong OCR, DOCX, XLSX, scan XLSX và PPTX chỉnh sửa. OCR QA dùng `/opt/pdf-analysis/bin/python`, các worker Office dùng môi trường `/opt/docx`, `/opt/xlsx`, `/opt/pptx` hiện có. System Python của OCR vẫn nguyên. PPTX ảnh không cài bộ phân tích. Phụ thuộc chung chỉ gồm pdfplumber, PDFium và Pillow đã ghim phiên bản.

G3 dùng marker `region-v1` khi cả cờ theo trang và `OCR_REGION_ROUTING_ENABLED` cùng bật, mặc định tắt. Hợp nhất nằm ở `src/features/ocr/region_pipeline.py`, giữ pixel và lớp chữ gốc, ghi sidecar riêng có TTL cho các bộ xuất sau. Xem `docs/benchmarks/pdf-quality-g3.md` cho các test, giới hạn và cách giữ G2 khi một vùng không được xác minh an toàn.

CLI QA mặc định tắt giống API Python. Không đưa kết quả phân tích vào log production.

```sh
PYTHONPATH=src/features /opt/pdf-analysis/bin/python -m pdf_analysis input.pdf --enabled
```

## Kết quả và tọa độ

- `DocumentAnalysis` có số trang toàn tài liệu và danh sách các trang đã chọn. Số trang bắt đầu từ 1, không tự sắp lại lựa chọn. Lựa chọn trùng hoặc không hợp lệ bị từ chối, không trả kết quả một phần.
- `PageAnalysis` tách chất lượng chữ, độ phủ ảnh, độ phủ hộp chữ và vùng ảnh. Phân loại có `text`, `scan`, `mixed`, `image`, `blank`, `uncertain`. Trang `text` có thể vẫn cần OCR vì encoding lỗi. Loại trang và quyết định xử lý là hai trường riêng.
- `Region.bbox` dùng điểm của PDF trong hệ tọa độ pdfplumber đã áp dụng rotation, tính từ góc trái trên vùng hiển thị. `visible_box` giữ khung trước khi trừ gốc. `source_to_visible` chuyển tọa độ trang pdfplumber sang khung này, không phải ma trận từ toán tử nội dung PDF gốc. `inverse()` đưa tọa độ ngược lại. Vùng bị cắt loại khỏi phân tích.
- Khi render, `visible_to_crop_pixels` trong evidence ánh xạ điểm trang hiển thị sang pixel của phần ảnh cắt, kể cả làm tròn mép. Các `text_runs` là khung chuẩn hóa 0–1 tương đối vùng ảnh, được đổi ngược về hướng gốc sau khi probe 90°. Probe chỉ xoay bản sao để đo, không chỉnh trang nguồn. `Affine` cũng hỗ trợ ánh xạ hai chiều cho xoay và deskew ở giai đoạn tiếp theo.
- Lý do hiện có gồm `suspected_garbled_text`, `image_only_text`, `uncovered_text_image`. Cảnh báo như `image_probe_unavailable` hay `ambiguous_image` giữ phần chưa quan sát rõ. Các tín hiệu độc lập, không cộng thành một điểm confidence.

Đánh giá chữ dùng ký tự Unicode, không dùng từ điển tiếng Anh hay suy ra mất dấu từ câu không dấu. Ký tự thay thế, văn bản gần như toàn dấu và chuỗi placeholder CID lặp lại có thể bị đánh dấu. Lớp chữ vô hình không tự động coi là hỏng. Trước khi giữ lớp đó, đối chiếu vị trí với dấu hiệu chữ trong ảnh theo cả hai chiều và trục đọc của probe.

## Giới hạn và bộ nhớ

Mặc định tối đa 100 trang QA, 40 ảnh và 100.000 ký tự mỗi trang, cạnh trang 2.400 đơn vị, render tối đa 1 triệu pixel, probe 600 pixel cạnh dài, thời gian hợp tác 30 giây. Đây là giới hạn thư viện QA, không thay các trần upload của từng công cụ. Chỉ render khi có ảnh cần quan sát. Dùng lại tài liệu PDFium đã mở, giải phóng bitmap và trang khi xong.

Deadline kiểm tra giữa trang, ảnh và các vùng đối chiếu. Nó không thể ngắt parser native đang kẹt giữa lời gọi. Khi tích hợp job ở G2 vẫn phải giữ timeout ngoài tiến trình, giới hạn Docker, hủy và dọn tệp. G1 không tự chạy OCR, không sửa PDF, không chứa mô hình hoặc gọi mạng.

Ảnh có chữ được nhận bằng local contrast, connected strokes, dòng và hướng. Đây là heuristic hình học. Ảnh chụp, biểu đồ, chữ rất ít, chữ viết tay và lớp chữ sai nhưng vẫn toàn chữ cái có thể chưa xác định đúng. Một vùng chỉ thiếu một đoạn ngắn có thể không đủ bằng chứng để yêu cầu OCR lại. G1 chưa tái dựng thứ tự đọc, bảng hoặc ô gộp. Các phần đó sẽ triển khai ở G3–G6 trên dữ liệu chung.

Summary không chứa text, tên tệp, ảnh hay token. Kích thước được giới hạn theo số trang QA nhưng có thể lớn hơn stdout 8 KB/16 KB hiện tại của worker. Khi tích hợp phải dùng envelope nhỏ hoặc sidecar cục bộ cùng TTL, chưa nối trực tiếp summary này vào stdout của job.

## Kiểm chứng

```sh
docker run --rm --network none --cpus 2 --memory 768m \
  -v "$PWD:/app:ro" --entrypoint python3 mediakit-g0-bench \
  -m unittest discover -s tests -p 'pdf_analysis*test.py'
```

`tests/pdf_quality_benchmark/g1.py` đo riêng nhóm dev và holdout với một lượt làm nóng và ba lượt ghi nhận, kiểm tra checksum. Chạy dev, chốt mã và config rồi mới mở holdout. Bộ G0 vẫn là tổng hợp, chưa đại diện tài liệu thật hay tải VPS. Xem báo cáo G1 trong `docs/benchmarks/` để biết kết quả thực tế và giới hạn.
