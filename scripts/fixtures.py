"""Small deterministic, synthetic fixtures. No identity data or speech recordings."""
from pathlib import Path
import subprocess
import shutil
import numpy as np
from PIL import Image, ImageDraw
from src.speech.audio import wav_bytes
def create(out):
    out=Path(out)
    out.mkdir(parents=True,exist_ok=True)
    for name,bg,fg,shift in [("ding","#ddbd86","#33554e",0),("view","#dfbf88","#35574e",3),("other","#353684","#efefff",0)]:
        im=Image.new("RGB",(160,120),bg)
        d=ImageDraw.Draw(im)
        d.ellipse((35+shift,36,120+shift,87),fill=fg)
        for x in (50,98):
            d.rectangle((x+shift,22,x+8+shift,40),fill=fg)
            d.rectangle((x+shift,78,x+8+shift,100),fill=fg)
        im.save(out/(name+".png"))
    t=np.arange(16000)/16000
    (out/"tone.wav").write_bytes(wav_bytes(np.where(t<.3,0,2000*np.sin(2*np.pi*300*t))))
    if shutil.which("ffmpeg"):
        subprocess.run(["ffmpeg","-loglevel","error","-y","-loop","1","-i",str(out/"ding.png"),"-t","0.4","-threads","1","-pix_fmt","yuv420p",str(out/"demo.mp4")],check=True)
if __name__=="__main__":
    import sys
    create(sys.argv[1] if len(sys.argv)>1 else "runtime/fixtures")
