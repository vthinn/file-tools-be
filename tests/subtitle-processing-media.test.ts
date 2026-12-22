import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { processSubtitles } from '../src/features/media/subtitles/processing';
import { mediaCommand } from '../src/features/media/subtitles/probe';

test('real MKV render avoids lower thirds, produces a silent MP4 and reuses a translated batch', {
  skip: process.env.RUN_SUBTITLE_MEDIA !== '1',
}, async t => {
  const dir = await mkdtemp(join(tmpdir(), 'subtitle-processing-'));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const signal = AbortSignal.timeout(120_000);
  const captions = join(dir, 'captions.srt');
  const source = join(dir, 'input.mkv');
  await writeFile(captions, '1\n00:00:00,500 --> 00:00:02,400\nSee you tomorrow.\n');
  await mediaCommand('ffmpeg', ['-nostdin', '-v', 'error', '-f', 'lavfi', '-i', 'color=black:size=640x360:rate=25:duration=3',
    '-i', captions, '-vf', "drawtext=text=NEWSHEADLINE:fontcolor=white:fontsize=28:x=(w-tw)/2:y=h-42",
    '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:s', 'srt', source], signal);
  let attempts = 0;
  let busy = true;
  const service = createServer(async (request, response) => {
    response.setHeader('content-type', 'application/json');
    if (request.url === '/v1/capabilities') {
      response.end(JSON.stringify({ ready: true, modelRevision: 'test' }));
      return;
    }
    if (busy) {
      busy = false;
      response.statusCode = 503;
      response.end(JSON.stringify({ errorCode: 'TRANSLATION_BUSY' }));
      return;
    }
    attempts++;
    const fragments = [];
    for await (const fragment of request) fragments.push(fragment);
    const { items } = JSON.parse(Buffer.concat(fragments).toString());
    response.end(JSON.stringify({ modelRevision: 'test', items: items.map((item: { id: string }) => ({ id: item.id, text: 'Hẹn gặp bạn ngày mai.' })) }));
  });
  await new Promise<void>(resolve => service.listen(0, '127.0.0.1', resolve));
  t.after(() => { service.close(); });
  const addr = service.address();
  assert(addr && typeof addr !== 'string');
  process.env.SUBTITLE_TRANSLATION_URL = `http://127.0.0.1:${addr.port}`;
  process.env.SUBTITLE_TRANSLATION_KEY = 'test-only';
  t.after(() => { delete process.env.SUBTITLE_TRANSLATION_URL; delete process.env.SUBTITLE_TRANSLATION_KEY; });
  const job = { source, format: 'mkv' as const, targetLanguage: 'vi' as const, dir,
    expiresAt: Date.now() + 120_000, signal, progress: async () => {} };
  const waiting = await processSubtitles({ ...job, attempt: await mkdtemp(join(dir, 'wait-')), choices: {} });
  assert('input' in waiting);
  assert.equal(waiting.input.kind, 'source_language');
  assert.equal(attempts, 0);
  for (let index = 0; index < 2; index++) {
    const attempt = await mkdtemp(join(dir, 'attempt-'));
    const result = await processSubtitles({ ...job, attempt, choices: { sourceLanguage: 'en' } });
    assert('file' in result, JSON.stringify(result));
    assert(result.outputBytes > 100);
    // Crop to the banner-free top to verify glyphs appear only during the cue.
    const crop = 'crop=iw:ih/4:0:0';
    const capture = async (at: string) => {
      const { stdout } = await mediaCommand('ffmpeg', ['-nostdin', '-v', 'error', '-ss', at, '-i', result.file,
        '-vf', crop, '-map', '0:v:0', '-frames:v', '1', '-f', 'hash', 'pipe:1'], signal);
      return stdout;
    };
    assert.notEqual(await capture('1'), await capture('0.1'));
  }
  assert.equal(attempts, 1);
  const blocked = join(dir, 'blocked.mkv');
  await mediaCommand('ffmpeg', ['-nostdin', '-v', 'error', '-i', source, '-map', '0:v', '-map', '0:s',
    '-vf', 'drawtext=text=TOPHEADLINE:fontcolor=white:fontsize=28:x=(w-tw)/2:y=16',
    '-c:v', 'libx264', '-c:s', 'copy', blocked], signal);
  const noPosition = await processSubtitles({ ...job, source: blocked,
    attempt: await mkdtemp(join(dir, 'blocked-')), choices: { sourceLanguage: 'en' } });
  assert('reasonCode' in noPosition);
  assert.equal(noPosition.reasonCode, 'NO_SAFE_POSITION');
  assert.equal(attempts, 1);

  const unsupportedPair = await processSubtitles({ ...job,
    attempt: await mkdtemp(join(dir, 'unsupported-')), choices: { sourceLanguage: 'other' } });
  assert('reasonCode' in unsupportedPair);
  assert.equal(unsupportedPair.reasonCode, 'UNSUPPORTED_PAIR');
  assert.equal(attempts, 1);

  const silent = join(dir, 'silent.mp4');
  await mediaCommand('ffmpeg', ['-nostdin', '-v', 'error', '-i', source, '-map', '0:v', '-c', 'copy', silent], signal);
  const noAudio = await processSubtitles({ ...job, source: silent, format: 'mp4',
    attempt: await mkdtemp(join(dir, 'silent-')), choices: {} });
  assert('reasonCode' in noAudio);
  assert.equal(noAudio.reasonCode, 'NO_AUDIO');
  assert.equal(attempts, 1);
});
