import { json, unavailable } from '../../../features/job-runtime/http';
import { jobRedis } from '../../../features/job-runtime/queue';

export const runtime = 'nodejs';

export async function GET() {
  try {
    return await jobRedis().ping() === 'PONG' ? json({ ready: true }) : unavailable();
  } catch {
    return unavailable();
  }
}
