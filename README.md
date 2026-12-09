# Xưởng Tệp Backend

API Next.js, Redis, worker Office/video/PDF và hạ tầng Docker. Repo frontend được build thành image riêng.

## Chạy hai repo tại máy local

Từ thư mục backend, với hai checkout nằm cạnh nhau:

```sh
docker build -t file-tools-frontend:local ../file-tools-frontend
FILE_TOOLS_PORT=3180 docker compose -p xuong-tep-split-qa up -d --build --wait
```

Mở http://127.0.0.1:3180. Caddy chuyển trang đến frontend và /api đến backend. Để chạy riêng API và worker cho frontend dev:

```sh
docker compose -f compose.yaml -f compose.dev.yaml up -d --build api
```

API dev mặc định chỉ nghe tại 127.0.0.1:3179. Dữ liệu job và Redis nằm trên volume. PostgreSQL cho mã mời là bước riêng trong kế hoạch.

Kiểm tra hợp đồng hai checkout:

```sh
node contracts/v1/sync-frontend.mjs ../file-tools-frontend --check
```

Xem [OpenAPI v1](contracts/v1/openapi.yaml) và [kế hoạch](docs/frontend-backend-separation-plan.md).
