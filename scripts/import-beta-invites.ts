import { closeInviteDb, inviteDb } from '../src/features/beta/database';
import { jobRedis } from '../src/features/job-runtime/queue';

const snapshot = `
return { redis.call('HGET', KEYS[1], 'digest'), redis.call('HGET', KEYS[1], 'remaining'),
         redis.call('PEXPIRETIME', KEYS[1]) }
`;

async function main() {
  if (process.argv.slice(2).join(' ') !== '--apply') throw new Error('Usage: beta:import -- --apply');
  const redis = jobRedis();
  const db = await inviteDb().connect();
  let cursor = '0';
  let inserted = 0;
  let existing = 0;
  try {
    await db.query('BEGIN');
    do {
      const [next, keys] = await redis.scan(cursor, 'MATCH', 'beta:invite:*', 'COUNT', 100);
      cursor = next;
      for (const key of keys) {
        const [digest, remaining, expires] = await redis.eval(snapshot, 1, key) as [string | null, string | null, number];
        if (expires === -2) continue;
        const id = key.slice('beta:invite:'.length);
        if (!/^[a-f0-9]{16}$/.test(id) || typeof digest !== 'string' || !/^[a-f0-9]{64}$/.test(digest) ||
            typeof remaining !== 'string' || !/^\d{1,3}$/.test(remaining) || Number(remaining) > 100 || expires < 0) {
          throw new Error('Invalid legacy invite record');
        }
        const result = await db.query(`
          INSERT INTO beta_invites (id, digest, remaining, expires_at)
          SELECT $1, $2, $3, $4::timestamptz WHERE $4::timestamptz > clock_timestamp()
          ON CONFLICT (id) DO NOTHING
        `, [id, digest, Number(remaining), new Date(expires)]);
        if (result.rowCount) inserted++;
        else existing++;
      }
    } while (cursor !== '0');
    await db.query('COMMIT');
    console.log(JSON.stringify({ inserted, existingOrExpired: existing }));
  } catch (error) {
    await db.query('ROLLBACK').catch(() => {});
    throw error;
  } finally {
    db.release();
  }
}

main().catch(() => {
  console.error('Import failed. No partial import was committed.');
  process.exitCode = 1;
}).finally(async () => {
  jobRedis().disconnect();
  await closeInviteDb();
});
