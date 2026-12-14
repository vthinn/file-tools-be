# Triển khai beta Xưởng Tệp lên VPS

## Chuẩn bị

- Dùng VPS Linux có Docker Engine và Docker Compose hỗ trợ `!reset`. Mốc khởi đầu cho nhóm nhỏ là 2 vCPU, 4 GB RAM và SSD với dung lượng đủ cho ảnh Docker và các tệp tạm. Theo dõi CPU, RAM và đĩa trong đợt thử đầu.
- Trỏ DNS của một tên miền hoặc tên miền con về IP VPS. Chỉ tạo bản ghi AAAA nếu VPS nhận được lưu lượng IPv6. Mở TCP 80 và 443 cho Caddy. Giữ SSH theo cấu hình quản trị của VPS.
- Nếu VPS đã có dịch vụ dùng cổng 80/443, cần tích hợp ứng dụng vào reverse proxy hiện có hoặc chọn VPS khác. Cấu hình dưới đây dành cho một VPS để Caddy nhận trực tiếp hai cổng đó.

## Khởi động trên VPS

Chép mã nguồn backend và nạp hoặc build image frontend riêng. Chép mã nguồn backend vào VPS bằng kênh SSH được cấp quyền. Bỏ qua `node_modules/`, `.next/`, `out/`, `.word-jobs/`, `.media-jobs/` và các tệp `.env` local. Từ thư mục dự án trên VPS:

```sh
cp .env.vps.example .env.vps
```

Sửa `BETA_DOMAIN` thành hostname thực tế và đặt `FRONTEND_IMAGE` bằng tên cùng tag của image frontend đã nạp trên VPS. Sau đó chạy:

```sh
docker compose --env-file .env.vps -f compose.yaml -f compose.vps.yaml config --quiet
docker compose --env-file .env.vps -f compose.yaml -f compose.vps.yaml up -d --build --wait
docker compose --env-file .env.vps -f compose.yaml -f compose.vps.yaml ps
```

Luồng tải từ liên kết dùng `video-download-worker` và `video-download-runner`. Runner khởi động với mạng Docker ở chế độ `none`, gửi yêu cầu tải qua Unix socket tới proxy kiểm tra đích của worker, rồi chuyển tệp kết quả qua socket. Compose chờ runner sẵn sàng trước khi chạy worker. Bật từng nguồn trong `.env.vps` theo phần tải từ liên kết của [README](../README.md).

Bản VPS luôn yêu cầu mã mời. Caddy lấy chứng chỉ HTTPS tự động và chỉ Caddy công bố cổng ra ngoài. Web, Redis và hai worker dùng mạng Docker. Dữ liệu Redis, chứng chỉ và hai thư mục job nằm trên volume riêng. Gỡ stack bằng `down` sẽ giữ các volume nếu không thêm `-v`.

Xem [quy trình PostgreSQL và chuyển mã từ Redis](../docs/beta-postgres-cutover.md) trước khi nâng cấp một stack đã có mã mời.

## Cấp và thu hồi mã mời

Tạo mã dùng được **1 lượt trong 7 ngày** cho mỗi người. CLI in mã một lần khi tạo và in riêng ID để quản lý. Có thể tạo một mã nhiều lượt bằng cách thay tham số đầu.

```sh
docker compose --env-file .env.vps -f compose.yaml -f compose.vps.yaml \
  exec -T api npm run -s beta:invite -- create 1 168
```

Gửi địa chỉ HTTPS cùng mã qua kênh riêng. Người thử nhập mã tại `/invite`, sau đó dùng cả năm công cụ với cùng trình duyệt. Đổi sang trình duyệt khác hoặc xóa cookie cần đổi mã lại. Mỗi phiên đã cấp có hiệu lực đến khi mã hết hạn hoặc bị thu hồi. Quota vẫn áp dụng riêng cho từng phiên.

```sh
docker compose --env-file .env.vps -f compose.yaml -f compose.vps.yaml \
  exec -T api npm run -s beta:invite -- status ID

docker compose --env-file .env.vps -f compose.yaml -f compose.vps.yaml \
  exec -T api npm run -s beta:invite -- revoke ID
```

PostgreSQL lưu dấu băm của mã, số lượt còn lại và hạn dùng. Redis giữ phiên beta. Lượt đổi được trừ nguyên tử. Khi số lượt về 0, các phiên đã cấp tiếp tục hoạt động đến khi mã hết hạn hoặc bị thu hồi. Thu hồi chặn truy cập ở lần yêu cầu kế tiếp. Hai công cụ PDF chạy trên máy người dùng, nên phiên thu hồi không thể đóng tab công cụ đã tải trước đó. Job server đã nhận vẫn theo vòng đời xử lý và dọn tệp hiện hành; API chặn phiên bị thu hồi tải kết quả.

## Kiểm thử mã mời trước khi đưa lên VPS

Bài kiểm thử tích hợp dùng Compose project riêng và bộ thư viện Python như phần kiểm thử Word trong [README dự án](../README.md). Chạy từ thư mục gốc dự án:

```sh
export COMPOSE_PROJECT_NAME=xuong-tep-invite-qa FILE_TOOLS_PORT=3173 BETA_INVITES_REQUIRED=1
docker compose up -d --build --wait
/tmp/xuong-tep-qa/bin/python -u tests/beta_invites.py http://127.0.0.1:3173
docker compose down
unset COMPOSE_PROJECT_NAME FILE_TOOLS_PORT BETA_INVITES_REQUIRED
```

Kiểm thử chặn truy cập trực tiếp và API, đổi đồng thời một mã còn một lượt, giữ phiên đã cấp, hết hạn mã và chặn tải kết quả sau thu hồi.

## Kiểm tra sau khi đưa lên VPS

1. Mở tên miền bằng HTTPS trong cửa sổ riêng tư và thử truy cập thẳng một trang PDF hoặc video. Trang phải chuyển đến nhập mã mời.
2. Dùng mã thử để mở danh mục và chạy Merge, Split, Word → PDF, Cắt MP4 và Nén MP4. Với video, thử cả hai preset. Kiểm tra kết quả tải về.
3. Dùng cửa sổ riêng tư khác để thử lại mã thử đã hết lượt, sau đó thu hồi ID và tải lại trang công cụ trong phiên cũ.
4. Xem log worker và Caddy, kiểm tra dung lượng còn lại bằng `df -h`. Nếu chứng chỉ chưa sẵn sàng, kiểm tra DNS, hai cổng 80/443 và log Caddy.

Để nâng cấp, chép bản mã nguồn mới rồi chạy lại `up -d --build --wait` với cùng thư mục, project Compose và tệp cấu hình. Bản beta lưu tệp xử lý tối đa một giờ. Giữ volume Redis khi nâng cấp để bảo toàn mã mời và phiên. Giữ volume Caddy để bảo toàn chứng chỉ.
