import { json } from '../../../features/job-runtime/http';

export const dynamic = 'force-dynamic';

export function GET() {
  return json({ pdfStrongCompression: process.env.PDF_STRONG_COMPRESSION === '1' });
}
