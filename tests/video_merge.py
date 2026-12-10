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


def main(base, directory):
    directory.mkdir(parents=True, exist_ok=True)
    clips = []
    for name, color, size, fps, frequency in [
        ("a.mp4", "red", "320x240", 24, 440),
        ("b.mp4", "green", "240x320", 60, None),
        ("c.mp4", "blue", "320x180", 30, 880),
    ]:
        audio = ["-f", "lavfi", "-i", f"sine=frequency={frequency}:duration=1", "-c:a", "aac"] if frequency else []
        data = media("ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                     f"color={color}:s={size}:r={fps}:d=1", *audio, "-threads", "2",
                     "-c:v", "libx264", "-movflags", "frag_keyframe+empty_moov", "-f", "mp4", "pipe:1")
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


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
