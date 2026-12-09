import { execFile, spawn } from 'node:child_process';
import { mkdtemp, open, rm } from 'node:fs/promises';
import { join, basename } from 'node:path';
import { promisify } from 'node:util';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { UnrecoverableError, Worker } from 'bullmq';
import Redis from 'ioredis';
import { JOB_DIR, QUEUE_NAME, REDIS_URL, inputName } from './jobs';
import { JOB_SWEEP } from '../job-runtime/queue';
import { cleanExpiredJobs } from '../job-runtime/storage';
import type { OfficeOptions } from './contract';
import type { WordData, WordResult } from './jobs';

const exec = promisify(execFile);
const filters = { docx: 'writer', pptx: 'impress', xlsx: 'calc' } as const;

function convert(input: string, attempt: string, expiresAt: number, options: OfficeOptions): Promise<void> {
  const profile = pathToFileURL(join(attempt, 'profile')).href;
  const customExcel = options.format === 'xlsx' && (options.fitWidth || options.sheets.length > 0);
  const executable = customExcel ? '/usr/bin/python3' : process.env.LIBREOFFICE_BIN ?? 'soffice';
  const filter = `pdf:${filters[options.format]}_pdf_Export`;
  const args = customExcel ? [
    fileURLToPath(new URL('./calc_export.py', import.meta.url)), input, join(attempt, 'source.pdf'), profile,
    JSON.stringify(options),
  ] : [
    `-env:UserInstallation=${profile}`, '--headless', '--norestore', '--convert-to',
    options.format === 'pptx' ? filter + ':{"ExportHiddenSlides":{"type":"boolean","value":"false"}}' : filter,
    '--outdir', attempt, input,
  ];
  return new Promise((resolve, reject) => {
    const child = spawn(executable, args, { cwd: attempt, detached: true, stdio: 'ignore' });
    const timer = setTimeout(() => {
      if (child.pid) {
        try {
          process.kill(-child.pid, 'SIGKILL');
        } catch (error) {
          if ((error as NodeJS.ErrnoException).code !== 'ESRCH') child.kill('SIGKILL');
        }
      }
    }, Math.min(60_000, Math.max(1, expiresAt - Date.now())));
    child.once('error', (error) => {
      clearTimeout(timer);
      reject(error);
    });
    child.once('close', (code) => {
      clearTimeout(timer);
      if (code === 0) resolve();
      else reject(new Error('LibreOffice did not complete'));
    });
  });
}

async function verifyPdf(path: string) {
  const file = await open(path);
  try {
    const header = Buffer.alloc(5);
    await file.read(header, 0, header.length, 0);
    if (header.toString('ascii') !== '%PDF-') throw new Error('Invalid PDF output');
  } finally {
    await file.close();
  }
}

const connection = new Redis(REDIS_URL, { maxRetriesPerRequest: null });
const worker = new Worker<WordData, WordResult>(QUEUE_NAME, async (job) => {
  if (!job.id || !/^[a-f0-9]{64}$/.test(job.id) || Date.now() >= job.data.expiresAt) {
    throw new UnrecoverableError('Job expired or invalid');
  }
  const dir = join(JOB_DIR, job.id);
  const attempt = await mkdtemp(join(dir, 'attempt-'));
  try {
    const options = job.data.office ?? { format: 'docx' };
    await convert(join(dir, inputName(options.format)), attempt, job.data.expiresAt, options);
    const output = join(attempt, 'source.pdf');
    await verifyPdf(output);
    if (options.format !== 'docx') {
      const { stdout } = await exec('pdfinfo', [output], { timeout: 5000, maxBuffer: 32768 });
      const pages = Number(stdout.match(/^Pages:\s+(\d+)/m)?.[1]);
      if (!pages || pages > 60) throw new UnrecoverableError('Office PDF must contain 1 to 60 pages');
    }
    await rm(join(attempt, 'profile'), { recursive: true, force: true });
    return { file: `${basename(attempt)}/source.pdf` };
  } catch (error) {
    await rm(attempt, { recursive: true, force: true });
    throw error;
  }
}, { connection, concurrency: 1 });

worker.on('ready', () => console.info('Office worker ready'));
worker.on('error', () => console.error('Word worker queue error'));
worker.on('failed', () => console.error('Office conversion attempt failed'));

function reap() {
  void cleanExpiredJobs(JOB_DIR, ['source.docx', 'source.pptx', 'source.xlsx']).catch(() => console.error('Word job cleanup failed'));
}
reap();
const timer = setInterval(reap, JOB_SWEEP);
async function stop() {
  clearInterval(timer);
  await worker.close();
  connection.disconnect();
}
process.once('SIGTERM', () => void stop());
process.once('SIGINT', () => void stop());
