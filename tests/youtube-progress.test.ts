import assert from 'node:assert/strict';
import { mkdtemp, rm, truncate, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { prepareYoutubeMp4 } from '../src/features/media/ffmpeg';
import { downloadYoutube } from '../src/features/media/youtube';
import { YOUTUBE_MAX_BYTES, YoutubeLimitError } from '../src/features/media/youtube-limits';
import { YoutubeProgress } from '../src/features/media/youtube-progress';

test('rejects an oversized source before probing it and an expired download before spawning', async () => {
  const directory = await mkdtemp(join(tmpdir(), 'youtube-limit-'));
  const cancel = join(directory, 'cancelled');
  try {
    const source = join(directory, 'source.mp4');
    await writeFile(source, '');
    await truncate(source, YOUTUBE_MAX_BYTES + 1);
    await assert.rejects(prepareYoutubeMp4(source, join(directory, 'output.mp4'), cancel, Date.now() + 10_000), YoutubeLimitError);
    await assert.rejects(downloadYoutube('AAAAAAAAAAA', directory, cancel, Date.now() - 1, () => {}), YoutubeLimitError);
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
});

test('counts video and audio bytes together across retries', () => {
  const progress = new YoutubeProgress();
  progress.read('streams:{"requested_formats":[{"format_id":"v","filesize":90},{"format_id":"a","filesize":10}]}');
  assert.equal(progress.read('bytes:v|90|90|NA|finished')?.progress, 90);
  assert.equal(progress.read('bytes:a|5|10|NA|downloading')?.progress, 95);
  assert.equal(progress.read('bytes:a|2|10|NA|downloading')?.progress, 95);
  assert.equal(progress.read('bytes:a|10|10|NA|finished')?.progress, 99);
});

test('uses exact stream sizes over fluctuating fragment estimates and handles interleaved progress', () => {
  const progress = new YoutubeProgress();
  progress.read('streams:{"requested_formats":[{"format_id":"137","filesize":800},{"format_id":"140","filesize":200}]}');
  assert.equal(progress.knownBytes, 1000);
  assert.deepEqual(progress.read('bytes:137|400|NA|500|downloading'), { stage: 'download', downloadedBytes: 400, progress: 40 });
  assert.equal(progress.read('bytes:140|100|NA|700|downloading')?.progress, 50);
  assert.equal(progress.read('bytes:137|300|NA|1200|downloading')?.progress, 50);
  assert.equal(progress.read('bytes:137|800|800|NA|finished')?.progress, 90);
  assert.equal(progress.read('bytes:140|200|200|NA|finished')?.progress, 99);
  assert.deepEqual(progress.read('stage:Merger|started'), { stage: 'mux' });
});

test('only counts confirmed sizes for early rejection, including single-file downloads', () => {
  const progress = new YoutubeProgress();
  progress.read('streams:{"requested_formats":[],"format_id":"18","filesize_approx":900000000}');
  assert.equal(progress.knownBytes, 0);
  assert.equal(progress.read('bytes:18|50|NA|200|downloading')?.progress, 25);
  progress.read('streams:{"requested_formats":[{"format_id":"137","filesize":490000000},{"format_id":"140","filesize":11000000}]}');
  assert.ok(progress.knownBytes > YOUTUBE_MAX_BYTES);
});

test('reports bytes without a known total and labels estimates', () => {
  const progress = new YoutubeProgress();
  progress.read('streams:{"format_id":"v"}');
  assert.deepEqual(progress.read('bytes:v|10|NA|NA|downloading'), { stage: 'download', downloadedBytes: 10 });
  assert.deepEqual(progress.read('bytes:v|30|NA|100|downloading'), {
    stage: 'download', downloadedBytes: 30, progress: 30, estimated: true,
  });
  assert.equal(progress.read('bytes:v|NaN|NA|100|downloading'), undefined);
});
