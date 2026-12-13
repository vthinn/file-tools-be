import type { YoutubeProgressStatus } from './contract';

type Stream = { bytes: number; total?: number; estimated?: boolean };

function byteCount(value: unknown) {
  const number = Number(value);
  return Number.isSafeInteger(number) && number > 0 ? number : undefined;
}

export class YoutubeProgress {
  private streams = new Map<string, Stream>();
  private percent = 0;

  get knownBytes() {
    let bytes = 0;
    for (const stream of this.streams.values()) {
      if (!stream.estimated) bytes += stream.total ?? 0;
    }
    return bytes;
  }

  read(line: string): YoutubeProgressStatus | undefined {
    if (line.startsWith('streams:')) {
      try {
        const info = JSON.parse(line.slice(8));
        const formats = Array.isArray(info.requested_formats) && info.requested_formats.length ? info.requested_formats : [info];
        const streams = new Map<string, Stream>();
        for (const format of formats) {
          if (typeof format?.format_id !== 'string') return;
          const exact = byteCount(format.filesize);
          streams.set(format.format_id, { bytes: 0, total: exact ?? byteCount(format.filesize_approx), estimated: !exact });
        }
        this.streams = streams;
        this.percent = 0;
      } catch { return; }
      return;
    }
    if (line === 'stage:Merger|started') return { stage: 'mux' };
    if (!line.startsWith('bytes:')) return;
    const [id, received, total, estimate, state] = line.slice(6).split('|');
    const stream = this.streams.get(id);
    const bytes = byteCount(received);
    if (!stream || !bytes || (state !== 'downloading' && state !== 'finished')) return;

    stream.bytes = Math.max(stream.bytes, bytes);
    const exact = state === 'finished' ? stream.bytes : byteCount(total);
    if (exact) {
      stream.total = exact;
      stream.estimated = false;
    } else if (!stream.total || stream.estimated) {
      stream.total = byteCount(estimate) ?? stream.total;
      stream.estimated = true;
    }

    let downloadedBytes = 0;
    let totalBytes = 0;
    let known = true;
    let estimated = false;
    for (const part of this.streams.values()) {
      downloadedBytes += part.bytes;
      totalBytes += Math.max(part.total ?? 0, part.bytes);
      known &&= part.total !== undefined;
      estimated ||= Boolean(part.estimated);
    }

    if (!known) return { stage: 'download', downloadedBytes };
    this.percent = Math.max(this.percent, Math.min(99, Math.floor(downloadedBytes / totalBytes * 100)));
    return { stage: 'download', downloadedBytes, progress: this.percent, ...(estimated ? { estimated } : {}) };
  }
}
