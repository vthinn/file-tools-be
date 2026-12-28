import assert from 'node:assert/strict';
import { test } from 'node:test';
import { mkdtemp,readFile,rm,stat } from 'node:fs/promises';
import { tmpdir } from 'node:os';import {join} from 'node:path';
import {readUploadToFile,UploadTooLarge} from '../src/features/job-runtime/upload';
function body(parts:number[]){return new ReadableStream<Uint8Array>({start(c){for(const n of parts)c.enqueue(new Uint8Array(n).fill(65));c.close();}});}
test('stream upload accepts exact bytes, retains only signature and removes overflow/abort files',async()=>{
 const d=await mkdtemp(join(tmpdir(),'g7-upload-'));try{
  const p=join(d,'ok');const r=await readUploadToFile(body([4,6]),new AbortController().signal,10,p);
  assert.equal(r.size,10);assert.equal(r.signature.length,8);assert.equal((await readFile(p)).length,10);
  const q=join(d,'bad');await assert.rejects(readUploadToFile(body([4,7]),new AbortController().signal,10,q),UploadTooLarge);await assert.rejects(stat(q));
  const controller=new AbortController();controller.abort();const a=join(d,'abort');await assert.rejects(readUploadToFile(body([2]),controller.signal,10,a));await assert.rejects(stat(a));
 }finally{await rm(d,{recursive:true,force:true});}
});

test('mid-stream abort cancels reader and removes staged file; reader failure cleans up',async()=>{
 const d=await mkdtemp(join(tmpdir(),'g7-upload-'));try{
  const controller=new AbortController();let cancelled=false;
  const stream=new ReadableStream<Uint8Array>({pull(c){c.enqueue(new Uint8Array(5));controller.abort();},cancel(){cancelled=true;}});
  const p=join(d,'mid');await assert.rejects(readUploadToFile(stream,controller.signal,100,p));assert.equal(cancelled,true);await assert.rejects(stat(p));
  const failed=new ReadableStream<Uint8Array>({pull(c){c.error(new Error('reader failed'));}});
  const q=join(d,'reader');await assert.rejects(readUploadToFile(failed,new AbortController().signal,100,q));await assert.rejects(stat(q));
 }finally{await rm(d,{recursive:true,force:true});}
});
