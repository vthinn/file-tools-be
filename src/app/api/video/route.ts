import { ownsJob } from '../../../features/job-runtime/session';
import { access, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { json, unavailable } from '../../../features/job-runtime/http';
import { jobId, jobState } from '../../../features/job-runtime/queue';
import { mediaErrors } from '../../../features/media/contract';
import type { VideoStatus } from '../../../features/media/contract';
import { MEDIA_DIR, mediaQueue } from '../../../features/media/jobs';
import { createMediaJob } from '../../../features/media/upload';

export const runtime = 'nodejs';
export const POST = createMediaJob;

export async function GET(request: Request) {
  const id = jobId(request);
  if (!id) return json({ error: 'Không tìm thấy phiên xử lý.' }, 404);
  try {
    const job = await mediaQueue().getJob(id);
    if (!job || !await ownsJob(request, job)) return json({ error: 'Không tìm thấy phiên xử lý.' }, 404);
    const current = jobState(job.data.expiresAt, await job.getState());
    const cancelled = current !== 'expired' &&
      await access(join(MEDIA_DIR, id, 'cancelled')).then(() => true, () => false);
    const state = cancelled ? 'cancelled' : current;
    const status: VideoStatus & { errorCode?: string } = { state, expiresAt: job.data.expiresAt };
    if (state === 'running' && typeof job.progress === 'number') status.progress = job.progress;
    if (state === 'failed') {
      const reason = Object.entries(mediaErrors).find(([, message]) => message === job.failedReason);
      status.errorCode = reason ? `VIDEO_${reason[0].replace(/[A-Z]/g, letter => '_' + letter).toUpperCase()}` : 'VIDEO_PROCESSING_FAILED';
      status.error = reason?.[1] ?? (job.data.options.tool === 'merge' && (job.failedReason.startsWith('Clip ') || job.failedReason === 'Tổng thời lượng ghép vượt quá 10 phút.')
        ? job.failedReason : job.data.options.tool === 'extract-audio' ? mediaErrors.audioOutput : mediaErrors.output);
    }
    if (state === 'ready' && job.returnvalue) {
      const { inputBytes, outputBytes, inputHadAudio } = job.returnvalue;
      status.result = { inputBytes, outputBytes, ...(inputHadAudio === undefined ? {} : { inputHadAudio }) };
    }
    return json(status);
  } catch {
    return unavailable();
  }
}

export async function DELETE(request: Request) {
  const id = jobId(request);
  if (!id) return json({ error: 'Không tìm thấy phiên xử lý.' }, 404);
  try {
    const job = await mediaQueue().getJob(id);
    if (!job || !await ownsJob(request, job)) return json({ error: 'Không tìm thấy phiên xử lý.' }, 404);
    const state = jobState(job.data.expiresAt, await job.getState());
    if (state !== 'queued' && state !== 'running') return json({ error: 'Job đã kết thúc.', errorCode: 'JOB_FINISHED' }, 409);
    await writeFile(join(MEDIA_DIR, id, 'cancelled'), '', { mode: 0o600 });
    return json({ state: 'cancelled', expiresAt: job.data.expiresAt } satisfies VideoStatus, 202);
  } catch {
    return unavailable();
  }
}
