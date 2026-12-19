import io
import json
import os
import shutil
import subprocess
import tempfile
import time
import wave
from functools import lru_cache
from pathlib import Path
import numpy as np
from src.settings import ROOT

RATE = 16000

def wav_bytes(samples, rate=RATE):
    buf = io.BytesIO()
    with wave.open(buf,"wb") as w:
        w.setparams((1,2,rate,0,"NONE",""))
        w.writeframes(np.asarray(samples,dtype="<i2").tobytes())
    return buf.getvalue()

def read_wav(raw):
    with wave.open(io.BytesIO(raw),"rb") as w:
        if (w.getnchannels(), w.getsampwidth(),w.getframerate()) != (1,2,RATE):
            raise ValueError("EXPECTED_MONO_PCM16_16000")
        data = w.readframes(w.getnframes())
        if not data or len(data)!=2*w.getnframes():
            raise ValueError("TRUNCATED_WAV")
    return data

def preprocess(raw):
    a = np.frombuffer(raw,"<i2").astype(np.float32)
    if not len(a):
        return b"", False
    a -= a.mean()
    rms = float(np.sqrt((a*a).mean()))
    # Soft amplitude gate. Keep timing and silence for ASR endpoint detection.
    a *= np.clip((np.abs(a)-55)/180,0,1)
    return np.clip(a,-32768,32767).astype("<i2").tobytes(), rms >= 160

@lru_cache(maxsize=1)
def asr_model():
    path = Path(os.getenv("VOSK_MODEL", ROOT / "models/vosk-model-small-cn-0.22"))
    if not (path / "am/final.mdl").is_file():
        raise RuntimeError("ASR_MODEL_REQUIRED")
    from vosk import Model
    return Model(str(path))

def stream(chunks, muted=lambda:False):
    from vosk import KaldiRecognizer
    rec = KaldiRecognizer(asr_model(), RATE)
    started = time.monotonic()
    for raw in chunks:
        if muted():
            rec.Reset()
            continue
        clean, voiced = preprocess(raw)
        final = rec.AcceptWaveform(clean)
        text = json.loads(rec.Result() if final else rec.PartialResult()).get("text" if final else "partial","")
        yield {"text":text.replace(" ",""),"final":bool(final),"vad":voiced,"asr_ms":round((time.monotonic()-started)*1000,1)}
    yield {"text":json.loads(rec.FinalResult())["text"].replace(" ",""),"final":True,"asr_ms":round((time.monotonic()-started)*1000,1)}

def microphone(seconds=10):
    import sounddevice as sd
    with sd.RawInputStream(samplerate=RATE,channels=1,dtype="int16",blocksize=800) as device:
        for _ in range(int(seconds*20)):
            block, overflow = device.read(800)
            if overflow:
                raise RuntimeError("MIC_OVERFLOW")
            yield bytes(block)

def wake(text):
    word = os.getenv("WAKE_WORD","你好小宇")
    if word and word in text:
        return text.split(word,1)[1].lstrip("，, ")
    return None

def synth(text, mock=False):
    if mock:
        t = np.arange(3200) / RATE
        return wav_bytes(1200*np.sin(2*np.pi*380*t))
    binary = shutil.which("espeak-ng")
    if not binary:
        raise RuntimeError("ESPEAK_NG_REQUIRED")
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp)/"speech.wav"
        subprocess.run([binary,"-v","cmn","-w",str(path),"--stdin"],input=text.encode(),capture_output=True,check=True,timeout=35)
        return path.read_bytes()
