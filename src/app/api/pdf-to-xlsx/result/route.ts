import { join } from 'node:path';
import { downloadFile, json, unavailable } from '../../../../features/job-runtime/http';
import { jobId } from '../../../../features/job-runtime/queue';
import { ownsJob } from '../../../../features/job-runtime/session';
import { SCAN_XLSX_DIR, scanXlsxEnabled, scanXlsxQueue, XLSX_DIR, xlsxQueue } from '../../../../features/pdf-xlsx/jobs';

export async function GET(request: Request) {
  const scan = new URL(request.url).searchParams.get('mode') === 'scan';
  if (scan && !scanXlsxEnabled()) return json({ error: 'OCR bảng scan chưa được bật.' }, 404);
  const id = jobId(request);
  if (!id) return json({ error: 'Không tìm thấy job.' }, 404);
  try {
    const job = await (scan ? scanXlsxQueue() : xlsxQueue()).getJob(id);
    if (!job || !await ownsJob(request, job)) return json({ error: 'Không tìm thấy job.' }, 404);
    if (Date.now() >= job.data.expiresAt) return json({ error: 'Tệp đã hết hạn.' }, 410);
    if (await job.getState() !== 'completed') return json({ error: 'Không có kết quả để tải.', errorCode: 'RESULT_UNAVAILABLE' }, 409);
    if (!/^attempt-[a-z0-9]+$/i.test(job.returnvalue.attempt)) return unavailable();
    return await downloadFile(join(scan ? SCAN_XLSX_DIR : XLSX_DIR, id, job.returnvalue.attempt, 'out.xlsx'),
      'pdf-sang-excel.xlsx', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
  } catch (error) {
    return (error as NodeJS.ErrnoException).code === 'ENOENT' ? json({ error: 'Tệp đã hết hạn.' }, 410) : unavailable();
  }
}
