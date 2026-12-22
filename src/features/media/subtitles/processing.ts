import { createHash } from 'node:crypto';
import { mkdir, readFile, rename, rm, stat, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { cleanSubtitleText, normalizeCues, readSrt, type Cue, type Placement } from './layout';
import { findPlacement } from './placement';
import { inputArgs, inspectSubtitleVideo, mediaCommand, SubtitleProcessingError, track, type InputProbe, type Stream, type SubtitleFormat } from './probe';
import type { ChoiceRequest, Choices } from './state';
import { renderSubtitles, verifySubtitleVideo } from './render';
import { translateSubtitles, translateSubtitlesAsync } from './translate';

export { SubtitleProcessingError } from './probe';
export type Input = ChoiceRequest;
type SourceKind = 'text' | 'speech';
type Metadata = {
  sourceKind?: SourceKind;
  sourceLanguage?: string;
  noticeCode?: 'IMAGE_TRACK_USING_SPEECH' | 'SPEECH_SOURCE';
  translationWarnings?: string[];
  translationQuality?: string;
};

export type SubtitleProcessingContext = {
  source: string;
  format: SubtitleFormat;
  targetLanguage: 'vi' | 'en';
  musicVideo?: boolean;
  translationMode?: 'legacy' | 'async';
  dir: string;
  attempt: string;
  expiresAt: number;
  signal: AbortSignal;
  choices: Choices;
  progress: (progress: object) => Promise<void>;
};
type Outcome = Metadata & ({ input: Input } | { reasonCode: string } | { file: string; inputBytes: number; outputBytes: number });

const pairs = new Set(['en:vi', 'vi:en', 'ja:vi', 'ja:en']);
const sttRevision = 'auto-audio-v1-faster-whisper-small-536b0662742c02347bc0e980a01041f333bce120';
const duration = (context: SubtitleProcessingContext) => Math.max(1, context.expiresAt - Date.now());

async function analyze(context: SubtitleProcessingContext, mode: 'transcribe' | 'identify', input: string): Promise<unknown> {
  const script = join(process.cwd(), 'src', 'features', 'media', 'subtitles', 'python', 'analyze.py');
  const command = process.env.SUBTITLE_PYTHON ?? 'python3';
  const args = [script, mode, input];
  if (mode === 'transcribe') {
    args.push(context.musicVideo ? 'music' : 'auto', context.choices.sourceLanguage ?? 'auto');
  }
  const { stdout } = await mediaCommand(command, args, context.signal,
    Math.min(duration(context), mode === 'identify' ? 60_000 : 900_000));
  return JSON.parse(stdout);
}

function detectedLanguage(data: unknown) {
  const language = (data as { language?: unknown })?.language;
  return typeof language === 'string' && /^[a-z]{2}$/.test(language) ? language : undefined;
}

type SpeechSegment = { startMs: number; endMs: number; text: string };
type Transcript = { language: string | null; audioMode: 'speech' | 'lyrics'; segments: SpeechSegment[] };

function validTranscript(data: unknown): data is Transcript {
  const value = data as Partial<Transcript> | null;
  return !!value && (value.audioMode === 'speech' || value.audioMode === 'lyrics') && (value.language === null || !!detectedLanguage(value)) && Array.isArray(value.segments) &&
    value.segments.length <= 5000 && value.segments.every(segment => segment && Number.isSafeInteger(segment.startMs) &&
      Number.isSafeInteger(segment.endMs) && segment.startMs >= 0 && segment.endMs > segment.startMs &&
      typeof segment.text === 'string' && segment.text.length <= 1600);
}

async function transcribe(context: SubtitleProcessingContext, audio: Stream, checkpoints: string, identity: string) {
  const cache = join(checkpoints, `speech-${identity.slice(0, 24)}-${audio.index}.json`);
  const cached: unknown = await readFile(cache, 'utf8').then(JSON.parse).catch(() => null);
  if (validTranscript(cached)) return cached;
  const path = join(context.attempt, 'speech.wav');
  try {
    await mediaCommand('ffmpeg', ['-nostdin', '-v', 'error', '-copyts', '-start_at_zero', ...inputArgs(context.source, context.format),
      '-map', `0:${audio.index}`, '-af', 'aresample=16000:async=1:first_pts=0', '-t', '600', '-ac', '1',
      '-c:a', 'pcm_s16le', '-n', path], context.signal, Math.min(duration(context), 180_000));
    const transcript = await analyze(context, 'transcribe', path);
    if (!validTranscript(transcript)) throw new Error('Invalid transcript');
    const temporary = join(context.attempt, 'transcript.json');
    await writeFile(temporary, JSON.stringify(transcript), { mode: 0o600 });
    context.signal.throwIfAborted();
    await rename(temporary, cache);
    return transcript;
  } catch {
    context.signal.throwIfAborted();
    throw new SubtitleProcessingError('STT_FAILED', true);
  } finally {
    await rm(path, { force: true }).catch(() => {});
  }
}

async function extractText(context: SubtitleProcessingContext, selected: Stream) {
  try {
    const { stdout } = await mediaCommand('ffmpeg', ['-nostdin', '-v', 'error', '-copyts', '-start_at_zero',
      ...inputArgs(context.source, context.format), '-map', `0:${selected.index}`, '-c:s', 'srt', '-f', 'srt', 'pipe:1'],
    context.signal, Math.min(duration(context), 90_000));
    return readSrt(stdout, selected.index);
  } catch {
    context.signal.throwIfAborted();
    throw new SubtitleProcessingError('UNSUPPORTED_CODEC');
  }
}

async function identifyText(context: SubtitleProcessingContext, cues: Cue[]) {
  const path = join(context.attempt, 'language.txt');
  const width = Math.min(12, Math.max(1, Math.ceil(cues.length / 3)));
  const middle = Math.max(0, Math.floor((cues.length - width) / 2));
  const sample = [...new Set([...cues.slice(0, width), ...cues.slice(middle, middle + width), ...cues.slice(-width)])]
    .map(item => item.sourceText).join(' ').slice(0, 12_000);
  try {
    await writeFile(path, sample, { mode: 0o600 });
    return detectedLanguage(await analyze(context, 'identify', path));
  } catch {
    context.signal.throwIfAborted();
    throw new SubtitleProcessingError('LANGUAGE_DETECTION_FAILED', true);
  } finally {
    await rm(path, { force: true }).catch(() => {});
  }
}

function selectTracks(probe: InputProbe, choices: SubtitleProcessingContext['choices']) {
  const subtitle = probe.text.length === 1 ? probe.text[0] : probe.text.find(item => item.index === choices.subtitleTrackId);
  const audio = probe.audio.length === 1 ? probe.audio[0] : probe.audio.find(item => item.index === choices.audioTrackId);
  const subtitleTracks = probe.text.length > 1 && !subtitle ? probe.text.map(track) : undefined;
  const audioTracks = probe.audio.length > 1 && !audio ? probe.audio.map(track) : undefined;
  const input: Input | undefined = subtitleTracks || audioTracks ? { kind: 'tracks', subtitleTracks, audioTracks } : undefined;
  return { subtitle, audio, input };
}

export async function processSubtitles(context: SubtitleProcessingContext): Promise<Outcome> {
  const { source, format, attempt, targetLanguage, signal, expiresAt, choices } = context;
  const update = (stage: string, percent?: number, metadata: Metadata = {}) =>
    context.progress({ stage, progress: percent, ...metadata });

  await update('probe', 0);
  const probe = await inspectSubtitleVideo(source, format, signal);
  if (!probe.text.length && probe.unrecognizedSubtitle) throw new SubtitleProcessingError('UNSUPPORTED_CODEC');
  if (probe.hasAudio && !probe.audio.length) throw new SubtitleProcessingError('UNSUPPORTED_CODEC');
  const sourceKind: SourceKind = probe.text.length > 0 ? 'text' : 'speech';
  const metadata: Metadata = { sourceKind };
  if (sourceKind === 'speech') metadata.noticeCode = probe.hasImages ? 'IMAGE_TRACK_USING_SPEECH' : 'SPEECH_SOURCE';
  const { subtitle, audio, input } = selectTracks(probe, choices);
  if (input) {
    await update('probe', 5, metadata);
    return { input, ...metadata };
  }
  if (!subtitle && !audio) return { reasonCode: 'NO_AUDIO', ...metadata };
  if (!subtitle && context.musicVideo) {
    const language = choices.sourceLanguage;
    if (!language) return { input: { kind: 'source_language' }, ...metadata };
    if (language !== targetLanguage && !pairs.has(`${language}:${targetLanguage}`)) {
      return { reasonCode: 'UNSUPPORTED_PAIR', ...metadata, sourceLanguage: language };
    }
  }

  const file = await stat(source);
  const checkpoints = join(context.dir, 'checkpoints');
  await mkdir(checkpoints, { recursive: true, mode: 0o700 });
  const identity = createHash('sha256').update(JSON.stringify([context.dir, format, file.size, file.mtimeMs, sttRevision, [context.musicVideo ? 'music' : 'auto', choices.sourceLanguage]])).digest('hex');
  type Prepared = { cues: Cue[]; placement: Placement; sourceLanguage: string; style: 'subtitle' | 'lyrics' };
  async function prepare(): Promise<Prepared | (Metadata & ({ input: Input } | { reasonCode: string }))> {
    let rawCues: Cue[];
    let sourceLanguage = choices.sourceLanguage;
    let style: Prepared['style'] = 'subtitle';
    if (subtitle) {
      await update('extract', 5, metadata);
      rawCues = await extractText(context, subtitle);
    } else {
      await update('transcribe', 15, metadata);
      const speech = await transcribe(context, audio!, checkpoints, identity);
      if (speech.audioMode === 'lyrics') style = 'lyrics';
      sourceLanguage ??= speech.language ?? undefined;
      rawCues = speech.segments.map((segment, index) => ({ id: `${audio!.index}-${index + 1}`, startMs: segment.startMs,
        endMs: segment.endMs, sourceText: cleanSubtitleText(segment.text) }));
    }
    const cues = normalizeCues(rawCues, probe.durationMs);
    if (!cues.length) return { reasonCode: subtitle ? 'NO_USABLE_TEXT' : 'NO_SPEECH', ...metadata };
    if (!sourceLanguage && subtitle) {
      await update('detect_language', 15, metadata);
      sourceLanguage = await identifyText(context, cues);
    }
    if (!sourceLanguage) return { input: { kind: 'source_language' }, ...metadata };
    metadata.sourceLanguage = sourceLanguage;
    if (subtitle && sourceLanguage === targetLanguage) return { reasonCode: 'ALREADY_TARGET', ...metadata };
    if (sourceLanguage !== targetLanguage && !pairs.has(`${sourceLanguage}:${targetLanguage}`)) return { reasonCode: 'UNSUPPORTED_PAIR', ...metadata };

    await update('placement', 40, metadata);
    const placement = await findPlacement(source, format, probe, cues, attempt, signal, !!subtitle);
    if (!placement) return { reasonCode: 'NO_SAFE_POSITION', ...metadata };
    return { cues, placement, sourceLanguage, style };
  }
  const key = createHash('sha256').update(JSON.stringify([identity, subtitle?.index, audio?.index, choices.sourceLanguage, targetLanguage, 1])).digest('hex');
  const checkpointName = 'prepared-' + key + '.json';
  const prepared = context.translationMode === 'async'
    ? await readFile(join(checkpoints, checkpointName), 'utf8').then(text => {
      const value = JSON.parse(text) as Prepared;
      if (!value || (value.style !== 'subtitle' && value.style !== 'lyrics') || (value.placement !== 'top' && value.placement !== 'bottom') ||
          !/^[a-z]{2}$/.test(value.sourceLanguage) || !Array.isArray(value.cues) || !value.cues.length ||
          !value.cues.every(cue => cue && typeof cue.id === 'string' && typeof cue.sourceText === 'string' &&
            Number.isSafeInteger(cue.startMs) && Number.isSafeInteger(cue.endMs) &&
            cue.startMs >= 0 && cue.endMs > cue.startMs && cue.endMs <= probe.durationMs)) {
        throw new SubtitleProcessingError('TRANSLATION_INVALID');
      }
      return value;
    }).catch(error => {
      if ((error as NodeJS.ErrnoException)?.code === 'ENOENT') return null;
      throw error;
    }) : null;
  const state = prepared ?? await prepare();
  if (!('cues' in state)) return state;
  let { cues } = state;
  const { placement, sourceLanguage } = state;
  metadata.sourceLanguage = sourceLanguage;
  if (sourceLanguage !== targetLanguage) {
    await update('translate', 50, metadata);
    const translationIdentity = `${identity}-${sourceKind}-${subtitle?.index ?? audio?.index}`;
    const translationProgress = (percent: number) => update('translate', percent, metadata);
    if (context.translationMode === 'async') {
      if (!prepared) {
        const temporary = join(attempt, checkpointName);
        await writeFile(temporary, JSON.stringify(state), { mode: 0o600 });
        signal.throwIfAborted();
        await rename(temporary, join(checkpoints, checkpointName));
      }
      const translated = await translateSubtitlesAsync(cues, sourceLanguage, targetLanguage, checkpoints, attempt, expiresAt,
        translationIdentity, signal, translationProgress, state.style, choices.translationChoice);
      if ('input' in translated || 'reasonCode' in translated) return { ...translated, ...metadata };
      cues = translated.cues;
      metadata.translationWarnings = translated.warnings;
      metadata.translationQuality = translated.quality;
    } else {
      cues = await translateSubtitles(cues, sourceLanguage, targetLanguage, checkpoints, attempt, expiresAt,
        translationIdentity, signal, translationProgress);
    }
    const detected = await identifyText(context, cues.map(cue => ({ ...cue, sourceText: cue.translatedText ?? '' })));
    if (detected && detected !== targetLanguage) throw new SubtitleProcessingError('TRANSLATION_INVALID');
  }
  await update('layout', 75, metadata);
  await update('render', 80, metadata);
  let lastSent = 80;
  let updates = Promise.resolve();
  const output = await renderSubtitles(source, format, probe, audio, cues, attempt, placement, !!subtitle, signal, percent => {
    if (percent <= lastSent) return;
    lastSent = percent;
    updates = updates.then(() => update('render', percent, metadata)).catch(() => {});
  });
  await updates;
  await update('verify', 97, metadata);
  await verifySubtitleVideo(output, probe, audio, signal);
  await rm(join(attempt, 'captions.ass'), { force: true });
  return { file: output, inputBytes: file.size, outputBytes: (await stat(output)).size, ...metadata };
}
