import { Pool } from 'pg';

const state = globalThis as typeof globalThis & { inviteDb?: Pool };

export function inviteDb() {
  const { PGHOST, PGPASSWORD } = process.env;
  if (!PGHOST || !PGPASSWORD) throw new Error('PostgreSQL invite connection is not configured');
  if (!state.inviteDb) {
    state.inviteDb = new Pool({
      max: 5, connectionTimeoutMillis: 2000, statement_timeout: 4000, idle_in_transaction_session_timeout: 5000,
    });
    state.inviteDb.on('error', () => console.error('PostgreSQL invite connection failed'));
  }
  return state.inviteDb;
}

export async function closeInviteDb() {
  await state.inviteDb?.end();
  delete state.inviteDb;
}
