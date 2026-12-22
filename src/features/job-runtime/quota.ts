import { json } from './http';
import { jobRedis, JOB_TTL } from './queue';
import { SESSION_ACTIVE_LIMIT, SESSION_HOURLY_LIMIT } from './session-limits';
import { wordQueue } from '../word/jobs';
import { mediaQueue, findMediaJob } from '../media/jobs';
import { pdfQueue } from '../pdf-server/jobs';

import { ocrQueue } from '../ocr/jobs';

import { editablePptxQueue, pptxQueue } from '../pdf-pptx/jobs';

import { docxQueue } from '../pdf-docx/jobs';

import { scanXlsxQueue, xlsxQueue } from '../pdf-xlsx/jobs';

const queues = { word: wordQueue, video: mediaQueue, pdf: pdfQueue, ocr: ocrQueue, pptx: pptxQueue, editpptx: editablePptxQueue, docx: docxQueue, xlsx: xlsxQueue, scanxlsx: scanXlsxQueue };

const HOUR = 60 * 60 * 1000;
const UPLOAD_TIMEOUT_MS = 5 * 60_000;

const reserve = `
local now = tonumber(ARGV[1])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now)
redis.call('ZREMRANGEBYSCORE', KEYS[2], '-inf', now)
if redis.call('ZSCORE', KEYS[1], ARGV[2]) then
  if ARGV[7] == 'published' then return 0 end
  return -1
end
local existingHourly = redis.call('ZSCORE', KEYS[2], ARGV[2])
if existingHourly and ARGV[7] == '' then return -1 end
if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[3]) then return -2 end
if not existingHourly and redis.call('ZCARD', KEYS[2]) >= tonumber(ARGV[4]) then
  return tonumber(redis.call('ZRANGE', KEYS[2], 0, 0, 'WITHSCORES')[2]) - now
end
redis.call('ZADD', KEYS[1], now + tonumber(ARGV[5]), ARGV[2])
if not existingHourly then redis.call('ZADD', KEYS[2], now + tonumber(ARGV[6]), ARGV[2]) end
redis.call('PEXPIRE', KEYS[1], ARGV[5])
redis.call('PEXPIRE', KEYS[2], ARGV[6])
return 0
`;

function activeKey(session: string) { return `quota:${session}:active`; }
function hourlyKey(session: string) { return `quota:${session}:hourly`; }

export function releaseUpload(session: string, member: string) {
  return jobRedis().zrem(activeKey(session), member);
}

export function uploadSignal(request: Request) {
  return AbortSignal.any([request.signal, AbortSignal.timeout(UPLOAD_TIMEOUT_MS)]);
}

async function reconcile(session: string) {
  const now = Date.now();
  const active = await jobRedis().zrangebyscore(activeKey(session), now, '+inf', 'WITHSCORES');
  const checks: Promise<void>[] = [];
  for (let i = 0; i < active.length; i += 2) {
    checks.push(reconcileMember(session, active[i], Number(active[i + 1]), now));
  }
  await Promise.all(checks);
}

async function reconcileMember(session: string, member: string, deadline: number, now: number) {
  const [kind, id] = member.split(':');
  if (!Object.hasOwn(queues, kind)) return;
  const queue = queues[kind as keyof typeof queues]();
  const job = kind === 'video' ? await findMediaJob(id) : await queue.getJob(id);
  if (!job) {
    // Do not release an upload in progress. Reclaim the slot if its request
    // vanished without queuing a job, after the upload timeout and grace.
    if (deadline - JOB_TTL + 30_000 <= now) await releaseUpload(session, member);
    return;
  }
  if (job.data.session !== session) return;
  const state = await job.getState();
  if (state === 'completed' || state === 'failed' || now >= job.data.expiresAt) {
    await releaseUpload(session, member);
  }
}

export async function reserveUpload(session: string, member: string, recovery?: 'retry' | 'published') {
  await reconcile(session);
  return Number(await jobRedis().eval(reserve, 2, activeKey(session), hourlyKey(session),
    Date.now(), member, SESSION_ACTIVE_LIMIT, SESSION_HOURLY_LIMIT, JOB_TTL + UPLOAD_TIMEOUT_MS, HOUR, recovery ?? ''));
}

export function quotaResponse(result: number) {
  if (result === -1) return json({ error: 'Yêu cầu này đang được tiếp nhận. Hãy thử lại sau.' }, 409);
  if (result === -2) {
    return json({ error: `Phiên này đã có ${SESSION_ACTIVE_LIMIT} job đang tải lên, chờ hoặc chạy. Hãy đợi một job kết thúc.`, errorCode: 'QUOTA_ACTIVE_LIMIT', errorParams: { limit: SESSION_ACTIVE_LIMIT } }, 429);
  }
  const response = json({ error: `Phiên này đã dùng ${SESSION_HOURLY_LIMIT} lượt gửi trong một giờ. Hãy thử lại sau.`, errorCode: 'QUOTA_HOURLY_LIMIT', errorParams: { limit: SESSION_HOURLY_LIMIT } }, 429);
  response.headers.set('Retry-After', String(Math.ceil(result / 1000)));
  return response;
}

export async function readSessionQuota(session: string) {
  await reconcile(session);
  const now = Date.now();
  const redis = jobRedis();
  const [activeUsed, hourlyUsed] = await Promise.all([
    redis.zcount(activeKey(session), '(' + now, '+inf'),
    redis.zcount(hourlyKey(session), '(' + now, '+inf'),
  ]);
  return {
    activeUsed,
    activeLimit: SESSION_ACTIVE_LIMIT,
    hourlyRemaining: Math.max(0, SESSION_HOURLY_LIMIT - hourlyUsed),
    hourlyLimit: SESSION_HOURLY_LIMIT,
  };
}
