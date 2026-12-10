import busboy from 'busboy';
import { createWriteStream } from 'node:fs';
import { stat } from 'node:fs/promises';
import { join } from 'node:path';
import { Readable, Transform } from 'node:stream';
import { pipeline } from 'node:stream/promises';
import { MAX_MERGE_CLIPS, MAX_VIDEO_BYTES } from './contract';
import { mergeClipName } from './jobs';

export class MergeUploadError extends Error {
  constructor(message: string, readonly status = 400) { super(message); }
}

export async function saveMergeClips(request: Request, stage: string, signal: AbortSignal) {
  const message = 'Chọn từ 2 đến 5 clip MP4 có dữ liệu.';
  const controller = new AbortController();
  const combined = AbortSignal.any([signal, controller.signal]);
  let parser;
  try {
    parser = busboy({
      headers: { 'content-type': request.headers.get('content-type') ?? '' },
      limits: { files: MAX_MERGE_CLIPS, fields: 0, parts: MAX_MERGE_CLIPS + 1 },
    });
  } catch {
    throw new MergeUploadError(message);
  }
  let invalid: Error | undefined;
  const fail = (error: Error) => {
    invalid ??= error;
    controller.abort();
  };
  const uploads: Promise<void>[] = [];
  for (const event of ['filesLimit', 'fieldsLimit', 'partsLimit']) {
    parser.on(event, () => fail(new MergeUploadError(message)));
  }
  parser.on('file', (field, stream, { filename }) => {
    if (field !== 'files' || !/\.mp4$/i.test(filename ?? '')) {
      stream.resume();
      fail(new MergeUploadError(message));
      return;
    }
    const path = join(stage, mergeClipName(uploads.length));
    uploads.push(pipeline(stream, createWriteStream(path, { mode: 0o600, flags: 'wx' }), { signal: combined })
      .catch(fail));
  });
  let bytes = 0;
  const limit = new Transform({
    transform(chunk: Buffer, _encoding, callback) {
      bytes += chunk.length;
      if (bytes > MAX_VIDEO_BYTES + 128 * 1024) callback(new MergeUploadError('Tổng video vượt giới hạn 250 MB.', 413));
      else callback(null, chunk);
    },
  });
  combined.throwIfAborted();
  try {
    await pipeline(Readable.fromWeb(request.body! as unknown as import('node:stream/web').ReadableStream<Uint8Array>),
      limit, parser, { signal: combined });
  } catch (error) {
    controller.abort();
    await Promise.all(uploads);
    if (signal.aborted) signal.throwIfAborted();
    throw invalid ?? (error instanceof MergeUploadError ? error : new MergeUploadError('Upload multipart không hợp lệ.'));
  }
  await Promise.all(uploads);
  if (invalid) throw invalid;
  const sizes = await Promise.all(uploads.map((_, index) => stat(join(stage, mergeClipName(index)))));
  if (sizes.length < 2 || sizes.some(file => file.size < 12)) throw new MergeUploadError(message);
  if (sizes.reduce((total, file) => total + file.size, 0) > MAX_VIDEO_BYTES) {
    throw new MergeUploadError('Tổng video vượt giới hạn 250 MB.', 413);
  }
  return sizes.length;
}
