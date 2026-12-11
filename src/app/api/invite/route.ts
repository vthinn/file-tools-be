import { createHash } from 'node:crypto';
import { isIP } from 'node:net';
import { redeemInvite } from '../../../features/beta/invites';
import { json, unavailable } from '../../../features/job-runtime/http';
import { jobRedis } from '../../../features/job-runtime/queue';
import { invitedSession, newSessionId, sessionCookie } from '../../../features/job-runtime/session';

export const runtime = 'nodejs';

const attempt = `
local count = redis.call('INCR', KEYS[1])
if count == 1 then redis.call('PEXPIRE', KEYS[1], 60000) end
return count
`;

async function readCode(request: Request) {
  if (!request.body || Number(request.headers.get('content-length')) > 128) return '';
  const reader = request.body.getReader();
  const decoder = new TextDecoder();
  let size = 0;
  let code = '';
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) return (code + decoder.decode()).trim();
      size += value.byteLength;
      if (size > 128) {
        await reader.cancel().catch(() => {});
        return '';
      }
      code += decoder.decode(value, { stream: true });
    }
  } finally {
    reader.releaseLock();
  }
}

export async function POST(request: Request) {
  if (request.headers.get('sec-fetch-site') === 'cross-site') {
    return json({ error: 'Hãy nhập mã mời trên trang Xưởng Tệp.', errorCode: 'INVITE_WRONG_ORIGIN' }, 403);
  }
  try {
    if (await invitedSession(request)) return json({ ready: true });
    const source = process.env.BETA_TRUST_PROXY === '1' ? request.headers.get('x-real-ip') ?? '' : '';
    const key = createHash('sha256').update(isIP(source) ? source : 'local').digest('hex');
    const attempts = Number(await jobRedis().eval(attempt, 1, `beta:attempt:${key}`));
    if (attempts > 20) {
      const response = json({ error: 'Đã vượt số lần nhập mã. Hãy thử lại sau một phút.', errorCode: 'INVITE_RATE_LIMITED' }, 429);
      response.headers.set('Retry-After', '60');
      return response;
    }
    const code = await readCode(request);
    const retryKey = request.headers.get('idempotency-key');
    if (retryKey !== null && !/^[a-f0-9]{64}$/.test(retryKey)) {
      return json({ error: 'Mã thử lại không hợp lệ.', errorCode: 'INVITE_RETRY_INVALID' }, 400);
    }
    const id = retryKey
      ? createHash('sha256').update(`beta-redeem:${code}:${retryKey}`).digest('hex')
      : newSessionId();
    const ttl = await redeemInvite(code, id);
    if (!ttl) return json({ error: 'Mã mời không hợp lệ, đã hết hạn hoặc đã hết lượt dùng.', errorCode: 'INVITE_INVALID' }, 403);
    const response = json({ ready: true });
    response.headers.set('Set-Cookie', sessionCookie(request, id, Math.floor(ttl / 1000)));
    return response;
  } catch {
    return unavailable();
  }
}
