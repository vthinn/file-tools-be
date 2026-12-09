import { link, mkdir, readdir, rm, stat } from 'node:fs/promises';
import { join } from 'node:path';
import { JOB_TTL } from './queue';

export async function publishUpload(stage: string, input: string) {
  await link(stage, input).catch((error: NodeJS.ErrnoException) => {
    if (error.code !== 'EEXIST') throw error;
  });
  return (await stat(input)).mtimeMs + JOB_TTL;
}

export async function cleanExpiredJobs(root: string, inputName: string | string[]) {
  await mkdir(root, { recursive: true, mode: 0o700 });
  for (const entry of await readdir(root, { withFileTypes: true })) {
    if (!entry.isDirectory() || !/^[a-f0-9]{64}$/.test(entry.name)) continue;
    const dir = join(root, entry.name);
    const inputs = await Promise.all([inputName].flat().map((name) => stat(join(dir, name)).catch(() => null)));
    const info = inputs.find((value) => value) ?? await stat(dir).catch(() => null);
    if (info && info.mtimeMs + JOB_TTL <= Date.now()) await rm(dir, { recursive: true, force: true });
  }
}
