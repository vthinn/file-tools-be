export function xlsxVersion(flag: string | undefined, scan: boolean, structureFlag?: string) {
  if (flag === '1' && structureFlag === '1') return 'structured-v1' as const;
  return !scan && flag === '1' ? 'smart-v1' as const : undefined;
}

export function xlsxArgs(version: unknown, scan: boolean): string[] {
  if (version === undefined) return [];
  if (version === 'structured-v1') return ['structured-v1'];
  if (version === 'smart-v1' && !scan) return ['smart-v1'];
  throw new Error('Unsupported XLSX processing version');
}

function count(value: unknown, maximum: number) {
  if (!Number.isInteger(value) || (value as number) < 0 || (value as number) > maximum) throw new Error('Invalid XLSX metadata');
  return value as number;
}

export function parseXlsxResult(stdout: string, version: unknown, scan: boolean) {
  xlsxArgs(version, scan);
  const value: unknown = JSON.parse(stdout);
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('Invalid XLSX result');
  const result = value as Record<string, unknown>;
  if (typeof result.error === 'string') throw new Error('XLSX: ' + result.error.slice(0, 500));
  const tables = count(result.tables, 60);
  if (!tables) throw new Error('Invalid XLSX table count');
  return { tables, skipped: count(result.skipped, 100_000),
    ...(result.review === undefined ? {} : { review: count(result.review, 40_000) }),
    ...(version === 'smart-v1' || version === 'structured-v1' ? { borderlessTables: count(result.borderlessTables, tables) } : {}),
    ...(version === 'structured-v1' ? { mergedCells: count(result.mergedCells, 40_000), multilineCells: count(result.multilineCells, 40_000) } : {}) };
}
