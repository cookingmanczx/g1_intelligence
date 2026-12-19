"""Independent startup probes, separate from authorized human accuracy tests."""
import io
import json
from pathlib import Path
import subprocess
import sys
import wave
from PIL import Image
from src.settings import ROOT
from src.speech.audio import synth, stream
from src.vision.gallery import Gallery

def audio():
    text="欢迎参观青铜鼎"
    wav=synth(text)
    pcm=subprocess.run(["ffmpeg","-loglevel","error","-i","pipe:0","-ar","16000","-ac","1","-f","s16le","pipe:1"],
                       input=wav,capture_output=True,timeout=20,check=True).stdout
    if not pcm:
        raise ValueError("empty PCM")
    parts=stream(pcm[i:i+1600] for i in range(0,len(pcm),1600))
    actual="".join(p["text"] for p in parts if p["final"])
    if not actual.strip():
        raise ValueError("ASR returned empty transcript")
    return {"reference":text,"hypothesis":actual,"input":"synthetic Mandarin; pipeline smoke only"}

def face():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        g=Gallery(Path(d)/"test.sqlite")
        try:
            g.feature("person",Image.new("RGB",(320,320)))
        except ValueError as exc:
            if str(exc)=="EXPECTED_ONE_FACE":
                return "loaded detector/recognizer; rejected blank frame"
            raise
        raise ValueError("Blank image unexpectedly accepted")

def main():
    rows={}
    for name,test in (("synthetic_tts_asr",audio),("face_models",face)):
        try:
            rows[name]={"status":"PASS","details":test()}
        except Exception as exc:
            rows[name]={"status":"FAIL","details":f"{type(exc).__name__}: {exc}"}
    Path(sys.argv[1]).write_text(json.dumps(rows,ensure_ascii=False,indent=2))
    print(json.dumps(rows,ensure_ascii=False))
    return int(any(row["status"]=="FAIL" for row in rows.values()))
if __name__=="__main__":
    sys.exit(main())
