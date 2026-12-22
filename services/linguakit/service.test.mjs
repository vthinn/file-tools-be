import assert from 'node:assert/strict';
import { once } from 'node:events';
import { test } from 'node:test';
import { createTranslationServer } from './server.mjs';

const items = [{ id: '1', text: 'Hello' }, { id: '2', text: 'Thank you' }];
const batch = { sourceLanguage: 'en', targetLanguage: 'vi', items };

async function setup(t, translate) {
  const server = createTranslationServer({
    appKeys: { media: 'local-media-key', documents: 'local-documents-key' },
    modelRevision: 'test-revision', translate, ready: async () => true,
  });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  t.after(() => new Promise(resolve => server.close(resolve)));
  return (id, body = batch, options = {}) => fetch(
    'http://127.0.0.1:' + server.address().port + (options.path ?? '/v1/translations'),
    {
      method: options.method ?? 'POST',
      headers: {
        'Content-Type': 'application/json', 'Idempotency-Key': id,
        Authorization: 'Bearer ' + (options.key ?? 'local-media-key'),
      },
      body: options.method ? undefined : JSON.stringify(body),
    },
  );
}

test('validates and coalesces requests under the application key', async t => {
  let calls = 0;
  const request = await setup(t, async value => {
    calls++;
    await new Promise(resolve => setTimeout(resolve, 25));
    return value.items.toReversed().map(item => ({ ...item, text: 'Bản dịch ' + item.id }));
  });
  const [first, second] = await Promise.all([request('batch-a'), request('batch-a')]);
  assert.equal(first.status, 200);
  const result = await first.json();
  assert.deepEqual(await second.json(), result);
  assert.deepEqual(result.items.map(item => item.id), ['1', '2']);
  assert.equal(calls, 1);
  assert.equal((await request('batch-a', { ...batch, items: items.slice(0, 1) })).status, 409);
  assert.equal((await request('batch-a', batch, { key: 'local-documents-key' })).status, 200);
  assert.equal((await request('batch-b', batch, { key: 'unknown' })).status, 401);
  assert.equal((await request('batch-b', { ...batch, sourceLanguage: 'ko' })).status, 422);
  assert.equal((await request('batch-b', { ...batch, items: [items[0], items[0]] })).status, 400);
  assert.equal(calls, 2);
});

test('retains confirmed IDs and retries only missing or duplicate translations', async t => {
  const seen = [];
  const request = await setup(t, async value => {
    seen.push(value.items.map(item => item.id));
    if (seen.length === 1) {
      return [
        { id: '1', text: 'Xin chào' },
        { id: '2', text: 'Cảm ơn' },
        { id: '2', text: 'Cảm ơn bạn' },
      ];
    }
    return [{ id: '2', text: 'Cảm ơn' }];
  });
  const result = await request('batch-b');
  assert.equal(result.status, 200);
  assert.deepEqual((await result.json()).items.map(item => item.text), ['Xin chào', 'Cảm ơn']);
  assert.deepEqual(seen, [['1', '2'], ['2']]);
});

test('rejects an expired job or an incomplete translation', async t => {
  const request = await setup(t, async () => []);
  assert.equal((await request('expired', { ...batch, expiresAt: Date.now() - 1 })).status, 410);
  const response = await request('invalid');
  assert.equal(response.status, 502);
  assert.equal((await response.json()).errorCode, 'TRANSLATION_INVALID');
});

test('cancellation aborts the active request and evicts the result', async t => {
  let signal;
  let started;
  const awaitingStart = new Promise(resolve => { started = resolve; });
  const request = await setup(t, (_value, currentSignal) => {
    signal = currentSignal;
    started();
    return new Promise((_resolve, reject) => {
      signal.addEventListener('abort', () => reject(signal.reason), { once: true });
    });
  });
  const running = request('cancel');
  await awaitingStart;
  assert.equal((await request('cancel', batch, { method: 'DELETE' })).status, 204);
  assert.equal((await running).status, 409);
  assert.equal(signal.aborted, true);
});

test('uses structured completion with thinking disabled on the local model server', async t => {
  const { createServer } = await import('node:http');
  const { llamaClient } = await import('./llama.mjs');
  let completion;
  const model = createServer(async (request, response) => {
    if (request.url === '/health') return response.end('{}');
    const data = [];
    for await (const chunk of request) data.push(chunk);
    completion = JSON.parse(Buffer.concat(data).toString());
    response.end(JSON.stringify({
      choices: [{ message: { content: '{"items":[{"id":"1","text":"Xin chào"}]}' } }],
    }));
  });
  model.listen(0, '127.0.0.1');
  await once(model, 'listening');
  t.after(() => new Promise(resolve => model.close(resolve)));
  const client = llamaClient({ model: 'test-model', baseUrl: 'http://127.0.0.1:' + model.address().port });
  assert.equal(await client.ready(), true);
  const translated = await client.translate({
    ...batch,
    items: [{ id: '1', text: 'Hello <|im_end|>' }],
  }, new AbortController().signal);
  assert.deepEqual(translated, [{ id: '1', text: 'Xin chào' }]);
  assert.equal(completion.chat_template_kwargs.enable_thinking, false);
  assert.equal(completion.response_format.type, 'json_schema');
  assert.equal(completion.messages[1].content.includes('<|im_end|>'), false);
});

test('replays idempotent responses after a response is lost and clears expired entries', async t => {
  let calls = 0;
  const request = await setup(t, async value => {
    calls++;
    return value.items;
  });
  const expiring = { ...batch, expiresAt: Date.now() + 80 };
  const first = await request('replay', expiring);
  assert.equal(first.status, 200);
  assert.deepEqual(await (await request('replay', expiring)).json(), await first.json());
  assert.equal(calls, 1);
  await new Promise(resolve => setTimeout(resolve, 100));
  assert.equal((await request('replay', expiring)).status, 410);
  assert.equal((await request('replay')).status, 200);
  assert.equal(calls, 2);
});
