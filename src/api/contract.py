"""B/C candidate gateway. All task decisions remain with C."""
import asyncio
from collections import deque, OrderedDict
from datetime import datetime, timezone
from hashlib import sha256
from threading import RLock
from typing import Literal
from uuid import uuid4
from fastapi import Depends, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field
from src.robot.tasks import parse


class Ticket(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")


class Utterance(Ticket):
    text: str = Field(min_length=1, max_length=2000)


class Speech(Utterance):
    language: Literal["zh-CN"] = "zh-CN"


class Question(Ticket):
    question: str = Field(min_length=1, max_length=2000)


def mount(app, auth, operator, role_for, kb, player, engine):
    guard = RLock()
    recent = OrderedDict()
    events = deque(maxlen=256)
    seq = 0

    def publish(source, confidence, details):
        nonlocal seq
        with guard:
            seq += 1
            event = {"sequence": seq, "event_id": uuid4().hex,
                     "timestamp": datetime.now(timezone.utc).isoformat(),
                     "source": source, "confidence": confidence, **details}
            events.append(event)
            return event

    # Vision and speech events carry no images, embeddings, or raw audio.
    engine.event_sink = publish

    def once(route, data, make):
        key = (route, data.request_id)
        fingerprint = sha256(data.model_dump_json().encode()).digest()
        with guard:
            if key in recent:
                digest, reply = recent[key]
                if digest != fingerprint:
                    raise HTTPException(409, "REQUEST_ID_CONFLICT")
                return reply
            reply = make()
            recent[key] = fingerprint, reply
            if len(recent) > 1024:
                recent.popitem(last=False)
            return reply

    @app.post("/v1/intents/parse")
    def intent(data: Utterance, role=Depends(operator)):
        def make():
            name, target = parse(data.text)
            labels = {"start":"start_tour", "end":"end_tour", "pause":"pause_tour",
                      "resume":"resume_tour", "stop":"request_stop", "narrate":"speak"}
            body = {"api_version":"1.0.0", "intent":labels.get(name, name)}
            if name == "navigate":
                body["point_id"] = target
            if name == "action":
                body["action_id"] = target
            if name in {"question","narrate"}:
                body["text"] = data.text
            evt = publish("intent", 0.0 if name=="question" else 1.0, body)
            return {k:v for k,v in evt.items() if k not in {"sequence","source"}}
        return once("intent", data, make)

    @app.post("/v1/speech/tasks")
    def say(data: Speech, role=Depends(operator)):
        return once("speech", data, lambda: {"speech_task_id":player.add(data.text),"state":"accepted"})

    def job(key, cancel=False):
        with player.lock:
            row = player.jobs.get(key)
            if row is None:
                raise HTTPException(404,"UNKNOWN_JOB")
            if cancel and row["status"] in {"queued","playing","synthesizing"}:
                row["status"] = "cancelled"
            return {"speech_task_id":key,"state":row["status"],"backend":row["backend"]}

    @app.get("/v1/speech/tasks/{key}")
    def status(key: str, role=Depends(auth)):
        return job(key)

    @app.post("/v1/speech/tasks/{key}/cancel")
    def cancel(key: str, role=Depends(operator)):
        return job(key, True)

    @app.post("/v1/qa")
    def answer(data: Question, role=Depends(auth)):
        reply = kb.ask(data.question)
        with kb.db() as db:
            current = db.execute("SELECT COALESCE(MAX(rev),0) FROM revision").fetchone()[0]
        return {"answer":reply["answer"], "sources":reply["evidence"],"knowledge_version":str(current)}

    @app.websocket("/v1/events")
    async def subscribe(socket: WebSocket):
        try:
            role_for(socket.headers.get("authorization","").removeprefix("Bearer "))
        except HTTPException:
            await socket.close(code=1008)
            return
        await socket.accept()
        last = 0
        try:
            while True:
                with guard:
                    batch = [e for e in events if e["sequence"] > last]
                for event in batch:
                    await socket.send_json(event)
                    last = event["sequence"]
                try:
                    msg = await asyncio.wait_for(socket.receive(), timeout=.2)
                    if msg["type"] == "websocket.disconnect":
                        return
                except asyncio.TimeoutError:
                    pass
        except WebSocketDisconnect:
            return
