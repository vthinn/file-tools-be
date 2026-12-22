import { createHash } from 'node:crypto';
import { createWriteStream } from 'node:fs';
import { mkdir, mkdtemp, readFile, rename, rm, stat, writeFile } from 'node:fs/promises';
import { basename, join } from 'node:path';
import { Readable, Transform, Writable } from 'node:stream';
import { pipeline } from 'node:stream/promises';
import { json, unavailable } from '../../job-runtime/http';
import { quotaResponse, releaseUpload, reserveUpload, uploadSignal } from '../../job-runtime/quota';
import { ownsJob, verifiedSession } from '../../job-runtime/session';
import { jobId, JOB_TTL } from '../../job-runtime/queue';
import { MAX_VIDEO_BYTES } from '../contract';
import { MEDIA_DIR, SUBTITLE_UPLOAD_MARKER, findMediaJob, subtitleQueue, subtitlesEnabled, type SubtitleOptions } from '../jobs';

type Manifest = SubtitleOptions & { ownerSession: string; expiresAt: number };
class TooLarge extends Error {}
const conflict = () => json({ error: 'Mã job đã dùng với dữ liệu khác.' }, 409);

export async function createSubtitleJob(request: Request) {
  const id = jobId(request);
  const params = new URL(request.url).searchParams;
  const languages = params.getAll('target_language');
  const [targetLanguage] = languages;
  const sources = params.getAll('source_language');
  const [sourceLanguage] = sources;
  const modes = params.getAll('music_video');
  const musicVideo = modes[0] === '1';
  const format = request.headers.get('x-file-name')?.split('.').at(-1)?.toLowerCase();
  if (!subtitlesEnabled()) return json({ error: 'Tạo phụ đề chưa được bật.' }, 404);
  if (!id || sources.length > 1 || (sourceLanguage !== undefined && sourceLanguage !== 'vi' && sourceLanguage !== 'en' && sourceLanguage !== 'ja') ||
      modes.length > 1 || (modes.length === 1 && !musicVideo) || languages.length !== 1 || (targetLanguage !== 'vi' && targetLanguage !== 'en') ||
      (format !== 'mp4' && format !== 'mkv') || !request.body ||
      request.headers.get('content-type')?.split(';')[0] !== 'application/octet-stream') {
    return json({ error: 'Hãy chọn một video MP4 hoặc MKV và ngôn ngữ đích hợp lệ.' }, 400);
  }
  if (Number(request.headers.get('content-length')) > MAX_VIDEO_BYTES) return json({ error: 'Video vượt 250 MB.' }, 413);
  let stage: string | undefined;
  let session: string | null = null;
  let release = false;
  const member = `video:${id}`;
  const signal = uploadSignal(request);
  try {
    session = await verifiedSession(request);
    if (!session) return json({ error: 'Phiên đã hết hạn.' }, 401);
    const existing = await findMediaJob(id);
    if (existing && !await ownsJob(request, existing)) return json({ error: 'Không tìm thấy job.' }, 404);
    if (existing && (existing.data.options.tool !== 'subtitles' || existing.data.options.format !== format ||
        existing.data.options.targetLanguage !== targetLanguage || existing.data.options.sourceLanguage !== sourceLanguage || !!existing.data.options.musicVideo !== musicVideo)) return conflict();
    const dir = join(MEDIA_DIR, id);
    const input = join(dir, 'input');
    const manifestPath = join(input, 'options.json');
    const loadManifest = async () => {
      const contents = await readFile(manifestPath, 'utf8').catch((error: NodeJS.ErrnoException) => {
        if (error.code !== 'ENOENT') throw error;
      });
      return contents ? JSON.parse(contents) as Partial<Manifest> : null;
    };
    let prior = await loadManifest();
    const recovering = !!prior;
    if (prior && (prior.tool !== 'subtitles' || prior.ownerSession !== session)) return conflict();
    if (!existing && !prior) {
      const quota = await reserveUpload(session, member, 'retry');
      if (quota !== 0) return quotaResponse(quota);
      release = true;
    }
    const expiry = existing?.data.expiresAt ?? prior?.expiresAt;
    if (expiry !== undefined && expiry <= Date.now()) return json({ error: 'Job đã hết hạn.' }, 410);
    if (!existing && !prior) {
      await mkdir(dir, { recursive: true, mode: 0o700 });
      stage = await mkdtemp(join(dir, 'upload-'));
    }
    // Retries still verify the streamed body, but the published input already exists.
    const destination = stage
      ? createWriteStream(join(stage, 'source.' + format), { flags: 'wx', mode: 0o600 })
      : new Writable({ write(_chunk, _encoding, callback) { callback(); } });
    const hash = createHash('sha256');
    const header = Buffer.alloc(12);
    let bytes = 0;
    const limiter = new Transform({ transform(chunk: Buffer, _encoding, callback) {
      if (bytes + chunk.length > MAX_VIDEO_BYTES) return callback(new TooLarge());
      if (bytes < header.length) chunk.copy(header, bytes, 0, header.length - bytes);
      bytes += chunk.length;
      hash.update(chunk);
      callback(null, chunk);
    } });
    await pipeline(Readable.fromWeb(request.body as unknown as import('node:stream/web').ReadableStream<Uint8Array>),
      limiter, destination, { signal });
    if (bytes < 12 || (format === 'mp4' ? header.toString('ascii', 4, 8) !== 'ftyp' : header.readUInt32BE(0) !== 0x1a45dfa3)) {
      return json({ error: 'Tệp video không hợp lệ.' }, 422);
    }
    const translationMode = prior
      ? prior.translationMode ?? 'legacy'
      : process.env.SUBTITLE_TRANSLATION_MODE === 'async' ? 'async' : 'legacy';
    const options: SubtitleOptions = { tool: 'subtitles', format, targetLanguage, musicVideo, sourceLanguage, translationMode, fingerprint: hash.digest('hex') };
    if (existing) return existing.data.options.tool === 'subtitles' && existing.data.options.fingerprint === options.fingerprint
      ? json({ expiresAt: existing.data.expiresAt }, 202) : conflict();
    if (stage) {
      const marker = join(stage, basename(SUBTITLE_UPLOAD_MARKER));
      await writeFile(marker, '', { mode: 0o600 });
      const manifest = { ...options, ownerSession: session, expiresAt: Math.floor((await stat(marker)).mtimeMs) + JOB_TTL };
      await writeFile(join(stage, 'options.json'), JSON.stringify(manifest), { mode: 0o600 });
      await rename(stage, input).catch((error: NodeJS.ErrnoException) => {
        if (error.code !== 'EEXIST' && error.code !== 'ENOTEMPTY') throw error;
      });
      prior = await loadManifest();
    }
    if (prior?.tool !== 'subtitles' || prior.ownerSession !== session || prior.format !== format ||
        prior.targetLanguage !== targetLanguage || prior.sourceLanguage !== sourceLanguage || !!prior.musicVideo !== musicVideo || prior.fingerprint !== options.fingerprint || !prior.expiresAt) return conflict();
    if (prior.expiresAt <= Date.now()) return json({ error: 'Job đã hết hạn.' }, 410);
    if (recovering) {
      const quota = await reserveUpload(session, member, 'published');
      if (quota !== 0) return quotaResponse(quota);
    }
    release = false; // The published manifest can recover an interrupted enqueue.
    await subtitleQueue().add('subtitles', { session, expiresAt: prior.expiresAt, options: { ...options, translationMode: prior.translationMode ?? 'legacy' } }, { jobId: id });
    return json({ state: 'queued', expiresAt: prior.expiresAt }, 202);
  } catch (error) {
    if (error instanceof TooLarge) return json({ error: 'Video vượt 250 MB.' }, 413);
    if (signal.reason?.name === 'TimeoutError') return json({ error: 'Upload quá thời gian cho phép.' }, 408);
    return unavailable();
  } finally {
    if (stage) await rm(stage, { recursive: true, force: true }).catch(() => {});
    if (release && session) await releaseUpload(session, member).catch(() => {});
  }
}
