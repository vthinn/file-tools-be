import { spawn } from 'node:child_process';
import { readFile, readdir, lstat } from 'node:fs/promises';
import { join, delimiter } from 'node:path';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { validateResourcePolicy } from './pdf-resources';
import type { PdfResourceKind, PdfResourcePolicy } from './pdf-resources';
const exec=promisify(execFile);
let resourceStopping=false;
const activeResourceProcesses=new Set<()=>void>();
for(const signal of ['SIGTERM','SIGINT'])process.on(signal,()=>{resourceStopping=true;for(const stop of activeResourceProcesses)stop();});
export const RESOURCE_MESSAGE='Tài liệu vượt ngân sách tài nguyên. Hãy chia nhỏ tài liệu hoặc chọn ít trang hơn.';

export async function processTreeRss(pid:number):Promise<number> {
  if(process.platform!=='linux'){
    const {stdout}=await exec('ps',['-axo','pid=,ppid=,pgid=,rss=']);
    const rows=stdout.trim().split('\n').map(line=>line.trim().split(/\s+/).map(Number));
    const wanted=new Set([pid]);let changed=true;
    while(changed){changed=false;for(const [id,parent,group]of rows)if((wanted.has(parent)||group===pid)&&!wanted.has(id)){wanted.add(id);changed=true;}}
    return rows.filter(r=>wanted.has(r[0])).reduce((sum,r)=>sum+r[3]*1024,0);
  }
  const ids=(await readdir('/proc')).filter(n=>/^\d+$/.test(n));
  const rows=await Promise.all(ids.map(async id=>{
    try{
      const stat=await readFile(`/proc/${id}/stat`,'utf8');const fields=stat.slice(stat.lastIndexOf(')')+2).split(' ');
      const status=await readFile(`/proc/${id}/status`,'utf8');const rss=/^VmRSS:\s+(\d+) kB$/m.exec(status);
      return {id:Number(id),parent:Number(fields[1]),group:Number(fields[2]),rss:rss?Number(rss[1])*1024:0};
    }catch(error){if((error as NodeJS.ErrnoException).code==='ENOENT'||(error as NodeJS.ErrnoException).code==='ESRCH')return null;throw error;}
  }));
  const wanted=new Set([pid]);let changed=true;
  while(changed){changed=false;for(const r of rows)if(r&&(wanted.has(r.parent)||r.group===pid)&&!wanted.has(r.id)){wanted.add(r.id);changed=true;}}
  return rows.reduce((sum,r)=>sum+(r&&wanted.has(r.id)?r.rss:0),0);
}
export async function directoryBytes(directory:string):Promise<number>{
  let total=0;
  for(const entry of await readdir(directory,{withFileTypes:true})){
    const path=join(directory,entry.name);const st=await lstat(path).catch((e:NodeJS.ErrnoException)=>{if(e.code==='ENOENT')return null;throw e;});
    if(!st)continue;if(st.isSymbolicLink()){total+=st.size;continue;}
    total+=st.isDirectory()?await directoryBytes(path):st.size;
  }return total;
}

export function clampResourceMemory(policy:PdfResourcePolicy,maximum:number,current:number):PdfResourcePolicy {
  const available=Math.floor((maximum-current-32*1024*1024)/(1024*1024));
  if(!Number.isFinite(available)||available<1)throw new Error(RESOURCE_MESSAGE);
  return {...policy,memoryMb:Math.min(policy.memoryMb,available)};
}
async function cgroupMemory():Promise<{maximum:number;current:number}|null>{
 if(process.platform!=='linux')return null;
 for(const [limit,usage] of [['/sys/fs/cgroup/memory.max','/sys/fs/cgroup/memory.current'],['/sys/fs/cgroup/memory/memory.limit_in_bytes','/sys/fs/cgroup/memory/memory.usage_in_bytes']]){
  let raw:string;try{raw=(await readFile(limit,'utf8')).trim();}catch(e){if((e as NodeJS.ErrnoException).code==='ENOENT')continue;throw e;}
  if(raw==='max'||Number(raw)>=2**60)return null;
  const maximum=Number(raw),current=Number((await readFile(usage,'utf8')).trim());
  if(!Number.isSafeInteger(maximum)||maximum<=0||!Number.isSafeInteger(current)||current<0)throw new Error(RESOURCE_MESSAGE);
  return {maximum,current};
 }return null;
}

type Options={executable:string;args:string[];timeout:number;attempt:string;policy?:PdfResourcePolicy;env?:Partial<NodeJS.ProcessEnv>;cancel?:()=>Promise<boolean>;errorPrefix:string};
/** Watch the whole converter process group, including output save and child OCR processes. */
export async function executePdfResource(options:Options):Promise<{stdout:string}>{
 const start=Date.now();
 if(options.policy){
  try {
   const memory=await cgroupMemory();
   if(memory)options={...options,policy:clampResourceMemory(options.policy,memory.maximum,memory.current)};
  } catch {
   throw new Error(options.errorPrefix+': '+RESOURCE_MESSAGE);
  }
  const remaining=options.timeout-(Date.now()-start);
  if(remaining<1)throw new Error(options.errorPrefix+': '+RESOURCE_MESSAGE);
  options={...options,timeout:remaining};
 }
 return new Promise((resolve,reject)=>{
  if(options.policy&&resourceStopping){reject(new Error(options.errorPrefix+': '+RESOURCE_MESSAGE));return;}
  const environment={...process.env,...options.env};delete environment.PDF_RESOURCE_POLICY;delete environment.PDF_RESOURCE_DEADLINE_MS;
  if(options.policy){environment.PDF_RESOURCE_POLICY=JSON.stringify(options.policy);environment.PDF_RESOURCE_DEADLINE_MS=String(Date.now()+options.timeout);environment.PYTHONPATH=[join(process.cwd(),'src/features'),environment.PYTHONPATH].filter(Boolean).join(delimiter);}
  const absoluteDeadline=Date.now()+options.timeout;
  const child=spawn(options.executable,options.args,{detached:true,stdio:['ignore','pipe','ignore'],env:environment});
  let stdout='';let failure='';let ended=false;let checking=false;
  const reap=()=>{if(child.pid){try{process.kill(-child.pid,'SIGKILL');}catch{}}};
  const kill=(message:string)=>{failure ||= message;reap();};
  const stopped=()=>kill(options.errorPrefix+': '+RESOURCE_MESSAGE);
  if(options.policy)activeResourceProcesses.add(stopped);
  const deadline=setTimeout(()=>kill(options.errorPrefix+': '+RESOURCE_MESSAGE),Math.max(1,options.timeout));
  const monitor=async()=>{
   if(checking||ended)return;checking=true;
   try{
    if(options.cancel&&await options.cancel()&&!ended)kill(options.errorPrefix+': Đã hủy OCR.');
    if(options.policy&&child.pid){
     const rss=await processTreeRss(child.pid);const disk=await directoryBytes(options.attempt);const memory=await cgroupMemory();
     if(ended)return;
     if(rss>options.policy.memoryMb*1024*1024||disk>options.policy.maxDiskBytes||(memory!==null&&memory.current>=memory.maximum*.9))kill(options.errorPrefix+': '+RESOURCE_MESSAGE);
    }
   }catch{if(!ended)kill(options.errorPrefix+': Không thể kiểm tra ngân sách tài nguyên.');}
   finally{checking=false;}
  };
  const timer=setInterval(()=>void monitor(),100);void monitor();
  const clear=()=>{ended=true;clearTimeout(deadline);clearInterval(timer);activeResourceProcesses.delete(stopped);};
  child.stdout.on('data',(chunk:Buffer)=>{stdout+=chunk.toString();if(Buffer.byteLength(stdout)>16_384)kill('Invalid PDF process output');});
  child.once('error',error=>{clear();reject(error);});
  child.once('close',async code=>{
   clear();reap();
   // Final output can grow between the last poll and exit: account it before success.
   try{if(options.policy&&await directoryBytes(options.attempt)>options.policy.maxDiskBytes)failure ||= options.errorPrefix+': '+RESOURCE_MESSAGE;}catch{failure ||= options.errorPrefix+': Không thể kiểm tra ngân sách tài nguyên.';}
   if(Date.now()>=absoluteDeadline)failure ||= options.errorPrefix+': '+RESOURCE_MESSAGE;
   if(code!==0||failure){kill(failure||'PDF process failed');reject(new Error(failure||'PDF process failed'));}else resolve({stdout});
  });
 });
}

export async function runResourcePreflight(options:{policy:unknown;kind:PdfResourceKind;executable:string;input:string;range?:string;image?:boolean;attempt:string;expiresAt:number;cancel?:()=>Promise<boolean>;errorPrefix:string}){
 const policy=validateResourcePolicy(options.policy,options.kind);if(!policy)return undefined;
 const timeout=Math.min(policy.timeoutMs,options.expiresAt-Date.now());if(timeout<1)throw new Error(options.errorPrefix+': '+RESOURCE_MESSAGE);
 const {stdout}=await executePdfResource({executable:options.executable,args:['src/features/job-runtime/pdf-resource-probe.py',options.input,options.range??'',options.image?'image':'pdf'],attempt:options.attempt,policy,timeout,cancel:options.cancel,errorPrefix:options.errorPrefix});
 const result:unknown=JSON.parse(stdout);if(!result||typeof result!=='object'||Array.isArray(result))throw new Error('Invalid PDF resource probe');
 const record=result as Record<string,unknown>;if(typeof record.error==='string')throw new Error(options.errorPrefix+': '+record.error.slice(0,500));
 if(record.ok!==true)throw new Error('Invalid PDF resource probe');return policy;
}
