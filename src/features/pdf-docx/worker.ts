import { execFile } from 'node:child_process';
import { mkdtemp, rm } from 'node:fs/promises';
import { basename, join } from 'node:path';
import { promisify } from 'node:util';
import { Worker } from 'bullmq';
import Redis from 'ioredis';
import { jobRedis, JOB_SWEEP, REDIS_URL } from '../job-runtime/queue';
import { cleanExpiredJobs } from '../job-runtime/storage';
import { DOCX_DIR, DOCX_QUEUE } from './jobs';
import type { DocxData, DocxResult } from './jobs';

const execute = promisify(execFile);
const connection = new Redis(REDIS_URL, { maxRetriesPerRequest: null });
const worker = new Worker<DocxData, DocxResult>(DOCX_QUEUE, async (job) => {
  const id = job.id;
  if (!id || !/^[a-f0-9]{64}$/.test(id) || Date.now() >= job.data.expiresAt) throw new Error('DOCX job expired');
  const dir = join(DOCX_DIR, id);
  const attempt = await mkdtemp(join(dir, 'attempt-'));
  try {
    const timeout = Math.min(180_000, job.data.expiresAt - Date.now());
    if (timeout < 1) throw new Error('DOCX job expired');
    const { stdout } = await execute('/opt/docx/bin/python', [
      'src/features/pdf-docx/convert.py', join(dir, 'source'), join(attempt, 'out.docx'),
    ], { timeout, killSignal: 'SIGKILL', maxBuffer: 16_384, env: { ...process.env, OMP_THREAD_LIMIT: '1' } });
    const { pages, scanPages, emptyPages, error } = JSON.parse(stdout);
    if (error) throw new Error('DOCX: ' + error);
    if (!Number.isInteger(pages) || Date.now() >= job.data.expiresAt) throw new Error('Invalid or expired DOCX result');
    return { attempt: basename(attempt), pages, scanPages, emptyPages };
  } catch (error) {
    await rm(attempt, { recursive: true, force: true });
    throw error;
  }
}, { connection, concurrency: 1 });
worker.on('error', () => console.error('DOCX queue error'));
const sweep = () => void cleanExpiredJobs(DOCX_DIR, 'source').catch(() => console.error('DOCX cleanup failed'));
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
