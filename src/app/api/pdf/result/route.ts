import { join } from 'node:path';
import { downloadFile, json, unavailable } from '../../../../features/job-runtime/http';
import { jobId } from '../../../../features/job-runtime/queue';
import { ownsJob } from '../../../../features/job-runtime/session';
import { serverPdfTools } from '../../../../features/pdf-server/contract';
import { PDF_DIR, pdfQueue } from '../../../../features/pdf-server/jobs';

export const runtime = 'nodejs';

export async function GET(request: Request) {
  const id = jobId(request);
  if (!id) return json({ error: 'Không tìm thấy kết quả.' }, 404);
  try {
    const job = await pdfQueue().getJob(id);
    if (!job || !await ownsJob(request, job)) return json({ error: 'Không tìm thấy kết quả.' }, 404);
    if (Date.now() >= job.data.expiresAt) return json({ error: 'Tệp đã hết hạn.' }, 410);
    const file = job.returnvalue?.file;
    if (!file || !/^attempt-[a-z0-9]+\/output\.pdf$/i.test(file) || await job.getState() !== 'completed') {
      return json({ error: 'PDF chưa sẵn sàng để tải.', errorCode: 'RESULT_UNAVAILABLE' }, 409);
    }
    return await downloadFile(join(PDF_DIR, id, file), serverPdfTools[job.data.operation].name, 'application/pdf');
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'ENOENT') return json({ error: 'Tệp đã hết hạn.' }, 410);
    return unavailable();
  }
}
