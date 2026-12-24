# G0 · Bộ đo chất lượng PDF của MediaKit

Chạy các script chuyển đổi thực tế tại checkout đang mount. Bộ đo chỉ thêm mã trong thư mục test và tài liệu. Firecrawl ở image benchmark riêng, không được cài vào worker production.

## Chạy lại

Từ gốc backend, dựng target đang dùng của dự án trước. Tệp sinh ra nằm ở thư mục mới ngoài Git. Các lệnh dưới đây dùng đường dẫn tuyệt đối của checkout khi mount. Giữ CPU/RAM giống nhau giữa các lần đối chiếu.

```sh
docker build --target docx-worker -t mediakit-g0-base .
docker build -f tests/pdf_quality_benchmark/Dockerfile -t mediakit-g0-bench .
mkdir -p /tmp/mediakit-g0-reproduction
docker run --rm --network none --cpus 2 --memory 768m \
  -v "$PWD:/app:ro" -v /tmp/mediakit-g0-reproduction:/output \
  mediakit-g0-bench /output --runs 3
docker run --rm --network none --cpus 2 --memory 768m \
  -v "$PWD:/app:ro" --entrypoint python3 mediakit-g0-bench \
  -m unittest discover -s tests/pdf_quality_benchmark -p '*test.py'
python3 tests/pdf_quality_benchmark/summarize.py /tmp/mediakit-g0-reproduction \
  --output /tmp/mediakit-g0-reproduction/summary.json
```

Nếu dùng image nền tên khác, truyền `--build-arg WORKER_IMAGE=tên-image` lúc dựng image benchmark. Mã nguồn và dependency production không bị chỉnh sửa. OCR dùng mã Python hiện tại, Tesseract và OCRmyPDF từ image benchmark. Đây là baseline ở cấp script, cần đo bổ sung cấp API và queue trước khi công bố SLA. Nếu chạy trực tiếp converter bằng môi trường Python riêng trong worker, phải ghi lại phiên bản hệ thống và thư viện để so sánh.

Runner từ chối ghi nối vào thí nghiệm đã có `runs.jsonl`. Mỗi cặp mẫu/engine có một lượt làm nóng bỏ khỏi thống kê và ba lượt đo. Thứ tự engine xoay vòng theo lượt. Dùng `--engines`, `--fixtures` hoặc `--split dev` để chạy từng nhóm. Bộ dữ liệu có 20 tài liệu tổng hợp, 23 trang, 12 họ phát triển và 8 họ nghiệm thu. Mỗi họ thuộc đúng một nhóm. Cùng mẫu và checksum được dùng cho mọi engine. Không sửa đáp án dựa theo đầu ra engine.

## Đầu ra

- `fixtures/manifest.json` ghi đáp án theo trang và vùng, tọa độ điểm PDF gốc trái trên vùng hiển thị, nguồn tổng hợp và hash font. Đường dẫn trong tệp này tương đối, có thể chuyển thư mục.
- `manifest.json` ở gốc ghi đường dẫn tuyệt đối dùng lúc chạy và checksum PDF để chặn dữ liệu bị thay đổi giữa chừng.
- `environment.json` ghi phiên bản, hash mã Python nguồn, dữ liệu ngôn ngữ, font, binary Firecrawl và cgroup CPU/RAM. Để tái lập image, lưu thêm image ID, commit gốc, thời điểm chạy và `pip freeze` cùng kết quả.
- `runs.jsonl` ghi cả làm nóng và đo, trạng thái, thời gian, RAM tiến trình và chỉ số. `results.json` gom theo cặp. `summary.json` tái tính điểm từ artifact và giữ mẫu số cho đầu ra thất bại.
- `artifacts/` chứa đầu ra thật, stdout, stderr và dữ liệu đọc lại. Chỉ bộ mẫu tổng hợp này được phép lưu các nội dung đó theo mặc định. Không dùng runner để thu thập tài liệu người dùng thật.

## Cách đọc số đo

`produced` chỉ có nghĩa đã đọc lại được định dạng đầu ra. Nó không khẳng định chất lượng hay thành công theo nghiệm thu. Các trường hợp từ chối bảng hoặc trang trống có thể đúng với phạm vi hiện tại. Báo riêng kết quả đó, không gọi tổng tỷ lệ tạo tệp là tỷ lệ đúng.

CER đo khoảng cách chỉnh sửa sau chuẩn hóa NFC và khoảng trắng, bao gồm sai thứ tự đọc. Với XLSX dùng ô đúng đồng thời vị trí bảng/hàng/cột và chuỗi, không tính CER toàn tài liệu. Với PPTX ảnh dùng so sánh raster, không chấm khả năng chỉnh sửa. Chỉ số ô phẳng chưa đánh giá ý nghĩa rowspan/colspan, cần đối chiếu `tables_meta` và vùng gộp trong `actual.json` ở giai đoạn Excel. Kiểu ô được lưu nhưng chưa có bộ chấm kiểu ngày/số riêng.

Firecrawl gọi `process_pdf` lấy định tuyến và `extract_text` lấy chữ, nên phân tích tài liệu hai lần. pdfplumber đọc một lần và lấy bảng theo `find_tables` mặc định. Thời gian hai adapter là khối công việc khác nhau, không dùng để xếp hạng tốc độ parser. Không gọi bất kỳ OCR/model nào của Firecrawl. Bản PyPI `1.27.2` là artifact phát hành tương ứng phiên bản khai báo tại commit tham khảo `fb599f2ff4637d96c09aa5cbdeaff6893e40bcbc`, chưa chứng minh wheel được build từ đúng commit đó. Lưu hash binary thực chạy.

Thời gian là wall time của script gồm import, đọc, phân tích, OCR nếu có và ghi đầu ra. Đọc lại/chấm điểm chạy ngoài đồng hồ. `/usr/bin/time` ghi RSS lớn nhất của một tiến trình trong cây thực thi, không phải tổng đỉnh worker. Trần Docker 768 MiB áp cho toàn container. Nếu thu `memory.peak` từ cgroup, công bố đó là đỉnh cả đợt benchmark, có cả bộ tạo mẫu và chấm điểm, không gán nó cho từng engine. Không suy ra p95 production từ ba lượt đo.

Hình ảnh PPTX được ghép từ ảnh nhúng và tọa độ shape lên canvas slide rồi so với render PDF độc lập có căn giữa theo tỷ lệ. Đo MAE và Ink IoU. Nó phát hiện thiếu ảnh hoặc sai tỷ lệ nhưng chưa thay thế mở slide bằng Microsoft PowerPoint. DOCX và PPTX chỉnh sửa cần kiểm tra render bằng Office ở đợt nghiệm thu tiếp theo.

## Giới hạn của G0

Tất cả mẫu là tổng hợp. Chưa có tài liệu thật được cấp quyền hay tải HTTP thực tế, hàng đợi, retry, quota hoặc tải chéo video. Chưa có số đo VPS hoặc p95 có cỡ mẫu lớn. Một số vùng scan sau xoay được đánh dấu hình học gần đúng. Họ và biến thể mới cần được bổ sung trước khi mở rộng đảm bảo chất lượng tới nhóm chưa có mẫu.

G0 này cung cấp baseline tái lập để phát triển G1. Điều kiện mở mặc định tính năng vẫn yêu cầu bộ nghiệm thu độc lập thực tế, dữ liệu tải và các kiểm tra bảo toàn trong kế hoạch chính.

Họ dev/holdout không trùng nhãn và không có trang giữ nguyên toàn bộ nội dung giữa hai nhóm, được bảo vệ bằng test. Một số mô-típ bảng và font vẫn dùng chung, không xem đây là thay thế cho tài liệu thật độc lập. Lượt baseline chính có đo lại mẫu `mixed_pages` sau khi sửa trùng nội dung. Xem provenance trong báo cáo G0.
