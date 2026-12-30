# -*- coding: utf-8 -*-
"""常驻向量检索 worker：加载向量矩阵与 bge 模型，按行接收查询并返回余弦相似度 Top 候选。
用法：<venv_python> scripts/vec_query_worker.py
协议：启动后 stdout 输出一行 {"ready": true, ...}；随后每行 JSON 请求 {"query": ..., "topk": 200, "subject": "", "source": ""}
"""
import json
import os
import sys
import time

import numpy as np
import onnxruntime as ort

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(ROOT, "data")
sys.path.insert(0, HERE)
from vec_tokenizer import BertWordPiece, encode_texts

CACHE = os.path.expanduser("~/.cache/jigu-rag")


def load_corpus_meta():
    subs, srcs, sub_sets = [], [], []
    for fn in ("qa_corpus.json", "local_corpus.json"):
        p = os.path.join(DATA, fn)
        if not os.path.isfile(p):
            continue
        d = json.load(open(p, encoding="utf-8"))
        for ch in d.get("chunks") or []:
            m = ch.get("meta") or {}
            subj0 = m.get("subject", "") or ""
            subs.append(subj0)
            srcs.append(ch.get("source", "") or "")
            ss = set(m.get("subjects") or [])
            ss.add(subj0)
            sub_sets.append(ss)
    return subs, srcs, sub_sets


def main():
    pub_vec = os.path.join(DATA, "qa_vec.f32")
    if not os.path.isfile(pub_vec):
        print(json.dumps({"ready": False, "error": "缺少 data/qa_vec.f32"}), flush=True)
        return
    parts = [np.fromfile(pub_vec, dtype=np.float32).reshape(-1, 512)]
    lv = os.path.join(DATA, "local_vec.f32")
    if os.path.isfile(lv):
        parts.append(np.fromfile(lv, dtype=np.float32).reshape(-1, 512))
    mat = np.vstack(parts)
    subs, srcs, sub_sets = load_corpus_meta()
    if len(subs) != mat.shape[0]:
        subs = [""] * mat.shape[0]
        srcs = [""] * mat.shape[0]
        sub_sets = [set() for _ in range(mat.shape[0])]
    subj_mask_cache = {}
    subs_arr = np.asarray(subs)
    srcs_arr = np.asarray(srcs)

    tok = BertWordPiece(os.path.join(CACHE, "vocab.txt"))
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    sess = ort.InferenceSession(os.path.join(CACHE, "model_quantized.onnx"),
                                sess_options=opts, providers=["CPUExecutionProvider"])
    # 预热一次
    encode_texts(sess, tok, ["预热"], is_query=True)
    print(json.dumps({"ready": True, "n": int(mat.shape[0]), "dim": 512}), flush=True)

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        t0 = time.time()
        try:
            req = json.loads(line)
            q = str(req.get("query") or "").strip()
            topk = int(req.get("topk") or 200)
            subject = str(req.get("subject") or "")
            source = str(req.get("source") or "")
            if not q:
                print(json.dumps({"ok": True, "hits": [], "ms": 0}), flush=True)
                continue
            qv = encode_texts(sess, tok, [q], is_query=False)[0]  # 对称编码（实测去前缀短查询聚焦度更高）
            sims = mat @ qv  # (N,)
            mask = np.ones(sims.shape[0], dtype=bool)
            if subject:
                if subject not in subj_mask_cache:
                    subj_mask_cache[subject] = np.fromiter((subject in ss for ss in sub_sets), dtype=bool, count=len(sub_sets))
                mask &= subj_mask_cache[subject]
            if source:
                mask &= (srcs_arr == source)
            sims = np.where(mask, sims, -1.0)
            # 过滤语义过低（纯噪声）的候选
            k = min(topk, int(sims.shape[0]))
            idx = np.argpartition(-sims, k - 1)[:k]
            idx = idx[np.argsort(-sims[idx])]
            out = [[int(i), round(float(sims[i]), 5)] for i in idx if sims[i] >= 0.50]
            extra = {}
            for wid in (req.get("want_ids") or [])[:40]:
                try:
                    ii = int(wid)
                    if 0 <= ii < sims.shape[0] and mask[ii]:
                        extra[str(ii)] = round(float(mat[ii] @ qv), 5)
                except Exception:
                    pass
            print(json.dumps({"ok": True, "hits": out, "extra_sims": extra, "ms": round((time.time() - t0) * 1000, 1)}), flush=True)
        except Exception as e:
            print(json.dumps({"ok": False, "error": str(e)}), flush=True)


if __name__ == "__main__":
    main()
