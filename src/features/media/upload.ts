import { createWriteStream } from 'node:fs';
import { mkdir, mkdtemp, open, readFile, rename, rm, stat, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { Readable, Transform } from 'node:stream';
import { pipeline } from 'node:stream/promises';
import { json, unavailable } from '../job-runtime/http';
import { quotaResponse, releaseUpload, reserveUpload, uploadSignal } from '../job-runtime/quota';
import { ownsJob, verifiedSession } from '../job-runtime/session';
import { JOB_TTL, jobId } from '../job-runtime/queue';
import { MAX_VIDEO_BYTES, mediaErrors, validRange } from './contract';
import type { VideoOptions } from './contract';
import { MEDIA_DIR, VIDEO_SOURCE, mediaQueue } from './jobs';

class UploadTooLarge extends Error {}

function optionsFrom(request: Request): VideoOptions | null {
  const url = new URL(request.url);
  const tool = url.searchParams.get('tool');
  if (tool === 'trim') {
    const startText = url.searchParams.get('start');
    const endText = url.searchParams.get('end');
    const start = Number(startText);
    const end = Number(endText);
    if (startText?.trim() && endText?.trim() && validRange(start, end)) return { tool, start, end };
  }
  if (tool === 'compress') {
    const preset = url.searchParams.get('preset');
    if (preset === 'quality' || preset === 'small') return { tool, preset };
  }
  return null;
}

export async function createMediaJob(request: Request) {
  const id = jobId(request);
  const filename = request.headers.get('x-file-name') ?? '';
  const options = optionsFrom(request);
  if (!id || !options) return json({ error: 'Phiên xử lý hoặc thông số video không hợp lệ.' }, 400);
  if (!request.body || !/\.mp4$/i.test(filename)) return json({ error: 'Hãy chọn một tệp .mp4.' }, 400);
  if (Number(request.headers.get('content-length')) > MAX_VIDEO_BYTES) {
    return json({ error: 'Tệp video vượt giới hạn 250 MB.' }, 413);
  }

  let stage: string | undefined;
  let session: string | null = null;
  let release = false;
  const member = `video:${id}`;
  const signal = uploadSignal(request);
  try {
    session = await verifiedSession(request);
    if (!session) return json({ error: 'Phiên đã hết hạn. Hãy gửi lại để mở phiên mới.' }, 401);
    const queue = mediaQueue();
    const existing = await queue.getJob(id);
    if (existing) {
      if (!await ownsJob(request, existing)) return json({ error: 'Không tìm thấy phiên xử lý.' }, 404);
      return json({ expiresAt: existing.data.expiresAt }, 202);
    }
    const quota = await reserveUpload(session, member);
    if (quota !== 0) {
      const duplicate = quota === -1 ? await queue.getJob(id) : null;
      if (duplicate && await ownsJob(request, duplicate)) return json({ expiresAt: duplicate.data.expiresAt }, 202);
      return quotaResponse(quota);
    }
    release = true;

    const dir = join(MEDIA_DIR, id);
    await mkdir(dir, { recursive: true, mode: 0o700 });
    stage = await mkdtemp(join(dir, 'upload-'));
    const source = join(stage, 'source.mp4');
    let bytes = 0;
    const limit = new Transform({
      transform(chunk: Buffer, _encoding, callback) {
        bytes += chunk.length;
        if (bytes > MAX_VIDEO_BYTES) callback(new UploadTooLarge());
        else callback(null, chunk);
      },
    });
    const incoming = Readable.fromWeb(request.body as unknown as import('node:stream/web').ReadableStream<Uint8Array>);
    await pipeline(incoming, limit, createWriteStream(source, { flags: 'wx', mode: 0o600 }), { signal });
    if (bytes < 12) return json({ error: mediaErrors.format }, 422);
    const handle = await open(source);
    try {
      const header = Buffer.alloc(12);
      await handle.read(header, 0, 12, 0);
      if (header.toString('ascii', 4, 8) !== 'ftyp') return json({ error: mediaErrors.format }, 422);
    } finally {
      await handle.close();
    }

    await writeFile(join(stage, 'options.json'), JSON.stringify(options), { mode: 0o600 });
    await rename(stage, join(dir, 'input')).catch((error: NodeJS.ErrnoException) => {
      if (error.code !== 'EEXIST' && error.code !== 'ENOTEMPTY') throw error;
    });
    const persisted: VideoOptions = JSON.parse(await readFile(join(dir, 'input', 'options.json'), 'utf8'));
    const expiresAt = (await stat(join(dir, VIDEO_SOURCE))).mtimeMs + JOB_TTL;
    if (expiresAt <= Date.now()) return json({ error: 'Phiên xử lý đã hết hạn.' }, 410);
    release = false;
    await queue.add('convert', { expiresAt, session, options: persisted }, { jobId: id });
    return json({ expiresAt }, 202);
  } catch (error) {
    if (error instanceof UploadTooLarge) return json({ error: 'Tệp video vượt giới hạn 250 MB.' }, 413);
    if (signal.reason?.name === 'TimeoutError') return json({ error: 'Upload quá thời gian cho phép.' }, 408);
    return unavailable();
  } finally {
    if (stage) await rm(stage, { recursive: true, force: true }).catch(() => {});
    if (release && session) await releaseUpload(session, member).catch(() => {});
  }
}
