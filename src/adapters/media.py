import io
import shutil
import subprocess
from pathlib import Path
from src.vision.gallery import decode

def snapshot(source):
    p = Path(source)
    if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".bmp", ".webp"}:
        return decode(p.read_bytes())
    if not shutil.which("ffmpeg"):
        raise RuntimeError("FFMPEG_REQUIRED")
    args = ["ffmpeg", "-loglevel", "error", "-nostdin", "-threads","1"]
    if source.startswith("usb:"):
        index = int(source[4:])
        args += ["-f","v4l2","-i",f"/dev/video{index}"]
    else:
        if not p.is_file():
            raise ValueError("VIDEO_FILE_REQUIRED")
        args += ["-i", str(p.resolve())]
    raw = subprocess.run(args + ["-frames:v","1","-threads","1","-f","image2pipe","-vcodec","png","pipe:1"],
                         capture_output=True, check=True, timeout=12).stdout
    return decode(raw)

def frames(source, rate=2):
    """Decode a stream at bounded cadence with fixed-size RGB records."""
    import selectors
    import os
    from PIL import Image
    if not 1 <= rate <= 15:
        raise ValueError("FRAME_RATE_RANGE")
    if Path(source).suffix.lower() in {".jpg",".jpeg",".png",".bmp",".webp"}:
        yield snapshot(source)
        return
    if source.startswith("usb:"):
        inputs=["-f","v4l2","-i",f"/dev/video{int(source[4:])}"]
    else:
        p=Path(source)
        if not p.is_file():
            raise ValueError("VIDEO_FILE_REQUIRED")
        inputs=["-i",str(p.resolve())]
    vf=f"fps={rate},scale=640:480:force_original_aspect_ratio=decrease,pad=640:480:(ow-iw)/2:(oh-ih)/2"
    args=["ffmpeg","-nostdin","-loglevel","error","-threads","1",*inputs,"-vf",vf,
          "-threads","1","-pix_fmt","rgb24","-f","rawvideo","pipe:1"]
    proc=subprocess.Popen(args,stdout=subprocess.PIPE,bufsize=0)
    size=640*480*3
    try:
        with selectors.DefaultSelector() as sel:
            sel.register(proc.stdout,selectors.EVENT_READ)
            buf=bytearray()
            while True:
                if not sel.select(10):
                    raise TimeoutError("CAMERA_FRAME_TIMEOUT")
                chunk=os.read(proc.stdout.fileno(),min(size-len(buf),65536))
                if not chunk:
                    if buf or proc.wait(timeout=2):
                        raise RuntimeError("VIDEO_DISCONNECTED")
                    return
                buf.extend(chunk)
                if len(buf)==size:
                    yield Image.frombytes("RGB",(640,480),bytes(buf))
                    buf.clear()
    finally:
        proc.stdout.close()
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
