import type { PdfResourcePolicy } from '../job-runtime/pdf-resources';
import { resolve } from 'node:path';
import { createJobQueue, jobRedis } from '../job-runtime/queue';
import type { OcrKind, OcrLanguage, OcrProcessingVersion } from './contract';

export const OCR_DIR = resolve(process.env.OCR_JOB_DIR ?? '.ocr-jobs');
export const OCR_QUEUE = 'ocr-tesseract';
export type OcrData = { resourcePolicy?: PdfResourcePolicy; kind: OcrKind; language: OcrLanguage; session: string; expiresAt: number; processingVersion?: OcrProcessingVersion };
export type OcrResult = { attempt: string; textPages: number[]; emptyPages: number[]; ocrPages?: number[]; deferredPages?: number[]; reviewPages?: number[]; regionPages?: number[] };

let queue: ReturnType<typeof createJobQueue<OcrData, OcrResult>> | undefined;
export const ocrQueue = () => queue ??= createJobQueue<OcrData, OcrResult>(OCR_QUEUE);
export const cancelKey = (id: string) => `ocr:cancel:${id}`;
export const ocrCancelled = (id: string) => jobRedis().exists(cancelKey(id));
