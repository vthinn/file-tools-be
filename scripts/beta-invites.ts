import { createInvite, inviteKey, validInviteId } from '../src/features/beta/invites';
import { jobRedis } from '../src/features/job-runtime/queue';

function integer(value: string, min: number, max: number) {
  return /^\d+$/.test(value) && Number(value) >= min && Number(value) <= max;
}

async function main() {
  const [action, arg = '', hours = '', ...extra] = process.argv.slice(2);
  if (action === 'create' && integer(arg, 1, 100) && integer(hours, 1, 720) && !extra.length) {
    console.log(JSON.stringify(await createInvite(Number(arg), Number(hours)), null, 2));
    return;
  }
  if ((action === 'status' || action === 'revoke') && validInviteId(arg) && !hours && !extra.length) {
    const redis = jobRedis();
    if (action === 'revoke') {
      if (!await redis.del(inviteKey(arg))) throw new Error('Invite not found or already expired.');
      console.log(`Revoked invite ${arg} and its sessions.`);
      return;
    }
    const remaining = await redis.hget(inviteKey(arg), 'remaining');
    if (remaining === null) throw new Error('Invite not found or already expired.');
    const ttl = await redis.pttl(inviteKey(arg));
    console.log(JSON.stringify({ id: arg, remaining: Number(remaining), ttlSeconds: Math.max(0, Math.floor(ttl / 1000)) }, null, 2));
    return;
  }
  throw new Error('Usage: beta:invite -- create <uses 1–100> <hours 1–720> | status <id> | revoke <id>');
}

main().catch((error) => {
  console.error(error instanceof Error ? error.message : 'Invite command failed.');
  process.exitCode = 1;
}).finally(() => jobRedis().disconnect());
