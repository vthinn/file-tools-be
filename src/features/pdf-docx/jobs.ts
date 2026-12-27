import type { PdfResourcePolicy } from '../job-runtime/pdf-resources';
import { resolve } from 'node:path';
import { createJobQueue } from '../job-runtime/queue';

export const DOCX_DIR = resolve(process.env.DOCX_JOB_DIR ?? '.docx-jobs');
export const DOCX_QUEUE = 'pdf-to-docx';
export type DocxData = { resourcePolicy?: PdfResourcePolicy; session: string; expiresAt: number; processingVersion?: 'smart-v1' };
export type DocxResult = { attempt: string; pages: number; scanPages: number[]; emptyPages: number[]; fallbackPages?: number[]; reviewPages?: number[] };
let queue: ReturnType<typeof createJobQueue<DocxData, DocxResult>> | undefined;
export const docxQueue = () => queue ??= createJobQueue<DocxData, DocxResult>(DOCX_QUEUE);
