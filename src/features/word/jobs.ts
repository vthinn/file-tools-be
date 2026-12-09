import { resolve } from 'node:path';
import type { OfficeFormat, OfficeOptions } from './contract';
import type { Queue } from 'bullmq';
import { createJobQueue } from '../job-runtime/queue';

export { REDIS_URL, jobId } from '../job-runtime/queue';

export const QUEUE_NAME = 'word-to-pdf';
export const JOB_DIR = resolve(process.env.WORD_JOB_DIR ?? '.word-jobs');

export type WordData = { session?: string; expiresAt: number; office?: OfficeOptions };
export type WordResult = { file: string };

export function wordQueue() {
  const state = globalThis as typeof globalThis & { wordQueue?: Queue<WordData, WordResult> };
  return state.wordQueue ??= createJobQueue<WordData, WordResult>(QUEUE_NAME);
}

export function inputName(format: OfficeFormat) {
  return `source.${format}`;
}
