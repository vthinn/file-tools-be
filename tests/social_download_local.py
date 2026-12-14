"""Run against the local Docker stack with automatic extraction enabled."""
import json
import os
import secrets
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.request import Request, urlopen

from job_session import JobSession


def check(url):
    base = os.environ.get("TEST_API_ORIGIN", "http://127.0.0.1:3179")
    session = JobSession(base)
    token = secrets.token_hex(32)
    request = Request(
        base + "/api/video?tool=download-link", json.dumps({"url": url}).encode(),
        {"Content-Type": "application/json", "X-Job-Token": token, "Cookie": session.cookie},
    )
    with urlopen(request, timeout=15) as response:
        assert response.status == 202
    deadline = time.monotonic() + 310
    while time.monotonic() < deadline:
        code, data = session.send("/api/video", token)
        assert code == 200, (code, data)
        status = json.loads(data)
        if status["state"] not in ("queued", "running"):
            break
        time.sleep(0.5)
    assert status["state"] == "ready", status
    code, mp4 = session.send("/api/video/result", token)
    assert code == 200 and mp4[4:8] == b"ftyp"
    worker = os.environ.get("TEST_VIDEO_WORKER", "file-tools-manual-video-download-worker-1")
    probe = subprocess.run(["docker", "exec", "-i", worker, "sh", "-ec", """
        file=$(mktemp)
        trap 'rm -f "$file"' EXIT
        cat > "$file"
        ffprobe -v error -show_streams -show_format -of json "$file"
        ffmpeg -v error -xerror -i "$file" -map 0:v:0 -map 0:a:0 -f null -
    """], input=mp4, stdout=subprocess.PIPE, check=True)
    info = json.loads(probe.stdout)
    assert any(s["codec_type"] == "video" and s["codec_name"] == "h264" for s in info["streams"]), info
    assert any(s["codec_type"] == "audio" and s["codec_name"] == "aac" for s in info["streams"]), info
    print(url, len(mp4), info["format"]["duration"], "H.264 + AAC decoded", flush=True)


if __name__ == "__main__":
    import sys

    for link in sys.argv[1:]:
        check(link)
