import math,tempfile,unittest,wave,struct,threading,json
from pathlib import Path
from http.server import BaseHTTPRequestHandler,HTTPServer
from business import Observer,intent,feedback
from media import wav_info
class Tests(unittest.TestCase):
 def test_wav(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'sample.wav'
   with wave.open(str(p),'wb') as w:w.setparams((1,2,16000,0,'NONE','not compressed'));w.writeframes(struct.pack('<1600h',*([1000]*1600)))
   self.assertTrue(wav_info(p)['asr_16k_mono']);self.assertEqual(wav_info(p)['rms'],1000)
 def test_intent(self):
  d=intent('去入口','navigate',.8,'entrance');self.assertEqual(d['point_id'],'entrance')
  with self.assertRaises(ValueError):intent('去入口','navigate',.8)
  with self.assertRaises(ValueError):intent('去入口','navigate',float('nan'),'entrance')
 def test_feedback(self):
  self.assertFalse(feedback({'task_id':'x','state':'succeeded','simulated':True})['allow_automatic_exhibit_explanation'])
  with self.assertRaises(ValueError):feedback({'task_id':'x','state':'succeeded','simulated':False})
 def test_http(self):
  token='x'*40
  class H(BaseHTTPRequestHandler):
   def do_GET(self):
    if self.headers.get('Authorization')!='Bearer '+token:self.send_error(401);return
    d={'api_version':'1.0.0','mode':'mock','physical_motion_authorized':False,'session_id':'s'} if self.path=='/v1/status' else {'session_id':'s','task_id':'x','simulated':True,'physical_stop_confirmed':False,'state':'succeeded'}
    self.send_response(200);self.end_headers();self.wfile.write(json.dumps(d).encode())
   def log_message(self,*a):pass
  server=HTTPServer(('127.0.0.1',0),H);t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
  try:
   c=Observer(server.server_port,token);self.assertEqual(c.status()['mode'],'mock');self.assertEqual(c.task('x','s')['state'],'succeeded')
   with self.assertRaises(ValueError):c.task('x','old')
   with self.assertRaises(ValueError):c.get('/v1/lease/acquire')
  finally:server.shutdown();server.server_close();t.join()
