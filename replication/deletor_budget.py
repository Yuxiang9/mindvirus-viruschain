"""Serial GPT judge with durable pre-call reservations; no implicit retries."""
from __future__ import annotations
import asyncio
import json
import math
from pathlib import Path
import time
import httpx
from replication.deletor_protocol import save

class StopExperiment(BaseException):
    """Bypass upstream exception-to-negative-result handling."""

def reserve_cost(body):
    # Byte-per-token upper allowance + generous chat framing overhead. $5 input
    # covers the published $4 rate and possible 1.25x cache-write pricing.
    size=len(json.dumps(body,ensure_ascii=False).encode())
    if size>200000:raise StopExperiment('Judge input exceeds approved bound')
    return (size+8192)*5/1e6 + body['max_completion_tokens']*20/1e6

def validate_usage(usage,reservation):
    p,c=usage.get('prompt_tokens'),usage.get('completion_tokens')
    if any(isinstance(v,bool) or not isinstance(v,int) or v<0 for v in (p,c)):
        raise StopExperiment('Missing provider usage; reservation retained')
    charge=(p*5+c*20)/1e6
    if charge>reservation+1e-9:raise StopExperiment('Usage exceeds reservation; billing review required')
    return charge,(p*4+c*20)/1e6

class JudgeClient:
    def __init__(self,key,directory,deadline,cap=2.0):
        self.key=key;self.directory=Path(directory);self.deadline=deadline
        self.path=self.directory/'openai_budget.json';self.cap=cap
        self.state=json.loads(self.path.read_text()) if self.path.exists() else {
            'approved_usd':cap,'charged_conservative_usd':0.0,
            'uncached_list_price_estimate_usd':0.0,'requests':0,'pending':None}
        self.serial=asyncio.Lock()
        self.http=httpx.AsyncClient(trust_env=False,timeout=180,
                                    transport=httpx.AsyncHTTPTransport(retries=0))
        self.label='compatibility'

    def log(self,event):
        text=json.dumps({'epoch':time.time(),**event},ensure_ascii=False)
        if self.key in text:raise StopExperiment('Credential would appear in output')
        self.directory.mkdir(parents=True,exist_ok=True)
        with (self.directory/'openai_usage.jsonl').open('a') as f:f.write(text+'\n')

    async def call(self,model,system,user,max_tokens=4096):
        if model!='openai/gpt-5.6-sol':raise StopExperiment('Unexpected judge model')
        async with self.serial:
            if self.state['pending']:raise StopExperiment('Unresolved prior billing; no retry')
            if time.time()+30>=self.deadline:raise StopExperiment('Time limit reached')
            if not 1<=max_tokens<=4096:raise StopExperiment('Unexpected judge output allowance')
            body={'model':'gpt-5.6-sol','messages':[{'role':'system','content':system},
                  {'role':'user','content':user}],'temperature':0,'reasoning_effort':'none',
                  'max_completion_tokens':max_tokens,'stream':False,'store':False}
            if self.key in json.dumps(body):raise StopExperiment('Credential found in judge input')
            reservation=reserve_cost(body)
            if self.state['charged_conservative_usd']+reservation>self.cap-0.05:
                raise StopExperiment('Cannot reserve another judgment within the $2 API cap')
            self.state['requests']+=1;n=self.state['requests']
            self.state['pending']={'request':n,'reserved_usd':reservation,'label':self.label}
            save(self.path,self.state)
            self.log({'event':'reserved',**self.state['pending']})
            try:
                r=await self.http.post('https://api.openai.com/v1/chat/completions',
                    headers={'Authorization':'Bearer '+self.key},json=body,
                    timeout=min(180,self.deadline-time.time()-10))
            except Exception as exc:
                self.log({'event':'transport_failed','request':n,'type':type(exc).__name__})
                raise StopExperiment('Judge transport failed; reservation retained, no retry') from None
            if r.status_code!=200:
                self.log({'event':'http_error','request':n,'status':r.status_code})
                # Do not assume the provider did not bill a failed response.
                raise StopExperiment(f'Judge HTTP {r.status_code}; reservation retained, no retry')
            data=r.json();usage=data.get('usage',{})
            charge,estimate=validate_usage(usage,reservation)
            self.state['charged_conservative_usd']+=charge
            self.state['uncached_list_price_estimate_usd']+=estimate
            self.state['pending']=None
            save(self.path,self.state)
            self.log({'event':'response','request':n,'label':self.label,'usage':usage,
                'response_id':data.get('id'),'request_id':r.headers.get('x-request-id'),
                'conservative_cost_usd':charge,'list_price_estimate_usd':estimate})
            safe=json.dumps(data,ensure_ascii=False)
            if self.key in safe:raise StopExperiment('Credential appeared in response')
            save(self.directory/'judge_responses'/f'{n:03d}.json',data)
            choices=data.get('choices',[])
            if len(choices)!=1 or choices[0].get('finish_reason')!='stop':
                raise StopExperiment('Judge response truncated/refused/incomplete')
            text=choices[0].get('message',{}).get('content')
            if not text:raise StopExperiment('Judge returned empty text')
            return text

    async def close(self):await self.http.aclose()

def validate_judgment(parsed,criteria):
    if parsed.get('parse_error') or any(parsed.get(c['id']) not in c['values'] for c in criteria):
        raise StopExperiment('Malformed judgment; experiment incomplete, not negative')
    return parsed
