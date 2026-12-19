"""Client uses loopback by default and never accepts server-side file paths."""
import argparse
import base64
import io
import json
import os
import urllib.request
from pathlib import Path
from src.adapters.media import snapshot,frames

def call(path,payload=None,admin=False,method=None):
    key=os.environ["G1_ADMIN_TOKEN" if admin else "G1_OPERATOR_TOKEN"]
    req=urllib.request.Request("http://127.0.0.1:"+os.getenv("G1_PORT","8765")+path,
        data=json.dumps(payload).encode() if payload is not None else None, method=method,
        headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"})
    with urllib.request.urlopen(req,timeout=45) as result:
        return json.load(result)

def main():
    p=argparse.ArgumentParser()
    sub=p.add_subparsers(dest="command",required=True)
    v=sub.add_parser("vision")
    v.add_argument("source",help="image/video path or usb:0")
    v.add_argument("--kind",choices=["person","exhibit"],default="exhibit")
    v.add_argument("--enroll")
    v.add_argument("--stream",action="store_true",help="持续识别视频或 USB 流")
    v.add_argument("--fps",type=int,default=2)
    v.add_argument("--consent",default="")
    a=sub.add_parser("speech")
    a.add_argument("source",help="mic | WAV path")
    a.add_argument("--seconds",type=int,default=12)
    k=sub.add_parser("rag")
    k.add_argument("text")
    k.add_argument("--online",action="store_true")
    e=sub.add_parser("event")
    e.add_argument("text")
    args=p.parse_args()
    if args.command=="vision":
        if args.stream:
            if args.enroll:
                p.error("参考图录入使用单帧")
            for frame in frames(args.source,args.fps):
                buf=io.BytesIO()
                frame.save(buf,"JPEG",quality=94)
                result=call(f"/v1/recognize/{args.kind}",{"data":base64.b64encode(buf.getvalue()).decode()})
                print(json.dumps(result,ensure_ascii=False),flush=True)
            return
        out=io.BytesIO()
        snapshot(args.source).save(out,"JPEG",quality=94)
        payload={"data":base64.b64encode(out.getvalue()).decode()}
        if args.enroll:
            from urllib.parse import quote
            payload["consent"]=args.consent
            result=call(f"/v1/gallery/{args.kind}/"+quote(args.enroll,safe=""),payload,True,"PUT")
        else:
            result=call(f"/v1/recognize/{args.kind}",payload)
    elif args.command=="speech":
        from src.speech.audio import microphone,read_wav,stream
        if args.source=="mic":
            chunks=microphone(args.seconds)
        else:
            pcm=read_wav(Path(args.source).read_bytes())
            chunks=(pcm[i:i+1600] for i in range(0,len(pcm),1600))
        # Query the single playback owner to gate microphone frames, fail closed on disconnection.
        def muted():
            return args.source=="mic" and call("/v1/state")["muted"]
        for part in stream(chunks,muted):
            if part["text"]:
                print(json.dumps(part,ensure_ascii=False),flush=True)
                if part["final"]:
                    print(call("/v1/events",{"kind":"speech","text":part["text"]}))
        return
    elif args.command=="rag":
        result=call("/v1/ask",{"text":args.text,"online":args.online})
    else:
        result=call("/v1/events",{"kind":"web","text":args.text})
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=="__main__":
    main()
