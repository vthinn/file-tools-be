export const MAX_DOCX_SOURCE_BYTES = 30_000_000;
export type DocxStatus = {
  state: 'queued' | 'running' | 'ready' | 'failed' | 'expired';
  expiresAt: number;
  pages?: number;
  scanPages?: number[];
  emptyPages?: number[];
  error?: string;
};
