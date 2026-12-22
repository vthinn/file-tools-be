// Run with SUBTITLE_TEST_FIXTURE, an isolated REDIS_URL and a running subtitle worker.
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { randomBytes } from 'node:crypto';
import { setTimeout as delay } from 'node:timers/promises';
import { test, after } from 'node:test';
import { GET, POST, DELETE } from '../src/app/api/video/route';
import { POST as continueJob } from '../src/app/api/video/continue/route';
import { GET as download } from '../src/app/api/video/result/route';
import { POST as newSession } from '../src/app/api/session/route';
import { jobRedis } from '../src/features/job-runtime/queue';
import { mediaQueue, subtitleQueue, videoDownloadQueue } from '../src/features/media/jobs';

const fixture = process.env.SUBTITLE_TEST_FIXTURE;
const origin = 'http://localhost:3179';
const request = (path: string, init?: RequestInit) => new Request(origin + path, init);

if (fixture) after(async () => {
  await Promise.all([mediaQueue(), videoDownloadQueue(), subtitleQueue()].map(queue => queue.close()));
  jobRedis().disconnect();
});

test('upload, pause, resume, stop or render and cancel use the same job', { skip: !fixture, timeout: 180_000 }, async () => {
  const bytes = new Uint8Array(await readFile(fixture!));
  const cookie = (await newSession(request('/api/session', { method: 'POST' }))).headers.get('set-cookie')!.split(';')[0];
  const headers = { cookie, 'X-Job-Token': randomBytes(32).toString('hex') };
  function upload(key = headers['X-Job-Token']) {
    return POST(request('/api/video?tool=subtitles&target_language=vi', { method: 'POST', body: bytes,
      headers: { ...headers, 'X-Job-Token': key, 'Content-Type': 'application/octet-stream', 'X-File-Name': 'sample.mkv' } }));
  }
  async function status() {
    return (await GET(request('/api/video', { headers }))).json();
  }
  async function until(states: string[]) {
    const deadline = Date.now() + 90_000;
    let value;
    while (Date.now() < deadline) {
      value = await status();
      if (states.includes(value.state)) return value;
      assert.notEqual(value.state, 'failed', JSON.stringify(value));
      await delay(300);
    }
    assert.fail('Timed out: ' + JSON.stringify(value));
  }
  const first = await upload();
  assert.equal(first.status, 202, await first.clone().text());
  const { expiresAt } = await first.json();
  const waiting = await until(['needs_input']);
  assert.equal(waiting.expiresAt, expiresAt);
  assert.equal(waiting.input.kind, 'tracks');
  assert.ok(waiting.input.subtitleTracks.length >= 2);
  const unknown = await GET(request('/api/video', { headers: { 'X-Job-Token': headers['X-Job-Token'] } }));
  assert.equal(unknown.status, 404);
  assert.equal((await upload()).status, 202);
  const firstToken = headers['X-Job-Token'];
  headers['X-Job-Token'] = randomBytes(32).toString('hex');
  assert.equal((await upload()).status, 202);
  await until(['needs_input']);
  // The first paused job still consumes quota, but has freed the only worker slot.
  assert.equal((await upload(randomBytes(32).toString('hex'))).status, 429);
  assert.equal((await DELETE(request('/api/video', { method: 'DELETE', headers }))).status, 202);
  headers['X-Job-Token'] = firstToken;
  const selected = waiting.input.subtitleTracks.find((item: { language: string }) => ['vi', 'vie'].includes(item.language));
  assert.ok(selected);
  const resume = (track: number) => continueJob(request('/api/video/continue', {
    method: 'POST', headers: { ...headers, 'Content-Type': 'application/json' },
    body: JSON.stringify({ revision: waiting.revision, subtitleTrackId: track }),
  }));
  assert.equal((await resume(100000)).status, 422);
  assert.equal((await resume(selected.id)).status, 202);
  const stopped = await until(['stopped', 'needs_input']);
  if (stopped.state === 'needs_input') {
    assert.equal(stopped.input.kind, 'source_language');
    const reply = await continueJob(request('/api/video/continue', { method: 'POST',
      headers: { ...headers, 'Content-Type': 'application/json' },
      body: JSON.stringify({ revision: stopped.revision, sourceLanguage: 'vi' }),
    }));
    assert.equal(reply.status, 202);
  }
  assert.equal((await until(['stopped'])).reasonCode, 'ALREADY_TARGET');
  assert.equal((await download(request('/api/video/result', { headers }))).status, 409);
  headers['X-Job-Token'] = randomBytes(32).toString('hex');
  assert.equal((await upload()).status, 202);
  await until(['needs_input']);
  assert.equal((await DELETE(request('/api/video', { method: 'DELETE', headers }))).status, 202);
  assert.equal((await status()).state, 'cancelled');
  if (!process.env.SUBTITLE_TEST_RENDER) return;
  headers['X-Job-Token'] = randomBytes(32).toString('hex');
  assert.equal((await upload()).status, 202);
  const prompt = await until(['needs_input']);
  const english = prompt.input.subtitleTracks.find((item: { language: string }) => ['en', 'eng'].includes(item.language));
  assert.ok(english);
  assert.equal((await continueJob(request('/api/video/continue', { method: 'POST',
    headers: { ...headers, 'Content-Type': 'application/json' },
    body: JSON.stringify({ revision: prompt.revision, subtitleTrackId: english.id }),
  }))).status, 202);
  let result = await until(['ready', 'needs_input']);
  if (result.state === 'needs_input') {
    assert.equal((await continueJob(request('/api/video/continue', { method: 'POST',
      headers: { ...headers, 'Content-Type': 'application/json' },
      body: JSON.stringify({ revision: result.revision, sourceLanguage: 'en' }),
    }))).status, 202);
    result = await until(['ready']);
  }
  assert.ok(result.result.outputBytes > 0);
  const response = await download(request('/api/video/result', { headers }));
  assert.equal(response.status, 200);
  assert.equal(response.headers.get('content-type'), 'video/mp4');
  assert.equal(Buffer.from(await response.arrayBuffer()).toString('ascii', 4, 8), 'ftyp');
});

test('expires a paused job, clears its quota and removes its upload', {
  skip: !fixture || !process.env.SUBTITLE_TEST_SHORT_TTL, timeout: 30_000,
}, async () => {
  const { access } = await import('node:fs/promises');
  const { join } = await import('node:path');
  const { MEDIA_DIR } = await import('../src/features/media/jobs');
  const { jobId } = await import('../src/features/job-runtime/queue');
  const file = new Uint8Array(await readFile(fixture!));
  const cookie = (await newSession(request('/api/session', { method: 'POST' }))).headers.get('set-cookie')!.split(';')[0];
  const headers = { cookie, 'X-Job-Token': randomBytes(32).toString('hex') };
  const upload = (credentials: HeadersInit) => POST(request('/api/video?tool=subtitles&target_language=vi', {
    method: 'POST', body: file, headers: { ...credentials, 'Content-Type': 'application/octet-stream', 'X-File-Name': 'sample.mkv' },
  }));
  const created = await upload(headers);
  assert.equal(created.status, 202);
  const deadline = (await created.json()).expiresAt;
  const statusRequest = request('/api/video', { headers });
  const id = jobId(statusRequest);
  assert.ok(id);
  let status;
  do {
    status = await (await GET(statusRequest)).json();
    if (status.state === 'needs_input') break;
    await delay(100);
  } while (Date.now() < deadline);
  assert.equal(status?.state, 'needs_input');
  await delay(Math.max(0, deadline - Date.now()) + 100);
  assert.equal((await (await GET(statusRequest)).json()).state, 'expired');
  assert.equal((await download(request('/api/video/result', { headers }))).status, 410);
  assert.equal((await continueJob(request('/api/video/continue', {
    method: 'POST', headers: { ...headers, 'Content-Type': 'application/json' }, body: '{"revision":1}',
  }))).status, 410);
  const { readSessionQuota } = await import('../src/features/job-runtime/quota');
  const { sessionId } = await import('../src/features/job-runtime/session');
  const owner = sessionId(statusRequest);
  assert.ok(owner);
  assert.equal((await readSessionQuota(owner)).activeUsed, 0);
  let present = true;
  for (let attempt = 0; present && attempt < 30; attempt++) {
    present = await access(join(MEDIA_DIR, id)).then(() => true, () => false);
    if (present) await delay(250);
  }
  assert.equal(present, false);
});

test('subtitle retries verify the body without staging another copy', { skip: !fixture, timeout: 20_000 }, async () => {
  const { readdir } = await import('node:fs/promises');
  const { join } = await import('node:path');
  const { MEDIA_DIR } = await import('../src/features/media/jobs');
  const { jobId } = await import('../src/features/job-runtime/queue');
  const bytes = new Uint8Array(await readFile(fixture!));
  const cookie = (await newSession(request('/api/session', { method: 'POST' }))).headers.get('set-cookie')!.split(';')[0];
  const headers = {
    cookie, 'X-Job-Token': randomBytes(32).toString('hex'),
    'Content-Type': 'application/octet-stream', 'X-File-Name': 'sample.mkv',
  };
  const path = '/api/video?tool=subtitles&target_language=vi';
  const directory = join(MEDIA_DIR, jobId(request(path, { headers }))!);
  const queue = subtitleQueue();
  await queue.pause();
  try {
    const first = await POST(request(path, { method: 'POST', headers, body: bytes }));
    assert.equal(first.status, 202);
    const { expiresAt } = await first.json();
    const replay = (payload: Uint8Array) => {
      const body = new ReadableStream({
        async pull(controller) {
          const entries = await readdir(directory);
          assert.equal(entries.some(name => name.startsWith('upload-')), false);
          controller.enqueue(payload);
          controller.close();
        },
      }, { highWaterMark: 0 });
      return POST(request(path, { method: 'POST', headers, body, duplex: 'half' } as RequestInit));
    };
    const replies = await Promise.all([replay(bytes), replay(bytes)]);
    for (const reply of replies) {
      assert.equal(reply.status, 202);
      assert.equal((await reply.json()).expiresAt, expiresAt);
    }
    const changed = bytes.slice();
    changed[changed.length - 1] ^= 1;
    assert.equal((await replay(changed)).status, 409);

    // Losing the queue entry after publish requires enqueueing the manifest again.
    const id = jobId(request(path, { headers }))!;
    await (await queue.getJob(id))!.remove();
    const recovered = await replay(bytes);
    assert.equal(recovered.status, 202);
    assert.equal((await recovered.json()).expiresAt, expiresAt);
    assert.ok(await queue.getJob(id));
    assert.equal((await DELETE(request('/api/video', { method: 'DELETE', headers }))).status, 202);
  } finally {
    await queue.resume();
  }
});
