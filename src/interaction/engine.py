import hashlib
import json
import logging
import sqlite3
import threading
import time
from collections import deque
from datetime import datetime, timezone
from uuid import uuid4
from src.robot.progress import MockProgress
from src.robot.tasks import Task, check, parse
from src.settings import CATALOG, STATE
from src.speech.audio import wake

class Engine:
    def __init__(self,kb,player):
        self.kb,self.player=kb,player
        self.lock=threading.RLock()
        self.context={}
        self.seen={}
        self.events=deque(maxlen=100)
        self.event_sink=None
        self.seq=0
        self.progress=MockProgress()
        with self.db() as db:
            self.progress.init_db(db)
            db.execute("CREATE TABLE IF NOT EXISTS receipts(id TEXT PRIMARY KEY, body TEXT, result TEXT)")

    def db(self):
        return sqlite3.connect(STATE/"receipts.sqlite")

    def submit(self,task,role):
        check(task,role)
        key=str(task.request_id)
        body=task.model_dump_json()
        with self.lock,self.db() as db:
            row=db.execute("SELECT body,result FROM receipts WHERE id=?",(key,)).fetchone()
            if row:
                if row[0]!=body:
                    raise ValueError("REQUEST_ID_CONFLICT")
                return json.loads(row[1])
            receipt={"status":"simulated","task":task.model_dump(mode="json"),"dispatch":"mock-scheduler"}
            if task.intent=="narrate":
                receipt["speech_id"]=self.player.add(CATALOG["narrations"][task.target],2)
            if task.intent in {"pause","resume","stop","end"}:
                self.player.control({"end":"cancel","stop":"cancel"}.get(task.intent,task.intent))
            self.progress.update(db,task)
            db.execute("INSERT INTO receipts VALUES(?,?,?)",(key,body,json.dumps(receipt)))
            return receipt

    def event(self,kind,text,session,role):
        start=time.monotonic()
        with self.lock:
            self.seen={k:v for k,v in self.seen.items() if v>start}
            self.context={k:v for k,v in self.context.items() if v[0]>start}
            key=(session,kind,text,role)
            if key in self.seen:
                return {"status":"duplicate"}
            if kind=="speech":
                if self.player.muted():
                    return {"status":"echo_suppressed"}
                command=wake(text)
                if command is None and not self.context.get((session,"wake")):
                    return {"status":"awaiting_wake"}
                self.context[session,"wake"]=(start+12,True)
                if command is not None:
                    text=command
                if not text:
                    return {"status":"awake"}
            if kind=="person":
                result={"speech_id":self.player.add("您好，欢迎参观。",4,start),"event":"greeting"}
            elif kind=="exhibit":
                if text not in CATALOG["narrations"]:
                    raise ValueError("UNKNOWN_EXHIBIT")
                self.context[session,"subject"]=(start+90,text)
                result={"speech_id":self.player.add(CATALOG["narrations"][text],5,start),"event":"explanation"}
            else:
                intent,target=parse(text)
                if intent=="question":
                    subject=self.context.get((session,"subject"),(0,""))[1]
                    query=text.replace("它",subject) if subject else text
                    answer=self.kb.ask(query)
                    result={**answer,"speech_id":self.player.add(answer["answer"],3,start)}
                else:
                    task=Task(request_id=uuid4(),tour_id=session,issued_at=datetime.now(timezone.utc),ttl_ms=5000,
                              intent=intent,target=target,map_version=CATALOG["map_version"])
                    result=self.submit(task,role)
            self.seen[key]=start+(8 if kind in {"person","exhibit"} else 1)
            self.seq+=1
            summary={"seq":self.seq,"kind":kind,"at":datetime.now(timezone.utc).isoformat(),
                     "elapsed_ms":round((time.monotonic()-start)*1000,2)}
            self.events.append(summary)
            if self.event_sink and kind in {"speech","exhibit","person"}:
                details = {"kind":kind,"event":result.get("event",kind)}
                task_info = result.get("task", {})
                if task_info:
                    details.update(intent=task_info["intent"],target=task_info["target"],
                                   request_id=task_info["request_id"],simulated=True)
                self.event_sink(kind, None, details)
            logging.getLogger("g1.events").info(json.dumps(summary))
            return {**result,**summary}
