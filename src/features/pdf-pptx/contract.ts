export const MAX_PPTX_SOURCE_BYTES = 30_000_000;
export const PPTX_LAYOUTS = { wide: 'Ngang 16:9', standard: 'Ngang 4:3', portrait: 'Dọc 3:4' } as const;
export type PptxLayout = keyof typeof PPTX_LAYOUTS;
export function isPptxLayout(value: string): value is PptxLayout {
  return Object.hasOwn(PPTX_LAYOUTS, value);
}
export type PptxProcessingVersion = 'smart-v1';
export type PptxStatus = {
  state: 'queued' | 'running' | 'ready' | 'failed' | 'expired';
  expiresAt: number;
  slides?: number;
  editableSlides?: number;
  fallbackPages?: number;
  fallbackRegions?: number;
  editableTables?: number;
  editableShapes?: number;
  error?: string;
};
