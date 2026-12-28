import { resourceCapabilities } from '../../../features/job-runtime/pdf-resources';
import { videoAudioExtractEnabled, videoTargetCompressionEnabled, videoReframeEnabled, videoEditsEnabled, videoConvertEnabled, videoMergeEnabled } from '../../../features/media/jobs';
import { editablePptxEnabled } from '../../../features/pdf-pptx/jobs';
import { scanXlsxEnabled } from '../../../features/pdf-xlsx/jobs';
import { dailymotionDownloadsEnabled, instagramDownloadsEnabled, twitterDownloadsEnabled, vimeoDownloadsEnabled } from '../../../features/media/video-link-source';
import { tiktokDownloadsEnabled } from '../../../features/media/tiktok-link';
import { facebookLinkEnabled } from '../../../features/media/facebook-link';
import { json } from '../../../features/job-runtime/http';

import { subtitlesEnabled } from '../../../features/media/jobs';

export const dynamic = 'force-dynamic';

export function GET() {
  return json({ ...(resourceCapabilities() ? { pdfResources: resourceCapabilities() } : {}), videoSubtitles: subtitlesEnabled(), dailymotionVideo: dailymotionDownloadsEnabled(), vimeoVideo: vimeoDownloadsEnabled(), twitterVideo: twitterDownloadsEnabled(), instagramVideo: instagramDownloadsEnabled(), tiktokVideo: tiktokDownloadsEnabled(), facebookVideo: facebookLinkEnabled('video'), facebookReels: facebookLinkEnabled('reel'), facebookShare: facebookLinkEnabled('share'), videoAudioExtract: videoAudioExtractEnabled(), videoTargetCompression: videoTargetCompressionEnabled(), videoReframe: videoReframeEnabled(), videoEdits: videoEditsEnabled(), videoMerge: videoMergeEnabled(), videoConvert: videoConvertEnabled(), pdfStrongCompression: process.env.PDF_STRONG_COMPRESSION === '1', xlsxSmart: process.env.XLSX_SMART_ENABLED === '1', xlsxStructure: process.env.XLSX_SMART_ENABLED === '1' && process.env.XLSX_STRUCTURE_ENABLED === '1', xlsxData: process.env.XLSX_SMART_ENABLED === '1' && process.env.XLSX_STRUCTURE_ENABLED === '1' && process.env.XLSX_DATA_ENABLED === '1', scanXlsx: scanXlsxEnabled(), pptxSmart: editablePptxEnabled() && process.env.PPTX_SMART_ENABLED === '1', editablePptx: editablePptxEnabled() });
}
