"""Compare installed fast Vietnamese and an external tessdata_best model in the same container."""
from pathlib import Path
import statistics
import subprocess
import sys
import time

from ocr_vi import LINES, metrics


def benchmark(container, directory, best_model):
    subprocess.run(["docker", "exec", container, "mkdir", "-p", "/tmp/vi-best"], check=True)
    subprocess.run(["docker", "cp", str(best_model), container + ":/tmp/vi-best/vie.traineddata"], check=True)
    for label, filename in [("clear", "scan.png"), ("blur/skew", "scan-mo.jpg")]:
        data = (directory / filename).read_bytes()
        for engine in ("fast", "best"):
            args = ["docker", "exec", "-i", "-e", "OMP_THREAD_LIMIT=1", container, "tesseract", "stdin", "stdout",
                    "--dpi", "300", "-l", "vie", "--psm", "6"]
            if engine == "best":
                args.extend(["--tessdata-dir", "/tmp/vi-best"])
            times = []
            for _ in range(3):
                began = time.monotonic()
                text = subprocess.check_output(args, input=data, stderr=subprocess.DEVNULL).decode()
                times.append(time.monotonic() - began)
            metrics(f"{label} {engine}", " ".join(LINES), text, statistics.median(times))


if __name__ == "__main__":
    benchmark(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))
