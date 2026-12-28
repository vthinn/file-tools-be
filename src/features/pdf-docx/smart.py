from pdf_resource_budget import checkpoint as resource_checkpoint
"""Editable native flow with conservative image fallback for uncertain regions."""
import io
import re
import statistics
from contextlib import closing

import pdfplumber
import pypdfium2 as pdfium
from docx import Document
from docx.shared import Inches
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from convert import clean, render, scan_text, intersects_midpoint
from pdf_analysis import analyze_page


def ordered(blocks, width):
    lines = [b for b in blocks if b[2] == 'line']
    gaps = []
    for a in lines:
        for b in lines:
            if abs(a[0]-b[0]) < 4 and b[1]-a[3]['x1'] > width*.15:
                gaps.append(((a[3]['x1']+b[1])/2,a[0]))
    if len(gaps) >= 2:
        pivot = statistics.median(g[0] for g in gaps)
        start = min(g[1] for g in gaps)
        end = max(g[1] for g in gaps)
        footer = [b for b in blocks if b[0] > end+4]
        top = [b for b in blocks if b[0] < start]
        body = [b for b in blocks if start <= b[0] <= end+4]
        if all(b[2] == 'line' and (b[3]['x1'] <= pivot or b[1] >= pivot) for b in body):
            return sorted(top)+sorted([b for b in body if b[3]['x1'] <= pivot])+sorted([b for b in body if b[1] >= pivot])+sorted(footer)
    return sorted(blocks, key=lambda b:(b[0],b[1]))


def unrepresented_vectors(page):
    # Table rules are rebuilt with their cells. Other paths may be signatures,
    # stamps or diagrams and need their source appearance preserved.
    tables = [table.bbox for table in page.find_tables()]
    if page.curves:
        return True
    for shape in page.lines + page.rects:
        if shape.get('fill') or (shape['x0'] != shape['x1'] and
                                 shape['top'] != shape['bottom'] and shape['object_type'] == 'line'):
            return True
        box = (shape['x0'], shape['top'], shape['x1'], shape['bottom'])
        if not any(a-1 <= box[0] and b-1 <= box[1] and box[2] <= c+1 and box[3] <= d+1
                   for a, b, c, d in tables):
            return True
    return False


def numbered_paragraph(document, text):
    match = re.match(r'^\s*(\d+)([.)])\s+(.*)', text)
    # Keep labels that Word's decimal numbering cannot represent exactly.
    if match[1].startswith('0') or len(match[1]) > 10 or int(match[1]) > 2_147_483_647:
        return document.add_paragraph(text, style='List Paragraph')
    paragraph = document.add_paragraph(match[3], style='List Number')
    numbering = document.part.numbering_part.element
    abstract_id = 1 + max(int(value) for value in numbering.xpath('./w:abstractNum/@w:abstractNumId'))
    abstract = OxmlElement('w:abstractNum')
    abstract.set(qn('w:abstractNumId'), str(abstract_id))
    identity = OxmlElement('w:nsid')
    identity.set(qn('w:val'), f'{abstract_id:08X}')
    abstract.append(identity)
    level = OxmlElement('w:lvl')
    level.set(qn('w:ilvl'), '0')
    for tag, value in [('start', match[1]), ('numFmt', 'decimal'), ('lvlText', '%1'+match[2])]:
        element = OxmlElement('w:'+tag)
        element.set(qn('w:val'), value)
        level.append(element)
    abstract.append(level)
    numbering.insert(0, abstract)
    number = numbering.add_num(abstract_id)
    number.add_lvlOverride(ilvl=0).add_startOverride(int(match[1]))
    properties = paragraph._p.get_or_add_pPr().get_or_add_numPr()
    properties.get_or_add_ilvl().val = 0
    properties.get_or_add_numId().val = number.numId


def convert_smart(source, target):
    doc = Document()
    scans, empty, fallback, review = [], [], [], []
    budget = 25_000_000
    with pdfplumber.open(source) as pdf, pdfium.PdfDocument(source) as raster:
        if not 1 <= len(pdf.pages) <= 15:
            raise ValueError('Chọn PDF từ 1 đến 15 trang.')
        count=len(pdf.pages)
        for index, original in enumerate(pdf.pages):
            resource_checkpoint(page=index+1)
            number=index+1
            if index: doc.add_page_break()
            crop=original.cropbox or original.bbox
            page=original.crop(crop)
            with closing(raster[index]) as rendered:
                quality=analyze_page(original).quality
                if not page.chars and not page.rotation:
                    scans.append(number)
                    scratch=Document()
                    if scan_text(rendered,scratch):
                        for paragraph in scratch.paragraphs:
                            if paragraph.text.strip():doc.add_paragraph(paragraph.text)
                    else:
                        fallback.append(number);review.append(number)
                        with render(rendered,1800) as image,io.BytesIO() as data:
                            image.save(data,format='PNG');budget-=data.tell()
                            if budget<0:raise ValueError('Image budget exceeded')
                            data.seek(0);doc.add_picture(data,width=Inches(6))
                elif quality.suspect or page.rotation or unrepresented_vectors(page) or any((im['x1']-im['x0'])*(im['bottom']-im['top']) > page.width*page.height*.8 for im in page.images):
                    fallback.append(number)
                    if quality.suspect: review.append(number)
                    with render(rendered,1800) as image, io.BytesIO() as data:
                        image.save(data,format='PNG');budget-=data.tell()
                        if budget<0:raise ValueError('Tổng ảnh trong Word vượt 25 MB.')
                        data.seek(0);doc.add_picture(data,width=Inches(6))
                elif not page.chars:
                    scans.append(number)
                    if not scan_text(rendered,doc):empty.append(number)
                else:
                    tables=[];boxes=[];image_blocks=[]
                    for im in page.images:
                        box=(im['x0'],im['top'],im['x1'],im['bottom'])
                        image_blocks.append((box[1],box[0],'image',box));boxes.append(box)
                    for table in page.find_tables():
                        rows=table.extract()
                        if len(rows)>=2 and len(rows[0])>=2:
                            if any(c is None for row in table.rows for c in row.cells):
                                box=table.bbox
                                image_blocks.append((box[1],box[0],'image',box));boxes.append(box)
                                continue
                            if len(rows)*len(rows[0])>800:raise ValueError('Bảng quá lớn.')
                            tables.append((table.bbox[1],table.bbox[0],'table',rows));boxes.append(table.bbox)
                    lines=page.filter(lambda o:o['object_type']!='char' or not intersects_midpoint(o,boxes)).extract_text_lines()
                    # Split physical lines at column gutters before ordering.
                    split=[]
                    for line in lines:
                        chars=sorted(line['chars'],key=lambda c:c['x0']);groups=[[]]
                        for char in chars:
                            if groups[-1] and char['x0']-groups[-1][-1]['x1']>page.width*.15:groups.append([])
                            groups[-1].append(char)
                        for group in groups:
                            if not group:continue
                            from pdfplumber.utils import extract_text
                            text=extract_text(group).strip()
                            split.append((line['top'],group[0]['x0'],'line',{'text':text,'chars':group,'x1':group[-1]['x1']}))
                    sizes=sorted({round(c['size'],1) for c in page.chars if c['size']>0},reverse=True)
                    body=statistics.median(c['size'] for c in page.chars)
                    tiers=[size for size in sizes if size>=body*1.2][:3]
                    last_body=None
                    for _,_,kind,value in ordered(tables+image_blocks+split,page.width):
                        if kind=='table':
                            resource_checkpoint(cells=len(value)*len(value[0]))
                            last_body=None
                            table=doc.add_table(rows=len(value),cols=len(value[0]),style='Table Grid')
                            for r,row in enumerate(value):
                                for c,text in enumerate(row):table.cell(r,c).text=clean(text)
                        elif kind=='image':
                            last_body=None
                            if number not in fallback:fallback.append(number)
                            x0,y0,x1,y1=crop
                            with render(rendered,1800) as image:
                                sx,sy=image.width/(x1-x0),image.height/(y1-y0)
                                bounds=(max(0,round((value[0]-x0)*sx)),max(0,round((value[1]-y0)*sy)),min(image.width,round((value[2]-x0)*sx)),min(image.height,round((value[3]-y0)*sy)))
                                if bounds[2]>bounds[0] and bounds[3]>bounds[1]:
                                    with image.crop(bounds) as clip,io.BytesIO() as data:
                                        clip.save(data,format='PNG');budget-=data.tell()
                                        if budget<0:raise ValueError('Image budget exceeded')
                                        data.seek(0);doc.add_picture(data,width=Inches(min(6,(value[2]-value[0])/72)))
                        else:
                            text=clean(value['text']);size=statistics.median(c['size'] for c in value['chars'])
                            if not text:continue
                            if tiers and size>=min(tiers):
                                last_body=None
                                doc.add_heading(text,level=min(3,1+min(range(len(tiers)),key=lambda n:abs(tiers[n]-size))))
                            elif re.match(r'^\s*[•●\-]\s+',text):
                                last_body=None
                                doc.add_paragraph(re.sub(r'^\s*[•●\-]\s+','',text),style='List Bullet')
                            elif re.match(r'^\s*\d+[.)]\s+',text):
                                last_body=None
                                numbered_paragraph(doc, text)
                            else:
                                left=min(c['x0'] for c in value['chars']);top=min(c['top'] for c in value['chars']);bottom=max(c['bottom'] for c in value['chars'])
                                if last_body and abs(left-last_body[1])<12 and 0<=top-last_body[2]<=size*.8:
                                    paragraph=last_body[0];paragraph.add_run(' '+text)
                                else:paragraph=doc.add_paragraph(text)
                                last_body=(paragraph,left,bottom)
            original.close()
    if len(empty)==count:raise ValueError('Không tìm thấy chữ rõ trên bản scan.')
    resource_checkpoint()
    doc.save(target)
    resource_checkpoint()
    return {'pages':count,'scanPages':scans,'emptyPages':empty,'fallbackPages':fallback,'reviewPages':review}
