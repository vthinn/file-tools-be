import { resolve } from 'node:path';
import type { Queue } from 'bullmq';
import { createJobQueue } from '../job-runtime/queue';
import type { VideoOptions } from './contract';

export const MEDIA_QUEUE = 'video-mp4';
export const MEDIA_DIR = resolve(process.env.MEDIA_JOB_DIR ?? '.media-jobs');
export const VIDEO_SOURCE = 'input/source.mp4';

export type MediaOptions = VideoOptions | { tool: 'youtube'; videoId: string };
export type MediaData = { session?: string; expiresAt: number; options: MediaOptions; clipCount?: number };
export type MediaResult = { file: string; inputBytes: number; outputBytes: number; inputHadAudio?: boolean };

export function mediaQueue() {
  const state = globalThis as typeof globalThis & { mediaQueue?: Queue<MediaData, MediaResult> };
  return state.mediaQueue ??= createJobQueue<MediaData, MediaResult>(MEDIA_QUEUE);
}

export const videoConvertEnabled = () => process.env.VIDEO_CONVERT_ENABLED === '1';

export const MERGE_MANIFEST = 'input/merge.json';
export const mergeClipName = (index: number) => `clip-${index}.mp4`;
export const videoMergeEnabled = () => process.env.VIDEO_MERGE_ENABLED === '1';

export const videoEditsEnabled = () => process.env.VIDEO_EDITS_ENABLED === '1';

export const videoTargetCompressionEnabled = () => process.env.VIDEO_TARGET_COMPRESSION_ENABLED === '1';

export const videoAudioExtractEnabled = () => process.env.VIDEO_AUDIO_EXTRACT_ENABLED === '1';

export const videoReframeEnabled = () => process.env.VIDEO_REFRAME_ENABLED === '1';
