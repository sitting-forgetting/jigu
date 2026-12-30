#!/usr/bin/env python3
"""为 data_src/concept_entries.json 的每个概念，基于童庆炳正文本地 OCR 生成第二张「内涵与例证」百科词条块。
只输出改写的百科释义（不整段照抄原文），供公开库使用。"""
import json, os, re, time
from concurrent.futures import ThreadPoolExecutor, as_completed
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import server, spark

ROOT = server.ROOT
ENTRIES = os.path.join(ROOT, "data_src", "concept_entries.json")
OUT = os.path.join(ROOT, "data_src", "concept_details.json")

loc = json.load(open(os.path.join(ROOT, "data", "local_corpus.json"), encoding="utf-8"))["chunks"]
books = [c for c in loc if c.get("meta", {}).get("tqb_added")]

def gen_one(e):
    term = e["term"]
    # 取正文出现次数最多的 4 块教材原文作为依据
    ranked = sorted(books, key=lambda c: c["text"].count(term), reverse=True)
    top = [c for c in ranked if c["text"].count(term) > 0][:4]
    if not top:
        return None
    ctx = "\n\n".join(f"【页码 {c['loc']}】{c['text'][:850]}" for c in top)
    ref_loc = top[0]["loc"]
    prompt = (
        f"请根据以下教材片段，为文学理论核心概念「{term}」撰写一段百科词条的「内涵特征与例证」正文（230–320字）。\n"
        f"要求：1. 直接陈述该概念的核心规定、主要特征、内在层次或经典文本例证，不要再重复第一句定义；"
        f"2. 客观百科口吻，不要出现“童庆炳认为”“教材指出”等字样，不要用 Markdown 加粗或标题，只输出纯文本一段；"
        f"3. 必须严格忠于给定材料，不要编造材料之外的理论家或作品例证。\n\n材料：\n{ctx}"
    )
    body = spark.spark_chat(server.load_settings(), [
        {"role": "system", "content": "你是严谨的中文文学理论百科撰写者，只输出一段精炼、准确、无格式标记的正文。"},
        {"role": "user", "content": prompt},
    ], timeout=90)
    if not body:
        return None
    body = body.strip()
    body = re.sub(r"\*\*|^#+\s*", "", body, flags=re.M).strip()
    if len(body) < 140:
        return None
    return {"term": term, "title": f"{term}（内涵与例证）", "text_body": body, "ref_loc": ref_loc, "pages": [c["loc"] for c in top]}

def main():
    entries = json.load(open(ENTRIES, encoding="utf-8"))
    results = []
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=12) as ex:
        futs = {ex.submit(gen_one, e): e["term"] for e in entries}
        for i, f in enumerate(as_completed(futs), 1):
            r = f.result()
            if r:
                results.append(r)
            if i % 12 == 0 or i == len(entries):
                print(f"{i}/{len(entries)} done, ok={len(results)}, {time.time()-t0:.1f}s", flush=True)
    # 按 term 原顺序排序
    order = {e["term"]: idx for idx, e in enumerate(entries)}
    results.sort(key=lambda r: order.get(r["term"], 999))
    json.dump(results, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("saved", len(results), "to", OUT)

if __name__ == "__main__":
    main()
