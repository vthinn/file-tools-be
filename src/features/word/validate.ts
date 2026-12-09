import { fromBufferPromise } from 'yauzl';
import { XMLParser, XMLValidator } from 'fast-xml-parser';
import type { OfficeOptions } from './contract';

const MAX_EXPANDED_BYTES = 80_000_000;
const MAX_XML_BYTES = 8_000_000;
const formats = {
  docx: { part: 'word/document.xml', mime: 'wordprocessingml.document', root: 'document', ns: 'wordprocessingml' },
  pptx: { part: 'ppt/presentation.xml', mime: 'presentationml.presentation', root: 'presentation', ns: 'presentationml' },
  xlsx: { part: 'xl/workbook.xml', mime: 'spreadsheetml.sheet', root: 'workbook', ns: 'spreadsheetml' },
} as const;

export class InvalidOfficeFile extends Error {}

export async function validateOfficeFile(bytes: Buffer, options: OfficeOptions) {
  const label = options.format.toUpperCase();
  try {
    await inspectPackage(bytes, options, label);
  } catch (error) {
    if (error instanceof InvalidOfficeFile) throw error;
    throw new InvalidOfficeFile(`Không đọc được gói ${label}. Tệp có thể bị hỏng hoặc được mã hóa.`);
  }
}

async function inspectPackage(bytes: Buffer, options: OfficeOptions, label: string) {
  const format = formats[options.format];
  const contentType = `application/vnd.openxmlformats-officedocument.${format.mime}.main+xml`;
  const zip = await fromBufferPromise(bytes, { lazyEntries: true, strictFileNames: true });
  const names = new Set<string>();
  let expanded = 0;
  let mainType = false;
  let mainDocument = false;
  const xmlParser = new XMLParser({
    ignoreAttributes: false,
    processEntities: false,
    removeNSPrefix: true,
  });

  try {
    if (zip.entryCount > 1000) throw new InvalidOfficeFile(`${label} có quá nhiều phần dữ liệu.`);
    for await (const entry of zip.eachEntry()) {
      const name = entry.fileName;
      const key = name.toLowerCase();
      expanded += entry.uncompressedSize;
      if (expanded > MAX_EXPANDED_BYTES) {
        throw new InvalidOfficeFile(`${label} vượt quá 80 MB sau khi giải nén.`);
      }
      if (names.has(key) || !entry.canDecodeFileData() || /vbaproject|\/activex\//i.test(name)) {
        throw new InvalidOfficeFile(`${label} chứa phần dữ liệu trùng lặp, mã hóa hoặc macro không được hỗ trợ.`);
      }
      names.add(key);
      if (name.endsWith('/')) continue;

      const inspectXml = name === '[Content_Types].xml' || name === format.part || key.endsWith('.rels');
      if (inspectXml && entry.uncompressedSize > MAX_XML_BYTES) {
        throw new InvalidOfficeFile(`Một phần XML của ${label} vượt quá 8 MB.`);
      }
      const contents: Buffer[] = [];
      for await (const chunk of await zip.openReadStreamPromise(entry)) {
        if (inspectXml) contents.push(Buffer.from(chunk));
      }
      if (!inspectXml) continue;

      const xml = new TextDecoder('utf-8', { fatal: true }).decode(Buffer.concat(contents));
      if (/<!DOCTYPE|<!ENTITY/i.test(xml) || XMLValidator.validate(xml) !== true) {
        throw new InvalidOfficeFile(`${label} chứa XML không hợp lệ hoặc khai báo XML không được hỗ trợ.`);
      }
      if (key.endsWith('.rels')) {
        if (/\bTargetMode\s*=\s*['"]External['"]/i.test(xml)) {
          const parsed = xmlParser.parse(xml);
          const relationships = [parsed.Relationships?.Relationship ?? []].flat();
          if (relationships.some((rel) => /^external$/i.test(rel['@_TargetMode'] ?? '') &&
            !String(rel['@_Type']).endsWith('/hyperlink'))) {
            throw new InvalidOfficeFile('Hãy nhúng ảnh và tài nguyên vào tài liệu trước khi chuyển đổi.');
          }
        }
      } else if (name === '[Content_Types].xml') {
        const parsed = xmlParser.parse(xml);
        const overrides = [parsed.Types?.Override ?? []].flat();
        mainType = overrides.some((part) => part['@_PartName'] === '/' + format.part &&
          part['@_ContentType'] === contentType);
      } else {
        const parsed = xmlParser.parse(xml);
        const root = parsed[format.root];
        mainDocument = Boolean(root &&
          (xml.includes(`http://schemas.openxmlformats.org/${format.ns}/2006/main`) ||
            xml.includes(`http://purl.oclc.org/ooxml/${format.ns}/main`)));
        if (options.format === 'xlsx' && mainDocument) {
          const sheets = [root.sheets?.sheet ?? []].flat();
          if (!sheets.length || sheets.length > 60 ||
              options.sheets.some((index) => !sheets[index - 1] || ['hidden', 'veryHidden'].includes(sheets[index - 1]['@_state']))) {
            throw new InvalidOfficeFile('Chọn các sheet hiển thị và dùng tối đa 60 sheet mỗi workbook.');
          }
        }
        if (options.format === 'pptx' && mainDocument && [root.sldIdLst?.sldId ?? []].flat().length > 60) {
          throw new InvalidOfficeFile('Tệp PPTX vượt quá 60 slide.');
        }
      }
    }
    if (!mainType || !mainDocument || !names.has('_rels/.rels')) {
      throw new InvalidOfficeFile(`Tệp không có cấu trúc ${label} hợp lệ.`);
    }
  } finally {
    if (zip.isOpen) zip.close();
  }
}
