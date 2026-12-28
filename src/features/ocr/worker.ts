import { validateResourcePolicy } from '../job-runtime/pdf-resources';
import { executePdfResource, runResourcePreflight } from '../job-runtime/pdf-resource-execute';
import { spawn } from 'node:child_process';
import { mkdtemp, rm } from 'node:fs/promises';
import { basename, join } from 'node:path';
import { UnrecoverableError, Worker } from 'bullmq';
import Redis from 'ioredis';
import { jobRedis, JOB_SWEEP, REDIS_URL } from '../job-runtime/queue';
import { cleanExpiredJobs } from '../job-runtime/storage';
import { OCR_DIR, OCR_QUEUE, ocrCancelled } from './jobs';
import type { OcrData, OcrResult } from './jobs';
import { ocrCommand, parseOcrResult } from './processing';

async function recognize(input: string, attempt: string, data: OcrData, id: string) {
  const policy = validateResourcePolicy(data.resourcePolicy, 'ocr');
  if (policy) {
    const deadline = Math.min(data.expiresAt, Date.now() + policy.timeoutMs);
    const cancel = async () => !!await ocrCancelled(id);
    await runResourcePreflight({ policy, kind: 'ocr', executable: '/opt/pdf-analysis/bin/python', input, image: data.kind === 'image', attempt, expiresAt: deadline, cancel, errorPrefix: 'OCR' });
    const command = ocrCommand(data.processingVersion);
    const timeout = deadline - Date.now();
    if (timeout < 1) throw new Error('OCR: Tài liệu vượt ngân sách tài nguyên. Hãy chia nhỏ tài liệu hoặc chọn ít trang hơn.');
    const { stdout } = await executePdfResource({ executable: command.executable, args: ['src/features/ocr/recognize.py', input, attempt, data.kind, data.language, ...command.extraArgs], timeout, attempt, policy, cancel, errorPrefix: 'OCR', env: { OMP_THREAD_LIMIT: '1', TMPDIR: attempt } });
    return parseOcrResult(stdout, data.processingVersion);
  }
  return new Promise<Omit<OcrResult, 'attempt'>>((resolve, reject) => {
    const command = ocrCommand(data.processingVersion);
    const processGroup = spawn(command.executable, ['src/features/ocr/recognize.py', input, attempt, data.kind, data.language, ...command.extraArgs], {
      detached: true, stdio: ['ignore', 'pipe', 'ignore'], env: { ...process.env, PDF_RESOURCE_POLICY: '', PDF_RESOURCE_DEADLINE_MS: '', OMP_THREAD_LIMIT: '1', TMPDIR: attempt },
    });
    let stdout = '';
    let reason = '';
    const kill = (message: string) => {
      if (reason) return;
      reason = message;
      try { if (processGroup.pid) process.kill(-processGroup.pid, 'SIGKILL'); } catch { /* already exited */ }
    };
    const deadline = setTimeout(() => kill('Tệp hết hạn hoặc nhận dạng quá thời gian.'), Math.max(0, Math.min(240_000, data.expiresAt - Date.now())));
    let checking = false;
    const poll = setInterval(async () => {
      if (checking) return;
      checking = true;
      try { if (await ocrCancelled(id)) kill('Đã hủy OCR.'); }
      catch { kill('Không thể kiểm tra trạng thái OCR.'); }
      finally { checking = false; }
    }, 500);
    processGroup.stdout.on('data', (chunk: Buffer) => {
      stdout += chunk.toString();
      if (stdout.length > 8000) kill('Kết quả OCR không hợp lệ.');
    });
    processGroup.once('error', reject);
    processGroup.once('close', (code) => {
      clearTimeout(deadline);
      clearInterval(poll);
      if (reason || code !== 0) return reject(new Error(reason ? 'OCR: ' + reason : 'OCR process failed'));
      try {
        resolve(parseOcrResult(stdout, data.processingVersion));
      } catch (error) { reject(error); }
    });
  });
}

const connection = new Redis(REDIS_URL, { maxRetriesPerRequest: null });
const worker = new Worker<OcrData, OcrResult>(OCR_QUEUE, async (job) => {
  const id = job.id;
  if (!id || !/^[a-f0-9]{64}$/.test(id) || Date.now() >= job.data.expiresAt || await ocrCancelled(id)) {
    throw new UnrecoverableError('OCR job expired or cancelled');
  }
  const dir = join(OCR_DIR, id);
  const attempt = await mkdtemp(join(dir, 'attempt-'));
  try {
    await job.updateProgress(15);
    const result = await recognize(join(dir, 'source'), attempt, job.data, id);
    if (Date.now() >= job.data.expiresAt || await ocrCancelled(id)) throw new UnrecoverableError('OCR job expired or cancelled');
    await job.updateProgress(100);
    return { ...result, attempt: basename(attempt) };
  } catch (error) {
    await rm(attempt, { recursive: true, force: true });
    throw error;
  }
}, { connection, concurrency: 1 });
worker.on('error', () => console.error('OCR queue error'));
const sweep = () => void cleanExpiredJobs(OCR_DIR, 'source').catch(() => console.error('OCR cleanup failed'));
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
