"""Run video job lifecycle and streamed-input checks against an isolated short-TTL stack."""

import http.client
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

from beta_jobs import (QUEUES, check_cancel_and_overlap, check_expiry, check_quota,
                       compose, fixture, make_fixture, status, token, until, upload, wait_state)
from video_benchmark import submit
from video_mp4 import media
from job_session import JobSession


def check_queued_cancel(base, video):
    session, key = JobSession(base), token()
    compose("media-worker", "node", "-e", QUEUES, "pause")
    try:
        assert upload(session, "video", key, video)[0] == 202
        assert status(session, "video", key)["state"] == "queued"
        assert session.send("/api/video", key, method="DELETE")[0] == 202
        assert status(session, "video", key)["state"] == "cancelled"
        assert session.send("/api/video/result", key)[0] == 409
    finally:
        compose("media-worker", "node", "-e", QUEUES, "resume")
    print("PASS queued cancellation")


def check_stream_limit(base, video):
    session = JobSession(base)
    assert upload(session, "video", token(), b"")[0] == 422
    address = urlsplit(base)
    connection = http.client.HTTPConnection(address.hostname, address.port, timeout=30)
    key = token()

    def chunks():
        yield video
        block = bytes(1_000_000)
        for _ in range(251):
            yield block

    try:
        connection.request("POST", "/api/video?tool=mute", body=chunks(), headers={
            "Cookie": session.cookie,
            "X-Job-Token": key,
            "X-File-Name": "chunked.mp4",
            "Content-Type": "application/octet-stream",
        }, encode_chunked=True)
        response = connection.getresponse()
        assert response.status == 413, (response.status, response.read())
        response.read()
    finally:
        connection.close()
    assert session.send("/api/video", key)[0] == 404
    print("PASS empty MP4 and streamed upload over 250 MB without Content-Length")


def check_clip_limits(base, fixtures):
    session = JobSession(base)
    short = fixtures / 'mp4' / 'nguon.mp4'
    near = fixtures / 'near.mp4'
    clip = fixtures / 'merge' / 'a.mp4'
    key = token()
    assert submit(session, 'tool=merge', key, [clip] * 5)[0] == 202
    wait_state(session, "video", key, "ready")
    assert submit(session, 'tool=merge', token(), [clip] * 6)[0] == 400
    key = token()
    assert submit(session, 'tool=merge', key, [near, short, short])[0] == 202
    failed = wait_state(session, "video", key, "failed")
    assert "Tổng thời lượng ghép vượt quá 10 phút" in failed["error"], failed

    unsupported = media("ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=320x240:d=1",
                        "-c:v", "mpeg4", "-movflags", "frag_keyframe+empty_moov", "-f", "mp4", "pipe:1")
    for invalid in (unsupported, short.read_bytes()[:24]):
        key = token()
        assert upload(session, "video", key, invalid)[0] == 202
        failed = wait_state(session, "video", key, "failed")
        assert "Không đọc được MP4" in failed["error"], failed
    print("PASS merge clip count and total duration; unsupported codec and corrupt MP4 rejected")


def check_video_concurrency(base, doc, video, short):
    session, primary, office = JobSession(base), token(), token()
    assert upload(session, "video", primary, video)[0] == 202
    until(lambda: status(session, "video", primary).get("progress", 0) > 0)
    assert upload(session, "word", office, doc)[0] == 202
    wait_state(session, "word", office, "ready")
    assert status(session, "video", primary)["state"] == "running"

    candidates = [token(), token()]
    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = list(pool.map(lambda key: upload(session, "video", key, short)[0], candidates))
    assert sorted(codes) == [202, 429], codes
    queued = candidates[codes.index(202)]
    assert status(session, "video", queued)["state"] == "queued"
    assert session.send("/api/video", primary, method="DELETE")[0] == 202
    wait_state(session, "video", queued, "ready")
    print("PASS Word finished during FFmpeg; one video running, one queued and third blocked")


def check_cancel_finish(base, video):
    session = JobSession(base)
    for _ in range(4):
        key = token()
        assert upload(session, "video", key, video)[0] == 202

        def late_progress():
            current = status(session, "video", key)
            return current["state"] == "ready" or current.get("progress", 0) >= 90

        until(late_progress)
        code, body = session.send("/api/video", key, method="DELETE")
        assert code in (202, 409), (code, body)
        expected = "cancelled" if code == 202 else "ready"
        assert status(session, "video", key)["state"] == expected
        assert session.send("/api/video/result", key)[0] == (409 if code == 202 else 200)
    print("PASS late cancellation agrees with final state and download")


def main(base, fixtures):
    assert os.environ.get("COMPOSE_PROJECT_NAME", "").startswith("mediakit-vid09"), "Use a separate QA stack."
    doc, video = make_fixture(), fixture()
    check_quota(base, doc, video)
    check_queued_cancel(base, video)
    longer = fixture(28)
    check_cancel_and_overlap(base, doc, longer)
    check_video_concurrency(base, doc, longer, (fixtures / 'merge' / 'a.mp4').read_bytes())
    check_expiry(base, doc, video)
    check_stream_limit(base, video)
    check_clip_limits(base, fixtures)
    check_cancel_finish(base, video)


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
