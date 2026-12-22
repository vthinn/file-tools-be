import { createHash } from 'node:crypto';
import { readFile, rename, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import { cleanSubtitleText, type Cue } from './layout';
import { SubtitleProcessingError } from './probe';
import type { Choices, DowngradeMode, QualityRequest } from './state';

type Item = { id: string; text: string };
const digest = (value: object) => createHash('sha256').update(JSON.stringify(value)).digest('hex');

function numericTokens(text: string) {
  return (text.replaceAll('−', '-').match(/[+-]?\p{Nd}+(?:[.,]\p{Nd}+)*/gu) ?? []).sort();
}

function itemsFrom(data: unknown, expected: Item[]) {
  if (!Array.isArray(data) || data.length !== expected.length) return null;
  const keys = new Set(expected.map(item => item.id));
  const output = new Map<string, string>();
  for (const item of data) {
    if (typeof item?.id !== 'string' || !keys.delete(item.id) || typeof item?.text !== 'string') return null;
    const text = cleanSubtitleText(item.text);
    if (!text || text.length > 1600) return null;
    output.set(item.id, text);
  }
  for (const item of expected) {
    const translated = output.get(item.id)!;
    const sourceNumbers = numericTokens(item.text);
    const translatedNumbers = numericTokens(translated);
    if (sourceNumbers.length !== translatedNumbers.length ||
        sourceNumbers.some((number, index) => number !== translatedNumbers[index])) return null;
  }
  return output;
}

export async function translateSubtitles(cues: Cue[], sourceLanguage: string, targetLanguage: 'en' | 'vi', directory: string,
  scratch: string, expiresAt: number, identity: string, signal: AbortSignal, progress: (percent: number) => Promise<void>) {
  const url = process.env.SUBTITLE_TRANSLATION_URL;
  const secret = process.env.SUBTITLE_TRANSLATION_KEY;
  if (!url || !secret) throw new SubtitleProcessingError('TRANSLATION_UNAVAILABLE', true);
  const auth = { authorization: `Bearer ${secret}` };
  const get = async (path: string, options: RequestInit = {}) => {
    try {
      const requestSignal = AbortSignal.any([signal, AbortSignal.timeout(Math.max(1, Math.min(expiresAt - Date.now(), 120_000)))]);
      return await fetch(new URL(path, url), { ...options, signal: requestSignal, redirect: 'error' });
    } catch {
      signal.throwIfAborted();
      throw new SubtitleProcessingError('TRANSLATION_UNAVAILABLE', true);
    }
  };
  const capabilities = await get('/v1/capabilities', { headers: auth });
  const configuration = capabilities.ok ? await capabilities.json().catch(() => null) : null;
  if (typeof configuration?.modelRevision !== 'string' || configuration.ready === false) {
    throw new SubtitleProcessingError('TRANSLATION_UNAVAILABLE', true);
  }
  const modelRevision: string = configuration.modelRevision;
  const promptRevision: string | undefined = configuration.promptRevision;
  const result: Cue[] = [];
  // Bounded batches. Retain nearby context as read-only text.
  let index = 0;
  while (index < cues.length) {
    signal.throwIfAborted();
    let limit = index;
    let size = 0;
    while (limit < cues.length && limit < index + 8) {
      const bytes = Buffer.byteLength(cues[limit].sourceText);
      if (bytes > 1600 || size + bytes > 5000) break;
      size += bytes;
      limit++;
    }
    if (limit === index) throw new SubtitleProcessingError('LAYOUT_UNREADABLE');
    const batch = cues.slice(index, limit);
    const items = batch.map(cue => ({ id: cue.id, text: cue.sourceText }));
    const context = [cues[index - 1], cues[limit]].filter(Boolean).map(cue => cue.sourceText).join('\n').slice(0, 400);
    const send = async (data: Item[], recovery = false) => {
      const request = { sourceLanguage, targetLanguage, items: data, context, style: 'subtitle', expiresAt };
      const key = digest({ identity, modelRevision, promptRevision, schema: 1, request, recovery });
      const filename = `translation-${key}.json`;
      const destination = join(directory, filename);
      const cached = await readFile(destination, 'utf8').then(text => itemsFrom(JSON.parse(text), data)).catch(() => null);
      if (cached) return cached;
      let reply: Response;
      try {
        const payload = JSON.stringify(request);
        for (let retry = 0; ; retry++) {
          reply = await get('/v1/translations', {
            method: 'POST', headers: { ...auth, 'content-type': 'application/json', 'idempotency-key': key },
            body: payload,
          });
          if (reply.status !== 503 || retry >= 15) break;
          const busy = await reply.clone().json().catch(() => null);
          if (busy?.errorCode !== 'TRANSLATION_BUSY') break;
          await reply.body?.cancel();
          await delay(2000, undefined, { signal });
        }
      } catch (error) {
        if (signal.aborted) {
          await fetch(new URL('/v1/translations', url), {
            method: 'DELETE', headers: { ...auth, 'idempotency-key': key },
            signal: AbortSignal.timeout(1500), redirect: 'error',
          }).catch(() => {});
        }
        throw error;
      }
      if (reply.status === 429 || reply.status >= 500 && reply.status !== 502) throw new SubtitleProcessingError('TRANSLATION_UNAVAILABLE', true);
      const body = reply.ok ? await reply.json().catch(() => null) : null;
      const checked = body?.modelRevision === modelRevision ? itemsFrom(body.items, data) : null;
      if (checked) {
        const temporary = join(scratch, filename);
        await writeFile(temporary, JSON.stringify([...checked].map(([id, text]) => ({ id, text }))), { mode: 0o600 });
        signal.throwIfAborted();
        await rename(temporary, destination);
      }
      return checked;
    };
    let translated = await send(items);
    if (!translated) {
      translated = new Map();
      for (const item of items) {
        const retry = await send([item], true);
        const text = retry?.get(item.id);
        if (!text) throw new SubtitleProcessingError('TRANSLATION_INVALID');
        translated.set(item.id, text);
      }
    }
    result.push(...batch.map(cue => ({ ...cue, translatedText: translated!.get(cue.id)! })));
    index = limit;
    await progress(50 + Math.floor(25 * index / cues.length));
  }
  return result;
}

export class SubtitleTranslationPending extends Error {
  constructor(readonly delayMs: number) { super('Subtitle translation pending'); }
}

type RemoteReference = { key: string; id?: string; polls?: number; renderReserveMs?: number };
const warningCodes = new Set(['CONTEXT_ANALYSIS_UNAVAILABLE', 'SEMANTIC_UNCERTAINTY']);
const remoteFilename = 'linguakit-job.json';

async function readRemote(directory: string): Promise<RemoteReference | null> {
  try {
    const parsed = JSON.parse(await readFile(join(directory, remoteFilename), 'utf8'));
    if (!/^[a-f0-9]{64}$/.test(parsed?.key) ||
        (parsed.id !== undefined && (typeof parsed.id !== 'string' || !/^[a-zA-Z0-9_-]{1,128}$/.test(parsed.id)))) {
      throw new SubtitleProcessingError('TRANSLATION_INVALID');
    }
    return parsed;
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'ENOENT') return null;
    throw error;
  }
}

export async function cancelSubtitleTranslation(directory: string) {
  const reference = await readRemote(directory);
  if (!reference) return;
  const result = await requestRemote(reference.id ? '/v1/jobs/' + reference.id : '/v1/jobs', undefined, {
    method: 'DELETE', headers: { 'idempotency-key': reference.key },
  });
  if (![202, 404, 410].includes(result.status)) throw new SubtitleProcessingError('TRANSLATION_UNAVAILABLE', true);
}

async function requestRemote(path: string, signal?: AbortSignal, options: RequestInit = {}) {
  const url = process.env.SUBTITLE_TRANSLATION_URL;
  const secret = process.env.SUBTITLE_TRANSLATION_KEY;
  if (!url || !secret) throw new SubtitleProcessingError('TRANSLATION_UNAVAILABLE', true);
  const timeout = AbortSignal.timeout(10_000);
  try {
    const response = await fetch(new URL(path, url), {
      ...options,
      headers: { authorization: 'Bearer ' + secret, ...options.headers },
      redirect: 'error', signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
    });
    const body = await response.json().catch(() => null);
    return { status: response.status, body };
  } catch {
    signal?.throwIfAborted();
    throw new SubtitleProcessingError('TRANSLATION_UNAVAILABLE', true);
  }
}

export async function translateSubtitlesAsync(cues: Cue[], sourceLanguage: string, targetLanguage: 'en' | 'vi',
  directory: string, scratch: string, expiresAt: number, identity: string, signal: AbortSignal,
  progress: (percent: number) => Promise<void>, style: 'subtitle' | 'lyrics', choice?: Choices['translationChoice']) {
  const items = cues.map(cue => ({ id: cue.id, text: cue.sourceText }));
  let reference = await readRemote(directory);
  const reserve = reference ? reference.renderReserveMs ?? 0 : Number(process.env.SUBTITLE_RENDER_RESERVE_MS ?? 0);
  if (!Number.isSafeInteger(reserve) || reserve < 0 || reserve > 900_000) {
    throw new SubtitleProcessingError('TRANSLATION_UNAVAILABLE');
  }
  const input = { sourceLanguage, targetLanguage, style, quality: 'high', items, expiresAt,
    ...(reserve ? { renderReserveMs: reserve } : {}) };
  const key = digest({ identity, input });
  const resultName = 'linguakit-result-' + key + '.json';
  function completed(data: { items?: unknown; warnings?: unknown; quality?: unknown }) {
    const translated = itemsFrom(data.items, items);
    if (!translated) return null;
    const warnings = Array.isArray(data.warnings)
      ? [...new Set(data.warnings.filter((code): code is string => typeof code === 'string' && warningCodes.has(code)))] : [];
    const quality = typeof data.quality === 'string' && ['high', 'balanced', 'fast'].includes(data.quality) ? data.quality : undefined;
    return { cues: cues.map(cue => ({ ...cue, translatedText: translated.get(cue.id)! })), warnings, quality };
  }
  const cached = await readFile(join(directory, resultName), 'utf8')
    .then(text => completed(JSON.parse(text))).catch(() => null);
  if (cached) return cached;

  async function save(name: string, value: unknown) {
    const temporary = join(scratch, name);
    await writeFile(temporary, JSON.stringify(value), { mode: 0o600 });
    signal.throwIfAborted();
    await rename(temporary, join(directory, name));
  }

  if (reference && reference.key !== key) throw new SubtitleProcessingError('TRANSLATION_INVALID');
  if (!reference) {
    reference = { key, renderReserveMs: reserve };
    await save(remoteFilename, reference);
  }
  if (!reference.id) {
    const { status, body } = await requestRemote('/v1/jobs', signal, {
      method: 'POST', headers: { 'content-type': 'application/json', 'idempotency-key': key },
      body: JSON.stringify(input),
    });
    if (status === 413) throw new SubtitleProcessingError('LAYOUT_UNREADABLE');
    if (status !== 202 || typeof body?.id !== 'string' || !/^[a-zA-Z0-9_-]{1,128}$/.test(body.id)) {
      throw new SubtitleProcessingError('TRANSLATION_UNAVAILABLE', status >= 500);
    }
    reference.id = body.id;
    await save(remoteFilename, reference);
  }

  const path = '/v1/jobs/' + reference.id;
  const { status, body } = await requestRemote(path, signal);
  if (status !== 200) throw new SubtitleProcessingError('TRANSLATION_UNAVAILABLE', status >= 500);
  async function pending(reset = false): Promise<never> {
    const polls = reset ? 0 : Math.min(4, (Number.isSafeInteger(reference!.polls) ? reference!.polls ?? 0 : 0) + 1);
    await save(remoteFilename, { ...reference, polls });
    throw new SubtitleTranslationPending(2000 + polls * 2000);
  }
  if (body?.state === 'queued' || body?.state === 'running') {
    const done = Number(body.progress?.done);
    if (Number.isFinite(done) && done >= 0 && done <= items.length) {
      await progress(50 + Math.floor(24 * done / items.length));
    }
    return pending();
  }
  if (body?.state === 'needs_input') {
    const allowed: DowngradeMode[] = body.quality === 'high' ? ['balanced', 'fast'] : body.quality === 'balanced' ? ['fast'] : [];
    const supplied: unknown[] = Array.isArray(body.input?.options) ? body.input.options : [];
    const options = allowed.filter(mode => supplied.includes(mode));
    if (body.input?.reason !== 'TRANSLATION_DEADLINE' || !Number.isSafeInteger(body.revision) || body.revision < 0) {
      throw new SubtitleProcessingError('TRANSLATION_INVALID');
    }
    if (!options.length) return { reasonCode: 'TRANSLATION_DEADLINE' } as const;
    if (!choice || choice.revision !== body.revision) {
      const input: QualityRequest = { kind: 'quality_mode', reason: 'TRANSLATION_DEADLINE', remoteRevision: body.revision, options };
      return { input };
    }
    if (!options.includes(choice.quality)) return { reasonCode: 'TRANSLATION_DEADLINE' } as const;
    const resumed = await requestRemote(path + '/resume', signal, {
      method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ revision: choice.revision, quality: choice.quality }),
    });
    if (resumed.status === 409) return pending();
    if (resumed.status !== 202) throw new SubtitleProcessingError('TRANSLATION_UNAVAILABLE', resumed.status >= 500);
    return pending(true);
  }
  if (body?.state === 'failed' && body.errorCode === 'TRANSLATION_DEADLINE') return { reasonCode: 'TRANSLATION_DEADLINE' } as const;
  if (body?.state !== 'ready') throw new SubtitleProcessingError('TRANSLATION_INVALID');
  const result = await requestRemote(path + '/result', signal);
  if (result.status >= 500) throw new SubtitleProcessingError('TRANSLATION_UNAVAILABLE', true);
  if (result.status !== 200) throw new SubtitleProcessingError('TRANSLATION_INVALID');
  const payload = { items: result.body?.items, quality: body.quality, warnings: Array.isArray(result.body?.warnings)
    ? result.body.warnings.map((warning: { code?: unknown }) => warning?.code) : [] };
  const outcome = completed(payload);
  if (!outcome) throw new SubtitleProcessingError('TRANSLATION_INVALID');
  await save(resultName, payload);
  await requestRemote(path, undefined, { method: 'DELETE' }).catch(() => {});
  return outcome;
}
