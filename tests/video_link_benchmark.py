"""Measure job stages through the isolated local API. See Sprint 4 notes."""
import json
import os
import secrets
import statistics
import time
from urllib.request import Request, urlopen

from job_session import JobSession

base = os.environ.get("TEST_API_ORIGIN", "http://127.0.0.1:3180")
samples = {
    "direct": "https://media.w3.org/2010/05/sintel/trailer.mp4",
    "facebook": "https://fb.watch/VideoQA1/",
    "tiktok": "https://vm.tiktok.com/Fixture01/",
    "youtube": None,
}


def measure(source):
    session = JobSession(base)
    token = secrets.token_hex(32)
    path = "/api/video?tool=download-link" if source else "/api/video?tool=youtube&videoId=A4njmFNlAfU"
    headers = {"Cookie": session.cookie, "X-Job-Token": token, "Content-Type": "application/json"}
    start = time.monotonic()
    body = json.dumps({"url": source}).encode() if source else None
    with urlopen(Request(base + path, body, headers, method="POST"), timeout=10) as response:
        assert response.status == 202
    first = None
    while time.monotonic() - start < 100:
        code, response = session.send("/api/video", token)
        assert code == 200
        status = json.loads(response)
        elapsed = time.monotonic() - start
        if first is None and status.get("downloadedBytes", 0) > 0:
            first = elapsed
        if status["state"] == "ready":
            transfer = time.monotonic()
            request = Request(base + "/api/video/result", headers=headers)
            with urlopen(request, timeout=35) as file:
                size = sum(len(chunk) for chunk in iter(lambda: file.read(1024 * 1024), b""))
            assert size == status["result"]["outputBytes"]
            return {"ready_s": round(elapsed, 3), "first_observed_byte_s": None if first is None else round(first, 3),
                    "transfer_s": round(time.monotonic() - transfer, 3), "bytes": size}
        assert status["state"] in ("queued", "running"), status
        time.sleep(0.1)
    raise AssertionError("Benchmark timeout")


if __name__ == "__main__":
    for name, source in samples.items():
        measurements = [measure(source) for _ in range(int(os.environ.get("BENCH_RUNS", "3")))]
        print(name, json.dumps({"runs": measurements, "median_ready_s":
                                statistics.median(run["ready_s"] for run in measurements)}), flush=True)
