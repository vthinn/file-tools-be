import { validateResourcePolicy } from '../job-runtime/pdf-resources';
import { executePdfResource, runResourcePreflight } from '../job-runtime/pdf-resource-execute';
import { spawn } from 'node:child_process';
import { mkdtemp, rm } from 'node:fs/promises';
import { basename, join } from 'node:path';
import { Worker } from 'bullmq';
import Redis from 'ioredis';
import { jobRedis, JOB_SWEEP, REDIS_URL } from '../job-runtime/queue';
import { cleanExpiredJobs } from '../job-runtime/storage';
import { DOCX_DIR, DOCX_QUEUE } from './jobs';
import type { DocxData, DocxResult } from './jobs';

function execute(executable: string, args: string[], timeout: number): Promise<{ stdout: string }> {
  return new Promise((resolve, reject) => {
    const child = spawn(executable, args, { detached: true, stdio: ['ignore', 'pipe', 'ignore'], env: { ...process.env, PDF_RESOURCE_POLICY: '', PDF_RESOURCE_DEADLINE_MS: '', OMP_THREAD_LIMIT: '1' } });
    let stdout = '';
    let failure = '';
    const kill = (reason: string) => {
      failure ||= reason;
      try { if (child.pid) process.kill(-child.pid, 'SIGKILL'); } catch { /* exited */ }
    };
    const deadline = setTimeout(() => kill('DOCX deadline exceeded'), timeout);
    child.stdout.on('data', (chunk: Buffer) => {
      stdout += chunk.toString();
      if (Buffer.byteLength(stdout) > 16_384) kill('Invalid DOCX output');
    });
    child.once('error', (error) => { clearTimeout(deadline); reject(error); });
    child.once('close', (code) => {
      clearTimeout(deadline);
      // Also reap descendants after an abnormal converter exit.
      if (code !== 0 || failure) { kill(failure || 'DOCX process failed'); reject(new Error(failure)); }
      else resolve({ stdout });
    });
  });
}

function pageList(value: unknown, count: number): number[] {
  if (!Array.isArray(value) || value.length > count || new Set(value).size !== value.length ||
      value.some(n => !Number.isInteger(n) || n < 1 || n > count)) throw new Error('Invalid DOCX page metadata');
  return value;
}
const connection = new Redis(REDIS_URL, { maxRetriesPerRequest: null });
const worker = new Worker<DocxData, DocxResult>(DOCX_QUEUE, async (job) => {
  const id = job.id;
  if (!id || !/^[a-f0-9]{64}$/.test(id) || Date.now() >= job.data.expiresAt) throw new Error('DOCX job expired');
  if (job.data.processingVersion !== undefined && job.data.processingVersion !== 'smart-v1') throw new Error('Unsupported DOCX version');
  const resourcePolicy = validateResourcePolicy(job.data.resourcePolicy, 'docx');
  const resourceDeadline = Math.min(job.data.expiresAt, Date.now() + (resourcePolicy?.timeoutMs ?? (180_000)));
  const dir = join(DOCX_DIR, id);
  const attempt = await mkdtemp(join(dir, 'attempt-'));
  try {
    if (resourcePolicy) await runResourcePreflight({ policy: resourcePolicy, kind: 'docx', executable: '/opt/docx/bin/python', input: join(dir, 'source'), attempt, expiresAt: resourceDeadline, errorPrefix: 'DOCX' });
    const timeout = resourceDeadline - Date.now();
    if (timeout < 1) throw new Error('DOCX job expired');
    const args = [
      'src/features/pdf-docx/convert.py', join(dir, 'source'), join(attempt, 'out.docx'), ...(job.data.processingVersion === 'smart-v1' ? ['smart-v1'] : []),
    ];
    const { stdout } = resourcePolicy
      ? await executePdfResource({ executable: '/opt/docx/bin/python', args, timeout, attempt, policy: resourcePolicy, errorPrefix: 'DOCX', env: { OMP_THREAD_LIMIT: '1' } })
      : await execute('/opt/docx/bin/python', args, timeout);
    const { pages, scanPages, emptyPages, fallbackPages, reviewPages, error } = JSON.parse(stdout);
    if (error) throw new Error('DOCX: ' + error);
    if (!Number.isInteger(pages) || pages < 1 || pages > 15 || Date.now() >= job.data.expiresAt) throw new Error('Invalid or expired DOCX result');
    return { attempt: basename(attempt), pages, scanPages: pageList(scanPages, pages), emptyPages: pageList(emptyPages, pages), ...(job.data.processingVersion === 'smart-v1' ? { fallbackPages: pageList(fallbackPages, pages), reviewPages: pageList(reviewPages, pages) } : {}) };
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
