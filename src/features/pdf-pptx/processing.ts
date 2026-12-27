export function pptxVersion(flag: string | undefined, editable: boolean) {
  return editable && flag === '1' ? 'smart-v1' as const : undefined;
}
export function pptxArgs(version: unknown, editable: boolean): string[] {
  if (version === undefined) return [];
  if (version === 'smart-v1' && editable) return ['smart-v1'];
  throw new Error('Unsupported PPTX processing version');
}
function count(value: unknown, maximum: number) {
  if (!Number.isInteger(value) || (value as number) < 0 || (value as number) > maximum) throw new Error('Invalid PPTX metadata');
  return value as number;
}
export function parsePptxResult(stdout: string, version: unknown, editable: boolean) {
  pptxArgs(version, editable);
  const value: unknown = JSON.parse(stdout);
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('Invalid PPTX result');
  const result = value as Record<string, unknown>;
  if (typeof result.error === 'string') throw new Error('PPTX: ' + result.error.slice(0, 500));
  const slides = count(result.slides, editable ? 15 : 30);
  if (!slides) throw new Error('Invalid PPTX slide count');
  if (version !== 'smart-v1') return { slides };
  const editableSlides = count(result.editableSlides, slides);
  const fallbackPages = count(result.fallbackPages, slides);
  if (editableSlides + fallbackPages > slides) throw new Error('Invalid PPTX slide summary');
  return { slides, editableSlides, fallbackPages, fallbackRegions: count(result.fallbackRegions, 600),
    editableTables: count(result.editableTables, 180), editableShapes: count(result.editableShapes, 15000) };
}
