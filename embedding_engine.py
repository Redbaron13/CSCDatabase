import sqlite3
import numpy as np
from sentence_transformers import SentenceTransformer

model = SentenceTransformer("all-MiniLM-L6-v2")

def log(msg):
    print(f"[EMBED] {msg}")

def build_embeddings():
    conn = sqlite3.connect("csc.db")
    c = conn.cursor()

    rows = c.execute("SELECT id, text FROM documents WHERE embedding IS NULL").fetchall()

    for doc_id, text in rows:
        log(f"Embedding doc {doc_id}")
        emb = model.encode(text[:2000])
        c.execute("UPDATE documents SET embedding=? WHERE id=?", (emb.tobytes(), doc_id))

    conn.commit()
    conn.close()