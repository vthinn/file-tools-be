import { join } from 'node:path';
import { downloadFile, json, unavailable } from '../../../../features/job-runtime/http';
import { jobId } from '../../../../features/job-runtime/queue';
import { ownsJob } from '../../../../features/job-runtime/session';
import { EDITABLE_PPTX_DIR, editablePptxEnabled, editablePptxQueue, PPTX_DIR, pptxQueue } from '../../../../features/pdf-pptx/jobs';

export async function GET(request: Request) {
  const mode = new URL(request.url).searchParams.get('mode') ?? 'image';
  if (mode !== 'image' && mode !== 'editable') return json({ error: 'Chế độ chuyển đổi không hợp lệ.' }, 400);
  const editable = mode === 'editable';
  if (editable && !editablePptxEnabled()) return json({ error: 'PPTX chỉnh sửa chưa được bật.' }, 404);
  const id = jobId(request);
  if (!id) return json({ error: 'Không tìm thấy job.' }, 404);
  try {
    const job = await (editable ? editablePptxQueue() : pptxQueue()).getJob(id);
    if (!job || !await ownsJob(request, job)) return json({ error: 'Không tìm thấy job.' }, 404);
    if (Date.now() >= job.data.expiresAt) return json({ error: 'Tệp đã hết hạn.' }, 410);
    if (await job.getState() !== 'completed') return json({ error: 'Không có kết quả để tải.', errorCode: 'RESULT_UNAVAILABLE' }, 409);
    if (!/^attempt-[a-z0-9]+$/i.test(job.returnvalue.attempt)) return unavailable();
    return await downloadFile(join(editable ? EDITABLE_PPTX_DIR : PPTX_DIR, id, job.returnvalue.attempt, 'out.pptx'),
      'pdf-sang-powerpoint.pptx', 'application/vnd.openxmlformats-officedocument.presentationml.presentation');
  } catch (error) {
    return (error as NodeJS.ErrnoException).code === 'ENOENT' ? json({ error: 'Tệp đã hết hạn.' }, 410) : unavailable();
  }
}
