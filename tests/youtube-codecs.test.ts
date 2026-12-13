import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { prepareYoutubeMp4 } from '../src/features/media/ffmpeg';

// Run inside media-worker, which includes FFmpeg and ffprobe.
const skip = ['ffmpeg', 'ffprobe'].some(name => {
  const { error } = spawnSync(name, ['-version']);
  return error && 'code' in error && error.code === 'ENOENT';
}) ? 'Requires FFmpeg and ffprobe in media-worker' : false;

function streamHash(path: string, stream: string) {
  return execFileSync('ffmpeg', [
    '-v', 'error', '-i', path, '-map', '0:' + stream, '-c', 'copy', '-f', 'hash', '-',
  ], { encoding: 'utf8' }).trim();
}

for (const [video, audio, copy] of [
  ['libx264', 'libmp3lame', 'v'],
  ['mpeg4', 'aac', 'a'],
  ['libx264', 'aac', 'va'],
  ['mpeg4', 'libmp3lame', ''],
]) {
  test(`YouTube MP4 copies compatible streams from ${video} + ${audio}`, { skip }, async () => {
    const dir = await mkdtemp(join(tmpdir(), 'youtube-codecs-'));
    try {
      const source = join(dir, 'source.mp4');
      const output = join(dir, 'output.mp4');
      execFileSync('ffmpeg', [
        '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=320x180:rate=24',
        '-f', 'lavfi', '-i', 'sine=frequency=440', '-t', '1', '-c:v', video, '-c:a', audio, source,
      ]);
      const hashes = [...copy].map(stream => streamHash(source, stream));
      const updates: number[] = [];
      await prepareYoutubeMp4(source, output, join(dir, 'cancelled'), Date.now() + 30_000, p => updates.push(p));
      assert.equal(updates.length === 0, copy === 'va');
      assert.deepEqual([...copy].map(stream => streamHash(output, stream)), hashes);
      const result = JSON.parse(execFileSync('ffprobe', [
        '-v', 'error', '-show_entries', 'stream=codec_name,pix_fmt,duration', '-of', 'json', output,
      ], { encoding: 'utf8' }));
      assert.deepEqual(result.streams.map((s: { codec_name: string }) => s.codec_name), ['h264', 'aac']);
      assert.equal(result.streams[0].pix_fmt, 'yuv420p');
      for (const stream of result.streams) assert.ok(Math.abs(Number(stream.duration) - 1) < 0.1);
    } finally {
      await rm(dir, { recursive: true, force: true });
    }
  });
}
