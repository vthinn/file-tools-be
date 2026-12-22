import { ownsJob } from '../../../features/job-runtime/session';
import { access, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { json, unavailable } from '../../../features/job-runtime/http';
import { jobId, jobState } from '../../../features/job-runtime/queue';
import { MAX_VIDEO_SECONDS, mediaErrors } from '../../../features/media/contract';
import type { VideoStatus } from '../../../features/media/contract';
import { MEDIA_DIR, findMediaJob } from '../../../features/media/jobs';
import { createMediaJob } from '../../../features/media/upload';
import { YOUTUBE_LIMIT_ERROR } from '../../../features/media/youtube-limits';

import { createSubtitleJob } from '../../../features/media/subtitles/upload';
import { cancelSubtitle, getSubtitleStatus } from '../../../features/media/subtitles/http';

export const runtime = 'nodejs';
export function POST(request: Request) {
  return new URL(request.url).searchParams.get('tool') === 'subtitles'
    ? createSubtitleJob(request) : createMediaJob(request);
}

export async function GET(request: Request) {
  const id = jobId(request);
  if (!id) return json({ error: 'Không tìm thấy phiên xử lý.' }, 404);
  try {
    const job = await findMediaJob(id);
    if (!job || !await ownsJob(request, job)) return json({ error: 'Không tìm thấy phiên xử lý.' }, 404);
    if (job.data.options.tool === 'subtitles') return json(await getSubtitleStatus(id, job));
    const current = jobState(job.data.expiresAt, await job.getState());
    const cancelled = current !== 'expired' &&
      await access(join(MEDIA_DIR, id, 'cancelled')).then(() => true, () => false);
    const state = cancelled ? 'cancelled' : current;
    const status: VideoStatus = { state, expiresAt: job.data.expiresAt };
    if (state === 'running') {
      const progress = job.progress;
      const measured = job.data.options.tool === 'youtube' || job.data.options.tool === 'download-link';
      if (!measured && typeof progress === 'number') status.progress = progress;
      if (measured && typeof progress === 'object' && progress && 'stage' in progress) {
        Object.assign(status, progress);
      }
    }
    if (state === 'ready' && job.data.options.tool === 'youtube') status.progress = 100;
    if (state === 'failed') {
      const tool = job.data.options.tool;
      const clip = tool === 'merge' ? /^Clip (\d+) — (.+)$/.exec(job.failedReason) : null;
      const reason = Object.entries(mediaErrors).find(([, message]) => message === (clip?.[2] ?? job.failedReason));
      status.errorCode = reason ? `VIDEO_${reason[0].replace(/[A-Z]/g, letter => '_' + letter).toUpperCase()}` : 'VIDEO_PROCESSING_FAILED';
      if (clip && reason) status.errorParams = { clipIndex: Number(clip[1]) };
      if (reason?.[0] === 'mergeDuration') status.errorParams = { limitMinutes: MAX_VIDEO_SECONDS / 60 };
      status.error = reason || (tool === 'merge' && job.failedReason.startsWith('Clip '))
        ? job.failedReason : tool === 'extract-audio' ? mediaErrors.audioOutput : mediaErrors.output;
    }
    if (state === 'failed' && job.data.options.tool === 'youtube' && status.errorCode === 'VIDEO_PROCESSING_FAILED') {
      const limited = job.failedReason === YOUTUBE_LIMIT_ERROR;
      status.errorCode = limited ? 'YOUTUBE_LIMIT' : 'YOUTUBE_UNAVAILABLE';
      status.error = limited ? YOUTUBE_LIMIT_ERROR : 'Không tải được video này từ YouTube.';
    }
    if (state === 'failed' && job.data.options.tool === 'download-link' && status.errorCode === 'VIDEO_PROCESSING_FAILED') {
      const code = job.failedReason;
      status.errorCode = ['SOURCE_BLOCKED', 'SOURCE_EXPIRED', 'SOURCE_UNAVAILABLE', 'ACCESS_REQUIRED', 'MULTIPLE_VIDEOS', 'DOWNLOAD_LIMIT', 'OUTPUT_INVALID'].includes(code)
        ? code : 'SOURCE_UNAVAILABLE';
      const messages: Record<string, string> = {
        SOURCE_BLOCKED: 'Nguồn video chưa được hỗ trợ.',
        SOURCE_EXPIRED: 'Liên kết nguồn đã hết hạn.',
        ACCESS_REQUIRED: 'Nguồn yêu cầu quyền truy cập.',
        MULTIPLE_VIDEOS: 'Hãy chọn liên kết của một video.',
        DOWNLOAD_LIMIT: 'Video vượt giới hạn dung lượng hoặc thời gian.',
        OUTPUT_INVALID: 'Nguồn trả về tệp video không hợp lệ.',
      };
      status.error = messages[status.errorCode] ?? 'Không tải được video từ nguồn này.';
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
    const job = await findMediaJob(id);
    if (!job || !await ownsJob(request, job)) return json({ error: 'Không tìm thấy phiên xử lý.' }, 404);
    if (job.data.options.tool === 'subtitles') return await cancelSubtitle(id, job);
    const state = jobState(job.data.expiresAt, await job.getState());
    if (state !== 'queued' && state !== 'running') return json({ error: 'Job đã kết thúc.', errorCode: 'JOB_FINISHED' }, 409);
    await writeFile(join(MEDIA_DIR, id, 'cancelled'), '', { mode: 0o600 });
    return json({ state: 'cancelled', expiresAt: job.data.expiresAt } satisfies VideoStatus, 202);
  } catch {
    return unavailable();
  }
}
