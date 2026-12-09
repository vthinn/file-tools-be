import { randomBytes } from 'node:crypto';
import { betaRequired, inviteKey, validInviteId } from '../beta/invites';
import { jobRedis } from './queue';

const COOKIE = 'xuong_tep_session';
const SESSION_SECONDS = 24 * 60 * 60;

export function sessionId(request: Request) {
  const cookie = request.headers.get('cookie')?.split(';')
    .map((part) => part.trim())
    .find((part) => part.startsWith(`${COOKIE}=`));
  const id = cookie?.slice(COOKIE.length + 1);
  return id && /^[a-f0-9]{64}$/.test(id) ? id : null;
}

export async function invitedSession(request: Request) {
  const id = sessionId(request);
  if (!id) return null;
  const invitation = await jobRedis().get(`sessions:${id}`);
  const invite = invitation?.startsWith('invite:') ? invitation.slice(7) : '';
  return validInviteId(invite) && await jobRedis().exists(inviteKey(invite)) ? id : null;
}

export async function verifiedSession(request: Request) {
  if (betaRequired()) return invitedSession(request);
  const id = sessionId(request);
  return id && await jobRedis().exists(`sessions:${id}`) ? id : null;
}

export function newSessionId() {
  return randomBytes(32).toString('hex');
}

export function sessionCookie(request: Request, id: string, seconds: number) {
  const secure = process.env.BETA_SECURE_COOKIE === '1' || new URL(request.url).protocol === 'https:';
  return `${COOKIE}=${id}; Max-Age=${seconds}; HttpOnly; SameSite=Lax; Path=/${secure ? '; Secure' : ''}`;
}

export async function issueSession(request: Request) {
  if (await verifiedSession(request)) return null;
  if (betaRequired()) return null;
  const id = newSessionId();
  await jobRedis().set(`sessions:${id}`, '1', 'EX', SESSION_SECONDS);
  return sessionCookie(request, id, SESSION_SECONDS);
}

export async function ownsJob(request: Request, job: { data: { session?: string } }) {
  if (betaRequired()) return Boolean(job.data.session && job.data.session === await invitedSession(request));
  // Local jobs from before the quota rollout still have their original download token.
  return !job.data.session || job.data.session === sessionId(request);
}
