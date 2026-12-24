import type { OcrProcessingVersion } from './contract';

export function processingVersionForNewJob(flag: string | undefined): OcrProcessingVersion | undefined {
  return flag === '1' ? 'page-v1' : undefined;
}

export function ocrCommand(version: unknown) {
  if (version === undefined) return { executable: 'python3', extraArgs: [] as string[] };
  if (version === 'page-v1') return { executable: '/opt/pdf-analysis/bin/python', extraArgs: ['page-v1'] };
  throw new Error('Unsupported OCR processing version');
}

function pageNumbers(value: unknown): number[] {
  if (!Array.isArray(value) || value.length > 15 || new Set(value).size !== value.length ||
    value.some(number => !Number.isInteger(number) || number < 1 || number > 15)) {
    throw new Error('Invalid OCR page metadata');
  }
  return value;
}

export function parseOcrResult(stdout: string, version: unknown) {
  ocrCommand(version);
  const value: unknown = JSON.parse(stdout);
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('Invalid OCR result');
  const result = value as Record<string, unknown>;
  if (typeof result.error === 'string') throw new Error('OCR: ' + result.error.slice(0, 500));
  const base = { textPages: pageNumbers(result.textPages), emptyPages: pageNumbers(result.emptyPages) };
  return version === 'page-v1' ? {
    ...base, ocrPages: pageNumbers(result.ocrPages), deferredPages: pageNumbers(result.deferredPages),
    reviewPages: pageNumbers(result.reviewPages),
  } : base;
}
