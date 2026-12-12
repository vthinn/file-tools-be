import { mkdir, unlink, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { randomUUID } from 'node:crypto';
import { MAX_DOCX_BYTES } from './contract';
import type { OfficeOptions } from './contract';
import { JOB_DIR, inputName, jobId, wordQueue } from './jobs';
import { InvalidOfficeFile, validateOfficeFile } from './validate';

import { json, unavailable } from '../job-runtime/http';
import { publishUpload } from '../job-runtime/storage';
import { quotaResponse, releaseUpload, reserveUpload, uploadSignal } from '../job-runtime/quota';
import { ownsJob, verifiedSession } from '../job-runtime/session';

import { readUpload, UploadTooLarge } from '../job-runtime/upload';

export async function createOfficeJob(request: Request, options: OfficeOptions) {
  const id = jobId(request);
  if (!id) return json({ error: 'Phiên chuyển đổi không hợp lệ.' }, 400);
  const extension = '.' + options.format;
  if (!request.body || !(request.headers.get('x-file-name') ?? '').toLowerCase().endsWith(extension)) {
    return json({ error: `Hãy chọn một tệp ${extension}.` }, 400);
  }
  function accepted(data: { office?: OfficeOptions; expiresAt: number }) {
    const original = data.office ?? { format: 'docx' };
    if (JSON.stringify(original) !== JSON.stringify(options)) {
      return json({ error: 'Mã job này đã được sử dụng với thông số khác.' }, 409);
    }
    return json({ expiresAt: data.expiresAt }, 202);
  }
  let session: string | null = null;
  let release = false;
  const member = `word:${id}`;
  try {
    if (Number(request.headers.get('content-length')) > MAX_DOCX_BYTES) throw new UploadTooLarge();
    session = await verifiedSession(request);
    if (!session) return json({ error: 'Phiên đã hết hạn. Hãy gửi lại để mở phiên mới.' }, 401);
    const queue = wordQueue();
    const existing = await queue.getJob(id);
    if (existing) {
      if (!await ownsJob(request, existing)) return json({ error: 'Không tìm thấy phiên chuyển đổi.' }, 404);
      return accepted(existing.data);
    }
    const quota = await reserveUpload(session, member);
    if (quota !== 0) {
      const duplicate = quota === -1 ? await queue.getJob(id) : null;
      if (duplicate && await ownsJob(request, duplicate)) return accepted(duplicate.data);
      return quotaResponse(quota);
    }
    release = true;
    const bytes = await readUpload(request.body, uploadSignal(request), MAX_DOCX_BYTES);
    if (!bytes.length) return json({ error: 'Tệp tài liệu rỗng.', errorCode: 'EMPTY_OFFICE_FILE' }, 400);
    await validateOfficeFile(bytes, options);

    const dir = join(JOB_DIR, id);
    await mkdir(dir, { recursive: true, mode: 0o700 });
    const stage = join(dir, `upload-${randomUUID()}`);
    const input = join(dir, inputName(options.format));
    const expiresAt = await (async () => {
      try {
        await writeFile(stage, bytes, { mode: 0o600, flag: 'wx' });
        return await publishUpload(stage, input);
      } finally {
        await unlink(stage).catch(() => {});
      }
    })();
    if (expiresAt <= Date.now()) return json({ error: 'Phiên chuyển đổi đã hết hạn.' }, 410);
    // Once enqueuing starts, a Redis timeout may still mean the job was accepted.
    release = false;
    await queue.add('convert', { expiresAt, session, office: options }, { jobId: id });
    return json({ expiresAt }, 202);
  } catch (error) {
    if (error instanceof UploadTooLarge) return json({ error: 'Tệp vượt giới hạn 20 MB.', errorCode: 'FILE_TOO_LARGE', errorParams: { limitMB: 20 } }, 413);
    if (error instanceof InvalidOfficeFile) return json({ error: error.message }, 422);
    if (error instanceof Error && error.name === 'TimeoutError') return json({ error: 'Upload quá thời gian cho phép.' }, 408);
    return unavailable();
  } finally {
    if (release && session) await releaseUpload(session, member).catch(() => {});
  }
}
