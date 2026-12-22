import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { MAX_VIDEO_SECONDS } from '../contract';

export type SubtitleFormat = 'mp4' | 'mkv';
export type Track = { id: number; language?: string; title?: string; default?: boolean };
export type Stream = {
  index: number;
  codec_name: string;
  codec_type: string;
  width?: number;
  height?: number;
  channels?: number;
  pix_fmt?: string;
  color_transfer?: string;
  start_time?: string;
  duration?: string;
  avg_frame_rate?: string;
  sample_aspect_ratio?: string;
  side_data_list?: { rotation?: number }[];
  disposition?: { default?: number; attached_pic?: number };
  tags?: { language?: string; title?: string };
};

type Probe = { streams: Stream[]; format: { duration?: string; start_time?: string } };
export type InputProbe = {
  video: Stream; audio: Stream[]; text: Stream[]; hasImages: boolean; unrecognizedSubtitle: boolean;
  hasAudio: boolean; durationMs: number; startMs: number; fps: number; width: number; height: number;
};

export class SubtitleProcessingError extends Error {
  constructor(readonly code: string, readonly retryable = false) { super(code); }
}

const exec = promisify(execFile);

export function mediaCommand(binary: string, args: string[], signal: AbortSignal, timeout = 30_000, maxBuffer = 4_000_000) {
  return exec(binary, args, { signal, timeout, maxBuffer, encoding: 'utf8' });
}

export function inputArgs(file: string, format: SubtitleFormat) {
  return ['-protocol_whitelist', 'file', '-threads', '2', '-f', format === 'mp4' ? 'mov' : 'matroska', '-i', file];
}

export async function readProbe(file: string, format: SubtitleFormat, signal: AbortSignal): Promise<Probe> {
  const { stdout } = await mediaCommand('ffprobe', ['-v', 'error', ...inputArgs(file, format),
    '-show_format', '-show_streams', '-of', 'json'], signal, 10_000, 1_000_000);
  return JSON.parse(stdout) as Probe;
}

const textCodecs = new Set(['mov_text', 'subrip', 'ass', 'ssa', 'webvtt']);
const bitmapCodecs = new Set(['hdmv_pgs_subtitle', 'dvd_subtitle', 'dvb_subtitle', 'xsub']);

export async function inspectSubtitleVideo(file: string, format: SubtitleFormat, signal: AbortSignal): Promise<InputProbe> {
  const metadata = await readProbe(file, format, signal).catch(() => { throw new SubtitleProcessingError('UNSUPPORTED_CODEC'); });
  const video = metadata.streams.find(stream => stream.codec_type === 'video' && !stream.disposition?.attached_pic);
  if (!video || !(video.codec_name === 'h264' || (format === 'mkv' && video.codec_name === 'vp9')) ||
      ['smpte2084', 'arib-std-b67'].includes(video.color_transfer ?? '')) throw new SubtitleProcessingError('UNSUPPORTED_CODEC');
  const audios = metadata.streams.filter(stream => stream.codec_type === 'audio');
  const audio = audios.filter(stream => (stream.codec_name === 'aac' || (format === 'mkv' && stream.codec_name === 'opus')) &&
    (stream.channels === 1 || stream.channels === 2));
  const subtitles = metadata.streams.filter(stream => stream.codec_type === 'subtitle');
  const text = subtitles.filter(stream => textCodecs.has(stream.codec_name));
  const hasImages = subtitles.some(stream => bitmapCodecs.has(stream.codec_name));
  const unrecognizedSubtitle = subtitles.some(stream => !textCodecs.has(stream.codec_name) && !bitmapCodecs.has(stream.codec_name));
  const durationMs = Math.round(1000 * Number(metadata.format.duration));
  const startMs = Math.round(1000 * (Number(metadata.format.start_time) || 0));
  const [numerator, denominator] = (video.avg_frame_rate ?? '').split('/').map(Number);
  const fps = numerator / denominator;
  const rawWidth = video.width ?? 0;
  const rawHeight = video.height ?? 0;
  const rotation = Math.abs(video.side_data_list?.find(item => item.rotation !== undefined)?.rotation ?? 0);
  if (!Number.isFinite(durationMs) || durationMs <= 0 || durationMs > MAX_VIDEO_SECONDS * 1000 ||
      !Number.isFinite(fps) || fps <= 0 || fps > 60.001 || rotation % 90 !== 0 ||
      Math.max(rawWidth, rawHeight) > 1920 || Math.min(rawWidth, rawHeight) > 1080 ||
      Math.min(rawWidth, rawHeight) < 2 || metadata.streams.length > 100) throw new SubtitleProcessingError('VIDEO_LIMIT');
  const [sarWidth, sarHeight] = (video.sample_aspect_ratio ?? '1:1').split(':').map(Number);
  const sar = sarWidth > 0 && sarHeight > 0 ? sarWidth / sarHeight : 1;
  const displayWidth = Math.round(rawWidth * sar);
  const [width, height] = rotation % 180 ? [rawHeight, displayWidth] : [displayWidth, rawHeight];
  if (Math.max(width, height) > 1920 || Math.min(width, height) > 1080 || Math.min(width, height) < 2) {
    throw new SubtitleProcessingError('VIDEO_LIMIT');
  }
  return { video, audio, text, hasImages, unrecognizedSubtitle, hasAudio: audios.length > 0, durationMs, startMs, fps,
    width: Math.ceil(width / 2) * 2, height: Math.ceil(height / 2) * 2 };
}

export function track(stream: Stream): Track {
  const metadata = (value?: string) => value?.replace(/[\p{Cc}\u202a-\u202e\u2066-\u2069]/gu, '').trim().slice(0, 128) || undefined;
  return { id: stream.index, language: metadata(stream.tags?.language), title: metadata(stream.tags?.title),
    default: !!stream.disposition?.default };
}
