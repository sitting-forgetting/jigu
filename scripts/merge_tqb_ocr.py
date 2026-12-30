# -*- coding: utf-8 -*-
"""把童庆炳《文学理论教程》（第五版，tqb.pdf）的本机 OCR 正文切块并入本机私有 local_corpus.json。
仅写入本机私有库（不入 git、不进公网 qa_corpus.json）；幂等可重复执行。
OCR 原始缓存默认位于 ~/.cache/jigu-rag/tqb_book_ocr.json（用 macOS Vision 对 425 页扫描 PDF 识别得到）。
"""
import json
import os
import re

OCR_CACHE = os.path.expanduser("~/.cache/jigu-rag/tqb_book_ocr.json")


def clean_cjk(s):
    prev = None
    while prev != s:
        prev = s
        s = re.sub(r"([\u4e00-\u9fff])\s+([\u4e00-\u9fff])", r"\1\2", s)
    return s.strip()


def build_tqb_blocks(ocr_path=OCR_CACHE):
    if not os.path.isfile(ocr_path):
        return []
    raw = json.load(open(ocr_path, encoding="utf-8"))
    chap_re = re.compile(r"^第[一二三四五六七八九十]+章\s*[\u4e00-\u9fffA-Za-z]")
    sec_re = re.compile(r"^第[一二三四五六七八九十]+节\s*[\u4e00-\u9fffA-Za-z]")
    sub_re = re.compile(r"^[一二三四五六七八九十]+、[\u4e00-\u9fff]")
    note_re = re.compile(r"^[①②③④⑤⑥⑦⑧⑨⑩]")

    cur_chap, cur_sec = "文学理论教程", ""
    paras, para_buf, block_start_p = [], "", None

    def flush_para():
        nonlocal para_buf
        t = para_buf.strip()
        para_buf = ""
        if len(t) >= 4:
            paras.append(t)

    def flush_block(end_p):
        nonlocal paras, block_start_p
        text_body = "\n".join(paras).strip()
        paras = []
        if len(text_body) < 120:
            block_start_p = None
            return
        head = f"【{cur_chap}" + (f"｜{cur_sec}】" if cur_sec else "】")
        title = (cur_sec or cur_chap)[:52]
        bnum = (block_start_p - 12) if block_start_p else (end_p - 12)
        enum = end_p - 12
        loc = f"书页 P.{bnum}" if bnum == enum else f"书页 P.{bnum}–{enum}"
        blocks.append({
            "source": "教材正文",
            "sub": "童庆炳《文学理论教程》（第五版）",
            "title": title,
            "loc": loc,
            "text": head + "\n" + text_body + "\n",
            "meta": {"kind": "book", "subject": "文学理论", "local_only": True, "tqb_added": True, "pdf_page": block_start_p},
        })
        block_start_p = None

    blocks = []
    for pk in sorted(raw.keys()):
        pnum = int(pk.split("_p")[1])
        if pnum < 13 or pnum > 418:
            continue
        lines = raw[pk].split("\n")
        if sum(1 for l in lines if "…" in l or "⋯" in l or re.search(r"\.{3,}", l)) >= 4:
            continue
        body_lines = [clean_cjk(ln) for ln in lines]
        body_lines = [s for s in body_lines if s and not re.fullmatch(r"\d{1,3}", s)]
        filtered = []
        for i, s in enumerate(body_lines):
            if i < 2 and (s == cur_chap or (cur_sec and s == cur_sec) or (cur_chap.startswith(s) and len(s) > 6 and i == 0)):
                continue
            filtered.append(s)
        for s in filtered:
            if note_re.match(s):
                flush_para()
                continue
            is_chap = bool(chap_re.match(s)) and len(s) <= 34
            is_sec = bool(sec_re.match(s)) and len(s) <= 34
            is_sub = bool(sub_re.match(s)) and len(s) <= 30
            if is_chap or is_sec or is_sub:
                flush_para()
                if sum(len(p) for p in paras) >= 600:
                    flush_block(pnum)
                if is_chap:
                    cur_chap, cur_sec = s, ""
                elif is_sec:
                    cur_sec = s
                else:
                    para_buf = s
                continue
            if len(s) <= 10 and (re.match(r"^第[一二三四五六七八九十]+[编导]", s) or s in ("导论", "绪论", "结语")):
                flush_para()
                continue
            if block_start_p is None:
                block_start_p = pnum
            para_buf += s
            if s.endswith(("。", "！", "？", "”", "：")) and len(para_buf) >= 60:
                flush_para()
                if sum(len(p) for p in paras) >= 720:
                    flush_block(pnum)
    flush_para()
    if paras:
        flush_block(418)
    return blocks


def merge_into_local_doc(local_doc):
    tqb_blocks = build_tqb_blocks()
    if not tqb_blocks:
        return 0
    kept = [c for c in local_doc["chunks"] if not (c.get("meta") or {}).get("tqb_added")]
    # 追加到末尾，保持原有块的相对顺序与下标不变，便于向量矩阵增量维护
    kept.extend(tqb_blocks)
    for i, c in enumerate(kept):
        c["id"] = i
    local_doc["chunks"] = kept
    by_source = {}
    subjects = []
    for c in kept:
        by_source[c["source"]] = by_source.get(c["source"], 0) + 1
        subj = (c.get("meta") or {}).get("subject", "")
        if subj and subj not in subjects:
            subjects.append(subj)
    counts = local_doc.get("counts") or {}
    counts.update({"total": len(kept), "by_source": by_source, "subjects": subjects})
    local_doc["counts"] = counts
    return len(tqb_blocks)


if __name__ == "__main__":
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    p = os.path.join(root, "data/local_corpus.json")
    doc = json.load(open(p, encoding="utf-8"))
    n = merge_into_local_doc(doc)
    json.dump(doc, open(p, "w", encoding="utf-8"), ensure_ascii=False)
    print(f"merged {n} tqb blocks -> total {doc['counts']['total']}")
