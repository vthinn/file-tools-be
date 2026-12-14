"""Local API test with approved MP4 fixture sources and synthetic Facebook aliases."""
import json
import os
import secrets
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from job_session import JobSession

base = os.environ.get("TEST_API_ORIGIN", "http://127.0.0.1:3180")
session = JobSession(base)
reel_sample = "https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4"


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


video_url = "https://www.facebook.com/watch/?v=1001"
reel_url = "https://www.facebook.com/reel/1002/"
share_video = "https://fb.watch/VideoQA1/"
share_reel = "https://www.facebook.com/share/r/ReelQA2/"

if os.environ.get("TEST_REELS_DISABLED") == "1":
    submit(reel_url, 422)
    assert complete(submit(share_reel))["errorCode"] == "SOURCE_BLOCKED"
    assert complete(submit(video_url))["state"] == "ready"
    assert complete(submit(reel_sample))["state"] == "ready"
    print("Reels và alias tương ứng bị tắt, Video và MP4 trực tiếp vẫn tải")
else:
    submit("https://www.facebook.com/groups/123/posts/456", 422)
    submit("https://www.facebook.com.example/reel/1002", 422)
    submit("http://www.facebook.com/reel/1002", 400)
    assert complete(submit("https://fb.watch/Unapproved/"))["errorCode"] == "ACCESS_REQUIRED"
    assert complete(submit("https://www.facebook.com/reel/1003/"))["errorCode"] == "SOURCE_BLOCKED"
    results = {}
    for url, key in [(video_url, "video"), (reel_url, "reel"), (share_video, "video"), (share_reel, "reel")]:
        # Each session has a shared hourly quota. Fresh independent sessions cover each fixture.
        session = JobSession(base)
        token = submit(url)
        done = complete(token)
        assert done["state"] == "ready", done
        assert isinstance(done["result"]["inputHadAudio"], bool), done
        if key == "video":
            assert done["result"]["inputHadAudio"], done
        code, mp4 = session.send("/api/video/result", token)
        assert code == 200 and mp4[4:8] == b"ftyp", (code, done)
        if key in results:
            assert mp4 == results[key], "The alias did not resolve to the canonical MP4"
        results[key] = mp4
    assert results["video"] != results["reel"]
    path = os.environ.get("TEST_MP4_OUTPUT_DIR")
    if path:
        for key, data in results.items():
            with open(os.path.join(path, key + ".mp4"), "wb") as output:
                output.write(data)
    print("Video, Reel và hai link chia sẻ trả đúng MP4. Đích cấm và link chưa duyệt bị chặn.")
