import { newResourcePolicy } from '../../../features/job-runtime/pdf-resources';
import { mkdir, mkdtemp, rm } from 'node:fs/promises';
import { join } from 'node:path';
import { json, unavailable } from '../../../features/job-runtime/http';
import { jobId, jobRedis, jobState } from '../../../features/job-runtime/queue';
import { quotaResponse, releaseUpload, reserveUpload, uploadSignal } from '../../../features/job-runtime/quota';
import { ownsJob, verifiedSession } from '../../../features/job-runtime/session';
import { publishUpload } from '../../../features/job-runtime/storage';
import { readStagedUpload, UploadTooLarge } from '../../../features/job-runtime/upload';
import { MAX_OCR_BYTES } from '../../../features/ocr/contract';
import type { OcrStatus } from '../../../features/ocr/contract';
import { cancelKey, OCR_DIR, ocrCancelled, ocrQueue } from '../../../features/ocr/jobs';
import { processingVersionForNewJob } from '../../../features/ocr/processing';

export const runtime = 'nodejs';

export async function POST(request: Request) {
  const id = jobId(request);
  const query = new URL(request.url).searchParams;
  const kind = query.get('kind');
  const language = query.get('language') ?? 'vie';
  if (!id || !request.body || (kind !== 'image' && kind !== 'pdf') || (language !== 'vie' && language !== 'vie+eng')) {
    return json({ error: 'Tệp hoặc tùy chọn OCR không hợp lệ.' }, 400);
  }
  const resourcePolicy = newResourcePolicy('ocr');
  const maxBytes = resourcePolicy?.maxBytes ?? MAX_OCR_BYTES;
  if (Number(request.headers.get('content-length')) > maxBytes) return json({ error: `Tệp vượt quá ${maxBytes / 1_000_000} MB.`, errorCode: 'FILE_TOO_LARGE', errorParams: { limitMB: maxBytes / 1_000_000 } }, 413);

  let reserved = false;
  let stage: string | undefined;
  let session: string | null = null;
  const member = `ocr:${id}`;
  try {
    session = await verifiedSession(request);
    if (!session) return json({ error: 'Phiên chưa được xác thực.' }, 401);
    const queue = ocrQueue();
    const previous = await queue.getJob(id);
    if (previous) {
      if (!await ownsJob(request, previous)) return json({ error: 'Không tìm thấy job.' }, 404);
      if (previous.data.kind !== kind || previous.data.language !== language) return json({ error: 'Mã job đã được dùng.' }, 409);
      return json({ expiresAt: previous.data.expiresAt }, 202);
    }
    const quota = await reserveUpload(session, member);
    if (quota !== 0) return quotaResponse(quota);
    reserved = true;
    const dir = join(OCR_DIR, id);
    await mkdir(dir, { recursive: true, mode: 0o700 });
    stage = await mkdtemp(join(dir, 'upload-'));
    const path = join(stage, 'source');
    const input = await readStagedUpload(request.body, uploadSignal(request), maxBytes, path, !!resourcePolicy);
    const signature = input.signature.toString('hex');
    if (kind === 'pdf' ? !signature.startsWith('255044462d') :
      !signature.startsWith('ffd8ff') && signature !== '89504e470d0a1a0a') {
      return json({ error: 'Định dạng tệp không hợp lệ. Chọn JPG, PNG hoặc PDF.', errorCode: 'INVALID_OCR_FILE' }, 422);
    }
    const expiresAt = Math.floor(await publishUpload(path, join(dir, 'source')));
    reserved = false;
    const processingVersion = processingVersionForNewJob(process.env.OCR_PAGE_ROUTING_ENABLED, process.env.OCR_REGION_ROUTING_ENABLED);
    await queue.add(kind, { kind, language, expiresAt, session, ...(resourcePolicy ? { resourcePolicy } : {}), ...(processingVersion ? { processingVersion } : {}) }, { jobId: id, attempts: 1 });
    return json({ expiresAt }, 202);
  } catch (error) {
    if (error instanceof UploadTooLarge) return json({ error: `Tệp vượt quá ${maxBytes / 1_000_000} MB.`, errorCode: 'FILE_TOO_LARGE', errorParams: { limitMB: maxBytes / 1_000_000 } }, 413);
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
    const job = await ocrQueue().getJob(id);
    if (!job || !await ownsJob(request, job)) return json({ error: 'Không tìm thấy job.' }, 404);
    const state = jobState(job.data.expiresAt, await job.getState());
    const status: OcrStatus = { state, expiresAt: job.data.expiresAt };
    if (state !== 'expired' && await ocrCancelled(id)) status.state = 'cancelled';
    if (typeof job.progress === 'number') status.progress = job.progress;
    if (status.state === 'failed') status.error = job.failedReason.startsWith('OCR: ') ?
      job.failedReason.slice(5) : 'Không thể đọc tệp hoặc nhận dạng văn bản.';
    if (status.state === 'ready') {
      status.textPages = job.returnvalue.textPages;
      status.emptyPages = job.returnvalue.emptyPages;
      status.ocrPages = job.returnvalue.ocrPages;
      status.deferredPages = job.returnvalue.deferredPages;
      status.reviewPages = job.returnvalue.reviewPages;
      status.regionPages = job.returnvalue.regionPages;
    }
    return json(status);
  } catch { return unavailable(); }
}

export async function DELETE(request: Request) {
  const id = jobId(request);
  if (!id) return json({ error: 'Không tìm thấy job.' }, 404);
  try {
    const job = await ocrQueue().getJob(id);
    if (!job || !await ownsJob(request, job)) return json({ error: 'Không tìm thấy job.' }, 404);
    const ttl = Math.floor(job.data.expiresAt - Date.now());
    if (ttl <= 0) return json({ error: 'Tệp đã hết hạn.' }, 410);
    if (['completed', 'failed'].includes(await job.getState())) return json({ error: 'Job đã kết thúc.', errorCode: 'JOB_FINISHED' }, 409);
    await jobRedis().set(cancelKey(id), '1', 'PX', ttl);
    return json({ state: 'cancelled', expiresAt: job.data.expiresAt });
  } catch { return unavailable(); }
}
