import { createInvite, inviteStatus, revokeInvite, validInviteId } from '../src/features/beta/invites';
import { closeInviteDb } from '../src/features/beta/database';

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
    if (action === 'revoke') {
      if (!await revokeInvite(arg)) throw new Error('Invite not found or already expired.');
      console.log(`Revoked invite ${arg} and its sessions.`);
      return;
    }
    const status = await inviteStatus(arg);
    if (!status) throw new Error('Invite not found or already expired.');
    console.log(JSON.stringify(status, null, 2));
    return;
  }
  throw new Error('Usage: beta:invite -- create <uses 1–100> <hours 1–720> | status <id> | revoke <id>');
}

main().catch((error) => {
  console.error(error instanceof Error ? error.message : 'Invite command failed.');
  process.exitCode = 1;
}).finally(closeInviteDb);
