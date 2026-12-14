import { randomBytes } from 'node:crypto';
import { lookup } from 'node:dns/promises';
import { createWriteStream } from 'node:fs';
import { createServer, request, type IncomingMessage } from 'node:http';
import { connect, type Socket } from 'node:net';
import { rm, stat } from 'node:fs/promises';
import { join } from 'node:path';
import { createInterface } from 'node:readline';
import { pipeline } from 'node:stream/promises';
import { setTimeout as wait } from 'node:timers/promises';
import { dailymotionVideoLink, isDailymotionVideoHost, facebookVideoLink, instagramVideoLink, isFacebookVideoHost, isInstagramVideoHost, isTikTokVideoHost, isTwitterVideoHost, isVimeoVideoHost, tiktokVideoLink, twitterVideoLink, vimeoVideoLink, type SocialVideoProvider } from './contract';
import { selectPublicAddress, VideoLinkError } from './video-link-url';
import type { YoutubeProgressStatus } from './contract';
import { YoutubeProgress } from './youtube-progress';
import { YOUTUBE_ATTEMPT_BYTES, YOUTUBE_MAX_BYTES } from './youtube-limits';
import { VIDEO_EGRESS_SOCKET, VIDEO_PROXY_PORT, VIDEO_RUNNER_SOCKET } from './video-download-ipc';

const httpsMp4 = 'b[ext=mp4][protocol=https]';
const httpsSplit = 'bv[ext=mp4][protocol=https]+ba[ext=m4a][protocol=https]';
const hlsSplit = 'bv[ext=mp4][protocol^=m3u8]+ba[ext=mp4][protocol^=m3u8]';
const sources = {
  facebook: { parse: facebookVideoLink, formats: httpsMp4 + '/' + httpsSplit },
  tiktok: { parse: tiktokVideoLink, formats: httpsMp4 },
  instagram: { parse: instagramVideoLink, formats: httpsSplit + '/' + httpsMp4 },
  twitter: { parse: twitterVideoLink, formats: httpsMp4 },
  dailymotion: { parse: dailymotionVideoLink, formats: httpsMp4 + '/b[ext=mp4][protocol^=m3u8]' },
  vimeo: { parse: vimeoVideoLink, formats: httpsMp4 + '/' + httpsSplit + '/' + hlsSplit },
} satisfies Record<SocialVideoProvider, { parse: typeof facebookVideoLink | typeof tiktokVideoLink; formats: string }>;

function mediaHost(host: string, provider: SocialVideoProvider) {
  if (provider === 'twitter') return host === 'video.twimg.com';
  if (provider === 'dailymotion') return host.endsWith('.dmcdn.net') || host.endsWith('.dmxleo.com');
  if (provider === 'vimeo') return host.endsWith('.vimeocdn.com') || host === 'vod-progressive.akamaized.net';
  if (provider === 'instagram') {
    return host === 'cdninstagram.com' || host.endsWith('.cdninstagram.com') ||
      /^instagram\.[a-z0-9.-]+\.fbcdn\.net$/.test(host);
  }
  if (provider === 'tiktok' && /^v[0-9]+(?:-[a-z0-9]+)*\.tiktok\.com$/.test(host)) return true;
  return (provider === 'facebook' ? ['fbcdn.net'] : ['tiktokcdn.com', 'tiktokcdn-us.com', 'tiktokv.com'])
    .some(domain => host === domain || host.endsWith('.' + domain));
}

function extractionHost(host: string, provider: SocialVideoProvider) {
  if (mediaHost(host, provider)) return true;
  if (provider === 'vimeo') return isVimeoVideoHost(host);
  if (provider === 'dailymotion') return isDailymotionVideoHost(host) || host === 'graphql.api.dailymotion.com' || host === 'cdndirector.dailymotion.com';
  if (provider === 'twitter') return isTwitterVideoHost(host) || host === 'api.x.com' || host === 'cdn.syndication.twimg.com';
  if (provider === 'instagram') return isInstagramVideoHost(host) || host === 'i.instagram.com';
  if (provider === 'facebook') return isFacebookVideoHost(host);
  return isTikTokVideoHost(host) || host === 'api.tiktokv.com';
}

export async function downloadSocialVideo(url: URL, provider: SocialVideoProvider, directory: string, signal: AbortSignal,
  report: (progress: YoutubeProgressStatus) => void) {
  signal.throwIfAborted();
  const source = sources[provider];
  const requested = source.parse(url.href);
  if (!requested) throw new VideoLinkError('SOURCE_BLOCKED');
  const filter = ['!is_live', '!was_live', '!has_drm'];
  if (provider === 'twitter') {
    // Twitter's media ID differs from the ID of the submitted post.
    filter.push('display_id = ' + requested.key.split(':')[1], '!playlist_id');
  } else if (requested.kind === 'video' || requested.kind === 'reel') {
    filter.push('id = ' + requested.key.split(':')[1]);
  }
  let received = 0;
  const limit = new AbortController();
  signal = AbortSignal.any([signal, limit.signal]);
  const sockets = new Set<Socket>();
  const proxy = createServer((_request, response) => response.writeHead(403).end());
  proxy.on('connection', socket => {
    sockets.add(socket);
    socket.once('close', () => sockets.delete(socket));
    socket.on('error', () => socket.destroy());
  });
  proxy.on('connect', (request, client, head) => {
    const authority = /^([a-z0-9.-]+):443$/i.exec(request.url ?? '');
    const hostname = authority?.[1].toLowerCase();
    if (!hostname || !extractionHost(hostname, provider)) return void client.end('HTTP/1.1 403 Forbidden\r\n\r\n');
    void lookup(hostname, { all: true }).then(records => {
      if (client.destroyed || signal.aborted) return;
      const selected = selectPublicAddress(records);
      const upstream = connect({ host: selected.address, port: 443, family: selected.family });
      upstream.on('data', chunk => {
        received += chunk.length;
        if (received > YOUTUBE_ATTEMPT_BYTES) limit.abort(new VideoLinkError('DOWNLOAD_LIMIT'));
      });
      client.once('close', () => upstream.destroy());
      upstream.once('close', () => client.destroy());
      upstream.on('error', () => client.destroy());
      upstream.setTimeout(12_000, () => upstream.destroy());
      upstream.once('connect', () => {
        client.write('HTTP/1.1 200 Connection Established\r\n\r\n');
        if (head.length) upstream.write(head);
        upstream.pipe(client);
        client.pipe(upstream);
      });
    }).catch(() => client.destroy());
  });
  try {
    await rm(VIDEO_EGRESS_SOCKET, { force: true });
    await new Promise<void>((resolve, reject) => {
      proxy.once('error', reject);
      proxy.listen(VIDEO_EGRESS_SOCKET, resolve);
    });
    let rejectedFormat: string | undefined;
    for (let attempt = 0; attempt < 2; attempt++) {
      const excluded = rejectedFormat ? '[format_id!=' + rejectedFormat + ']' : '';
      const selector = provider === 'instagram' && attempt === 1 ? httpsMp4 + '/' + httpsSplit : source.formats;
      const formats = selector.replaceAll('[protocol=https]', '[protocol=https]' + excluded);
      const result = await runDownload(url, provider, directory, signal, filter.join(' & '), formats, report);
      if (result.ok) {
        const path = join(directory, 'social.mp4');
        const file = await stat(path).catch(() => undefined);
        if (!file?.isFile() || !file.size) throw new VideoLinkError('OUTPUT_INVALID');
        if (file.size > YOUTUBE_MAX_BYTES) throw new VideoLinkError('DOWNLOAD_LIMIT');
        return { path, bytes: file.size };
      }
      if (attempt === 1) break;
      // Retry failures during the media download, after yt-dlp has selected a format.
      if (provider === 'tiktok' && result.forbidden && result.formatId) {
        rejectedFormat = result.formatId;
      } else if (provider !== 'instagram' || !result.transientDownloadFailure || !result.startedDownload) {
        break;
      }
    }
    throw new VideoLinkError('SOURCE_UNAVAILABLE');
  } finally {
    for (const socket of sockets) socket.destroy();
    proxy.close();
  }
}

async function runnerRequest(path: string, signal: AbortSignal, args?: string[]) {
  for (;;) {
    const response = await new Promise<IncomingMessage>((resolve, reject) => {
      const outgoing = request({
        socketPath: VIDEO_RUNNER_SOCKET, path, method: args ? 'POST' : 'GET', signal,
      }, resolve);
      outgoing.once('error', reject);
      outgoing.end(args ? JSON.stringify(args) : undefined);
    });
    if (response.statusCode === 200) return response;
    response.resume();
    if (response.statusCode !== 409 || !args) {
      throw new VideoLinkError(response.statusCode === 404 ? 'OUTPUT_INVALID' : 'SOURCE_UNAVAILABLE');
    }
    // The previous request may have been cancelled while the runner was still cleaning up.
    await wait(100, undefined, { signal });
  }
}

async function runDownload(url: URL, provider: SocialVideoProvider, directory: string, signal: AbortSignal,
  filter: string, formats: string, report: (progress: YoutubeProgressStatus) => void) {
  signal.throwIfAborted();
  const extractor = /^(instagram|twitter|vimeo|dailymotion)$/.test(provider) ? provider + '$' : provider + '.*';
  const id = randomBytes(16).toString('hex');
  const limit = new AbortController();
  const transferSignal = AbortSignal.any([signal, limit.signal]);
  const response = await runnerRequest('/run/' + id, transferSignal, [
    '--ignore-config', '--no-plugin-dirs', '--no-cache-dir', '--no-js-runtimes',
    '--no-playlist', '--no-flat-playlist', '--abort-on-error', '--fixup', 'never',
    '--socket-timeout', provider === 'instagram' ? '6' : '12', '--retries', '0',
    ...(provider === 'instagram' || provider === 'vimeo' ? ['--check-formats'] : []),
    // Keep HLS requests in yt-dlp's proxy. Block an FFmpeg network fallback.
    ...(provider === 'vimeo' || provider === 'dailymotion' ? ['--downloader', 'm3u8:native',
      '--downloader-args', 'ffmpeg_i:-protocol_whitelist file', '--abort-on-unavailable-fragments'] : []),
    '--proxy', 'http://127.0.0.1:' + VIDEO_PROXY_PORT,
    '--use-extractors', extractor, '--match-filter', filter,
    ...(provider === 'twitter' ? ['--playlist-items', '1'] : []),
    '--downloader', 'native', '--max-filesize', String(YOUTUBE_MAX_BYTES),
    '--newline', '--progress', '--no-simulate', '--restrict-filenames',
    '--print', 'before_dl:streams:{"requested_formats":%(requested_formats.:.{format_id,filesize,filesize_approx})j,"format_id":%(format_id)j,"filesize":%(filesize|null)s,"filesize_approx":%(filesize_approx|null)s}',
    '--progress-template', 'download:bytes:%(info.format_id)s|%(progress.downloaded_bytes)s|%(progress.total_bytes)s|%(progress.total_bytes_estimate)s|%(progress.status)s',
    '--progress-template', 'postprocess:stage:%(progress.postprocessor)s|%(progress.status)s',
    '--merge-output-format', 'mp4', '--postprocessor-args', 'Merger+ffmpeg_i:-protocol_whitelist file -f mov',
    '-f', formats, '-o', 'social.%(ext)s', '--', url.href,
  ]);
  const progress = new YoutubeProgress();
  let formatId: string | undefined;
  let forbidden = false;
  let startedDownload = false;
  let transientDownloadFailure = false;
  function readProgress(line: string) {
    if (line.startsWith('streams:')) {
      startedDownload = true;
      try {
        const id = JSON.parse(line.slice(8)).format_id;
        if (typeof id === 'string' && /^[a-zA-Z0-9_-]+$/.test(id)) formatId = id;
      } catch { /* Ignore malformed progress output. */ }
    }
    const value = progress.read(line);
    if (progress.knownBytes > YOUTUBE_MAX_BYTES || (value?.downloadedBytes ?? 0) > YOUTUBE_MAX_BYTES) {
      limit.abort(new VideoLinkError('DOWNLOAD_LIMIT'));
    } else if (value) report(value);
  }
  function readDiagnostic(line: string) {
    if (/HTTP Error 403\b/.test(line)) forbidden = true;
    if (startedDownload && /HTTP Error 5[0-9]{2}\b|timed? out|\bETIMEDOUT\b/i.test(line)) {
      transientDownloadFailure = true;
    }
  }
  const lines = createInterface({ input: response });
  let ok: boolean | undefined;
  try {
    for await (const value of lines) {
      const event = JSON.parse(value);
      if (event.stream === 'stdout') readProgress(event.line);
      else if (event.stream === 'stderr') readDiagnostic(event.line);
      else if (event.limited) throw new VideoLinkError('DOWNLOAD_LIMIT');
      else ok = event.ok;
    }
    signal.throwIfAborted();
    limit.signal.throwIfAborted();
    if (ok === undefined) throw new VideoLinkError('SOURCE_UNAVAILABLE');
    if (ok) {
      const file = await runnerRequest('/result/' + id, signal);
      const length = Number(file.headers['content-length']);
      if (!Number.isSafeInteger(length) || length <= 0 || length > YOUTUBE_MAX_BYTES) {
        file.destroy();
        throw new VideoLinkError('OUTPUT_INVALID');
      }
      await pipeline(file, createWriteStream(join(directory, 'social.mp4'), { flags: 'wx', mode: 0o600 }), { signal });
    }
    return { ok, formatId, forbidden, startedDownload, transientDownloadFailure };
  } catch (error) {
    signal.throwIfAborted();
    limit.signal.throwIfAborted();
    throw error;
  } finally {
    lines.close();
    response.destroy();
  }
}
