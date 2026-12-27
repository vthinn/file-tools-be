import { newResourcePolicy } from '../../../features/job-runtime/pdf-resources';
import { mkdir, mkdtemp, rm } from 'node:fs/promises';
import { join } from 'node:path';
import { json, unavailable } from '../../../features/job-runtime/http';
import { jobId, jobState } from '../../../features/job-runtime/queue';
import { quotaResponse, releaseUpload, reserveUpload, uploadSignal } from '../../../features/job-runtime/quota';
import { ownsJob, verifiedSession } from '../../../features/job-runtime/session';
import { publishUpload } from '../../../features/job-runtime/storage';
import { readStagedUpload, UploadTooLarge } from '../../../features/job-runtime/upload';
import { MAX_XLSX_SOURCE_BYTES } from '../../../features/pdf-xlsx/contract';
import type { XlsxStatus } from '../../../features/pdf-xlsx/contract';
import { xlsxVersion } from '../../../features/pdf-xlsx/processing';
import { SCAN_XLSX_DIR, scanXlsxEnabled, scanXlsxQueue, XLSX_DIR, xlsxQueue } from '../../../features/pdf-xlsx/jobs';

export const runtime = 'nodejs';

export async function POST(request: Request) {
  const params = new URL(request.url).searchParams;
  const scan = params.get('mode') === 'scan';
  const language = params.get('language') ?? 'vie';
  if (scan && language !== 'vie' && language !== 'vie+eng') return json({ error: 'Ngôn ngữ OCR không hợp lệ.' }, 400);
  if (scan && !scanXlsxEnabled()) return json({ error: 'OCR bảng scan chưa được bật.' }, 404);
  const id = jobId(request);
  const range = (new URL(request.url).searchParams.get('pages') ?? '').trim().replace(/\s*-\s*/g, '-');
  if (range && !/^[1-9]\d{0,2}(?:-[1-9]\d{0,2})?$/.test(range)) {
    return json({ error: 'Nhập một trang hoặc khoảng trang, ví dụ 2-5.' }, 400);
  }
  if (!id || !request.body) return json({ error: 'Tệp PDF không hợp lệ.' }, 400);
  const resourcePolicy = newResourcePolicy(scan ? 'scanXlsx' : 'xlsx');
  const maxBytes = resourcePolicy?.maxBytes ?? MAX_XLSX_SOURCE_BYTES;
  if (Number(request.headers.get('content-length')) > maxBytes) {
    return json({ error: `PDF vượt quá ${maxBytes / 1_000_000} MB.`, errorCode: 'FILE_TOO_LARGE', errorParams: { limitMB: maxBytes / 1_000_000 } }, 413);
  }

  let reserved = false;
  let stage: string | undefined;
  let session: string | null = null;
  const member = `${scan ? 'scanxlsx' : 'xlsx'}:${id}`;
  try {
    session = await verifiedSession(request);
    if (!session) return json({ error: 'Phiên chưa được xác thực.' }, 401);
    const queue = scan ? scanXlsxQueue() : xlsxQueue();
    const previous = await queue.getJob(id);
    if (previous) {
      if (!await ownsJob(request, previous)) return json({ error: 'Không tìm thấy job.' }, 404);
      if (previous.data.range !== range || (scan && (previous.data.language ?? 'vie') !== language)) return json({ error: 'Mã job đã dùng với tùy chọn khác.' }, 409);
      return json({ expiresAt: previous.data.expiresAt }, 202);
    }
    const quota = await reserveUpload(session, member);
    if (quota !== 0) return quotaResponse(quota);
    reserved = true;
    const dir = join(scan ? SCAN_XLSX_DIR : XLSX_DIR, id);
    await mkdir(dir, { recursive: true, mode: 0o700 });
    stage = await mkdtemp(join(dir, 'upload-'));
    const path = join(stage, 'source');
    const input = await readStagedUpload(request.body, uploadSignal(request), maxBytes, path, !!resourcePolicy);
    if (!input.signature.subarray(0, 5).equals(Buffer.from('%PDF-'))) {
      return json({ error: 'Tệp không có định dạng PDF hợp lệ.', errorCode: 'INVALID_PDF' }, 422);
    }
    const expiresAt = Math.floor(await publishUpload(path, join(dir, 'source')));
    reserved = false;
    const processingVersion = xlsxVersion(process.env.XLSX_SMART_ENABLED, scan, process.env.XLSX_STRUCTURE_ENABLED, process.env.XLSX_DATA_ENABLED);
    await queue.add('convert', { range, expiresAt, session, ...(resourcePolicy ? { resourcePolicy } : {}), ...(scan ? { language } : {}),
      ...(processingVersion ? { processingVersion } : {}),
    }, { jobId: id, attempts: 1 });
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
  const scan = new URL(request.url).searchParams.get('mode') === 'scan';
  if (scan && !scanXlsxEnabled()) return json({ error: 'OCR bảng scan chưa được bật.' }, 404);
  const id = jobId(request);
  if (!id) return json({ error: 'Không tìm thấy job.' }, 404);
  try {
    const job = await (scan ? scanXlsxQueue() : xlsxQueue()).getJob(id);
    if (!job || !await ownsJob(request, job)) return json({ error: 'Không tìm thấy job.' }, 404);
    const state = jobState(job.data.expiresAt, await job.getState());
    const status: XlsxStatus = { state, expiresAt: job.data.expiresAt };
    if (state === 'failed') status.error = job.failedReason.startsWith('XLSX: ') ?
      job.failedReason.slice(6) : 'Không thể tạo Excel từ PDF này.';
    if (state === 'ready') {
      status.tables = job.returnvalue.tables;
      status.skipped = job.returnvalue.skipped;
      status.review = job.returnvalue.review;
      status.borderlessTables = job.returnvalue.borderlessTables;
      status.mergedCells = job.returnvalue.mergedCells;
      status.multilineCells = job.returnvalue.multilineCells;
      status.joinedTables = job.returnvalue.joinedTables;
      status.repeatedHeaders = job.returnvalue.repeatedHeaders;
      status.typedCells = job.returnvalue.typedCells;
    }
    return json(status);
  } catch { return unavailable(); }
}
