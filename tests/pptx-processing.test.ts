import assert from 'node:assert/strict';
import { test } from 'node:test';
import { pptxVersion, pptxArgs, parsePptxResult } from '../src/features/pdf-pptx/processing';
test('smart applies only to newly selected editable jobs, saved versions stay stable', () => {
  assert.equal(pptxVersion('1', true), 'smart-v1');
  assert.equal(pptxVersion('1', false), undefined);
  assert.equal(pptxVersion('0', true), undefined);
  assert.deepEqual(pptxArgs(undefined, true), []);
  assert.deepEqual(pptxArgs('smart-v1', true), ['smart-v1']);
  assert.throws(() => pptxArgs('smart-v1', false));
  assert.throws(() => pptxArgs('future', true));
});
test('bounded slide summaries and whitelisted counts protect worker results', () => {
  const good={slides:5,editableSlides:2,fallbackPages:3,fallbackRegions:1,editableTables:1,editableShapes:2};
  assert.deepEqual(parsePptxResult(JSON.stringify({...good,secret:'private'}),'smart-v1',true),good);
  assert.deepEqual(parsePptxResult(JSON.stringify(good),undefined,false),{slides:5});
  for (const patch of [{slides:0},{slides:16},{editableSlides:6},{fallbackPages:4},{fallbackRegions:601},{editableTables:-1},{editableShapes:15001},{editableTables:1.5}]) {
    assert.throws(() => parsePptxResult(JSON.stringify({...good,...patch}),'smart-v1',true));
  }
  for (const bad of ['null','[]','{"slides":31}','{"error":"source"}']) assert.throws(() => parsePptxResult(bad,undefined,false));
});
