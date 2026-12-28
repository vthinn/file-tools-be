/** Versioned, lower-only resource limits. Never read worker flags for an already accepted job. */
export type PdfResourceKind = 'ocr' | 'docx' | 'xlsx' | 'scanXlsx' | 'pptxImage' | 'pptxEditable';
export type PdfResourcePolicy = {
  version: 'resource-v1'; kind: PdfResourceKind; maxBytes: number; maxPages: number;
  maxCells: number; maxRenderPixels: number; memoryMb: number; maxDiskBytes: number;
  timeoutMs: number; groupPages: number;
};
export const RESOURCE_CEILINGS = {
  ocr: { maxBytes:20_000_000,maxPages:15,maxCells:40_000,timeoutMs:240_000 },
  docx: { maxBytes:30_000_000,maxPages:15,maxCells:40_000,timeoutMs:180_000 },
  xlsx: { maxBytes:30_000_000,maxPages:30,maxCells:40_000,timeoutMs:90_000 },
  scanXlsx: { maxBytes:30_000_000,maxPages:6,maxCells:120,timeoutMs:160_000 },
  pptxImage: { maxBytes:30_000_000,maxPages:30,maxCells:40_000,timeoutMs:90_000 },
  pptxEditable: { maxBytes:30_000_000,maxPages:15,maxCells:3_000,timeoutMs:90_000 },
} as const;
const COMMON = { maxRenderPixels:120_000_000,memoryMb:512,maxDiskBytes:256_000_000,groupPages:2 };
function lower(value:string|undefined, ceiling:number) {
  const parsed=Number(value);
  return Number.isSafeInteger(parsed)&&parsed>0 ? Math.min(parsed,ceiling) : ceiling;
}
export function newResourcePolicy(kind:PdfResourceKind, env:NodeJS.ProcessEnv=process.env):PdfResourcePolicy|undefined {
  if(env.PDF_RESOURCE_LIMITS_ENABLED!=='1')return undefined;
  const cap=RESOURCE_CEILINGS[kind];
  return {version:'resource-v1',kind,
    maxBytes:lower(env.PDF_RESOURCE_MAX_BYTES,cap.maxBytes),maxPages:lower(env.PDF_RESOURCE_MAX_PAGES,cap.maxPages),
    maxCells:lower(env.PDF_RESOURCE_MAX_CELLS,cap.maxCells),timeoutMs:lower(env.PDF_RESOURCE_TIMEOUT_MS,cap.timeoutMs),
    maxRenderPixels:lower(env.PDF_RESOURCE_MAX_RENDER_PIXELS,COMMON.maxRenderPixels),
    memoryMb:lower(env.PDF_RESOURCE_MEMORY_MB,COMMON.memoryMb),maxDiskBytes:lower(env.PDF_RESOURCE_MAX_DISK_BYTES,COMMON.maxDiskBytes),
    groupPages:lower(env.PDF_RESOURCE_GROUP_PAGES,COMMON.groupPages)};
}
export function validateResourcePolicy(value:unknown,kind:PdfResourceKind):PdfResourcePolicy|undefined {
  if(value===undefined)return undefined;
  if(!value||typeof value!=='object'||Array.isArray(value))throw new Error('Invalid PDF resource policy');
  const v=value as Record<string,unknown>;const caps={...RESOURCE_CEILINGS[kind],...COMMON};
  if(v.version!=='resource-v1'||v.kind!==kind||Object.keys(v).length!==Object.keys(caps).length+2)throw new Error('Invalid PDF resource policy');
  for(const [key,max] of Object.entries(caps))if(!Number.isSafeInteger(v[key])||(v[key] as number)<1||(v[key] as number)>max)throw new Error('Invalid PDF resource policy');
  return {...v} as PdfResourcePolicy;
}
export function resourceCapabilities(env:NodeJS.ProcessEnv=process.env) {
  if(env.PDF_RESOURCE_LIMITS_ENABLED!=='1')return undefined;
  return {version:'resource-v1' as const,limits:Object.fromEntries(Object.keys(RESOURCE_CEILINGS).map(kind=>{
    const p=newResourcePolicy(kind as PdfResourceKind,env)!;
    return [kind,{maxBytes:p.maxBytes,maxPages:p.maxPages,maxCells:p.maxCells,timeoutMs:p.timeoutMs}];
  })) as Record<PdfResourceKind,{maxBytes:number;maxPages:number;maxCells:number;timeoutMs:number}>};
}
