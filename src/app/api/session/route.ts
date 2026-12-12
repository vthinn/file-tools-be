import { json, unavailable } from '../../../features/job-runtime/http';
import { betaRequired } from '../../../features/beta/invites';
import { invitedSession, issueSession, verifiedSession } from '../../../features/job-runtime/session';

export const runtime = 'nodejs';

export async function POST(request: Request) {
  if (request.headers.get('sec-fetch-site') === 'cross-site') {
    return json({ error: 'Không thể tạo phiên từ trang khác.', errorCode: 'SESSION_WRONG_ORIGIN' }, 403);
  }
  try {
    if (betaRequired()) {
      if (!await invitedSession(request)) return json({ error: 'Hãy nhập mã mời để mở phiên beta.', errorCode: 'INVITE_REQUIRED' }, 401);
      return json({ ready: true });
    }
    const cookie = await issueSession(request);
    const response = json({ ready: true });
    if (cookie) response.headers.set('Set-Cookie', cookie);
    return response;
  } catch {
    return unavailable();
  }
}

export async function GET(request: Request) {
  try {
    if (!await verifiedSession(request)) return json({ error: 'Phiên chưa được xác thực.' }, 401);
    return json({ ready: true });
  } catch {
    return unavailable();
  }
}
