import unittest
from tests.test_acceptance import token
from fastapi.testclient import TestClient
from src.api.main import app,player

class Candidate(unittest.TestCase):
    def test_c_backend(self):
        with TestClient(app) as http:
            op=token("OPERATOR")
            body={"request_id":"bridge-demo-1","text":"去展厅入口"}
            self.assertEqual(http.post("/v1/intents/parse",json=body).status_code,401)
            evt=http.post("/v1/intents/parse",json=body,headers=op).json()
            self.assertEqual(evt["intent"],"navigate")
            self.assertEqual(evt["point_id"],"entrance")
            self.assertEqual(http.post("/v1/intents/parse",json=body,headers=op).json(),evt)
            self.assertEqual(http.post("/v1/intents/parse",json={**body,"text":"挥手"},headers=op).status_code,409)
            with http.websocket_connect("/v1/events",headers=op) as socket:
                while socket.receive_json()["event_id"]!=evt["event_id"]:
                    pass
            player.control("pause")
            try:
                ids=[]
                for i in range(2):
                    data={"request_id":f"say-{i}","text":"你好","language":"zh-CN"}
                    path="/v1/speech/tasks"
                    r=http.post(path,json=data,headers=op).json()
                    self.assertEqual(r,http.post(path,json=data,headers=op).json())
                    ids.append(r["speech_task_id"])
                self.assertEqual(http.post(path+"/"+ids[0]+"/cancel",headers=op).json()["state"],"cancelled")
                self.assertNotEqual(http.get(path+"/"+ids[1],headers=op).json()["state"],"cancelled")
            finally:
                player.control("cancel")
            reply=http.post("/v1/qa",json={"request_id":"qa-1","question":"青铜鼎的造型"},headers=op).json()
            self.assertTrue(reply["sources"])
            self.assertTrue(reply["knowledge_version"])
