"""When inputs are supplied, a missing dependency or incorrect output is a failure."""
import os
import unittest
from pathlib import Path
from src.speech.audio import microphone,synth
from src.adapters.media import snapshot
from src.knowledge.store import Knowledge
import tempfile
class Field(unittest.TestCase):
    def test_camera(self):
        if not os.getenv("G1_USB_TEST"):
            self.skipTest("未配置 USB 摄像头 G1_USB_TEST，例如 usb:0")
        self.assertGreater(snapshot(os.environ["G1_USB_TEST"]).width,0)
    def test_microphone_and_speaker(self):
        if os.getenv("G1_AUDIO_TEST")!="1":
            self.skipTest("未启用实际录音和播音设备测试")
        import sounddevice as sd
        import io,wave
        self.assertGreater(sum(len(frame) for frame in microphone(1)),0)
        with wave.open(io.BytesIO(synth("设备测试")),"rb") as w:
            with sd.RawOutputStream(samplerate=w.getframerate(),channels=w.getnchannels(),dtype="int16") as output:
                output.write(w.readframes(w.getnframes()))
    def test_optional_llm_live(self):
        if not os.getenv("TEST_LLM_BASE"):
            self.skipTest("未提供已启动的推理服务 TEST_LLM_BASE 和 LLM_MODEL")
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{"LLM_BASE":os.environ["TEST_LLM_BASE"]}):
            kb=Knowledge(Path(d)/"kb.sqlite")
            kb.put("test","测试导览开放时间为上午九点。")
            answer=kb.ask("导览开放时间",True)
            self.assertEqual(answer["backend"],"llm-extractive")
            self.assertTrue(answer["evidence"])
    def test_optional_search_live(self):
        if not os.getenv("TEST_SEARCH_URL"):
            self.skipTest("未提供支持 JSON 的 SearXNG 服务 TEST_SEARCH_URL")
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{"SEARCH_URL":os.environ["TEST_SEARCH_URL"]}):
            kb=Knowledge(Path(d)/"kb.sqlite")
            answer=kb.ask("ROS 2 Humble",True)
            self.assertTrue(answer["evidence"])
            self.assertTrue(answer["evidence"][0]["source"].startswith(("http://","https://")))
