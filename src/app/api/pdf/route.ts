import { json, unavailable } from '../../../features/job-runtime/http';
import { jobId, jobState } from '../../../features/job-runtime/queue';
import { ownsJob } from '../../../features/job-runtime/session';
import type { PdfStatus } from '../../../features/pdf-server/contract';
import { pdfQueue } from '../../../features/pdf-server/jobs';
import { pdfErrors } from '../../../features/pdf-server/qpdf';
import { createPdfJob } from '../../../features/pdf-server/upload';

export const runtime = 'nodejs';
export const POST = createPdfJob;

export async function GET(request: Request) {
  const id = jobId(request);
  if (!id) return json({ error: 'Không tìm thấy phiên xử lý.' }, 404);
  try {
    const job = await pdfQueue().getJob(id);
    if (!job || !await ownsJob(request, job)) return json({ error: 'Không tìm thấy phiên xử lý.' }, 404);
    const state = jobState(job.data.expiresAt, await job.getState());
    const status: PdfStatus = { state, expiresAt: job.data.expiresAt };
    if (state === 'failed') {
      status.error = Object.values(pdfErrors).find((message) => message === job.failedReason) ??
        'Không thể xử lý PDF. Hãy kiểm tra tệp và thử lại.';
    }
    if (state === 'ready' && job.returnvalue) {
      const { inputBytes, outputBytes } = job.returnvalue;
      status.result = { inputBytes, outputBytes };
    }
    return json(status);
  } catch {
    return unavailable();
  }
}
