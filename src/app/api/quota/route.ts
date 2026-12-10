import { json, unavailable } from '../../../features/job-runtime/http';
import { readSessionQuota } from '../../../features/job-runtime/quota';
import { verifiedSession } from '../../../features/job-runtime/session';

export const runtime = 'nodejs';

export async function GET(request: Request) {
  try {
    const session = await verifiedSession(request);
    if (!session) return json({ error: 'Phiên chưa được xác thực.' }, 401);
    return json(await readSessionQuota(session));
  } catch {
    return unavailable();
  }
}
