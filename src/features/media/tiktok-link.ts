import { tiktokVideoLink } from './contract';
import { directVideoUrl, VideoLinkError } from './video-link-url';

export function tiktokDownloadsEnabled() {
  return process.env.VIDEO_LINK_TIKTOK === '1';
}

export function findTikTokAsset(url: string, entries: unknown, hosts: ReadonlySet<string>): URL {
  const link = tiktokVideoLink(url);
  if (!link) throw new VideoLinkError('SOURCE_BLOCKED');
  if (!Array.isArray(entries) || entries.length > 1000) throw new VideoLinkError('SOURCE_UNAVAILABLE');
  const matches = entries.filter(entry => {
    if (!entry || typeof entry.url !== 'string') return false;
    const canonical = tiktokVideoLink(entry.url);
    if (canonical?.kind !== 'video') return false;
    if (link.kind === 'video') return canonical.key === link.key;
    return Array.isArray(entry.aliases) && entry.aliases.some((alias: unknown) =>
      typeof alias === 'string' && tiktokVideoLink(alias)?.key === link.key);
  });
  if (!matches.length) throw new VideoLinkError('ACCESS_REQUIRED');
  if (matches.length > 1) throw new VideoLinkError('MULTIPLE_VIDEOS');
  return directVideoUrl(matches[0].source, hosts);
}

export function resolveTikTokAsset(url: string, hosts: ReadonlySet<string>): URL {
  if (!tiktokDownloadsEnabled()) throw new VideoLinkError('SOURCE_BLOCKED');
  const raw = process.env.VIDEO_LINK_TIKTOK_SOURCES ?? '[]';
  if (raw.length > 128 * 1024) throw new VideoLinkError('SOURCE_UNAVAILABLE');
  let entries: unknown;
  try { entries = JSON.parse(raw); } catch { throw new VideoLinkError('SOURCE_UNAVAILABLE'); }
  return findTikTokAsset(url, entries, hosts);
}
