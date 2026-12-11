"""Verify displayed orientation and audio tracks on downloaded edit results."""
import json
import secrets
import sys
from pathlib import Path

from job_session import JobSession
from video_mp4 import media, request, wait_for_job


def probe(data):
    return json.loads(media("ffprobe", "-v", "error", "-show_streams", "-of", "json", "pipe:0", payload=data))["streams"]


def pixel(data, x, y):
    return media("ffmpeg", "-v", "error", "-i", "pipe:0", "-frames:v", "1",
                 "-vf", f"format=rgb24,crop=1:1:{x}:{y}", "-threads", "1", "-f", "rawvideo", "pipe:1", payload=data)


def check_audio_channels(base):
    source = media(
        "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=320x240:d=1",
        "-f", "lavfi", "-i", "anoisesrc=d=1:r=48000",
        "-f", "lavfi", "-i", "aevalsrc=0|0|0|0|0.5*sin(2*PI*880*t)|0:s=48000:d=1:c=5.1",
        "-map", "0:v", "-map", "1:a", "-map", "2:a", "-c:v", "libx264", "-threads", "2",
        "-c:a", "aac", "-movflags", "frag_keyframe+empty_moov", "-f", "mp4", "pipe:1",
    )
    session = JobSession(base)
    for operation in ("rotate&degrees=90", "reframe&aspect=16%3A9&mode=fit"):
        key = secrets.token_hex(32)
        code, response = request(session, key, "?tool=" + operation, source)
        assert code == 202, response
        status, _ = wait_for_job(session, key)
        assert status["state"] == "ready", status
        code, output = request(session, key, "/result")
        assert code == 200
        tracks = [(track["codec_name"], track["channel_layout"]) for track in probe(output) if track["codec_type"] == "audio"]
        assert tracks == [("aac", "mono"), ("aac", "5.1")], (operation, tracks)
    print("PASS rotate and reframe preserve both mono and 5.1 AAC tracks")


def main(base, out):
    out.mkdir(parents=True, exist_ok=True)
    for name, width, height, rotation, tracks in [
        ("landscape", 320, 240, 0, 1), ("portrait", 240, 320, 0, 0), ("metadata", 320, 240, 90, 2),
    ]:
        audio = ["-f", "lavfi", "-i", "sine=frequency=880:duration=1"] if tracks else []
        mapping = ["-map", "0:v"] + ["-map", "1:a"] * tracks
        source = media("sh", "-c", 'dir=$(mktemp -d); trap \'rm -rf "$dir"\' EXIT; '
                       'rotation="$1"; shift; ffmpeg -v error "$@" "$dir/input.mp4" && '
                       'ffmpeg -v error -i "$dir/input.mp4" -map 0 -c copy -metadata:s:v rotate="$rotation" '
                       '-movflags +faststart "$dir/output.mp4" && cat "$dir/output.mp4"',
                       "fixture", str(rotation), "-f", "lavfi", "-i", f"color=black:s={width}x{height}:d=1",
                       *audio, *mapping, "-vf", "drawbox=x=0:y=0:w=60:h=60:color=red:t=fill",
                       "-c:v", "libx264", "-threads", "2", "-c:a", "aac")
        (out / (name + ".mp4")).write_bytes(source)
        session = JobSession(base)
        displayed_width, displayed_height = (height, width) if rotation else (width, height)
        for operation in ("rotate&degrees=90", "rotate&degrees=180", "rotate&degrees=270", "mute"):
            key = secrets.token_hex(32)
            code, response = request(session, key, "?tool=" + operation, source)
            assert code == 202, response
            status, _ = wait_for_job(session, key)
            assert status["state"] == "ready", status
            code, output = request(session, key, "/result")
            assert code == 200
            video, *audio_tracks = probe(output)
            assert abs(float(video["duration"]) - 1) <= .08
            if operation == "mute":
                assert not audio_tracks
                x, y = (15, displayed_height - 15) if rotation else (15, 15)
                assert pixel(output, x, y) == pixel(source, x, y)
                assert status["result"]["inputHadAudio"] == bool(tracks)
                continue
            angle = int(operation.rsplit("=", 1)[1])
            swapped = angle != 180
            expected = (displayed_height, displayed_width) if swapped else (displayed_width, displayed_height)
            assert (video["width"], video["height"]) == expected
            assert not any(item.get("rotation") for item in video.get("side_data_list", []))
            assert len(audio_tracks) == tracks and all(track["codec_name"] == "aac" for track in audio_tracks)
            corners = [(15, 15), (expected[0] - 15, 15), (expected[0] - 15, expected[1] - 15), (15, expected[1] - 15)]
            x, y = corners[(angle // 90 + (3 if rotation else 0)) % 4]
            assert pixel(output, x, y)[0] > 180, (name, operation, pixel(output, x, y))
    print("PASS 90/180/270° for landscape, portrait and rotation metadata; mute 0/1/2 tracks; downloaded MP4")
    check_audio_channels(base)


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
