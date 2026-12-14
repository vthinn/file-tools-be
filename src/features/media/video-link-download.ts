import { lookup } from 'node:dns/promises';
import { createWriteStream } from 'node:fs';
import { open, readFile, rm } from 'node:fs/promises';
import type { IncomingMessage } from 'node:http';
import { get } from 'node:https';
import { join } from 'node:path';
import { Transform } from 'node:stream';
import { pipeline } from 'node:stream/promises';
import { downloadSocialVideo } from './social-extractor';
import { registeredVideoProvider, resolveVideoSource } from './video-link-source';
import type { YoutubeProgressStatus } from './contract';
import { prepareYoutubeMp4, wasCancelled } from './ffmpeg';
import { directVideoHosts, directVideoRedirect, selectPublicAddress, VideoLinkError } from './video-link-url';
import { YOUTUBE_MAX_BYTES, YoutubeLimitError } from './youtube-limits';

async function fetchDirectVideo(url: URL, hosts: ReadonlySet<string>, signal: AbortSignal) {
  for (let redirects = 0; ; redirects++) {
    signal.throwIfAborted();
    const response = await new Promise<IncomingMessage>((resolve, reject) => {
      const request = get(url, {
        agent: false,
        signal,
        headers: { Accept: 'video/mp4, application/octet-stream', 'Accept-Encoding': 'identity' },
        lookup(hostname, options, callback) {
          // Supply the already-validated IP to the connector. TLS still verifies the URL hostname.
          void lookup(hostname, { all: true }).then(records => {
            const selected = selectPublicAddress(records);
            if (options.all) callback(null, [selected]);
            else callback(null, selected.address, selected.family);
          }).catch(error => callback(error, '', 0));
        },
      }, resolve);
      request.on('error', reject);
      request.setTimeout(15_000, () => request.destroy(new VideoLinkError('SOURCE_UNAVAILABLE')));
    });
    const status = response.statusCode ?? 0;
    if (status === 200) return response;
    response.destroy();
    if ([301, 302, 303, 307, 308].includes(status)) {
      url = directVideoRedirect(url, response.headers.location, redirects, hosts);
      continue;
    }
    throw new VideoLinkError(status === 410 ? 'SOURCE_EXPIRED' : 'SOURCE_UNAVAILABLE');
  }
}

export async function downloadDirectVideo(input: string, directory: string, cancel: string,
  deadline: number, report: (progress: YoutubeProgressStatus) => void) {
  const abort = new AbortController();
  const signal = AbortSignal.any([abort.signal, AbortSignal.timeout(Math.max(1, Math.ceil(deadline - Date.now())))]);
  const timer = setInterval(() => {
    void wasCancelled(cancel).then(cancelled => { if (cancelled) abort.abort(); });
  }, 200);
  let source = join(directory, 'source.mp4');
  const output = join(directory, 'output.mp4');
  let bytes = 0;
  let verifyDecode = false;
  let requireAudio = false;
  let inputFormat: 'mov' | 'mpegts' = 'mov';
  try {
    const hosts = directVideoHosts();
    const supplied = await readFile(input, 'utf8');
    verifyDecode = Boolean(registeredVideoProvider(supplied));
    if (verifyDecode) report({ stage: 'resolve' });
    const target = await resolveVideoSource(supplied, hosts);
    if (target instanceof URL) {
      bytes = await saveDirectVideo(target, source, hosts, signal, report);
    } else {
      const downloaded = await downloadSocialVideo(target.url, target.provider, directory, signal, report);
      source = downloaded.path;
      bytes = downloaded.bytes;
      requireAudio = true;
      if (target.provider === 'dailymotion') {
        const file = await open(source);
        try {
          const header = Buffer.alloc(377);
          await file.read(header);
          if (header[0] === 0x47 && header[188] === 0x47 && header[376] === 0x47) inputFormat = 'mpegts';
        } finally { await file.close(); }
      }
    }
  } catch (error) {
    if (error instanceof VideoLinkError) throw error;
    throw new VideoLinkError(Date.now() >= deadline ? 'DOWNLOAD_LIMIT' : 'SOURCE_UNAVAILABLE');
  } finally {
    clearInterval(timer);
    await rm(input, { force: true }).catch(() => {});
  }

  report({ stage: 'mux' });
  try {
    const inputHadAudio = await prepareYoutubeMp4(source, output, cancel, deadline,
      progress => report({ stage: 'encode', progress }), { allowSilent: !requireAudio, verifyDecode, inputFormat });
    return { bytes, inputHadAudio };
  } catch (error) {
    throw new VideoLinkError(error instanceof YoutubeLimitError ? 'DOWNLOAD_LIMIT' : 'OUTPUT_INVALID');
  }
}

async function saveDirectVideo(url: URL, source: string, hosts: ReadonlySet<string>, signal: AbortSignal,
  report: (progress: YoutubeProgressStatus) => void) {
  let bytes = 0;
  const response = await fetchDirectVideo(url, hosts, signal);
  const length = response.headers['content-length'];
  const total = length === undefined ? undefined : Number(length);
  const type = response.headers['content-type']?.split(';')[0].trim().toLowerCase();
  if ((type && type !== 'video/mp4' && type !== 'application/octet-stream') ||
    (response.headers['content-encoding'] && response.headers['content-encoding'] !== 'identity')) {
    response.destroy();
    throw new VideoLinkError('OUTPUT_INVALID');
  }
  if (total !== undefined && (!Number.isSafeInteger(total) || total > YOUTUBE_MAX_BYTES)) {
    response.destroy();
    throw new VideoLinkError('DOWNLOAD_LIMIT');
  }
  const meter = new Transform({
    transform(chunk: Buffer, _encoding, callback) {
      bytes += chunk.length;
      if (bytes > YOUTUBE_MAX_BYTES) return callback(new VideoLinkError('DOWNLOAD_LIMIT'));
      report({ stage: 'download', downloadedBytes: bytes,
        ...(total ? { progress: Math.min(99, Math.floor(bytes * 100 / total)) } : {}) });
      callback(null, chunk);
    },
  });
  await pipeline(response, meter, createWriteStream(source, { flags: 'wx', mode: 0o600 }), { signal });
  if (total !== undefined && bytes !== total) throw new VideoLinkError('OUTPUT_INVALID');
  const file = await open(source);
  try {
    const header = Buffer.alloc(12);
    if ((await file.read(header)).bytesRead !== 12 || header.toString('ascii', 4, 8) !== 'ftyp') {
      throw new VideoLinkError('OUTPUT_INVALID');
    }
  } finally { await file.close(); }
  return bytes;
}
