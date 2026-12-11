"""Exercise ordered merge, including audio and a silent portrait clip."""
import array
import json
import secrets
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from job_session import JobSession
from video_mp4 import media, request, wait_for_job


def mp4_fixture(*args):
    return media("sh", "-c", 'dir=$(mktemp -d); trap \'rm -rf "$dir"\' EXIT; '
                 'ffmpeg -v error "$@" -c:v libx264 -threads 2 -movflags +faststart "$dir/source.mp4" '
                 '&& cat "$dir/source.mp4"', "fixture", *args)


def check_timeline(merge, silent_clip):
    for video_delay, audio_delay in [("0.5", "0"), ("0", "0.5")]:
        source = mp4_fixture(
            "-itsoffset", video_delay, "-f", "lavfi", "-i", "color=red:s=320x240:r=30:d=2",
            "-itsoffset", audio_delay, "-f", "lavfi", "-i",
            "aevalsrc=if(between(t\\,0.2\\,0.35)\\,0.7*sin(2*PI*880*t)\\,0):s=48000:d=2",
            "-map", "0:v", "-map", "1:a", "-fps_mode", "passthrough", "-c:a", "aac",
        )
        output = merge([("offset.mp4", source), silent_clip])
        video = json.loads(media("ffprobe", "-v", "error", "-select_streams", "v:0", "-show_streams",
                                 "-of", "json", "pipe:0", payload=output))["streams"][0]
        assert abs(float(video["duration"]) - 3.5) < .04, video
        for at, expected_red in [("0.25", video_delay == "0"), ("0.75", True)]:
            pixel = media("ffmpeg", "-v", "error", "-i", "pipe:0", "-ss", at, "-frames:v", "1",
                          "-vf", "format=rgb24,crop=1:1:640:360", "-threads", "1",
                          "-f", "rawvideo", "pipe:1", payload=output)
            assert len(pixel) == 3 and (pixel[0] > 180 if expected_red else max(pixel) < 20), (at, pixel)
        pcm = media("ffmpeg", "-v", "error", "-i", "pipe:0", "-vn", "-ar", "8000", "-ac", "1",
                    "-f", "s16le", "pipe:1", payload=output)
        samples = array.array("h", pcm)
        onset = next(index / 8000 for index, sample in enumerate(samples) if abs(sample) > 2000)
        assert abs(onset - (float(audio_delay) + .2)) < .04, (audio_delay, onset)
    print("PASS merge preserves lead-in, audio timing and full duration for either track order")


def check_duration_limit(merge):
    clips = [
        (f"duration-{seconds}.mp4", mp4_fixture("-f", "lavfi", "-i", f"color=s=64x64:r=20:d={seconds}"))
        for seconds in ("100.05", "499.95")
    ]
    output = merge(clips, timeout=180)
    video = json.loads(media("ffprobe", "-v", "error", "-select_streams", "v:0", "-show_streams",
                             "-of", "json", "pipe:0", payload=output))["streams"][0]
    assert float(video["duration"]) == 600 and int(video["nb_frames"]) == 18_000, video
    print("PASS merge at exactly 600 seconds produces 18,000 frames")


def main(base, directory):
    directory.mkdir(parents=True, exist_ok=True)
    clips = []
    for name, color, size, fps, frequency in [
        ("a.mp4", "red", "320x240", 24, 440),
        ("b.mp4", "green", "240x320", 60, None),
        ("c.mp4", "blue", "320x180", 30, 880),
    ]:
        audio = ["-f", "lavfi", "-i", f"sine=frequency={frequency}:duration=1", "-c:a", "aac"] if frequency else []
        data = mp4_fixture("-f", "lavfi", "-i", f"color={color}:s={size}:r={fps}:d=1", *audio)
        (directory / name).write_bytes(data)
        clips.append((name, data))

    session = JobSession(base)
    key, boundary = secrets.token_hex(32), secrets.token_hex(16)

    def upload(selected, token):
        body = b"".join(
            f'--{boundary}\r\nContent-Disposition: form-data; name="files"; filename="{name}"\r\n'
            'Content-Type: video/mp4\r\n\r\n'.encode() + data + b"\r\n"
            for name, data in selected
        ) + f"--{boundary}--\r\n".encode()
        req = Request(base + "/api/video?tool=merge", body, {
            "Cookie": session.cookie, "X-Job-Token": token,
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        })
        try:
            with urlopen(req) as response:
                return response.status, response.read()
        except HTTPError as error:
            return error.code, error.read()

    assert upload(clips[:1], secrets.token_hex(32))[0] == 400
    bad_key = secrets.token_hex(32)
    assert upload([clips[0], ("broken.mp4", b"not a valid MP4 clip")], bad_key)[0] == 202
    failed, _ = wait_for_job(session, bad_key)
    assert failed["state"] == "failed" and failed["errorCode"] == "VIDEO_FORMAT", failed
    assert failed["errorParams"] == {"clipIndex": 2} and failed["error"].startswith("Clip 2 — "), failed
    accepted = upload([clips[2], clips[0], clips[1]], key)
    assert accepted[0] == 202, accepted
    assert upload([clips[2], clips[0], clips[1]], key) == accepted
    status, _ = wait_for_job(session, key)
    assert status["state"] == "ready", status
    code, result = request(session, key, "/result")
    assert code == 200 and request(JobSession(base), key, "/result")[0] == 404
    streams = json.loads(media("ffprobe", "-v", "error", "-show_streams", "-of", "json", "pipe:0", payload=result))["streams"]
    video, audio = streams
    assert (video["codec_name"], video["width"], video["height"], video["avg_frame_rate"]) == ("h264", 1280, 720, "30/1")
    assert audio["codec_name"] == "aac" and abs(float(video["duration"]) - 3) < .15
    for start, channel, tone in [(0.3, 2, 880), (1.3, 0, 440), (2.3, 1, None)]:
        pixel = media("ffmpeg", "-v", "error", "-i", "pipe:0", "-ss", str(start),
                      "-frames:v", "1", "-vf", "format=rgb24,crop=1:1:640:360", "-threads", "1",
                      "-f", "rawvideo", "pipe:1", payload=result)
        assert pixel[channel] > max(pixel[i] for i in range(3) if i != channel) + 40, pixel
        sound = media("ffmpeg", "-v", "error", "-i", "pipe:0", "-ss", str(start), "-t", "0.2",
                      "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "pipe:1", payload=result)
        samples = array.array("h", sound)
        if tone is None:
            assert max(map(abs, samples)) < 100
        else:
            crossings = sum(a < 0 <= b for a, b in zip(samples, samples[1:]))
            assert abs(crossings / .2 - tone) < 40, (crossings, tone)
    print("PASS C → A → B, tones 880/440 Hz, silent portrait, private MP4 download")

    def merge(selected, timeout=60):
        token = secrets.token_hex(32)
        accepted = upload(selected, token)
        assert accepted[0] == 202, accepted
        status, _ = wait_for_job(session, token, timeout)
        assert status["state"] == "ready", status
        code, output = request(session, token, "/result")
        assert code == 200
        return output

    check_timeline(merge, clips[1])
    check_duration_limit(merge)


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
