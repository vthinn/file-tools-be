import { open, readdir, rm, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { inputArgs, mediaCommand, type InputProbe, type SubtitleFormat } from './probe';
import type { Cue, Placement } from './layout';

export async function findPlacement(source: string, format: SubtitleFormat, probe: InputProbe,
  cues: Cue[], attempt: string, signal: AbortSignal, bilingual = true): Promise<Placement | null> {
  for (const placement of ['bottom', 'top'] as const) {
    if (await safeBand(placement, source, format, probe, cues, attempt, signal, bilingual)) return placement;
  }
  return null;
}

type WordBox = { frame: number; x: number; y: number; height: number };

export function createTextOverlapDetector(bandHeight: number, placement: Placement, bilingual: boolean) {
  // Approximate the ASS line box including the vertical margin and outline,
  // within the wider outer band used for OCR.
  const edge = bandHeight * 0.18;
  const inside = bandHeight * (bilingual ? 0.91 : 0.64);
  const minY = placement === 'top' ? edge : bandHeight - inside;
  const maxY = placement === 'top' ? inside : bandHeight - edge;
  const previous = new Map<string, WordBox>();
  return (tsv: string, frameTimes: number[]) => {
    const readableLines = new Map<string, { words: number; letters: number }>();
    for (const row of tsv.split('\n')) {
      const [level, page, block, paragraph, line, , left, top, width, height, confidence, ...words] = row.split('\t');
      const frame = frameTimes[Number(page) - 1];
      if (level !== '5' || frame === undefined) continue;
      const [x, y, w, h, score] = [left, top, width, height, confidence].map(Number);
      const word = words.join(' ').normalize('NFC').toLowerCase().replace(/[^\p{L}\p{N}]/gu, '');
      const length = [...word].length;
      if (score < 72 || length < 2 || w < 9 || h < 6 || h > bandHeight * 0.6 ||
          y <= 1 || y + h >= bandHeight - 1 || y + h < minY || y > maxY) continue;

      // A readable line can be brief. A lone box needs nearby corroboration
      // because textures often produce a confident OCR word in one frame.
      if (score >= 85) {
        const key = [page, block, paragraph, line].join('/');
        const group = readableLines.get(key) ?? { words: 0, letters: 0 };
        group.words++;
        group.letters += length;
        if (group.words >= 2 && group.letters >= 7) return true;
        readableLines.set(key, group);
      }
      const match = previous.get(word);
      if (match && frame > match.frame && frame - match.frame <= 1100 &&
          Math.abs(match.x - x) <= 10 && Math.abs(match.y - y) <= 8 &&
          Math.abs(match.height - h) <= 8) return true;
      previous.set(word, { frame, x, y, height: h });
    }
    return false;
  };
}

async function safeBand(placement: Placement, source: string, format: SubtitleFormat, probe: InputProbe,
  cues: Cue[], attempt: string, signal: AbortSignal, bilingual: boolean) {
  // Crop in display orientation before downscaling. Keeping a safety margin
  // around the text also covers outlines and the two-line subtitle layout.
  const band = placement === 'top' ? '0' : 'ih-oh';
  const list = join(attempt, 'ocr-list.txt');
  const scanUntil = Math.min(probe.durationMs, cues.at(-1)!.endMs + 750);
  try {
    await mediaCommand('ffmpeg', ['-nostdin', '-hide_banner', '-loglevel', 'error', '-filter_threads', '1',
      '-copyts', '-start_at_zero', ...inputArgs(source, format), '-map', `0:${probe.video.index}`,
      '-t', String(scanUntil / 1000), '-vf', `fps=2:start_time=0,crop=iw:ih*0.21:0:${band},scale=640:-2,format=gray`,
      '-threads', '1', join(attempt, 'scan-%05d.pgm')], signal, 180_000);
    const entries = (await readdir(attempt)).filter(name => /^scan-\d+\.pgm$/.test(name)).sort();
    const frames = entries.map((name, index) => ({ path: join(attempt, name), time: index * 500 }));
    if (!frames.length) return false;
    // OCR a neighborhood around each cue to account for sample quantization
    // and frames just before or after a subtitle transition.
    let cue = 0;
    const relevant = frames.filter(({ time: position }) => {
      while (cue < cues.length && cues[cue].endMs < position - 500) cue++;
      return cue < cues.length && cues[cue].startMs <= position + 500;
    });
    if (!relevant.length || frames.length * 500 < cues.at(-1)!.endMs - 500) return false;
    const frame = await open(relevant[0].path);
    const header = Buffer.alloc(64);
    try {
      await frame.read(header, 0, header.length, 0);
    } finally {
      await frame.close();
    }
    const dimensions = /^P5\s+\d+\s+(\d+)\s+255\s/.exec(header.toString('latin1'));
    if (!dimensions) return false;
    const detect = createTextOverlapDetector(Number(dimensions[1]), placement, bilingual);
    for (let offset = 0; offset < relevant.length; offset += 24) {
      const batch = relevant.slice(offset, offset + 24);
      await writeFile(list, batch.map(frame => frame.path).join('\n') + '\n', { mode: 0o600 });
      const result = await mediaCommand('tesseract', [list, 'stdout', '-l', 'eng+vie+jpn', '--psm', '11', 'tsv'], signal, 45_000);
      if (detect(result.stdout, batch.map(frame => frame.time))) return false;
    }
    return true;
  } catch {
    signal.throwIfAborted();
    return false;
  } finally {
    const remaining = (await readdir(attempt).catch(() => [])).filter(name => /^scan-\d+\.pgm$/.test(name));
    await Promise.all([...remaining.map(name => join(attempt, name)), list].map(file => rm(file, { force: true }).catch(() => {})));
  }
}
