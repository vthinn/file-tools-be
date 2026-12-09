import { createCipheriv, createDecipheriv, randomBytes, randomUUID } from 'node:crypto';
import { link, mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import { join, resolve } from 'node:path';
import { jobRedis } from '../job-runtime/queue';
import type { PdfData } from './jobs';

const KEY_DIR = resolve(process.env.PDF_KEY_DIR ?? '.pdf-job-key');

async function key() {
  const path = join(KEY_DIR, 'key');
  try {
    const bytes = await readFile(path);
    if (bytes.length !== 32) throw new Error('PDF key invalid');
    return bytes;
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== 'ENOENT') throw error;
    await mkdir(KEY_DIR, { recursive: true, mode: 0o700 });
    const temp = join(KEY_DIR, randomUUID());
    try {
      await writeFile(temp, randomBytes(32), { flag: 'wx', mode: 0o600 });
      await link(temp, path).catch((linkError: NodeJS.ErrnoException) => {
        if (linkError.code !== 'EEXIST') throw linkError;
      });
    } finally {
      await rm(temp, { force: true });
    }
    return key();
  }
}

function redisKey(id: string) { return `pdf-password:${id}`; }

function binding(id: string, data: PdfData) {
  return Buffer.from(JSON.stringify([id, data.session, data.operation, data.expiresAt]));
}

export async function storePassword(id: string, data: PdfData, value: string) {
  const nonce = randomBytes(12);
  const cipher = createCipheriv('aes-256-gcm', await key(), nonce);
  cipher.setAAD(binding(id, data));
  const encrypted = Buffer.concat([cipher.update(value, 'utf8'), cipher.final()]);
  const payload = Buffer.concat([nonce, cipher.getAuthTag(), encrypted]).toString('base64');
  const remaining = Math.floor(Math.min(300_000, data.expiresAt - Date.now()));
  if (remaining < 1) throw new Error('PDF job expired');
  await jobRedis().set(redisKey(id), payload, 'PX', remaining);
}

export async function readPassword(id: string, data: PdfData) {
  const payload = await jobRedis().get(redisKey(id));
  if (!payload) return null;
  const bytes = Buffer.from(payload, 'base64');
  const decryptor = createDecipheriv('aes-256-gcm', await key(), bytes.subarray(0, 12));
  decryptor.setAuthTag(bytes.subarray(12, 28));
  decryptor.setAAD(binding(id, data));
  return Buffer.concat([decryptor.update(bytes.subarray(28)), decryptor.final()]).toString('utf8');
}

export function dropPassword(id: string) {
  return jobRedis().del(redisKey(id));
}
