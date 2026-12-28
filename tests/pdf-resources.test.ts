import assert from 'node:assert/strict';
import { test } from 'node:test';
import { newResourcePolicy, validateResourcePolicy, resourceCapabilities } from '../src/features/job-runtime/pdf-resources';

test('resource policy is opt-in, lower-only and saved independently of environment', () => {
  assert.equal(newResourcePolicy('ocr', {}), undefined);
  const env = { PDF_RESOURCE_LIMITS_ENABLED: '1', PDF_RESOURCE_MAX_BYTES: '999999999', PDF_RESOURCE_MAX_PAGES: '2', PDF_RESOURCE_TIMEOUT_MS: '50' };
  const policy = newResourcePolicy('ocr', env)!;
  assert.equal(policy.maxBytes,20_000_000); assert.equal(policy.maxPages,2); assert.equal(policy.timeoutMs,50);
  assert.deepEqual(validateResourcePolicy(policy,'ocr'),policy);
  assert.equal(validateResourcePolicy(undefined,'ocr'),undefined);
  assert.throws(()=>validateResourcePolicy({...policy,maxPages:16},'ocr'));
  assert.throws(()=>validateResourcePolicy({...policy,kind:'docx'},'ocr'));
  assert.equal(resourceCapabilities(env)!.limits.ocr.maxPages,2);
});

test('malformed snapshots fail closed and invalid configuration retains safe ceilings',()=>{
 const p=newResourcePolicy('scanXlsx',{PDF_RESOURCE_LIMITS_ENABLED:'1'})!;
 for(const bad of [null,[],{...p,version:'future'},{...p,maxBytes:30_000_001},{...p,maxPages:7},{...p,maxCells:121},{...p,timeoutMs:160001},{...p,memoryMb:NaN},{...p,groupPages:0},{...p,unknown:1}])assert.throws(()=>validateResourcePolicy(bad,'scanXlsx'));
 const q=newResourcePolicy('scanXlsx',{PDF_RESOURCE_LIMITS_ENABLED:'1',PDF_RESOURCE_MAX_PAGES:'-1',PDF_RESOURCE_MAX_BYTES:'Infinity',PDF_RESOURCE_MEMORY_MB:'x'})!;
 assert.equal(q.maxPages,6);assert.equal(q.maxBytes,30_000_000);assert.equal(q.memoryMb,512);
});

import {clampResourceMemory} from '../src/features/job-runtime/pdf-resource-execute';
test('runtime cgroup memory can only lower the saved upper bound',()=>{
 const p=newResourcePolicy('docx',{PDF_RESOURCE_LIMITS_ENABLED:'1'})!;
 assert.equal(clampResourceMemory(p,384*1024*1024,100*1024*1024).memoryMb,252);
 assert.equal(clampResourceMemory(p,2048*1024*1024,100*1024*1024).memoryMb,512);
 assert.equal(p.memoryMb,512);
 assert.throws(()=>clampResourceMemory(p,128*1024*1024,100*1024*1024));
});
