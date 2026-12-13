import { facebookVideoLink, isFacebookVideoHost, type FacebookLinkKind } from './contract';
import { directVideoHosts, directVideoUrl, VideoLinkError } from './video-link-url';

export function facebookLinkEnabled(kind: FacebookLinkKind) {
  const video = process.env.VIDEO_LINK_FACEBOOK_VIDEO === '1';
  const reel = process.env.VIDEO_LINK_FACEBOOK_REELS === '1';
  if (kind === 'share') return process.env.VIDEO_LINK_FACEBOOK_SHARE === '1' && (video || reel);
  return kind === 'video' ? video : reel;
}

export function acceptedVideoLink(value: unknown): URL {
  const hosts = directVideoHosts();
  if (typeof value === 'string') {
    let hostname: string | undefined;
    try { hostname = new URL(value).hostname; } catch { /* Common validator reports malformed URLs. */ }
    if (hostname && isFacebookVideoHost(hostname)) {
      const url = directVideoUrl(value, new Set([hostname]));
      const source = facebookVideoLink(url.href);
      if (!source || !facebookLinkEnabled(source.kind)) throw new VideoLinkError('SOURCE_BLOCKED');
      return url;
    }
  }
  return directVideoUrl(value, hosts);
}

export function findFacebookAsset(url: string, entries: unknown, hosts: ReadonlySet<string>,
  enabled = facebookLinkEnabled): URL {
  const link = facebookVideoLink(url);
  if (!link || !enabled(link.kind)) throw new VideoLinkError('SOURCE_BLOCKED');
  if (!Array.isArray(entries) || entries.length > 1000) throw new VideoLinkError('SOURCE_UNAVAILABLE');
  const matches = entries.filter(entry => {
    if (!entry || typeof entry.url !== 'string') return false;
    const canonical = facebookVideoLink(entry.url);
    if (!canonical || canonical.kind === 'share') return false;
    if (link.kind !== 'share') return canonical.key === link.key;
    return Array.isArray(entry.aliases) && entry.aliases.some((alias: unknown) =>
      typeof alias === 'string' && facebookVideoLink(alias)?.key === link.key);
  });
  if (matches.length === 0) throw new VideoLinkError('ACCESS_REQUIRED');
  if (matches.length > 1) throw new VideoLinkError('MULTIPLE_VIDEOS');
  const found = matches[0];
  const canonical = facebookVideoLink(found.url)!;
  if (!enabled(canonical.kind)) throw new VideoLinkError('SOURCE_BLOCKED');
  if (link.kind === 'share' && ((link.key.startsWith('/share/r/') && canonical.kind !== 'reel') ||
    (link.key.startsWith('/share/v/') && canonical.kind !== 'video'))) {
    throw new VideoLinkError('SOURCE_BLOCKED');
  }
  return directVideoUrl(found.source, hosts);
}

export function resolveFacebookAsset(url: string, hosts: ReadonlySet<string>): URL {
  const raw = process.env.VIDEO_LINK_FACEBOOK_SOURCES ?? '[]';
  if (raw.length > 128 * 1024) throw new VideoLinkError('SOURCE_UNAVAILABLE');
  let entries: unknown;
  try { entries = JSON.parse(raw); } catch { throw new VideoLinkError('SOURCE_UNAVAILABLE'); }
  return findFacebookAsset(url, entries, hosts);
}
