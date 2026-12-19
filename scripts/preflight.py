import argparse
import datetime
import json
import os
import platform
import secrets
import sys
import tempfile
import time
import unittest
from pathlib import Path
from importlib import metadata
class Evidence(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.rows=[]
    def startTest(self,test):
        super().startTest(test)
        self.start=time.perf_counter()
    def row(self,test,state,detail=""):
        self.rows.append({"test":test.id(),"status":state,"details":detail,"ms":round((time.perf_counter()-self.start)*1000,2)})
    def addSuccess(self,t):
        super().addSuccess(t)
        self.row(t,"PASS")
    def addSkip(self,t,reason):
        super().addSkip(t,reason)
        self.row(t,"SKIP",reason)
    def addFailure(self,t,e):
        super().addFailure(t,e)
        self.row(t,"FAIL",self.failures[-1][1])
    def addError(self,t,e):
        super().addError(t,e)
        self.row(t,"FAIL",self.errors[-1][1])

def main():
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=["mock","offline","real"])
    p.add_argument("--out",type=Path)
    args=p.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        os.environ.update(G1_MODE=args.mode,G1_STATE=folder,LLM_BASE="",SEARCH_URL="")
        for role in ("ADMIN","OPERATOR","VIEWER"):
            os.environ["G1_"+role+"_TOKEN"]=secrets.token_hex(32)
        result=Evidence()
        if args.mode=="real":
            rows=[{"test":"real.hardware_acceptance","status":"SKIP","details":"REAL_LOCKED，尚未接入机器人和三方调度"}]
        else:
            group="tests.test_business.Mock" if args.mode=="mock" else "tests.test_acceptance.Offline"
            suite=unittest.defaultTestLoader.loadTestsFromName(group)
            if args.mode=="mock":
                suite.addTests(unittest.defaultTestLoader.loadTestsFromName("tests.test_candidate.Candidate"))
            if args.mode=="offline":
                suite.addTests(unittest.defaultTestLoader.loadTestsFromName("tests.test_field.Field"))
            suite.run(result)
            rows=result.rows
        report={"utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),"mode":args.mode,"python":platform.python_version(),
            "platform":platform.platform(),"dependencies":{n:metadata.version(n) for n in ("fastapi","numpy","Pillow","pydantic","uvicorn","httpx","pypdf","python-docx")},
            "counts":{k:sum(r["status"]==k for r in rows) for k in ("PASS","FAIL","SKIP")},"tests":rows}
        dest=args.out or Path("logs")/(args.mode+"-preflight.json")
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_text(json.dumps(report,ensure_ascii=False,indent=2))
        for row in rows:
            print(row["status"],row["test"],row["details"])
        print(report["counts"],dest)
        return 1 if report["counts"]["FAIL"] else 0
if __name__=="__main__":
    sys.exit(main())
