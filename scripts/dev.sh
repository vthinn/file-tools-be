#!/bin/sh
set -eu
cd "$(dirname "$0")/.."

if [ ! -f .env ]; then
  cp .env.example .env
fi

compose() {
  docker compose --env-file .env -p file-tools-manual \
    -f compose.yaml -f compose.dev.yaml \
    --profile scan-xlsx --profile editable-pptx "$@"
}

compose up -d --wait api scan-xlsx-worker editable-pptx-worker video-download-worker "$@"
printf '\nĐang theo dõi log API. Nhấn Ctrl+C để thoát xem log. Docker vẫn chạy nền.\n'
compose logs --follow --tail 50 api
