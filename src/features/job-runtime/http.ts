import { open } from 'node:fs/promises';
import { Readable } from 'node:stream';

const httpErrorCodes: Partial<Record<number, string>> = {
  400: 'BAD_REQUEST', 401: 'SESSION_REQUIRED', 403: 'FORBIDDEN',
  404: 'NOT_FOUND', 409: 'CONFLICT', 408: 'UPLOAD_TIMEOUT',
  410: 'EXPIRED', 413: 'PAYLOAD_TOO_LARGE', 422: 'INVALID_FILE',
  429: 'RATE_LIMITED', 500: 'SERVICE_UNAVAILABLE', 503: 'SERVICE_UNAVAILABLE',
};

export function json(body: object, status = 200) {
  const fallback = 'state' in body && body.state === 'failed' ? 'JOB_FAILED' : httpErrorCodes[status];
  const payload = fallback && 'error' in body && !('errorCode' in body)
    ? { ...body, errorCode: fallback }
    : body;
  return Response.json(payload, { status, headers: { 'Cache-Control': 'no-store' } });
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
