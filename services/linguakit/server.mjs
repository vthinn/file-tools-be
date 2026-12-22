import { createHash, randomUUID, timingSafeEqual } from 'node:crypto';
import { createServer } from 'node:http';

const HOUR = 3_600_000;
const limits = { maxItems: 12, maxItemBytes: 1600, maxTextBytes: 6000, maxContextBytes: 1600 };
const pairs = ['en:vi', 'vi:en', 'ja:vi', 'ja:en'];
const MAX_BODY = 32_768;
const MAX_ENTRIES = 4096;

class HttpError extends Error {
  constructor(status, code) {
    super(code);
    this.status = status;
  }
}

function digest(value) {
  return createHash('sha256').update(value).digest();
}

function send(response, status, payload) {
  response.writeHead(status, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' });
  response.end(payload === undefined ? undefined : JSON.stringify(payload));
}

async function readBatch(request) {
  if (!/^application\/json(?:;|$)/i.test(request.headers['content-type'] ?? '')) {
    throw new HttpError(415, 'INVALID_CONTENT_TYPE');
  }
  const chunks = [];
  let bytes = 0;
  // Preserve the socket long enough to return 413 on a streaming request.
  for await (const chunk of request.iterator({ destroyOnReturn: false })) {
    bytes += chunk.length;
    if (bytes > MAX_BODY) {
      request.resume();
      throw new HttpError(413, 'BATCH_TOO_LARGE');
    }
    chunks.push(chunk);
  }
  let input;
  try {
    input = JSON.parse(Buffer.concat(chunks).toString('utf8'));
  } catch {
    throw new HttpError(400, 'INVALID_BATCH');
  }
  const { sourceLanguage, targetLanguage, items, context, style, expiresAt } = input ?? {};
  if (!pairs.includes(sourceLanguage + ':' + targetLanguage)) throw new HttpError(422, 'UNSUPPORTED_PAIR');
  const ids = new Set();
  if (!Array.isArray(items) || items.length === 0 || items.length > limits.maxItems ||
    items.some(item => {
      if (!item || typeof item.id !== 'string' || !/^[\w.-]{1,96}$/.test(item.id) || ids.has(item.id) ||
        typeof item.text !== 'string' || !item.text.trim() || Buffer.byteLength(item.text) > limits.maxItemBytes) {
        return true;
      }
      ids.add(item.id);
      return false;
    }) || items.reduce((total, item) => total + Buffer.byteLength(item.text), 0) > limits.maxTextBytes) {
    throw new HttpError(400, 'INVALID_BATCH');
  }
  if (context !== undefined &&
      (typeof context !== 'string' && (!Array.isArray(context) || context.some(item => typeof item !== 'string')) ||
      Buffer.byteLength(JSON.stringify(context)) > limits.maxContextBytes)) throw new HttpError(400, 'INVALID_CONTEXT');
  if (style !== undefined && (typeof style !== 'string' || !/^[\w-]{1,32}$/.test(style))) {
    throw new HttpError(400, 'INVALID_STYLE');
  }
  const now = Date.now();
  if (expiresAt !== undefined && (!Number.isSafeInteger(expiresAt) || expiresAt > now + HOUR)) {
    throw new HttpError(400, 'INVALID_DEADLINE');
  }
  if (expiresAt !== undefined && expiresAt <= now) throw new HttpError(410, 'TRANSLATION_EXPIRED');
  return {
    payload: { sourceLanguage, targetLanguage, style, context, items: items.map(({ id, text }) => ({ id, text })) },
    deadline: expiresAt ?? now + HOUR,
    explicitDeadline: expiresAt,
  };
}

function collect(output, expected) {
  const accepted = new Map();
  const seen = new Set();
  if (!Array.isArray(output)) return accepted;
  for (const item of output) {
    if (!item || typeof item.id !== 'string' || !expected.has(item.id)) return new Map();
    if (seen.has(item.id)) {
      accepted.delete(item.id);
      continue;
    }
    seen.add(item.id);
    if (typeof item.text === 'string' && item.text.trim() && Buffer.byteLength(item.text) <= limits.maxItemBytes * 2) {
      accepted.set(item.id, item.text.trim());
    }
  }
  return accepted;
}

async function runBatch(payload, translate, signal) {
  const output = await translate(payload, signal);
  const accepted = collect(output, new Set(payload.items.map(item => item.id)));
  const missing = payload.items.filter(item => !accepted.has(item.id));
  for (let index = 0; index < missing.length; index += 4) {
    signal.throwIfAborted();
    const items = missing.slice(index, index + 4);
    const recovered = collect(await translate({ ...payload, items }, signal), new Set(items.map(item => item.id)));
    for (const [id, text] of recovered) accepted.set(id, text);
  }
  if (accepted.size !== payload.items.length) throw new HttpError(502, 'TRANSLATION_INVALID');
  return payload.items.map(({ id }) => ({ id, text: accepted.get(id) }));
}

export function createTranslationServer({ appKeys, modelRevision, promptRevision, translate, ready }) {
  const applications = Object.entries(appKeys).map(([name, key]) => [name, digest('Bearer ' + key)]);
  const entries = new Map();
  let running = false;

  function purge(now) {
    for (const [key, entry] of entries) {
      if (entry.deadline <= now) entries.delete(key);
    }
  }
  const timer = setInterval(() => purge(Date.now()), 1000).unref();

  async function handle(request, response) {
    const credentials = digest(request.headers.authorization ?? '');
    const application = applications.find(([, key]) => timingSafeEqual(key, credentials))?.[0];
    if (request.url === '/healthz' && request.method === 'GET') {
      const available = await ready();
      return send(response, available ? 200 : 503, { ready: available });
    }
    if (!application) return send(response, 401, { errorCode: 'UNAUTHORIZED' });
    if (request.url === '/v1/capabilities' && request.method === 'GET') {
      return send(response, 200, { version: 1, ready: await ready(), modelRevision, promptRevision, pairs, limits });
    }
    if (request.url !== '/v1/translations') return send(response, 404, { errorCode: 'NOT_FOUND' });
    if (request.method !== 'POST' && request.method !== 'DELETE') {
      response.setHeader('Allow', 'POST, DELETE');
      return send(response, 405, { errorCode: 'METHOD_NOT_ALLOWED' });
    }
    const id = request.headers['idempotency-key'];
    if (typeof id !== 'string' || !/^[\w.-]{1,128}$/.test(id)) {
      throw new HttpError(400, 'INVALID_IDEMPOTENCY_KEY');
    }

    const key = JSON.stringify([application, id]);
    if (request.method === 'DELETE') {
      const existing = entries.get(key);
      if (existing) {
        existing.controller.abort(new HttpError(409, 'TRANSLATION_CANCELLED'));
        entries.delete(key);
      }
      return send(response, 204);
    }

    const { payload, deadline, explicitDeadline } = await readBatch(request);
    const fingerprint = digest(JSON.stringify([payload, explicitDeadline]));
    purge(Date.now());
    const existing = entries.get(key);
    if (existing) {
      if (!timingSafeEqual(fingerprint, existing.fingerprint)) throw new HttpError(409, 'IDEMPOTENCY_CONFLICT');
      return send(response, 200, await existing.result);
    }
    if (running || entries.size >= MAX_ENTRIES) {
      response.setHeader('Retry-After', '2');
      throw new HttpError(503, 'TRANSLATION_BUSY');
    }

    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(new HttpError(410, 'TRANSLATION_EXPIRED')), deadline - Date.now());
    running = true;
    const entry = { fingerprint, controller, deadline };
    entry.result = runBatch(payload, translate, controller.signal).then(items => {
      controller.signal.throwIfAborted();
      const warnings = items.flatMap(({ id, text }, index) => {
        const sourceNumbers = new Set(payload.items[index].text.match(/\p{Nd}+/gu));
        const targetNumbers = new Set(text.match(/\p{Nd}+/gu));
        return [...sourceNumbers].some(number => !targetNumbers.has(number))
          ? [{ id, code: 'SOURCE_NUMBER_CHANGED' }]
          : [];
      });
      return { requestId: randomUUID(), modelRevision, items, warnings };
    }).catch(error => {
      if (entries.get(key) === entry) entries.delete(key);
      if (controller.signal.aborted) throw controller.signal.reason;
      throw error;
    }).finally(() => {
      clearTimeout(timeout);
      running = false;
    });
    entries.set(key, entry);
    return send(response, 200, await entry.result);
  }

  return createServer({ requestTimeout: 30_000, headersTimeout: 10_000 }, (request, response) => {
    void handle(request, response).catch(error => {
      const status = error instanceof HttpError ? error.status : 503;
      const errorCode = error instanceof HttpError ? error.message : 'TRANSLATION_UNAVAILABLE';
      if (!response.headersSent) send(response, status, { errorCode });
      else response.destroy();
    });
  }).once('close', () => clearInterval(timer));
}
