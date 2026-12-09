import { mkdtemp, rm, stat } from 'node:fs/promises';
import { basename, join } from 'node:path';
import { UnrecoverableError, Worker } from 'bullmq';
import Redis from 'ioredis';
import { jobRedis, JOB_SWEEP, REDIS_URL } from '../job-runtime/queue';
import { cleanExpiredJobs } from '../job-runtime/storage';
import { PDF_DIR, PDF_QUEUE } from './jobs';
import type { PdfData, PdfResult } from './jobs';
import { dropPassword, readPassword } from './password';
import { convertPdf, PdfInputError, pdfErrors } from './qpdf';

const connection = new Redis(REDIS_URL, { maxRetriesPerRequest: null });
const worker = new Worker<PdfData, PdfResult>(PDF_QUEUE, async (job) => {
  if (!job.id || !/^[a-f0-9]{64}$/.test(job.id)) throw new UnrecoverableError('Invalid PDF job');
  const dir = join(PDF_DIR, job.id);
  let attempt: string | undefined;
  let terminal = false;
  try {
    if (Date.now() >= job.data.expiresAt) throw new UnrecoverableError('PDF job expired');
    let password: string | undefined;
    if (job.data.operation !== 'compress') {
      const value = await readPassword(job.id, job.data);
      if (!value) throw new PdfInputError(pdfErrors.secret);
      password = value;
    }
    attempt = await mkdtemp(join(dir, 'attempt-'));
    const input = join(dir, 'input/source.pdf');
    const output = join(attempt, 'output.pdf');
    await convertPdf(job.data.operation, input, output, job.data.expiresAt, password, job.data.preset);
    if (Date.now() >= job.data.expiresAt) throw new UnrecoverableError('PDF job expired');
    const [before, after] = await Promise.all([stat(input), stat(output)]);
    terminal = true;
    return { file: `${basename(attempt)}/output.pdf`, inputBytes: before.size, outputBytes: after.size };
  } catch (error) {
    terminal = error instanceof PdfInputError || error instanceof UnrecoverableError ||
      job.attemptsMade + 1 >= (job.opts.attempts ?? 1);
    if (attempt) await rm(attempt, { recursive: true, force: true });
    if (error instanceof PdfInputError) throw new UnrecoverableError(error.message);
    throw error;
  } finally {
    if (terminal && job.data.operation !== 'compress') await dropPassword(job.id).catch(() => {});
  }
}, { connection, concurrency: 1 });

worker.on('ready', () => console.info('PDF worker ready'));
worker.on('error', () => console.error('PDF worker queue error'));

function reap() {
  void cleanExpiredJobs(PDF_DIR, 'input/source.pdf').catch(() => console.error('PDF cleanup failed'));
}
reap();
const timer = setInterval(reap, JOB_SWEEP);

async function stop() {
  clearInterval(timer);
  await worker.close();
  connection.disconnect();
  jobRedis().disconnect();
}
process.once('SIGTERM', () => void stop());
process.once('SIGINT', () => void stop());
