import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { promisify } from 'node:util';
import { prepareYoutubeMp4 } from '../src/features/media/ffmpeg';

const run = promisify(execFile);

test('preserves 9:16 video, audible AAC and all frames in an approved synthetic MP4', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'tiktok-portrait-'));
  try {
    const input = join(dir, 'input.mp4');
    const output = join(dir, 'output.mp4');
    await run('ffmpeg', ['-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=360x640:rate=24',
      '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000', '-t', '3',
      '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-threads', '2', '-c:a', 'aac', input]);
    const original = await readFile(input);
    assert.equal(await prepareYoutubeMp4(input, output, join(dir, 'cancelled'), Date.now() + 20_000,
      () => {}, { allowSilent: true, verifyDecode: true }), true);
    assert.deepEqual(await readFile(output), original);
    const { stdout } = await run('ffprobe', ['-v', 'error', '-show_streams', '-show_format', '-of', 'json', output]);
    const info = JSON.parse(stdout);
    const video = info.streams.find((stream: { codec_type: string }) => stream.codec_type === 'video');
    const audio = info.streams.find((stream: { codec_type: string }) => stream.codec_type === 'audio');
    assert.equal(video.width * 16, video.height * 9);
    assert.equal(video.nb_frames, '72');
    assert.equal(audio.codec_name, 'aac');
    assert.ok(Math.abs(Number(info.format.duration) - 3) < 0.1);
    const { stderr } = await run('ffmpeg', ['-hide_banner', '-xerror', '-i', output, '-vn',
      '-af', 'volumedetect', '-f', 'null', '-']);
    const peak = /max_volume:\s*(-?[\d.]+) dB/.exec(stderr);
    assert.ok(peak && Number(peak[1]) > -40, stderr);
  } finally { await rm(dir, { recursive: true, force: true }); }
});
