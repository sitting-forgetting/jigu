import re
# -*- coding: utf-8 -*-
"""离线为问学语料构建 bge-small-zh 语义向量矩阵（512 维 float32，L2 归一化）。
公开：data/qa_vec.f32（对应 qa_corpus.json 的 chunks 顺序，可入 git 与公网）
私有：data/local_vec.f32（对应 local_corpus.json 的 chunks 顺序，绝不入 git）
"""
import json
import os
import sys
import time

import numpy as np
import onnxruntime as ort

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vec_tokenizer import BertWordPiece, encode_texts

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
CACHE = os.path.expanduser("~/.cache/jigu-rag")


def clean_cjk(t):
    prev = None
    while prev != t:
        prev = t
        t = re.sub(r"([\u4e00-\u9fff])\s+([\u4e00-\u9fff])", r"\1\2", t)
    return t


def chunk_text(ch):
    title = clean_cjk((ch.get("title") or "").strip())
    body = clean_cjk((ch.get("text") or "").strip())
    return (title + "。" + body) if title else body


def encode_corpus(name, chunks, tok, sess, batch=16):
    out_path = os.path.join(DATA, name)
    tmp_dir = os.path.join(CACHE, name + ".parts")
    os.makedirs(tmp_dir, exist_ok=True)
    n = len(chunks)
    vecs = []
    t0 = time.time()
    step = 128
    for start in range(0, n, step):
        end = min(n, start + step)
        part_path = os.path.join(tmp_dir, f"{start}_{end}.npy")
        if os.path.isfile(part_path):
            arr = np.load(part_path)
            if arr.shape == (end - start, 512):
                vecs.append(arr)
                continue
        texts = [chunk_text(c) for c in chunks[start:end]]
        arr = encode_texts(sess, tok, texts, is_query=False, batch_size=batch).astype(np.float32)
        np.save(part_path, arr)
        vecs.append(arr)
        done = end
        el = time.time() - t0
        print(f"  {name}: {done}/{n} ({el:.1f}s, {done / max(el, 0.01):.1f} chunks/s)", flush=True)
    mat = np.vstack(vecs).astype(np.float32)
    mat.tofile(out_path)
    print(f"wrote {out_path}: {mat.shape}, {os.path.getsize(out_path)/1024/1024:.2f} MB", flush=True)


def main():
    tok = BertWordPiece(os.path.join(CACHE, "vocab.txt"))
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 4
    sess = ort.InferenceSession(os.path.join(CACHE, "model_quantized.onnx"),
                                sess_options=opts, providers=["CPUExecutionProvider"])
    pub = json.load(open(os.path.join(DATA, "qa_corpus.json"), encoding="utf-8"))["chunks"]
    print(f"public chunks: {len(pub)}", flush=True)
    encode_corpus("qa_vec.f32", pub, tok, sess)
    lc_path = os.path.join(DATA, "local_corpus.json")
    if os.path.isfile(lc_path):
        loc = json.load(open(lc_path, encoding="utf-8"))["chunks"]
        print(f"local chunks: {len(loc)}", flush=True)
        encode_corpus("local_vec.f32", loc, tok, sess)
    meta = {"model": "bge-small-zh-v1.5", "dim": 512, "metric": "cosine", "pooling": "cls",
            "public_file": "qa_vec.f32", "public_chunks": len(pub)}
    json.dump(meta, open(os.path.join(DATA, "vec_meta.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("DONE vectors", flush=True)


if __name__ == "__main__":
    main()
