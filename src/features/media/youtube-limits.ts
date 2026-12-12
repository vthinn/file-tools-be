// The combined download and the final MP4 may each be larger than a browser upload.
export const YOUTUBE_MAX_BYTES = 500_000_000;
// The muxer can write its output while the separate input streams are still on disk.
export const YOUTUBE_ATTEMPT_BYTES = 2 * YOUTUBE_MAX_BYTES;
export const YOUTUBE_LIMIT_ERROR = 'Video vượt giới hạn dung lượng hoặc thời gian xử lý.';

export class YoutubeLimitError extends Error {
  constructor() { super(YOUTUBE_LIMIT_ERROR); }
}
