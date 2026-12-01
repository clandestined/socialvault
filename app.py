import os, secrets, subprocess, tempfile, shutil, time, threading, uuid
from pathlib import Path
from urllib.parse import urlsplit
from fastapi import FastAPI, HTTPException, Header
from fastapi.responses import HTMLResponse, FileResponse
from pydantic import BaseModel
app=FastAPI()
TOKEN=os.environ.get('API_TOKEN','')
ROOT=Path(tempfile.mkdtemp(prefix='socialvault-'))
JOBS={}; LOCK=threading.Lock(); SLOT=threading.BoundedSemaphore(1)
DOMAINS=('x.com','twitter.com','instagram.com','tiktok.com','facebook.com','fb.watch','threads.net','threads.com','youtube.com','youtu.be','reddit.com','redd.it','pinterest.com','pin.it','vimeo.com')
def auth(authorization):
    if not TOKEN or not secrets.compare_digest(authorization or '', 'Bearer '+TOKEN): raise HTTPException(401,'Invalid token')
class Request(BaseModel):
    url:str
    mode:str='video'
def clean():
    with LOCK:
        for k,j in list(JOBS.items()):
            if j['status']!='running' and time.time()-j['time']>3600:
                shutil.rmtree(ROOT/k,ignore_errors=True); del JOBS[k]
def worker(k,url,mode):
    p=ROOT/k
    try:
        commands=[]
        if mode in ('photo','both'): commands.append(['gallery-dl','--no-input','-D',str(p),url])
        if mode in ('video','both'): commands.append(['yt-dlp','--ignore-config','--no-playlist','--max-filesize','500M','--retries','2','--socket-timeout','20','-f','bv*+ba/b','--merge-output-format','mkv','-o',str(p/'%(id)s.%(ext)s'),url])
        errors=[]
        for cmd in commands:
            try:
                r=subprocess.run(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=300,text=True)
                if r.returncode: errors.append(r.stderr[-600:])
            except subprocess.TimeoutExpired: errors.append('Download timed out')
        files=[f for f in p.rglob('*') if f.is_file() and f.suffix.lower() in ('.jpg','.jpeg','.png','.webp','.gif','.avif','.mp4','.mkv','.webm','.mov','.m4v')]
        JOBS[k].update(status='done' if files else 'error',files=[str(f.relative_to(p)) for f in files],error='; '.join(errors),time=time.time())
    except Exception as e: JOBS[k].update(status='error',error=str(e),time=time.time())
    finally: SLOT.release()
@app.post('/jobs')
def create(r:Request,authorization:str=Header(default='')):
    auth(authorization); clean()
    u=urlsplit(r.url); h=u.hostname or ''
    if u.scheme!='https' or u.username or u.password or not any(h==d or h.endswith('.'+d) for d in DOMAINS): raise HTTPException(400,'Unsupported URL')
    if r.mode not in ('photo','video','both'): raise HTTPException(400,'Invalid mode')
    if not SLOT.acquire(False): raise HTTPException(429,'Server busy; retry later')
    k=uuid.uuid4().hex; (ROOT/k).mkdir(); JOBS[k]={'status':'running','files':[],'time':time.time()}
    threading.Thread(target=worker,args=(k,r.url,r.mode),daemon=True).start(); return {'id':k}
@app.get('/jobs/{k}')
def status(k:str,authorization:str=Header(default='')):
    auth(authorization); clean()
    if k not in JOBS: raise HTTPException(404)
    return JOBS[k]
@app.get('/jobs/{k}/files/{i}')
def media(k:str,i:int,authorization:str=Header(default='')):
    auth(authorization)
    if k not in JOBS or i<0 or i>=len(JOBS[k]['files']): raise HTTPException(404)
    p=ROOT/k/JOBS[k]['files'][i]; return FileResponse(p,filename=p.name)
@app.get('/',response_class=HTMLResponse)
def home(): return Path('index.html').read_text()
