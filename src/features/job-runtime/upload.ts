import { Buffer } from 'node:buffer';

export class UploadTooLarge extends Error {}

export async function readUpload(body: ReadableStream<Uint8Array>, signal: AbortSignal, maxBytes: number) {
  const reader = body.getReader();
  const abort = () => void reader.cancel().catch(() => {});
  signal.addEventListener('abort', abort, { once: true });
  const parts: Uint8Array[] = [];
  let size = 0;
  try {
    for (;;) {
      signal.throwIfAborted();
      const { done, value } = await reader.read();
      signal.throwIfAborted();
      if (done) return Buffer.concat(parts, size);
      size += value.byteLength;
      if (size > maxBytes) {
        await reader.cancel().catch(() => {});
        throw new UploadTooLarge();
      }
      parts.push(value);
    }
  } finally {
    signal.removeEventListener('abort', abort);
    reader.releaseLock();
  }
}

/** Bounded, exclusive stage file: never concatenate the document in API memory. */
export async function readUploadToFile(body: ReadableStream<Uint8Array>, signal: AbortSignal, maxBytes: number, path: string) {
  const { open, rm } = await import('node:fs/promises');
  const reader=body.getReader();let file:Awaited<ReturnType<typeof open>>|undefined;
  const abort=()=>void reader.cancel().catch(()=>{});signal.addEventListener('abort',abort,{once:true});
  let size=0;let signature=Buffer.alloc(0);let complete=false;
  try {
    signal.throwIfAborted();file=await open(path,'wx',0o600);
    for(;;){
      signal.throwIfAborted();const {done,value}=await reader.read();signal.throwIfAborted();
      if(done)break;
      size+=value.byteLength;
      if(size>maxBytes){await reader.cancel().catch(()=>{});throw new UploadTooLarge();}
      if(signature.length<8)signature=Buffer.concat([signature,value.subarray(0,8-signature.length)]);
      let offset=0;
      while(offset<value.byteLength){signal.throwIfAborted();const result=await file.write(value,offset,value.byteLength-offset);if(!result.bytesWritten)throw new Error('Upload write failed');offset+=result.bytesWritten;}
    }
    signal.throwIfAborted();complete=true;return {size,signature};
  }finally{
    signal.removeEventListener('abort',abort);
    if(!complete)await reader.cancel().catch(()=>{});
    reader.releaseLock();
    try { await file?.close(); } finally { if(!complete&&file)await rm(path,{force:true}); }
  }
}

export async function readStagedUpload(body:ReadableStream<Uint8Array>,signal:AbortSignal,maxBytes:number,path:string,streaming:boolean){
  if(streaming)return readUploadToFile(body,signal,maxBytes,path);
  const input=await readUpload(body,signal,maxBytes);
  const {writeFile}=await import('node:fs/promises');await writeFile(path,input,{flag:'wx',mode:0o600});
  return {size:input.length,signature:input.subarray(0,8)};
}
