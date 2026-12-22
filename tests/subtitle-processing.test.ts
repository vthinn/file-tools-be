import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createAss, normalizeCues, readSrt } from '../src/features/media/subtitles/layout';
import { createTextOverlapDetector } from '../src/features/media/subtitles/placement';

test('extracts text from a track, preserves its offset, and caps cue overlap', () => {
  const cues = readSrt('1\n00:00:01,001 --> 00:00:03,000\n<i>Hello</i>\n\n2\n00:00:02,050 --> 00:00:04,000\nGoodbye\n', 7, 500);
  assert.deepEqual(normalizeCues(cues, 5000), [
    { id: '7-1', startMs: 1501, endMs: 2550, sourceText: 'Hello' },
    { id: '7-2', startMs: 2550, endMs: 4500, sourceText: 'Goodbye' },
  ]);
});

test('renders aligned bilingual cue and makes markup inert', () => {
  const ass = createAss([{ id: '7-1', startMs: 1001, endMs: 2900, sourceText: 'Hello {world}', translatedText: 'Xin chào' }], 'top', 1280, 720, true);
  assert.match(ass, /Dialogue: 0,0:00:01\.01,0:00:02\.90,Subtitle,,0,0,0,,Hello ｛world｝\\NXin chào/);
  assert.match(ass, /Style: Subtitle,.*,[78],/);
});

test('splits a long two-language line without crossing the following cue', () => {
  const ass = createAss([
    { id: 'one', startMs: 300, endMs: 3700,
      sourceText: 'When the rain stops outside, we will leave for the city.',
      translatedText: 'Khi trời tạnh mưa, chúng ta sẽ lên đường tới thành phố.' },
    { id: 'two', startMs: 3700, endMs: 5300, sourceText: 'Ready?', translatedText: 'Sẵn sàng chưa?' },
  ], 'bottom', 640, 360, true);
  const lines = ass.split('\n').filter(line => line.startsWith('Dialogue:'));
  assert.ok(lines.length > 2);
  assert.ok(lines.every(line => line.split('\\N').length === 2));
  assert.match(lines.at(-2)!, /,0:00:03\.70,Subtitle,/);
  assert.match(lines.at(-1)!, /0:00:03\.70,0:00:05\.30/);
});

test('placement ignores isolated OCR noise and blocks repeated text in the subtitle area', () => {
  const detect = createTextOverlapDetector(68, 'bottom', false);
  const row = (page: number, x: number, y: number, w: number, h: number, confidence: number, word: string) =>
    [5, page, 1, 1, 1, 1, x, y, w, h, confidence, word].join('\t');
  assert.equal(detect(row(1, 380, 0, 145, 68, 59, 'artwork'), [35_000]), false);
  assert.equal(detect(row(1, 74, 47, 7, 11, 92, 'la'), [85_000]), false);
  assert.equal(detect(row(1, 271, 34, 60, 10, 91, 'LYRICS'), [86_000]), false);
  assert.equal(detect(row(1, 272, 34, 60, 10, 91, 'LYRICS'), [86_500]), true);
});

test('placement blocks a clearly readable line in one frame', () => {
  const detect = createTextOverlapDetector(68, 'top', false);
  const rows = [
    '5\t1\t1\t1\t1\t1\t200\t23\t35\t14\t96\tCOMING',
    '5\t1\t1\t1\t1\t2\t245\t24\t30\t14\t94\tSOON',
  ];
  assert.equal(detect(rows.join('\n'), [35_000]), true);
});
