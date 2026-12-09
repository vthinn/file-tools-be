export const MAX_PDF_BYTES = 30_000_000;

export const serverPdfTools = {
  compress: { title: 'Nén PDF', description: 'Giảm dung lượng PDF với mức nén phù hợp.', name: 'pdf-da-nen.pdf' },
  protect: { title: 'Đặt mật khẩu PDF', description: 'Bảo vệ tệp PDF bằng mật khẩu mở tệp.', name: 'pdf-da-bao-ve.pdf' },
  unlock: { title: 'Gỡ mật khẩu PDF', description: 'Dùng mật khẩu hiện tại để tạo bản PDF đã mở khóa.', name: 'pdf-da-mo-khoa.pdf' },
} as const;

export type PdfCompressionPreset = 'quality' | 'strong';

export type PdfOperation = keyof typeof serverPdfTools;

export function isPdfOperation(value: string | null): value is PdfOperation {
  return value !== null && Object.hasOwn(serverPdfTools, value);
}

export function validPassword(value: unknown): value is string {
  return typeof value === 'string' && value.trim().length > 0 &&
    !/[\r\n\0]/.test(value) && new TextEncoder().encode(value).length <= 127;
}

export type PdfStatus = {
  state: 'queued' | 'running' | 'ready' | 'failed' | 'expired';
  expiresAt: number;
  result?: { inputBytes: number; outputBytes: number };
  error?: string;
};
