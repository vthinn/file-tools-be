"""Run against the isolated Sprint 1 stack with the two documented allowed hosts."""
import hashlib
import json
import os
import secrets
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from job_session import JobSession

base = os.environ.get("TEST_API_ORIGIN", "http://127.0.0.1:3180")
sample = "https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4"
a, b = JobSession(base), JobSession(base)


def send(session, token, path="/api/video", method="GET", url=None):
    headers = {"Cookie": session.cookie, "X-Job-Token": token}
    body = None
    if url is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps({"url": url}).encode()
    req = Request(base + path, body, headers, method=method)
    try:
        with urlopen(req, timeout=15) as reply:
            return reply.status, reply.read()
    except HTTPError as error:
        return error.code, error.read()


def create(token, url):
    return send(a, token, "/api/video?tool=download-link", "POST", url)


def terminal(token):
    for _ in range(60):
        code, data = send(a, token)
        assert code == 200, (code, data)
        status = json.loads(data)
        if status["state"] not in ("queued", "running"):
            return status
        time.sleep(0.25)
    raise AssertionError("Job did not finish")


for url, expected in [("http://localhost/test", 400), ("https://unapproved.example/test", 422)]:
    assert create(secrets.token_hex(32), url)[0] == expected

blocked = secrets.token_hex(32)
assert create(blocked, "https://localhost/test")[0] == 202
assert terminal(blocked).get("errorCode") == "SOURCE_BLOCKED"
print("Cú pháp, hostname và DNS bị chặn")

token = secrets.token_hex(32)
accepted = create(token, sample)
assert accepted[0] == 202, accepted
assert create(token, sample) == accepted
assert create(token, sample + "?different=1")[0] == 409
assert send(b, token)[0] == 404
assert send(b, token, method="DELETE")[0] == 404
assert send(b, token, "/api/video/result")[0] == 404
ready = terminal(token)
assert ready["state"] == "ready", ready
code, result = send(a, token, "/api/video/result")
assert code == 200 and result[4:8] == b"ftyp", (code, ready)
with urlopen(sample, timeout=15) as source:
    assert hashlib.sha256(result).digest() == hashlib.sha256(source.read()).digest()
print("MP4 tải được, SHA-256 khớp, quyền và token đúng")

if os.environ.get("TEST_VIDEO_LINK_EXPIRY") == "1":
    remaining = ready["expiresAt"] / 1000 - time.time()
    assert 0 < remaining < 60, remaining
    time.sleep(remaining + 1.1)
    assert send(a, token, "/api/video/result")[0] == 410
    print("Tệp đã hết hạn trả 410")
