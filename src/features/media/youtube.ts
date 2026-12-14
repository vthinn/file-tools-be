import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { readdir, stat } from 'node:fs/promises';
import { createInterface } from 'node:readline';
import type { YoutubeProgressStatus } from './contract';
import { YoutubeProgress } from './youtube-progress';
import { join } from 'node:path';
import { prepareYoutubeMp4 } from './ffmpeg';
import { YOUTUBE_ATTEMPT_BYTES, YOUTUBE_MAX_BYTES, YoutubeLimitError } from './youtube-limits';

export async function downloadYoutube(id: string, directory: string, cancel: string, deadline: number, report: (progress: YoutubeProgressStatus) => void) {
  if (!/^[A-Za-z0-9_-]{11}$/.test(id)) throw new Error('Invalid YouTube ID');
  if (Date.now() >= deadline) throw new YoutubeLimitError();
  const progress = new YoutubeProgress();
  report({ stage: 'download' });
  const child = spawn('/opt/yt/bin/yt-dlp', [
    '--ignore-config', '--no-playlist', '--no-cache-dir', '--js-runtimes', 'node',
    // Keep direct HTTPS formats alongside DASH variants for known-size streams.
    '--extractor-args', 'youtube:formats=duplicate',
    // Prefer DASH over HLS only after matching the existing quality and language priorities.
    '--format-sort', 'quality,res,fps,hdr:12,source,vcodec,channels,acodec,lang,proto:dash',
    '--concurrent-fragments', '4', '--fragment-retries', '2', '--buffer-size', '64K',
    '--newline', '--progress', '--no-simulate',
    // Keep per-fragment URLs out of the progress pipe.
    '--print', 'before_dl:streams:{"requested_formats":%(requested_formats.:.{format_id,filesize,filesize_approx})j,"format_id":%(format_id)j,"filesize":%(filesize|null)s,"filesize_approx":%(filesize_approx|null)s}',
    '--progress-template', 'download:bytes:%(info.format_id)s|%(progress.downloaded_bytes)s|%(progress.total_bytes)s|%(progress.total_bytes_estimate)s|%(progress.status)s',
    '--progress-template', 'postprocess:stage:%(progress.postprocessor)s|%(progress.status)s',
    '--socket-timeout', '20', '--retries', '2', '--abort-on-unavailable-fragments',
    '--max-filesize', String(YOUTUBE_MAX_BYTES),
    '--match-filter', '!is_live', '-f', 'bv[ext=mp4][vcodec^=avc1]+ba[ext=m4a][acodec^=mp4a]/b[ext=mp4][vcodec^=avc1][acodec^=mp4a]/bv[ext=mp4]+ba[ext=m4a]/b[ext=mp4]',
    '--merge-output-format', 'mp4', '-o', 'source.%(ext)s',
    '--', 'https://www.youtube.com/watch?v=' + id,
  ], { cwd: directory, detached: true, stdio: ['ignore', 'pipe', 'pipe'] });
  const output = createInterface({ input: child.stdout });
  const diagnostics = createInterface({ input: child.stderr });
  let failure: Error | undefined;
  function stop(reason: Error) {
    if (failure) return;
    failure = reason;
    if (child.pid) {
      try { process.kill(-child.pid, 'SIGKILL'); } catch { /* Process group already exited. */ }
    }
  }
  function read(line: string) {
    const status = progress.read(line);
    if (progress.knownBytes > YOUTUBE_MAX_BYTES || (status?.downloadedBytes ?? 0) > YOUTUBE_MAX_BYTES) stop(new YoutubeLimitError());
    else if (status && !failure) report(status);
  }
  output.on('line', read);
  diagnostics.on('line', read);
  const timeout = setTimeout(() => stop(new YoutubeLimitError()), Math.max(1, deadline - Date.now()));
  let checking = false;
  const timer = setInterval(async () => {
    if (existsSync(cancel)) { stop(new Error('Job cancelled')); return; }
    if (checking || failure) return;
    checking = true;
    try {
      const entries = await readdir(directory, { withFileTypes: true });
      const sizes = await Promise.all(entries.filter(entry => entry.isFile()).map(async entry =>
        (await stat(join(directory, entry.name)).catch(error => {
          if (error.code !== 'ENOENT') throw error;
        }))?.size ?? 0));
      if (sizes.reduce((sum, size) => sum + size, 0) > YOUTUBE_ATTEMPT_BYTES) stop(new YoutubeLimitError());
    } catch (error) {
      stop(error instanceof Error ? error : new Error('Could not check YouTube download size'));
    } finally {
      checking = false;
    }
  }, 500);
  try {
    await new Promise<void>((resolve, reject) => {
      child.once('error', reject);
      child.once('close', code => failure || code !== 0 ? reject(failure ?? new Error('YouTube download failed')) : resolve());
    });
  } finally {
    clearInterval(timer);
    clearTimeout(timeout);
    output.close();
    diagnostics.close();
  }
  report({ stage: 'mux' });
  const source = join(directory, 'source.mp4');
  const { size: bytes } = await stat(source);
  await prepareYoutubeMp4(source, join(directory, 'output.mp4'), cancel, deadline,
    value => report({ stage: 'encode', progress: value }));
  return { bytes };
}
