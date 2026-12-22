import { downloadDirectVideo } from './video-link-download';
import { VideoLinkError } from './video-link-url';
import { downloadYoutube } from './youtube';
import { mkdtemp, rm, stat } from 'node:fs/promises';
import { basename, join } from 'node:path';
import { UnrecoverableError, Worker } from 'bullmq';
import Redis from 'ioredis';
import { JOB_SWEEP, REDIS_URL } from '../job-runtime/queue';
import { cleanExpiredJobs } from '../job-runtime/storage';
import type { YoutubeProgressStatus } from './contract';
import { MAX_MERGE_CLIPS, mediaErrors, MIN_TRIM_SECONDS } from './contract';
import { checkOutput, encode, encodeTarget, extractAudio, inspectInput, MediaInputError, mergeVideos, wasCancelled } from './ffmpeg';
import { MEDIA_DIR, SUBTITLE_UPLOAD_MARKER, MEDIA_QUEUE, VIDEO_DOWNLOAD_QUEUE, VIDEO_LINK_INPUT, VIDEO_SOURCE, MERGE_MANIFEST, mergeClipName } from './jobs';
import type { MediaData, MediaResult } from './jobs';

const connection = new Redis(REDIS_URL, { maxRetriesPerRequest: null });
const downloadsOnly = process.env.MEDIA_WORKER_MODE === 'download-link';
const worker = new Worker<MediaData, MediaResult>(downloadsOnly ? VIDEO_DOWNLOAD_QUEUE : MEDIA_QUEUE, async (job) => {
  if (!job.id || !/^[a-f0-9]{64}$/.test(job.id) || Date.now() >= job.data.expiresAt) {
    throw new UnrecoverableError('Job expired or invalid');
  }
  const { options } = job.data;
  if (options.tool === 'subtitles') throw new UnrecoverableError('Unexpected subtitle job');
  if (options.tool === 'compress' && options.preset === 'target' && job.attemptsStarted > 1) {
    throw new UnrecoverableError(mediaErrors.output);
  }
  const deadline = Math.min(Date.now() + 5 * 60_000, job.data.expiresAt);
  const dir = join(MEDIA_DIR, job.id);
  const cancel = join(dir, 'cancelled');
  if (await wasCancelled(cancel)) {
    if (options.tool === 'download-link') await rm(join(dir, VIDEO_LINK_INPUT), { force: true });
    throw new UnrecoverableError('Job cancelled');
  }
  const source = join(dir, VIDEO_SOURCE);
  const attempt = await mkdtemp(join(dir, 'attempt-'));
  try {
    const audioDownload = (options.tool === 'youtube' || options.tool === 'download-link') && options.format === 'mp3';
    const filename = audioDownload ? 'output.mp3' : options.tool === 'extract-audio' ? `output.${options.format}` : 'output.mp4';
    const output = join(attempt, filename);
    await job.updateProgress(0);
    const reportProgress = (value: number) => { void job.updateProgress(value).catch(() => {}); };
    let inputHadAudio: boolean | undefined;
    let sources = [source];
    if (options.tool === 'youtube' || options.tool === 'download-link') {
      let stage: YoutubeProgressStatus['stage'] | undefined;
      let lastUpdate = 0;
      let pending = Promise.resolve();
      let previous: { bytes: number; time: number } | undefined;
      const report = (progress: YoutubeProgressStatus) => {
        const now = Date.now();
        if (stage === progress.stage && now - lastUpdate < 500) return;
        if (progress.stage === 'download' && progress.downloadedBytes !== undefined) {
          const bytes = progress.downloadedBytes;
          if (previous && bytes > previous.bytes && now > previous.time) {
            const speed = (bytes - previous.bytes) * 1000 / (now - previous.time);
            const percent = progress.progress;
            progress = { ...progress, speedBytesPerSecond: speed,
              ...(percent && percent > 0 ? { remainingSeconds: Math.ceil(bytes * (100 / percent - 1) / speed) } : {}) };
          }
          previous = { bytes, time: now };
        }
        stage = progress.stage;
        lastUpdate = now;
        pending = pending.then(() => job.updateProgress(progress)).catch(() => {});
      };
      const downloaded: { bytes: number; inputHadAudio?: boolean } = options.tool === 'download-link'
        ? await downloadDirectVideo(join(dir, VIDEO_LINK_INPUT), attempt, cancel, deadline, report)
        : await downloadYoutube(options.videoId, attempt, cancel, deadline, report);
      if (audioDownload) {
        const mp4 = join(attempt, 'output.mp4');
        const input = await inspectInput(mp4, undefined, true);
        report({ stage: 'encode', progress: 0 });
        await extractAudio(mp4, output, input, 'mp3', cancel, deadline, progress => report({ stage: 'encode', progress }));
        await rm(mp4);
      }
      await pending;
      if (Date.now() >= job.data.expiresAt || await wasCancelled(cancel)) throw new UnrecoverableError('Job ended');
      const bytes = (await stat(output)).size;
      if (!bytes) throw new Error('Empty video result');
      return { file: `${basename(attempt)}/${filename}`, inputBytes: downloaded.bytes, outputBytes: bytes, inputHadAudio: downloaded.inputHadAudio };
    }
    if (options.tool === 'merge') {
      const count = job.data.clipCount ?? 0;
      if (!Number.isInteger(count) || count < 2 || count > MAX_MERGE_CLIPS) throw new UnrecoverableError('Invalid clip count');
      sources = Array.from({ length: count }, (_, index) => join(dir, 'input', mergeClipName(index)));
      await mergeVideos(sources, output, cancel, job.data.expiresAt, reportProgress);
    } else if (options.tool === 'extract-audio') {
      const input = await inspectInput(source, undefined, true);
      await extractAudio(source, output, input, options.format, cancel, deadline, reportProgress);
    } else {
      const input = await inspectInput(source, options.tool === 'convert-mp4' ? options.sourceFormat : undefined);
      const seconds = options.tool === 'trim' ? Math.min(options.end, input.duration) - options.start : input.duration;
      if (options.tool === 'trim' &&
          (options.end > input.duration + 1 / input.fps || seconds < MIN_TRIM_SECONDS - 1e-9)) {
        throw new MediaInputError(mediaErrors.range);
      }
      if (options.tool === 'compress' && options.preset === 'target') {
        await encodeTarget(source, output, input, options, cancel, deadline, reportProgress);
      } else {
        await encode(source, output, input, options, seconds, cancel, job.data.expiresAt, reportProgress);
      }
      if (await wasCancelled(cancel)) throw new UnrecoverableError('Job cancelled');
      await checkOutput(output, seconds, input, options);
      if (options.tool === 'mute') inputHadAudio = !!input.audio;
    }
    if (Date.now() >= job.data.expiresAt || await wasCancelled(cancel)) throw new UnrecoverableError('Job ended');
    const [inputs, after] = await Promise.all([Promise.all(sources.map(path => stat(path))), stat(output)]);
    return { file: `${basename(attempt)}/${filename}`, inputBytes: inputs.reduce((bytes, item) => bytes + item.size, 0), outputBytes: after.size, ...(inputHadAudio === undefined ? {} : { inputHadAudio }) };
  } catch (error) {
    await rm(attempt, { recursive: true, force: true });
    if (await wasCancelled(cancel)) throw new UnrecoverableError('Job cancelled');
    if (error instanceof VideoLinkError) throw new UnrecoverableError(error.code);
    if (error instanceof MediaInputError) throw new UnrecoverableError(error.message);
    throw error;
  }
}, { connection, concurrency: 1 });

worker.on('ready', () => console.info('Media worker ready'));
worker.on('error', () => console.error('Media worker queue error'));

function reap() {
  void cleanExpiredJobs(MEDIA_DIR, [SUBTITLE_UPLOAD_MARKER, MERGE_MANIFEST, VIDEO_SOURCE, 'input/source.mkv', 'input/options.json']).catch(() => console.error('Media cleanup failed'));
}
if (!downloadsOnly) reap();
const timer = downloadsOnly ? undefined : setInterval(reap, JOB_SWEEP);

async function stop() {
  clearInterval(timer);
  await worker.close();
  connection.disconnect();
}
process.once('SIGTERM', () => void stop());
process.once('SIGINT', () => void stop());
