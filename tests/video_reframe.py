"""Verify MP4 dimensions, audio and Fit/Fill pixels after downloading."""
import secrets
import sys
from pathlib import Path

from job_session import JobSession
from video_edits import pixel, probe
from video_mp4 import media, request, wait_for_job


def main(base, directory):
    directory.mkdir(parents=True, exist_ok=True)
    source = media("ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=blue:s=320x180:d=1",
                   "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
                   "-vf", "drawbox=x=0:y=0:w=100:h=180:color=red:t=fill",
                   "-c:v", "libx264", "-threads", "2", "-c:a", "aac",
                   "-movflags", "frag_keyframe+empty_moov", "-f", "mp4", "pipe:1")
    (directory / "reframe.mp4").write_bytes(source)
    session = JobSession(base)
    for aspect, width, height in [("16:9", 1280, 720), ("9:16", 720, 1280), ("1:1", 720, 720)]:
        for mode in ("fit", "fill"):
            key = secrets.token_hex(32)
            query = f"?tool=reframe&aspect={aspect}&mode={mode}&anchorX=0&anchorY=0"
            code, response = request(session, key, query, source)
            assert code == 202, response
            status, _ = wait_for_job(session, key)
            assert status["state"] == "ready", status
            code, output = request(session, key, "/result")
            assert code == 200
            video, audio = probe(output)
            assert (video["width"], video["height"], audio["codec_name"]) == (width, height, "aac")
            assert abs(float(video["duration"]) - 1) < .1
            sample = pixel(output, 20, 20)
            if mode == "fit" and aspect != "16:9":
                assert max(sample) < 25, sample
            else:
                assert sample[0] > 180, sample
            if mode == "fill" and aspect != "16:9":
                for anchor, channel in [(0.5, 2), (1, 2)]:
                    key = secrets.token_hex(32)
                    shifted = query.replace("anchorX=0", f"anchorX={anchor}")
                    assert request(session, key, shifted, source)[0] == 202
                    assert wait_for_job(session, key)[0]["state"] == "ready"
                    code, data = request(session, key, "/result")
                    assert code == 200 and pixel(data, width // 2, height // 2)[channel] > 180
    for args in ("aspect=4:3&mode=fit", "aspect=9:16&mode=fill&anchorX=2", "aspect=9:16&mode=fill&anchorY=NaN"):
        assert request(session, secrets.token_hex(32), "?tool=reframe&" + args, source)[0] == 400
    rotated = media("sh", "-c", 'dir=$(mktemp -d); trap \'rm -rf "$dir"\' EXIT; '
                    'cat > "$dir/source.mp4"; ffmpeg -v error -i "$dir/source.mp4" -c copy '
                    '-metadata:s:v rotate=90 -movflags +faststart "$dir/rotated.mp4" && cat "$dir/rotated.mp4"',
                    payload=source)
    key = secrets.token_hex(32)
    assert request(session, key, "?tool=reframe&aspect=9:16&mode=fit", rotated)[0] == 202
    assert wait_for_job(session, key)[0]["state"] == "ready"
    code, output = request(session, key, "/result")
    assert code == 200
    video, audio = probe(output)
    assert (video["width"], video["height"], audio["codec_name"]) == (720, 1280, "aac")
    assert not any(item.get("rotation") for item in video.get("side_data_list", []))
    assert pixel(output, 360, 60)[2] > 180 and pixel(output, 360, 1200)[0] > 180
    print("PASS all 3 Fit/Fill sizes, audio, padding, crop anchors, rotation metadata and invalid parameters")


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
