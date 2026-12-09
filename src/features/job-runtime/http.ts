import { open } from 'node:fs/promises';
import { Readable } from 'node:stream';

export function json(body: object, status = 200) {
  return Response.json(body, { status, headers: { 'Cache-Control': 'no-store' } });
}

export function unavailable() {
  return json({ error: 'Dịch vụ xử lý tạm thời không khả dụng. Hãy thử lại.' }, 503);
}

export async function downloadFile(path: string, name: string, contentType: string) {
  const handle = await open(path);
  const stream = Readable.toWeb(handle.createReadStream()) as ReadableStream<Uint8Array>;
  return new Response(stream, {
    headers: {
      'Content-Type': contentType,
      'Content-Disposition': `attachment; filename="${name}"`,
      'X-Content-Type-Options': 'nosniff',
      'Cache-Control': 'private, no-store',
    },
  });
}
