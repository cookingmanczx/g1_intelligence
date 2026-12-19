import asyncio
import base64
import hmac
import logging
import os
import time
from typing import Literal
from uuid import UUID
from fastapi import FastAPI, Depends, Header, HTTPException, WebSocket, Response
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import binascii, wave, subprocess
from zipfile import BadZipFile
from pydantic import BaseModel, ConfigDict, Field
from src.interaction.engine import Engine
from src.knowledge.store import Knowledge,extract
from src.robot.tasks import Task,parse
from src.settings import ROOT, STATE, MODE
from src.speech.audio import read_wav,stream,synth
from src.speech.player import Player
from src.vision.gallery import Gallery,decode

app=FastAPI(title="G1 智能交互",version="1.0")
kb=Knowledge()
gallery=Gallery()
player=Player(MODE=="mock")
engine=Engine(kb,player)
logger=logging.getLogger("g1.events")
logger.setLevel(logging.INFO)
from logging.handlers import RotatingFileHandler
logger.addHandler(RotatingFileHandler(STATE/"events.log",maxBytes=500000,backupCount=2))
if not kb.search("青铜鼎") and not kb.db().execute("SELECT 1 FROM revision LIMIT 1").fetchone():
    kb.put("demo/guide.md",(ROOT/"data/guide.md").read_text())

def role_for(token):
    for role in ("admin","operator","viewer"):
        secret=os.getenv("G1_"+role.upper()+"_TOKEN","")
        if secret and hmac.compare_digest(secret.encode(),token.encode()):
            return role
    raise HTTPException(401,"BAD_TOKEN")

bearer=HTTPBearer(auto_error=False)
def auth(credentials:HTTPAuthorizationCredentials | None=Depends(bearer)):
    return role_for(credentials.credentials if credentials else "")

def admin(role=Depends(auth)):
    if role!="admin":
        raise HTTPException(403,"ADMIN_REQUIRED")

def operator(role=Depends(auth)):
    if role=="viewer":
        raise HTTPException(403,"OPERATOR_REQUIRED")
    return role

def handle_error(req,e):
    code=403 if isinstance(e,PermissionError) else 408 if isinstance(e,TimeoutError) else 503 if isinstance(e,(RuntimeError,ImportError,OSError)) else 422
    return JSONResponse(status_code=code,content={"detail":str(e)[:140]})
for cls in (binascii.Error,wave.Error,EOFError,BadZipFile,subprocess.SubprocessError,ValueError,RuntimeError,ImportError,OSError,PermissionError,TimeoutError):
    app.add_exception_handler(cls,handle_error)

class Input(BaseModel):
    model_config=ConfigDict(extra="forbid")
class Text(Input):
    text:str=Field(min_length=1,max_length=2000)
class Query(Text):
    online:bool=False
class Event(Text):
    kind:Literal["web","speech","person","exhibit"]="web"
    session:str=Field(default="demo",min_length=1,max_length=64)
class Blob(Input):
    data:str=Field(min_length=4,max_length=12000000)
    def raw(self):
        return base64.b64decode(self.data,validate=True)
class QA(Input):
    question:str=Field(min_length=1,max_length=500)
    answer:str=Field(min_length=1,max_length=2000)
class Reference(Blob):
    consent:str=Field(default="",max_length=120)
class ImageQuery(Blob):
    session:str=Field(default="demo",min_length=1,max_length=64)

@app.get("/health")
def health():
    return {"mode":MODE,"protocol":"1.0","real_locked":True,"scheduler":"mock"}
@app.get("/v1/state")
def state(role=Depends(auth)):
    return {**health(),"muted":player.muted(),"paused":player.paused,"sequence":engine.seq}
@app.websocket("/v1/ws")
async def ws(socket:WebSocket):
    try:
        role_for(socket.headers.get("authorization","").removeprefix("Bearer "))
    except HTTPException:
        await socket.close(code=1008)
        return
    await socket.accept()
    last=None
    from starlette.websockets import WebSocketDisconnect
    try:
        while True:
            snapshot=state()
            if snapshot!=last:
                last=snapshot
                with engine.lock:
                    events=list(engine.events)
                await socket.send_json({**snapshot,"events":events})
            try:
                message=await asyncio.wait_for(socket.receive(),timeout=.2)
                if message["type"]=="websocket.disconnect":
                    return
            except asyncio.TimeoutError:
                pass
    except WebSocketDisconnect:
        return

@app.post("/v1/intent")
def intent(data:Text,role=Depends(auth)):
    name,target=parse(data.text)
    return {"intent":name,"target":target}
@app.post("/v1/tasks")
def submit(data:Task,role=Depends(operator)):
    return engine.submit(data,role)
@app.post("/v1/events")
def event(data:Event,role=Depends(operator)):
    return engine.event(data.kind,data.text,data.session,role)
@app.put("/v1/gallery/{kind}/{identity}")
def enroll(kind:Literal["person","exhibit"],identity:str,data:Reference,role=Depends(admin)):
    gallery.enroll(kind,identity,decode(data.raw()),data.consent)
    return {"stored":True}
@app.delete("/v1/gallery/{kind}/{identity}")
def forget(kind:Literal["person","exhibit"],identity:str,role=Depends(admin)):
    return {"removed":gallery.delete(kind,identity)}
@app.post("/v1/recognize/{kind}")
def recognize(kind:Literal["person","exhibit"],data:ImageQuery,role=Depends(operator)):
    result=gallery.match(kind,decode(data.raw()))
    if result["id"]:
        result["interaction"]=engine.event(kind,result["id"],data.session,role)
    return result
@app.put("/v1/documents/{name}")
def ingest(name:str,data:Blob,role=Depends(admin)):
    return {"version":kb.put("doc/"+name,extract(name,data.raw()))}
@app.put("/v1/qa/{key}")
def qa(key:str,data:QA,role=Depends(admin)):
    return {"version":kb.put("qa/"+key,data.answer,data.question)}
@app.delete("/v1/qa/{key}")
def delete_qa(key:str,role=Depends(admin)):
    return {"version":kb.put("qa/"+key,None)}
@app.get("/v1/search")
def search(q:str,version:int|None=None,role=Depends(auth)):
    return kb.search(q,version)
@app.post("/v1/ask")
def ask(data:Query,role=Depends(auth)):
    return kb.ask(data.text,data.online)
@app.post("/v1/asr")
def asr(data:Blob,role=Depends(operator)):
    pcm=read_wav(data.raw())
    start=time.monotonic()
    parts=list(stream((pcm[i:i+1600] for i in range(0,len(pcm),1600)),player.muted))
    return {"text":"".join(p["text"] for p in parts if p["final"]),"asr_ms":(time.monotonic()-start)*1000}
@app.post("/v1/tts/wav")
def tts(data:Text,role=Depends(operator)):
    return Response(synth(data.text,MODE=="mock"),media_type="audio/wav")
@app.post("/v1/tts")
def say(data:Text,role=Depends(operator)):
    return {"id":player.add(data.text)}
@app.get("/v1/tts/jobs/{key}")
def job(key:UUID,role=Depends(auth)):
    with player.lock:
        if str(key) not in player.jobs:
            raise HTTPException(404,"UNKNOWN_JOB")
        return dict(player.jobs[str(key)])
@app.post("/v1/tts/control/{action}")
def control(action:Literal["pause","resume","cancel"],role=Depends(operator)):
    player.control(action)
    return {"status":action}

@app.get("/v1/mock/progress/{request_id}")
def progress(request_id:UUID,role=Depends(auth)):
    with engine.db() as db:
        result=engine.progress.get(db,request_id)
    if result is None:
        raise HTTPException(404,"UNKNOWN_REQUEST")
    return result

from src.api.contract import mount
mount(app, auth, operator, role_for, kb, player, engine)
