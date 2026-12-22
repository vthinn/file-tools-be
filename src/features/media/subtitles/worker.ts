import { DelayedError, UnrecoverableError, Worker } from 'bullmq';
import Redis from 'ioredis';
import { mkdtemp, rm } from 'node:fs/promises';
import { basename, join } from 'node:path';
import { JOB_SWEEP, REDIS_URL, jobRedis } from '../../job-runtime/queue';
import { releaseUpload } from '../../job-runtime/quota';
import { cleanExpiredJobs } from '../../job-runtime/storage';
import { MEDIA_DIR, SUBTITLE_UPLOAD_MARKER, SUBTITLE_QUEUE, subtitleQueue, subtitleSource, type MediaData, type MediaResult } from '../jobs';
import { wakeSubtitle } from './http';
import { processSubtitles, SubtitleProcessingError } from './processing';
import { cancelSubtitleTranslation, SubtitleTranslationPending } from './translate';
import { saveSubtitleState, subtitleState, subtitleWakeups } from './state';

const connection = new Redis(REDIS_URL, { maxRetriesPerRequest: null });
const worker = new Worker<MediaData, MediaResult>(SUBTITLE_QUEUE, async (job, lockToken, workerSignal) => {
  const { id } = job;
  const { options, expiresAt, session } = job.data;
  if (!lockToken || !id || !/^[a-f0-9]{64}$/.test(id) || options.tool !== 'subtitles' || Date.now() >= expiresAt) {
    throw new UnrecoverableError('Job expired or invalid');
  }
  const lease = { key: subtitleQueue().toKey(id + ':lock'), token: lockToken };
  const dir = join(MEDIA_DIR, id);
  async function cancelRemote() {
    try {
      await cancelSubtitleTranslation(join(dir, 'checkpoints'));
    } catch {
      const { raw, value } = await subtitleState(id!);
      if (!await saveSubtitleState(id!, expiresAt, raw, value, false, lease)) throw new UnrecoverableError('Job ended');
      await job.moveToDelayed(Math.min(expiresAt, Date.now() + 10000), lockToken);
      throw new DelayedError();
    }
  }
  let snapshot = await subtitleState(id);
  if (snapshot.value.cancelled) {
    if (session) await releaseUpload(session, `video:${id}`).catch(() => {});
    await cancelRemote();
    throw new UnrecoverableError('Job cancelled');
  }
  if (snapshot.value.outcome) return snapshot.value.outcome;
  if (snapshot.value.input && !snapshot.value.answer) {
    await job.moveToDelayed(expiresAt, lockToken);
    if ((await subtitleState(id)).value.cancelled) await wakeSubtitle(job);
    throw new DelayedError();
  }
  if (snapshot.value.answer) {
    const admitted = await saveSubtitleState(id, expiresAt, snapshot.raw, snapshot.value, false, lease);
    if (!admitted) throw new Error('Subtitle state changed');
    snapshot = { ...snapshot, raw: JSON.stringify(snapshot.value) };
  }
  const attempt = await mkdtemp(join(dir, 'attempt-'));
  const controller = new AbortController();
  const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(Math.max(1, expiresAt - Date.now())),
    ...(workerSignal ? [workerSignal] : [])]);
  let checking = false;
  const monitor = setInterval(() => {
    if (checking) return;
    checking = true;
    void Promise.all([subtitleState(id), jobRedis().get(lease.key)]).then(([{ value }, owner]) => {
      if (value.cancelled || owner !== lease.token) controller.abort();
    }).catch(() => {}).finally(() => { checking = false; });
  }, 500);
  let published = false;
  try {
    const previous = typeof job.progress === 'object' && job.progress ? job.progress as { progress?: number } : {};
    let percent = previous.progress ?? 0;
    const result = await processSubtitles({
      source: join(dir, subtitleSource(options.format)), format: options.format, targetLanguage: options.targetLanguage, musicVideo: options.musicVideo,
      translationMode: options.translationMode, dir, attempt, expiresAt, signal, choices: { sourceLanguage: options.sourceLanguage, ...snapshot.value.choices },
      progress: async (value: { progress?: number }) => {
        signal.throwIfAborted();
        if (typeof value.progress === 'number') percent = Math.max(percent, value.progress);
        await job.updateProgress({ ...value, ...(typeof value.progress === 'number' ? { progress: percent } : {}) });
      },
    });
    signal.throwIfAborted();
    if ('input' in result) {
      const value = { ...snapshot.value, revision: snapshot.value.revision + 1, input: result.input, answer: undefined };
      if (!await saveSubtitleState(id, expiresAt, snapshot.raw, value, false, lease)) throw new UnrecoverableError('Job ended');
      await job.moveToDelayed(expiresAt, lockToken);
      // A cancellation can race with the transition into delayed.
      if ((await subtitleState(id)).value.cancelled) await wakeSubtitle(job);
      throw new DelayedError();
    }
    let outcome: MediaResult;
    if ('reasonCode' in result) {
      outcome = { ...result, file: '', inputBytes: 0, outputBytes: 0 };
    } else {
      if (result.file !== join(attempt, 'output.mp4')) throw new UnrecoverableError('OUTPUT_INVALID');
      outcome = { ...result, file: basename(attempt) + '/output.mp4' };
    }
    if (!await saveSubtitleState(id, expiresAt, snapshot.raw, { revision: snapshot.value.revision, choices: {}, outcome }, false, lease)) {
      throw new UnrecoverableError('Job ended');
    }
    published = !!outcome.file;
    return outcome;
  } catch (error) {
    if (error instanceof DelayedError || error instanceof UnrecoverableError) throw error;
    if (error instanceof SubtitleTranslationPending && !signal.aborted) {
      await job.moveToDelayed(Math.min(expiresAt, Date.now() + error.delayMs), lockToken);
      if ((await subtitleState(id)).value.cancelled) await wakeSubtitle(job);
      throw new DelayedError();
    }
    if (signal.aborted) {
      if (workerSignal?.aborted && !controller.signal.aborted && Date.now() < expiresAt) throw new Error('Worker interrupted');
      if ((await subtitleState(id)).value.cancelled) {
        if (session) await releaseUpload(session, `video:${id}`).catch(() => {});
        await cancelRemote();
      }
      throw new UnrecoverableError('Job ended');
    }
    if (error instanceof SubtitleProcessingError) {
      if (!error.retryable) throw new UnrecoverableError(error.code);
      throw new Error(error.code);
    }
    throw new Error('VIDEO_PROCESSING_FAILED');
  } finally {
    clearInterval(monitor);
    if (!published) await rm(attempt, { recursive: true, force: true }).catch(() => {});
    if (session && (published)) await releaseUpload(session, `video:${id}`).catch(() => {});
  }
}, { connection, concurrency: 1 });

worker.on('error', () => console.error('Subtitle queue unavailable'));

let sweeping = false;
async function sweep() {
  if (sweeping) return;
  sweeping = true;
  try {
    const redis = jobRedis();
    await redis.zremrangebyscore(subtitleWakeups, '-inf', Date.now());
    const ids = await redis.zrange(subtitleWakeups, 0, 99);
    for (const id of ids) {
      const job = await subtitleQueue().getJob(id);
      if (job) await wakeSubtitle(job);
      if (!job || await job.isCompleted() || await job.isFailed()) await redis.zrem(subtitleWakeups, id);
    }
  } catch {
    console.error('Subtitle queue reconciliation failed');
  } finally {
    sweeping = false;
  }
}

function reap() {
  void cleanExpiredJobs(MEDIA_DIR, [SUBTITLE_UPLOAD_MARKER, 'input/merge.json', 'input/source.mp4', 'input/source.mkv', 'input/options.json'])
    .catch(() => console.error('Subtitle cleanup failed'));
}

const wakeTimer = setInterval(() => void sweep(), 1000);
const cleanupTimer = setInterval(reap, JOB_SWEEP);
reap();
async function stop() {
  clearInterval(wakeTimer);
  clearInterval(cleanupTimer);
  await worker.close();
  connection.disconnect();
  await subtitleQueue().close();
  jobRedis().disconnect();
}
process.once('SIGTERM', () => { void stop(); });
process.once('SIGINT', () => { void stop(); });
