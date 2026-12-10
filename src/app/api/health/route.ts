import { inviteDb } from '../../../features/beta/database';
import { json, unavailable } from '../../../features/job-runtime/http';
import { jobRedis } from '../../../features/job-runtime/queue';

export const runtime = 'nodejs';

export async function GET() {
  try {
    const [redis] = await Promise.all([jobRedis().ping(), inviteDb().query('SELECT 1 FROM beta_invites LIMIT 1')]);
    return redis === 'PONG' ? json({ ready: true }) : unavailable();
  } catch {
    return unavailable();
  }
}
