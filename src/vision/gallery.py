"""Local exhibit retrieval and consent-based face recognition. No frame retention."""
from pathlib import Path
import io
import re
import sqlite3
from threading import Lock
import numpy as np
from PIL import Image, ImageOps
from src.settings import ROOT, STATE

def decode(raw):
    with Image.open(io.BytesIO(raw)) as im:
        if im.width * im.height > 12000000:
            raise ValueError("IMAGE_TOO_LARGE")
        return ImageOps.exif_transpose(im).convert("RGB")

def unit(a):
    a = a.astype("float32").ravel()
    return a / max(np.linalg.norm(a), 1e-9)

def exhibit_feature(im):
    # Spatial colour histograms plus coarse luminance gradients.
    a = np.asarray(im.resize((64, 64)), dtype=np.float32)
    features = []
    for row in np.array_split(a, 4):
        for block in np.array_split(row, 4, axis=1):
            for channel in block.transpose(2, 0, 1):
                features.extend(np.histogram(channel, bins=8, range=(0, 256))[0] / 256)
    return unit(np.asarray(features))

class Gallery:
    def __init__(self, path=STATE / "gallery.sqlite"):
        self.path = path
        self.lock = Lock()
        self.models = None
        with self.db() as db:
            db.execute("CREATE TABLE IF NOT EXISTS refs(kind TEXT,id TEXT,v BLOB,consent TEXT,PRIMARY KEY(kind,id))")

    def db(self):
        return sqlite3.connect(self.path)

    def feature(self, kind, image):
        if kind == "exhibit":
            return exhibit_feature(image)
        if kind != "person":
            raise ValueError("INVALID_KIND")
        import cv2
        with self.lock:
            if self.models is None:
                paths = [ROOT / "models" / name for name in ("yunet.onnx", "sface.onnx")]
                if not all(p.is_file() for p in paths):
                    raise RuntimeError("FACE_MODELS_REQUIRED")
                self.models = (cv2.FaceDetectorYN.create(str(paths[0]), "", (320,320)),
                               cv2.FaceRecognizerSF.create(str(paths[1]), ""))
            detector, model = self.models
            image.thumbnail((1280, 960))
            frame = cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2BGR)
            detector.setInputSize(image.size)
            _, faces = detector.detect(frame)
            if faces is None or len(faces) != 1:
                raise ValueError("EXPECTED_ONE_FACE")
            return unit(model.feature(model.alignCrop(frame, faces[0])))

    def enroll(self, kind, identity, image, consent=""):
        if not re.fullmatch(r"[\w-]{1,64}", identity) or (kind == "person" and not consent.strip()):
            raise ValueError("ID_OR_CONSENT_REQUIRED")
        v = self.feature(kind, image)
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO refs VALUES(?,?,?,?)",(kind, identity, v.tobytes(), consent))

    def match(self, kind, image):
        query = self.feature(kind, image)
        with self.db() as db:
            scores = sorted(((float(query @ np.frombuffer(blob, np.float32)), identity)
                for identity, blob in db.execute("SELECT id,v FROM refs WHERE kind=?", (kind,))), reverse=True)
        score, label = scores[0] if scores else (0., None)
        threshold = .55 if kind == "person" else .86
        confident = score >= threshold and (len(scores)<2 or score-scores[1][0] >= .025)
        return {"id": label if confident else None, "similarity": score, "threshold": threshold}

    def delete(self, kind, identity):
        with self.db() as db:
            db.execute("PRAGMA secure_delete=ON")
            return db.execute("DELETE FROM refs WHERE kind=? AND id=?", (kind, identity)).rowcount
