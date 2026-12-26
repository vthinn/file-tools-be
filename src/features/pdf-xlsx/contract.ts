export const MAX_XLSX_SOURCE_BYTES = 30_000_000;
export type XlsxProcessingVersion = 'smart-v1';
export type XlsxStatus = {
  state: 'queued' | 'running' | 'ready' | 'failed' | 'expired';
  expiresAt: number;
  tables?: number;
  skipped?: number;
  review?: number;
  borderlessTables?: number;
  error?: string;
};
