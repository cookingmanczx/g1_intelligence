"""JSONL corpus: wav, reference; optional distance_m, expect_wake, response_ms from paired hardware timestamps."""
import argparse
import json
import math
import re
import statistics
import time
from pathlib import Path
from src.speech.audio import stream, read_wav, wake, synth
def normalize(s):
    return re.sub(r"[^\w]","",s.lower())
def distance(a,b):
    row=list(range(len(b)+1))
    for i,x in enumerate(a,1):
        nxt=[i]
        for j,y in enumerate(b,1):
            nxt.append(min(nxt[-1]+1,row[j]+1,row[j-1]+(x!=y)))
        row=nxt
    return row[-1]
def stats(x):
    if not x:
        return None
    return {"n":len(x),"median_ms":statistics.median(x),"p95_ms":sorted(x)[math.ceil(.95*len(x))-1],"max_ms":max(x)}
def evaluate(manifest):
    rows=[]
    for line in manifest.read_text().splitlines():
        if not line.strip():
            continue
        item=json.loads(line)
        pcm=read_wav((manifest.parent/item["wav"]).read_bytes())
        start=time.perf_counter()
        output="".join(x["text"] for x in stream(pcm[i:i+1600] for i in range(0,len(pcm),1600)) if x["final"])
        asr_ms=(time.perf_counter()-start)*1000
        start=time.perf_counter()
        synth("您好，欢迎参观。")
        rows.append({**item,"hypothesis":output,"asr_ms":asr_ms,"tts_ms":(time.perf_counter()-start)*1000})
    refs=[normalize(x["reference"]) for x in rows]
    if not sum(map(len,refs)):
        raise ValueError("EMPTY_REFERENCE_CORPUS")
    hyps=[normalize(x["hypothesis"]) for x in rows]
    distances={}
    for row in rows:
        if "distance_m" in row and "expect_wake" in row:
            group=distances.setdefault(str(row["distance_m"]),{"positive":0,"detected":0,"negative":0,"false_wake":0})
            found=wake(row["hypothesis"]) is not None
            if row["expect_wake"]:
                group["positive"]+=1
                group["detected"]+=int(found)
            else:
                group["negative"]+=1
                group["false_wake"]+=int(found)
    return {"samples":len(rows),"CER":sum(distance(a,b) for a,b in zip(refs,hyps))/sum(map(len,refs)),
        "utterance_exact_rate":sum(a==b for a,b in zip(refs,hyps))/len(rows),"wake_by_distance":distances,
        "asr_file_inference":stats([r["asr_ms"] for r in rows]),"tts_synthesis":stats([r["tts_ms"] for r in rows]),
        "measured_end_of_speech_to_first_sound":stats([r["response_ms"] for r in rows if "response_ms" in r])}
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("manifest",type=Path)
    print(json.dumps(evaluate(p.parse_args().manifest),ensure_ascii=False,indent=2))
