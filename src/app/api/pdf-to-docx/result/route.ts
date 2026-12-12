import { join } from 'node:path';
import { downloadFile, json, unavailable } from '../../../../features/job-runtime/http';
import { jobId } from '../../../../features/job-runtime/queue';
import { ownsJob } from '../../../../features/job-runtime/session';
import { DOCX_DIR, docxQueue } from '../../../../features/pdf-docx/jobs';

export async function GET(request: Request) {
  const id = jobId(request);
  if (!id) return json({ error: 'Không tìm thấy job.' }, 404);
  try {
    const job = await docxQueue().getJob(id);
    if (!job || !await ownsJob(request, job)) return json({ error: 'Không tìm thấy job.' }, 404);
    if (Date.now() >= job.data.expiresAt) return json({ error: 'Tệp đã hết hạn.' }, 410);
    if (await job.getState() !== 'completed') return json({ error: 'Không có kết quả để tải.', errorCode: 'RESULT_UNAVAILABLE' }, 409);
    if (!/^attempt-[a-z0-9]+$/i.test(job.returnvalue.attempt)) return unavailable();
    return await downloadFile(join(DOCX_DIR, id, job.returnvalue.attempt, 'out.docx'),
      'pdf-sang-word.docx', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document');
  } catch (error) {
    return (error as NodeJS.ErrnoException).code === 'ENOENT' ? json({ error: 'Tệp đã hết hạn.' }, 410) : unavailable();
  }
}
