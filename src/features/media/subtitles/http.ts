import type { Job } from 'bullmq';
import { json, unavailable } from '../../job-runtime/http';
import { jobId } from '../../job-runtime/queue';
import { ownsJob } from '../../job-runtime/session';
import { subtitleQueue, type MediaData, type MediaResult } from '../jobs';
import { parseChoice, saveSubtitleState, subtitleState } from './state';

type MediaJob = Job<MediaData, MediaResult>;
const missing = () => json({ error: 'Không tìm thấy job.' }, 404);
const ended = () => json({ error: 'Job đã kết thúc.', errorCode: 'JOB_FINISHED' }, 409);
const expired = () => json({ error: 'Job đã hết hạn.' }, 410);
const errorCodes = new Set(['UNSUPPORTED_CODEC', 'VIDEO_LIMIT', 'INVALID_TIMELINE', 'LAYOUT_UNREADABLE', 'STT_FAILED',
  'TRANSLATION_UNAVAILABLE', 'TRANSLATION_INVALID', 'RENDER_FAILED', 'OUTPUT_INVALID', 'INVALID_FILE', 'LANGUAGE_DETECTION_FAILED']);

export async function getSubtitleStatus(id: string, job: MediaJob) {
  const { expiresAt, options } = job.data;
  if (options.tool !== 'subtitles') throw new Error('Expected subtitle job');
  const base = { tool: 'subtitles', expiresAt, revision: 0, targetLanguage: options.targetLanguage };
  if (Date.now() >= expiresAt) return { ...base, state: 'expired' };
  const [{ value }, rawState] = await Promise.all([subtitleState(id), job.getState()]);
  base.revision = value.revision;
  if (value.cancelled) return { ...base, state: 'cancelled' };
  const result = job.returnvalue;
  if (rawState === 'completed' && result) {
    const source = { sourceLanguage: result.sourceLanguage, sourceKind: result.sourceKind, noticeCode: result.noticeCode, translationWarnings: result.translationWarnings, translationQuality: result.translationQuality };
    return result.reasonCode
      ? { ...base, ...source, state: 'stopped', reasonCode: result.reasonCode }
      : { ...base, ...source, state: 'ready', result: { inputBytes: result.inputBytes, outputBytes: result.outputBytes } };
  }
  if (rawState === 'failed') return { ...base, state: 'failed', errorCode: errorCodes.has(job.failedReason) ? job.failedReason : 'VIDEO_PROCESSING_FAILED' };
  const progress = typeof job.progress === 'object' && job.progress ? job.progress as Record<string, unknown> : {};
  const phase = Object.fromEntries(['stage', 'progress', 'sourceKind', 'sourceLanguage', 'noticeCode'].filter(key => key in progress).map(key => [key, progress[key]]));
  if (rawState === 'delayed' && value.input && !value.answer) {
    const input = value.input.kind === 'quality_mode'
      ? { kind: value.input.kind, reason: value.input.reason, options: value.input.options } : value.input;
    return { ...base, ...phase, state: 'needs_input', input };
  }
  if (rawState === 'delayed' && progress.stage === 'translate') return { ...base, ...phase, state: 'running' };
  if (rawState === 'active') return { ...base, ...phase, state: 'running' };
  return { ...base, state: 'queued' };
}

export async function wakeSubtitle(job: MediaJob) {
  if (await job.isDelayed()) await job.promote().catch(async error => {
    if (await job.isDelayed()) throw error;
  });
}

export async function cancelSubtitle(id: string, job: MediaJob) {
  const { expiresAt } = job.data;
  for (let attempt = 0; attempt < 4; attempt++) {
    if (Date.now() >= expiresAt) return expired();
    const { raw, value } = await subtitleState(id);
    if (value.cancelled) return json({ state: 'cancelled', expiresAt }, 202);
    if (value.outcome || await job.isCompleted() || await job.isFailed()) return ended();
    if (await saveSubtitleState(id, expiresAt, raw, { ...value, cancelled: true }, true)) {
      await wakeSubtitle(job).catch(() => {}); // Worker reconciles durable wakeups.
      return json({ state: 'cancelled', expiresAt }, 202);
    }
  }
  return unavailable();
}

async function readChoice(request: Request): Promise<Record<string, unknown> | null> {
  if (request.headers.get('content-type')?.split(';')[0] !== 'application/json' || !request.body) return null;
  const reader = request.body.getReader();
  const chunks: Uint8Array[] = [];
  let size = 0;
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > 2048) { await reader.cancel(); return null; }
      chunks.push(value);
    }
    const parsed = JSON.parse(Buffer.concat(chunks).toString('utf8'));
    return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : null;
  } catch {
    return null;
  } finally {
    reader.releaseLock();
  }
}

export async function continueSubtitle(request: Request) {
  const id = jobId(request);
  if (!id) return missing();
  try {
    const job = await subtitleQueue().getJob(id);
    if (!job || !await ownsJob(request, job)) return missing();
    const body = await readChoice(request);
    if (!body || !Number.isSafeInteger(body.revision)) return json({ error: 'Lựa chọn không hợp lệ.' }, 400);
    const { expiresAt } = job.data;
    for (let attempt = 0; attempt < 4; attempt++) {
      if (Date.now() >= expiresAt) return expired();
      const { raw, value } = await subtitleState(id);
      if (value.cancelled || value.outcome || await job.isFailed()) return ended();
      if (!value.input || value.revision !== body.revision) return json({ error: 'Lựa chọn đã thay đổi.' }, 409);
      const answer = parseChoice(value.input, body);
      if (!answer) return json({ error: 'Lựa chọn không hợp lệ.' }, 422);
      if (value.answer) {
        if (JSON.stringify(answer) !== JSON.stringify(value.answer)) return json({ error: 'Lựa chọn đã được gửi.' }, 409);
      } else {
        if (!await job.isDelayed()) return json({ error: 'Job chưa sẵn sàng nhận lựa chọn.' }, 409);
        const saved = await saveSubtitleState(id, expiresAt, raw, { ...value, answer, choices: { ...value.choices, ...answer } }, true);
        if (!saved) continue;
      }
      await wakeSubtitle(job).catch(() => {}); // Worker reconciles durable wakeups.
      return json({ state: 'queued', revision: value.revision, expiresAt }, 202);
    }
    return unavailable();
  } catch {
    return unavailable();
  }
}
