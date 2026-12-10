export const MAX_MERGE_CLIPS = 5;
export const MAX_VIDEO_BYTES = 250_000_000;
export const MAX_VIDEO_SECONDS = 600;
export const MIN_TRIM_SECONDS = 0.1;

export type Preset = 'quality' | 'small';
export const MP4_SOURCE_FORMATS = ['mp4', 'mov', 'avi', 'mkv', 'webm'] as const;
export type Mp4SourceFormat = typeof MP4_SOURCE_FORMATS[number];

export function mp4SourceFormat(name: string) {
  const extension = name.toLowerCase().split('.').at(-1);
  return name.includes('.') ? MP4_SOURCE_FORMATS.find(format => format === extension) : undefined;
}

export const ROTATION_ANGLES = [90, 180, 270] as const;
export type RotationAngle = typeof ROTATION_ANGLES[number];

export type VideoOptions =
  | { tool: 'trim'; start: number; end: number }
  | { tool: 'compress'; preset: Preset }
  | { tool: 'merge' }
  | { tool: 'rotate'; degrees: RotationAngle }
  | { tool: 'mute' }
  | { tool: 'convert-mp4'; sourceFormat: Mp4SourceFormat };

export type VideoStatus = {
  state: 'queued' | 'running' | 'ready' | 'failed' | 'expired' | 'cancelled';
  expiresAt: number;
  progress?: number;
  error?: string;
  result?: { inputBytes: number; outputBytes: number; inputHadAudio?: boolean };
};

export function validRange(start: number, end: number) {
  return Number.isFinite(start) && Number.isFinite(end) &&
    start >= 0 && end <= MAX_VIDEO_SECONDS && end - start >= MIN_TRIM_SECONDS - 1e-9;
}

export const videoTools = {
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
  limits: 'Video cần dài tối đa 10 phút, tối đa 1080p và 60 FPS.',
  range: 'Mốc cắt vượt quá thời lượng video hoặc đoạn cắt quá ngắn.',
  output: 'FFmpeg không xuất được MP4 đầy đủ trong giới hạn xử lý.',
} as const;
