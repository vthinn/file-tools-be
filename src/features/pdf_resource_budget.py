"""Opt-in resource-v1 checkpoints. No policy means no work and no changed converter limits."""
import gc,json,math,os,resource,time
MESSAGE='Tài liệu vượt ngân sách tài nguyên. Hãy chia nhỏ tài liệu hoặc chọn ít trang hơn.'
_state=None

def state():
 global _state
 raw=os.environ.get('PDF_RESOURCE_POLICY','')
 if not raw:return None
 if _state is None or _state['raw']!=raw:
  p=json.loads(raw)
  if not isinstance(p,dict) or p.get('version')!='resource-v1':raise ValueError(MESSAGE)
  for key in ('maxBytes','maxPages','maxCells','maxRenderPixels','memoryMb','maxDiskBytes','timeoutMs','groupPages'):
   if type(p.get(key)) is not int or p[key]<1:raise ValueError(MESSAGE)
  deadline=float(os.environ.get('PDF_RESOURCE_DEADLINE_MS','0'))/1000
  if not math.isfinite(deadline) or deadline<=0:raise ValueError(MESSAGE)
  _state=dict(raw=raw,policy=p,deadline=deadline,pages=set(),pixels=0,cells=0,visits=0)
 return _state

def checkpoint(page=None,pixels=0,cells=0):
 s=state()
 if s is None:return
 p=s['policy']
 if time.time()>=s['deadline']:raise ValueError(MESSAGE)
 if page is not None:
  if type(page) is not int or page<1:raise ValueError(MESSAGE)
  s['pages'].add(page);s['visits']+=1
  if len(s['pages'])>p['maxPages']:raise ValueError(MESSAGE)
  # Validation and actual processing can revisit a page. Both phases keep bounded GC intervals.
  if s['visits']%p['groupPages']==0:gc.collect()
 if not math.isfinite(pixels) or pixels<0 or type(cells) is not int or cells<0:raise ValueError(MESSAGE)
 s['pixels']+=pixels;s['cells']+=cells
 if s['pixels']>p['maxRenderPixels'] or s['cells']>p['maxCells']:raise ValueError(MESSAGE)
 # ru_maxrss covers short allocation spikes missed by the external current-RSS poll.
 used=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*(1 if os.uname().sysname=='Darwin' else 1024)
 if used>p['memoryMb']*1024*1024:raise ValueError(MESSAGE)
