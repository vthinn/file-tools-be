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

test('data jobs require all three flags and reject malformed data counts', () => {
  for (const scan of [false,true]) {
    for (const smart of ['0','1']) for (const structure of ['0','1']) for (const data of ['0','1']) {
      assert.equal(xlsxVersion(smart,scan,structure,data),smart==='1'&&structure==='1'&&data==='1'?'data-v1':smart==='1'&&structure==='1'?'structured-v1':smart==='1'&&!scan?'smart-v1':undefined);
    }
    assert.deepEqual(xlsxArgs('data-v1',scan),['data-v1']);
    const value={tables:1,skipped:0,borderlessTables:0,mergedCells:0,multilineCells:0,joinedTables:2,repeatedHeaders:2,typedCells:9};
    assert.deepEqual(parseXlsxResult(JSON.stringify({...value,text:'private'}),'data-v1',scan),value);
    for (const patch of [{joinedTables:60},{repeatedHeaders:301},{typedCells:40001},{typedCells:-1},{joinedTables:1.5},{repeatedHeaders:undefined}]) {
      assert.throws(()=>parseXlsxResult(JSON.stringify({...value,...patch}),'data-v1',scan));
    }
    assert.deepEqual(xlsxArgs('structured-v1',scan),['structured-v1']);
  }
});
