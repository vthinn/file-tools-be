import { dailymotionVideoLink, isDailymotionVideoHost, facebookVideoLink, instagramVideoLink, isFacebookVideoHost, isInstagramVideoHost, isTikTokVideoHost, isTwitterVideoHost, isVimeoVideoHost, tiktokVideoLink, twitterVideoLink, vimeoVideoLink, type SocialVideoProvider } from './contract';
import { facebookLinkEnabled, resolveFacebookAsset } from './facebook-link';
import { resolveTikTokAsset, tiktokDownloadsEnabled } from './tiktok-link';
import { directVideoHosts, directVideoUrl, VideoLinkError } from './video-link-url';

export function instagramDownloadsEnabled() {
  return process.env.VIDEO_LINK_INSTAGRAM === '1' && process.env.VIDEO_LINK_AUTO_EXTRACT === '1';
}

export function twitterDownloadsEnabled() {
  return process.env.VIDEO_LINK_TWITTER === '1' && process.env.VIDEO_LINK_AUTO_EXTRACT === '1';
}

export function vimeoDownloadsEnabled() {
  return process.env.VIDEO_LINK_VIMEO === '1' && process.env.VIDEO_LINK_AUTO_EXTRACT === '1';
}

export function dailymotionDownloadsEnabled() {
  return process.env.VIDEO_LINK_DAILYMOTION === '1' && process.env.VIDEO_LINK_AUTO_EXTRACT === '1';
}

export function registeredVideoProvider(value: string): SocialVideoProvider | undefined {
  if (facebookVideoLink(value)) return 'facebook';
  if (tiktokVideoLink(value)) return 'tiktok';
  if (instagramVideoLink(value)) return 'instagram';
  if (twitterVideoLink(value)) return 'twitter';
  if (vimeoVideoLink(value)) return 'vimeo';
  if (dailymotionVideoLink(value)) return 'dailymotion';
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
  if (hostname && isInstagramVideoHost(hostname)) {
    const url = directVideoUrl(value, new Set([hostname]));
    if (typeof value !== 'string' || !instagramVideoLink(value) || !instagramDownloadsEnabled()) {
      throw new VideoLinkError('SOURCE_BLOCKED');
    }
    // Instagram share parameters are unnecessary for identifying the public post.
    url.search = '';
    return url;
  }
  if (hostname && isTwitterVideoHost(hostname)) {
    const url = directVideoUrl(value, new Set([hostname]));
    if (typeof value !== 'string' || !twitterVideoLink(value) || !twitterDownloadsEnabled()) {
      throw new VideoLinkError('SOURCE_BLOCKED');
    }
    url.hostname = 'x.com';
    url.search = '';
    return url;
  }
  if (hostname && isVimeoVideoHost(hostname)) {
    directVideoUrl(value, new Set([hostname]));
    const link = typeof value === 'string' ? vimeoVideoLink(value) : null;
    if (!link || !vimeoDownloadsEnabled()) throw new VideoLinkError('SOURCE_BLOCKED');
    return new URL('https://player.vimeo.com/video/' + link.key.split(':')[1]);
  }
  if (hostname && isDailymotionVideoHost(hostname)) {
    directVideoUrl(value, new Set([hostname]));
    const link = typeof value === 'string' ? dailymotionVideoLink(value) : null;
    if (!link || !dailymotionDownloadsEnabled()) throw new VideoLinkError('SOURCE_BLOCKED');
    return new URL('https://www.dailymotion.com/video/' + link.key.split(':')[1]);
  }
  return directVideoUrl(value, directVideoHosts());
}

export async function resolveVideoSource(value: string, hosts: Set<string>): Promise<URL | { url: URL; provider: SocialVideoProvider }> {
  const url = acceptedVideoLink(value);
  const provider = registeredVideoProvider(url.href);
  if (!provider) return directVideoUrl(url.href, hosts);
  if (provider === 'instagram' || provider === 'twitter' || provider === 'vimeo' || provider === 'dailymotion') return { url, provider };
  try {
    return provider === 'facebook' ? resolveFacebookAsset(url.href, hosts) : resolveTikTokAsset(url.href, hosts);
  } catch (error) {
    if (!(error instanceof VideoLinkError) || error.code !== 'ACCESS_REQUIRED' ||
        process.env.VIDEO_LINK_AUTO_EXTRACT !== '1') throw error;
    // Only the registered alias identifies the canonical type of a Facebook share.
    if (provider === 'facebook' && facebookVideoLink(url.href)?.kind === 'share') throw error;
  }
  return { url, provider };
}
