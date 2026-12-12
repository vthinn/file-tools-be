import { ownsJob } from '../../../../features/job-runtime/session';
import { join } from 'node:path';
import { downloadFile, json, unavailable } from '../../../../features/job-runtime/http';
import { JOB_DIR, jobId, wordQueue } from '../../../../features/word/jobs';

export const runtime = 'nodejs';

export async function GET(request: Request) {
  const id = jobId(request);
  if (!id) return json({ error: 'Không tìm thấy kết quả.' }, 404);
  try {
    const job = await wordQueue().getJob(id);
    if (!job || !await ownsJob(request, job)) return json({ error: 'Không tìm thấy kết quả.' }, 404);
    if (Date.now() >= job.data.expiresAt) return json({ error: 'Tệp đã hết hạn.' }, 410);
    const output = job.returnvalue?.file;
    if (!output || !/^attempt-[a-z0-9]+\/source\.pdf$/i.test(output) || await job.getState() !== 'completed') {
      return json({ error: 'PDF chưa sẵn sàng.', errorCode: 'RESULT_UNAVAILABLE' }, 409);
    }

    const format = job.data.office?.format ?? 'docx';
    const filename = format === 'docx' ? 'word-da-chuyen.pdf' : `${format}-da-chuyen.pdf`;
    return await downloadFile(join(JOB_DIR, id, output), filename, 'application/pdf');
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'ENOENT') return json({ error: 'Tệp đã hết hạn.' }, 410);
    return unavailable();
  }
}
