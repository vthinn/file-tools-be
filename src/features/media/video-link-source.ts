import { facebookVideoLink, isFacebookVideoHost, isTikTokVideoHost, tiktokVideoLink } from './contract';
import { facebookLinkEnabled, resolveFacebookAsset } from './facebook-link';
import { resolveTikTokAsset, tiktokDownloadsEnabled } from './tiktok-link';
import { directVideoHosts, directVideoUrl, VideoLinkError } from './video-link-url';

export function registeredVideoProvider(value: string) {
  if (facebookVideoLink(value)) return 'facebook';
  if (tiktokVideoLink(value)) return 'tiktok';
  return undefined;
}

export function acceptedVideoLink(value: unknown): URL {
  let hostname: string | undefined;
  if (typeof value === 'string') {
    try { hostname = new URL(value).hostname; } catch { /* The URL validator reports malformed input. */ }
  }
  if (hostname && isFacebookVideoHost(hostname)) {
    const url = directVideoUrl(value, new Set([hostname]));
    const link = facebookVideoLink(url.href);
    if (!link || !facebookLinkEnabled(link.kind)) throw new VideoLinkError('SOURCE_BLOCKED');
    return url;
  }
  if (hostname && isTikTokVideoHost(hostname)) {
    const url = directVideoUrl(value, new Set([hostname]));
    if (!tiktokVideoLink(url.href) || !tiktokDownloadsEnabled()) throw new VideoLinkError('SOURCE_BLOCKED');
    return url;
  }
  return directVideoUrl(value, directVideoHosts());
}

export function resolveVideoSource(value: string, hosts: ReadonlySet<string>): URL {
  const url = acceptedVideoLink(value);
  switch (registeredVideoProvider(url.href)) {
    case 'facebook': return resolveFacebookAsset(url.href, hosts);
    case 'tiktok': return resolveTikTokAsset(url.href, hosts);
    default: return directVideoUrl(url.href, hosts);
  }
}
