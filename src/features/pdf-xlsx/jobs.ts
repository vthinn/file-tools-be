import type { PdfResourcePolicy } from '../job-runtime/pdf-resources';
import { resolve } from 'node:path';
import type { XlsxProcessingVersion } from './contract';
import { createJobQueue } from '../job-runtime/queue';

export const XLSX_DIR = resolve(process.env.XLSX_JOB_DIR ?? '.xlsx-jobs');
export const XLSX_QUEUE = 'pdf-to-xlsx';
export type XlsxData = { resourcePolicy?: PdfResourcePolicy; range: string; language?: string; session: string; expiresAt: number; processingVersion?: XlsxProcessingVersion };
export type XlsxResult = { attempt: string; tables: number; skipped: number; review?: number; borderlessTables?: number; mergedCells?: number; multilineCells?: number; joinedTables?: number; repeatedHeaders?: number; typedCells?: number };
let queue: ReturnType<typeof createJobQueue<XlsxData, XlsxResult>> | undefined;
export const xlsxQueue = () => queue ??= createJobQueue<XlsxData, XlsxResult>(XLSX_QUEUE);

export const SCAN_XLSX_DIR = resolve(process.env.SCAN_XLSX_JOB_DIR ?? '.scan-xlsx-jobs');
export const SCAN_XLSX_QUEUE = 'scan-pdf-to-xlsx';
export const scanXlsxEnabled = () => process.env.SCAN_XLSX_ENABLED === '1';
let scanQueue: ReturnType<typeof createJobQueue<XlsxData, XlsxResult>> | undefined;
export const scanXlsxQueue = () => scanQueue ??= createJobQueue<XlsxData, XlsxResult>(SCAN_XLSX_QUEUE);
