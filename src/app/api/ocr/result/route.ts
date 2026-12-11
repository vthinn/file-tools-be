import { join } from 'node:path';
import { downloadFile, json, unavailable } from '../../../../features/job-runtime/http';
import { jobId } from '../../../../features/job-runtime/queue';
import { ownsJob } from '../../../../features/job-runtime/session';
import { OCR_NAMES } from '../../../../features/ocr/contract';
import { OCR_DIR, ocrCancelled, ocrQueue } from '../../../../features/ocr/jobs';

export async function GET(request: Request) {
  const id = jobId(request);
  const format = new URL(request.url).searchParams.get('format') ?? 'txt';
  if (format !== 'pdf' && format !== 'txt') return json({ error: 'Định dạng không hợp lệ.' }, 400);
  if (!id) return json({ error: 'Không tìm thấy job.' }, 404);
  try {
    const job = await ocrQueue().getJob(id);
    if (!job || !await ownsJob(request, job)) return json({ error: 'Không tìm thấy job.' }, 404);
    if (Date.now() >= job.data.expiresAt) return json({ error: 'Tệp đã hết hạn.' }, 410);
    if (await ocrCancelled(id) || await job.getState() !== 'completed') return json({ error: 'Không có kết quả để tải.', errorCode: 'RESULT_UNAVAILABLE' }, 409);
    if (format === 'pdf' && job.data.kind !== 'pdf') return json({ error: 'Không có kết quả PDF.' }, 404);
    if (!/^attempt-[a-z0-9]+$/i.test(job.returnvalue.attempt)) return unavailable();
    return await downloadFile(join(OCR_DIR, id, job.returnvalue.attempt, `out.${format}`), OCR_NAMES[format],
      format === 'pdf' ? 'application/pdf' : 'text/plain; charset=utf-8');
  } catch (error) {
    return (error as NodeJS.ErrnoException).code === 'ENOENT' ? json({ error: 'Tệp đã hết hạn.' }, 410) : unavailable();
  }
}
