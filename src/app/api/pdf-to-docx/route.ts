import { newResourcePolicy } from '../../../features/job-runtime/pdf-resources';
import { mkdir, mkdtemp, rm } from 'node:fs/promises';
import { join } from 'node:path';
import { json, unavailable } from '../../../features/job-runtime/http';
import { jobId, jobState } from '../../../features/job-runtime/queue';
import { quotaResponse, releaseUpload, reserveUpload, uploadSignal } from '../../../features/job-runtime/quota';
import { ownsJob, verifiedSession } from '../../../features/job-runtime/session';
import { publishUpload } from '../../../features/job-runtime/storage';
import { readStagedUpload, UploadTooLarge } from '../../../features/job-runtime/upload';
import { MAX_DOCX_SOURCE_BYTES } from '../../../features/pdf-docx/contract';
import type { DocxStatus } from '../../../features/pdf-docx/contract';
import { DOCX_DIR, docxQueue } from '../../../features/pdf-docx/jobs';

export const runtime = 'nodejs';

export async function POST(request: Request) {
  const id = jobId(request);
  if (!id || !request.body) return json({ error: 'Tệp PDF không hợp lệ.' }, 400);
  const resourcePolicy = newResourcePolicy('docx');
  const maxBytes = resourcePolicy?.maxBytes ?? MAX_DOCX_SOURCE_BYTES;
  if (Number(request.headers.get('content-length')) > maxBytes) {
    return json({ error: `PDF vượt quá ${maxBytes / 1_000_000} MB.`, errorCode: 'FILE_TOO_LARGE', errorParams: { limitMB: maxBytes / 1_000_000 } }, 413);
  }

  let reserved = false;
  let stage: string | undefined;
  let session: string | null = null;
  const member = `docx:${id}`;
  try {
    session = await verifiedSession(request);
    if (!session) return json({ error: 'Phiên chưa được xác thực.' }, 401);
    const queue = docxQueue();
    const previous = await queue.getJob(id);
    if (previous) {
      if (!await ownsJob(request, previous)) return json({ error: 'Không tìm thấy job.' }, 404);
      return json({ expiresAt: previous.data.expiresAt }, 202);
    }
    const quota = await reserveUpload(session, member);
    if (quota !== 0) return quotaResponse(quota);
    reserved = true;
    const dir = join(DOCX_DIR, id);
    await mkdir(dir, { recursive: true, mode: 0o700 });
    stage = await mkdtemp(join(dir, 'upload-'));
    const path = join(stage, 'source');
    const input = await readStagedUpload(request.body, uploadSignal(request), maxBytes, path, !!resourcePolicy);
    if (!input.signature.subarray(0, 5).equals(Buffer.from('%PDF-'))) {
      return json({ error: 'Tệp không có định dạng PDF hợp lệ.', errorCode: 'INVALID_PDF' }, 422);
    }
    const expiresAt = Math.floor(await publishUpload(path, join(dir, 'source')));
    reserved = false;
    await queue.add('convert', { expiresAt, session, ...(resourcePolicy ? { resourcePolicy } : {}), ...(process.env.DOCX_SMART_ENABLED === '1' ? { processingVersion: 'smart-v1' as const } : {}) }, { jobId: id, attempts: 1 });
    return json({ expiresAt }, 202);
  } catch (error) {
    if (error instanceof UploadTooLarge) return json({ error: `PDF vượt quá ${maxBytes / 1_000_000} MB.`, errorCode: 'FILE_TOO_LARGE', errorParams: { limitMB: maxBytes / 1_000_000 } }, 413);
    return unavailable();
  } finally {
    if (stage) await rm(stage, { recursive: true, force: true }).catch(() => {});
    if (reserved && session) await releaseUpload(session, member).catch(() => {});
  }
}

export async function GET(request: Request) {
  const id = jobId(request);
  if (!id) return json({ error: 'Không tìm thấy job.' }, 404);
  try {
    const job = await docxQueue().getJob(id);
    if (!job || !await ownsJob(request, job)) return json({ error: 'Không tìm thấy job.' }, 404);
    const state = jobState(job.data.expiresAt, await job.getState());
    const status: DocxStatus = { state, expiresAt: job.data.expiresAt };
    if (state === 'failed') status.error = job.failedReason.startsWith('DOCX: ') ?
      job.failedReason.slice(6) : 'Không thể tạo Word từ PDF này.';
    if (state === 'ready') {
      status.pages = job.returnvalue.pages;
      status.scanPages = job.returnvalue.scanPages;
      status.emptyPages = job.returnvalue.emptyPages;
      status.fallbackPages = job.returnvalue.fallbackPages;
      status.reviewPages = job.returnvalue.reviewPages;
    }
    return json(status);
  } catch { return unavailable(); }
}
