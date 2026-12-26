"""Live G2 HTTP QA. Pass base URL, synthetic fixture directory and output directory."""
import hashlib
import io
import json
from pathlib import Path
import secrets
import subprocess
import sys
import time

import pikepdf
from job_session import JobSession


def text(path):
    return subprocess.check_output(['pdftotext', '-enc', 'UTF-8', str(path), '-'], text=True)


def wait(session, token, wanted, timeout=30):
    deadline = time.monotonic()+timeout
    while time.monotonic() < deadline:
        code, body = session.send('/api/ocr', token)
        assert code == 200, (code, body)
        state = json.loads(body)
        if state['state'] in wanted:
            return state
        assert state['state'] in ('queued', 'running', 'ready'), state
        time.sleep(.15)
    raise AssertionError('Timed out waiting for OCR job state')


def main(base, fixtures, output):
    output.mkdir(parents=True, exist_ok=True)
    owner, other = JobSession(base), JobSession(base)
    evidence = []

    def upload(name, payload=None):
        token = secrets.token_hex(32)
        code, reply = owner.send('/api/ocr?kind=pdf&language=vie%2Beng', token,
                                 payload if payload is not None else (fixtures/name).read_bytes(), name)
        assert code == 202, (code, reply)
        evidence.append({'id': hashlib.sha256(token.encode()).hexdigest(),
                         'fixture': name, **json.loads(reply)})
        assert other.send('/api/ocr', token)[0] == 404
        assert other.send('/api/ocr/result?format=txt', token)[0] == 404
        assert other.send('/api/ocr', token, method='DELETE')[0] == 404
        return token

    for name, expected in [('ruled.pdf', {'textPages': [1], 'ocrPages': [], 'deferredPages': []}),
                           ('scan_clear.pdf', {'ocrPages': [1], 'deferredPages': []}),
                           ('mixed_region.pdf', {'ocrPages': [], 'deferredPages': [], 'regionPages': [1]} if '--region' in sys.argv else {'ocrPages': [], 'deferredPages': [1]})]:
        token = upload(name)
        state = wait(owner, token, {'ready'})
        if '--region' in sys.argv:
            assert owner.send('/api/ocr/result?format=region-text-1.json', token)[0] == 400
        for key, value in expected.items():
            assert state[key] == value, state
        for kind in ('txt', 'pdf'):
            code, data = owner.send('/api/ocr/result?format='+kind, token)
            assert code == 200, (code, data)
            if kind == 'pdf':
                assert data.startswith(b'%PDF-')
                with pikepdf.open(io.BytesIO(data)) as pdf:
                    assert len(pdf.pages) == 1
            (output/(name+'.'+kind)).write_bytes(data)
        recognized = (output/(name+'.txt')).read_text()
        assert recognized.strip()
        if name == 'mixed_region.pdf' and '--region' in sys.argv:
            assert recognized.count('0012') == 1
            assert recognized.index('Tổng hợp chứng từ') < recognized.index('0012') < recognized.index('Kết thúc bảng kê.')
            assert text(output/(name+'.pdf')).count('0012') == 1
        elif name in ('ruled.pdf', 'mixed_region.pdf'):
            assert ' '.join(text(output/(name+'.pdf')).split()) == ' '.join(text(fixtures/name).split())
        evidence[-1]['ready'] = state

    # Long scan job gives the worker an opportunity to start before cancellation.
    with pikepdf.Pdf.new() as doc, pikepdf.open(fixtures/'scan_clear.pdf') as scan:
        for _ in range(12):
            doc.pages.append(scan.pages[0])
        buffer = io.BytesIO()
        doc.save(buffer)
    cancelled = upload('cancelled.pdf', buffer.getvalue())
    wait(owner, cancelled, {'running'})
    code, reply = owner.send('/api/ocr', cancelled, method='DELETE')
    assert code == 200, (code, reply)
    wait(owner, cancelled, {'cancelled'})
    assert owner.send('/api/ocr/result?format=pdf', cancelled)[0] == 409
    evidence[-1]['cancelled'] = True

    # The caller configures a short TTL/sweeper in a separate QA stack.
    expiry = upload('ruled.pdf')
    wait(owner, expiry, {'ready'})
    expires_at = evidence[-1]['expiresAt']/1000
    assert expires_at-time.time() <= 60, 'Use a QA TTL no longer than 60 seconds'
    while time.time() < expires_at+.3:
        time.sleep(.2)
    state = wait(owner, expiry, {'expired'}, timeout=5)
    assert owner.send('/api/ocr/result?format=pdf', expiry)[0] in (409, 410)
    evidence[-1]['expired'] = state
    (output/'jobs.json').write_text(json.dumps(evidence, ensure_ascii=False, indent=2)+'\n')
    print('PASS: G2 metadata, source text, PDF/TXT, cross-session denial, active cancellation and TTL expiry')


if __name__ == '__main__':
    main(sys.argv[1].rstrip('/'), Path(sys.argv[2]), Path(sys.argv[3]))
