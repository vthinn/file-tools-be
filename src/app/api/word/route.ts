import { ownsJob } from '../../../features/job-runtime/session';
import { createOfficeJob } from '../../../features/word/api';
import { json, unavailable } from '../../../features/job-runtime/http';
import { jobState } from '../../../features/job-runtime/queue';
import { jobId, wordQueue } from '../../../features/word/jobs';
import type { WordStatus } from '../../../features/word/contract';

export const runtime = 'nodejs';
export function POST(request: Request) {
  return createOfficeJob(request, { format: 'docx' });
}

export async function GET(request: Request) {
  const id = jobId(request);
  if (!id) return json({ error: 'Không tìm thấy phiên chuyển đổi.' }, 404);
  try {
    const job = await wordQueue().getJob(id);
    if (!job || !await ownsJob(request, job)) return json({ error: 'Không tìm thấy phiên chuyển đổi.' }, 404);
    const state = jobState(job.data.expiresAt, await job.getState());
    return json({ state, expiresAt: job.data.expiresAt } satisfies WordStatus);
  } catch {
    return unavailable();
  }
}
