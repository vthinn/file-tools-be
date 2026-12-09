# Benchmark Sprint 1 — PDF sang DOCX, XLSX và PPTX

## Bộ mẫu và cách đo

Chạy offline bằng Docker trên Apple Silicon (Linux ARM64), giới hạn 2 CPU và 3 GB RAM. Bộ mẫu tổng hợp có **4 PDF, 5 trang**, dùng font DejaVu Sans và nội dung tiếng Việt có dấu, mã hồ sơ có số 0 ở đầu và số tiền dạng Việt Nam.

| Tệp | Thành phần |
|---|---|
| `native_ruled.pdf` | Một trang có lớp text, đoạn văn và bảng 4 × 3 có kẻ ô. |
| `native_columns.pdf` | Một trang có lớp text, đoạn hai cột và bảng 4 × 3 không kẻ ô. |
| `scan_clean.pdf` | Một trang dạng ảnh scan 270 DPI có chữ và bảng, không có lớp text. |
| `mixed.pdf` | Một trang text không kẻ ô và một trang scan giảm tương phản, hơi nghiêng và mờ. |

- **Đối chứng OCR** chỉ xử lý trang thiếu lớp text, giữ trang text gốc trong tệp hỗn hợp. So sánh Tesseract `vie+eng` với `eng`. Các phép chuyển đổi OCR dùng bản `vie+eng`. Chế độ PPTX ảnh lấy bản gốc để giữ đúng hình thức đầu vào.
- **CER** là số chỉnh sửa ký tự chia cho số ký tự chuẩn, sau khi chuẩn hóa NFC và khoảng trắng. Với DOCX, tính cả chữ trong textbox và ghi riêng số ký tự ở đó. CER đo chữ và thứ tự đọc, còn khả năng chỉnh sửa đoạn văn/bảng được kiểm tra qua cấu trúc tài liệu.
- **Ô đúng** nghĩa là đúng cả giá trị và vị trí hàng/cột. Số ô xuất thực tế được ghi riêng để thấy việc nhận nhầm chữ ngoài bảng. Điểm trên bản scan chỉ đại diện cho các mẫu đã thử.
- **PPTX** được đếm slide và đối tượng. LibreOffice mở và xuất PPTX về PDF, rồi Poppler render để so với PDF nguồn. **MAE** là sai lệch màu trung bình (thấp hơn tốt hơn). **Ink IoU** là tỷ lệ chồng khít vùng nét tối trên tổng vùng nét tối (cao hơn tốt hơn). Hai ảnh được chuẩn hóa về cùng kích thước và kiểm tra tỷ lệ khung riêng. MAE có thể thấp khi nền trắng chiếm phần lớn trang.
- **Thời gian** là median của 3 lượt chuyển đổi tuần tự cho mỗi cặp mẫu/engine. Chưa cộng OCR vào thời gian chuyển đổi và tách riêng bước render để chấm điểm. Số đo là của môi trường thử này, chưa phải SLA của worker beta.

## Kết quả và đề xuất

**50 cấu hình chuyển đổi tạo tệp mở được**, gồm 18 DOCX, 12 XLSX và 20 PPTX. Việc mở được tệp chỉ xác nhận định dạng. Các cấu hình thiếu chữ chỉnh sửa được hoặc nhận sai bảng vẫn nhận điểm thấp ở tiêu chí tương ứng. [Số liệu chi tiết theo tệp và engine](pdf-office-results.json)

### Word — ưu tiên nội dung có thể sửa

Mỗi ô dưới đây ghi **CER / số ô bảng đúng**.

| Engine | Text có viền | Hai cột, không viền | Scan rõ + OCR | Hỗn hợp + OCR |
|---|---:|---:|---:|---:|
| pdfplumber + python-docx | 0,0% / 12/12 | 16,3% / 0/12 | 5,8% / 0/12 | 11,8% / 0/24 |
| pdf2docx | 0,0% / 12/12 | 14,9% / 0/12 | 100,0% / 0/12 | 54,0% / 1/24 |
| LibreOffice Writer PDF Import | 0,0% / 0/12 | 13,0% / 0/12 | 0,9% / 0/12 | 37,6% / 0/24 |

**Đề xuất beta.** Bắt đầu với `pdfplumber` và `python-docx` cho đoạn văn và bảng có viền từ PDF có lớp text. Với scan, ưu tiên OCR → chữ có thể sửa và kiểm tra thứ tự đọc. Tắt suy đoán bảng cho nhóm scan và bảng không viền đến khi có bộ phân loại đáng tin cậy. Bản render của mẫu scan rõ cho thấy engine có thể xếp nhầm tiêu đề và đoạn văn vào bảng dù điểm chữ tương đối tốt.

Dùng `pdf2docx` làm đối chứng bố cục. Nó giữ vị trí bảng có viền gần bản gốc hơn nhưng ở mẫu scan rõ đã OCR, đầu ra vẫn là hình với 0 ký tự trong luồng văn bản. Artifex đã dừng bảo trì chủ động. LibreOffice Writer đọc được chữ nhưng đặt phần lớn vào textbox, khiến việc sửa đoạn văn và bảng khó hơn. [Tình trạng dự án pdf2docx](https://github.com/ArtifexSoftware/pdf2docx)

### Excel — ưu tiên đúng giá trị và đúng hàng/cột

| Engine | Text có viền | Hai cột, không viền | Scan rõ + OCR | Hỗn hợp + OCR |
|---|---:|---:|---:|---:|
| pdfplumber + openpyxl | 12/12 | 0/12 | 0/12 | 0/24 |
| PyMuPDF + openpyxl | 12/12 | 0/12 | 12/12 | 0/24 |

**Đề xuất beta.** Dùng `pdfplumber` và `openpyxl` cho bảng có text và đường kẻ rõ. Cả hai pipeline đạt 12/12 ô ở mẫu này và giữ được mã dạng chuỗi có số 0 ở đầu. Median ở mẫu có viền lần lượt khoảng 10 ms và 892 ms. Thêm preview bảng trước khi xuất.

PyMuPDF là ứng viên cho bảng scan sau OCR vì đạt 12/12 ở bản scan rõ. Cả hai đều ghép sai bảng ở tệp không viền và tệp hỗn hợp. Giữ hai nhóm đó ở chế độ thử nghiệm và ưu tiên chọn vùng, xác nhận hàng/cột trước khi tự động xuất. Điểm 0/12 có thể bao gồm chữ được trích nhưng đặt sai ô. [Trích bảng với pdfplumber](https://github.com/jsvine/pdfplumber) · [Trích bảng với PyMuPDF](https://pymupdf.readthedocs.io/en/latest/page.html#Page.find_tables)

### PPTX — tách chế độ giữ hình thức và chỉnh sửa

Các chỉ số dưới đây dùng **4 tệp gốc**. Thời gian là median giữa bốn median theo tệp.

| Engine | Slide đúng số lượng | MAE trung bình | Ink IoU trung bình | Thời gian | Nội dung slide |
|---|---:|---:|---:|---:|---|
| PDFium + python-pptx | 5/5 | 1,2% | 56,5% | 50 ms | Một ảnh mỗi slide |
| MuPDF + python-pptx | 5/5 | 1,2% | 55,0% | 62 ms | Một ảnh mỗi slide |
| LibreOffice Impress PDF Import | 5/5 | 0,8% | 60,8% | 284 ms | Textbox ở trang có text và ảnh ở trang scan |
| PyMuPDF + textbox thử nghiệm | 5/5 | 2,2% | 2,1% | 8 ms | Textbox, thiếu đường kẻ và ảnh trang |

**Đề xuất mặc định.** Dùng `pypdfium2` và `python-pptx` cho chế độ **Giữ hình thức**. Pipeline giữ 5/5 slide và tỷ lệ trang, nhanh hơn nhẹ so với MuPDF ảnh trong lần đo này. UI ghi rõ mỗi slide là ảnh. [PDFium binding](https://github.com/pypdfium2-team/pypdfium2) · [python-pptx](https://python-pptx.readthedocs.io/en/latest/)

**Chế độ chỉnh sửa.** LibreOffice Impress PDF Import là ứng viên cho PDF có lớp text. Engine đạt CER 0% và 13% ở hai mẫu native và giữ nhiều nét gốc hơn bản dựng chỉ có textbox. Bảng thành chữ và đường kẻ, chưa thành bảng PowerPoint. Với scan sau OCR, Impress có thể tạo cả ảnh và lớp chữ, nên cần kiểm tra chồng chữ trước khi mở beta. Công cụ mở và render để chấm cũng là LibreOffice, nên cần xác nhận thêm trong Microsoft PowerPoint. [Bộ lọc PDF Import của LibreOffice](https://help.libreoffice.org/latest/en-US/text/shared/guide/convertfilters.html)

### OCR tiếng Việt

| Trang scan | CER `eng` | CER `vie+eng` | Thời gian OCR `vie+eng` |
|---|---:|---:|---:|
| Scan rõ | 22,0% | 0,9% | 0,59 giây |
| Trang scan giảm chất lượng | 26,5% | 4,5% | 0,72 giây |

Dùng `vie+eng` khi tài liệu tiếng Việt có thể lẫn thuật ngữ tiếng Anh. OCR cải thiện lớp chữ. Engine đầu ra vẫn cần nhận diện bố cục để đọc đúng thứ tự và khôi phục bảng.

## Chạy lại benchmark

Từ thư mục gốc Xưởng Tệp:

```sh
docker build -t xuong-tep-pdf-office-bench tests/pdf_office_benchmark
benchmark_dir=$(mktemp -d)
docker run --rm --network none --cpus 2 --memory 3g \
  --mount "type=bind,source=$benchmark_dir,target=/output" xuong-tep-pdf-office-bench
echo "$benchmark_dir"
```

Thư mục đầu ra chứa PDF mẫu, manifest văn bản và bảng chuẩn, các tệp Office, ảnh render và JSON gồm fingerprint, phiên bản engine và số đo theo từng cấu hình. [Mã benchmark](../../tests/pdf_office_benchmark/benchmark.py) · [Kết quả JSON lần chạy này](pdf-office-results.json)

**Giới hạn quyết định.** Đây là phép thử trên bộ mẫu tổng hợp nhỏ. Chưa đo RAM theo từng engine hoặc so sánh API thương mại, và chưa có tập nghiệm thu độc lập. Cần kiểm tra thêm tài liệu thật được phép dùng, khả năng tương thích Microsoft Office và cách phân phối các phụ thuộc trước khi bật chế độ chỉnh sửa cho người dùng.
