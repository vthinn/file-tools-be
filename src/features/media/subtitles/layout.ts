export type Cue = {
  id: string;
  startMs: number;
  endMs: number;
  sourceText: string;
  translatedText?: string;
};

export type Placement = 'top' | 'bottom';

export function cleanSubtitleText(text: string) {
  return text.replace(/<\/?(?:i|b|u|s|font|span|ruby|rt)(?:\s[^<>]*)?>/gi, '')
    .replaceAll('&lt;', '<').replaceAll('&gt;', '>').replaceAll('&nbsp;', ' ')
    .replaceAll('&amp;', '&').replace(/[\p{Cc}\u202a-\u202e\u2066-\u2069\ufeff]+/gu, ' ')
    .replace(/\s+/gu, ' ').trim().normalize('NFC');
}

export function normalizeCues(cues: Cue[], durationMs: number) {
  const sorted = cues.filter(cue => Number.isFinite(cue.startMs) && Number.isFinite(cue.endMs) && cue.sourceText)
    .sort((a, b) => a.startMs - b.startMs || a.endMs - b.endMs);
  const merged: Cue[] = [];
  for (const cue of sorted) {
    const startMs = Math.max(0, Math.round(cue.startMs));
    const endMs = Math.min(durationMs, Math.round(cue.endMs));
    if (endMs <= startMs) continue;
    const last = merged.at(-1);
    if (last?.startMs === startMs) {
      if (last.sourceText !== cue.sourceText) last.sourceText += ' / ' + cue.sourceText;
      last.endMs = Math.min(last.endMs, endMs);
    } else {
      merged.push({ ...cue, startMs, endMs });
    }
  }
  return merged.map((cue, index) => ({ ...cue, endMs: Math.min(cue.endMs, merged[index + 1]?.startMs ?? durationMs) }));
}

function srtMs(value: string) {
  const [hour, minute, second, milliseconds] = value.split(/[:,.]/).map(Number);
  return ((hour * 60 + minute) * 60 + second) * 1000 + milliseconds;
}

export function readSrt(srt: string, trackId: number, offsetMs = 0): Cue[] {
  const cues: Cue[] = [];
  for (const block of srt.trim().split(/\r?\n\s*\r?\n/)) {
    const lines = block.split(/\r?\n/);
    const index = lines.findIndex(line => line.includes('-->'));
    const timed = index < 0 ? null : /^(\d+:\d{2}:\d{2}[,.]\d{3})\s+-->\s+(\d+:\d{2}:\d{2}[,.]\d{3})/.exec(lines[index]);
    if (!timed) continue;
    const sourceText = cleanSubtitleText(lines.slice(index + 1).join(' '));
    if (!sourceText) continue;
    cues.push({ id: `${trackId}-${cues.length + 1}`, startMs: srtMs(timed[1]) + offsetMs,
      endMs: srtMs(timed[2]) + offsetMs, sourceText });
  }
  return cues;
}

const wideCharacter = /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\uff00-\uffef]/u;
const words = new Intl.Segmenter('ja', { granularity: 'word' });
const graphemes = new Intl.Segmenter(undefined, { granularity: 'grapheme' });
const widthUnits = (text: string) => Array.from(graphemes.segment(text)).reduce((sum, word) =>
  sum + (wideCharacter.test(word.segment) ? 2 : 1), 0);

function splitText(text: string, count: number, width: number): string[] | null {
  if (count === 1) return widthUnits(text) <= width ? [text] : null;
  const parts = Array.from(words.segment(text));
  const size = widthUnits(text);
  let best: { cost: number; index: number } | undefined;
  for (const part of parts) {
    if (!part.index || /^\s|^\p{P}/u.test(part.segment)) continue;
    const before = text.slice(0, part.index).trimEnd();
    const used = widthUnits(before);
    if (used > width) break;
    const remaining = text.slice(part.index);
    const tailWidth = widthUnits(remaining);
    if (tailWidth > (count - 1) * width) continue;
    const cost = Math.abs(used - size / count) - (/[,.;!?、。！？]$/u.test(before) ? 4 : 0);
    if (!best || cost < best.cost) best = { cost, index: part.index };
  }
  if (!best) return null;
  const tail = splitText(text.slice(best.index), count - 1, width);
  return tail ? [text.slice(0, best.index).trimEnd(), ...tail] : null;
}

function assTime(centiseconds: number) {
  const pad = (value: number) => String(value).padStart(2, '0');
  return `${Math.floor(centiseconds / 360000)}:${pad(Math.floor(centiseconds / 6000) % 60)}:${pad(Math.floor(centiseconds / 100) % 60)}.${pad(centiseconds % 100)}`;
}

const assText = (text: string) => text.replaceAll('{', '｛').replaceAll('}', '｝').replaceAll('\\', '＼');

export function createAss(cues: Cue[], placement: Placement, displayWidth: number, displayHeight: number, bilingual: boolean) {
  const font = Math.round(Math.min(displayHeight * 0.052, displayWidth * 0.065));
  const maxWidth = Math.min(42, Math.floor(displayWidth * 0.88 / (font * 0.62)));
  const margin = Math.ceil(displayHeight * 0.052);
  const align = placement === 'top' ? 8 : 2;
  const events: string[] = [];
  for (const cue of cues) {
    const lines = bilingual ? [cue.sourceText, cue.translatedText ?? ''] : [cue.translatedText ?? cue.sourceText];
    let split: string[][] | undefined;
    const start = Math.ceil(cue.startMs / 10);
    const end = Math.floor(cue.endMs / 10);
    for (let count = Math.max(1, ...lines.map(line => Math.ceil(widthUnits(line) / maxWidth)));
      count <= Math.min(12, Math.floor((end - start) / 30)); count++) {
      const parts = lines.map(line => splitText(line, count, maxWidth));
      if (parts.every(part => part !== null)) {
        split = parts;
        break;
      }
    }
    // Very short cues can still render a single readable line if it fits.
    if (!split && end > start && lines.every(line => line && widthUnits(line) <= maxWidth)) split = lines.map(line => [line]);
    if (!split || end <= start || lines.some(line => !line)) throw new Error('LAYOUT_UNREADABLE');
    const weights = split[0].map((_, index) => Math.max(...split.map(parts => widthUnits(parts[index]))));
    const denominator = weights.reduce((sum, weight) => sum + weight, 0);
    let segmentStart = start;
    for (let index = 0; index < weights.length; index++) {
      const extra = end - start - (weights.length * 30);
      const boundary = index === weights.length - 1 ? end : start + 30 * (index + 1)
        + Math.round(extra * weights.slice(0, index + 1).reduce((sum, weight) => sum + weight, 0) / denominator);
      events.push(`Dialogue: 0,${assTime(segmentStart)},${assTime(boundary)},Subtitle,,0,0,0,,${split.map(parts => assText(parts[index])).join('\\N')}`);
      segmentStart = boundary;
    }
  }
  return [
    '[Script Info]', 'ScriptType: v4.00+', `PlayResX: ${displayWidth}`, `PlayResY: ${displayHeight}`,
    'WrapStyle: 2', 'ScaledBorderAndShadow: yes', '', '[V4+ Styles]',
    'Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding',
    `Style: Subtitle,Noto Sans CJK JP,${font},&H00FFFFFF,&H00FFFFFF,&H00202020,&HA0000000,0,0,0,0,100,100,0,0,1,${Math.max(1, Math.ceil(font * 0.055))},1,${align},${margin},${margin},${margin},1`,
    '', '[Events]', 'Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text', ...events, '',
  ].join('\n');
}
