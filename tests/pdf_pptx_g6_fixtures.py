"""Build synthetic G6 source PDFs and authored expectations; run in benchmark image."""
import sys,json
from pathlib import Path
project=Path(__file__).resolve().parents[1]
for part in ('src/features/pdf-pptx','src/features','tests','tests/pdf_quality_benchmark'):sys.path.insert(0,str(project/part))
from corpus import build
from pdf_pptx_smart_test import fixture
from smart import convert_smart
from render import convert as image_convert
import pikepdf,shutil
root=Path(sys.argv[1]);root.mkdir(parents=True,exist_ok=True);entries={e['id']:e for e in build(root/'corpus')};texts=fixture(root)
for id in ('merged_multiline','ruled','mixed_region'):
 shutil.copy(entries[id]['path'],root/(id+'.pdf'))
keys=['columns_prose','scan_clear','mixed_region','damaged_tounicode','illustration']
with pikepdf.Pdf.new() as out:
 for key in keys:
  with pikepdf.open(entries[key]['path']) as pdf:out.pages.extend(pdf.pages)
 out.save(root/'mixed.pdf')
# Source-authored answers: corpus semantic text is used only for regions rebuilt as text.
source={'objects':{'pages':[{'texts':texts,'tables':[],'pictures':0,'vectors':2}]},'merged_multiline':{'pages':[{'texts':[entries['merged_multiline']['pages'][0]['regions'][0]['text']],'tables':entries['merged_multiline']['pages'][0]['tables'],'pictures':0,'vectors':0,'merges':['B1:C1']}]},'mixed':{'pages':[]}}
for key in keys:
 p=entries[key]['pages'][0]
 if key=='columns_prose':page={'texts':[r['text'] for r in p['regions']],'tables':[],'pictures':0,'vectors':0}
 elif key=='mixed_region':page={'texts':[r['text'] for r in p['regions'] if r['kind']=='text' and not r.get('ocr')],'tables':[],'pictures':1,'vectors':0}
 else:page={'texts':[],'tables':[],'pictures':1,'vectors':0}
 source['mixed']['pages'].append(page)
(root/'expected.json').write_text(json.dumps(source,ensure_ascii=False,indent=2))
for name in ('objects','merged_multiline','mixed'):
 for layout in ('wide','standard','portrait'):
  r=convert_smart(root/(name+'.pdf'),root/(name+'-'+layout+'.pptx'),layout);print(name,layout,r)
  image_convert(root/(name+'.pdf'),root/(name+'-'+layout+'-image.pptx'),layout)
