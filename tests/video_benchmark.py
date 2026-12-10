"""Measure the local video API and its Docker worker on short and long fixtures."""

import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs
from urllib.request import Request, urlopen

from job_session import JobSession


def worker_metrics(container):
    command = ['docker', 'exec', container, 'cat',
               '/sys/fs/cgroup/memory.current', '/sys/fs/cgroup/io.stat']
    lines = subprocess.check_output(command, text=True, timeout=10).splitlines()
    stats = [dict(value.split('=') for value in line.split()[1:]) for line in lines[1:]]
    return (int(lines[0]), *(sum(int(stat.get(key, 0)) for stat in stats)
                             for key in ('rbytes', 'wbytes')))


def submit(session, query, key, files):
    if query != 'tool=merge':
        return session.send('/api/video?' + query, key, files[0].read_bytes(), files[0].name)
    boundary = secrets.token_hex(16)
    parts = []
    for file in files:
        parts.extend([
            f'--{boundary}\r\nContent-Disposition: form-data; name="files"; filename="{file.name}"\r\n'
            'Content-Type: video/mp4\r\n\r\n'.encode(),
            file.read_bytes(), b'\r\n',
        ])
    parts.append(f'--{boundary}--\r\n'.encode())
    request = Request(session.base + '/api/video?' + query, b''.join(parts), {
        'Cookie': session.cookie, 'X-Job-Token': key,
        'Content-Type': f'multipart/form-data; boundary={boundary}',
    })
    try:
        with urlopen(request, timeout=60) as response:
            return response.status, response.read()
    except HTTPError as error:
        return error.code, error.read()


def measure(base, container, label, query, files):
    session, key = JobSession(base), secrets.token_hex(32)
    peak, read_before, write_before = worker_metrics(container)
    started = time.monotonic()
    code, body = submit(session, query, key, files)
    assert code == 202, (label, code, body)
    progress = []
    deadline = started + 330
    while time.monotonic() < deadline:
        ram, reads, writes = worker_metrics(container)
        peak = max(peak, ram)
        code, body = session.send('/api/video', key)
        assert code == 200, (code, body)
        state = json.loads(body)
        if state['state'] not in ('queued', 'running'):
            break
        if 'progress' in state:
            progress.append(state['progress'])
        time.sleep(0.15)
    else:
        raise AssertionError(f'{label} timed out')
    elapsed = round(time.monotonic() - started, 2)
    if state['state'] == 'ready':
        code, output = session.send('/api/video/result', key)
        assert code == 200 and len(output) == state['result']['outputBytes'], (code, output[:100])
        options = parse_qs(query)
        if options.get('tool') != ['extract-audio']:
            assert output[4:8] == b'ftyp', output[:100]
        target = options.get('targetBytes')
        if target:
            assert len(output) == state['result']['outputBytes'] <= int(target[0]), state
        assert sorted(progress) == progress and all(0 <= item < 100 for item in progress), progress
    print(json.dumps({
        'case': label, 'state': state['state'], 'error': state.get('error'), 'seconds': elapsed,
        'peak_sampled_cgroup_bytes': peak,
        'device_read_bytes': reads - read_before, 'device_written_bytes': writes - write_before,
        'input_bytes': sum(file.stat().st_size for file in files),
        'output_bytes': state.get('result', {}).get('outputBytes'),
    }, ensure_ascii=False), flush=True)
    return state['state'] == 'ready'


def main(base, directory, container):
    near = directory / 'near.mp4'
    short = directory / 'mp4' / 'nguon.mp4'
    mixed = [directory / 'merge' / f'{name}.mp4' for name in ('a', 'b', 'c')]
    variants = [
        ('trim', 'tool=trim&start=1&end=3', 'tool=trim&start=1&end=594'),
        ('quality', 'tool=compress&preset=quality', 'tool=compress&preset=quality'),
        ('small', 'tool=compress&preset=small', 'tool=compress&preset=small'),
        ('rotate', 'tool=rotate&degrees=90', 'tool=rotate&degrees=90'),
        ('mute', 'tool=mute', 'tool=mute'),
        ('fit', 'tool=reframe&aspect=9:16&mode=fit', 'tool=reframe&aspect=9:16&mode=fit'),
        ('fill', 'tool=reframe&aspect=9:16&mode=fill', 'tool=reframe&aspect=9:16&mode=fill'),
        ('convert', 'tool=convert-mp4', 'tool=convert-mp4'),
        ('merge', 'tool=merge', 'tool=merge'),
    ]
    results = []
    for label, short_query, _ in variants:
        short_files = mixed if label == 'merge' else (
            [directory / 'convert' / 'fixture.mov'] if label == 'convert' else [short])
        results.append(measure(base, container, f'{label}-short', short_query, short_files))
    for label, _, near_query in variants:
        near_files = [near, *mixed[:2]] if label == 'merge' else [near]
        results.append(measure(base, container, f'{label}-near', near_query, near_files))
    return all(results)


def stress(base, directory, container):
    files = [directory / 'near-bytes.mp4']
    results = [
        measure(base, container, 'quality-243MB-60fps', 'tool=compress&preset=quality', files),
        measure(base, container, 'fill-243MB-60fps', 'tool=reframe&aspect=9:16&mode=fill', files),
    ]
    return all(results)


def target_compression(base, directory, container):
    cases = [
        ('target-short', directory / 'mp4' / 'nguon.mp4', 1_000_000),
        ('target-long', directory / 'long.mp4', 25_000_000),
        ('target-1080p60', directory / 'near-bytes.mp4', 25_000_000),
    ]
    results = []
    for label, source, target in cases:
        query = f'tool=compress&preset=target&targetBytes={target}'
        results.append(measure(base, container, label, query, [source]))
    return all(results)


def audio_extraction(base, directory, container):
    results = []
    for label, filename in [('short', 'two-tracks.mp4'), ('595s', 'long.mp4')]:
        for format in ('mp3', 'wav'):
            query = f'tool=extract-audio&format={format}'
            results.append(measure(base, container, f'{format}-{label}', query, [directory / filename]))
    return all(results)


if __name__ == '__main__':
    benchmarks = {'--stress': stress, '--target': target_compression, '--audio': audio_extraction}
    benchmark = benchmarks[sys.argv[3]] if len(sys.argv) > 3 else main
    sys.exit(0 if benchmark(sys.argv[1], Path(sys.argv[2]), os.environ['MEDIA_WORKER_CONTAINER']) else 1)
