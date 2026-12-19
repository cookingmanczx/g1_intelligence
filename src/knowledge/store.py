"""Versioned SQLite chunks with local hashed n-gram embeddings and exact cosine search."""
import hashlib
import io
import json
import os
import re
import sqlite3
import unicodedata
import urllib.request
import urllib.parse
from pathlib import Path
import numpy as np
from src.settings import STATE

def clean(text):
    return re.sub(r"[ \t]+", " ", unicodedata.normalize("NFKC", text)).strip()

def embed(text):
    words = re.findall(r"[a-z0-9]+|[\u3400-\u9fff]", clean(text).lower())
    vec = np.zeros(2048, np.float32)
    for token in words + [a+b for a,b in zip(words, words[1:])]:
        i = int.from_bytes(hashlib.blake2b(token.encode(), digest_size=4).digest(),"big")
        vec[i % len(vec)] += 1
    return vec / max(np.linalg.norm(vec), 1e-8)

def extract(name, raw):
    ext = Path(name).suffix.lower()
    if ext in {".md",".txt"}:
        return raw.decode("utf-8-sig")
    if ext == ".docx":
        import docx
        return "\n".join(p.text for p in docx.Document(io.BytesIO(raw)).paragraphs)
    if ext == ".pdf":
        from pypdf import PdfReader
        return "\n\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(raw)).pages)
    raise ValueError("UNSUPPORTED_DOCUMENT")

def request_json(url, payload=None, key=None):
    headers = {"Content-Type":"application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(url, data=json.dumps(payload).encode() if payload is not None else None, headers=headers)
    with urllib.request.urlopen(req, timeout=4) as result:
        return json.loads(result.read(1000000))

class Knowledge:
    def __init__(self, path=STATE / "knowledge.sqlite"):
        self.path = path
        with self.db() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS revision(rev INTEGER PRIMARY KEY, source TEXT, action TEXT);
            CREATE TABLE IF NOT EXISTS chunks(source TEXT, rev INTEGER, idx INTEGER, body TEXT, vec BLOB);
            CREATE INDEX IF NOT EXISTS source_rev ON chunks(source,rev);
            """)

    def db(self):
        return sqlite3.connect(self.path,timeout=8)

    def put(self, source, content, question=None):
        if not source or len(source)>160:
            raise ValueError("INVALID_SOURCE")
        if content is None:
            chunks = []
        else:
            paragraphs = [clean(p) for p in re.split(r"\n\s*\n",content) if clean(p)]
            chunks = [p[i:i+360] for p in paragraphs for i in range(0,len(p),300)]
            if not chunks:
                raise ValueError("EMPTY_DOCUMENT")
        with self.db() as db:
            rev = db.execute("INSERT INTO revision(source,action) VALUES(?,?)",(source,"put" if chunks else "delete")).lastrowid
            db.executemany("INSERT INTO chunks VALUES(?,?,?,?,?)",[(source,rev,i,c,embed(question or c).tobytes()) for i,c in enumerate(chunks)])
        return rev

    def search(self, query, version=None):
        v = embed(query)
        with self.db() as db:
            rows = db.execute("""SELECT c.source,c.rev,c.idx,c.body,c.vec FROM chunks c
            JOIN (SELECT source,MAX(rev) r FROM revision WHERE rev<=? GROUP BY source) latest
            ON latest.source=c.source AND latest.r=c.rev""",(version if version is not None else 2**62,))
            hits = [{"source":s,"version":r,"chunk":i,"text":t,"score":float(v @ np.frombuffer(b,np.float32))}
                    for s,r,i,t,b in rows]
        return sorted((h for h in hits if h["score"]>=.20),key=lambda h:-h["score"])[:5]

    def ask(self, query, online=False, use_llm=True):
        hits = self.search(query)
        warnings = []
        if online and os.getenv("SEARCH_URL"):
            try:
                terms = urllib.parse.urlencode({"q":query,"format":"json"})
                remote = request_json(os.environ["SEARCH_URL"].rstrip("/")+"/search?"+terms)
                for item in remote["results"][:5]:
                    snippet = clean(item.get("content",""))[:500]
                    score = float(embed(snippet) @ embed(query))
                    if score >= .20 and item["url"].startswith(("https://","http://")):
                        hits.append({"source":item["url"],"text":snippet,"score":score})
            except (OSError,ValueError,KeyError,TypeError):
                warnings.append("SEARCH_UNAVAILABLE")
        hits.sort(key=lambda h:-h["score"])
        hits = hits[:5]
        selected = 0
        backend = "extractive"
        base = os.getenv("LLM_BASE","")
        local = urllib.parse.urlsplit(base).hostname in {"localhost","127.0.0.1","::1"}
        if hits and use_llm and base and (local or online):
            try:
                # Model selects an evidence passage; free-form output never becomes a command or unsupported claim.
                payload = {"model":os.getenv("LLM_MODEL","local"),"temperature":0,"messages":[
                    {"role":"system","content":"选择最能回答问题的材料，只返回从0开始的整数索引。均无依据返回-1。"},
                    {"role":"user","content":json.dumps({"question":query,"passages":[h["text"] for h in hits]},ensure_ascii=False)}]}
                data = request_json(os.environ["LLM_BASE"].rstrip("/")+"/chat/completions",payload,os.getenv("LLM_KEY"))
                selected = int(data["choices"][0]["message"]["content"].strip())
                if selected < -1 or selected >= len(hits):
                    raise ValueError("INVALID_INDEX")
                backend = "llm-extractive"
            except (OSError,ValueError,KeyError,IndexError,TypeError):
                selected = 0
                warnings.append("LLM_UNAVAILABLE")
        found = bool(hits and selected >= 0)
        return {"answer":hits[selected]["text"] if found else "现有资料不足，无法回答。","evidence":[hits[selected]] if found else [],
                "backend":backend,"warnings":warnings}
