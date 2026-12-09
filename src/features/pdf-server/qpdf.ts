import { execFile } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { copyFile, mkdtemp, rm, stat, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import type { PdfCompressionPreset, PdfOperation } from './contract';

export const pdfErrors = {
  invalid: 'PDF bị hỏng hoặc có cấu trúc qpdf không thể xử lý an toàn.',
  pages: 'Công cụ hỗ trợ PDF có từ 1 đến 100 trang.',
  encrypted: 'PDF đang được mã hóa. Hãy gỡ mật khẩu trước khi thực hiện thao tác này.',
  clear: 'Tệp chưa được mã hóa hoặc mở được mà không cần mật khẩu.',
  password: 'Mật khẩu PDF không đúng. Hãy kiểm tra và thử lại.',
  signature: 'PDF có trường chữ ký số. Hãy dùng bản gốc chưa ký.',
  strong: 'Không thể nén mạnh PDF này. Hãy thử mức Giữ chất lượng.',
  secret: 'Mật khẩu tạm thời đã hết hạn. Hãy gửi lại tệp và mật khẩu.',
} as const;

export class PdfInputError extends Error {}

type QpdfOptions = Record<string, unknown>;

async function execute(directory: string, options: QpdfOptions, deadline: number, accepted = [0]) {
  const timeout = deadline - Date.now();
  if (timeout < 1) throw new Error('qpdf deadline exceeded');
  const params = join(directory, 'job.json');
  await writeFile(params, JSON.stringify(options), { mode: 0o600, flag: 'wx' });
  try {
    return await new Promise<{ code: number; stdout: string }>((resolve, reject) => {
      execFile('qpdf', [`--job-json-file=${params}`], { timeout, killSignal: 'SIGKILL', maxBuffer: 1_000_000 },
        (error, stdout) => {
          const code = error ? error.code : 0;
          if (typeof code === 'number' && accepted.includes(code)) resolve({ code, stdout });
          else if (code === 2 || code === 3) reject(new PdfInputError(pdfErrors.invalid));
          else reject(new Error('qpdf process failed'));
        });
    });
  } finally {
    await rm(params, { force: true });
  }
}

async function downsample(input: string, output: string, deadline: number) {
  const timeout = deadline - Date.now();
  if (timeout < 1 || process.env.PDF_STRONG_COMPRESSION !== '1') throw new PdfInputError(pdfErrors.strong);
  await new Promise<void>((resolve, reject) => {
    const script = 'src/features/pdf-server/compress_images.py';
    execFile('python3', [script, input, output], {
      timeout, killSignal: 'SIGKILL', maxBuffer: 1_000_000,
    }, (error) => {
      if (error) reject(new PdfInputError(pdfErrors.strong));
      else resolve();
    });
  });
}

export async function convertPdf(
  operation: PdfOperation, input: string, output: string, expiresAt: number,
  password?: string, preset: PdfCompressionPreset = 'quality',
) {
  // Parameters that contain a password live only in a private temporary directory.
  const directory = await mkdtemp(join(tmpdir(), 'qpdf-'));
  const deadline = Math.min(expiresAt, Date.now() + 60_000);
  const run = (options: QpdfOptions, accepted?: number[]) => execute(directory, options, deadline, accepted);
  try {
    const needs = await run({ inputFile: input, requiresPassword: '' }, [0, 2, 3]);
    if (operation === 'unlock') {
      if (needs.code !== 0) throw new PdfInputError(pdfErrors.clear);
      const supplied = await run({ inputFile: input, password, requiresPassword: '' }, [0, 3]);
      if (supplied.code !== 3) throw new PdfInputError(pdfErrors.password);
    } else if (needs.code !== 2) {
      throw new PdfInputError(pdfErrors.encrypted);
    }

    const source = { inputFile: input, ...(operation === 'unlock' ? { password } : {}) };
    const pages = Number((await run({ ...source, showNpages: '' })).stdout.trim());
    if (!Number.isSafeInteger(pages) || pages < 1 || pages > 100) throw new PdfInputError(pdfErrors.pages);

    const inspected = await run({ ...source, json: '2', jsonKey: ['acroform'] });
    const { acroform } = JSON.parse(inspected.stdout);
    if (acroform?.fields?.some((field: { fieldtype?: string }) => field.fieldtype === '/Sig')) {
      throw new PdfInputError(pdfErrors.signature);
    }

    if (operation === 'compress') {
      if (preset === 'strong') {
        await run({ ...source, check: '' });
        await downsample(input, output, deadline);
      } else {
        await run({
          ...source, outputFile: output, objectStreams: 'generate',
          compressStreams: 'y', recompressFlate: '', compressionLevel: '9',
        });
      }
      if ((await stat(output)).size >= (await stat(input)).size) await copyFile(input, output);
    } else if (operation === 'protect') {
      await run({
        ...source, outputFile: output,
        encrypt: { userPassword: password, ownerPassword: randomBytes(24).toString('hex'), '256bit': {} },
      });
    } else {
      await run({ ...source, outputFile: output, decrypt: '' });
    }

    const result = { inputFile: output, ...(operation === 'protect' ? { password } : {}) };
    await run({ ...result, check: '' });
    if (Number((await run({ ...result, showNpages: '' })).stdout.trim()) !== pages) {
      throw new PdfInputError(pdfErrors.invalid);
    }
    const encrypted = await run({ inputFile: output, requiresPassword: '' }, [0, 2, 3]);
    if (encrypted.code !== (operation === 'protect' ? 0 : 2)) throw new PdfInputError(pdfErrors.invalid);
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
}
