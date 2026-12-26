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
