import base64
import os
import time
from datetime import datetime,timezone,timedelta
from urllib.parse import quote
from tests.test_acceptance import Base,token,task
from src.api.main import player
from src.adapters.unitree import PendingDevice
class Mock(Base):
    def test_config_and_api(self):
        self.assertEqual(self.http.get("/health").json()["mode"],"mock")
        self.assertEqual(self.http.get("/v1/state").status_code,401)
        self.assertIn("/v1/recognize/{kind}",self.http.get("/openapi.json").json()["paths"])
    def test_task_authority_replay(self):
        for intent,target in [("navigate","entrance"),("action","wave")]:
            body=task(intent,target)
            self.assertEqual(self.http.post("/v1/tasks",json=body,headers=token("VIEWER")).status_code,403)
            reply=self.http.post("/v1/tasks",json=body,headers=token("OPERATOR"))
            self.assertEqual(reply.json()["status"],"simulated")
            self.assertEqual(reply.json(),self.http.post("/v1/tasks",json=body,headers=token("OPERATOR")).json())
            body["tour_id"]="different"
            self.assertEqual(self.http.post("/v1/tasks",json=body,headers=token("OPERATOR")).status_code,422)
    def test_illegal_requests(self):
        for change in [{"intent":"shell"},{"target":"/cmd_vel"},{"velocity":1},{"map_version":"stale"},{"intent":"stop","target":"x"}]:
            self.assertEqual(self.http.post("/v1/tasks",json={**task(),**change},headers=token("OPERATOR")).status_code,422)
        expired=task()
        expired["issued_at"]=(datetime.now(timezone.utc)-timedelta(minutes=1)).isoformat()
        self.assertEqual(self.http.post("/v1/tasks",json=expired,headers=token("OPERATOR")).status_code,408)
    def test_intents(self):
        for text,kind in [("去青铜鼎","navigate"),("去展厅入口","navigate"),("开始导览","start"),("暂停讲解","pause"),
                          ("继续导览","resume"),("结束导览","end"),("播放青铜鼎","narrate"),("挥手","action"),
                          ("请求问候","action"),("停止当前任务","stop"),("去未知坐标","question")]:
            self.assertEqual(self.http.post("/v1/intent",headers=token("VIEWER"),json={"text":text}).json()["intent"],kind)
    def test_multimodal_chain(self):
        path="/v1/gallery/exhibit/"+quote("青铜鼎")
        payload={"data":base64.b64encode((self.folder/"ding.png").read_bytes()).decode()}
        self.assertEqual(self.http.put(path,json=payload,headers=token("ADMIN")).status_code,200)
        payload.update(data=base64.b64encode((self.folder/"view.png").read_bytes()).decode(),session="tourB")
        def detect():
            return self.http.post("/v1/recognize/exhibit",json=payload,headers=token("OPERATOR")).json()
        result=detect()
        self.assertEqual(result["interaction"]["event"],"explanation")
        self.assertEqual(detect()["interaction"]["status"],"duplicate")
        with self.http.websocket_connect("/v1/ws",headers=token("VIEWER")) as ws:
            previous=ws.receive_json()["sequence"]
            result=self.http.post("/v1/events",json={"text":"它的造型","session":"tourB"},headers=token("OPERATOR")).json()
            self.assertTrue(result["evidence"])
            while ws.receive_json()["sequence"]<=previous:
                pass
        self.assertEqual(self.http.delete(path,headers=token("ADMIN")).json()["removed"],1)
    def test_mock_speech_chain_and_echo(self):
        player.control("cancel")
        time.sleep(.5)
        def voice(text):
            return self.http.post("/v1/events",json={"kind":"speech","session":"voice","text":text},headers=token("OPERATOR")).json()
        self.assertEqual(voice("开始导览")["status"],"awaiting_wake")
        self.assertEqual(voice("你好小宇去青铜鼎")["task"]["intent"],"navigate")
        key=self.http.post("/v1/tts",json={"text":"欢迎"},headers=token("OPERATOR")).json()["id"]
        end=time.monotonic()+2
        while not player.active and time.monotonic()<end:
            time.sleep(.01)
        self.assertEqual(voice("你好小宇停止")["status"],"echo_suppressed")
        for action in ["pause","resume","cancel"]:
            self.assertEqual(self.http.post("/v1/tts/control/"+action,headers=token("OPERATOR")).status_code,200)
        status=self.http.get("/v1/tts/jobs/"+key,headers=token("VIEWER")).json()
        self.assertIn("tts_ms",status)
        self.assertEqual(status["backend"],"mock-tone")
    def test_person_greeting_mock(self):
        r=self.http.post("/v1/events",json={"kind":"person","text":"synthetic-id"},headers=token("OPERATOR"))
        self.assertEqual(r.json()["event"],"greeting")
    def test_qa_api(self):
        path="/v1/qa/test"
        for answer in ["入口左边","入口右边"]:
            self.http.put(path,headers=token("ADMIN"),json={"question":"存包柜在哪里","answer":answer}).raise_for_status()
            r=self.http.post("/v1/ask",headers=token("VIEWER"),json={"text":"存包柜在哪里"}).json()
            self.assertEqual(r["answer"],answer)
        self.assertIn("version",self.http.delete(path,headers=token("ADMIN")).json())
    def test_real_gate(self):
        import subprocess,sys
        result=subprocess.run([sys.executable,"-c","import src.settings"],env={**os.environ,"G1_MODE":"real"},capture_output=True)
        self.assertNotEqual(result.returncode,0)
        self.assertIn(b"REAL_LOCKED",result.stderr)
        for hw in ("camera","microphone","speaker"):
            with self.assertRaises(RuntimeError):
                PendingDevice(hw)

    def test_progress_pause_resume_stop(self):
        h=token("OPERATOR")
        body=task()
        self.http.post("/v1/tasks",headers=h,json=body).raise_for_status()
        url="/v1/mock/progress/"+body["request_id"]
        for action,expected in [("pause","paused"),("resume","running"),("stop","cancelled")]:
            self.http.post("/v1/tasks",headers=h,json=task(action,None)).raise_for_status()
            result=self.http.get(url,headers=h).json()
            self.assertTrue(result["simulated"])
            self.assertEqual(result["status"],expected)
