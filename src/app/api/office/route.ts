import { json } from '../../../features/job-runtime/http';
import { createOfficeJob } from '../../../features/word/api';
export { GET } from '../word/route';

export const runtime = 'nodejs';

export function POST(request: Request) {
  const parameters = new URL(request.url).searchParams;
  const format = parameters.get('format');
  if (format === 'pptx') return createOfficeJob(request, { format });
  if (format !== 'xlsx') return json({ error: 'Chọn định dạng PPTX hoặc XLSX.' }, 400);

  const selection = parameters.get('sheets');
  const fitWidth = parameters.get('fit-width');
  if ((selection && !/^[1-9]\d?(?:,[1-9]\d?){0,59}$/.test(selection)) ||
      (fitWidth !== null && fitWidth !== '1')) {
    return json({ error: 'Thiết lập in Excel không hợp lệ.' }, 400);
  }
  const sheets = selection ? Array.from(new Set(selection.split(',').map(Number))).sort((a, b) => a - b) : [];
  return createOfficeJob(request, { format, sheets, fitWidth: fitWidth === '1' });
}
