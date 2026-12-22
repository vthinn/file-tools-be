import { jobRedis } from '../../job-runtime/queue';
import type { MediaResult } from '../jobs';

type Track = { id: number; language?: string; title?: string; default?: boolean };
export type DowngradeMode = 'balanced' | 'fast';
export type QualityRequest = { kind: 'quality_mode'; reason: 'TRANSLATION_DEADLINE'; options: DowngradeMode[]; remoteRevision: number };
export type ChoiceRequest = { kind: 'tracks'; audioTracks?: Track[]; subtitleTracks?: Track[] } | { kind: 'source_language' } | QualityRequest;
export type Choices = { audioTrackId?: number; subtitleTrackId?: number; sourceLanguage?: string; translationChoice?: { quality: DowngradeMode; revision: number } };
export type SubtitleState = {
  revision: number;
  choices: Choices;
  input?: ChoiceRequest;
  answer?: Choices;
  cancelled?: boolean;
  outcome?: MediaResult;
};

export function parseChoice(input: ChoiceRequest, body: Record<string, unknown>): Choices | null {
  const keys = Object.keys(body).filter(key => key !== 'revision');
  if (input.kind === 'source_language') {
    const language = body.sourceLanguage;
    return keys.length === 1 && typeof language === 'string' && ['vi', 'en', 'ja', 'other'].includes(language)
      ? { sourceLanguage: language } : null;
  }
  if (input.kind === 'quality_mode') {
    const quality = body.quality;
    return keys.length === 1 && (quality === 'balanced' || quality === 'fast') && input.options.includes(quality)
      ? { translationChoice: { quality, revision: input.remoteRevision } } : null;
  }
  const result: Choices = {};
  for (const [key, tracks] of [['audioTrackId', input.audioTracks], ['subtitleTrackId', input.subtitleTracks]] as const) {
    if (!tracks?.length) {
      if (Object.hasOwn(body, key)) return null;
      continue;
    }
    const selected = tracks.find(track => track.id === body[key]);
    if (!selected) return null;
    result[key] = selected.id;
  }
  return keys.length === Object.keys(result).length && keys.length > 0 ? result : null;
}

const updateState = `
if ARGV[7] ~= '' and redis.call('GET', KEYS[3]) ~= ARGV[7] then return 0 end
local existing = redis.call('GET', KEYS[1]) or ''
if existing ~= ARGV[1] then return 0 end
redis.call('SET', KEYS[1], ARGV[2], 'PXAT', ARGV[3])
if ARGV[4] == 'wake' then
  redis.call('ZADD', KEYS[2], ARGV[5], ARGV[6])
else
  redis.call('ZREM', KEYS[2], ARGV[6])
end
return 1
`;

export const subtitleWakeups = 'video-subtitles:wakeups';
const stateKey = (id: string) => `video-subtitles:state:${id}`;

export async function subtitleState(id: string) {
  const raw = await jobRedis().get(stateKey(id)) ?? '';
  return { raw, value: raw ? JSON.parse(raw) as SubtitleState : { revision: 0, choices: {} } as SubtitleState };
}

export async function saveSubtitleState(id: string, expiresAt: number, raw: string, value: SubtitleState, wake = false, lease?: { key: string; token: string }) {
  if (Date.now() >= expiresAt) return false;
  return Number(await jobRedis().eval(updateState, 3, stateKey(id), subtitleWakeups, lease?.key ?? stateKey(id),
    raw, JSON.stringify(value), expiresAt, wake ? 'wake' : '', expiresAt, id, lease?.token ?? '')) === 1;
}
