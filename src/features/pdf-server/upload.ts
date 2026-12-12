import { mkdir, mkdtemp, rename, rm, stat, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { json, unavailable } from '../job-runtime/http';
import { JOB_TTL, jobId } from '../job-runtime/queue';
import { quotaResponse, releaseUpload, reserveUpload, uploadSignal } from '../job-runtime/quota';
import { ownsJob, verifiedSession } from '../job-runtime/session';
import { readUpload, UploadTooLarge } from '../job-runtime/upload';
import { isPdfOperation, MAX_PDF_BYTES, validPassword } from './contract';
import { PDF_DIR, pdfQueue } from './jobs';
import type { PdfData } from './jobs';
import { dropPassword, storePassword } from './password';

export async function createPdfJob(request: Request) {
  const id = jobId(request);
  const params = new URL(request.url).searchParams;
  const operation = params.get('operation');
  const presetValues = params.getAll('preset');
  const preset = presetValues[0] ?? 'quality';
  if (!id || !isPdfOperation(operation) || !request.body) {
    return json({ error: 'Phiên hoặc thao tác PDF không hợp lệ.' }, 400);
  }
  if (presetValues.length > 1 || (presetValues.length && operation !== 'compress') ||
      (preset !== 'quality' && preset !== 'strong')) {
    return json({ error: 'Mức nén PDF không hợp lệ.' }, 400);
  }
  if (preset === 'strong' && process.env.PDF_STRONG_COMPRESSION !== '1') {
    return json({ error: 'Mức nén mạnh chưa được bật.' }, 400);
  }
  const limit = MAX_PDF_BYTES + (operation === 'compress' ? 0 : 16_384);
  if (Number(request.headers.get('content-length')) > limit) {
    return json({ error: 'Tệp vượt giới hạn 30 MB.', errorCode: 'FILE_TOO_LARGE', errorParams: { limitMB: 30 } }, 413);
  }

  const signal = uploadSignal(request);
  let stage: string | undefined;
  let session: string | null = null;
  let reserved = false;
  let secretStored = false;
  const member = `pdf:${id}`;

  try {
    session = await verifiedSession(request);
    if (!session) return json({ error: 'Phiên đã hết hạn. Hãy gửi lại để mở phiên mới.' }, 401);
    const queue = pdfQueue();
    const existing = await queue.getJob(id);
    if (existing) {
      if (!await ownsJob(request, existing)) return json({ error: 'Không tìm thấy phiên xử lý.' }, 404);
      if (existing.data.operation !== operation || (existing.data.preset ?? 'quality') !== preset) {
        return json({ error: 'Mã job đã được dùng cho một yêu cầu khác.' }, 409);
      }
      return json({ expiresAt: existing.data.expiresAt }, 202);
    }

    const quota = await reserveUpload(session, member);
    if (quota !== 0) {
      const duplicate = quota === -1 ? await queue.getJob(id) : null;
      if (duplicate && duplicate.data.operation === operation &&
          (duplicate.data.preset ?? 'quality') === preset && await ownsJob(request, duplicate)) {
        return json({ expiresAt: duplicate.data.expiresAt }, 202);
      }
      return quotaResponse(quota);
    }
    reserved = true;

    const data = await readUpload(request.body, signal, limit);
    let pdf: Uint8Array<ArrayBuffer> = new Uint8Array(data.buffer as ArrayBuffer, data.byteOffset, data.byteLength);
    let password: string | undefined;
    if (operation !== 'compress') {
      const type = request.headers.get('content-type') ?? '';
      if (!/^multipart\/form-data;/i.test(type)) return json({ error: 'Gửi PDF và mật khẩu trong biểu mẫu.' }, 400);
      const form = await new Response(pdf, { headers: { 'Content-Type': type } }).formData().catch(() => null);
      const file = form?.get('file');
      const supplied = form?.get('password');
      if (!(file instanceof File) || !validPassword(supplied)) {
        return json({ error: 'Chọn PDF và nhập mật khẩu tối đa 127 byte, không có ký tự xuống dòng.', errorCode: 'INVALID_PDF_PASSWORD' }, 400);
      }
      if (file.size > MAX_PDF_BYTES) throw new UploadTooLarge();
      pdf = new Uint8Array(await file.arrayBuffer());
      password = supplied;
    }
    if (!/%PDF-\d\.\d/.test(new TextDecoder().decode(pdf.subarray(0, 1024)))) {
      return json({ error: 'Tệp không có định dạng PDF hợp lệ.', errorCode: 'INVALID_PDF' }, 422);
    }

    const dir = join(PDF_DIR, id);
    await mkdir(dir, { recursive: true, mode: 0o700 });
    stage = await mkdtemp(join(dir, 'upload-'));
    await writeFile(join(stage, 'source.pdf'), pdf, { mode: 0o600, flag: 'wx' });
    await rename(stage, join(dir, 'input'));
    const expiresAt = Math.floor((await stat(join(dir, 'input', 'source.pdf'))).mtimeMs) + JOB_TTL;
    const job: PdfData = { operation, session, expiresAt, ...(preset === 'strong' ? { preset } : {}) };
    if (password !== undefined) {
      await storePassword(id, job, password);
      secretStored = true;
    }
    // A timed-out queue.add may already have committed. Leave publication and TTL intact.
    reserved = false;
    await queue.add(operation, job, { jobId: id });
    return json({ expiresAt }, 202);
  } catch (error) {
    if (error instanceof UploadTooLarge) return json({ error: 'Tệp vượt giới hạn 30 MB.', errorCode: 'FILE_TOO_LARGE', errorParams: { limitMB: 30 } }, 413);
    if (signal.reason?.name === 'TimeoutError') return json({ error: 'Upload quá thời gian cho phép.' }, 408);
    return unavailable();
  } finally {
    if (stage) await rm(stage, { recursive: true, force: true }).catch(() => {});
    if (reserved && session) {
      if (secretStored) await dropPassword(id).catch(() => {});
      await releaseUpload(session, member).catch(() => {});
    }
  }
}
