"""Generate an MP4 and check trim/compression through a running Compose stack."""

import json
import secrets
import subprocess
import sys
import time
from pathlib import Path
from job_session import JobSession


def media(tool, *args, payload=None):
    return subprocess.run(
        ["docker", "compose", "exec", "-T", "media-worker", tool, *args],
        input=payload, check=True, stdout=subprocess.PIPE, timeout=45,
    ).stdout


def fixture(seconds=4):
    return media(
        "sh", "-c",
        """dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT
ffmpeg "$@" -movflags +faststart "$dir/source.mp4" && cat "$dir/source.mp4" """,
        "fixture",
        "-v", "error",
        "-f", "lavfi", "-i", f"testsrc2=size=1440x810:rate=30:duration={seconds}",
        "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:duration={seconds}",
        "-vf", "drawbox=x=0:y=0:w=64:h=64:color=red:t=fill:enable='lt(t,2.2)',"
               "drawbox=x=0:y=0:w=64:h=64:color=blue:t=fill:enable='gte(t,2.2)*lt(t,2.234)',"
               "drawbox=x=0:y=0:w=64:h=64:color=lime:t=fill:enable='gte(t,2.234)'",
        "-c:v", "libx264", "-threads", "2", "-g", "120", "-sc_threshold", "0",
        "-preset", "veryfast", "-crf", "12", "-pix_fmt", "yuv420p", "-c:a", "aac",
    )


def request(session, token, route="", payload=None):
    return session.send("/api/video" + route, token, payload, "mau.mp4")


def wait_for_job(session, token, timeout=60):
    deadline = time.monotonic() + timeout
    states = []
    while time.monotonic() < deadline:
        code, raw = request(session, token)
        assert code == 200, raw
        status = json.loads(raw)
        state = status["state"]
        states.append(state)
        if state not in ("queued", "running"):
            return status, states
        time.sleep(0.2)
    raise AssertionError(f"Job stalled: {states}")


def run(session, source, params):
    token = secrets.token_hex(32)
    accepted = request(session, token, params, source)
    assert accepted[0] == 202, accepted
    assert request(session, token, params, b"duplicate") == accepted
    status, states = wait_for_job(session, token)
    assert status["state"] == "ready", (status, states)
    assert request(session, secrets.token_hex(32), "/result")[0] == 404
    code, output = request(session, token, "/result")
    assert code == 200 and output[4:8] == b"ftyp", (code, output[:100])
    assert status["result"] == {"inputBytes": len(source), "outputBytes": len(output)}
    return output


def probe(output):
    raw = media("ffprobe", "-v", "error", "-show_streams", "-of", "json", "-i", "pipe:0", payload=output)
    return {stream["codec_type"]: stream for stream in json.loads(raw)["streams"]}


def verify(output, dimensions, length):
    streams = probe(output)
    video, audio = streams["video"], streams["audio"]
    assert video["codec_name"] == "h264" and audio["codec_name"] == "aac"
    assert (video["width"], video["height"]) == dimensions
    assert abs(float(video["duration"]) - length) <= 1 / 30 + 1e-4, video
    assert abs(float(audio["duration"]) - length) <= 0.08, audio
    assert abs(float(video["start_time"]) - float(audio["start_time"])) <= 1 / 30


def main(base, artifact_dir=None):
    session = JobSession(base)
    source = fixture()
    code, body = request(session, secrets.token_hex(32), "?tool=trim&start=3&end=1", b"ignored")
    assert code == 400, body
    code, body = request(session, secrets.token_hex(32), "?tool=compress&preset=quality", b"fake mp4")
    assert code == 422, body
    token = secrets.token_hex(32)
    code, body = request(session, token, "?tool=trim&start=2&end=5", source)
    assert code == 202, body
    failed, _ = wait_for_job(session, token)
    assert failed["state"] == "failed" and "thời lượng" in failed["error"], failed

    cut = run(session, source, "?tool=trim&start=2.2&end=3.4")
    verify(cut, (1440, 810), 1.2)
    frame = media("ffmpeg", "-v", "error", "-i", "pipe:0", "-frames:v", "1",
                  "-vf", "crop=16:16:8:8,scale=1:1", "-pix_fmt", "rgb24",
                  "-threads", "1", "-f", "rawvideo", "pipe:1", payload=cut)
    red, green, blue = frame
    assert blue > 180 and red < 50 and green < 50, (red, green, blue)
    print("PASS trim: 2.2–3.4 s, first frame after the selected cut, H.264/AAC timings.")

    quality = run(session, source, "?tool=compress&preset=quality")
    small = run(session, source, "?tool=compress&preset=small")
    duration = float(probe(source)["video"]["duration"])
    verify(quality, (1440, 810), duration)
    verify(small, (1280, 720), duration)
    assert len(small) < len(quality) < len(source), (len(source), len(quality), len(small))
    print(f"PASS compress: input {len(source):,} bytes, quality {len(quality):,}, small {len(small):,}.")
    print("PASS invalid ranges, fake MP4, deduplicated requests and protected output.")

    if artifact_dir:
        directory = Path(artifact_dir)
        directory.mkdir(parents=True, exist_ok=True)
        for name, payload in [("nguon", source), ("da-cat", cut), ("giu-chat-luong", quality), ("tep-nho-hon", small)]:
            (directory / (name + ".mp4")).write_bytes(payload)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:3000",
         sys.argv[2] if len(sys.argv) > 2 else None)
