from pdf_resource_budget import checkpoint as resource_checkpoint
"""Conservative native-table export. No OCR or type coercion is performed."""
import re
import math

import pdfplumber
from openpyxl import Workbook
from openpyxl.styles import Font
from convert import put_text, select_pages, MAX_TABLES, MAX_CELLS

NUMBER = re.compile(r'^[+−-]?\d+(?:[.,]\d+)*%?$')


def chunks(words):
    result=[]
    for word in sorted(words,key=lambda w:w['x0']):
        if not result or word['x0']-result[-1][-1]['x1'] > max(16,word['height']*1.5):
            result.append([])
        result[-1].append(word)
    return [({'x0': group[0]['x0'], 'x1':group[-1]['x1'],
              'text':' '.join(word['text'] for word in group)}) for group in result]


def borderless(page, excluded):
    words=[w for w in page.extract_words(x_tolerance=2,y_tolerance=3)
           if not any(b[0] <= (w['x0']+w['x1'])/2 <= b[2] and b[1] <= (w['top']+w['bottom'])/2 <= b[3] for b in excluded)]
    lines=[]
    for word in sorted(words,key=lambda w:(w['top'],w['x0'])):
        if not lines or abs(lines[-1][0]-word['top'])>3:lines.append([word['top'],[]])
        lines[-1][1].append(word)
    rows=[(top,chunks(ws),max(w['bottom'] for w in ws)) for top,ws in lines]
    result=[];cursor=0;rejected=0
    while cursor<len(rows):
        top,header,bottom=rows[cursor]
        if not 2<=len(header)<=25 or any(NUMBER.fullmatch(c['text']) for c in header):
            cursor+=1;continue
        data=[];last=bottom;ragged=False
        for entry in rows[cursor+1:]:
            y,cells,end=entry
            if y-last>30:
                break
            if len(cells)!=len(header) or any(abs(c['x0']-h['x0'])>5 for c,h in zip(cells,header)):
                ragged=True
                break
            data.append(entry);last=end
        if len(data)>=2:
            numeric_columns=sum(all(NUMBER.fullmatch(cells[col]['text']) for _,cells,_ in data) for col in range(len(header)))
            if numeric_columns and ragged:
                rejected+=1
            elif numeric_columns:
                result.append(((header[0]['x0'],top,max(c['x1'] for _,cells,_ in data for c in cells),last),
                               [[cell['text'] for cell in header]]+[[cell['text'] for cell in cells] for _,cells,_ in data]))
                cursor+=len(data)+1;continue
        cursor+=1
    return result,rejected


def convert_smart(source,target,page_range,structured=False):
    book=Workbook();index=book.active;index.title='Nguồn'
    index.append(['Sheet','Trang PDF','Bảng trên trang','Số hàng','Số cột'])
    for cell in index[1]:cell.font=Font(bold=True)
    index.freeze_panes='A2';index.column_dimensions['A'].width=24
    tables=skipped=cells=characters=unruled=merged=multiline=0
    with pdfplumber.open(source,unicode_norm='NFC') as pdf:
        for number in select_pages(page_range,len(pdf.pages)):
            resource_checkpoint(page=number)
            page=pdf.pages[number-1]
            try:
                candidates=[];excluded=[]
                raw=''.join(c.get('text','') for c in page.chars)
                from pdf_analysis.text_quality import assess_text
                from pdf_analysis.config import AnalysisConfig
                if not all(math.isfinite(v) for v in page.bbox) or page.width<=0 or page.height<=0:
                    raise ValueError('Khổ trang PDF không hợp lệ.')
                if assess_text(raw,AnalysisConfig()).suspect:
                    skipped+=1
                    continue
                for table in page.find_tables({'vertical_strategy':'lines','horizontal_strategy':'lines'}):
                    excluded.append(table.bbox)
                    if structured:
                        from structure import native_grid
                        try:
                            rows, spans = native_grid(page, table.cells)
                        except ValueError:
                            skipped+=1;continue
                        candidates.append((table.bbox,rows,False,spans))
                    else:
                        grid=table.rows
                        if len(grid)<2 or len(grid[0].cells)<2 or any(len(r.cells)!=len(grid[0].cells) or any(c is None for c in r.cells) for r in grid):
                            skipped+=1;continue
                        candidates.append((table.bbox,table.extract(),False,[]))
                aligned,rejected=borderless(page,excluded)
                skipped+=rejected
                candidates.extend((box,rows,True,[]) for box,rows in aligned)
                for ordinal,(_,rows,is_borderless,spans) in enumerate(sorted(candidates,key=lambda c:(c[0][1],c[0][0])),1):
                    if not any(str(v or '').strip() for row in rows for v in row):skipped+=1;continue
                    size=len(rows)*len(rows[0])
                    resource_checkpoint(cells=size)
                    characters+=sum(len(v or '') for row in rows for v in row)
                    if tables>=MAX_TABLES or cells+size>MAX_CELLS or characters>3_000_000:
                        raise ValueError('Quá nhiều bảng hoặc ô. Hãy chọn phạm vi trang nhỏ hơn.')
                    name=f'Trang {number} - Bảng {ordinal}';sheet=book.create_sheet(name)
                    for r,row in enumerate(rows,1):
                        for c,value in enumerate(row,1):put_text(sheet,r,c,value)
                    for r1,c1,r2,c2 in spans:sheet.merge_cells(start_row=r1,start_column=c1,end_row=r2,end_column=c2)
                    merged+=len(spans)
                    multiline+=sum('\n' in (value or '') for row in rows for value in row)
                    index.append([name,number,ordinal,len(rows),len(rows[0])])
                    cells+=size;tables+=1;unruled+=int(is_borderless)
            finally:page.close()
    if not tables:
        raise ValueError('Không tìm thấy bảng có cấu trúc đủ tin cậy. Hãy chọn phạm vi khác hoặc dùng OCR bảng scan.' if structured else 'Không tìm thấy bảng đủ tin cậy. Bản scan cần dùng chế độ OCR bảng scan; bảng gộp hoặc bố cục phức tạp chưa được tự động xuất.')
    resource_checkpoint()
    book.save(target)
    resource_checkpoint()
    return {'tables':tables,'skipped':skipped,'borderlessTables':unruled, **({'mergedCells':merged,'multilineCells':multiline} if structured else {})}
