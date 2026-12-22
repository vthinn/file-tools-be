import { createHmac } from 'node:crypto';
import { VideoLinkError } from './video-link-url';
import { acceptedVideoLink, registeredVideoProvider } from './video-link-source';
import { createWriteStream } from 'node:fs';
import { mkdir, mkdtemp, open, readFile, rename, rm, stat, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { Readable, Transform } from 'node:stream';
import { pipeline } from 'node:stream/promises';
import { json, unavailable } from '../job-runtime/http';
import { quotaResponse, releaseUpload, reserveUpload, uploadSignal } from '../job-runtime/quota';
import { ownsJob, verifiedSession } from '../job-runtime/session';
import { JOB_TTL, jobId } from '../job-runtime/queue';
import { BYTES_PER_MB, MAX_VIDEO_BYTES, validTargetBytes, audioOutputs, mediaErrors, mp4SourceFormat, ROTATION_ANGLES, VIDEO_FRAMES, validRange } from './contract';
import type { AudioFormat, VideoAspect } from './contract';
import { MEDIA_DIR, VIDEO_SOURCE, MERGE_MANIFEST, findMediaJob, mediaQueue, videoDownloadQueue, videoConvertEnabled, videoMergeEnabled, videoEditsEnabled, videoReframeEnabled, videoTargetCompressionEnabled, videoAudioExtractEnabled } from './jobs';

import { MergeUploadError, saveMergeClips } from './merge-upload';

import type { MediaOptions } from './jobs';

class UploadTooLarge extends Error {}

function videoTooLarge(error = 'Tệp video vượt giới hạn 250 MB.') {
  return json({ error, errorCode: 'VIDEO_TOO_LARGE', errorParams: { limitMB: MAX_VIDEO_BYTES / BYTES_PER_MB } }, 413);
}

function optionsFrom(request: Request, filename: string): MediaOptions | null {
  const url = new URL(request.url);
  const tool = url.searchParams.get('tool');
  if (tool === 'youtube') {
    const videoId = url.searchParams.get('videoId') ?? '';
    const format = url.searchParams.get('format') ?? 'mp4';
    return /^[A-Za-z0-9_-]{11}$/.test(videoId) && (format === 'mp4' || format === 'mp3') ? { tool, videoId, format } : null;
  }
  if (tool === 'extract-audio') {
    const formats = url.searchParams.getAll('format');
    return formats.length === 1 && Object.hasOwn(audioOutputs, formats[0])
      ? { tool, format: formats[0] as AudioFormat } : null;
  }
  if (tool === 'convert-mp4') {
    const sourceFormat = mp4SourceFormat(filename);
    return sourceFormat ? { tool, sourceFormat } : null;
  }
  if (tool === 'reframe') {
    const aspect = url.searchParams.get('aspect');
    const mode = url.searchParams.get('mode');
    const anchors = ['anchorX', 'anchorY'].map(name => url.searchParams.get(name) ?? '0.5');
    const [anchorX, anchorY] = anchors.map(Number);
    if (!aspect || !Object.hasOwn(VIDEO_FRAMES, aspect) || (mode !== 'fit' && mode !== 'fill') ||
        anchors.some(value => !value.trim()) || ![anchorX, anchorY].every(value => value >= 0 && value <= 1)) return null;
    return { tool, aspect: aspect as VideoAspect, mode, anchorX, anchorY };
  }
  if (tool === 'rotate') {
    const degrees = ROTATION_ANGLES.find(angle => String(angle) === url.searchParams.get('degrees'));
    return degrees ? { tool, degrees } : null;
  }
  if (tool === 'mute') return { tool };
  if (tool === 'merge') return { tool };
  if (tool === 'trim') {
    const startText = url.searchParams.get('start');
    const endText = url.searchParams.get('end');
    const start = Number(startText);
    const end = Number(endText);
    if (startText?.trim() && endText?.trim() && validRange(start, end)) return { tool, start, end };
  }
  if (tool === 'compress') {
    const preset = url.searchParams.get('preset');
    const targets = url.searchParams.getAll('targetBytes');
    if (preset === 'target') {
      const targetBytes = Number(targets[0]);
      return url.searchParams.getAll('preset').length === 1 && targets.length === 1 &&
        /^[0-9]+$/.test(targets[0]) && validTargetBytes(targetBytes) ? { tool, preset, targetBytes } : null;
    }
    if (targets.length) return null;
    if (preset === 'quality' || preset === 'small') return { tool, preset };
  }
  return null;
}

function sameConversion(stored: MediaOptions, requested: MediaOptions) {
  if (stored.tool === 'subtitles' || requested.tool === 'subtitles') return false;
  if (stored.tool === 'download-link' || requested.tool === 'download-link') {
    return stored.tool === 'download-link' && requested.tool === 'download-link' && stored.fingerprint === requested.fingerprint;
  }
  if (stored.tool === 'youtube' || requested.tool === 'youtube') {
    return stored.tool === 'youtube' && requested.tool === 'youtube' && stored.videoId === requested.videoId && (stored.format ?? 'mp4') === (requested.format ?? 'mp4');
  }
  if (stored.tool === 'extract-audio' || requested.tool === 'extract-audio') {
    return stored.tool === 'extract-audio' && requested.tool === 'extract-audio' && stored.format === requested.format;
  }
  if ((stored.tool === 'compress' && stored.preset === 'target') ||
      (requested.tool === 'compress' && requested.preset === 'target')) {
    return stored.tool === 'compress' && stored.preset === 'target' &&
      requested.tool === 'compress' && requested.preset === 'target' && stored.targetBytes === requested.targetBytes;
  }
  if (stored.tool === 'reframe' || requested.tool === 'reframe') {
    return stored.tool === 'reframe' && requested.tool === 'reframe' &&
      stored.aspect === requested.aspect && stored.mode === requested.mode &&
      stored.anchorX === requested.anchorX && stored.anchorY === requested.anchorY;
  }
  if (stored.tool === 'rotate' || requested.tool === 'rotate') {
    return stored.tool === 'rotate' && requested.tool === 'rotate' && stored.degrees === requested.degrees;
  }
  if (stored.tool === 'mute' || requested.tool === 'mute') return stored.tool === requested.tool;
  if (stored.tool === 'merge' || requested.tool === 'merge') return stored.tool === requested.tool;
  if (stored.tool !== 'convert-mp4' && requested.tool !== 'convert-mp4') return true;
  return stored.tool === 'convert-mp4' && requested.tool === 'convert-mp4' && stored.sourceFormat === requested.sourceFormat;
}

function existingResponse(data: { options: MediaOptions; expiresAt: number }, options: MediaOptions) {
  return sameConversion(data.options, options) ? json({ expiresAt: data.expiresAt }, 202)
    : json({ error: 'Mã job đã dùng với tùy chọn khác.' }, 409);
}

export async function createMediaJob(request: Request) {
  const id = jobId(request);
  const filename = request.headers.get('x-file-name') ?? '';
  const isDirect = new URL(request.url).searchParams.get('tool') === 'download-link';
  let options = optionsFrom(request, filename);
  let directUrl: string | undefined;
  if (isDirect) {
    if (!id || !request.body || request.headers.get('content-type')?.split(';')[0] !== 'application/json') {
      return json({ error: 'Liên kết không hợp lệ.', errorCode: 'INVALID_URL' }, 400);
    }
    const reader = request.body.getReader();
    const timeout = setTimeout(() => { void reader.cancel().catch(() => {}); }, 10_000);
    try {
      const chunks: Uint8Array[] = [];
      let size = 0;
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        size += value.byteLength;
        if (size > 8192) {
          await reader.cancel();
          return json({ error: 'Yêu cầu vượt giới hạn.', errorCode: 'INVALID_URL' }, 413);
        }
        chunks.push(value);
      }
      const body = JSON.parse(Buffer.concat(chunks).toString('utf8'));
      const format = body?.format ?? 'mp4';
      if (format !== 'mp4' && format !== 'mp3') return json({ error: 'Định dạng đầu ra không hợp lệ.' }, 400);
      directUrl = acceptedVideoLink(body?.url).href;
      options = {
        tool: 'download-link',
        format,
        source: registeredVideoProvider(directUrl),
        fingerprint: createHmac('sha256', request.headers.get('x-job-token')!).update(format === 'mp3' ? 'mp3:' + directUrl : directUrl).digest('hex'),
      };
    } catch (error) {
      const blocked = error instanceof VideoLinkError && error.code === 'SOURCE_BLOCKED';
      return json(blocked ? { error: 'Nguồn video chưa được hỗ trợ.', errorCode: 'SOURCE_BLOCKED' }
        : { error: 'Liên kết không hợp lệ.', errorCode: 'INVALID_URL' }, blocked ? 422 : 400);
    } finally {
      clearTimeout(timeout);
      reader.releaseLock();
    }
  }
  if (options?.tool === 'convert-mp4' && !videoConvertEnabled()) {
    return json({ error: 'Chuyển sang MP4 chưa được bật.' }, 404);
  }
  if (options?.tool === 'extract-audio' && !videoAudioExtractEnabled()) {
    return json({ error: 'Trích xuất âm thanh chưa được bật.' }, 404);
  }
  if (options?.tool === 'merge' && !videoMergeEnabled()) return json({ error: 'Ghép Video chưa được bật.' }, 404);
  if ((options?.tool === 'rotate' || options?.tool === 'mute') && !videoEditsEnabled()) {
    return json({ error: 'Xoay và Tắt tiếng Video chưa được bật.' }, 404);
  }
  if (options?.tool === 'reframe' && !videoReframeEnabled()) return json({ error: 'Đổi khung hình chưa được bật.' }, 404);
  const target = options?.tool === 'compress' && options.preset === 'target' ? options : null;
  if (target && !videoTargetCompressionEnabled()) {
    return json({ error: 'Nén theo dung lượng mục tiêu chưa được bật.' }, 404);
  }
  if (!id || !options) return json({ error: 'Phiên xử lý hoặc thông số video không hợp lệ.' }, 400);
  if (options.tool === 'youtube' && Number(request.headers.get('content-length')) > 0) return json({ error: 'Yêu cầu tải từ link chỉ nhận mã video.' }, 400);
  if (!isDirect && options.tool !== 'youtube' && (!request.body || (options.tool !== 'merge' && options.tool !== 'convert-mp4' && !/\.mp4$/i.test(filename)))) return json({ error: 'Hãy chọn một tệp .mp4.' }, 400);
  if (Number(request.headers.get('content-length')) > MAX_VIDEO_BYTES + (options.tool === 'merge' ? 128 * 1024 : 0)) {
    return videoTooLarge();
  }

  let stage: string | undefined;
  let session: string | null = null;
  let release = false;
  const member = `video:${id}`;
  const signal = uploadSignal(request);
  try {
    session = await verifiedSession(request);
    if (!session) return json({ error: 'Phiên đã hết hạn. Hãy gửi lại để mở phiên mới.' }, 401);
    const queue = isDirect ? videoDownloadQueue() : mediaQueue();
    const existing = await findMediaJob(id);
    if (existing) {
      if (!await ownsJob(request, existing)) return json({ error: 'Không tìm thấy phiên xử lý.' }, 404);
      return existingResponse(existing.data, options);
    }
    const quota = await reserveUpload(session, member);
    if (quota !== 0) {
      const duplicate = quota === -1 ? await findMediaJob(id) : null;
      if (duplicate && await ownsJob(request, duplicate)) return existingResponse(duplicate.data, options);
      return quotaResponse(quota);
    }
    release = true;

    const dir = join(MEDIA_DIR, id);
    await mkdir(dir, { recursive: true, mode: 0o700 });
    stage = await mkdtemp(join(dir, 'upload-'));
    if (options.tool === 'merge') {
      const clipCount = await saveMergeClips(request, stage, signal);
      await writeFile(join(stage, 'merge.json'), JSON.stringify({ clipCount }), { mode: 0o600 });
    } else if (directUrl) {
      await writeFile(join(stage, 'link.txt'), directUrl, { mode: 0o600 });
    } else if (options.tool !== 'youtube') {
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
        const format = options.tool === 'convert-mp4' ? options.sourceFormat : 'mp4';
        const valid = format === 'avi'
          ? header.toString('ascii', 0, 4) === 'RIFF' && header.toString('ascii', 8, 12) === 'AVI '
          : format === 'mkv' || format === 'webm'
            ? header.readUInt32BE(0) === 0x1a45dfa3
            : header.toString('ascii', 4, 8) === 'ftyp';
        if (!valid) return json({ error: options.tool === 'convert-mp4' ? mediaErrors.conversionFormat : mediaErrors.format }, 422);
      } finally {
        await handle.close();
      }
      if (target && bytes <= target.targetBytes) {
        return json({ error: 'Video đã vừa dung lượng mục tiêu. Bạn có thể dùng tệp gốc.' }, 422);
      }
    }

    await writeFile(join(stage, 'options.json'), JSON.stringify(isDirect ? { ...options, ownerSession: session } : options), { mode: 0o600 });
    await rename(stage, join(dir, 'input')).catch((error: NodeJS.ErrnoException) => {
      if (error.code !== 'EEXIST' && error.code !== 'ENOTEMPTY') throw error;
    });
    const { ownerSession, ...persisted }: MediaOptions & { ownerSession?: string } = JSON.parse(await readFile(join(dir, 'input', 'options.json'), 'utf8'));
    if ((isDirect || persisted.tool === 'download-link') && ownerSession !== session) {
      return json({ error: 'Không tìm thấy phiên xử lý.' }, 404);
    }
    const inputName = persisted.tool === 'youtube' || persisted.tool === 'download-link' ? 'input/options.json' : persisted.tool === 'merge' ? MERGE_MANIFEST : VIDEO_SOURCE;
    const expiresAt = (await stat(join(dir, inputName))).mtimeMs + JOB_TTL;
    const manifest = persisted.tool === 'merge' ? JSON.parse(await readFile(join(dir, MERGE_MANIFEST), 'utf8')) : null;
    if (!sameConversion(persisted, options)) return json({ error: 'Mã job đã dùng với tùy chọn khác.' }, 409);
    if (expiresAt <= Date.now()) return json({ error: 'Phiên xử lý đã hết hạn.' }, 410);
    release = false;
    await queue.add('convert', { expiresAt, session, options: persisted, ...(manifest ? { clipCount: manifest.clipCount } : {}) }, { jobId: id, ...(target || options.tool === 'youtube' || isDirect ? { attempts: 1 } : {}) });
    return json({ expiresAt }, 202);
  } catch (error) {
    if (error instanceof MergeUploadError) {
      return error.status === 413 ? videoTooLarge(error.message) : json({ error: error.message }, error.status);
    }
    if (error instanceof UploadTooLarge) return videoTooLarge();
    if (signal.reason?.name === 'TimeoutError') return json({ error: 'Upload quá thời gian cho phép.' }, 408);
    return unavailable();
  } finally {
    if (stage) await rm(stage, { recursive: true, force: true }).catch(() => {});
    if (release && session) await releaseUpload(session, member).catch(() => {});
  }
}
