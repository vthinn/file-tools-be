import { resolve } from 'node:path';
import type { Queue } from 'bullmq';
import { createJobQueue } from '../job-runtime/queue';
import type { PdfCompressionPreset, PdfOperation } from './contract';

export const PDF_QUEUE = 'pdf-qpdf';
export const PDF_DIR = resolve(process.env.PDF_JOB_DIR ?? '.pdf-jobs');

export type PdfData = { operation: PdfOperation; preset?: PdfCompressionPreset; session: string; expiresAt: number };
export type PdfResult = { file: string; inputBytes: number; outputBytes: number };

export function pdfQueue() {
  const state = globalThis as typeof globalThis & { pdfQueue?: Queue<PdfData, PdfResult> };
  return state.pdfQueue ??= createJobQueue<PdfData, PdfResult>(PDF_QUEUE);
}
