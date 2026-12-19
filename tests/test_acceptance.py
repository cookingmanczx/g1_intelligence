import base64
import io
import json
import os
import platform
import shutil
import tempfile
import time
import unittest
import wave
from datetime import datetime,timezone,timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from fastapi.testclient import TestClient
from src.api.main import app,engine,player
from src.adapters.media import snapshot,frames
from src.knowledge.store import Knowledge,extract
from src.settings import ROOT,MODE
from src.speech.audio import preprocess,read_wav,synth,wake,stream
from src.vision.gallery import Gallery
from scripts.fixtures import create
from scripts.benchmark import distance
from src.robot.tasks import Task
from PIL import Image

def token(role):
    return {"Authorization":"Bearer "+os.environ["G1_"+role+"_TOKEN"]}
def task(intent="navigate",target="exhibit-ding"):
    return {"request_id":str(uuid4()),"tour_id":"test","issued_at":datetime.now(timezone.utc).isoformat(),
            "ttl_ms":5000,"map_version":"demo-v1","intent":intent,"target":target}
class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.folder=Path(cls.tmp.name)
        create(cls.folder)
        cls.http=TestClient(app)
    @classmethod
    def tearDownClass(cls):
        cls.http.close()
        cls.tmp.cleanup()

class Offline(Base):
    def test_python_target(self):
        if platform.python_version_tuple()[:2]!=("3","10"):
            self.skipTest("当前 Python "+platform.python_version()+"，目标 3.10 待复测")
    def test_ros(self):
        setup = Path("/opt/ros/humble/setup.bash")
        if not setup.is_file():
            self.skipTest("未安装 Humble 系统环境")
        import subprocess
        subprocess.run(["bash", "-c",
                        'source /opt/ros/humble/setup.bash && exec /usr/bin/python3 -c "import rclpy, cv_bridge, sensor_msgs.msg"'],
                       check=True, timeout=20)
    def test_image_match_and_unknown(self):
        g=Gallery(self.folder/"img.db")
        g.enroll("exhibit","青铜鼎",snapshot(str(self.folder/"ding.png")))
        self.assertEqual(g.match("exhibit",snapshot(str(self.folder/"view.png")))["id"],"青铜鼎")
        self.assertIsNone(g.match("exhibit",snapshot(str(self.folder/"other.png")))["id"])
    def test_video(self):
        if not shutil.which("ffmpeg"):
            self.skipTest("ffmpeg unavailable")
        self.assertEqual(snapshot(str(self.folder/"demo.mp4")).size,(160,120))
        self.assertGreaterEqual(len(list(frames(str(self.folder/"demo.mp4"),10))),3)
    def test_face_consent(self):
        with self.assertRaisesRegex(ValueError,"CONSENT"):
            Gallery(self.folder/"face.db").enroll("person","p",Image.new("RGB",(32,32)))
    def test_face_authorized_samples(self):
        if not os.getenv("FACE_TEST_DIR"):
            self.skipTest("缺少获授权的同人两图、陌生人图及权重")
        p=Path(os.environ["FACE_TEST_DIR"])
        g=Gallery(self.folder/"facecheck.db")
        g.enroll("person","subject",snapshot(str(p/"enroll.jpg")),"test consent")
        self.assertEqual(g.match("person",snapshot(str(p/"known.jpg")))["id"],"subject")
        self.assertIsNone(g.match("person",snapshot(str(p/"unknown.jpg")))["id"])
        self.assertEqual(g.delete("person","subject"),1)
        self.assertIsNone(g.match("person",snapshot(str(p/"known.jpg")))["id"])
    def test_wav_gate_vad(self):
        pcm=read_wav((self.folder/"tone.wav").read_bytes())
        self.assertFalse(preprocess(pcm[:1600])[1])
        self.assertTrue(preprocess(pcm[-1600:])[1])
        self.assertNotEqual(preprocess(pcm[-1600:])[0],pcm[-1600:])
    def test_wake_text(self):
        self.assertEqual(wake("你好小宇去展厅入口"),"去展厅入口")
        self.assertIsNone(wake("欢迎参观"))
    def test_asr_real(self):
        if not os.getenv("ASR_TEST_WAV"):
            self.skipTest("缺少中文语料 ASR_TEST_WAV、ASR_REFERENCE 和模型")
        pcm=read_wav(Path(os.environ["ASR_TEST_WAV"]).read_bytes())
        hypothesis="".join(x["text"] for x in stream(pcm[i:i+1600] for i in range(0,len(pcm),1600)) if x["final"])
        ref=os.environ["ASR_REFERENCE"]
        self.assertLess(distance(ref,hypothesis)/len(ref),.5)
    def test_tts_real(self):
        if not shutil.which("espeak-ng"):
            self.skipTest("未安装 espeak-ng")
        with wave.open(io.BytesIO(synth("欢迎参观。"))) as w:
            self.assertGreater(w.getnframes(),1000)
    def test_documents(self):
        from docx import Document
        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject,NameObject,DictionaryObject
        doc=Document()
        doc.add_paragraph("双耳三足")
        buf=io.BytesIO()
        doc.save(buf)
        self.assertIn("三足",extract("guide.docx",buf.getvalue()))
        pdf=PdfWriter()
        page=pdf.add_blank_page(200,200)
        font=DictionaryObject({NameObject("/Type"):NameObject("/Font"),NameObject("/Subtype"):NameObject("/Type1"),NameObject("/BaseFont"):NameObject("/Helvetica")})
        page[NameObject("/Resources")]=DictionaryObject({NameObject("/Font"):DictionaryObject({NameObject("/F1"):font})})
        content=DecodedStreamObject()
        content.set_data(b"BT /F1 12 Tf 20 100 Td (Guide) Tj ET")
        page[NameObject("/Contents")]=pdf._add_object(content)
        out=io.BytesIO()
        pdf.write(out)
        self.assertIn("Guide",extract("guide.pdf",out.getvalue()))
        for ext in [".txt",".md"]:
            self.assertEqual(extract("guide"+ext,"三足".encode()),"三足")
    def test_knowledge_versions(self):
        k=Knowledge(self.folder/"kb.db")
        v=k.put("qa/id","周三开放","开放时间")
        self.assertEqual(k.ask("开放时间")["answer"],"周三开放")
        k.put("qa/id","周四开放","开放时间")
        self.assertEqual(k.search("开放时间",v)[0]["text"],"周三开放")
        k.put("qa/id",None)
        self.assertFalse(k.ask("开放时间")["evidence"])
    def test_search_llm_contract_and_disconnect(self):
        import threading
        from http.server import BaseHTTPRequestHandler,HTTPServer
        class Stub(BaseHTTPRequestHandler):
            def do_POST(self):
                data=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                self.send_response(200 if data["messages"] else 400)
                self.end_headers()
                self.wfile.write(b'{"choices":[{"message":{"content":"0"}}]}')
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"results":[{"url":"https://example.org/test","content":"展厅入口"}]}).encode())
            def log_message(self,*args):pass
        k=Knowledge(self.folder/"net.db")
        k.put("a","展厅入口设有服务台")
        with HTTPServer(("127.0.0.1",0),Stub) as server:
            t=threading.Thread(target=server.serve_forever,daemon=True)
            t.start()
            url="http://127.0.0.1:"+str(server.server_port)
            try:
                with patch.dict(os.environ,{"SEARCH_URL":url,"LLM_BASE":url}):
                    result=k.ask("展厅入口",True)
                    self.assertEqual(result["backend"],"llm-extractive")
                    self.assertTrue(result["evidence"][0]["source"].startswith("https:"))
            finally:
                server.shutdown()
                t.join()
        with patch.dict(os.environ,{"SEARCH_URL":url,"LLM_BASE":url}):
            result=k.ask("展厅入口",True)
            self.assertEqual(set(result["warnings"]),{"SEARCH_UNAVAILABLE","LLM_UNAVAILABLE"})
            self.assertEqual(result["evidence"][0]["source"],"a")
