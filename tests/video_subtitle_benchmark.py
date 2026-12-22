"""Measure two concurrent subtitle submissions against a local MediaKit API.

Use an MKV with one sufficiently long English text track. Generated outputs and
job tokens are kept out of logs. Use a fresh local stack or session.
"""
import concurrent.futures
import http.cookiejar
import json
import pathlib
import secrets
import sys
import time
import urllib.request


def run(origin, sample):
    cookie_jar = http.cookiejar.CookieJar()
    client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookie_jar))

    def request(path, *, method="GET", data=None, headers=None):
        return client.open(
            urllib.request.Request(origin + path, data=data, headers=headers or {}, method=method),
            timeout=60,
        )

    with request("/api/session", method="POST", data=b""):
        pass

    def measure(_):
        start = time.monotonic()
        auth = {"X-Job-Token": secrets.token_hex(32)}
        with request("/api/video?tool=subtitles&target_language=vi", method="POST", data=sample,
                     headers={**auth, "Content-Type": "application/octet-stream", "X-File-Name": "benchmark.mkv"}) as reply:
            expiry = json.load(reply)["expiresAt"]
        timestamps = {}
        previous = None
        while time.time() * 1000 < expiry:
            with request("/api/video", headers=auth) as reply:
                status = json.load(reply)
            state = status["state"]
            phase = status.get("stage") if state == "running" else state
            if phase != previous:
                timestamps.setdefault(phase, round(time.monotonic() - start, 2))
                previous = phase
            if state == "needs_input" and status["input"]["kind"] == "source_language":
                with request("/api/video/continue", method="POST",
                             data=json.dumps({"revision": status["revision"], "sourceLanguage": "en"}).encode(),
                             headers={**auth, "Content-Type": "application/json"}):
                    pass
            elif state == "ready":
                return {"seconds": round(time.monotonic() - start, 2),
                        "outputBytes": status["result"]["outputBytes"], "phaseStarts": timestamps}
            elif state in {"failed", "stopped", "cancelled", "expired", "needs_input"}:
                raise RuntimeError(status.get("errorCode") or status.get("reasonCode") or state)
            time.sleep(1)
        raise RuntimeError("Job expired before result")

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        for result in pool.map(measure, range(2)):
            print(json.dumps(result), flush=True)


if __name__ == "__main__":
    run(sys.argv[1].rstrip("/"), pathlib.Path(sys.argv[2]).read_bytes())
