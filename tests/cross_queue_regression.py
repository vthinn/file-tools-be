"""Check common quotas and physical expiry across conversion queues in QA."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import time

from beta_jobs import compose, token, until
from job_session import JobSession
from word_to_pdf import make_fixture

QUEUE_CONTROL = """
const { Queue } = require('bullmq');
const Redis = require('ioredis');
(async () => {
  const conn = new Redis(process.env.REDIS_URL);
  const jobs = process.argv.slice(2).map(name => new Queue(name, {connection: conn}));
  try { for (const job of jobs) await job[process.argv[1]](); }
  finally { for (const job of jobs) await job.close(); conn.disconnect(); }
})().catch(() => { process.exitCode = 1; });
"""


def main(base, fixtures):
    assert os.environ.get("COMPOSE_PROJECT_NAME", "").startswith("xuong-tep-beta-qa")
    assert os.environ.get("JOB_TTL_SECONDS") == "15"
    pdf = (fixtures / "pdf_to_pptx/ho-so-tieng-viet.pdf").read_bytes()
    mixed = (fixtures / "pdf_to_docx/ho-so-co-trang-scan.pdf").read_bytes()
    table = (fixtures / "pdf_to_xlsx/bang-tieng-viet.pdf").read_bytes()
    image = (fixtures / "ocr_vi/scan.png").read_bytes()
    cases = [
        ("word", "", "", make_fixture(), "doc.docx", "word-to-pdf", "word-worker", "/data/jobs"),
        ("pdf", "?operation=compress", "", pdf, "doc.pdf", "pdf-qpdf", "pdf-worker", "/data/pdf"),
        ("ocr", "?kind=image", "", image, "doc.png", "ocr-tesseract", "ocr-worker", "/data/ocr"),
        ("pdf-to-pptx", "", "", pdf, "doc.pdf", "pdf-to-pptx", "pptx-worker", "/data/pptx"),
        ("pdf-to-docx", "", "", mixed, "doc.pdf", "pdf-to-docx", "docx-worker", "/data/docx"),
        ("pdf-to-xlsx", "?pages=1", "", table, "doc.pdf", "pdf-to-xlsx", "xlsx-worker", "/data/xlsx"),
        ("pdf-to-pptx", "?mode=editable", "?mode=editable", (fixtures / "pdf_to_editable_pptx/nguon.pdf").read_bytes(),
         "doc.pdf", "pdf-to-editable-pptx", "editable-pptx-worker", "/data/editable-pptx"),
        ("pdf-to-xlsx", "?mode=scan", "?mode=scan", (fixtures / "pdf_scan_to_xlsx/clear.pdf").read_bytes(),
         "doc.pdf", "scan-pdf-to-xlsx", "scan-xlsx-worker", "/data/scan-xlsx"),
    ]
    pending = []
    stranger = JobSession(base)
    for offset in range(0, len(cases), 2):
        pair = cases[offset:offset+2]
        queues = [case[5] for case in pair]
        session = JobSession(base)
        keys = [token(), token()]
        compose("api", "node", "-e", QUEUE_CONTROL, "pause", *queues)
        try:
            with ThreadPoolExecutor(2) as pool:
                requests = [pool.submit(session.send, "/api/" + case[0] + case[1], key, case[3], case[4])
                            for case, key in zip(pair, keys)]
                replies = [request.result() for request in requests]
                assert all(code == 202 for code, _ in replies), replies
            assert session.send("/api/video?tool=compress&preset=quality", token(), b"third", "test.mp4")[0] == 429
        finally:
            compose("api", "node", "-e", QUEUE_CONTROL, "resume", *queues)
        for (endpoint, _, suffix, _, _, _, worker, root), key in zip(pair, keys):
            def ready():
                code, raw = session.send("/api/" + endpoint + suffix, key)
                assert code == 200
                result = json.loads(raw)
                assert result["state"] in ("ready", "queued", "running"), result
                return result if result["state"] == "ready" else None
            status = until(ready, 13)
            result_path = "/api/" + endpoint + "/result" + suffix
            assert stranger.send("/api/" + endpoint + suffix, key)[0] == 404
            assert stranger.send(result_path, key)[0] == 404
            assert session.send(result_path, key)[0] == 200
            job_path = root + "/" + sha256(key.encode()).hexdigest()
            compose(worker, "test", "-d", job_path)
            pending.append((session, result_path, key, worker, job_path, status["expiresAt"]))
        print("PASS shared quota and private results:", ", ".join(queues), flush=True)
    time.sleep(max(0, max(record[-1] for record in pending)/1000-time.time()) + .25)
    for session, route, key, worker, path, _ in pending:
        assert session.send(route, key)[0] == 410
        until(lambda: compose(worker, "test", "!", "-e", path, check=False).returncode == 0, 8)
    print("PASS HTTP 410 and physical deletion across eight queues.")


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
