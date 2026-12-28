import { validateResourcePolicy } from '../job-runtime/pdf-resources';
import { executePdfResource, runResourcePreflight } from '../job-runtime/pdf-resource-execute';
import { spawn } from 'node:child_process';
import { mkdtemp, rm } from 'node:fs/promises';
import { basename, join } from 'node:path';
import { Worker } from 'bullmq';
import Redis from 'ioredis';
import { jobRedis, JOB_SWEEP, REDIS_URL } from '../job-runtime/queue';
import { cleanExpiredJobs } from '../job-runtime/storage';
import { SCAN_XLSX_DIR, SCAN_XLSX_QUEUE, XLSX_DIR, XLSX_QUEUE } from './jobs';
import type { XlsxData, XlsxResult } from './jobs';
import { xlsxArgs, parseXlsxResult } from './processing';

const scan = process.env.XLSX_WORKER_MODE === 'scan';
const root = scan ? SCAN_XLSX_DIR : XLSX_DIR;
const queue = scan ? SCAN_XLSX_QUEUE : XLSX_QUEUE;
function execute(executable: string, args: string[], timeout: number): Promise<{ stdout: string }> {
  return new Promise((resolve, reject) => {
    const child = spawn(executable, args, { detached: true, stdio: ['ignore', 'pipe', 'ignore'], env: { ...process.env, PDF_RESOURCE_POLICY: '', PDF_RESOURCE_DEADLINE_MS: '', OMP_THREAD_LIMIT: '1' } });
    let stdout = '';
    let failure = '';
    const kill = (reason: string) => {
      failure ||= reason;
      try { if (child.pid) process.kill(-child.pid, 'SIGKILL'); } catch { /* exited */ }
    };
    const deadline = setTimeout(() => kill('XLSX deadline exceeded'), timeout);
    child.stdout.on('data', (chunk: Buffer) => {
      stdout += chunk.toString();
      if (Buffer.byteLength(stdout) > 16_384) kill('Invalid XLSX output');
    });
    child.once('error', (error) => { clearTimeout(deadline); reject(error); });
    child.once('close', (code) => {
      clearTimeout(deadline);
      // Also reap descendants after an abnormal converter exit.
      if (code !== 0 || failure) { kill(failure || 'XLSX process failed'); reject(new Error(failure)); }
      else resolve({ stdout });
    });
  });
}

const connection = new Redis(REDIS_URL, { maxRetriesPerRequest: null });
const worker = new Worker<XlsxData, XlsxResult>(queue, async (job) => {
  const id = job.id;
  if (!id || !/^[a-f0-9]{64}$/.test(id) || Date.now() >= job.data.expiresAt) throw new Error('XLSX job expired');
  const extraArgs = xlsxArgs(job.data.processingVersion, scan);
  const resourcePolicy = validateResourcePolicy(job.data.resourcePolicy, scan ? 'scanXlsx' : 'xlsx');
  const resourceDeadline = Math.min(job.data.expiresAt, Date.now() + (resourcePolicy?.timeoutMs ?? (scan ? 160_000 : 90_000)));
  const dir = join(root, id);
  const attempt = await mkdtemp(join(dir, 'attempt-'));
  try {
    if (resourcePolicy) await runResourcePreflight({ policy: resourcePolicy, kind: scan ? 'scanXlsx' : 'xlsx', executable: '/opt/xlsx/bin/python', input: join(dir, 'source'), attempt, expiresAt: resourceDeadline, errorPrefix: 'XLSX', range: job.data.range });
    const timeout = resourceDeadline - Date.now();
    if (timeout < 1) throw new Error('XLSX job expired');
    const args = [
      scan ? 'src/features/pdf-xlsx/scan.py' : 'src/features/pdf-xlsx/convert.py', join(dir, 'source'), join(attempt, 'out.xlsx'), job.data.range,
      ...(scan ? [job.data.language ?? 'vie'] : []), ...extraArgs,
    ];
    const { stdout } = resourcePolicy
      ? await executePdfResource({ executable: '/opt/xlsx/bin/python', args, timeout, attempt, policy: resourcePolicy, errorPrefix: 'XLSX', env: { OMP_THREAD_LIMIT: '1' } })
      : await execute('/opt/xlsx/bin/python', args, timeout);
    const result = parseXlsxResult(stdout, job.data.processingVersion, scan);
    if (Date.now() >= job.data.expiresAt) throw new Error('XLSX job expired');
    return { attempt: basename(attempt), ...result };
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
