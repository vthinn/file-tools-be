import { ownsJob } from '../../../../features/job-runtime/session';
import { access } from 'node:fs/promises';
import { basename, join } from 'node:path';
import { downloadFile, json, unavailable } from '../../../../features/job-runtime/http';
import { jobId } from '../../../../features/job-runtime/queue';
import { audioOutputs } from '../../../../features/media/contract';
import { MEDIA_DIR, findMediaJob } from '../../../../features/media/jobs';

import { subtitleState } from '../../../../features/media/subtitles/state';

export const runtime = 'nodejs';

export async function GET(request: Request) {
  const id = jobId(request);
  if (!id) return json({ error: 'Không tìm thấy kết quả.' }, 404);
  try {
    const job = await findMediaJob(id);
    if (!job || !await ownsJob(request, job)) return json({ error: 'Không tìm thấy kết quả.' }, 404);
    if (Date.now() >= job.data.expiresAt) return json({ error: 'Tệp đã hết hạn.' }, 410);
    const output = job.returnvalue?.file;
    const { options } = job.data;
    const extension = options.tool === 'extract-audio' ? options.format : (options.tool === 'download-link' || options.tool === 'youtube') ? options.format ?? 'mp4' : 'mp4';
    const cancelled = (options.tool === 'subtitles' && (await subtitleState(id)).value.cancelled) || await access(join(MEDIA_DIR, id, 'cancelled')).then(() => true, () => false);
    if (cancelled || !output || !/^attempt-[a-z0-9]+\/output\.(mp4|mp3|wav)$/i.test(output) || basename(output) !== `output.${extension}` || await job.getState() !== 'completed') {
      return json({ error: 'Video chưa sẵn sàng để tải.', errorCode: 'RESULT_UNAVAILABLE' }, 409);
    }
    const names = { subtitles: 'video-subtitles.mp4', 'download-link': 'video.mp4', youtube: 'youtube-video.mp4', reframe: 'video-da-doi-khung.mp4', rotate: 'video-da-xoay.mp4', mute: 'video-da-tat-tieng.mp4', merge: 'video-da-ghep.mp4', trim: 'video-da-cat.mp4', compress: 'video-da-nen.mp4', 'convert-mp4': 'video-da-chuyen.mp4' };
    const file = extension === 'mp3' && options.tool !== 'extract-audio' ? { filename: `${options.tool === 'download-link' ? options.source ?? 'video' : 'youtube'}-audio.mp3`, mime: 'audio/mpeg' } : options.tool === 'extract-audio'
      ? audioOutputs[options.format] : { filename: options.tool === 'download-link' && options.source ? `${options.source}-video.mp4` : names[options.tool], mime: 'video/mp4' };
    return await downloadFile(join(MEDIA_DIR, id, output), file.filename, file.mime);
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'ENOENT') return json({ error: 'Tệp đã hết hạn.' }, 410);
    return unavailable();
  }
}


// Native form downloads stream large results straight to the browser download manager.
export async function POST(request: Request) {
  if (request.headers.get('sec-fetch-site') === 'cross-site' ||
      request.headers.get('content-type') !== 'application/x-www-form-urlencoded' ||
      Number(request.headers.get('content-length')) > 70 || !request.body) {
    return json({ error: 'Yêu cầu tải không hợp lệ.' }, 400);
  }
  const reader = request.body.getReader();
  const chunks: Buffer[] = [];
  let length = 0;
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    length += value.byteLength;
    if (length > 70) {
      await reader.cancel();
      return json({ error: 'Yêu cầu tải không hợp lệ.' }, 400);
    }
    chunks.push(Buffer.from(value));
  }
  const token = new URLSearchParams(Buffer.concat(chunks).toString()).get('token') ?? '';
  const headers = new Headers(request.headers);
  headers.set('x-job-token', token);
  return GET(new Request(request.url, { headers }));
}
