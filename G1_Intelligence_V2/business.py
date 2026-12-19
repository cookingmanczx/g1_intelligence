"""A observer-role read-only HTTP client over local or SSH-forwarded loopback, plus B->C candidate event export."""
import argparse,datetime,json,math,os,re,time,urllib.request,urllib.error,uuid,sys
from pathlib import Path
from media import private_path,save_bytes

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

class Observer:
    def __init__(self,port,token):
        if not 1<=port<=65535 or len(token)<32 or any(c.isspace() for c in token):raise ValueError('invalid observer credential or port')
        self.base=f'http://127.0.0.1:{port}';self.token=token;self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    def get(self,path):
        if path not in ('/health','/v1/status') and not re.fullmatch(r'/v1/tasks/[A-Za-z0-9_-]{1,64}',path):raise ValueError('only allowlisted GET')
        req=urllib.request.Request(self.base+path,headers={'Authorization':'Bearer '+self.token,'Accept':'application/json'},method='GET')
        with self.opener.open(req,timeout=4) as r:
            body=r.read(1024*1024+1)
            if len(body)>1024*1024:raise ValueError('oversized response')
            return json.loads(body)
    def status(self):
        s=self.get('/v1/status')
        if s.get('api_version')!='1.0.0' or s.get('mode') not in ('mock','offline','real-readonly') or s.get('physical_motion_authorized') is not False or not isinstance(s.get('session_id'),str):raise ValueError('unexpected A contract')
        return s
    def task(self,tid,session):
        s=self.status()
        if s['session_id']!=session:raise ValueError('A restarted: do not reuse task')
        t=self.get('/v1/tasks/'+tid)
        if t.get('session_id')!=session or t.get('task_id')!=tid or t.get('simulated') is not True or t.get('physical_stop_confirmed') is not False:raise ValueError('unexpected task contract')
        return t

def feedback(t):
    messages={'succeeded':'模拟任务完成（不是实际到达）。','failed':'模拟任务失败，请核对原因。','cancelled':'模拟任务已取消。','running':'模拟任务执行中。','paused':'模拟任务暂停。'}
    if t.get('simulated') is not True or t.get('state') not in messages:raise ValueError('unknown task state')
    return {'task_id':t['task_id'],'state':t['state'],'simulated':True,'speech_text':messages[t['state']],'allow_automatic_exhibit_explanation':False,'reason':t.get('reason')}

def intent(text,kind,confidence,point=None,action=None):
    if kind not in ('navigate','start_tour','pause_tour','resume_tour','end_tour','request_stop','speak','question','action','unknown') or not 0<=confidence<=1 or len(text)>4096:raise ValueError('invalid intent')
    if kind=='navigate' and (not point or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',point)):raise ValueError('C-reviewed point_id required')
    if kind=='action' and action not in ('wave','greet'):raise ValueError('unknown action')
    if kind!='navigate' and point is not None or kind!='action' and action is not None:raise ValueError('unexpected target')
    return dict(api_version='1.0.0',event_id=uuid.uuid4().hex,timestamp=datetime.datetime.now(datetime.timezone.utc).isoformat(),intent=kind,confidence=confidence,point_id=point,action_id=action,text=text)

def main():
 p=argparse.ArgumentParser();p.add_argument('--port',type=int,default=18765);p.add_argument('--token-file',default='private/a_observer.token');sp=p.add_subparsers(dest='cmd',required=True)
 sp.add_parser('status');q=sp.add_parser('task');q.add_argument('task_id');q.add_argument('--session',required=True);q.add_argument('--watch',type=int,default=0);q=sp.add_parser('intent');q.add_argument('--text',required=True);q.add_argument('--kind',required=True);q.add_argument('--confidence',type=float,required=True);q.add_argument('--point');q.add_argument('--action');q.add_argument('--output',default='private/c_intent.json');a=p.parse_args()
 if a.cmd=='intent':
    d=intent(a.text,a.kind,a.confidence,a.point,a.action);save_bytes(private_path(a.output),json.dumps(d,ensure_ascii=False,indent=2).encode());print(json.dumps(d,ensure_ascii=False,indent=2));print('Candidate only; NOT dispatched. C validates and dispatches.');return 0
 token=private_path(a.token_file).read_text().strip();c=Observer(a.port,token)
 if a.cmd=='status':print(json.dumps(c.status(),ensure_ascii=False,indent=2));return 0
 if not 0<=a.watch<=120:p.error('watch 0..120 seconds')
 end=time.monotonic()+a.watch
 while True:
    t=c.task(a.task_id,a.session);print(json.dumps(feedback(t),ensure_ascii=False),flush=True)
    if t['state'] in ('succeeded','failed','cancelled') or time.monotonic()>=end:return 0
    time.sleep(.5)
if __name__=='__main__':
 try:raise SystemExit(main())
 except Exception as e:print('UNKNOWN / NOT_READY:',type(e).__name__,str(e),file=sys.stderr);raise SystemExit(1)
