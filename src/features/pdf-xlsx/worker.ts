import { execFile } from 'node:child_process';
import { mkdtemp, rm } from 'node:fs/promises';
import { basename, join } from 'node:path';
import { promisify } from 'node:util';
import { Worker } from 'bullmq';
import Redis from 'ioredis';
import { jobRedis, JOB_SWEEP, REDIS_URL } from '../job-runtime/queue';
import { cleanExpiredJobs } from '../job-runtime/storage';
import { SCAN_XLSX_DIR, SCAN_XLSX_QUEUE, XLSX_DIR, XLSX_QUEUE } from './jobs';
import type { XlsxData, XlsxResult } from './jobs';

const scan = process.env.XLSX_WORKER_MODE === 'scan';
const root = scan ? SCAN_XLSX_DIR : XLSX_DIR;
const queue = scan ? SCAN_XLSX_QUEUE : XLSX_QUEUE;
const execute = promisify(execFile);
const connection = new Redis(REDIS_URL, { maxRetriesPerRequest: null });
const worker = new Worker<XlsxData, XlsxResult>(queue, async (job) => {
  const id = job.id;
  if (!id || !/^[a-f0-9]{64}$/.test(id) || Date.now() >= job.data.expiresAt) throw new Error('XLSX job expired');
  const dir = join(root, id);
  const attempt = await mkdtemp(join(dir, 'attempt-'));
  try {
    const timeout = Math.min(scan ? 160_000 : 90_000, job.data.expiresAt - Date.now());
    if (timeout < 1) throw new Error('XLSX job expired');
    const { stdout } = await execute('/opt/xlsx/bin/python', [
      scan ? 'src/features/pdf-xlsx/scan.py' : 'src/features/pdf-xlsx/convert.py', join(dir, 'source'), join(attempt, 'out.xlsx'), job.data.range,
      ...(scan ? [job.data.language ?? 'vie'] : []),
    ], { timeout, killSignal: 'SIGKILL', maxBuffer: 16_384, env: { ...process.env, OMP_THREAD_LIMIT: '1' } });
    const { tables, skipped, review, error } = JSON.parse(stdout);
    if (error) throw new Error('XLSX: ' + error);
    if (!Number.isInteger(tables) || Date.now() >= job.data.expiresAt) throw new Error('Invalid or expired XLSX result');
    return { attempt: basename(attempt), tables, skipped, review };
  } catch (error) {
    await rm(attempt, { recursive: true, force: true });
    throw error;
  }
}, { connection, concurrency: 1 });
worker.on('error', () => console.error('XLSX queue error'));
const sweep = () => void cleanExpiredJobs(root, 'source').catch(() => console.error('XLSX cleanup failed'));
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
