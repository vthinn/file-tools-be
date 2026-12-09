export const MAX_DOCX_BYTES = 20_000_000;

export type WordStatus = {
  state: 'queued' | 'running' | 'ready' | 'failed' | 'expired';
  expiresAt: number;
};

export const officeTools = {
  pptx: { title: 'PPTX sang PDF', description: 'Xuất các slide hiển thị theo đúng thứ tự và tỷ lệ.', href: '/pptx-to-pdf' },
  xlsx: { title: 'Excel sang PDF', description: 'Xuất bảng tính theo vùng in hoặc vừa chiều ngang.', href: '/excel-to-pdf' },
} as const;

export type OfficeFormat = 'docx' | keyof typeof officeTools;
export type OfficeOptions =
  | { format: 'docx' | 'pptx' }
  | { format: 'xlsx'; sheets: number[]; fitWidth: boolean };
