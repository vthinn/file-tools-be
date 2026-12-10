import { copyFile, readFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const backend = fileURLToPath(new URL('../../', import.meta.url));
const [target, ...args] = process.argv.slice(2);
if (!target || args.some(arg => arg !== '--check') || args.length > 1) {
  throw new Error('Usage: node contracts/v1/sync-frontend.mjs <frontend-checkout> [--check]');
}
const frontend = resolve(target);
const { name } = JSON.parse(await readFile(resolve(frontend, 'package.json'), 'utf8'));
if (name !== 'file-tools-frontend') throw new Error('Expected a file-tools-frontend checkout.');

const files = [
  'src/features/word/contract.ts',
  'src/features/media/contract.ts',
  'src/features/pdf-server/contract.ts',
  'src/features/ocr/contract.ts',
  'src/features/pdf-pptx/contract.ts',
  'src/features/pdf-docx/contract.ts',
  'src/features/pdf-xlsx/contract.ts',
  'src/features/job-runtime/session-limits.ts',
];

for (const file of files) {
  const source = resolve(backend, file);
  const destination = resolve(frontend, file);
  if (args.includes('--check')) {
    const [expected, actual] = await Promise.all([readFile(source), readFile(destination)]);
    if (!expected.equals(actual)) throw new Error(`Contract changed: ${file}`);
  } else {
    await copyFile(source, destination);
  }
}
console.log('API v1 TypeScript contracts are in sync.');
