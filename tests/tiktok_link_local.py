"""Local API test with approved MP4 fixture sources and synthetic TikTok aliases."""
import json
import os
import secrets
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from job_session import JobSession

base = os.environ.get("TEST_API_ORIGIN", "http://127.0.0.1:3180")
session = JobSession(base)


def submit(link, expected=202):
    token = secrets.token_hex(32)
    request = Request(
        base + "/api/video?tool=download-link", json.dumps({"url": link}).encode(),
        {"Content-Type": "application/json", "X-Job-Token": token, "Cookie": session.cookie},
    )
    try:
        with urlopen(request, timeout=10) as reply:
            assert reply.status == expected
    except HTTPError as error:
        assert error.code == expected, (error.code, error.read())
    return token


def complete(token):
    for _ in range(80):
        code, data = session.send("/api/video", token)
        assert code == 200, (code, data)
        status = json.loads(data)
        if status["state"] not in ("queued", "running"):
            return status
        time.sleep(0.25)
    raise AssertionError("Timed out")


standard_one = "https://www.tiktok.com/@fixture.one/video/1001"
standard_two = "https://www.tiktok.com/@fixture.two/video/1002"
short_one = "https://vm.tiktok.com/Fixture01/"
short_two = "https://vt.tiktok.com/Fixture02/"

for invalid in ["https://www.tiktok.com/@fixture.one", "https://www.tiktok.com/@fixture.one/live",
                "https://www.tiktok.com/@fixture.one/photo/1001", "https://tiktok.com.invalid/@fixture.one/video/1001"]:
    submit(invalid, 422)
submit("http://vm.tiktok.com/Fixture01/", 400)
assert complete(submit("https://vt.tiktok.com/Unregistered/"))["errorCode"] == "ACCESS_REQUIRED"
assert complete(submit("https://www.tiktok.com/@fixture.one/video/1003"))["errorCode"] == "SOURCE_BLOCKED"

files = []
for canonical, short in [(standard_one, short_one), (standard_two, short_two)]:
    session = JobSession(base)
    pair = []
    for link in [canonical, short]:
        token = submit(link)
        status = complete(token)
        assert status["state"] == "ready" and status["result"]["inputHadAudio"], status
        code, mp4 = session.send("/api/video/result", token)
        assert code == 200 and mp4[4:8] == b"ftyp"
        pair.append(mp4)
    assert pair[0] == pair[1], "Short link resolved to the wrong file"
    files.append(pair[0])
assert files[0] != files[1], "Both IDs resolved to the same file"
print("Hai cặp link chuẩn/ngắn trả hai MP4 đúng nguồn, đích cấm bị chặn")
