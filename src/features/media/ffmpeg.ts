import { execFile, spawn } from 'node:child_process';
import { access, mkdtemp, rename, rm, stat } from 'node:fs/promises';
import { dirname, join } from 'node:path';
import { createInterface } from 'node:readline';
import { promisify } from 'node:util';
import { MAX_VIDEO_BYTES, MAX_VIDEO_SECONDS, mediaErrors, reframeGeometry, VIDEO_FRAMES } from './contract';
import type { AudioFormat, Mp4SourceFormat, TargetCompression, VideoOptions } from './contract';
import { YOUTUBE_MAX_BYTES, YoutubeLimitError } from './youtube-limits';

const exec = promisify(execFile);

type Stream = {
  index: number;
  codec_type: string;
  codec_name: string;
  pix_fmt?: string;
  sample_aspect_ratio?: string;
  color_transfer?: string;
  width: number;
  height: number;
  start_time?: string;
  duration?: string;
  avg_frame_rate?: string;
  channels?: number;
  sample_rate?: string;
  disposition?: { attached_pic?: number; default?: number };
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

export async function inspectInput(path: string, sourceFormat?: Mp4SourceFormat, extractingAudio = false) {
  const profile = sourceFormat ? conversionInputs[sourceFormat] : conversionInputs.mp4;
  const formatError = sourceFormat ? mediaErrors.conversionFormat : mediaErrors.format;
  const info = await probe(path, profile.demuxer).catch(() => { throw new MediaInputError(formatError); });
  const video = info.streams.find((stream) => stream.codec_type === 'video' && !stream.disposition?.attached_pic);
  const audioStreams = info.streams.filter(stream => stream.codec_type === 'audio');
  const audio = extractingAudio
    ? audioStreams.find(stream => stream.codec_name === 'aac' && stream.disposition?.default)
      ?? audioStreams.find(stream => stream.codec_name === 'aac')
    : audioStreams[0];
  const brand = info.format.tags?.major_brand ?? '';
  if (!video || !profile.video.includes(video.codec_name) || (audio && !profile.audio.includes(audio.codec_name)) ||
      ((!sourceFormat || sourceFormat === 'mp4') && !/^(isom|iso[2-9]|mp4[12]|avc1|dash|M4V )$/.test(brand)) ||
      (sourceFormat && ['smpte2084', 'arib-std-b67'].includes(video.color_transfer ?? ''))) {
    throw new MediaInputError(formatError);
  }
  if (extractingAudio) {
    if (!audioStreams.length) throw new MediaInputError(mediaErrors.audioMissing);
    if (!audio || (audio.channels !== 1 && audio.channels !== 2)) throw new MediaInputError(mediaErrors.audioUnsupported);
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
  return { video, audio, audioStreams, containerDuration,
    duration, fps, rotation, demuxer: profile.demuxer, converting: !!sourceFormat, rotated: Math.abs(rotation) % 180 === 90 };
}

type Input = Awaited<ReturnType<typeof inspectInput>>;

export async function checkOutput(path: string, seconds: number, input: Input, options: VideoOptions) {
  const info = await probe(path).catch(() => { throw new MediaInputError(mediaErrors.output); });
  const video = info.streams.find((stream) => stream.codec_type === 'video');
  const audio = info.streams.find((stream) => stream.codec_type === 'audio');
  const duration = Number(video?.duration ?? info.format.duration);
  const quarterTurn = options.tool === 'rotate' && options.degrees !== 180;
  const swapped = input.rotated !== quarterTurn;
  const expectedWidth = swapped ? input.video.height : input.video.width;
  const expectedHeight = swapped ? input.video.width : input.video.height;
  const wrongMute = options.tool === 'mute' && (audio || video?.width !== input.video.width ||
    video?.height !== input.video.height || (video.side_data_list?.find(data => data.rotation !== undefined)?.rotation ?? 0) !== input.rotation);
  const audioTracks = info.streams.filter(stream => stream.codec_type === 'audio');
  const wrongEditAudio = (options.tool === 'rotate' || options.tool === 'reframe') &&
    (audioTracks.length !== input.audioStreams.length || audioTracks.some((track, index) =>
      track.codec_name !== 'aac' || track.channels !== input.audioStreams[index].channels));
  const wrongConversion = (input.converting || options.tool === 'rotate') && (video?.pix_fmt !== 'yuv420p' || (!input.audio && !!audio) ||
    video?.width !== Math.ceil(expectedWidth / 2) * 2 || video?.height !== Math.ceil(expectedHeight / 2) * 2 ||
    video?.side_data_list?.some(data => !!data.rotation));
  const target = options.tool === 'compress' && options.preset === 'target';
  const inputAudioDuration = Number(input.audio?.duration);
  const outputAudioDuration = Number(audio?.duration);
  const wrongTarget = target && (video?.pix_fmt !== 'yuv420p' || (!input.audio && !!audio) ||
    video?.side_data_list?.some(data => !!data.rotation) ||
    (Number.isFinite(inputAudioDuration) &&
      (!Number.isFinite(outputAudioDuration) || Math.abs(outputAudioDuration - inputAudioDuration) > 0.15)));
  const durationTolerance = input.converting || target ? Math.max(0.1, 2 / input.fps) : Math.max(0.08, 1 / input.fps);
  const frame = options.tool === 'reframe' ? VIDEO_FRAMES[options.aspect] : undefined;
  const wrongFrame = frame && (video?.width !== frame.width || video?.height !== frame.height ||
    video.pix_fmt !== 'yuv420p' || video.sample_aspect_ratio !== '1:1' ||
    video.side_data_list?.some(data => !!data.rotation));
  if (wrongTarget || wrongFrame || wrongMute || wrongEditAudio || wrongConversion || video?.codec_name !== 'h264' ||
      (options.tool !== 'mute' && input.audio && audio?.codec_name !== 'aac') ||
      !Number.isFinite(duration) || Math.abs(duration - seconds) > durationTolerance) {
    throw new MediaInputError(mediaErrors.output);
  }
}

export async function extractAudio(
  source: string, output: string, input: Input, format: AudioFormat,
  cancelPath: string, expiresAt: number, onProgress: (value: number) => void,
) {
  const audio = input.audio;
  const seconds = Number(audio?.duration);
  if (!audio || !Number.isFinite(seconds) || seconds <= 0 || seconds > MAX_VIDEO_SECONDS + 0.01) {
    throw new MediaInputError(mediaErrors.audioUnsupported);
  }
  const wav = format === 'wav';
  const maxWavBytes = 120_000_000;
  if (wav && Math.ceil(seconds * 48_000) * (audio.channels ?? 2) * 2 + 4096 > maxWavBytes) {
    throw new MediaInputError(mediaErrors.limits);
  }
  const codec = wav ? 'pcm_s16le' : 'libmp3lame';
  await runEncode([
    '-hide_banner', '-nostdin', '-v', 'error', '-xerror', '-stats_period', '0.5', '-progress', 'pipe:1',
    '-protocol_whitelist', 'file', '-f', input.demuxer, '-threads', '2', '-i', source,
    '-map', `0:${audio.index}`, '-map_metadata', '-1', '-map_chapters', '-1',
    '-af', 'aresample=async=1:min_hard_comp=0.02', '-c:a', codec, ...(wav ? ['-ar', '48000', '-fs', String(maxWavBytes)] : ['-b:a', '192k']),
    '-f', format, output,
  ], seconds, cancelPath, expiresAt, onProgress);

  const result = await probe(output, format).catch(() => { throw new MediaInputError(mediaErrors.audioOutput); });
  const [track] = result.streams;
  const length = Number(track?.duration ?? result.format.duration);
  if (result.streams.length !== 1 || track?.codec_type !== 'audio' ||
      track.codec_name !== (wav ? 'pcm_s16le' : 'mp3') || track.channels !== audio.channels ||
      !Number.isFinite(length) || Math.abs(length - seconds) > (wav ? 0.05 : 0.15) ||
      (wav && (track.sample_rate !== '48000' || (await stat(output)).size > maxWavBytes))) {
    throw new MediaInputError(mediaErrors.audioOutput);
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
  const mute = options.tool === 'mute';
  const preserveAudio = options.tool === 'rotate' || options.tool === 'reframe';
  const rotationFilter = options.tool === 'rotate'
    ? { 90: 'transpose=clock', 180: 'hflip,vflip', 270: 'transpose=cclock' }[options.degrees]
    : '';
  const small = options.tool === 'compress' && options.preset === 'small';
  const width = input.rotated ? input.video.height : input.video.width;
  const height = input.rotated ? input.video.width : input.video.height;
  const landscape = width >= height;
  const maxWidth = Math.min(width, landscape ? 1280 : 720);
  const maxHeight = Math.min(height, landscape ? 720 : 1280);
  const even = 'pad=ceil(iw/2)*2:ceil(ih/2)*2';
  let filter = small && (maxWidth < width || maxHeight < height)
    ? `scale=${maxWidth}:${maxHeight}:force_original_aspect_ratio=decrease:force_divisible_by=2` : even;
  if (options.tool === 'reframe') {
    const [numerator, denominator] = (input.video.sample_aspect_ratio ?? '').split(':').map(Number);
    const sar = numerator > 0 && denominator > 0 ? numerator / denominator : 1;
    const displayAspect = (width / height) * (input.rotated ? 1 / sar : sar);
    const geometry = reframeGeometry(displayAspect, options);
    if (!geometry) throw new MediaInputError(mediaErrors.reframe);
    const { width: targetWidth, height: targetHeight, scaledWidth, scaledHeight, left, top } = geometry;
    const position = options.mode === 'fill'
      ? `crop=${targetWidth}:${targetHeight}:${left}:${top}`
      : `pad=${targetWidth}:${targetHeight}:${-left}:${-top}:black`;
    filter = `scale=${scaledWidth}:${scaledHeight},setsar=1,${position}`;
  }
  const args = [
    '-hide_banner', '-nostdin', '-v', 'error', '-xerror', '-stats_period', '0.5', '-progress', 'pipe:1',
    '-protocol_whitelist', 'file', '-f', input.demuxer, '-threads', '2',
    ...(trim ? ['-ss', String(options.start)] : []),
    '-i', source,
    ...(trim ? ['-t', String(length)] : []),
    '-map', `0:${input.video.index}`, ...(mute ? ['-an'] : preserveAudio ? ['-map', '0:a?']
      : input.audio ? ['-map', `0:${input.audio.index}`] : []),
    '-map_metadata', '-1', '-map_chapters', '-1',
    ...(mute ? ['-c:v', 'copy'] : [
      '-filter_threads', '2', '-vf', rotationFilter ? `${rotationFilter},${filter}` : filter,
      '-c:v', 'libx264', '-threads', '2', '-preset', 'fast', '-crf', trim ? '18' : small ? '30' : '21',
      '-pix_fmt', 'yuv420p', '-fps_mode', 'passthrough',
      ...(preserveAudio ? input.audioStreams.flatMap((track, index) =>
        track.codec_name === 'aac' ? [`-c:a:${index}`, 'copy'] : [`-c:a:${index}`, 'aac', `-b:a:${index}`, '160k'])
        : ['-c:a', 'aac', '-b:a', small ? '96k' : '160k', '-ac', '2']),
    ]),
    '-movflags', '+faststart', '-fs', String(MAX_VIDEO_BYTES * 2), output,
  ];

  return runEncode(args, length, cancelPath, expiresAt, onProgress);
}

// Reserve room for the muxer and AAC, then check the finished file against the exact byte limit.
export async function encodeTarget(
  source: string, output: string, input: Input, options: TargetCompression,
  cancelPath: string, deadline: number, onProgress: (value: number) => void,
) {
  const audioRate = input.audio ? 96_000 : 0;
  let bitrate = Math.floor(options.targetBytes * 8 * 0.95 / input.containerDuration) - audioRate;
  const minBitrate = 180_000;
  const shortSide = Math.min(input.video.width, input.video.height);
  const passDir = await mkdtemp(join(dirname(output), 'pass-'));
  let progress = 0;
  function report(value: number) {
    if (value <= progress) return;
    progress = value;
    onProgress(value);
  }

  try {
    for (let attempt = 0; attempt < 2 && bitrate >= minBitrate; attempt++) {
      const bitsPerFrame = bitrate / input.fps;
      const cap = bitsPerFrame >= 90_000 ? 1080 : bitsPerFrame >= 45_000 ? 720 : bitsPerFrame >= 19_000 ? 540 : 360;
      const edge = Math.max(2, Math.floor(Math.min(shortSide, cap) / 2) * 2);
      const landscape = input.rotated ? input.video.height >= input.video.width : input.video.width >= input.video.height;
      const filter = landscape ? `scale=-2:${edge}` : `scale=${edge}:-2`;
      const log = join(passDir, String(attempt));
      const args = [
        '-hide_banner', '-nostdin', '-v', 'error', '-xerror', '-stats_period', '0.5', '-progress', 'pipe:1',
        '-protocol_whitelist', 'file', '-f', input.demuxer, '-threads', '2', '-i', source,
        '-map', `0:${input.video.index}`, '-map_metadata', '-1', '-map_chapters', '-1',
        '-filter_threads', '2', '-vf', filter, '-c:v', 'libx264', '-threads', '2',
        '-preset', 'veryfast', '-pix_fmt', 'yuv420p', '-fps_mode', 'passthrough',
        '-b:v', String(bitrate), '-passlogfile', log,
      ];
      if (Date.now() >= deadline || await wasCancelled(cancelPath)) break;
      await runEncode([...args, '-pass', '1', '-an', '-f', 'null', '/dev/null'],
        input.duration, cancelPath, deadline, value => report(Math.floor(value * 0.4)));
      if (Date.now() >= deadline || await wasCancelled(cancelPath)) break;
      const audio = input.audio ? ['-map', `0:${input.audio.index}`, '-c:a', 'aac', '-b:a', String(audioRate), '-ac', '2'] : ['-an'];
      await runEncode([...args, '-pass', '2', ...audio, '-movflags', '+faststart',
        '-fs', String(MAX_VIDEO_BYTES * 2), '-y', output],
        input.duration, cancelPath, deadline, value => report(40 + Math.floor(value * 0.59)));
      const { size } = await stat(output);
      if (size <= options.targetBytes) return;
      bitrate = Math.floor(bitrate * options.targetBytes / size * 0.90);
    }
    throw new MediaInputError(mediaErrors.target);
  } catch (error) {
    if (Date.now() >= deadline) throw new MediaInputError(mediaErrors.target);
    throw error;
  } finally {
    await rm(passDir, { recursive: true, force: true });
  }
}

function mergeTimeline(input: Input) {
  if (!input.audio) return { duration: input.duration, videoDelay: 0, audioDelay: 0 };
  const videoStart = Number(input.video.start_time ?? 0);
  const audioStart = Number(input.audio.start_time ?? 0);
  const offset = Number.isFinite(videoStart) && Number.isFinite(audioStart) ? videoStart - audioStart : 0;
  const videoDelay = Math.max(0, offset);
  const audioDelay = Math.max(0, -offset);
  const audioDuration = Number(input.audio.duration);
  const audioEnd = Number.isFinite(audioDuration) ? audioDelay + audioDuration : input.containerDuration;
  const duration = Math.min(input.containerDuration, Math.max(videoDelay + input.duration, audioEnd));
  return { duration, videoDelay, audioDelay };
}

export async function mergeVideos(
  sources: string[], output: string, cancelPath: string, expiresAt: number, onProgress: (value: number) => void,
) {
  const inputs: Input[] = [];
  for (const [index, source] of sources.entries()) {
    if (Date.now() >= expiresAt || await wasCancelled(cancelPath)) throw new Error('Job ended');
    try {
      inputs.push(await inspectInput(source));
    } catch (error) {
      if (!(error instanceof MediaInputError)) throw error;
      throw new MediaInputError(`Clip ${index + 1} — ${error.message}`);
    }
  }
  const timelines = inputs.map(mergeTimeline);
  const duration = timelines.reduce((total, timeline) => total + timeline.duration, 0);
  if (duration > MAX_VIDEO_SECONDS + 0.01) throw new MediaInputError(mediaErrors.mergeDuration);
  const audio = inputs.some(input => input.audio);
  const filters: string[] = [];
  const segments: string[] = [];
  const mergeFps = 30;
  const totalFrames = Math.max(inputs.length, Math.round(duration * mergeFps));
  const seconds = totalFrames / mergeFps;
  let elapsed = 0;
  let startFrame = 0;
  for (const [index, input] of inputs.entries()) {
    const timeline = timelines[index];
    elapsed += timeline.duration;
    // Round the shared timeline and reserve at least one frame for each remaining clip.
    const endFrame = Math.min(totalFrames - (inputs.length - index - 1),
      Math.max(startFrame + 1, Math.round(elapsed * mergeFps)));
    const frames = endFrame - startFrame;
    startFrame = endFrame;
    const length = frames / mergeFps;
    const leadingFrames = Math.min(frames - 1, Math.round(timeline.videoDelay * mergeFps));
    filters.push(`[${index}:${input.video.index}]setpts=PTS-STARTPTS,fps=${mergeFps},` +
      "scale=w='max(2,trunc(min(1280,720*dar)/2)*2)':h='max(2,trunc(min(720,1280/dar)/2)*2)'," +
      `setsar=1,pad=1280:720:(ow-iw)/2:(oh-ih)/2,format=yuv420p,` +
      `tpad=start=${leadingFrames}:stop_mode=clone:stop=-1,trim=end_frame=${frames}[v${index}]`);
    segments.push(`[v${index}]`);
    if (audio) {
      const source = input.audio
        ? `[${index}:${input.audio.index}]asetpts=PTS-STARTPTS+${timeline.audioDelay}/TB,` +
          'aresample=48000:async=1:first_pts=0,aformat=channel_layouts=stereo,apad'
        : 'anullsrc=r=48000:cl=stereo';
      filters.push(`${source},atrim=duration=${length}[a${index}]`);
      segments.push(`[a${index}]`);
    }
  }
  filters.push(`${segments.join('')}concat=n=${inputs.length}:v=1:a=${Number(audio)}[v]${audio ? '[a]' : ''}`);
  const args = [
    '-hide_banner', '-nostdin', '-v', 'error', '-xerror', '-stats_period', '0.5', '-progress', 'pipe:1',
    ...sources.flatMap(source => ['-protocol_whitelist', 'file', '-f', 'mov', '-threads', '2', '-i', source]),
    '-filter_complex_threads', '2', '-filter_complex', filters.join(';'), '-map', '[v]',
    ...(audio ? ['-map', '[a]', '-c:a', 'aac', '-b:a', '160k'] : []),
    '-map_metadata', '-1', '-map_chapters', '-1', '-c:v', 'libx264', '-threads', '2', '-preset', 'fast',
    '-crf', '21', '-pix_fmt', 'yuv420p', '-r', String(mergeFps), '-movflags', '+faststart', '-fs', String(MAX_VIDEO_BYTES * 2), output,
  ];
  await runEncode(args, seconds, cancelPath, expiresAt, onProgress);
  const merged = await inspectInput(output);
  if (merged.video.width !== 1280 || merged.video.height !== 720 || merged.fps !== mergeFps ||
    merged.video.pix_fmt !== 'yuv420p' || !!merged.audio !== audio || Math.abs(merged.duration - seconds) > 0.1) {
    throw new MediaInputError(mediaErrors.output);
  }
}

export async function prepareYoutubeMp4(
  source: string, output: string, cancelPath: string, expiresAt: number, onProgress: (value: number) => void = () => {},
  options?: { allowSilent: boolean; verifyDecode?: boolean; inputFormat?: 'mov' | 'mpegts' },
) {
  if ((await stat(source)).size > YOUTUBE_MAX_BYTES || Date.now() >= expiresAt) throw new YoutubeLimitError();
  const inputFormat = options?.inputFormat ?? 'mov';
  const info = await probe(source, inputFormat);
  const video = info.streams.find(stream => stream.codec_type === 'video' && !stream.disposition?.attached_pic);
  const audio = info.streams.find(stream => stream.codec_type === 'audio');
  const duration = Number(info.format.duration);
  if (!video || (!audio && !options?.allowSilent) || !Number.isFinite(duration) || duration <= 0 ||
      (options && (!video.width || !video.height || video.width * video.height > 3840 * 2160))) {
    throw new MediaInputError(mediaErrors.output);
  }
  if (Date.now() >= expiresAt) throw new YoutubeLimitError();
  if (await wasCancelled(cancelPath)) throw new Error(mediaErrors.output);
  const copyVideo = video.codec_name === 'h264' && video.pix_fmt === 'yuv420p';
  const copyAudio = !audio || audio.codec_name === 'aac';
  if (copyVideo && copyAudio && inputFormat === 'mov') {
    if (options?.allowSilent || options?.verifyDecode) {
      await runEncode([
        '-hide_banner', '-nostdin', '-loglevel', 'error', '-xerror', '-progress', 'pipe:1',
        '-protocol_whitelist', 'file', '-threads', '2', '-f', inputFormat, '-i', source,
        '-map', `0:${video.index}`, ...(audio ? ['-map', `0:${audio.index}`] : []),
        ...(options.verifyDecode ? [] : ['-c', 'copy']), '-f', 'null', '-',
      ], duration, cancelPath, expiresAt, onProgress);
    }
    await rename(source, output);
    return Boolean(audio);
  }

  onProgress(0);
  try {
    await runEncode([
      '-hide_banner', '-nostdin', '-loglevel', 'error', '-xerror', '-stats_period', '0.5', '-progress', 'pipe:1', '-protocol_whitelist', 'file', '-f', inputFormat, '-i', source,
      '-map', `0:${video.index}`, ...(audio ? ['-map', `0:${audio.index}`] : []),
      ...(copyVideo ? ['-c:v', 'copy'] : [
        '-vf', 'pad=ceil(iw/2)*2:ceil(ih/2)*2',
        '-c:v', 'libx264', '-threads', '2', '-preset', 'veryfast', '-pix_fmt', 'yuv420p',
      ]),
      '-c:a', copyAudio ? 'copy' : 'aac', '-movflags', '+faststart', '-fs', String(YOUTUBE_MAX_BYTES + 1), output,
    ], duration, cancelPath, expiresAt, onProgress);
  } catch (error) {
    if (Date.now() >= expiresAt) throw new YoutubeLimitError();
    throw error;
  }
  if ((await stat(output)).size > YOUTUBE_MAX_BYTES) throw new YoutubeLimitError();
  const result = await probe(output);
  if (!result.streams.some(stream => stream.codec_type === 'video' && stream.codec_name === 'h264' && stream.pix_fmt === 'yuv420p') ||
      result.streams.some(stream => stream.codec_type === 'audio' && stream.codec_name === 'aac') !== Boolean(audio) ||
      Math.abs(Number(result.format.duration) - duration) > 1) {
    throw new MediaInputError(mediaErrors.output);
  }
  if (Date.now() >= expiresAt) throw new YoutubeLimitError();
  await rm(source);
  return Boolean(audio);
}

function runEncode(
  args: string[], length: number, cancelPath: string, expiresAt: number, onProgress: (value: number) => void,
  limitMs = 5 * 60_000,
) {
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
    const deadline = setTimeout(stop, Math.min(limitMs, Math.max(1, expiresAt - Date.now())));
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
