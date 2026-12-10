import { createHash, randomBytes } from 'node:crypto';
import { jobRedis } from '../job-runtime/queue';
import { inviteDb } from './database';

export const betaRequired = () => process.env.BETA_INVITES_REQUIRED === '1';
export const validInviteId = (id: string) => /^[a-f0-9]{16}$/.test(id);
const digest = (code: string) => createHash('sha256').update(code).digest('hex');

export async function createInvite(uses: number, hours: number) {
  const id = randomBytes(8).toString('hex');
  const code = `${id}.${randomBytes(24).toString('base64url')}`;
  const { rows } = await inviteDb().query<{ expires_at: Date }>(`
    INSERT INTO beta_invites (id, digest, remaining, created_at, expires_at)
    VALUES ($1, $2, $3, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP + $4::int * interval '1 hour')
    RETURNING expires_at
  `, [id, digest(code), uses, hours]);
  return { id, code, uses, expiresAt: rows[0].expires_at.toISOString() };
}

export async function activeInvite(id: string) {
  const result = await inviteDb().query(`
    SELECT 1 FROM beta_invites WHERE id = $1 AND revoked_at IS NULL AND expires_at > clock_timestamp()
  `, [id]);
  return result.rowCount === 1;
}

export async function inviteStatus(id: string) {
  const { rows } = await inviteDb().query(`
    SELECT id, remaining, GREATEST(0, floor(EXTRACT(epoch FROM expires_at - clock_timestamp())))::int AS "ttlSeconds"
    FROM beta_invites WHERE id = $1 AND revoked_at IS NULL AND expires_at > clock_timestamp()
  `, [id]);
  return rows[0];
}

export async function revokeInvite(id: string) {
  const result = await inviteDb().query(`
    UPDATE beta_invites SET revoked_at = clock_timestamp()
    WHERE id = $1 AND revoked_at IS NULL AND expires_at > clock_timestamp()
  `, [id]);
  return result.rowCount === 1;
}

export async function redeemInvite(code: string, session: string) {
  if (!/^[a-f0-9]{16}\.[A-Za-z0-9_-]{32}$/.test(code)) return 0;
  const id = code.slice(0, 16);
  const db = await inviteDb().connect();
  let expiresAt: Date;
  try {
    await db.query('BEGIN');
    const { rows: [invite] } = await db.query<{ expires_at: Date }>(`
      SELECT expires_at FROM beta_invites WHERE id = $1 AND digest = $2 AND revoked_at IS NULL
      AND expires_at >= clock_timestamp() + interval '1 second' FOR UPDATE
    `, [id, digest(code)]);
    if (!invite) {
      await db.query('ROLLBACK');
      return 0;
    }
    const prior = await db.query('SELECT 1 FROM beta_redemptions WHERE invite_id = $1 AND session_id = $2', [id, session]);
    if (prior.rowCount === 0) {
      const updated = await db.query('UPDATE beta_invites SET remaining = remaining - 1 WHERE id = $1 AND remaining > 0', [id]);
      if (updated.rowCount !== 1) {
        await db.query('ROLLBACK');
        return 0;
      }
      await db.query('INSERT INTO beta_redemptions (invite_id, session_id) VALUES ($1, $2)', [id, session]);
    }
    await db.query('COMMIT');
    expiresAt = invite.expires_at;
  } catch (error) {
    await db.query('ROLLBACK').catch(() => {});
    throw error;
  } finally {
    db.release();
  }

  const ttl = expiresAt.getTime() - Date.now();
  if (ttl < 1000) return 0;
  await jobRedis().set(`sessions:${session}`, `invite:${id}`, 'PXAT', expiresAt.getTime());
  return ttl;
}
