"""Mock C scheduler progress for contract development, measured in wall-clock seconds."""
import time
from datetime import datetime,timezone

class MockProgress:
    def init_db(self,db):
        db.execute("""CREATE TABLE IF NOT EXISTS progress(
            id TEXT PRIMARY KEY,tour TEXT,phase TEXT,started REAL,remaining REAL)""")

    def update(self,db,task):
        now=time.time()
        tour=task.tour_id
        db.execute("UPDATE progress SET phase='done',remaining=0 WHERE phase='running' AND started+remaining<=?",(now,))
        if task.intent=="pause":
            db.execute("UPDATE progress SET phase='paused',remaining=max(0,remaining-?+started) WHERE tour=? AND phase='running'",(now,tour))
        elif task.intent=="resume":
            db.execute("UPDATE progress SET phase='running',started=? WHERE tour=? AND phase='paused'",(now,tour))
        elif task.intent in {"end","stop"}:
            db.execute("UPDATE progress SET phase='cancelled' WHERE tour=? AND phase IN ('paused','running')",(tour,))
        duration=2. if task.intent in {"navigate","action","narrate","start"} else 0.
        db.execute("INSERT INTO progress VALUES(?,?,?,?,?)",(str(task.request_id),tour,"running" if duration else "done",now,duration))

    def get(self,db,key):
        row=db.execute("SELECT tour,phase,started,remaining FROM progress WHERE id=?",(str(key),)).fetchone()
        if not row:
            return None
        tour,phase,start,remaining=row
        if phase=="running":
            remaining=max(0,remaining-max(0,time.time()-start))
            if remaining==0:
                phase="done"
        return {"protocol":"1.0","request_id":str(key),"tour_id":tour,"status":phase,"simulated":True,
                "fraction":max(0,min(1,1-remaining/2)),"error_code":None,"at":datetime.now(timezone.utc).isoformat()}
