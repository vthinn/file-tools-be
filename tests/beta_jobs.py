"""Exercise quotas, cross-worker concurrency, cancellation, and real deletion in QA Compose."""

import hashlib
import json
import os
import secrets
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from job_session import JobSession
from video_mp4 import fixture
from word_to_pdf import make_fixture, verify_pdf

VIDEO = "/api/video?tool=compress&preset=quality"
WORD = "/api/word"
QUEUES = """
const { Queue } = require('bullmq');
const Redis = require('ioredis');
(async () => {
  const conn = new Redis(process.env.REDIS_URL);
  const queues = ['word-to-pdf', 'video-mp4'].map(name => new Queue(name, {connection: conn}));
  try { await Promise.all(queues.map(queue => queue[process.argv[1]]())); }
  finally { await Promise.all(queues.map(queue => queue.close())); conn.disconnect(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
"""


def compose(*args, check=True):
    return subprocess.run(["docker", "compose", "exec", "-T", *args], check=check, timeout=15)


def until(check, seconds=20):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = check()
        if value:
            return value
        time.sleep(0.1)
    raise AssertionError(f"Timed out: {check.__name__}")


def status(session, kind, token):
    code, body = session.send("/api/" + kind, token)
    assert code == 200, (code, body)
    return json.loads(body)


def wait_state(session, kind, token, state):
    def reached():
        current = status(session, kind, token)
        if current["state"] == state:
            return current
        assert current["state"] not in ("failed", "expired", "cancelled"), current
        return None
    return until(reached)


def token():
    return secrets.token_hex(32)


def upload(session, kind, key, content):
    return session.send(WORD if kind == "word" else VIDEO, key, content,
                        "beta.docx" if kind == "word" else "beta.mp4")


def storage(kind, key):
    identifier = hashlib.sha256(key.encode()).hexdigest()
    if kind == "video":
        return "media-worker", "/data/media/" + identifier
    return "word-worker", "/data/jobs/" + identifier


def check_quota(base, doc, video):
    session, other = JobSession(base), JobSession(base)
    video_key, other_key = token(), token()
    compose("media-worker", "node", "-e", QUEUES, "pause")
    try:
        accepted = upload(session, "video", video_key, video)
        assert accepted[0] == 202, accepted
        keys = [token() for _ in range(6)]
        with ThreadPoolExecutor(max_workers=len(keys)) as pool:
            results = list(pool.map(lambda key: upload(session, "word", key, doc), keys))
        assert sorted(code for code, _ in results) == [202, 429, 429, 429, 429, 429], results
        word_key = next(key for key, (code, _) in zip(keys, results) if code == 202)
        assert upload(session, "video", video_key, b"duplicate") == accepted
        assert upload(other, "word", other_key, doc)[0] == 202
        assert other.send("/api/video", video_key)[0] == 404
        assert other.send("/api/video/result", video_key)[0] == 404
        assert other.send("/api/video", video_key, method="DELETE")[0] == 404
    finally:
        compose("media-worker", "node", "-e", QUEUES, "resume")
    wait_state(session, "word", word_key, "ready")
    wait_state(session, "video", video_key, "ready")
    wait_state(other, "word", other_key, "ready")
    new_key = token()
    assert upload(session, "word", new_key, doc)[0] == 202
    wait_state(session, "word", new_key, "ready")

    rate = JobSession(base)
    for _ in range(12):
        assert upload(rate, "word", token(), b"fake")[0] == 422
    code, body = upload(rate, "video", token(), b"fake")
    assert code == 429 and "12" in json.loads(body)["error"], (code, body)
    print("PASS quota: Word and video share two slots; six simultaneous Word requests accept one; dedupe, session isolation, slot reuse and 12/hour.")


def check_cancel_and_overlap(base, doc, video):
    session = JobSession(base)
    key, word_key = token(), token()
    assert upload(session, "video", key, video)[0] == 202

    def encoding():
        current = status(session, "video", key)
        assert current["state"] in ("queued", "running"), current
        return current["state"] == "running" and current.get("progress", 0) > 0

    until(encoding)
    assert upload(session, "word", word_key, doc)[0] == 202
    wait_state(session, "word", word_key, "running")
    assert status(session, "video", key)["state"] == "running"
    code, body = session.send("/api/video", key, method="DELETE")
    assert code == 202, (code, body)
    assert status(session, "video", key)["state"] == "cancelled"
    assert session.send("/api/video/result", key)[0] == 409
    service, directory = storage("video", key)

    def partial_output_removed():
        return compose(service, "sh", "-c", 'test -d "$1" || exit 1; set -- "$1"/attempt-*; test ! -e "$1"',
                       "cleanup", directory, check=False).returncode == 0

    until(partial_output_removed)
    wait_state(session, "word", word_key, "ready")
    code, pdf = session.send("/api/word/result", word_key)
    assert code == 200, pdf[:100]
    verify_pdf(pdf)
    print("PASS cancellation: FFmpeg was encoding; result is unavailable and partial output removed; overlapping Word job finished.")


def check_expiry(base, doc, video):
    session = JobSession(base)
    with ThreadPoolExecutor(max_workers=2) as pool:
        keys = {kind: token() for kind in ("word", "video")}
        requests = {kind: pool.submit(upload, session, kind, key, doc if kind == "word" else video)
                    for kind, key in keys.items()}
        for future in requests.values():
            assert future.result()[0] == 202

    expiry = {}
    for kind, key in keys.items():
        expiry[kind] = wait_state(session, kind, key, "ready")["expiresAt"]
        assert session.send(f"/api/{kind}/result", key)[0] == 200
        service, directory = storage(kind, key)
        assert compose(service, "test", "-d", directory).returncode == 0

    remaining = max(expiry.values()) / 1000 - time.time()
    assert remaining < 30, "This test needs an isolated stack with JOB_TTL_SECONDS=15."
    time.sleep(max(remaining, 0) + 0.2)
    for kind, key in keys.items():
        assert status(session, kind, key)["state"] == "expired"
        assert session.send(f"/api/{kind}/result", key)[0] == 410
        service, directory = storage(kind, key)
        until(lambda: compose(service, "test", "!", "-e", directory, check=False).returncode == 0, 8)
    print("PASS expiry: Word and MP4 returned 410 and both input/output directories were removed by the janitor.")


def main(base):
    assert os.environ.get("COMPOSE_PROJECT_NAME", "").startswith("xuong-tep-beta-qa"), "Use a separate QA stack."
    assert os.environ.get("JOB_TTL_SECONDS") == "15", "Use the README QA settings."
    doc, video = make_fixture(), fixture()
    check_quota(base, doc, video)
    check_cancel_and_overlap(base, doc, fixture(28))
    check_expiry(base, doc, video)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:3172")
