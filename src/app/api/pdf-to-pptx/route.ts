import { newResourcePolicy } from '../../../features/job-runtime/pdf-resources';
import { mkdir, mkdtemp, rm } from 'node:fs/promises';
import { join } from 'node:path';
import { json, unavailable } from '../../../features/job-runtime/http';
import { jobId, jobState } from '../../../features/job-runtime/queue';
import { quotaResponse, releaseUpload, reserveUpload, uploadSignal } from '../../../features/job-runtime/quota';
import { ownsJob, verifiedSession } from '../../../features/job-runtime/session';
import { publishUpload } from '../../../features/job-runtime/storage';
import { readStagedUpload, UploadTooLarge } from '../../../features/job-runtime/upload';
import { isPptxLayout, MAX_PPTX_SOURCE_BYTES } from '../../../features/pdf-pptx/contract';
import type { PptxStatus } from '../../../features/pdf-pptx/contract';
import { EDITABLE_PPTX_DIR, editablePptxEnabled, editablePptxQueue, PPTX_DIR, pptxQueue } from '../../../features/pdf-pptx/jobs';

import { pptxVersion } from '../../../features/pdf-pptx/processing';

export const runtime = 'nodejs';

export async function POST(request: Request) {
  const mode = new URL(request.url).searchParams.get('mode') ?? 'image';
  if (mode !== 'image' && mode !== 'editable') return json({ error: 'Chế độ chuyển đổi không hợp lệ.' }, 400);
  const editable = mode === 'editable';
  if (editable && !editablePptxEnabled()) return json({ error: 'PPTX chỉnh sửa chưa được bật.' }, 404);
  const id = jobId(request);
  const query = new URL(request.url).searchParams;
  const layout = query.get('layout') ?? 'wide';
  if (!id || !request.body || !isPptxLayout(layout)) return json({ error: 'Tệp hoặc khổ slide không hợp lệ.' }, 400);
  const resourcePolicy = newResourcePolicy(editable ? 'pptxEditable' : 'pptxImage');
  const maxBytes = resourcePolicy?.maxBytes ?? MAX_PPTX_SOURCE_BYTES;
  if (Number(request.headers.get('content-length')) > maxBytes) {
    return json({ error: `PDF vượt quá ${maxBytes / 1_000_000} MB.`, errorCode: 'FILE_TOO_LARGE', errorParams: { limitMB: maxBytes / 1_000_000 } }, 413);
  }

  let reserved = false;
  let stage: string | undefined;
  let session: string | null = null;
  const member = `${editable ? 'editpptx' : 'pptx'}:${id}`;
  try {
    session = await verifiedSession(request);
    if (!session) return json({ error: 'Phiên chưa được xác thực.' }, 401);
    const queue = editable ? editablePptxQueue() : pptxQueue();
    const previous = await queue.getJob(id);
    if (previous) {
      if (!await ownsJob(request, previous)) return json({ error: 'Không tìm thấy job.' }, 404);
      if (previous.data.layout !== layout) return json({ error: 'Mã job đã được dùng.' }, 409);
      return json({ expiresAt: previous.data.expiresAt }, 202);
    }
    const quota = await reserveUpload(session, member);
    if (quota !== 0) return quotaResponse(quota);
    reserved = true;
    const dir = join(editable ? EDITABLE_PPTX_DIR : PPTX_DIR, id);
    await mkdir(dir, { recursive: true, mode: 0o700 });
    stage = await mkdtemp(join(dir, 'upload-'));
    const path = join(stage, 'source');
    const input = await readStagedUpload(request.body, uploadSignal(request), maxBytes, path, !!resourcePolicy);
    if (!input.signature.subarray(0, 5).equals(Buffer.from('%PDF-'))) {
      return json({ error: 'Tệp không có định dạng PDF hợp lệ.', errorCode: 'INVALID_PDF' }, 422);
    }
    const expiresAt = Math.floor(await publishUpload(path, join(dir, 'source')));
    reserved = false;
    const processingVersion = pptxVersion(process.env.PPTX_SMART_ENABLED, editable);
    await queue.add('convert', { layout, expiresAt, session, ...(resourcePolicy ? { resourcePolicy } : {}), ...(processingVersion ? { processingVersion } : {}) }, { jobId: id, attempts: 1 });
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
  const mode = new URL(request.url).searchParams.get('mode') ?? 'image';
  if (mode !== 'image' && mode !== 'editable') return json({ error: 'Chế độ chuyển đổi không hợp lệ.' }, 400);
  const editable = mode === 'editable';
  if (editable && !editablePptxEnabled()) return json({ error: 'PPTX chỉnh sửa chưa được bật.' }, 404);
  const id = jobId(request);
  if (!id) return json({ error: 'Không tìm thấy job.' }, 404);
  try {
    const job = await (editable ? editablePptxQueue() : pptxQueue()).getJob(id);
    if (!job || !await ownsJob(request, job)) return json({ error: 'Không tìm thấy job.' }, 404);
    const state = jobState(job.data.expiresAt, await job.getState());
    const status: PptxStatus = { state, expiresAt: job.data.expiresAt };
    if (state === 'failed') status.error = job.failedReason.startsWith('PPTX: ') ?
      job.failedReason.slice(6) : 'Không thể tạo PowerPoint từ PDF này.';
    if (state === 'ready') {
      status.slides = job.returnvalue.slides;
      status.editableSlides = job.returnvalue.editableSlides;
      status.fallbackPages = job.returnvalue.fallbackPages;
      status.fallbackRegions = job.returnvalue.fallbackRegions;
      status.editableTables = job.returnvalue.editableTables;
      status.editableShapes = job.returnvalue.editableShapes;
    }
    return json(status);
  } catch { return unavailable(); }
}
