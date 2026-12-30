#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 data_src/concept_cards_all.json 全量写入公开库 data/qa_corpus.json（替换旧 concept_entry 块），
并全量重算公开向量矩阵 data/qa_vec.f32（清分片缓存，确保行序与 chunks 严格一一对应）。"""
import json, os, re, shutil, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
CACHE = os.path.expanduser("~/.cache/jigu-rag")


def main():
    q_path = os.path.join(DATA, "qa_corpus.json")
    doc = json.load(open(q_path, encoding="utf-8"))
    base = [c for c in doc["chunks"] if (c.get("meta") or {}).get("kind") != "concept_entry"]
    cards = json.load(open(os.path.join(ROOT, "data_src", "concept_cards_all.json"), encoding="utf-8"))

    blocks = []
    seen = set()
    for c in cards:
        term = c["term"].strip()
        if not term or "类书" in term:
            continue
        variant = c.get("variant") if c.get("variant") in ("def", "detail") else "def"
        title = term if variant == "def" else f"{term}（内涵与例证）"
        if (term, variant) in seen:
            continue
        seen.add((term, variant))
        body = c["body"].strip()
        body = re.sub(r'^[“"「]([^”"」]{1,20})[”"」](?=[，,]?是)', r'\1', body)
        subs = [s for s in (c.get("subjects") or ["文学理论"])]
        meta = {
            "kind": "concept_entry",
            "variant": variant,
            "subject": subs[0],
            "subjects": subs,
            "ref_book": c.get("ref_book") or "",
            "term": term,
        }
        if c.get("tb_course"):
            meta["tb_course"] = c["tb_course"]
        blocks.append({
            "source": "概念词条",
            "sub": f"{subs[0]}百科词条",
            "title": title,
            "loc": c.get("loc") or f"{subs[0]}课程资料整理",
            "text": body + "\n",
            "meta": meta,
        })

    merged = base + blocks
    for i, ch in enumerate(merged):
        ch["id"] = i
    doc["chunks"] = merged
    if "counts" in doc and isinstance(doc["counts"], dict):
        cnt = doc["counts"]
        if isinstance(cnt.get("by_source"), dict):
            cnt["by_source"]["概念词条"] = len(blocks)
        for k in ("total", "total_chunks", "n", "chunks"):
            if k in cnt and isinstance(cnt[k], int):
                cnt[k] = len(merged)
    doc["built_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    json.dump(doc, open(q_path, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    terms_n = len({b["meta"]["term"] for b in blocks})
    subs_all = sorted({s for b in blocks for s in b["meta"]["subjects"]})
    print(f"qa_corpus updated: base={len(base)}, concept_blocks={len(blocks)}, unique_terms={terms_n}, total={len(merged)}")
    print("词条覆盖科目范围:", subs_all)

    # 全量重算公开向量矩阵（清分片缓存，防串号）
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import numpy as np, onnxruntime as ort
    import build_vectors as bv
    parts = os.path.join(CACHE, "qa_vec.f32.parts")
    shutil.rmtree(parts, ignore_errors=True)
    tok = bv.BertWordPiece(os.path.join(CACHE, "vocab.txt"))
    opts = ort.SessionOptions(); opts.intra_op_num_threads = 4
    sess = ort.InferenceSession(os.path.join(CACHE, "model_quantized.onnx"), sess_options=opts, providers=["CPUExecutionProvider"])
    bv.encode_corpus("qa_vec.f32", merged, tok, sess)
    arr = np.fromfile(os.path.join(DATA, "qa_vec.f32"), dtype=np.float32).reshape(-1, 512)
    assert arr.shape == (len(merged), 512), f"shape mismatch {arr.shape} vs {len(merged)}"
    meta_p = os.path.join(DATA, "vec_meta.json")
    if os.path.isfile(meta_p):
        vm = json.load(open(meta_p, encoding="utf-8")); vm["public_chunks"] = len(merged)
        json.dump(vm, open(meta_p, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("DONE vectors aligned:", arr.shape)


if __name__ == "__main__":
    main()
