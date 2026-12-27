import { spawn } from 'node:child_process';
import { mkdtemp, rm } from 'node:fs/promises';
import { basename, join } from 'node:path';
import { Worker } from 'bullmq';
import Redis from 'ioredis';
import { jobRedis, JOB_SWEEP, REDIS_URL } from '../job-runtime/queue';
import { cleanExpiredJobs } from '../job-runtime/storage';
import { EDITABLE_PPTX_DIR, EDITABLE_PPTX_QUEUE, PPTX_DIR, PPTX_QUEUE } from './jobs';
import { pptxArgs, parsePptxResult } from './processing';
import type { PptxData, PptxResult } from './jobs';

const editable = process.env.PPTX_WORKER_MODE === 'editable';
const root = editable ? EDITABLE_PPTX_DIR : PPTX_DIR;
const queue = editable ? EDITABLE_PPTX_QUEUE : PPTX_QUEUE;
function execute(command: string, args: string[], timeout: number): Promise<{ stdout: string }> {
  return new Promise((resolve, reject) => {
    const child = spawn(command, args, { detached: true, stdio: ['ignore', 'pipe', 'ignore'] });
    let stdout = ''; let failure = '';
    const kill = (reason: string) => {
      failure ||= reason;
      if (child.pid) { try { process.kill(-child.pid, 'SIGKILL'); } catch {} }
    };
    const deadline = setTimeout(() => kill('PPTX process timeout'), timeout);
    child.stdout.on('data', (chunk: Buffer) => {
      stdout += chunk.toString();
      if (Buffer.byteLength(stdout) > 16_384) kill('Invalid PPTX output');
    });
    child.once('error', error => { clearTimeout(deadline); reject(error); });
    child.once('close', code => {
      clearTimeout(deadline);
      if (code !== 0 || failure) { kill(failure || 'PPTX process failed'); reject(new Error(failure)); }
      else resolve({ stdout });
    });
  });
}
const connection = new Redis(REDIS_URL, { maxRetriesPerRequest: null });
const worker = new Worker<PptxData, PptxResult>(queue, async (job) => {
  const id = job.id;
  if (!id || !/^[a-f0-9]{64}$/.test(id) || Date.now() >= job.data.expiresAt) throw new Error('PPTX job expired');
  const extraArgs = pptxArgs(job.data.processingVersion, editable);
  const dir = join(root, id);
  const attempt = await mkdtemp(join(dir, 'attempt-'));
  try {
    const timeout = Math.min(90_000, job.data.expiresAt - Date.now());
    if (timeout < 1) throw new Error('PPTX job expired');
    const { stdout } = await execute('/opt/pptx/bin/python', [
      editable ? 'src/features/pdf-pptx/editable.py' : 'src/features/pdf-pptx/render.py', join(dir, 'source'), join(attempt, 'out.pptx'), job.data.layout, ...extraArgs,
    ], timeout);
    const result = parsePptxResult(stdout, job.data.processingVersion, editable);
    if (Date.now() >= job.data.expiresAt) throw new Error('PPTX job expired');
    return { attempt: basename(attempt), ...result };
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
