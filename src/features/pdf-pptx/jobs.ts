import type { PdfResourcePolicy } from '../job-runtime/pdf-resources';
import { resolve } from 'node:path';
import { createJobQueue } from '../job-runtime/queue';
import type { PptxLayout, PptxProcessingVersion } from './contract';

export const PPTX_DIR = resolve(process.env.PPTX_JOB_DIR ?? '.pptx-jobs');
export const PPTX_QUEUE = 'pdf-to-pptx';
export type PptxData = { resourcePolicy?: PdfResourcePolicy; layout: PptxLayout; session: string; expiresAt: number; processingVersion?: PptxProcessingVersion };
export type PptxResult = { attempt: string; slides: number; editableSlides?: number; fallbackPages?: number; fallbackRegions?: number; editableTables?: number; editableShapes?: number };
let queue: ReturnType<typeof createJobQueue<PptxData, PptxResult>> | undefined;
export const pptxQueue = () => queue ??= createJobQueue<PptxData, PptxResult>(PPTX_QUEUE);

export const EDITABLE_PPTX_DIR = resolve(process.env.EDITABLE_PPTX_JOB_DIR ?? '.editable-pptx-jobs');
export const EDITABLE_PPTX_QUEUE = 'pdf-to-editable-pptx';
export const editablePptxEnabled = () => process.env.EDITABLE_PPTX_ENABLED === '1';
let editableQueue: ReturnType<typeof createJobQueue<PptxData, PptxResult>> | undefined;
export const editablePptxQueue = () => editableQueue ??= createJobQueue<PptxData, PptxResult>(EDITABLE_PPTX_QUEUE);
