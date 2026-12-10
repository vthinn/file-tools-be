import { execFile, spawn } from 'node:child_process';
import { access } from 'node:fs/promises';
import { createInterface } from 'node:readline';
import { promisify } from 'node:util';
import { MAX_VIDEO_BYTES, MAX_VIDEO_SECONDS, mediaErrors } from './contract';
import type { Mp4SourceFormat, VideoOptions } from './contract';

const exec = promisify(execFile);

type Stream = {
  index: number;
  codec_type: string;
  codec_name: string;
  pix_fmt?: string;
  color_transfer?: string;
  width: number;
  height: number;
  duration?: string;
  avg_frame_rate?: string;
  disposition?: { attached_pic?: number };
  side_data_list?: { rotation?: number }[];
};

type Probe = { streams: Stream[]; format: { duration: string; tags?: { major_brand?: string } } };

export class MediaInputError extends Error {}

async function probe(path: string, demuxer = 'mov'): Promise<Probe> {
  const { stdout } = await exec('ffprobe', [
    '-v', 'error', '-protocol_whitelist', 'file', '-f', demuxer,
    '-show_streams', '-show_format', '-of', 'json', path,
  ], { timeout: 10_000, maxBuffer: 512_000 });
  return JSON.parse(stdout);
}

const conversionInputs = {
  mp4: { demuxer: 'mov', video: ['h264'], audio: ['aac'] },
  mov: { demuxer: 'mov', video: ['h264'], audio: ['aac', 'pcm_s16le', 'pcm_s16be'] },
  avi: { demuxer: 'avi', video: ['mpeg4'], audio: ['mp3', 'pcm_s16le'] },
  mkv: { demuxer: 'matroska', video: ['h264', 'vp9'], audio: ['aac', 'opus'] },
  webm: { demuxer: 'matroska', video: ['vp8', 'vp9'], audio: ['opus', 'vorbis'] },
};

export async function inspectInput(path: string, sourceFormat?: Mp4SourceFormat) {
  const profile = sourceFormat ? conversionInputs[sourceFormat] : conversionInputs.mp4;
  const formatError = sourceFormat ? mediaErrors.conversionFormat : mediaErrors.format;
  const info = await probe(path, profile.demuxer).catch(() => { throw new MediaInputError(formatError); });
  const video = info.streams.find((stream) => stream.codec_type === 'video' && !stream.disposition?.attached_pic);
  const audio = info.streams.find((stream) => stream.codec_type === 'audio');
  const brand = info.format.tags?.major_brand ?? '';
  if (!video || !profile.video.includes(video.codec_name) || (audio && !profile.audio.includes(audio.codec_name)) ||
      ((!sourceFormat || sourceFormat === 'mp4') && !/^(isom|iso[2-9]|mp4[12]|avc1|dash|M4V )$/.test(brand)) ||
      (sourceFormat && ['smpte2084', 'arib-std-b67'].includes(video.color_transfer ?? ''))) {
    throw new MediaInputError(formatError);
  }
  const containerDuration = Number(info.format.duration);
  const duration = Math.min(containerDuration, Number(video.duration ?? containerDuration));
  const [frames, seconds] = (video.avg_frame_rate ?? '').split('/').map(Number);
  const fps = frames / seconds;
  if (!Number.isFinite(duration) || duration <= 0 || containerDuration > MAX_VIDEO_SECONDS + 0.01 ||
      Math.max(video.width, video.height) > 1920 || Math.min(video.width, video.height) > 1080 ||
      !Number.isFinite(fps) || fps <= 0 || fps > 60.01) {
    throw new MediaInputError(mediaErrors.limits);
  }
  const rotation = video.side_data_list?.find((data) => data.rotation !== undefined)?.rotation ?? 0;
  return { video, audio, duration, fps, demuxer: profile.demuxer, converting: !!sourceFormat, rotated: Math.abs(rotation) % 180 === 90 };
}

type Input = Awaited<ReturnType<typeof inspectInput>>;

export async function checkOutput(path: string, seconds: number, input: Input) {
  const info = await probe(path).catch(() => { throw new MediaInputError(mediaErrors.output); });
  const video = info.streams.find((stream) => stream.codec_type === 'video');
  const audio = info.streams.find((stream) => stream.codec_type === 'audio');
  const duration = Number(video?.duration ?? info.format.duration);
  const expectedWidth = input.rotated ? input.video.height : input.video.width;
  const expectedHeight = input.rotated ? input.video.width : input.video.height;
  const wrongConversion = input.converting && (video?.pix_fmt !== 'yuv420p' || (!input.audio && !!audio) ||
    video?.width !== Math.ceil(expectedWidth / 2) * 2 || video?.height !== Math.ceil(expectedHeight / 2) * 2 ||
    video?.side_data_list?.some(data => !!data.rotation));
  if (wrongConversion || video?.codec_name !== 'h264' || (input.audio && audio?.codec_name !== 'aac') ||
      !Number.isFinite(duration) || Math.abs(duration - seconds) > Math.max(input.converting ? 0.1 : 0.08, (input.converting ? 2 : 1) / input.fps)) {
    throw new MediaInputError(mediaErrors.output);
  }
}

export async function wasCancelled(path: string) {
  return access(path).then(() => true, () => false);
}

export function encode(
  source: string, output: string, input: Input, options: VideoOptions, length: number,
  cancelPath: string, expiresAt: number, onProgress: (value: number) => void,
) {
  const trim = options.tool === 'trim';
  const small = options.tool === 'compress' && options.preset === 'small';
  const width = input.rotated ? input.video.height : input.video.width;
  const height = input.rotated ? input.video.width : input.video.height;
  const landscape = width >= height;
  const maxWidth = Math.min(width, landscape ? 1280 : 720);
  const maxHeight = Math.min(height, landscape ? 720 : 1280);
  const even = 'pad=ceil(iw/2)*2:ceil(ih/2)*2';
  const filter = small && (maxWidth < width || maxHeight < height)
    ? `scale=${maxWidth}:${maxHeight}:force_original_aspect_ratio=decrease:force_divisible_by=2` : even;
  const args = [
    '-hide_banner', '-nostdin', '-v', 'error', '-xerror', '-stats_period', '0.5', '-progress', 'pipe:1',
    '-protocol_whitelist', 'file', '-f', input.demuxer, '-threads', '2',
    ...(trim ? ['-ss', String(options.start)] : []),
    '-i', source,
    ...(trim ? ['-t', String(length)] : []),
    '-map', `0:${input.video.index}`, ...(input.audio ? ['-map', `0:${input.audio.index}`] : []),
    '-map_metadata', '-1', '-map_chapters', '-1',
    '-filter_threads', '2', '-vf', filter, '-c:v', 'libx264', '-threads', '2',
    '-preset', 'fast', '-crf', trim ? '18' : small ? '30' : '21', '-pix_fmt', 'yuv420p', '-fps_mode', 'passthrough',
    '-c:a', 'aac', '-b:a', small ? '96k' : '160k', '-ac', '2',
    '-movflags', '+faststart', '-fs', String(MAX_VIDEO_BYTES * 2), output,
  ];

  return new Promise<void>((resolve, reject) => {
    const child = spawn('ffmpeg', args, { detached: true, stdio: ['ignore', 'pipe', 'ignore'] });
    const lines = createInterface({ input: child.stdout });
    let stopped = false;
    let last = 0;
    function stop() {
      if (stopped) return;
      stopped = true;
      if (child.pid) {
        try { process.kill(-child.pid, 'SIGKILL'); } catch { child.kill('SIGKILL'); }
      }
    }
    const deadline = setTimeout(stop, Math.min(5 * 60_000, Math.max(1, expiresAt - Date.now())));
    const cancellation = setInterval(() => {
      void wasCancelled(cancelPath).then((cancelled) => { if (cancelled) stop(); });
    }, 500);
    lines.on('line', (line) => {
      if (!line.startsWith('out_time_us=')) return;
      const value = Math.min(99, Math.floor(Number(line.slice(12)) / 10_000 / length));
      if (value > last) {
        last = value;
        onProgress(value);
      }
    });
    function cleanup() {
      lines.close();
      clearTimeout(deadline);
      clearInterval(cancellation);
    }
    child.once('error', (error) => { cleanup(); reject(error); });
    child.once('close', (code) => {
      cleanup();
      if (!stopped && code === 0) resolve();
      else reject(new Error(mediaErrors.output));
    });
  });
}
