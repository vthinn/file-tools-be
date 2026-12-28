import assert from 'node:assert/strict';
import { test } from 'node:test';
import { ocrCommand, parseOcrResult, processingVersionForNewJob } from '../src/features/ocr/processing';

test('only new enabled jobs acquire the page processing version', () => {
  assert.equal(processingVersionForNewJob('1'), 'page-v1');
  assert.equal(processingVersionForNewJob(undefined), undefined);
  assert.equal(processingVersionForNewJob('true'), undefined);
  assert.deepEqual(ocrCommand(undefined), { executable: 'python3', extraArgs: [] });
  assert.deepEqual(ocrCommand('page-v1'), { executable: '/opt/pdf-analysis/bin/python', extraArgs: ['page-v1'] });
  assert.throws(() => ocrCommand('future-version'), /version/);
});

test('region processing needs both flags and saved versions remain stable', () => {
  assert.equal(processingVersionForNewJob('1', '1'), 'region-v1');
  assert.equal(processingVersionForNewJob('0', '1'), undefined);
  assert.equal(processingVersionForNewJob(undefined, '1'), undefined);
  assert.equal(processingVersionForNewJob('1', '0'), 'page-v1');
  assert.equal(processingVersionForNewJob('1', 'true'), 'page-v1');
  assert.deepEqual(ocrCommand('region-v1'), { executable: '/opt/pdf-analysis/bin/python', extraArgs: ['region-v1'] });
  assert.deepEqual(ocrCommand('page-v1'), { executable: '/opt/pdf-analysis/bin/python', extraArgs: ['page-v1'] });
});

test('accepts bounded legacy and page metadata but drops unexpected content', () => {
  assert.deepEqual(parseOcrResult('{"textPages":[1],"emptyPages":[],"text":"private"}', undefined),
    { textPages: [1], emptyPages: [] });
  assert.deepEqual(parseOcrResult('{"textPages":[1],"emptyPages":[],"ocrPages":[2],"deferredPages":[3],"reviewPages":[]}', 'page-v1'),
    { textPages: [1], emptyPages: [], ocrPages: [2], deferredPages: [3], reviewPages: [] });
});

test('rejects invalid page arrays and missing metadata rather than publishing malformed output', () => {
  for (const textPages of [[0], [16], [1, 1], [1.5], ['1'], Array(16).fill(1)]) {
    assert.throws(() => parseOcrResult(JSON.stringify({ textPages, emptyPages: [] }), undefined));
  }
  assert.throws(() => parseOcrResult('{"textPages":[],"emptyPages":[]}', 'page-v1'));
  assert.throws(() => parseOcrResult('{"error":"Không đọc được chữ."}', undefined), /OCR: Không đọc/);
});

test('region results require bounded region metadata without changing old results', () => {
  const base = { textPages: [1], emptyPages: [], ocrPages: [], deferredPages: [], reviewPages: [] };
  assert.deepEqual(parseOcrResult(JSON.stringify({ ...base, regionPages: [1], text: 'private' }), 'region-v1'),
    { ...base, regionPages: [1] });
  assert.throws(() => parseOcrResult(JSON.stringify(base), 'region-v1'));
  for (const regionPages of [[0], [16], [1, 1], ['1']]) {
    assert.throws(() => parseOcrResult(JSON.stringify({ ...base, regionPages }), 'region-v1'));
  }
  assert.deepEqual(parseOcrResult(JSON.stringify({ ...base, regionPages: [1] }), 'page-v1'), base);
});
