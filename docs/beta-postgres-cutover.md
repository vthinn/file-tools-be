# Chuyển mã mời beta sang PostgreSQL

PostgreSQL giữ mã băm, lượt còn lại, thời điểm hết hạn và thu hồi. Redis tiếp tục giữ phiên đã cấp, giới hạn yêu cầu và hàng đợi. Dịch vụ `migrate` dùng quyền quản trị, còn `api` kết nối với role `filetools_app` có quyền thao tác giới hạn trên hai bảng beta. PostgreSQL chỉ nghe trong mạng Docker riêng.

## Chuẩn bị và chuyển dữ liệu

1. Dùng cấu hình Compose và volume đúng môi trường. Đặt `POSTGRES_ADMIN_PASSWORD` và `POSTGRES_APP_PASSWORD` riêng trong tệp môi trường của VPS. Chọn image frontend có hỗ trợ gửi lại cùng `Idempotency-Key`. Chuẩn bị bản sao lưu Redis nhất quán và ghi mốc chuyển.
2. Tạm dừng API và CLI **cũ** có khả năng cấp hoặc đổi mã. Giữ Redis đang chạy và không đổi tên volume chứa phiên.
3. Khởi động PostgreSQL, áp dụng migration, dựng image API mới rồi chạy import từ container tác vụ trước khi mở lại luồng yêu cầu. Dùng cùng đối số Compose/project/env mà VPS đang dùng cho mỗi lệnh:

```sh
docker compose up -d --wait postgres redis
docker compose run --rm --no-deps migrate
docker compose build api
docker compose run --rm --no-deps api npm run beta:import -- --apply
docker compose up -d --wait
```

4. Kiểm tra tổng số bản ghi đã nhập, lượt còn lại và hạn dùng. Dùng một phiên cũ và một mã thử để smoke test, sau đó mở lại lưu lượng. Import chỉ đọc Redis, giữ hạn tuyệt đối, không thấy mã ở dạng rõ và không ghi đè bản ghi PostgreSQL đã tồn tại. Khi chạy lại, các lượt đã đổi hay mã đã thu hồi được giữ nguyên. CLI `beta:invite` vẫn có lệnh `create`, `status` và `revoke`.

Khi API đã ghi nhận lượt đổi nhưng Redis chưa giữ phiên, yêu cầu gửi lại cùng mã mời và `Idempotency-Key` có thể khôi phục phiên mà không trừ thêm lượt. Giao diện mới tự dùng lại key khi người dùng thử lại cùng mã trong trang hiện tại.

## Sao lưu và quay lui

- Dùng `pg_dump` với format custom cho database và giữ dump ngoài repo, trong kho sao lưu có kiểm soát. Khôi phục thử bằng `pg_restore` vào database riêng đã có role ứng dụng, rồi đối soát số lượng, lượt, hạn và trạng thái thu hồi.
- Nếu đã mở luồng đổi mã mới, tạm dừng ghi rồi đối soát thay đổi từ PostgreSQL trước khi quay về Redis. Không dùng các bản ghi Redis cũ như nguồn trạng thái mới nhất vì có thể cấp lại lượt đã tiêu hoặc mở lại mã đã thu hồi. Giữ bản sao lưu trước và sau cutover theo kế hoạch.

## Kiểm thử local

Dựng project QA riêng có tiền tố `xuong-tep-invite-qa`, bật `BETA_INVITES_REQUIRED=1`, rồi chạy `python tests/beta_invites.py http://127.0.0.1:3183` với Python có `python-docx` và Pillow. Bài test cấp mã, xác nhận đồng thời, mô phỏng hết hạn, thu hồi và chạy import dữ liệu Redis mẫu hai lần.
