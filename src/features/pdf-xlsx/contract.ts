export const MAX_XLSX_SOURCE_BYTES = 30_000_000;
export type XlsxProcessingVersion = 'smart-v1' | 'structured-v1' | 'data-v1';
export type XlsxStatus = {
  state: 'queued' | 'running' | 'ready' | 'failed' | 'expired';
  expiresAt: number;
  tables?: number;
  skipped?: number;
  review?: number;
  borderlessTables?: number;
  mergedCells?: number;
  multilineCells?: number;
  joinedTables?: number;
  repeatedHeaders?: number;
  typedCells?: number;
  error?: string;
};
