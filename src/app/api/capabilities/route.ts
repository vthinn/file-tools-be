import { videoAudioExtractEnabled, videoTargetCompressionEnabled, videoReframeEnabled, videoEditsEnabled, videoConvertEnabled, videoMergeEnabled } from '../../../features/media/jobs';
import { editablePptxEnabled } from '../../../features/pdf-pptx/jobs';
import { scanXlsxEnabled } from '../../../features/pdf-xlsx/jobs';
import { json } from '../../../features/job-runtime/http';

export const dynamic = 'force-dynamic';

export function GET() {
  return json({ videoAudioExtract: videoAudioExtractEnabled(), videoTargetCompression: videoTargetCompressionEnabled(), videoReframe: videoReframeEnabled(), videoEdits: videoEditsEnabled(), videoMerge: videoMergeEnabled(), videoConvert: videoConvertEnabled(), pdfStrongCompression: process.env.PDF_STRONG_COMPRESSION === '1', scanXlsx: scanXlsxEnabled(), editablePptx: editablePptxEnabled() });
}
