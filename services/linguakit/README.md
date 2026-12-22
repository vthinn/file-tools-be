# LinguaKit · Dịch văn bản nội bộ

Dịch vụ Node.js độc lập, nhận một lô văn bản từ ứng dụng nội bộ và chạy mô hình qua llama.cpp. MediaKit giữ file video, âm thanh và mốc thời gian. LinguaKit giữ kết quả trong bộ nhớ đến khi hết hạn, tối đa một giờ, và có thể xóa theo yêu cầu. Nếu dịch vụ khởi động lại, MediaKit dùng lại những lô đã lưu trong checkpoint của job.

## Thiết lập local

1. Chuẩn bị Qwen3-4B Q4_K_M bên ngoài Git. Kiểm tra phiên bản và SHA-256 trong [danh mục giấy phép](LICENSES.md).
2. Chạy llama-server với model đã tải, alias `Qwen3-4B-Q4_K_M`, context 8192, một slot và cổng nội bộ 8081 hoặc cổng Compose đã cấu hình. Trên laptop, có thể chạy runtime trực tiếp và giữ địa chỉ trên loopback. Trong Compose, để cả hai service trong mạng nội bộ và gắn model chỉ đọc. [Tài liệu llama-server](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)
3. Chạy `npm start` trong thư mục này hoặc dùng image từ [Dockerfile](Dockerfile). Node.js 24 là đủ để chạy dịch vụ. Cấu hình các biến dưới đây qua môi trường local.

| Biến | Giá trị |
|---|---|
| `LINGUAKIT_API_KEY` | Khóa MediaKit dùng trong header Bearer. Tối thiểu 16 ký tự. |
| `LINGUAKIT_APP_KEYS` | Tùy chọn JSON ánh xạ tên ứng dụng sang khóa riêng, thay cấu hình một khóa. |
| `LINGUAKIT_MODEL_REVISION` | Mã xác định phiên bản trọng số đang phục vụ. Bắt buộc. |
| `LLAMA_BASE_URL` | Origin của llama-server, mặc định `http://localhost:8081`. |
| `LINGUAKIT_MODEL` | Alias model, mặc định `Qwen3-4B-Q4_K_M`. |
| `HOST`, `PORT` | Native mặc định `127.0.0.1:8080`. Image bind `0.0.0.0` bên trong container. |

## Giao diện v1

- `GET /healthz` trả trạng thái sẵn sàng từ llama-server. `GET /v1/capabilities` có thêm phiên bản, các cặp dịch và giới hạn lô. Các route `/v1/` yêu cầu Bearer.
- `POST /v1/translations` nhận `Idempotency-Key` dài từ 1 đến 128 ký tự trong tập chữ ASCII, chữ số, gạch dưới, dấu chấm và gạch ngang. Đặt khóa theo từng lô và dùng lại khi mất phản hồi. Cùng khóa nhưng nội dung khác trả 409. Khóa được phân vùng theo ứng dụng.
- Body gồm `sourceLanguage`, `targetLanguage`, `items[{id,text}]`, `style?`, `context?` và `expiresAt?` theo Unix ms. Các giới hạn thử có thể lấy từ capabilities. Ngữ cảnh nhận chuỗi hoặc mảng chuỗi. Phản hồi chứa `requestId`, `modelRevision`, `items[{id,text}]` theo thứ tự gửi và `warnings`.
- `DELETE /v1/translations` cùng Bearer và khóa sẽ hủy lượt đang xử lý hoặc xóa kết quả có sẵn. Job của ứng dụng gọi cần giữ dấu hủy riêng. Yêu cầu đồng thời có khóa khác nhận 503 kèm `Retry-After`. Lô hết hạn trả 410, cặp ngoài phạm vi trả 422, dữ liệu kết quả không hợp lệ sau thử lại trả 502.
- Chạy `npm test` để kiểm tra giao diện với model giả lập gồm phục hồi ID lỗi, đồng thời, thử lại, hủy, hết hạn và hạn chế quyền giữa ứng dụng. Chất lượng dịch thực tế cần kiểm tra với bộ mẫu ở laptop.

```json
{
  "sourceLanguage": "en",
  "targetLanguage": "vi",
  "style": "subtitle",
  "items": [{"id": "cue-1", "text": "See you tomorrow."}]
}
```
