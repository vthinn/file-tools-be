import type { OcrProcessingVersion } from './contract';

export function processingVersionForNewJob(pageFlag: string | undefined, regionFlag?: string): OcrProcessingVersion | undefined {
  if (pageFlag !== '1') return undefined;
  return regionFlag === '1' ? 'region-v1' : 'page-v1';
}

export function ocrCommand(version: unknown) {
  if (version === undefined) return { executable: 'python3', extraArgs: [] as string[] };
  if (version === 'page-v1') return { executable: '/opt/pdf-analysis/bin/python', extraArgs: ['page-v1'] };
  if (version === 'region-v1') return { executable: '/opt/pdf-analysis/bin/python', extraArgs: ['region-v1'] };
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
  if (version === undefined) return base;
  const page = {
    ...base, ocrPages: pageNumbers(result.ocrPages), deferredPages: pageNumbers(result.deferredPages),
    reviewPages: pageNumbers(result.reviewPages),
  };
  return version === 'region-v1' ? { ...page, regionPages: pageNumbers(result.regionPages) } : page;
}
