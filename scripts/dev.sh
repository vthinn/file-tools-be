#!/bin/sh
set -eu
cd "$(dirname "$0")/.."

if [ ! -f .env ]; then
  cp .env.example .env
fi

# Read only the mode, using Compose's resolved configuration.
mode=$(docker compose --env-file .env -f compose.yaml -f compose.dev.yaml config --format json api |
  node -p 'JSON.parse(require("fs").readFileSync(0,"utf8")).services.api.environment.SUBTITLE_TRANSLATION_MODE')
override=
if [ "$mode" = async ]; then
  override="-f compose.linguakit.yaml"
fi

compose() {
  docker compose --env-file .env -p file-tools-manual \
    -f compose.yaml -f compose.dev.yaml \
    $override --profile scan-xlsx --profile editable-pptx "$@"
}

if compose config --format json api | node -e '
  const { services } = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
  process.exit(services.api.environment.VIDEO_SUBTITLES_ENABLED === "1" ? 0 : 1);
'; then
  compose build api subtitle-worker
  set -- subtitle-worker "$@"
fi
compose up -d --wait api scan-xlsx-worker editable-pptx-worker video-download-worker "$@"
printf '\nĐang theo dõi log API. Nhấn Ctrl+C để thoát xem log. Docker vẫn chạy nền.\n'
compose logs --follow --tail 50 api
