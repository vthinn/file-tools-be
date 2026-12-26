import assert from 'node:assert/strict';
import { test } from 'node:test';
import { xlsxVersion, xlsxArgs, parseXlsxResult } from '../src/features/pdf-xlsx/processing';

test('only new native jobs opt in, saved old versions remain stable', () => {
  assert.equal(xlsxVersion('1', false), 'smart-v1');
  assert.equal(xlsxVersion('1', true), undefined);
  assert.equal(xlsxVersion('0', false), undefined);
  assert.deepEqual(xlsxArgs(undefined, false), []);
  assert.throws(() => xlsxArgs('future', false));
  assert.throws(() => xlsxArgs('smart-v1', true));
});
test('bounded table counts and whitelist prevent malformed success', () => {
  assert.deepEqual(parseXlsxResult('{"tables":1,"skipped":0,"borderlessTables":1,"text":"private"}', 'smart-v1', false),
    { tables: 1, skipped: 0, borderlessTables: 1 });
  for (const value of [{ tables: 0, skipped: 0 }, { tables: 1, skipped: -1 }, { tables: 1, skipped: 0, borderlessTables: 2 }]) {
    assert.throws(() => parseXlsxResult(JSON.stringify(value), 'smart-v1', false));
  }
});

test('structured jobs require both flags and retain a saved version for either worker', () => {
  for (const scan of [false, true]) {
    assert.equal(xlsxVersion('1', scan, '1'), 'structured-v1');
    assert.equal(xlsxVersion('0', scan, '1'), undefined);
    assert.deepEqual(xlsxArgs('structured-v1', scan), ['structured-v1']);
    assert.deepEqual(parseXlsxResult('{"tables":1,"skipped":0,"borderlessTables":0,"mergedCells":2,"multilineCells":1}', 'structured-v1', scan),
      { tables:1, skipped:0, borderlessTables:0, mergedCells:2, multilineCells:1 });
    for (const mergedCells of [undefined,-1,1.5,40001]) assert.throws(() => parseXlsxResult(JSON.stringify({tables:1,skipped:0,borderlessTables:0,mergedCells,multilineCells:0}), 'structured-v1', scan));
  }
  assert.deepEqual(parseXlsxResult('{"tables":1,"skipped":0,"mergedCells":5,"multilineCells":5}', undefined, true),{tables:1,skipped:0});
});
