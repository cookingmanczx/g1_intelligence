import io
import queue
import threading
import time
import uuid
import wave
from collections import OrderedDict
from src.speech.audio import synth

class Player:
    def __init__(self, mock):
        self.mock = mock
        self.pending = queue.PriorityQueue(64)
        self.jobs = OrderedDict()
        self.lock = threading.RLock()
        self.paused = False
        self.active = False
        self.quiet_at = 0.
        self.worker = threading.Thread(target=self.run,daemon=True)
        self.worker.start()

    def add(self, text, priority=5, event_start=None):
        with self.lock:
            if self.pending.full():
                raise ValueError("QUEUE_FULL")
            key = str(uuid.uuid4())
            self.jobs[key] = {"id":key,"status":"queued","backend":"mock-tone" if self.mock else "espeak-ng"}
            self.pending.put_nowait((priority,time.monotonic_ns(),key,text,event_start))
            for old in list(self.jobs):
                if len(self.jobs)>192 and self.jobs[old]["status"] in {"done","error","cancelled"}:
                    del self.jobs[old]
            return key

    def control(self, action):
        with self.lock:
            if action=="cancel":
                for job in self.jobs.values():
                    if job["status"] in {"queued","playing","synthesizing"}:
                        job["status"]="cancelled"
                self.paused=False
            else:
                self.paused=action=="pause"
                if self.paused:
                    self.quiet_at=time.monotonic()+.35

    def muted(self):
        return (self.active and not self.paused) or time.monotonic()<self.quiet_at

    def run(self):
        while True:
            _,_,key,text,event_start = self.pending.get()
            output = None
            try:
                with self.lock:
                    job=self.jobs.get(key)
                    if not job or job["status"]=="cancelled":
                        continue
                    job["status"]="synthesizing"
                start=time.monotonic()
                raw=synth(text,self.mock)
                job["tts_ms"]=round((time.monotonic()-start)*1000,1)
                with wave.open(io.BytesIO(raw),"rb") as w:
                    with self.lock:
                        if job["status"]=="cancelled":
                            continue
                        job["status"]="playing"
                    if not self.mock:
                        import sounddevice as sd
                        output=sd.RawOutputStream(samplerate=w.getframerate(),channels=1,dtype="int16")
                        output.start()
                    self.active=True
                    while job["status"]!="cancelled":
                        if self.paused:
                            time.sleep(.025)
                            continue
                        block=w.readframes(400)
                        if not block:
                            break
                        if event_start is not None and 'event_to_first_block_ms' not in job:
                            job['event_to_first_block_ms']=round((time.monotonic()-event_start)*1000,2)
                        if output:
                            output.write(block)
                        else:
                            time.sleep(len(block)/2/w.getframerate())
                    with self.lock:
                        if job["status"]!="cancelled":
                            job["status"]="done"
            except Exception as error:
                job.update(status="error",error=type(error).__name__+": "+str(error)[:100])
            finally:
                try:
                    if output:
                        output.abort()
                        output.close()
                finally:
                    self.quiet_at=time.monotonic()+.35
                    self.active=False
                    self.pending.task_done()
