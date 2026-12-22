import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { translateSubtitles } from '../src/features/media/subtitles/translate';

test('subtitle translation preserves whole numbers and repeated values', async t => {
  const scratch = await mkdtemp(join(tmpdir(), 'subtitle-numbers-'));
  t.after(() => rm(scratch, { recursive: true, force: true }));
  let translation = '';
  const server = createServer((request, response) => {
    request.resume();
    response.setHeader('content-type', 'application/json');
    response.end(JSON.stringify({ ready: true, modelRevision: 'test', items: [{ id: 'cue', text: translation }] }));
  });
  await new Promise<void>(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(() => new Promise<void>((resolve, reject) => server.close(error => error ? reject(error) : resolve())));
  const address = server.address();
  assert(address && typeof address !== 'string');
  process.env.SUBTITLE_TRANSLATION_URL = 'http://127.0.0.1:' + address.port;
  process.env.SUBTITLE_TRANSLATION_KEY = 'subtitle-number-test';
  t.after(() => {
    delete process.env.SUBTITLE_TRANSLATION_URL;
    delete process.env.SUBTITLE_TRANSLATION_KEY;
  });
  const translate = (identity: string) => translateSubtitles(
    [{ id: 'cue', startMs: 0, endMs: 2000, sourceText: '12 apples, 12 pears and -3 degrees.' }],
    'en', 'vi', scratch, scratch, Date.now() + 10_000, identity, AbortSignal.timeout(5000), async () => {},
  );

  for (const wrong of ['120 táo, 12 lê và -3 độ.', '12 táo và lê, -3 độ.', '12 táo, 12 lê và 3 độ.']) {
    translation = wrong;
    await assert.rejects(translate(wrong), /TRANSLATION_INVALID/);
  }
  translation = '-3 độ, 12 táo và 12 lê.';
  assert.equal((await translate('valid'))[0].translatedText, translation);
});
