import { BlockList, isIP } from 'node:net';

export class VideoLinkError extends Error {
  constructor(readonly code: 'INVALID_URL' | 'SOURCE_BLOCKED' | 'SOURCE_EXPIRED' |
    'SOURCE_UNAVAILABLE' | 'ACCESS_REQUIRED' | 'MULTIPLE_VIDEOS' | 'DOWNLOAD_LIMIT' | 'OUTPUT_INVALID') {
    super(code);
  }
}

export function directVideoHosts() {
  return new Set((process.env.VIDEO_LINK_DIRECT_HOSTS ?? '').split(',')
    .map(host => host.trim().toLowerCase()).filter(Boolean));
}

export function directVideoUrl(value: unknown, hosts: ReadonlySet<string>): URL {
  if (typeof value !== 'string' || value.length > 4096 || /[\s\\\x00-\x1f\x7f]/u.test(value) || !/^https:\/\//i.test(value)) {
    throw new VideoLinkError('INVALID_URL');
  }
  let url: URL;
  try { url = new URL(value); } catch { throw new VideoLinkError('INVALID_URL'); }
  if (url.port || url.username || url.password || url.hash) throw new VideoLinkError('INVALID_URL');
  if (!hosts.has(url.hostname) || url.hostname.endsWith('.') || isIP(url.hostname.replace(/^\[|\]$/g, ''))) {
    throw new VideoLinkError('SOURCE_BLOCKED');
  }
  return url;
}

export function directVideoRedirect(from: URL, location: string | undefined, followed: number,
  hosts: ReadonlySet<string>) {
  if (!location || followed >= 3 || /[\x00-\x1f\x7f\\]/u.test(location)) {
    throw new VideoLinkError('SOURCE_BLOCKED');
  }
  try {
    return directVideoUrl(new URL(location, from).href, hosts);
  } catch {
    throw new VideoLinkError('SOURCE_BLOCKED');
  }
}

const privateV4 = new BlockList();
for (const [network, prefix] of [
  ['0.0.0.0', 8], ['10.0.0.0', 8], ['100.64.0.0', 10], ['127.0.0.0', 8],
  ['169.254.0.0', 16], ['172.16.0.0', 12], ['192.0.0.0', 24], ['192.0.2.0', 24],
  ['192.88.99.0', 24], ['192.168.0.0', 16], ['198.18.0.0', 15], ['198.51.100.0', 24],
  ['203.0.113.0', 24], ['224.0.0.0', 3],
] as const) privateV4.addSubnet(network, prefix);

const globalV6 = new BlockList();
globalV6.addSubnet('2000::', 3, 'ipv6');
const specialV6 = new BlockList();
for (const [network, prefix] of [['2001::', 23], ['2001:db8::', 32], ['2002::', 16], ['3fff::', 20]] as const) {
  specialV6.addSubnet(network, prefix, 'ipv6');
}

export function selectPublicAddress(records: { address: string; family: number }[]) {
  if (!records.length || records.some(({ address, family }) =>
    isIP(address) !== family || (family === 4 ? privateV4.check(address) :
      !globalV6.check(address, 'ipv6') || specialV6.check(address, 'ipv6')))) {
    throw new VideoLinkError('SOURCE_BLOCKED');
  }
  return records.find(record => record.family === 4) ?? records[0];
}
