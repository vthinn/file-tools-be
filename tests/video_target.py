"""Check full-length target-size MP4 downloads through local Compose."""
import json
import secrets
import sys
import time
from pathlib import Path

from job_session import JobSession
from video_mp4 import fixture, media, probe, request, wait_for_job


def check(base, source, target):
    started = time.monotonic()
    session, key = JobSession(base), secrets.token_hex(32)
    query = f"?tool=compress&preset=target&targetBytes={target}"
    code, accepted = request(session, key, query, source)
    assert code == 202, (code, accepted)
    assert request(session, key, query, b"retry") == (202, accepted)
    assert request(session, key, query + "&targetBytes=1000000", b"retry")[0] == 400
    different = 2_000_000 if target == 1_000_000 else 1_000_000
    assert request(session, key, query.replace(str(target), str(different)), b"retry")[0] == 409
    assert request(JobSession(base), key, "/result")[0] == 404
    status, _ = wait_for_job(session, key, timeout=330)
    assert status["state"] == "ready", status
    code, output = request(session, key, "/result")
    assert code == 200 and len(output) <= target, (code, len(output), target)
    assert status["result"]["outputBytes"] == len(output)
    original, result = probe(source), probe(output)
    assert result["video"]["codec_name"] == "h264"
    assert ("audio" in original) == ("audio" in result)
    assert abs(float(original["video"]["duration"]) - float(result["video"]["duration"])) <= 0.1
    print(f"PASS {len(source)} → {len(output)} bytes (max {target}), {result['video']['duration']} s of video, {time.monotonic() - started:.2f} s local", flush=True)
    return output


if __name__ == "__main__":
    base = sys.argv[1]
    if len(sys.argv) > 2:
        check(base, Path(sys.argv[2]).read_bytes(), int(sys.argv[3]))
    else:
        source = fixture()
        for target in (1_000_000, 2_000_000):
            check(base, source, target)
        session, key = JobSession(base), secrets.token_hex(32)
        assert request(session, key, "?tool=compress&preset=target&targetBytes=25000000", source)[0] == 422
        assert request(session, key, "/result")[0] == 404
        rotated = media(
            "sh", "-c", 'dir=$(mktemp -d); trap \'rm -rf "$dir"\' EXIT; '
            'cat > "$dir/source.mp4"; ffmpeg -v error -i "$dir/source.mp4" -map 0:v -c copy '
            '-metadata:s:v rotate=90 -movflags +faststart "$dir/rotated.mp4" && cat "$dir/rotated.mp4"',
            payload=source,
        )
        output = probe(check(base, rotated, 1_000_000))["video"]
        assert output["width"] < output["height"]
        assert not any(side.get("rotation") for side in output.get("side_data_list", []))
        print("PASS already-small upload and silent portrait with rotation metadata")
