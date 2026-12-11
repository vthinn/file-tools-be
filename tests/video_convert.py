"""Verify conversion and ownership against the local FFmpeg worker."""
import json
import secrets
import sys
from pathlib import Path
from job_session import JobSession
from video_mp4 import media, request, wait_for_job

FORMATS = {
    "mov": ("libx264", "aac"),
    "avi": ("mpeg4", "libmp3lame"),
    "mkv": ("libx264", "libopus"),
    "webm": ("libvpx-vp9", "libopus"),
}

def main(base, directory):
    directory.mkdir(parents=True, exist_ok=True)
    for suffix, (video, audio) in FORMATS.items():
        name = f"fixture.{suffix}"
        data = media("sh", "-c", 'dir=$(mktemp -d); trap \'rm -rf "$dir"\' EXIT; '
                     'ffmpeg -v error -f lavfi -i testsrc2=size=320x240:rate=24:duration=2 '
                     '-f lavfi -i sine=frequency=600:duration=2 -threads 2 '
                     '-c:v "$1" -c:a "$2" "$dir/$3" && cat "$dir/$3"',
                     "fixture", video, audio, name)
        (directory / name).write_bytes(data)
    for suffix in FORMATS:
        name = f"fixture.{suffix}"
        session, stranger, key = JobSession(base), JobSession(base), secrets.token_hex(32)
        code, response = session.send("/api/video?tool=convert-mp4", key, (directory / name).read_bytes(), name)
        assert code == 202, (name, code, response)
        status, _ = wait_for_job(session, key)
        assert status["state"] == "ready", (name, status)
        assert request(stranger, key, "/result")[0] == 404
        code, output = request(session, key, "/result")
        assert code == 200 and output[4:8] == b"ftyp"
        info = json.loads(media("ffprobe", "-v", "error", "-show_streams", "-of", "json", "pipe:0", payload=output))
        video, audio = info["streams"]
        assert (video["codec_name"], video["pix_fmt"], video["width"], video["height"]) == ("h264", "yuv420p", 320, 240)
        assert audio["codec_name"] == "aac" and abs(float(video["duration"]) - 2) <= .1
        print(f"PASS {suffix} → H.264/AAC MP4, 320×240, 2s, private download", flush=True)

    session, key = JobSession(base), secrets.token_hex(32)
    assert session.send("/api/video?tool=convert-mp4", secrets.token_hex(32), b"invalid video bytes", "fake.avi")[0] == 422
    assert session.send("/api/video?tool=convert-mp4", secrets.token_hex(32), (directory / "fixture.mov").read_bytes(), "fake.avi")[0] == 422
    silent = media("sh", "-c", 'dir=$(mktemp -d); trap \'rm -rf "$dir"\' EXIT; '
                   'ffmpeg -v error -f lavfi -i testsrc2=size=320x240:rate=24:duration=2 '
                   '-c:v libx264 -threads 2 "$dir/silent.mov" && '
                   'ffmpeg -v error -i "$dir/silent.mov" -c copy -metadata:s:v rotate=90 "$dir/rotated.mov" '
                   '&& cat "$dir/rotated.mov"')
    query = "/api/video?tool=convert-mp4"
    assert session.send(query, key, silent, "rotated.mov")[0] == 202
    assert session.send(query, key, silent, "rotated.avi")[0] == 409
    status, _ = wait_for_job(session, key)
    assert status["state"] == "ready", status
    code, output = request(session, key, "/result")
    assert code == 200
    result = json.loads(media("ffprobe", "-v", "error", "-show_streams", "-of", "json", "pipe:0", payload=output))
    video, = result["streams"]
    assert (video["width"], video["height"]) == (240, 320)
    assert not any(side.get("rotation") for side in video.get("side_data_list", []))
    print("PASS invalid headers, retry conflict and silent rotated MOV", flush=True)


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
