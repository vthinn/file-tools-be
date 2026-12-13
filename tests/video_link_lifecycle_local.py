"""Run only against the isolated file-tools-link-qa Docker project."""
import json
import secrets
import subprocess
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from job_session import JobSession

session = JobSession("http://127.0.0.1:3180")
source = "https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4"
workers = ["file-tools-link-qa-video-download-worker-1", "file-tools-link-qa-media-worker-1"]


def submit(url, expected=202):
    token = secrets.token_hex(32)
    path = "/api/video?tool=download-link" if url else "/api/video?tool=youtube&videoId=A4njmFNlAfU"
    request = Request(session.base + path, json.dumps({"url": url}).encode() if url else None,
                      {"Cookie": session.cookie, "X-Job-Token": token, "Content-Type": "application/json"},
                      method="POST")
    try:
        with urlopen(request, timeout=10) as response:
            assert response.status == expected
    except HTTPError as error:
        assert error.code == expected, error.read()
        assert json.load(error)["errorCode"] == "QUOTA_ACTIVE_LIMIT"
    return token


def status(token):
    code, body = session.send("/api/video", token)
    assert code == 200, body
    return json.loads(body)


def wait_for(check):
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(0.1)
    raise AssertionError("State did not converge")


paused = []
try:
    for worker in workers:
        subprocess.run(["docker", "pause", worker], check=True, stdout=subprocess.DEVNULL)
        paused.append(worker)
    link = submit(source)
    youtube = submit(None)
    assert all(status(token)["state"] == "queued" for token in (link, youtube))
    submit(source, 429)
    assert session.send("/api/video", link, method="DELETE")[0] == 202
    assert status(link)["state"] == "cancelled"
    assert session.send("/api/video/result", link)[0] == 409
finally:
    if paused:
        subprocess.run(["docker", "unpause", *paused], check=True, stdout=subprocess.DEVNULL)

with urlopen(source, timeout=10) as file:
    sample = file.read()
wait_for(lambda: status(youtube).get("downloadedBytes", 0) > 0)
subprocess.run(["docker", "pause", workers[1]], check=True, stdout=subprocess.DEVNULL)
try:
    assert status(youtube)["state"] == "running"
    other = submit(source)
    wait_for(lambda: status(other)["state"] == "ready")
    assert status(youtube)["state"] == "running"
    assert session.send("/api/video", youtube, method="DELETE")[0] == 202
finally:
    subprocess.run(["docker", "unpause", workers[1]], check=True, stdout=subprocess.DEVNULL)

assert status(youtube)["state"] == "cancelled"
assert session.send("/api/video/result", youtube)[0] == 409
assert session.send("/api/video/result", other) == (200, sample)
print("Quota liên queue trả 429, queue MP4 tiến triển khi queue YouTube bị tạm dừng, hủy chờ và hủy đang chạy đều chặn tải")
