"""Verify AAC track selection, output codec and private audio download."""
import array
import json
import secrets
import sys
from pathlib import Path

from job_session import JobSession
from video_mp4 import media, probe, request, wait_for_job


def source(disposition="default", seconds=3):
    return media(
        "sh", "-c",
        'dir=$(mktemp -d); trap \'rm -rf "$dir"\' EXIT; '
        'ffmpeg -v error -f lavfi -i "color=s=320x240:r=24:d=$2" '
        '-f lavfi -i "sine=frequency=400:sample_rate=48000:duration=$2" '
        '-f lavfi -i "sine=frequency=900:sample_rate=48000:duration=$2" '
        '-map 0:v -map 1:a -map 2:a -disposition:a:0 0 -disposition:a:1 "$1" '
        '-c:v libx264 -threads 2 -c:a aac -ac 2 -movflags +faststart "$dir/source.mp4" && cat "$dir/source.mp4"',
        "fixture", disposition, str(seconds),
    )


def check(base, payload, extension, expected_frequency):
    session, key = JobSession(base), secrets.token_hex(32)
    query = "?tool=extract-audio&format=" + extension
    code, raw = request(session, key, query, payload)
    assert code == 202, (code, raw)
    assert request(session, key, query, b"retry") == (202, raw)
    other = "mp3" if extension == "wav" else "wav"
    assert request(session, key, "?tool=extract-audio&format=" + other, b"retry")[0] == 409
    state, _ = wait_for_job(session, key)
    assert state["state"] == "ready", state
    assert request(JobSession(base), key, "/result")[0] == 404
    code, audio = request(session, key, "/result")
    assert code == 200 and len(audio) == state["result"]["outputBytes"]
    info = json.loads(media("ffprobe", "-v", "error", "-show_streams", "-of", "json", "-i", "pipe:0", payload=audio))
    stream, = info["streams"]
    assert stream["codec_type"] == "audio" and stream["channels"] == 2, stream
    assert stream["codec_name"] == ("mp3" if extension == "mp3" else "pcm_s16le")
    if extension == "wav":
        assert stream["sample_rate"] == "48000" and len(audio) <= 120_000_000
    decoded = array.array("h", media(
        "ffmpeg", "-v", "error", "-i", "pipe:0", "-ar", "8000", "-ac", "1", "-f", "s16le", "pipe:1", payload=audio,
    ))
    assert abs(len(decoded) / 8000 - 3) <= (0.15 if extension == "mp3" else 0.05)
    for offset in (0.2, 1.4, 2.6):
        samples = decoded[int(offset * 8000):int((offset + 0.2) * 8000)]
        frequency = sum(a < 0 <= b for a, b in zip(samples, samples[1:])) * 5
        assert abs(frequency - expected_frequency) <= 10, (extension, frequency, expected_frequency)
    print(f"PASS {extension}: {expected_frequency} Hz, {len(audio)} bytes, private download", flush=True)


def verify_edge_cases(base):
    session = JobSession(base)
    query = "?tool=extract-audio&format=wav"
    assert request(session, secrets.token_hex(32), query, b"fake mp4")[0] == 422
    for label, audio_args, expected_error in [
        ("missing", ["-an"], "không có track"),
        ("wrong-codec", ["-c:a", "libmp3lame"], "AAC mono hoặc stereo"),
        ("silent", ["-c:a", "aac"], None),
    ]:
        payload = media(
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=320x240:d=1",
            "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", "1", "-c:v", "libx264",
            *audio_args, "-movflags", "frag_keyframe+empty_moov", "-f", "mp4", "pipe:1",
        )
        key = secrets.token_hex(32)
        assert request(session, key, query, payload)[0] == 202
        state, _ = wait_for_job(session, key)
        if expected_error:
            assert state["state"] == "failed" and expected_error in state["error"], (label, state)
            assert request(session, key, "/result")[0] == 409
        else:
            assert state["state"] == "ready", (label, state)
            code, output = request(session, key, "/result")
            assert code == 200
            decoded = array.array("h", media("ffmpeg", "-v", "error", "-i", "pipe:0", "-f", "s16le", "pipe:1", payload=output))
            seconds = float(probe(payload)["audio"]["duration"])
            assert abs(len(decoded) / 48000 - seconds) <= 0.05 and max(map(abs, decoded)) <= 1
    print("PASS invalid file, missing/unsupported track and silent mono AAC")


def main(base, directory):
    session = JobSession(base)
    assert request(session, secrets.token_hex(32), "?tool=extract-audio&format=flac", b"x")[0] == 400
    assert request(session, secrets.token_hex(32), "?tool=extract-audio&format=wav&format=mp3", b"x")[0] == 400
    loud = source()
    no_default = source("0")
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "two-tracks.mp4").write_bytes(loud)
    for extension in ("mp3", "wav"):
        check(base, loud, extension, 900)
        check(base, no_default, extension, 400)
    verify_edge_cases(base)


if __name__ == "__main__":
    directory = Path(sys.argv[2])
    if '--benchmark-fixture' in sys.argv[3:]:
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "long.mp4").write_bytes(source(seconds=595))
    else:
        main(sys.argv[1], directory)
