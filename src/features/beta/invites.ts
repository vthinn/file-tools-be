import { createHash, randomBytes } from 'node:crypto';
import { jobRedis } from '../job-runtime/queue';

export const inviteKey = (id: string) => `beta:invite:${id}`;
export const betaRequired = () => process.env.BETA_INVITES_REQUIRED === '1';
export const validInviteId = (id: string) => /^[a-f0-9]{16}$/.test(id);
const digest = (code: string) => createHash('sha256').update(code).digest('hex');

const redeem = `
if redis.call('HGET', KEYS[1], 'digest') ~= ARGV[1] then return 0 end
local ttl = redis.call('PTTL', KEYS[1])
local uses = tonumber(redis.call('HGET', KEYS[1], 'remaining')) or 0
if uses <= 0 or ttl < 1000 then return 0 end
redis.call('HINCRBY', KEYS[1], 'remaining', -1)
redis.call('SET', KEYS[2], ARGV[2], 'PX', ttl)
return ttl
`;

export async function createInvite(uses: number, hours: number) {
  const id = randomBytes(8).toString('hex');
  const code = `${id}.${randomBytes(24).toString('base64url')}`;
  const redis = jobRedis();
  const results = await redis.multi().hset(inviteKey(id), {
    digest: digest(code), remaining: uses,
  }).expire(inviteKey(id), hours * 3600).exec();
  if (!results || results.some(([error, result]) => error || !result)) throw new Error('Invite write failed');
  return { id, code, uses, expiresAt: new Date(Date.now() + hours * 3_600_000).toISOString() };
}

export async function redeemInvite(code: string, session: string) {
  if (!/^[a-f0-9]{16}\.[A-Za-z0-9_-]{32}$/.test(code)) return 0;
  const id = code.slice(0, 16);
  return Number(await jobRedis().eval(redeem, 2, inviteKey(id), `sessions:${session}`,
    digest(code), `invite:${id}`));
}
