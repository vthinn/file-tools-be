export const MAX_VIDEO_BYTES = 250_000_000;
export const MAX_VIDEO_SECONDS = 600;
export const MIN_TRIM_SECONDS = 0.1;

export type Preset = 'quality' | 'small';
export type VideoOptions =
  | { tool: 'trim'; start: number; end: number }
  | { tool: 'compress'; preset: Preset };

export type VideoStatus = {
  state: 'queued' | 'running' | 'ready' | 'failed' | 'expired' | 'cancelled';
  expiresAt: number;
  progress?: number;
  error?: string;
  result?: { inputBytes: number; outputBytes: number };
};

export function validRange(start: number, end: number) {
  return Number.isFinite(start) && Number.isFinite(end) &&
    start >= 0 && end <= MAX_VIDEO_SECONDS && end - start >= MIN_TRIM_SECONDS - 1e-9;
}

export const videoTools = {
  trim: { title: 'Cắt video MP4', description: 'Chọn mốc đầu và cuối để xuất một đoạn video.' },
  compress: { title: 'Nén video MP4', description: 'Chọn mức nén và so sánh dung lượng trước và sau.' },
} as const;

export const presets = {
  quality: { title: 'Giữ chất lượng', description: 'Giữ độ phân giải gốc, ưu tiên chi tiết.' },
  small: { title: 'Tệp nhỏ hơn', description: 'Nén mạnh hơn, giới hạn ở khung 720p tương ứng với hướng video.' },
} as const;

export const mediaErrors = {
  format: 'Không đọc được MP4. Hãy chọn MP4 với video H.264 và âm thanh AAC nếu có.',
  limits: 'Video cần dài tối đa 10 phút, tối đa 1080p và 60 FPS.',
  range: 'Mốc cắt vượt quá thời lượng video hoặc đoạn cắt quá ngắn.',
  output: 'FFmpeg không xuất được MP4 đầy đủ trong giới hạn xử lý.',
} as const;
