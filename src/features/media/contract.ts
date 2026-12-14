export const MAX_MERGE_CLIPS = 5;
export const MAX_VIDEO_BYTES = 250_000_000;
export const MAX_VIDEO_SECONDS = 600;
export const MIN_TRIM_SECONDS = 0.1;

export const BYTES_PER_MB = 1_000_000;

export function validTargetBytes(bytes: number) {
  return Number.isSafeInteger(bytes) && bytes >= BYTES_PER_MB && bytes <= MAX_VIDEO_BYTES;
}

export type TargetCompression = { tool: 'compress'; preset: 'target'; targetBytes: number };

export type Preset = 'quality' | 'small';
export const MP4_SOURCE_FORMATS = ['mp4', 'mov', 'avi', 'mkv', 'webm'] as const;
export type Mp4SourceFormat = typeof MP4_SOURCE_FORMATS[number];

export function mp4SourceFormat(name: string) {
  const extension = name.toLowerCase().split('.').at(-1);
  return name.includes('.') ? MP4_SOURCE_FORMATS.find(format => format === extension) : undefined;
}

export const ROTATION_ANGLES = [90, 180, 270] as const;
export type RotationAngle = typeof ROTATION_ANGLES[number];

export const VIDEO_FRAMES = {
  '16:9': { width: 1280, height: 720 },
  '9:16': { width: 720, height: 1280 },
  '1:1': { width: 720, height: 720 },
} as const;

export type VideoAspect = keyof typeof VIDEO_FRAMES;
export type ReframeOptions = {
  tool: 'reframe'; aspect: VideoAspect; mode: 'fit' | 'fill'; anchorX: number; anchorY: number;
};

export function reframeGeometry(sourceAspect: number, options: ReframeOptions) {
  if (!Number.isFinite(sourceAspect) || sourceAspect <= 0) return null;
  const { width, height } = VIDEO_FRAMES[options.aspect];
  const fill = options.mode === 'fill';
  const useWidth = fill ? sourceAspect <= width / height : sourceAspect >= width / height;
  const even = (value: number) => Math.max(2, Math.round(value / 2) * 2);
  const scaledWidth = useWidth ? width : even(height * sourceAspect);
  const scaledHeight = useWidth ? even(width / sourceAspect) : height;
  if (Math.max(scaledWidth, scaledHeight) > 4096) return null;
  const left = evenOffset((scaledWidth - width) * (fill ? options.anchorX : 0.5));
  const top = evenOffset((scaledHeight - height) * (fill ? options.anchorY : 0.5));
  return { width, height, scaledWidth, scaledHeight, left, top };
}

function evenOffset(value: number) {
  return Math.round(value / 2) * 2;
}

export const audioOutputs = {
  mp3: { filename: 'am-thanh-trich-xuat.mp3', mime: 'audio/mpeg' },
  wav: { filename: 'am-thanh-trich-xuat.wav', mime: 'audio/wav' },
} as const;

export type AudioFormat = keyof typeof audioOutputs;

export type VideoOptions =
  | { tool: 'trim'; start: number; end: number }
  | { tool: 'compress'; preset: Preset }
  | TargetCompression
  | { tool: 'extract-audio'; format: AudioFormat }
  | ReframeOptions
  | { tool: 'merge' }
  | { tool: 'rotate'; degrees: RotationAngle }
  | { tool: 'mute' }
  | { tool: 'convert-mp4'; sourceFormat: Mp4SourceFormat };

export type YoutubeProgressStatus = {
  stage: 'resolve' | 'download' | 'mux' | 'encode';
  progress?: number;
  estimated?: boolean;
  downloadedBytes?: number;
  speedBytesPerSecond?: number;
  remainingSeconds?: number;
};

export type VideoStatus = Partial<YoutubeProgressStatus> & {
  state: 'queued' | 'running' | 'ready' | 'failed' | 'expired' | 'cancelled';
  expiresAt: number;
  error?: string;
  errorCode?: string;
  errorParams?: { clipIndex?: number; limitMinutes?: number };
  result?: { inputBytes: number; outputBytes: number; inputHadAudio?: boolean };
};

export function validRange(start: number, end: number) {
  return Number.isFinite(start) && Number.isFinite(end) &&
    start >= 0 && end <= MAX_VIDEO_SECONDS && end - start >= MIN_TRIM_SECONDS - 1e-9;
}

export const videoTools = {
  'extract-audio': { title: 'Trích xuất âm thanh', description: 'Tách track âm thanh từ video MP4 và tải dưới dạng MP3 hoặc WAV.' },
  reframe: { title: 'Đổi khung hình', description: 'Chọn khung 16:9, 9:16 hoặc 1:1 cho video MP4.' },
  rotate: { title: 'Xoay Video', description: 'Xoay khung hình MP4 và giữ âm thanh.' },
  mute: { title: 'Tắt tiếng Video', description: 'Xóa các track âm thanh khỏi video MP4.' },
  merge: { title: 'Ghép Video', description: 'Ghép từ 2 đến 5 clip MP4 theo thứ tự bạn chọn.' },
  trim: { title: 'Cắt video MP4', description: 'Chọn mốc đầu và cuối để xuất một đoạn video.' },
  'convert-mp4': { title: 'Chuyển sang MP4', description: 'Đổi MOV, AVI, MKV hoặc WebM sang MP4 H.264/AAC.' },
  compress: { title: 'Nén video MP4', description: 'Chọn mức nén và so sánh dung lượng trước và sau.' },
} as const;

export const presets = {
  quality: { title: 'Giữ chất lượng', description: 'Giữ độ phân giải gốc, ưu tiên chi tiết.' },
  small: { title: 'Tệp nhỏ hơn', description: 'Nén mạnh hơn, giới hạn ở khung 720p tương ứng với hướng video.' },
} as const;

export const mediaErrors = {
  format: 'Không đọc được MP4. Hãy chọn MP4 với video H.264 và âm thanh AAC nếu có.',
  conversionFormat: 'Video hỏng hoặc có định dạng, codec hoặc HDR chưa được hỗ trợ khi chuyển sang MP4.',
  audioOutput: 'Không thể xuất tệp âm thanh đầy đủ trong giới hạn xử lý.',
  audioMissing: 'Video này không có track âm thanh.',
  audioUnsupported: 'Hãy chọn video MP4 có track AAC mono hoặc stereo.',
  target: 'Không thể nén đủ thời lượng trong mức đã chọn. Hãy tăng dung lượng mục tiêu hoặc cắt ngắn video.',
  reframe: 'Tỷ lệ nguồn quá lớn để đổi khung hình an toàn.',
  limits: 'Video cần dài tối đa 10 phút, tối đa 1080p và 60 FPS.',
  mergeDuration: 'Tổng thời lượng ghép vượt quá 10 phút.',
  range: 'Mốc cắt vượt quá thời lượng video hoặc đoạn cắt quá ngắn.',
  output: 'FFmpeg không xuất được MP4 đầy đủ trong giới hạn xử lý.',
} as const;

export type FacebookLinkKind = 'video' | 'reel' | 'share';

export function isFacebookVideoHost(host: string) {
  return ['facebook.com', 'www.facebook.com', 'm.facebook.com', 'fb.watch'].includes(host);
}

export function facebookVideoLink(value: string): { kind: FacebookLinkKind; key: string } | null {
  if (value.length > 4096 || /[\s\\\x00-\x1f\x7f]/u.test(value) || !/^https:\/\//i.test(value)) return null;
  let url: URL;
  try { url = new URL(value); } catch { return null; }
  if (!isFacebookVideoHost(url.hostname) || url.port || url.username || url.password || url.hash) return null;
  const path = url.pathname.replace(/\/$/, '');
  if (url.hostname === 'fb.watch') {
    return /^\/[A-Za-z0-9_-]{1,128}$/.test(path) ? { kind: 'share', key: 'fb.watch' + path } : null;
  }

  if (/^\/share\/(?:v|r)\/[A-Za-z0-9_-]{1,128}$/.test(path)) return { kind: 'share', key: path };
  const reel = /^\/reel\/([0-9]{1,24})$/.exec(path);
  if (reel) return { kind: 'reel', key: 'reel:' + reel[1] };
  const video = /^\/(?:[A-Za-z0-9._-]+\/)?videos\/([0-9]{1,24})$/.exec(path);
  if (video) return { kind: 'video', key: 'video:' + video[1] };
  if (path === '/watch' || path === '/video.php') {
    const ids = url.searchParams.getAll('v');
    if (ids.length === 1 && /^[0-9]{1,24}$/.test(ids[0])) return { kind: 'video', key: 'video:' + ids[0] };
  }
  return null;
}

export function isTikTokVideoHost(host: string) {
  return ['tiktok.com', 'www.tiktok.com', 'm.tiktok.com', 'vm.tiktok.com', 'vt.tiktok.com'].includes(host);
}

export function tiktokVideoLink(value: string): { kind: 'video' | 'short'; key: string } | null {
  if (value.length > 4096 || /[\s\\\x00-\x1f\x7f]/u.test(value) || !/^https:\/\//i.test(value)) return null;
  let url: URL;
  try { url = new URL(value); } catch { return null; }
  if (!isTikTokVideoHost(url.hostname) || url.port || url.username || url.password || url.hash) return null;
  const path = url.pathname.replace(/\/$/, '');
  const shortHost = url.hostname === 'vm.tiktok.com' || url.hostname === 'vt.tiktok.com';
  if (shortHost ? /^\/[A-Za-z0-9_-]{1,128}$/.test(path) : /^\/t\/[A-Za-z0-9_-]{1,128}$/.test(path)) {
    return { kind: 'short', key: url.hostname + path };
  }
  const video = !shortHost && /^\/@[A-Za-z0-9._]{1,128}\/video\/([0-9]{1,24})$/.exec(path);
  return video ? { kind: 'video', key: 'video:' + video[1] } : null;
}


export function isInstagramVideoHost(hostname: string) {
  return hostname === 'instagram.com' || hostname === 'www.instagram.com';
}

export function instagramVideoLink(value: string): { kind: 'reel' | 'video'; key: string } | null {
  if (value.length > 4096 || /[\s\\\x00-\x1f\x7f]/u.test(value) || !/^https:\/\//i.test(value)) return null;
  let url: URL;
  try { url = new URL(value); } catch { return null; }
  if (!isInstagramVideoHost(url.hostname) || url.port || url.username || url.password || url.hash) return null;
  const match = /^\/(?:[A-Za-z0-9._]+\/)?(reels?|p|tv)\/([A-Za-z0-9_-]{1,32})\/?$/.exec(url.pathname);
  if (!match || url.pathname.startsWith('/share/') || url.pathname.startsWith('/stories/')) return null;
  const kind = match[1].startsWith('reel') ? 'reel' : 'video';
  return { kind, key: kind + ':' + match[2] };
}

export function isTwitterVideoHost(hostname: string) {
  return /^(?:(?:www|mobile)\.)?(?:x|twitter)\.com$/.test(hostname);
}

export function twitterVideoLink(value: string): { kind: 'video'; key: string } | null {
  if (value.length > 4096 || /[\s\\\x00-\x1f\x7f]/u.test(value) || !/^https:\/\//i.test(value)) return null;
  let url: URL;
  try { url = new URL(value); } catch { return null; }
  if (!isTwitterVideoHost(url.hostname) || url.port || url.username || url.password || url.hash) return null;
  const post = /^\/(?:[A-Za-z0-9_]{1,15}|i\/web)\/status\/([0-9]{1,20})\/?$/.exec(url.pathname);
  return post ? { kind: 'video', key: 'video:' + post[1] } : null;
}

export function isVimeoVideoHost(hostname: string) {
  return hostname === 'vimeo.com' || hostname === 'www.vimeo.com' || hostname === 'player.vimeo.com';
}

export function vimeoVideoLink(value: string): { kind: 'video'; key: string } | null {
  if (value.length > 4096 || /[\s\\\x00-\x1f\x7f]/u.test(value) || !/^https:\/\//i.test(value)) return null;
  let url: URL;
  try { url = new URL(value); } catch { return null; }
  if (!isVimeoVideoHost(url.hostname) || url.port || url.username || url.password || url.hash) return null;
  if ([...url.searchParams.keys()].some(key => /^(?:h|password|token|hash|unlisted_hash)$/i.test(key))) return null;
  const pattern = url.hostname === 'player.vimeo.com' ? /^\/video\/([0-9]{1,20})\/?$/ : /^\/([0-9]{1,20})\/?$/;
  const video = pattern.exec(url.pathname);
  return video ? { kind: 'video', key: 'video:' + video[1] } : null;
}

export function isDailymotionVideoHost(hostname: string) {
  return ['dailymotion.com', 'www.dailymotion.com', 'dai.ly'].includes(hostname);
}

export function dailymotionVideoLink(value: string): { kind: 'video'; key: string } | null {
  if (value.length > 4096 || /[\s\\\x00-\x1f\x7f]/u.test(value) || !/^https:\/\//i.test(value)) return null;
  let url: URL;
  try { url = new URL(value); } catch { return null; }
  if (!isDailymotionVideoHost(url.hostname) || url.port || url.username || url.password || url.hash) return null;
  if (url.searchParams.has('playlist') || url.searchParams.has('password')) return null;
  const pattern = url.hostname === 'dai.ly' ? /^\/([a-z0-9]{1,24})\/?$/i : /^\/(?:embed\/)?video\/([a-z0-9]{1,24})\/?$/i;
  const video = pattern.exec(url.pathname);
  return video ? { kind: 'video', key: 'video:' + video[1] } : null;
}

export type SocialVideoProvider = 'facebook' | 'tiktok' | 'instagram' | 'twitter' | 'vimeo' | 'dailymotion';
