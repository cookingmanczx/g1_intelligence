"""Explicit, bounded local AV capture for existing B pipeline. No robot control or automatic recording."""
import argparse,math,os,sys,time,wave,struct,subprocess,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def private_path(name):
    base=(ROOT/'private').resolve();p=(ROOT/name).resolve()
    if not p.is_relative_to(base):raise ValueError('Output/input must be under B private/')
    p.parent.mkdir(parents=True,exist_ok=True);return p

def save_bytes(p,data):
    fd=os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    with os.fdopen(fd,'wb') as f:f.write(data)

def wav_info(p):
    with wave.open(str(p),'rb') as w:
        n=w.getnframes();rate=w.getframerate();ch=w.getnchannels();sw=w.getsampwidth()
        if not 0<n<=rate*120 or not 8000<=rate<=96000 or ch not in (1,2) or sw!=2:raise ValueError('Require bounded PCM16 WAV (<=120s, mono/stereo)')
        raw=w.readframes(n)
    if len(raw)!=n*ch*sw:raise ValueError('truncated WAV')
    import array
    samples=array.array('h');samples.frombytes(raw)
    if sys.byteorder!='little':samples.byteswap()
    rms=math.sqrt(sum(x*x for x in samples)/len(samples));return dict(seconds=n/rate,rate=rate,channels=ch,rms=round(rms,2),clip_fraction=sum(abs(x)>=32760 for x in samples)/len(samples),asr_16k_mono=(rate==16000 and ch==1))

def record(p,dev,duration):
    import sounddevice as sd
    if p.exists():raise FileExistsError(p)
    sd.check_input_settings(device=dev,channels=1,dtype='int16',samplerate=16000)
    data=sd.rec(int(duration*16000),samplerate=16000,channels=1,dtype='int16',device=dev,blocking=True)
    fd=os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    with os.fdopen(fd,'wb') as f:
        with wave.open(f,'wb') as w:w.setparams((1,2,16000,0,'NONE','not compressed'));w.writeframes(data.astype('<i2',copy=False).tobytes())
    return wav_info(p)

def play(p,dev):
    import sounddevice as sd
    info=wav_info(p)
    with wave.open(str(p),'rb') as w:raw=w.readframes(w.getnframes())
    sd.check_output_settings(device=dev,channels=info['channels'],dtype='int16',samplerate=info['rate'])
    with sd.RawOutputStream(device=dev,samplerate=info['rate'],channels=info['channels'],dtype='int16') as stream:stream.write(raw)
    return {'playback_call_completed':True,'audible_verified':False,'device':dev}

def camera(p,index):
    import cv2
    if p.exists():raise FileExistsError(p)
    cap=cv2.VideoCapture(index)
    try:
        if not cap.isOpened():raise RuntimeError('camera unavailable; inspect WSL device / permissions')
        ok,frame=cap.read()
        if not ok or frame is None or not frame.size:raise RuntimeError('no frame')
        ok,enc=cv2.imencode('.jpg',frame)
        if not ok:raise RuntimeError('JPEG encoding failed')
        save_bytes(p,enc.tobytes());return {'width':int(frame.shape[1]),'height':int(frame.shape[0]),'source':'local USB camera','file':str(p)}
    finally:cap.release()

def main():
    p=argparse.ArgumentParser();sp=p.add_subparsers(dest='cmd',required=True)
    sp.add_parser('devices');q=sp.add_parser('camera');q.add_argument('--device',type=int,required=True);q.add_argument('--output',default='private/g1_camera.jpg');q.add_argument('--consent',action='store_true')
    q=sp.add_parser('record');q.add_argument('--device',type=int,required=True);q.add_argument('--seconds',type=float,default=5);q.add_argument('--output',default='private/command.wav');q.add_argument('--consent',action='store_true')
    q=sp.add_parser('play');q.add_argument('--device',type=int,required=True);q.add_argument('--input',required=True);q.add_argument('--consent',action='store_true')
    q=sp.add_parser('wav');q.add_argument('--input',required=True)
    q=sp.add_parser('asr');q.add_argument('--input',required=True);q.add_argument('--model',default='models/vosk-model-small-cn-0.22')
    a=p.parse_args()
    if a.cmd=='devices':
        print('Video devices:',[str(x) for x in Path('/dev').glob('video*')]);
        try:import sounddevice as sd;print(sd.query_devices())
        except Exception as e:print('Audio unavailable:',e);return 1
        return 0
    if a.cmd in ('camera','record','play') and not a.consent:p.error('Explicit --consent required; use authorized device and samples only')
    if a.cmd=='camera':result=camera(private_path(a.output),a.device)
    elif a.cmd=='record':
        if not 1<=a.seconds<=20:p.error('1..20 seconds')
        result=record(private_path(a.output),a.device,a.seconds)
    elif a.cmd=='play':result=play(private_path(a.input),a.device)
    elif a.cmd=='wav':result=wav_info(private_path(a.input))
    else:
        from vosk import Model,KaldiRecognizer
        f=private_path(a.input);info=wav_info(f)
        if not info['asr_16k_mono']:raise ValueError('Convert to 16k mono PCM16 first')
        model=Model(str(ROOT/a.model));rec=KaldiRecognizer(model,16000);chunks=[]
        with wave.open(str(f),'rb') as w:
            while raw:=w.readframes(4000):
                if rec.AcceptWaveform(raw):chunks.append(json.loads(rec.Result()).get('text',''))
        chunks.append(json.loads(rec.FinalResult()).get('text',''));result={'hypothesis':' '.join(x for x in chunks if x),'note':'Compare with actual reference; not an accuracy proof'}
    print(json.dumps(result,ensure_ascii=False,indent=2));return 0
if __name__=='__main__':
    try:raise SystemExit(main())
    except Exception as e:print('NOT_READY:',type(e).__name__,str(e),file=sys.stderr);raise SystemExit(1)
