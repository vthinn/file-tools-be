# G8 · Hồi quy và diễn tập phát hành PDF/OCR

Ngày 27/12/2026, nhánh `feat/pdf-analysis-g1`. Phạm vi là sửa ca OCR nền không ổn định đã ghi ở G7 và kiểm chứng tích hợp. Không tăng trần, bật mặc định, push hoặc deploy. Giữ nguyên 11 quyết định đã chốt và các marker xử lý/job policy hiện có.

## Nguyên nhân và sửa lỗi OCR

Trong image đang dùng, OCRmyPDF 14.0.1 nhận `-l vie+eng` bằng `LanguageSetAction`, lưu ngôn ngữ vào `set`, sau đó nối thứ tự lặp của set để gọi Tesseract. `PYTHONHASHSEED` thay đổi thứ tự: seed 0/3/4/5/7 truyền `vie+eng`, seed 1/2/6 truyền `eng+vie`. Với đúng cùng PDF `mixed_pages`, ngôn ngữ yêu cầu, image và giới hạn 2 CPU/768 MiB, bốn lượt trước sửa có kết quả:

| Seed | Ngôn ngữ truyền xuống | CER trang scan |
|---|---|---|
| 0 | vie+eng | 0 |
| 1 | eng+vie | 0,09333 |
| 2 | eng+vie | 0,09333 |
| 3 | vie+eng | 0 |

Đây là nguyên nhân đã tái hiện của **ca cụ thể** ở G7; không kết luận mọi bất ổn OCR đều do thứ tự ngôn ngữ. Bằng chứng trước sửa: `/tmp/mediakit-g8/investigation/{language-order.json,seed-quality.json}`.

`engine.py` chỉ đặt PATH riêng cho tiến trình con OCRmyPDF, trỏ tới launcher Tesseract của MediaKit. Launcher giữ thứ tự ngôn ngữ người dùng yêu cầu ở đúng tham số `-l`, chuyển tiếp nguyên các tham số khác bằng `execv` tới executable thật đã resolve trước khi thay PATH. Không thay chữ, chọn đáp án, sửa dữ liệu huấn luyện hay cố định seed để che lỗi. `osd`, `--version`, `--list-langs` giữ nguyên; direct Tesseract ở OCR ảnh/vùng tiếp tục dùng thứ tự vốn có. Ngôn ngữ ngoài tập yêu cầu, executable thiếu/tương đối/tự trỏ wrapper bị từ chối. Không chạy shell hoặc tạo process group mới; deadline, resource snapshot, TMPDIR và kill cả cây của worker vẫn có hiệu lực. Môi trường của tiến trình cha không bị sửa.

Sửa lỗi áp dụng cho cả OCRmyPDF legacy và pipeline trang/vùng; hợp đồng JSON, cách chọn phiên bản và quyền phiên không đổi. Các cờ chất lượng/tài nguyên mới vẫn mặc định tắt. Đây là sửa truyền tham số cho engine, không đưa thêm provider/engine OCR.

## Hồi quy mã

- Test mới được thêm trước triển khai: thất bại vì chưa có module engine. Sau sửa, ba test bền vững kiểm tra chuyển tiếp tham số/OSD/fail-closed, resolver và môi trường riêng, cùng **12 lượt OCR subprocess thật** trên PDF từng lỗi. `page-v1` chạy seed 0/1/2/3/7/random; `region-v1` và legacy chạy seed 0/1/random. Tất cả đạt ngưỡng CER cũ ≤0,02; không đổi đáp án hoặc ngưỡng. Test giữ nguyên kiểm tra native text/pixels, số trang và thứ tự trong suite nền.
- Vòng Python cuối **135/135 đạt**: 26 analyzer, 34 OCR gồm ba test mới, 30 XLSX G5a–c, 4 DOCX, 17 PPTX, 7 resource và 17 benchmark G0. Lượt trước đó 134/134 cũng đạt trước khi thêm test môi trường/fail-closed thứ ba. Không tính skip là pass. Log `/tmp/mediakit-g8/regression/python-final.json`.
- **16 test Node BE**, hai test capability FE, typecheck/build hai repo và diff-check đạt. Không thay contract PDF. Kiểm tra đồng bộ toàn bộ vẫn dừng ở khác biệt media có sẵn `src/features/media/contract.ts`; không sửa hoặc chép đè media.
- Reviewer độc lập chạy seed từng gây lỗi trên mixed/native/existing OCR và legacy CLI đều đạt; kiểm tra executable/OSD/argument có khoảng trắng/environment/process group không có blocker. Test bền vững đã bổ sung các chốt đường dẫn và môi trường.

## Đầu ra Office và tài nguyên

Trên tệp tải từ stack cuối, 21 PPTX và 11 XLSX được mở, sửa rồi roundtrip bằng LibreOffice 7.4.7. So lại toàn bộ chữ, giá trị/kiểu/định dạng, sheet/slide, vùng gộp, ảnh và thay đổi chỉnh sửa đều đạt. Hai DOCX từ tải đồng thời cũng giữ đoạn không rỗng, bảng, ảnh và nội dung đã sửa sau roundtrip. Tổng **34 tệp**; không thay bằng kiểm tra chỉ có ZIP/magic bytes. Bằng chứng `/tmp/mediakit-g8/office/{roundtrip-results.json,docx/roundtrip-results.json}`.

Render lại 21 PPTX thành 53 trang PDF; 52 anchor nguồn của chữ/bảng đạt ngưỡng 1 pt ngang/2 pt dọc, max |dx| 0,113 pt, |dy| 0,689 pt. Chế độ ảnh vẫn mỗi trang một ảnh và ba tỷ lệ giữ nguyên. Bằng chứng `office/pptx/placement.json`. Đây là LibreOffice, chưa phải Microsoft Office desktop.

Lặp thử tải G7 trên worker cuối: **16/16 job đồng thời đạt**, cao nhất tám active, gồm sáu hàng đợi PDF và FFmpeg/LibreOffice. Sáu PDF lớn vẫn đúng trần tổng 170 MB; không tăng concurrency hoặc trần. p50/p95 tổng 3.052/29.788 ms; chờ 1/14.968 ms; chạy 1.469/16.124 ms. Đỉnh tổng `memory.current` cùng mẫu 2.451.005.440 byte, khoảng 2,28 GiB; không tăng OOM/oom_kill. N=16 hỗn hợp nhỏ trên Docker Desktop 10 CPU/8,3 GB, không phải SLA, benchmark so sánh cải thiện, thử tải dài hạn hoặc chứng nhận VPS. Dữ liệu `/tmp/mediakit-g8/load.json` giữ phân biệt RSS, cgroup/cache, kernel peak và chu kỳ lấy mẫu thực.

Năm fault guard Linux và 15 tình huống API của G7 được chạy lại trên image G8: snapshot qua đổi cờ, job cũ không snapshot, budget/timeouts/RAM/disk, ảnh PDF 20 MP, PNG quá 16 MP, UserUnit, container 256 MiB, hủy OCR, worker stop/restart và TTL vật lý. Đều đạt, không kết quả dở; bằng chứng `/tmp/mediakit-g8/faults/{api-faults.json,runtime-faults.json}`. API/Redis sandbox và job synthetic được tạo riêng; không thao tác dữ liệu production.

## Ma trận tích hợp và quyết định sẵn sàng

**58 ca Chrome trong ma trận chính đều đạt**: 10 OCR (tám PDF Việt/Anh và hai PNG với `vie`/`vie+eng`), ba Word, 11 Excel `data-v1`, 21 PowerPoint ở hai chế độ/ba tỷ lệ, tám Excel `structured-v1` và năm Excel `smart-v1`. Mười ca OCR có CER 0 trên mẫu cụ thể; mẫu/font lỗi giữ ngưỡng cũ, không suy ra CER 0 cho mọi tài liệu. Các kiểm tra nguồn xác nhận thứ tự, ô neo/vùng gộp, giá trị/kiểu, chuỗi gốc và trang nguồn. Mobile và locale dùng workspace hiện có, không thêm lựa chọn hoặc bước duyệt.

**Sáu ca tương thích bổ sung** đều đạt: ba luồng Word trên FE cũ chính xác commit `74bc68b` với BE mới, và ba luồng Word trên FE mới với API image G7. Đây là kiểm tra tương thích cụ thể của ba luồng Word/API v1, không tuyên bố kiểm đủ mọi công cụ cho mọi phiên bản lịch sử. Tổng 64 luồng Chrome đã chạy, không tính skipped test là đạt.

Diễn tập rollback: tạo sáu job thuộc sáu loại PDF/OCR khi các cờ mới bật, giữ queue, rồi tắt toàn bộ cờ chất lượng/tài nguyên trên API trước khi tiếp tục worker. Cả sáu hoàn thành với `processingVersion`/`resourcePolicy` đã lưu và tải lại cùng byte. Sáu ca API mới khi cờ tắt giữ thành công/từ chối cũ (ví dụ Excel không viền và PPTX scan editable vẫn bị từ chối), không gắn metadata mới. Bốn nhóm kiểm tra quyền/vòng đời đạt: hai job active liên queue rồi request thứ ba 429; phiên khác/wrong mode 404; tải lặp cùng hash; 12 slot giờ synthetic dẫn tới lượt 13 trả 429 và expiry synthetic trả 410. Các slot/expiry được tạo trong Redis QA, không phải tuyên bố chờ đủ một giờ thật. Chi tiết `/tmp/mediakit-g8/results/release-{security,retain-create,retain-check,legacy}.json`; không đưa token/cookie của fixture vào báo cáo/commit.

Code trong bảy container API/worker khớp checkout, 27 file được đối chiếu; `/tmp/mediakit-g8/hashes.json`. Hash `engine.py`: `37b282821302e1e822b75bdfa6162d6eeeecc7ca68155516d81b8238c830a715`; launcher Tesseract `5ece6f6330ae9d5c7099c610a06b94a65fa1f3c271bf8cffb3fa84972f606c4b`, mode executable 755. FE `next-env.d.ts` được khôi phục đúng bản có sẵn, ngoài phạm vi commit. Reviewer độc lập không thấy blocker code; báo cáo cuối được rà lại trước commit.

Tóm tắt máy đọc được: [pdf-quality-g8-evidence.json](pdf-quality-g8-evidence.json). Hướng dẫn điều kiện bật và rollback: [pdf-office-rollout.md](../plans/pdf-office-rollout.md). Chạy lại test sửa OCR bằng `python3 -m unittest discover -s tests -p ocr_language_order_test.py` trong image benchmark có dependencies; các test seed chạy bằng subprocess mới, không tái sử dụng hash state của tiến trình. Các runner trình duyệt/API và stack riêng được lưu trong FE `tests/ocr-release-workspace.mjs`, `tests/pdf-release-matrix.mjs`, `tests/pdf-release-stack.py`; các suite source-derived G4–G7 giữ nguyên.

Không coi các kiểm chứng local là phê duyệt phát hành. Các điều kiện ngoài môi trường hiện có gồm tài liệu thật được phép dùng/tập nghiệm thu độc lập mới, thử tải VPS tương đương và kiểm tra Microsoft Office vẫn phải được xác minh trước quyết định phát hành tương ứng. Giữ toàn bộ lịch sử G7, không xóa bằng chứng thất bại cũ; G8 đóng ca lỗi ngôn ngữ đã tái hiện và cung cấp bằng chứng mới.

**Review trước merge**

Đã bổ sung hai ca hồi quy Word. Trang native có nét chữ ký, dấu hoặc hình vẽ vector không được tái dựng có thể mất nét trong DOCX. Pipeline smart-v1 nay giữ cả trang bằng ảnh nguồn khi gặp đường cong, nét chéo, vùng tô hoặc nét ngoài bảng. Các đường kẻ bảng được tái dựng vẫn giữ bảng sửa được. Đây là lựa chọn bảo toàn nguồn, nên trang fallback sẽ có mức chỉnh sửa hạn chế hơn.

Danh sách native nay giữ số bắt đầu và dấu chấm/ngoặc bằng định nghĩa numbering riêng. Nhãn có số 0 đầu hoặc vượt phạm vi numbering của Word được giữ nguyên dưới dạng văn bản sửa được. Test kiểm tra cả XML và bản tải từ API đã render qua LibreOffice với các nhãn 5., 7), 005) và số lớn. Hai ca mới thất bại trước sửa. Không thay 11 quyết định sản phẩm, engine, cờ mặc định hoặc trần tài nguyên.

Kiểm chứng lại gồm 137 test Python chạy từng module trong tiến trình riêng với PYTHONPATH=src/features, 16 test Node backend, hai test giới hạn frontend, build production FE/API/worker Word, 58 ca Chrome theo đúng cấu hình phiên bản, năm guard tiến trình Linux và ba nhóm vòng đời beta. Những lỗi setup do import module trùng tên hoặc dùng cấu hình data-v1 cho suite đòi giá trị chuỗi structured-v1 được chạy lại với cấu hình đúng. Ca hồi quy Word cuối được chạy lại sau chỉnh numbering. Các điều kiện phát hành tài liệu thật, tải tương đương VPS và Microsoft Office desktop trong playbook tiếp tục áp dụng.
