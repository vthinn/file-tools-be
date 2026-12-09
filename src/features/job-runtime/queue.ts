import { createHash } from 'node:crypto';
import { Queue } from 'bullmq';
import Redis from 'ioredis';

function positiveSeconds(value: string | undefined, fallback: number) {
  const seconds = Number(value);
  return Number.isSafeInteger(seconds) && seconds > 0 && seconds <= 86_400 ? seconds : fallback;
}

export const JOB_TTL = positiveSeconds(process.env.JOB_TTL_SECONDS, 3600) * 1000;
export const JOB_SWEEP = positiveSeconds(process.env.JOB_SWEEP_SECONDS, 60) * 1000;
export const REDIS_URL = process.env.REDIS_URL ?? 'redis://127.0.0.1:6379';

export function jobRedis() {
  const state = globalThis as typeof globalThis & { jobRedis?: Redis };
  if (!state.jobRedis) {
    state.jobRedis = new Redis(REDIS_URL, {
      maxRetriesPerRequest: 1, connectTimeout: 2000, commandTimeout: 4000,
    });
    state.jobRedis.on('error', () => {});
  }
  return state.jobRedis;
}

export function createJobQueue<Data, Result>(name: string) {
  const queue = new Queue<Data, Result>(name, {
    connection: jobRedis(),
    defaultJobOptions: {
      attempts: 2,
      backoff: { type: 'fixed', delay: 2000 },
      removeOnComplete: { age: 86400 },
      removeOnFail: { age: 86400 },
    },
  });
  queue.on('error', () => {});
  return queue;
}

export function jobId(request: Request) {
  const token = request.headers.get('x-job-token') ?? '';
  if (!/^[a-f0-9]{64}$/.test(token)) return null;
  return createHash('sha256').update(token).digest('hex');
}

export function jobState(expiresAt: number, raw: string) {
  if (Date.now() >= expiresAt) return 'expired';
  if (raw === 'active') return 'running';
  if (raw === 'completed') return 'ready';
  if (raw === 'failed') return 'failed';
  return 'queued';
}
