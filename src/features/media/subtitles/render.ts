import { spawn } from 'node:child_process';
import { writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { createInterface } from 'node:readline';
import { createAss, type Cue, type Placement } from './layout';
import { inputArgs, readProbe, SubtitleProcessingError, type InputProbe, type Stream, type SubtitleFormat } from './probe';

export async function renderSubtitles(source: string, format: SubtitleFormat, probe: InputProbe, audio: Stream | undefined,
  cues: Cue[], attempt: string, placement: Placement, bilingual: boolean, signal: AbortSignal,
  report: (percent: number) => void) {
  let ass: string;
  try {
    ass = createAss(cues, placement, probe.width, probe.height, bilingual);
  } catch {
    throw new SubtitleProcessingError('LAYOUT_UNREADABLE');
  }
  await writeFile(join(attempt, 'captions.ass'), ass, { mode: 0o600 });
  const video = 'output.mp4';
  const child = spawn('ffmpeg', [
    '-nostdin', '-hide_banner', '-loglevel', 'error', '-progress', 'pipe:1', '-filter_threads', '2',
    '-copyts', '-start_at_zero', ...inputArgs(source, format), '-map', `0:${probe.video.index}`,
    ...(audio ? ['-map', `0:${audio.index}`, '-c:a', 'aac', '-b:a', '160k'] : ['-an']),
    '-sn', '-dn', '-map_metadata', '-1', '-map_chapters', '-1',
    '-vf', `scale=${probe.width}:${probe.height},setsar=1,ass=captions.ass`,
    '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-preset', 'veryfast', '-crf', '22', '-threads', '2',
    '-movflags', '+faststart', '-n', video,
  ], { cwd: attempt, signal, killSignal: 'SIGKILL', stdio: ['ignore', 'pipe', 'ignore'] });

  await new Promise<void>((resolve, reject) => {
    const progress = createInterface({ input: child.stdout });
    progress.on('line', line => {
      if (line.startsWith('out_time_us=')) {
        const elapsed = Number(line.slice('out_time_us='.length)) / 1000;
        if (Number.isFinite(elapsed)) report(Math.floor(Math.min(1, Math.max(0, elapsed / probe.durationMs)) * 17) + 80);
      }
    });
    child.once('error', () => reject(new SubtitleProcessingError('RENDER_FAILED', true)));
    child.once('close', code => code === 0 ? resolve() : reject(new SubtitleProcessingError('RENDER_FAILED', true)));
  });
  return join(attempt, video);
}

export async function verifySubtitleVideo(output: string, probe: InputProbe, audio: Stream | undefined, signal: AbortSignal) {
  try {
    const { streams, format } = await readProbe(output, 'mp4', signal);
    const video = streams.find(stream => stream.codec_type === 'video');
    const sound = streams.find(stream => stream.codec_type === 'audio');
    const tolerance = Math.max(100, 2000 / probe.fps);
    if (video?.codec_name !== 'h264' || video.pix_fmt !== 'yuv420p' || video.width !== probe.width ||
        video.height !== probe.height || video.side_data_list?.some(item => !!item.rotation) ||
        streams.length !== (audio ? 2 : 1) || (audio && (sound?.codec_name !== 'aac' || sound.channels !== audio.channels)) ||
        !Number.isFinite(Number(format.duration)) ||
        Math.abs(Number(format.duration) * 1000 - probe.durationMs) > tolerance) throw new Error('Unexpected output');
  } catch {
    throw new SubtitleProcessingError('OUTPUT_INVALID');
  }
}
