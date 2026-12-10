import { execFile } from 'node:child_process';
import { mkdtemp, rm } from 'node:fs/promises';
import { basename, join } from 'node:path';
import { promisify } from 'node:util';
import { Worker } from 'bullmq';
import Redis from 'ioredis';
import { jobRedis, JOB_SWEEP, REDIS_URL } from '../job-runtime/queue';
import { cleanExpiredJobs } from '../job-runtime/storage';
import { EDITABLE_PPTX_DIR, EDITABLE_PPTX_QUEUE, PPTX_DIR, PPTX_QUEUE } from './jobs';
import type { PptxData, PptxResult } from './jobs';

const editable = process.env.PPTX_WORKER_MODE === 'editable';
const root = editable ? EDITABLE_PPTX_DIR : PPTX_DIR;
const queue = editable ? EDITABLE_PPTX_QUEUE : PPTX_QUEUE;
const execute = promisify(execFile);
const connection = new Redis(REDIS_URL, { maxRetriesPerRequest: null });
const worker = new Worker<PptxData, PptxResult>(queue, async (job) => {
  const id = job.id;
  if (!id || !/^[a-f0-9]{64}$/.test(id) || Date.now() >= job.data.expiresAt) throw new Error('PPTX job expired');
  const dir = join(root, id);
  const attempt = await mkdtemp(join(dir, 'attempt-'));
  try {
    const timeout = Math.min(90_000, job.data.expiresAt - Date.now());
    if (timeout < 1) throw new Error('PPTX job expired');
    const { stdout } = await execute('/opt/pptx/bin/python', [
      editable ? 'src/features/pdf-pptx/editable.py' : 'src/features/pdf-pptx/render.py', join(dir, 'source'), join(attempt, 'out.pptx'), job.data.layout,
    ], { timeout, killSignal: 'SIGKILL', maxBuffer: 16_384 });
    const { slides, error } = JSON.parse(stdout);
    if (error) throw new Error('PPTX: ' + error);
    if (!Number.isInteger(slides) || Date.now() >= job.data.expiresAt) throw new Error('Invalid or expired PPTX result');
    return { attempt: basename(attempt), slides };
  } catch (error) {
    await rm(attempt, { recursive: true, force: true });
    throw error;
  }
}, { connection, concurrency: 1 });
worker.on('error', () => console.error('PPTX queue error'));
const sweep = () => void cleanExpiredJobs(root, 'source').catch(() => console.error('PPTX cleanup failed'));
sweep();
const timer = setInterval(sweep, JOB_SWEEP);
async function stop() {
  clearInterval(timer);
  await worker.close();
  connection.disconnect();
  jobRedis().disconnect();
}
process.once('SIGTERM', () => void stop());
process.once('SIGINT', () => void stop());
