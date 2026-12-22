import assert from 'node:assert/strict';
import { test } from 'node:test';
import { parseChoice } from '../src/features/media/subtitles/state';

test('only requested stream IDs can resume the job', () => {
  const input = { kind: 'tracks' as const, audioTracks: [{ id: 4 }, { id: 8 }] };
  assert.deepEqual(parseChoice(input, { revision: 2, audioTrackId: 8 }), { audioTrackId: 8 });
  assert.equal(parseChoice(input, { revision: 2, audioTrackId: 9 }), null);
  assert.equal(parseChoice(input, { revision: 2, audioTrackId: 8, subtitleTrackId: 1 }), null);
});

test('a language confirmation cannot overwrite the selected streams', () => {
  const input = { kind: 'source_language' as const };
  assert.deepEqual(parseChoice(input, { revision: 3, sourceLanguage: 'ja' }), { sourceLanguage: 'ja' });
  assert.equal(parseChoice(input, { revision: 3, sourceLanguage: 'ja', audioTrackId: 8 }), null);
});

test('a quality downgrade only accepts offered modes and stores the remote revision', () => {
  const input = { kind: 'quality_mode', reason: 'TRANSLATION_DEADLINE', options: ['fast'], remoteRevision: 8 } as const;
  const offered = { ...input, options: [...input.options] };
  assert.deepEqual(parseChoice(offered, { revision: 3, quality: 'fast' }), { translationChoice: { quality: 'fast', revision: 8 } });
  assert.equal(parseChoice(offered, { revision: 3, quality: 'balanced' }), null);
  assert.equal(parseChoice(offered, { revision: 3, quality: 'fast', remoteRevision: 9 }), null);
});
