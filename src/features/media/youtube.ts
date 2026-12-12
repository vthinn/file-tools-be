import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { createInterface } from 'node:readline';
import type { YoutubeProgressStatus } from './contract';
import { YoutubeProgress } from './youtube-progress';
import { join } from 'node:path';
import { prepareYoutubeMp4 } from './ffmpeg';

export async function downloadYoutube(id: string, directory: string, cancel: string, expiresAt: number, report: (progress: YoutubeProgressStatus) => void) {
  if (!/^[A-Za-z0-9_-]{11}$/.test(id)) throw new Error('Invalid YouTube ID');
  const progress = new YoutubeProgress();
  report({ stage: 'download' });
  const child = spawn('/opt/yt/bin/yt-dlp', [
    '--ignore-config', '--no-playlist', '--no-cache-dir', '--js-runtimes', 'node',
    '--newline', '--progress', '--no-simulate',
    '--print', 'before_dl:streams:%(.{requested_formats,format_id,filesize,filesize_approx})j',
    '--progress-template', 'download:bytes:%(info.format_id)s|%(progress.downloaded_bytes)s|%(progress.total_bytes)s|%(progress.total_bytes_estimate)s|%(progress.status)s',
    '--progress-template', 'postprocess:stage:%(progress.postprocessor)s|%(progress.status)s',
    '--socket-timeout', '20', '--retries', '2', '--abort-on-unavailable-fragments',
    '--match-filter', '!is_live', '-f', 'bv[ext=mp4][vcodec^=avc1]+ba[ext=m4a][acodec^=mp4a]/b[ext=mp4][vcodec^=avc1][acodec^=mp4a]/bv[ext=mp4]+ba[ext=m4a]/b[ext=mp4]',
    '--merge-output-format', 'mp4', '-o', 'source.%(ext)s',
    '--', 'https://www.youtube.com/watch?v=' + id,
  ], { cwd: directory, detached: true, stdio: ['ignore', 'pipe', 'pipe'] });
  const output = createInterface({ input: child.stdout });
  const diagnostics = createInterface({ input: child.stderr });
  function read(line: string) {
    const status = progress.read(line);
    if (status) report(status);
  }
  output.on('line', read);
  diagnostics.on('line', read);
  const timer = setInterval(() => {
    if (child.pid && (Date.now() >= expiresAt || existsSync(cancel))) {
      try { process.kill(-child.pid, 'SIGKILL'); } catch { /* Process group already exited. */ }
    }
  }, 500);
  try {
    await new Promise<void>((resolve, reject) => {
      child.once('error', reject);
      child.once('close', code => code === 0 ? resolve() : reject(new Error('YouTube download failed')));
    });
  } finally {
    clearInterval(timer);
    output.close();
    diagnostics.close();
  }
  report({ stage: 'mux' });
  await prepareYoutubeMp4(join(directory, 'source.mp4'), join(directory, 'output.mp4'), cancel, expiresAt, value => report({ stage: 'encode', progress: value }));
}
