from pdf_resource_budget import checkpoint as resource_checkpoint
"""Conservative continuation and Vietnamese column typing, opt-in data-v1 only."""
from dataclasses import dataclass,field
from decimal import Decimal,InvalidOperation
from datetime import datetime
import math,re,unicodedata
from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import PatternFill
from convert import put_text,select_pages,MAX_TABLES,MAX_CELLS


def norm(value):
    return ' '.join(''.join(c for c in unicodedata.normalize('NFD',str(value or '').lower().replace('đ','d')) if unicodedata.category(c)!='Mn').split())

CONTINUED=re.compile(r'\s+(?:[-–—:]\s*(?:tiep(?: theo)?|continued|cont\.?)|\((?:tiep(?: theo)?|continued|cont\.?)\))\s*$',re.I)
IDENTIFIER=re.compile(r'\b(ma|code|id|dien thoai|phone|tax|tai khoan|account|so ho so|so chung tu)\b')
TOTAL=re.compile(r'^(tong(?: cong)?|cong|total|grand total|subtotal)(?:\b|:)')

@dataclass
class Table:
    page:int
    ordinal:int
    rows:list
    spans:list
    edges:list
    title:str=''
    continued:bool=False
    reliable:bool=True
    borderless:bool=False
    confidence:dict=field(default_factory=dict)
    provenance:list=field(default_factory=list)
    pages:list=field(default_factory=list)
    header:int=0
    name:str=''


HEADER_LABELS=set('mã|mã hồ sơ|mã số thuế|điện thoại|nội dung|diễn giải|số tiền|giá trị|ngày|tỷ lệ|số lượng|đơn giá|stt|code|item|amount|price|date|rate|description|value|detail|chi tiết|công việc|hạng mục|tên hàng|ngày tháng|ngày lập'.split('|'))
HEADER_LABELS={norm(v) for v in HEADER_LABELS}

def header_depth(table):
    def labels(row):
        filled=[norm(v) for v in row if v]
        return bool(filled) and all(v in HEADER_LABELS for v in filled)
    if not table.rows or not labels(table.rows[0]):return 0
    top_spans=[s for s in table.spans if s[0]==1]
    depth=max([s[2] for s in top_spans]+[1])
    if depth==1 and any(s[1]<s[3] for s in top_spans) and len(table.rows)>1 and labels(table.rows[1]):depth=2
    if depth>5 or depth>=len(table.rows) or not all(labels(row) for row in table.rows[:depth]):return 0
    # Without structural evidence, a run of label-like text cannot identify a header/data boundary.
    if labels(table.rows[depth]):return 0
    return depth


def column_types(rows,depth):
    result={}
    for col in range(len(rows[0])):
        label=' '.join(norm(row[col]) for row in rows[:depth])
        if IDENTIFIER.search(label):continue
        kind='date' if re.search(r'\b(ngay|date)\b',label) else 'percent' if re.search(r'(ty le|phan tram|rate|percent|%)',label) else 'number' if re.search(r'(so tien|don gia|gia tri|so luong|amount|price|value|quantity|balance|tong)',label) else None
        values=[row[col] for row in rows[depth:] if row[col]]
        if kind and values and all(parse_value(v,kind) is not None for v in values):result[col]=kind
    return result


def parse_value(text,kind):
    if not isinstance(text,str) or not text or text!=text.strip() or '\n' in text or text.startswith(('=','+','@')):return None
    if kind=='date':
        if not re.fullmatch(r'\d{2}/\d{2}/\d{4}',text):return None
        try:
            value=datetime.strptime(text,'%d/%m/%Y')
            return (value,'dd/mm/yyyy') if value.year>=1900 else None
        except ValueError:return None
    raw=text
    if kind=='percent':
        if not raw.endswith('%'):return None
        raw=raw[:-1]
    if not re.fullmatch(r'-?(?:0|[1-9]\d*|[1-9]\d{0,2}(?:\.\d{3})+)(?:,\d+)?',raw):return None
    digits=raw.lstrip('-').replace('.','').replace(',','')
    if len(digits)>15:return None
    try:value=Decimal(raw.replace('.','').replace(',','.'))
    except InvalidOperation:return None
    if kind=='percent':value/=100
    if not value.is_finite():return None
    # Excel stores binary64; 15 significant decimal digits is its documented precision budget.
    decimals=len(raw.split(',')[1]) if ',' in raw else 0
    number=int(value) if value==value.to_integral() else float(value)
    if not math.isfinite(number):return None
    return number,('0'+('.'+'0'*decimals if decimals else '')+'%' if kind=='percent' else '#,##0'+('.'+'0'*decimals if decimals else ''))


def same_types(a,b,depth):
    # Compare lexical roles across every corresponding nonblank column; do not infer around OCR errors.
    def shape(t,col):
        values=[str(row[col]) for row in t.rows[depth:] if row[col]]
        def role(v):
            if re.fullmatch(r'\d{2}/\d{2}/\d{4}',v):return 'date'
            if parse_value(v,'percent') is not None:return 'percent'
            if re.fullmatch(r'-?\d[\d.,]*',v):return 'number'
            return 'text'
        return {role(v) for v in values}
    return all(not shape(a,c) or not shape(b,c) or shape(a,c)==shape(b,c) for c in range(len(a.rows[0])))


def may_join(a,b):
    depth=a.header
    if not a.reliable or not b.reliable or b.page!=a.pages[-1]+1 or not b.continued or not a.title or a.title!=b.title:return False
    if depth<1 or depth!=header_depth(b) or a.rows[:depth]!=b.rows[:depth]:return False
    for table in (a,b):
        if len(table.edges)!=len(table.rows[0])+1 or not all(math.isfinite(v) for v in table.edges) or any(x>=y for x,y in zip(table.edges,table.edges[1:])):return False
    if any(abs(x-y)>.005 for x,y in zip(a.edges,b.edges)):return False
    last=next((row for row in reversed(a.rows) if any(row)),[])
    if any(TOTAL.search(norm(v)) for v in last):return False
    if sorted(s for s in a.spans if s[2]<=depth)!=sorted(s for s in b.spans if s[2]<=depth):return False
    if any(r1<=depth<r2 for r1,_,r2,_ in a.spans+b.spans):return False
    return same_types(a,b,depth)


def validate_spans(t):
    occupied=set();rows=len(t.rows);cols=len(t.rows[0])
    if any(len(row)!=cols for row in t.rows):raise ValueError('Inconsistent table width')
    for r1,c1,r2,c2 in t.spans:
        if not all(isinstance(v,int) for v in (r1,c1,r2,c2)) or not (1<=r1<=r2<=rows and 1<=c1<=c2<=cols):raise ValueError('Invalid merged cell')
        for r in range(r1,r2+1):
            for c in range(c1,c2+1):
                if (r,c) in occupied:raise ValueError('Overlapping merged cells')
                occupied.add((r,c))
                if (r,c)!=(r1,c1) and t.rows[r-1][c-1]:raise ValueError('Covered cell contains text')


def export_tables(tables,target,skipped=0,scan=False):
    groups=[];joined=removed=0
    for t in tables:
        if not t.rows or len(t.rows)<2 or not any(v for row in t.rows for v in row):skipped+=1;continue
        t.rows=[[str(v or '') for v in row] for row in t.rows]
        validate_spans(t)
        t.header=header_depth(t);t.pages=[t.page]
        t.provenance=[(t.page,r+1) for r in range(len(t.rows))]
        t.name=f'Trang {t.page} - Bảng {t.ordinal}'
        if groups and may_join(groups[-1],t):
            a=groups[-1];depth=a.header;offset=len(a.rows)-depth
            a.rows.extend(t.rows[depth:]);a.provenance.extend(t.provenance[depth:]);a.pages.append(t.page)
            a.spans.extend((r1+offset,c1,r2+offset,c2) for r1,c1,r2,c2 in t.spans if r1>depth)
            a.confidence.update({(r+offset,c):v for (r,c),v in t.confidence.items() if r>depth})
            joined+=1;removed+=depth
        else:groups.append(t)
    if not groups:raise ValueError('Không tìm thấy bảng có cấu trúc đủ tin cậy.')
    book=Workbook();index=book.active;index.title='Nguồn'
    index.append(['Sheet','Trang PDF','Bảng trên trang','Số hàng','Số cột'])
    originals=book.create_sheet('Dữ liệu gốc');originals.append(['Sheet','Ô','Trang PDF','Hàng nguồn','Chuỗi gốc','Kiểu xuất'])
    review=book.create_sheet('Cần rà soát') if scan else None
    if review:review.append(['Sheet','Ô','Trang PDF','Độ tin cậy OCR (%)'])
    typed=checked=merged=multiline=0
    for t in groups:
        sheet=book.create_sheet(t.name);types=column_types(t.rows,t.header) if t.header and t.reliable else {}
        for r,row in enumerate(t.rows,1):
            for c,text in enumerate(row,1):
                put_text(sheet,r,c,text);cell=sheet.cell(r,c)
                confidence=t.confidence.get((r,c));page,source_row=t.provenance[r-1]
                converted=parse_value(text,types[c-1]) if r>t.header and c-1 in types and text else None
                if converted:
                    cell.value,cell.number_format=converted;typed+=1
                    # User text is always written through put_text, never append() formula detection.
                    n=originals.max_row+1
                    for cc,v in enumerate([t.name,cell.coordinate,str(page),str(source_row),text,types[c-1]],1):put_text(originals,n,cc,v)
                if confidence is not None and confidence<80:
                    cell.fill=PatternFill('solid',fgColor='FFF2CC');cell.comment=Comment(f'Trang PDF {page}. Độ tin cậy OCR: {confidence}%.','Xưởng Tệp')
                    review.append([t.name,cell.coordinate,page,confidence]);checked+=1
        for r1,c1,r2,c2 in t.spans:sheet.merge_cells(start_row=r1,start_column=c1,end_row=r2,end_column=c2)
        merged+=len(t.spans);multiline+=sum('\n' in v for row in t.rows for v in row)
        index.append([t.name,', '.join(map(str,t.pages)),t.ordinal,len(t.rows),len(t.rows[0])])
    resource_checkpoint()
    book.save(target)
    resource_checkpoint()
    return dict(tables=len(groups),skipped=skipped,borderlessTables=sum(t.borderless for t in groups),mergedCells=merged,multilineCells=multiline,joinedTables=joined,repeatedHeaders=removed,typedCells=typed,**({'review':checked} if scan else {}))


def context(text):
    lines=[' '.join(unicodedata.normalize('NFC',line).casefold().split()) for line in text.splitlines() if line.strip()]
    if not lines:return '',False
    title=lines[-1];match=CONTINUED.search(norm(title))
    return (title[:match.start()].rstrip(' -–—:('),True) if match else (title,False)


def convert(source,target,page_range,language=None):
    return convert_scan(source,target,page_range,language) if language else convert_native(source,target,page_range)


def convert_native(source,target,page_range):
    import pdfplumber
    from structure import native_grid
    from smart import borderless,chunks
    from pdf_analysis.text_quality import assess_text
    from pdf_analysis.config import AnalysisConfig
    tables=[];skipped=cells=characters=0
    with pdfplumber.open(source,unicode_norm='NFC') as pdf:
        for number in select_pages(page_range,len(pdf.pages)):
            resource_checkpoint(page=number)
            page=pdf.pages[number-1]
            try:
                if not all(math.isfinite(v) for v in page.bbox) or page.width<=0 or page.height<=0:raise ValueError('Khổ trang PDF không hợp lệ.')
                if assess_text(''.join(c.get('text','') for c in page.chars),AnalysisConfig()).suspect:skipped+=1;continue
                candidates=[];excluded=[]
                for raw in page.find_tables({'vertical_strategy':'lines','horizontal_strategy':'lines'}):
                    excluded.append(raw.bbox)
                    try:rows,spans=native_grid(page,raw.cells)
                    except ValueError:skipped+=1;continue
                    edges=sorted({v for box in raw.cells for v in (box[0],box[2])})
                    candidates.append((raw.bbox,rows,spans,edges,False))
                aligned,rejected=borderless(page,excluded);skipped+=rejected
                for box,rows in aligned:
                    # Native word alignment can establish columns, but not merged cells.
                    words=[w for w in page.extract_words(x_tolerance=2,y_tolerance=3) if abs(w['top']-box[1])<3 and box[0]<=w['x0']<=box[2]]
                    starts=[cell['x0'] for cell in chunks(words)]
                    edges=starts+[box[2]] if len(starts)==len(rows[0]) else []
                    candidates.append((box,rows,[],edges,True))
                for ordinal,(box,rows,spans,edges,unruled) in enumerate(sorted(candidates,key=lambda x:(x[0][1],x[0][0])),1):
                    resource_checkpoint(cells=len(rows)*len(rows[0]))
                    cells+=len(rows)*len(rows[0]);characters+=sum(len(v or '') for row in rows for v in row)
                    if len(tables)>=MAX_TABLES or cells>MAX_CELLS or characters>3_000_000:raise ValueError('Quá nhiều bảng hoặc ô. Hãy chọn phạm vi trang nhỏ hơn.')
                    above=page.filter(lambda obj:obj.get('object_type')=='char' and obj['bottom']<box[1]-.1).extract_text()
                    title,continued=context(above or '')
                    tables.append(Table(number,ordinal,rows,spans,[x/page.width for x in edges],title,continued,True,unruled))
            finally:page.close()
    return export_tables(tables,target,skipped)


def convert_scan(source,target,page_range,language):
    import scan, pypdfium2 as pdfium,subprocess
    from contextlib import closing
    tables=[];skipped=cells=0
    with pdfium.PdfDocument(source) as pdf:
        selected=select_pages(page_range,len(pdf))
        if len(selected)>scan.MAX_PAGES:raise ValueError('Chọn tối đa 6 trang scan mỗi lượt.')
        for number in selected:
            resource_checkpoint(page=number)
            with closing(pdf[number-1]) as page:gray=scan.render(page)
            for ordinal,grid in enumerate(scan.find_structured_grids(gray),1):
                if grid is None:skipped+=1;continue
                resource_checkpoint(cells=(len(grid[0])-1)*(len(grid[1])-1))
                xs,ys,rectangles=grid;cells+=(len(xs)-1)*(len(ys)-1)
                if cells>scan.MAX_CELLS:raise ValueError('Tối đa 120 ô mỗi lượt OCR. Hãy chọn ít trang hơn.')
                rows=[['']*(len(xs)-1) for _ in range(len(ys)-1)];spans=[];conf={}
                for r1,c1,r2,c2 in rectangles:
                    top,bottom,left,right=ys[r1],ys[r2],xs[c1],xs[c2]
                    margin=min(7,max(4,min(bottom-top,right-left)//12))
                    text,confidence=scan.recognize_cell(gray[top+margin:bottom-margin,left+margin:right-margin],language,True)
                    rows[r1][c1]=text;conf[(r1+1,c1+1)]=confidence
                    if r2-r1>1 or c2-c1>1:spans.append((r1+1,c1+1,r2,c2))
                try:
                    title_text,title_conf=scan.recognize_cell(gray[:max(1,ys[0]-10),:],language,True) if ys[0]>20 else ('',None)
                except subprocess.TimeoutExpired:
                    # Context is optional evidence; a timeout cannot justify joining separate tables.
                    title_text,title_conf='',None
                title,continued=context(title_text)
                reliable=all(v is None or v>=scan.LOW_CONFIDENCE for v in conf.values())
                if title_text and (title_conf is None or title_conf<scan.LOW_CONFIDENCE):title=''
                tables.append(Table(number,ordinal,rows,spans,[x/gray.shape[1] for x in xs],title,continued,reliable,False,conf))
    return export_tables(tables,target,skipped,True)
