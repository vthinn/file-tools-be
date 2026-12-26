export const MAX_OCR_BYTES = 20_000_000;
export const OCR_NAMES = { txt: 'van-ban-ocr.txt', pdf: 'pdf-tim-kiem.pdf' } as const;
export type OcrKind = 'image' | 'pdf';
export type OcrLanguage = 'vie' | 'vie+eng';
export type OcrProcessingVersion = 'page-v1' | 'region-v1';
export type OcrStatus = {
  state: 'queued' | 'running' | 'ready' | 'failed' | 'expired' | 'cancelled';
  expiresAt: number;
  progress?: number;
  textPages?: number[];
  emptyPages?: number[];
  ocrPages?: number[];
  deferredPages?: number[];
  reviewPages?: number[];
  regionPages?: number[];
  error?: string;
};
