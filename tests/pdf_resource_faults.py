"""Run the production process guard against real Linux child-process faults.

Use an API image with Node/tsx dependencies; mount the checkout read-only so the
test exercises the current guard. All fixtures and evidence are synthetic.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import time
from urllib.request import urlopen


RUNNER = r'''
import assert from 'node:assert/strict';
import {mkdir, readFile, writeFile, rm} from 'node:fs/promises';
import {executePdfResource, RESOURCE_MESSAGE} from '/source/src/features/job-runtime/pdf-resource-execute.ts';
import {newResourcePolicy} from '/source/src/features/job-runtime/pdf-resources.ts';

async function alive(pid) {
  try {
    const value = await readFile(`/proc/${pid}/stat`, 'utf8');
    return value.slice(value.lastIndexOf(')') + 2).split(' ')[0] !== 'Z';
  } catch (error) {
    if (error.code === 'ENOENT' || error.code === 'ESRCH') return false;
    throw error;
  }
}
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const evidence = [];
for (const mode of ['normal-orphan', 'timeout-tree', 'memory', 'save-disk', 'cancel']) {
  const attempt = '/output/' + mode;
  await rm(attempt, {recursive: true, force: true});
  await mkdir(attempt, {recursive: true});
  const policy = newResourcePolicy('docx', {PDF_RESOURCE_LIMITS_ENABLED: '1'});
  let code;
  if (mode === 'normal-orphan' || mode === 'timeout-tree' || mode === 'cancel') {
    code = `const {spawn}=require('node:child_process'); const fs=require('node:fs');
      const child=spawn(process.execPath,['-e','setInterval(()=>{},1000)'],{stdio:'ignore'});
      fs.writeFileSync(${JSON.stringify(attempt + '/child.pid')},String(child.pid));
      ${mode === 'normal-orphan' ? "child.unref();console.log('done');" : 'setInterval(()=>{},1000);'}`;
  } else if (mode === 'memory') {
    policy.memoryMb = 64;
    code = 'global.large=Buffer.alloc(192*1024*1024,1);setInterval(()=>{},1000);';
  } else {
    policy.maxDiskBytes = 32;
    code = `require('node:fs').writeFileSync(${JSON.stringify(attempt + '/saved.bin')},Buffer.alloc(4096));console.log('done');`;
  }
  const started = Date.now();
  let failure = '';
  try {
    await executePdfResource({executable: process.execPath, args: ['-e', code],
      timeout: mode === 'timeout-tree' ? 400 : 4000, attempt, policy,
      cancel: mode === 'cancel' ? async () => Date.now() - started >= 300 : undefined,
      errorPrefix: 'DOCX'});
  } catch (error) { failure = error.message; }
  const elapsedMs = Date.now() - started;
  if (mode === 'normal-orphan') assert.equal(failure, '', failure);
  else if (mode === 'cancel') assert.match(failure, /Đã hủy OCR/);
  else assert.ok(failure.includes(RESOURCE_MESSAGE), `${mode}: ${failure}`);
  assert.ok(elapsedMs < 3500, `${mode}: guard did not stop work promptly`);
  if (mode === 'normal-orphan' || mode === 'timeout-tree' || mode === 'cancel') {
    const pid = Number(await readFile(attempt + '/child.pid', 'utf8'));
    await sleep(250);
    assert.equal(await alive(pid), false, `${mode}: descendant survived`);
  }
  evidence.push({mode, elapsedMs, rejected: !!failure,
    descendantsStopped: ['normal-orphan', 'timeout-tree', 'cancel'].includes(mode) ? true : null});
}
await writeFile('/output/runtime-faults.json', JSON.stringify(evidence, null, 2));
console.log(JSON.stringify(evidence));
'''

QUEUE = r'''
const {Queue}=require('bullmq'); const Redis=require('ioredis');
(async()=>{
 const connection=new Redis(process.env.REDIS_URL,{maxRetriesPerRequest:null});
 const queue=new Queue('ocr-tesseract',{connection});
 const [action,id,raw]=process.argv.slice(1);
 try {
  if(action==='pause')await queue.pause();
  else if(action==='resume')await queue.resume();
  else {
   const job=await queue.getJob(id);if(!job)throw new Error('Missing synthetic job');
   if(action==='patch')await job.updateData({...job.data,...JSON.parse(raw)});
   console.log(JSON.stringify({data:job.data,state:await job.getState(),failedReason:job.failedReason,
     result:job.returnvalue,processedOn:job.processedOn,finishedOn:job.finishedOn}));
  }
 }finally{await queue.close();connection.disconnect();}
})().catch(error=>{console.error(error);process.exitCode=1;});
'''

LARGE_FIXTURES = r'''
from pathlib import Path
from PIL import Image, ImageDraw
from reportlab.pdfgen.canvas import Canvas
import pikepdf
r=Path('/output')
with Image.new('RGB',(5000,4000),'white') as image:
 ImageDraw.Draw(image).text((100,100),'G7 original high resolution image',fill='black')
 image.save(r/'large.png');image.save(r/'large.jpg',quality=85)
c=Canvas(str(r/'embedded.pdf'),pagesize=(600,800),invariant=1)
c.drawString(50,750,'G7 intrinsic image metadata');c.drawImage(str(r/'large.jpg'),50,100,500,600)
c.showPage();c.save()
c=Canvas(str(r/'unit.pdf'),pagesize=(400,300),invariant=1)
c.drawString(40,250,'G7 UserUnit source');c.showPage();c.save()
with pikepdf.open(r/'unit.pdf') as pdf:
 pdf.pages[0].obj['/UserUnit']=2;pdf.save(r/'unit2.pdf')
'''


def api_faults(args):
    """Use real HTTP jobs and an isolated Redis/worker; injections only lower saved caps."""
    from job_session import JobSession
    prefix = 'mediakit-g7-fault'
    network = prefix + '-qa'
    base = f'http://127.0.0.1:{args.api_port}'
    data = args.output.parent / 'api-data'
    if 'mediakit-g7-faults' not in data.resolve().parts:
        raise ValueError('Integration data must remain in a mediakit-g7-faults directory')
    shutil.rmtree(data, ignore_errors=True)
    data.mkdir(parents=True)
    data.chmod(0o777)
    large = args.output.parent / 'large-fixtures'
    large.mkdir(parents=True, exist_ok=True)
    subprocess.run([
        'docker', 'run', '--rm', '--pull', 'never', '--network', 'none',
        '--cpus', '2', '--memory', '768m', '-v', f'{large.resolve()}:/output',
        '--entrypoint', 'python3', args.fixture_image, '-c', LARGE_FIXTURES,
    ], check=True)
    common = {
        'REDIS_URL': f'redis://{prefix}-redis:6379', 'BETA_INVITES_REQUIRED': '0',
        'JOB_TTL_SECONDS': '600', 'JOB_SWEEP_SECONDS': '1', 'OCR_JOB_DIR': '/data/ocr',
        'WORD_JOB_DIR': '/data/jobs', 'MEDIA_JOB_DIR': '/data/media', 'PDF_JOB_DIR': '/data/pdf',
        'PDF_KEY_DIR': '/data/pdf-key', 'OCR_PAGE_ROUTING_ENABLED': '1',
        'OCR_REGION_ROUTING_ENABLED': '1', 'PDF_RESOURCE_LIMITS_ENABLED': '1',
    }

    def docker(*command, check=True):
        result = subprocess.run(['docker', *command], text=True, capture_output=True)
        if check and result.returncode:
            raise RuntimeError(result.stderr or result.stdout)
        return result.stdout.strip()

    def container(name, image, env, port=None, memory='768m'):
        docker('rm', '-f', prefix + '-' + name, check=False)
        command = ['run', '-d', '--pull', 'never', '--name', prefix + '-' + name,
                   '--network', network, '--init', '--cpus', '2', '--memory', memory,
                   '--pids-limit', '128', '-v', f'{data.resolve()}:/data']
        if port:
            command += ['-p', f'127.0.0.1:{port}:3000']
        for key, value in env.items():
            command += ['-e', f'{key}={value}']
        docker(*command, image)

    def api(enabled=True):
        container('api', args.image, {**common, 'PDF_RESOURCE_LIMITS_ENABLED': '1' if enabled else '0'}, args.api_port)
        until = time.monotonic() + 40
        while time.monotonic() < until:
            try:
                with urlopen(base + '/api/capabilities', timeout=2) as response:
                    if response.status == 200:
                        return
            except Exception:
                time.sleep(.2)
        raise AssertionError('Fault API did not become ready')

    def queue(action, key='', patch=None):
        raw = docker('exec', prefix + '-api', 'node', '-e', QUEUE, action,
                     sha256(key.encode()).hexdigest() if key else '', json.dumps(patch or {}))
        return json.loads(raw) if raw else None

    def submit(file, patch=None, *, resume=True, kind='pdf'):
        queue('pause')
        session = JobSession(base)
        key = secrets.token_hex(32)
        code, body = session.send(f'/api/ocr?kind={kind}&language=vie%2Beng', key, file.read_bytes(), file.name)
        assert code == 202, (code, body)
        current = queue('get', key)
        if patch:
            current = queue('patch', key, patch(current['data']))
        if resume:
            queue('resume')
        return session, key, current['data']

    def wait_state(key, desired, seconds=100):
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            value = queue('get', key)
            if value['state'] in desired:
                return value
            if value['state'] in {'failed', 'completed'}:
                raise AssertionError(f'Unexpected terminal job: {value}')
            time.sleep(.15)
        raise AssertionError(f'Timed out waiting for {desired}')

    def clean_attempt(key):
        folder = data / 'ocr' / sha256(key.encode()).hexdigest()
        assert not list(folder.glob('attempt-*')), str(folder)

    evidence = []
    names = ['api', 'ocr', 'redis']
    try:
        for name in names:
            docker('rm', '-f', prefix + '-' + name, check=False)
        docker('network', 'rm', network, check=False)
        docker('network', 'create', network)
        docker('run', '-d', '--pull', 'never', '--name', prefix + '-redis', '--network', network, 'redis:7.4-alpine')
        api()
        # Worker-side live env is deliberately lower: saved policies must win.
        container('ocr', args.ocr_image, {**common, 'PDF_RESOURCE_MAX_PAGES': '1'})
        native = args.api_fixtures / 'xlsx.pdf'
        scan = args.api_fixtures / 'ocr.pdf'
        session, key, saved = submit(native, resume=False)
        assert saved['resourcePolicy']['maxPages'] == 15
        api(False)
        queue('resume')
        completed = wait_state(key, {'completed'})
        assert completed['result']['textPages'] == list(range(1, 7)), completed
        code, original = session.send('/api/ocr/result?format=pdf', key)
        assert code == 200
        saved_session, saved_key = session, key
        evidence.append({'case': 'queued-policy-survives-api-flag-and-worker-env', 'ready': True})
        print('PASS real queued OCR saved policy across flag change, six pages', flush=True)

        session, key, saved = submit(native)
        assert 'resourcePolicy' not in saved
        completed = wait_state(key, {'completed'})
        assert completed['result']['textPages'] == list(range(1, 7)), completed
        assert session.send('/api/ocr/result?format=pdf', key)[0] == 200
        evidence.append({'case': 'old-job-without-policy', 'ready': True})
        api(True)
        assert saved_session.send('/api/ocr/result?format=pdf', saved_key) == (200, original)
        evidence.append({'case': 'completed-policy-job-retained-after-api-cycle',
                         'sha256': sha256(original).hexdigest()})

        for field, value in [('maxPages', 1), ('maxRenderPixels', 1), ('timeoutMs', 1),
                             ('memoryMb', 1), ('maxDiskBytes', 1), ('version', 'future')]:
            def patch(saved, field=field, value=value):
                return {'resourcePolicy': {**saved['resourcePolicy'], field: value}}
            session, key, _ = submit(scan, patch)
            result = wait_state(key, {'failed'}, 30)
            expected = 'Invalid PDF resource policy' if field == 'version' else 'Tài liệu vượt ngân sách tài nguyên.'
            assert expected in result.get('failedReason', ''), result
            assert session.send('/api/ocr/result?format=pdf', key)[0] == 409
            clean_attempt(key)
            evidence.append({'case': field, 'failed': True, 'noAttempt': True,
                             'reason': result.get('failedReason', ''),
                             'runtimeMs': result['finishedOn'] - result['processedOn']})
            print('PASS real OCR rejection:', field, flush=True)

        for filename, limit, kind in [('embedded.pdf', 10_000_000, 'pdf'),
                                      ('unit2.pdf', 3_000_000, 'pdf'),
                                      ('large.png', 120_000_000, 'image')]:
            file = large / filename
            assert file.exists(), f'Missing high-pixel synthetic fixture: {file}'
            def limit_pixels(saved, limit=limit):
                return {'resourcePolicy': {**saved['resourcePolicy'], 'maxRenderPixels': limit}}
            session, key, _ = submit(file, limit_pixels, kind=kind)
            result = wait_state(key, {'failed'}, 30)
            assert 'Tài liệu vượt ngân sách tài nguyên.' in result.get('failedReason', ''), result
            clean_attempt(key)
            assert session.send('/api/ocr/result?format=txt', key)[0] == 409
            evidence.append({'case': filename, 'failed': True, 'noAttempt': True,
                             'pixelLimit': limit, 'inputBytes': file.stat().st_size,
                             'reason': result.get('failedReason', '')})
            print('PASS real high-pixel admission:', filename, flush=True)

        container('ocr', args.ocr_image, common, memory='256m')
        session, key, saved = submit(large / 'embedded.pdf')
        assert saved['resourcePolicy']['memoryMb'] == 512
        result = wait_state(key, {'failed'}, 30)
        assert 'Tài liệu vượt ngân sách tài nguyên.' in result.get('failedReason', ''), result
        clean_attempt(key)
        events = docker('exec', prefix + '-ocr', 'cat', '/sys/fs/cgroup/memory.events')
        counters = dict(line.split() for line in events.splitlines())
        assert counters['oom'] == '0' and counters['oom_kill'] == '0', events
        peak, maximum = map(int, docker('exec', prefix + '-ocr', 'sh', '-c',
                                        'cat /sys/fs/cgroup/memory.peak /sys/fs/cgroup/memory.max').splitlines())
        assert session.send('/api/ocr/result?format=pdf', key)[0] == 409
        evidence.append({'case': '256MiB-worker-clamps-saved-512MiB-policy', 'failed': True,
                         'noAttempt': True, 'oom': 0, 'oomKill': 0,
                         'memoryPeak': peak, 'memoryMaximum': maximum,
                         'reason': result.get('failedReason', '')})
        container('ocr', args.ocr_image, common)
        print('PASS lower-memory container rejects safely without OOM', flush=True)

        session, key, _ = submit(scan)
        wait_state(key, {'active'})
        before = docker('top', prefix + '-ocr', '-eo', 'pid,ppid,pgid,args')
        code, body = session.send('/api/ocr', key, method='DELETE')
        assert code == 200, (code, body)
        wait_state(key, {'failed'}, 15)
        clean_attempt(key)
        after = docker('top', prefix + '-ocr', '-eo', 'pid,ppid,pgid,args')
        assert 'src/features/ocr/recognize.py' not in after
        assert 'tesseract' not in after and 'ocrmypdf' not in after
        assert session.send('/api/ocr/result?format=pdf', key)[0] == 409
        evidence.append({'case': 'real-ocr-cancel', 'failed': True, 'noAttempt': True,
                         'beforeProcesses': before, 'afterProcesses': after})
        print('PASS real OCR cancellation and cleanup', flush=True)

        # Age the synthetic source and job together to exercise physical expiry.
        def expire(saved):
            return {'expiresAt': int(time.time() * 1000) + 3000}
        session, key, _ = submit(scan, expire)
        wait_state(key, {'active'})
        source = '/data/ocr/' + sha256(key.encode()).hexdigest() + '/source'
        age = "const fs=require('node:fs');const t=(Date.now()-597000)/1000;fs.utimesSync(process.argv[1],t,t);"
        docker('exec', prefix + '-api', 'node', '-e', age, source)
        docker('stop', '-t', '1', prefix + '-ocr')
        clean_attempt(key)
        time.sleep(3.2)
        docker('start', prefix + '-ocr')
        folder = data / 'ocr' / sha256(key.encode()).hexdigest()
        until = time.monotonic() + 10
        while folder.exists() and time.monotonic() < until:
            time.sleep(.2)
        assert not folder.exists(), str(folder)
        code, body = session.send('/api/ocr', key)
        assert code == 200 and json.loads(body)['state'] == 'expired', (code, body)
        assert session.send('/api/ocr/result?format=pdf', key)[0] == 410
        evidence.append({'case': 'worker-stop-and-physical-TTL', 'expired': True,
                         'attemptRemovedBeforeTtl': True, 'directoryRemoved': True})
        (args.output.parent / 'api-faults.json').write_text(json.dumps(evidence, ensure_ascii=False, indent=2))
        print('PASS real worker stop, restart, physical TTL and no expired download', flush=True)
    finally:
        for name in names:
            docker('rm', '-f', prefix + '-' + name, check=False)
        docker('network', 'rm', network, check=False)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--image', default='mediakit-g7-api')
    parser.add_argument('--output', type=Path, default=Path('/tmp/mediakit-g7-faults/runtime'))
    parser.add_argument('--api-fixtures', type=Path)
    parser.add_argument('--ocr-image', default='mediakit-g7-ocr')
    parser.add_argument('--fixture-image', default='mediakit-g0-bench')
    parser.add_argument('--api-port', type=int, default=3205)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    args.output.mkdir(parents=True, exist_ok=True)
    result = subprocess.run([
        'docker', 'run', '--rm', '--pull', 'never', '--init', '--network', 'none',
        '--cpus', '2', '--memory', '768m',
        '-v', f'{root}:/source:ro', '-v', f'{args.output.resolve()}:/output',
        '--entrypoint', 'node', args.image, '--import', 'tsx', '--input-type=module',
        '-e', RUNNER,
    ], text=True, capture_output=True, check=False)
    if result.returncode:
        raise SystemExit(result.stderr or result.stdout)
    evidence = json.loads((args.output / 'runtime-faults.json').read_text())
    assert len(evidence) == 5
    print(result.stdout.strip())
    print('PASS: normal-exit orphan, timeout tree, RAM, final-save disk and cancellation guards')
    if args.api_fixtures:
        api_faults(args)


if __name__ == '__main__':
    main()
