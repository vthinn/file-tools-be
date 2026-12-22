// Requires an isolated Redis, local FFmpeg/Tesseract and the sibling LinguaKit checkout.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { once } from 'node:events';
import { mkdir, readdir, readFile, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { after, test } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { GET, POST, DELETE } from '../src/app/api/video/route';
import { POST as continueJob } from '../src/app/api/video/continue/route';
import { GET as download } from '../src/app/api/video/result/route';
import { POST as newSession } from '../src/app/api/session/route';
import { jobRedis } from '../src/features/job-runtime/queue';
import { mediaQueue, subtitleQueue, videoDownloadQueue } from '../src/features/media/jobs';
import { mediaCommand, readProbe } from '../src/features/media/subtitles/probe';

const sourceDir = process.env.SUBTITLE_TEST_LINGUAKIT;
const qaDir = process.env.SUBTITLE_TEST_DIR;
const llamaOrigin = process.env.SUBTITLE_TEST_LLAMA_URL;
const externalOrigin = process.env.SUBTITLE_TEST_EXTERNAL_LINGUAKIT;
const durationSeconds = Number(process.env.SUBTITLE_TEST_DURATION_SECONDS ?? 3);
const caseTimeout = durationSeconds > 3 ? 240_000 : llamaOrigin ? 210_000 : 100_000;
if (sourceDir) after(async () => {
  await Promise.all([mediaQueue(), videoDownloadQueue(), subtitleQueue()].map(queue => queue.close()));
  jobRedis().disconnect();
});

test('MP4 pauses at the async quality decision, resumes the same job and downloads an FFprobe-verified result', {
  skip: !(sourceDir && qaDir), timeout: caseTimeout,
}, async t => {
  const from = (name: string) => import(pathToFileURL(join(sourceDir!, name)).href);
  const [{ createJobStore }, { createJobHandler }, { startJobRunner }, { createTranslationServer }, llama] =
    await Promise.all(['job-store.mjs', 'job-http.mjs', 'job-runner.mjs', 'server.mjs', 'llama.mjs'].map(from));
  await mkdir(qaDir!, { recursive: true });
  const store = createJobStore(join(qaDir!, 'jobs.sqlite'));
  const model = llamaOrigin ? llama.llamaClient({ baseUrl: llamaOrigin, model: 'Qwen3-4B-Q4_K_M' }) : null;
  let inferenceCalls = 0;
  const translate = async (input: { items: { id: string }[] }, signal?: AbortSignal) => {
    inferenceCalls++;
    if (model) return model.translate(input, signal);
    return input.items.map(({ id }) => ({ id, text: 'Hẹn gặp bạn ngày mai.' }));
  };
  const appKey = externalOrigin ? process.env.SUBTITLE_TEST_EXTERNAL_KEY : 'async-test-only-key-123';
  assert.ok(appKey);
  const profile = model
    ? { modelRevision: 'bc640142c66e1fdd12af0bd68f40445458f3869b', promptRevision: llama.translationPromptRevision }
    : { modelRevision: 'test', promptRevision: 'test' };
  let runner: ReturnType<typeof startJobRunner>;
  const server = createTranslationServer({ ...profile, appKeys: { media: appKey }, translate,
    ready: async () => true, handleJob: createJobHandler(store, profile), isJobRunning: () => runner.isRunning() });
  runner = startJobRunner({ store, adapter: { translate, ...(model ? { ready: model.ready } : {}) }, server, ...profile, estimateMs: (mode: string) => mode === 'high'
      ? Number(process.env.SUBTITLE_TEST_HIGH_ESTIMATE ?? 7_200_000) : 10 });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  const addr = server.address();
  assert(addr && typeof addr !== 'string');
  const worker = spawn(process.execPath, ['--import', 'tsx', 'src/features/media/subtitles/worker.ts'], {
    env: { ...process.env, SUBTITLE_TRANSLATION_URL: externalOrigin ?? `http://127.0.0.1:${addr.port}`, SUBTITLE_TRANSLATION_KEY: appKey }, stdio: 'inherit',
  });
  t.after(async () => {
    worker.kill('SIGTERM');
    if (worker.exitCode === null) await once(worker, 'exit');
    await runner.stop();
    await new Promise<void>(resolve => server.close(() => resolve()));
    store.close();
  });

  const source = join(qaDir!, 'source.mp4');
  const captions = join(qaDir!, 'captions.srt');
  const output = join(qaDir!, 'result.mp4');
  const signal = AbortSignal.timeout(caseTimeout - 10_000);
  assert.ok(Number.isInteger(durationSeconds) && durationSeconds >= 3 && durationSeconds <= 600);
  const realModel = Boolean(model || externalOrigin);
  await writeFile(captions, `1\n00:00:00,500 --> 00:00:02,500\n${realModel ? '図書館はどこですか？' : 'See you tomorrow.'}\n`);
  await mediaCommand('ffmpeg', ['-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i',
    `color=black:size=640x360:rate=25:duration=${durationSeconds}`, '-i', captions, '-c:v', 'libx264', '-c:s', 'mov_text', source], signal);

  const request = (path: string, init?: RequestInit) => new Request('http://localhost:3179' + path, init);
  const cookie = (await newSession(request('/api/session', { method: 'POST' }))).headers.get('set-cookie')!.split(';')[0];
  const headers = { cookie, 'X-Job-Token': randomBytes(32).toString('hex') };
  const submittedAt = performance.now();
  const target = realModel ? 'en' : 'vi';
  const submit = await POST(request('/api/video?tool=subtitles&target_language=' + target, { method: 'POST',
    headers: { ...headers, 'Content-Type': 'application/octet-stream', 'X-File-Name': 'local.mp4' },
    body: new Uint8Array(await readFile(source)) }));
  assert.equal(submit.status, 202, await submit.clone().text());
  const { expiresAt } = await submit.json();
  const choice = (body: object) => continueJob(request('/api/video/continue', { method: 'POST',
    headers: { ...headers, 'Content-Type': 'application/json' }, body: JSON.stringify(body) }));
  async function until(...states: string[]) {
    for (;;) {
      signal.throwIfAborted();
      const status = await (await GET(request('/api/video', { headers }))).json();
      assert.equal(status.expiresAt, expiresAt);
      if (states.includes(status.state)) return status;
      assert.notEqual(status.state, 'failed', JSON.stringify(status));
      await delay(200, undefined, { signal });
    }
  }
  let waiting = await until('needs_input');
  if (waiting.input.kind === 'source_language') {
    assert.equal((await choice({ revision: waiting.revision, sourceLanguage: realModel ? 'ja' : 'en' })).status, 202);
    waiting = await until('needs_input');
  }
  assert.deepEqual(waiting.input, { kind: 'quality_mode', reason: 'TRANSLATION_DEADLINE', options: ['balanced', 'fast'] });
  assert.equal(inferenceCalls, 0);
  assert.equal((await choice({ revision: waiting.revision - 1, quality: 'balanced' })).status, 409);
  assert.equal((await choice({ revision: waiting.revision, quality: 'high' })).status, 422);
  const quality = realModel ? 'fast' : 'balanced';
  const resumedAt = performance.now();
  assert.equal((await choice({ revision: waiting.revision, quality })).status, 202);
  const ready = await until('ready');
  assert.equal(ready.translationQuality, quality);
  if (!realModel) assert.ok(ready.translationWarnings.includes('CONTEXT_ANALYSIS_UNAVAILABLE'));
  assert.equal(inferenceCalls, externalOrigin ? 0 : 1);
  const result = await download(request('/api/video/result', { headers }));
  assert.equal(result.status, 200);
  await writeFile(output, Buffer.from(await result.arrayBuffer()));
  const probe = await readProbe(output, 'mp4', signal);
  assert.equal(probe.streams.length, 1);
  assert.equal(probe.streams[0].codec_name, 'h264');
  assert.equal(Number(probe.format.duration), durationSeconds);
  if (realModel) {
    const entries = await readdir(process.env.MEDIA_JOB_DIR!, { recursive: true });
    const checkpoint = entries.find(name => name.includes('/linguakit-result-'));
    assert.ok(checkpoint);
    const translated = JSON.parse(await readFile(join(process.env.MEDIA_JOB_DIR!, checkpoint), 'utf8'));
    assert.match(translated.items[0].text, /where.*library/i);
    t.diagnostic(JSON.stringify({ quality, elapsedMs: Math.round(performance.now() - submittedAt),
      resumedMs: Math.round(performance.now() - resumedAt), translated: translated.items[0].text }));
  }
  await mediaCommand('ffmpeg', ['-nostdin', '-v', 'error', '-y', '-ss', '1', '-i', output, '-frames:v', '1',
    '-threads', '1', join(qaDir!, 'frame.png')], signal);
});
