"""One temporary private Gemma worker; no repository, keys or volumes uploaded."""
import modal

MODEL='google/gemma-4-31B-it'
REVISION='842da3794eaa0b77d5f08bae87a17459d91ff475'
app=modal.App('mindvirus-gemma-deletor-pilot',include_source=False)
image=(modal.Image.from_registry('nvidia/cuda:12.9.0-devel-ubuntu22.04',add_python='3.12')
       .entrypoint([]).uv_pip_install('vllm==0.21.0','transformers==5.8.1')
       .add_local_file(__file__,'/root/replication/modal_deletor_service.py'))

@app.cls(image=image,gpu='H200',cpu=(4,4),memory=(65536,65536),
         max_containers=1,min_containers=0,buffer_containers=0,
         scaledown_window=600,timeout=650,startup_timeout=900,retries=0,
         serialized=False,include_source=False,restrict_modal_access=True)
class Gemma:
    deadline_epoch:int=modal.parameter()

    @modal.enter()
    def start(self):
        self.startup_error=None
        try:self._start()
        except Exception as exc:self.startup_error=str(exc)[-5000:]

    def _start(self):
        import os,subprocess,threading,time,httpx
        from pathlib import Path
        def guard():
            time.sleep(max(0,self.deadline_epoch-time.time()))
            os._exit(0)
        if time.time()>=self.deadline_epoch: raise RuntimeError('Approved window expired')
        threading.Thread(target=guard,daemon=True).start()
        self.log=open('/tmp/gemma-startup.log','w+')
        self.server=subprocess.Popen([
            'vllm','serve',MODEL,'--revision',REVISION,'--served-model-name',MODEL,
            '--host','127.0.0.1','--port','8000','--dtype','bfloat16',
            '--max-model-len','65536','--max-num-seqs','1','--gpu-memory-utilization','0.85',
            '--enforce-eager','--enable-auto-tool-choice','--tool-call-parser','gemma4',
            '--reasoning-parser','gemma4','--limit-mm-per-prompt','{"image":0,"audio":0,"video":0}',
            '--no-enable-log-requests'],stdout=self.log,stderr=self.log)
        started=time.monotonic()
        with httpx.Client(trust_env=False,timeout=2) as c:
            while time.monotonic()-started<840 and time.time()<self.deadline_epoch:
                if self.server.poll() is not None:
                    raise RuntimeError('Serving failed: '+Path('/tmp/gemma-startup.log').read_text(errors='replace')[-4500:])
                try:
                    if c.get('http://127.0.0.1:8000/health').status_code==200:return
                except httpx.HTTPError:pass
                time.sleep(2)
        raise RuntimeError('Startup exceeded allowed window')

    @modal.method()
    def complete(self,body:dict):
        import time,httpx
        if self.startup_error:return {'error':{'message':self.startup_error}}
        remaining=self.deadline_epoch-time.time()
        if remaining<30:raise RuntimeError('Approved window ending')
        if body.get('model')!=MODEL or not 1<=body.get('max_tokens',0)<=32000:
            raise ValueError('Request outside model/output bounds')
        with httpx.Client(trust_env=False,timeout=min(600,remaining-10)) as c:
            r=c.post('http://127.0.0.1:8000/v1/chat/completions',json=body)
            if r.status_code!=200:
                return {'error':{'message':f'HTTP {r.status_code}: '+r.text[:2000]}}
            return r.json()

    @modal.exit()
    def stop(self):
        if hasattr(self,'server') and self.server.poll() is None:self.server.terminate()
