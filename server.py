#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""文衡 · 多课程教材对照与问学 —— 本地服务（Python 标准库，无第三方依赖）。

模块：
  · 问学：本地 RAG 检索（七门课程教材对照知识 + 24 篇研究论文），可接入讯飞星火生成
  · 对照：古典文献学、文学理论、中国古代文学、中国现当代文学、古代汉语、语言学概论、中国文学批评史七门课程的教材目录与主题对照

启动：python3 server.py   （默认 http://127.0.0.1:8765）
环境变量：PORT / HOST / SPARK_PASSWORD
"""
import json
import math
import os
import re
import sys
import threading
import subprocess
import time
import urllib.parse
from collections import Counter, defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import spark

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "data")
WEB = os.path.join(ROOT, "web")
KB = os.path.join(ROOT, "kb")
TEXTBOOK_PDF_DIR = os.path.join(KB, "textbooks")
PAPER_PDF_DIR = os.path.join(KB, "papers")
SETTINGS_PATH = os.path.join(DATA, "settings.json")
NOTES_PATH = os.path.join(DATA, "notes.json")

APP_NAME = "文衡"
APP_SUBTITLE = "多课程教材对照与问学"
DEFAULT_SETTINGS = {"spark_password": "", "spark_model": "spark-x2.6", "spark_endpoint": "https://maas-api.cn-huabei-1.xf-yun.com/v2/chat/completions"}
SPARK_MODELS = ["spark-x2.6", "spark-x2.6-4b"]
TEXTBOOK_PARTS = {"a", "b", "xc", "guo", "sun", "du", "zhou", "tqb", "xinbian", "makesi", "weilek", "yuanli", "ye", "dong", "saussure", "zsk", "ws", "wx", "ls", "lx", "hl", "gsy"}
MIME = {
    ".wasm": "application/wasm",
    ".onnx": "application/octet-stream",
    ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8", ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".ico": "image/x-icon",
    ".pdf": "application/pdf", ".epub": "application/epub+zip", ".woff2": "font/woff2",
}
_lock = threading.Lock()


# ------------------------------------------------------------------ 设置
def load_settings():
    cfg = dict(DEFAULT_SETTINGS)
    try:
        with open(SETTINGS_PATH, encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    if os.environ.get("SPARK_PASSWORD") and not cfg.get("spark_password"):
        cfg["spark_password"] = os.environ["SPARK_PASSWORD"]
    return cfg


def save_settings(cfg):
    tmp = SETTINGS_PATH + ".tmp"
    with _lock:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        os.replace(tmp, SETTINGS_PATH)


def public_settings(cfg=None):
    cfg = cfg or load_settings()
    return {"has_spark": spark.spark_ok(cfg), "spark_model": spark.spark_model(cfg), "models": SPARK_MODELS}


# ------------------------------------------------------------------ 数据
def jload(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as f:
        return json.load(f)


_cache = {}
_cache_lock = threading.Lock()


def get_data(key):
    if key not in _cache:
        with _cache_lock:
            if key not in _cache:
                _cache[key] = _LOADERS[key]()
    return _cache[key]


def _load_textbook():
    return jload("textbook.json")


def get_courses():
    """课程注册表（data/courses.json）。"""
    if "courses" not in _cache:
        with _cache_lock:
            if "courses" not in _cache:
                reg = jload("courses.json")
                _cache["courses"] = {"default": reg.get("default", "gudwen"), "courses": reg["courses"]}
    return _cache["courses"]


def course_meta(cid):
    reg = get_courses()
    if not cid:
        cid = reg["default"]
    for c in reg["courses"]:
        if c["id"] == cid:
            return c
    return None


def get_course(cid):
    meta = course_meta(cid)
    if not meta:
        raise KeyError(cid)
    key = "course:" + meta["file"]
    if key not in _cache:
        with _cache_lock:
            if key not in _cache:
                _cache[key] = jload(meta["file"])
    return _cache[key], meta


def courses_public():
    reg = get_courses()
    return {
        "default": reg["default"],
        "courses": [{
            "id": c["id"], "name": c["name"], "short": c["short"], "desc": c.get("desc", ""),
            "stats": c.get("stats", {}), "ui": c.get("ui", {}), "order": c.get("order", 99),
        } for c in sorted(reg["courses"], key=lambda x: x.get("order", 99))],
    }


def _load_papers():
    return jload("papers.json")


# 教材对照：用户补录
def load_notes():
    try:
        with open(NOTES_PATH, encoding="utf-8") as f:
            v = json.load(f)
        return v if isinstance(v, list) else []
    except Exception:
        return []


def _norm_course(cid):
    m = course_meta(str(cid or "").strip())
    return m["id"] if m else None


def notes_for(cid):
    return [n for n in load_notes() if (n.get("course") or "gudwen") == cid]


def add_note(body):
    unit = str(body.get("unit") or "").strip()
    book = str(body.get("book") or "").strip()
    locator = str(body.get("locator") or "").strip()[:120]
    quote = str(body.get("quote") or "").strip()
    memo = str(body.get("note") or "").strip()
    cid = _norm_course(body.get("course"))
    if not cid:
        raise ValueError("课程不存在")
    tb, _ = get_course(cid)
    if not any(u["id"] == unit for u in tb["units"]):
        raise ValueError("知识单元不存在")
    if not book:
        raise ValueError("请填写对照教材（作者 + 书名）")
    if len(book) > 60:
        raise ValueError("教材名称过长")
    if not (quote or locator):
        raise ValueError("请至少填写章节位置或摘录原文之一")
    if len(quote) > 1200 or len(memo) > 400:
        raise ValueError("摘录或说明超出长度限制")
    rec = {
        "id": str(int(time.time() * 1000)), "course": cid, "unit": unit, "book": book,
        "locator": locator, "quote": quote, "note": memo, "ts": time.strftime("%Y-%m-%d %H:%M"),
    }
    with _lock:
        notes = load_notes()
        notes.append(rec)
        tmp = NOTES_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(notes, f, ensure_ascii=False, indent=1)
        os.replace(tmp, NOTES_PATH)
    return rec


def del_note(body):
    nid = str(body.get("id") or "").strip()
    with _lock:
        notes = load_notes()
        left = [n for n in notes if n.get("id") != nid]
        if len(left) == len(notes):
            raise ValueError("记录不存在")
        tmp = NOTES_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(left, f, ensure_ascii=False, indent=1)
        os.replace(tmp, NOTES_PATH)
    return {"ok": True, "removed": nid}


# ------------------------------------------------------------------ RAG 索引
def _sentences(text):
    t = re.sub(r"\n+", "\n", text)
    t = re.sub(r"(?<=[\u4e00-\u9fff，。；：！？、）】》”])\n(?=[\u4e00-\u9fff（《【“])", "", t)
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", t)
    parts = re.split(r"(?<=[。！？；!?;])", t)
    bad = re.compile(r"^(关键词|摘要|中图分类号|文献标识码|文章编号|基金项目|作者简介|收稿日期|参考文献|\[?\d+\]|\d{1,3}\s)")
    out = []
    for p in parts:
        p = p.strip()
        if not (12 <= len(p) <= 220) or bad.match(p):
            continue
        cjk = len(re.findall(r"[\u4e00-\u9fff]", p))
        if cjk >= 8 and cjk / len(p) >= 0.55:
            out.append(p)
    return out


# ------------------------------------------------------------------ 概念释义与百科式检索
_CJK_GAP_RE = re.compile(r"([\u4e00-\u9fff])\s+([\u4e00-\u9fff])")
_NON_CONCEPT_RE = re.compile(
    r"(哪些|哪几|几种|不同|各家|各本)教材|教材(对比|对照|比较|差异|异同|之间)|"
    r"第[一二三四五六七八九十百\d]+[章节页]|在哪[一哪]?(章|节|页)|多少页|页码|"
    r"有什么区别|异同点|区别与联系")
_CONCEPT_CUE_RE = re.compile(
    r"什么是|何谓|何为|的定义|的概念|的内涵|的含义|名词解释|简述|简要说明|是什么意思|核心内涵")


def clean_cjk(text):
    """去掉 OCR 跨行/跨栏在汉字之间留下的空格或换行，避免“审 美 意 识”切不出词组。"""
    t = text or ""
    prev = None
    while prev != t:
        prev = t
        t = _CJK_GAP_RE.sub(r"\1\2", t)
    return t


def content_role(ch):
    """语料块的内容角色：决定概念搜索时谁先谁后。"""
    src = ch.get("source") or ""
    t = ch.get("text") or ""
    title = ch.get("title") or ""
    if src == "概念词条":
        return "concept_entry"
    if src == "教材对照":
        meta = ch.get("meta") or {}
        if meta.get("tab") == "units" and meta.get("unit") and "各家教材如何处理同一主题" in t:
            return "theme_map"    # 真正的跨教材主题对比映射块（带 unit 可精准跳转）
        return "toc"              # 其余为目录页码、章节小目录或全书概览导读，不含概念定义
    if src == "复习问答":
        head = title[:60] + " " + t[:50]
        if "名词解释" in head or "名解" in head:
            return "term_qa"      # 名词解释标准答案
        return "quiz"             # 简答 / 论述 / 填空等复习问答
    if src == "教材正文":
        return "book_body"
    if src in ("课程讲义", "课堂笔记", "课件要点"):
        return "lecture"
    if src == "课堂录音":
        return "rec"
    if src == "研究论文":
        return "paper"
    return "other"


def query_core(query):
    """去掉“什么是/简述/的内涵”等问法虚词，提取核心概念词用于标题匹配。"""
    s = (query or "").strip()
    s = re.sub(r"[《》〈〉「」『』\"“”‘’'？?！!。，,、\s（）()]", "", s)
    for w in ("名词解释", "是什么意思", "什么是", "何谓", "何为", "的内涵", "的含义", "的概念", "的定义", "简述", "简要说明", "核心内涵"):
        s = s.replace(w, "")
    return s


def is_concept_query(query):
    s = (query or "").strip()
    if not s or _NON_CONCEPT_RE.search(s):
        return False
    if "目录" in s and "教材" in s:
        return False
    if _CONCEPT_CUE_RE.search(s):
        return True
    # 纯术语短语或“X的特点/内涵/功能”等主题查询（短、非原因分析句；注意“比较文学”不是动词比较）
    if len(s) <= 22 and "？" not in s and "?" not in s and not re.match(
            r"^(为什么|为何|怎么|怎样|如何|谈谈|结合|分析|试论|比较.{1,14}(与|和|跟|的异同|的区别))", s):
        return True
    return False


def rerank_concept(query, chunks, rows, topk, filter_source=""):
    """对融合候选做“百科词条式”分层重排：
    - 主材料（名词解释 / 教材正文 / 讲义笔记 / 复习问答）排在前 topk-1 位；
    - 教材对比（theme_map）最多 1 条放在最后，作为补充对照；
    - 纯目录页码块（toc）不进主参考（仅在完全无其它材料时兜底 1 条）。
    rows: [{"cid", "kw", "sim", "final"}, ...]（已按基础相关分排序）
    """
    # 用户手动指定了「资料类型 = 教材对照」时，尊重其查目录/对照本意，按原始融合相关度返回
    if filter_source == "教材对照":
        return sorted(rows, key=lambda x: -x.get("final", 0.0))[:topk]
    concept_q = is_concept_query(query)
    core = query_core(query)
    want_toc = bool(re.search(r"第[一二三四五六七八九十百\d]+[章节]|页码|目录页|全书目录|章节目录|在哪", query or ""))

    ab, c_list, toc_list = [], [], []
    base_mul = {"concept_entry": 1.75, "term_qa": 1.5, "book_body": 1.45, "lecture": 1.2,
                "quiz": 1.1, "rec": 1.0, "paper": 1.0, "other": 1.0}
    for r in rows:
        ch = chunks[r["cid"]]
        role = content_role(ch)
        f = r.get("final", 0.0)
        if role == "toc":
            toc_list.append(dict(r, adj=f))
            continue
        nr = dict(r)
        if concept_q:
            title = ch.get("title") or ""
            txt_clean = clean_cjk(ch.get("text") or "")
            in_title = bool(core and len(core) >= 2 and core in title)
            title_core = re.sub(r"[《》〈〉]", "", re.sub(r"[（(].*?[）)]", "", title).strip()).strip()
            exact_title = bool(core and len(core) >= 2 and title_core == core)
            occ = txt_clean.count(core) if (core and len(core) >= 2) else 0
            mul = base_mul.get(role, 1.0)
            if role in ("term_qa", "concept_entry") and not in_title:
                mul = 0.8 if role == "term_qa" else 0.22  # 其它词条正文顺带提及该词，不应压过本词条
            elif role == "concept_entry" and (ch.get("meta") or {}).get("variant") == "detail":
                mul = 1.42  # 同概念「内涵与例证」卡：紧随标准定义词条之后，不让它抢定义位
            t_bonus = (1.65 if exact_title else 1.25) if in_title else 1.0
            # 首段含“X是……/X，是指……/X（英文）是……”明确定义句式的块优先放在最前
            def_pat = re.escape(core) + r"[\"”’]?(?:[（(][^）)]{0,20}[）)])?[，,]?\s*是"
            def_hit = bool(core and len(core) >= 2 and re.search(def_pat, txt_clean[:120]))
            def_bonus = 1.3 if def_hit else 1.0
            occ_bonus = 1.1 if occ >= 2 else (0.75 if (occ <= 1 and not in_title) else 1.0)
            nr["adj"] = f * mul * t_bonus * def_bonus * occ_bonus
            if role == "theme_map":
                if core and len(core) >= 2 and (core in title or core in txt_clean[:90]):
                    nr["adj"] = nr["adj"] * 1.3
                c_list.append(nr)
            else:
                nr["tcore"] = title_core
                nr["variant"] = (ch.get("meta") or {}).get("variant") or ""
                ab.append(nr)
        else:
            nr["adj"] = f
            nr["tcore"] = ""
            nr["variant"] = ""
            ab.append(nr)

    ab.sort(key=lambda x: (-x["adj"], -x["final"]))
    c_list.sort(key=lambda x: (-x["adj"], -x["final"]))
    toc_list.sort(key=lambda x: -x["final"])

    if not concept_q:
        if want_toc:
            return (toc_list + ab)[:topk]
        # 非目录意图的普通问题：前 topk 条只从有正文的块里出
        main = ab[:topk]
        if main:
            return main
        return toc_list[:topk]

    main_n = max(3, topk - 1) if topk >= 4 else topk
    # 概念型查询的结构性词条顺序：
    # 第 1 位：本概念标准定义词条；第 2 位：本概念「内涵与例证」词条；
    # 其后主材料位：教材正文、讲义、非重复名解的复习问答等实质材料（邻近概念词条只作兜底）；
    # 末位：教材主题对照卡（若有）。
    own_def, own_detail, other_mat, near_entry = [], [], [], []
    for r in ab:
        role_r = content_role(chunks[r["cid"]])
        if role_r == "concept_entry" and r.get("tcore") == core and r.get("variant") != "detail":
            own_def.append(r)
        elif role_r == "concept_entry" and r.get("tcore") == core and r.get("variant") == "detail":
            own_detail.append(r)
        elif role_r != "concept_entry":
            # 与词条正文高度同源的原名解题块降后，避免卡片内容重复
            txt_r = chunks[r["cid"]].get("text") or ""
            choice_pen = 0.45 if re.search(r"【(?:单选|多选|填空|判断)", txt_r[:90]) else 1.0
            r["adj"] = r["adj"] * choice_pen * (0.5 if (r.get("tcore") == core and role_r == "term_qa") else 1.0)
            other_mat.append(r)
        else:
            near_entry.append(r)
    own_def.sort(key=lambda x: -x["adj"])
    own_detail.sort(key=lambda x: -x["adj"])
    other_mat.sort(key=lambda x: -x["adj"])
    near_entry.sort(key=lambda x: -x["adj"])

    main, used, title_cnt = [], set(), {}
    def push(r):
        cid = r["cid"]
        if cid in used:
            return False
        ch = chunks[cid]
        if content_role(ch) == "book_body" and len(main) >= 2:
            tkey = ch.get("title") or ""
            if title_cnt.get(tkey, 0) >= 3:
                return False
            title_cnt[tkey] = title_cnt.get(tkey, 0) + 1
        used.add(cid)
        main.append(r)
        return True

    if own_def:
        push(own_def[0])
    if own_detail and len(main) < main_n:
        push(own_detail[0])
    for r in other_mat:
        if len(main) >= main_n:
            break
        push(r)
    if filter_source == "概念词条":
        for r in near_entry:
            if len(main) >= main_n:
                break
            push(r)

    out = list(main)
    for r in c_list:
        if len(out) >= topk:
            break
        if all(x["cid"] != r["cid"] for x in out):
            out.append(r)
    tail_pool = other_mat + own_detail + own_def[1:] + (near_entry if filter_source == "概念词条" else [])
    for r in tail_pool:
        if len(out) >= topk:
            break
        if all(x["cid"] != r["cid"] for x in out):
            out.append(r)
    if not out and toc_list:
        out = toc_list[:1]
    return out


class RAG:
    def __init__(self):
        self.ready = False
        self.lock = threading.Lock()
        self.chunks = []
        self.inv = defaultdict(list)
        self.lens = []
        self.N = 0

    @staticmethod
    def tokenize(text):
        text = clean_cjk(text or "").lower()
        toks = []
        for seq in re.findall(r"[\u4e00-\u9fff]+|[a-z0-9]+", text):
            if re.match(r"[a-z0-9]", seq):
                toks.append(seq)
            elif len(seq) == 1:
                toks.append(seq)
            else:
                toks.extend(seq[i:i + 2] for i in range(len(seq) - 1))
        return toks

    def ensure(self):
        if self.ready:
            return
        with self.lock:
            if self.ready:
                return
            t0 = time.time()
            corpus = jload("qa_corpus.json")
            merged = list(corpus["chunks"])
            if os.path.isfile(os.path.join(DATA, "local_corpus.json")):
                try:
                    merged += list(jload("local_corpus.json").get("chunks") or [])
                except Exception as e:
                    sys.stderr.write(f"[rag] local_corpus.json 读取失败（已忽略）：{e}\n")
            self.chunks = [dict(ch, id=idx) for idx, ch in enumerate(merged)]
            inv = defaultdict(list)
            lens = []
            for cid, ch in enumerate(self.chunks):
                toks = self.tokenize(ch["title"] + "\n" + ch["text"])
                tf = Counter(toks)
                lens.append(len(toks))
                for tok, n in tf.items():
                    inv[tok].append((cid, n))
            self.inv = inv
            self.lens = lens
            self.N = len(self.chunks)
            self.ready = True
            sys.stderr.write(f"[rag] indexed {self.N} chunks in {time.time() - t0:.2f}s\n")

    def _in_scope(self, ch, subject, source):
        if source and ch.get("source") != source:
            return False
        if subject:
            m = ch.get("meta") or {}
            if m.get("subject", "") != subject and subject not in (m.get("subjects") or []):
                return False
        return True

    def search(self, query, topk=6, subject="", source="", mode="hybrid"):
        self.ensure()
        toks = self.tokenize(query)
        weights = Counter(toks)
        avg = sum(self.lens) / max(1, self.N)
        scores = defaultdict(float)
        for tok, w in weights.items():
            postings = self.inv.get(tok)
            if not postings:
                continue
            idf = math.log(1 + self.N / (1 + len(postings)))
            for cid, tf in postings:
                ch = self.chunks[cid]
                if not self._in_scope(ch, subject, source):
                    continue
                dl = self.lens[cid]
                scores[cid] += w * idf * (tf * 2.2) / (tf * 1.2 + 0.25 + 0.75 * dl / avg)
        bm25_sorted = sorted(scores.items(), key=lambda x: -x[1])

        vec_list, extra_sims = [], {}
        if mode != "keyword" and VEC_BRIDGE.status()["available"]:
            bm_head = [cid for cid, _ in bm25_sorted[:30]]
            vec_list, extra_sims = VEC_BRIDGE.search(query, topk=200, subject=subject, source=source, want_ids=bm_head)
        used_vec = bool(vec_list)
        self.last_retrieval = "hybrid" if used_vec else "keyword"

        if not used_vec:
            top_sc = bm25_sorted[0][1] if bm25_sorted and bm25_sorted[0][1] > 0 else 1.0
            pool = [{"cid": cid, "kw": sc, "sim": None, "final": min(1.0, sc / top_sc)}
                    for cid, sc in bm25_sorted[:300]]
            picked = rerank_concept(query, self.chunks, pool, topk, filter_source=source)
        else:
            # 分数校准加权融合：关键词主导精确词项，向量补充语义近义改写
            top_bm = bm25_sorted[0][1] if bm25_sorted and bm25_sorted[0][1] > 0 else 1.0
            vec_map = {int(cid): float(sim) for cid, sim in vec_list}
            bm_cand = [cid for cid, kw in bm25_sorted[:200] if kw >= 0.18 * top_bm]
            cand = list(dict.fromkeys(bm_cand + [cid for cid in vec_map.keys()]))
            pool = []
            for cid in cand:
                kw = scores.get(cid, 0.0)
                sim = vec_map.get(cid)
                if sim is None:
                    sim = float(extra_sims.get(str(cid), 0.0))
                if kw <= 0 and sim < 0.53:
                    continue
                kw_norm = min(1.0, kw / top_bm) if kw > 0 else 0.0
                vec_norm = min(1.0, max(0.0, (sim - 0.50) / 0.30)) if sim >= 0.50 else 0.0
                final = 0.6 * kw_norm + 0.4 * vec_norm
                pool.append({"cid": cid, "kw": kw, "sim": sim, "final": final})
            pool.sort(key=lambda x: (-x["final"], -(x["sim"] or 0)))
            picked = rerank_concept(query, self.chunks, pool, topk, filter_source=source)

        hits = []
        prev_sc = None
        for r in picked:
            h = self._hit(r["cid"], r.get("kw", 0.0))
            sc_show = round(min(1.0, max(0.0, r["final"])) * 100, 1)
            if prev_sc is not None and sc_show >= prev_sc:
                sc_show = round(prev_sc - 0.5, 1)
            prev_sc = sc_show
            h["score"] = sc_show
            if r.get("sim") is not None:
                h["vec_sim"] = round(r["sim"], 4)
            h["role"] = content_role(self.chunks[r["cid"]])
            hits.append(h)
        self.last_concept = is_concept_query(query) and source != "教材对照"
        return hits

    def _hit(self, cid, sc):
        ch = self.chunks[cid]
        return {
            "id": cid, "source": ch["source"], "sub": ch.get("sub", ""), "title": ch["title"],
            "loc": ch.get("loc", ""), "text": ch["text"], "meta": ch.get("meta") or {},
            "score": round(sc, 3),
        }



class VecBridge:
    """通过常驻子进程（venv Python + onnxruntime）做 bge 语义向量检索，主进程零第三方依赖。"""

    def __init__(self):
        self.proc = None
        self.lock = threading.Lock()
        self.buf = b""
        self.cache = OrderedDict() if "OrderedDict" in globals() else {}

    def _python_exe(self):
        env_py = os.environ.get("JIGU_VEC_PY")
        if env_py and os.path.isfile(env_py):
            return env_py
        cand = os.path.expanduser("~/.cache/jigu-rag/venv/bin/python")
        if os.path.isfile(cand):
            return cand
        return None

    def _kill(self):
        try:
            if self.proc and self.proc.poll() is None:
                self.proc.kill()
        except Exception:
            pass
        self.proc = None
        self.buf = b""

    def _start(self):
        self._kill()
        py = self._python_exe()
        if not py:
            raise RuntimeError("未找到向量推理 Python 环境")
        script = os.path.join(ROOT, "scripts", "vec_query_worker.py")
        proc = subprocess.Popen(
            [py, script], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, bufsize=0)
        self.proc = proc
        self.buf = b""
        line = self._readline(timeout=40)
        info = json.loads(line.decode("utf-8"))
        if not info.get("ready"):
            self._kill()
            raise RuntimeError("向量 worker 未就绪")
        sys.stderr.write(f"[vec] semantic worker ready ({info.get('n')} vectors)\n")

    def _readline(self, timeout=8):
        import select
        fd = self.proc.stdout.fileno()
        deadline = time.time() + timeout
        while b"\n" not in self.buf:
            left = deadline - time.time()
            if left <= 0:
                raise TimeoutError("向量检索超时")
            r, _, _ = select.select([fd], [], [], left)
            if not r:
                raise TimeoutError("向量检索超时")
            chunk = os.read(fd, 65536)
            if not chunk:
                raise RuntimeError("向量 worker 退出")
            self.buf += chunk
        line, self.buf = self.buf.split(b"\n", 1)
        return line

    def search(self, query, topk=200, subject="", source="", want_ids=None):
        key = (query, subject, source, len(want_ids or []), bool(os.path.isfile(os.path.join(DATA, "local_corpus.json"))))
        # 只对不含 want_ids 的重复查询做简单缓存意义不大，直接每次实时检索（约 20ms）
        with self.lock:
            for attempt in range(2):
                try:
                    if self.proc is None or self.proc.poll() is not None:
                        self._start()
                    payload = {"query": query, "topk": topk, "subject": subject or "", "source": source or ""}
                    if want_ids:
                        payload["want_ids"] = want_ids
                    self.proc.stdin.write((json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8"))
                    resp = json.loads(self._readline(timeout=8).decode("utf-8"))
                    if not resp.get("ok"):
                        raise RuntimeError(resp.get("error") or "向量检索失败")
                    return resp.get("hits") or [], resp.get("extra_sims") or {}
                except Exception as e:
                    self._kill()
                    if attempt == 1:
                        sys.stderr.write(f"[vec] 向量检索不可用，本次回退关键词检索：{e}\n")
        return [], {}

    def status(self):
        return {"available": self._python_exe() is not None and os.path.isfile(os.path.join(DATA, "qa_vec.f32"))}



RAG_INSTANCE = RAG()
VEC_BRIDGE = VecBridge()


def _snippet(text, query, width=74):
    for tok in sorted(set(RAG.tokenize(query)), key=len, reverse=True):
        if len(tok) < 2:
            continue
        i = text.find(tok)
        if i >= 0:
            a = max(0, i - width)
            b = min(len(text), i + len(tok) + width)
            return ("…" if a > 0 else "") + text[a:b].replace("\n", " ") + ("…" if b < len(text) else "")
    return text[:width * 2].replace("\n", " ") + ("…" if len(text) > width * 2 else "")


def concept_system_prompt(scope_note=""):
    return (
        "你是「文衡·问学」的汉语言文学概念释义助手，熟悉汉语言文学专业各门课程，写作风格参考维基百科百科词条的准确、直白与条理。" + (scope_note or "") +
        "用户正在检索一个专业概念或文学主题，请严格按以下结构与分寸回答："
        "1. 开篇第一段（不要加“综合回答”“概念释义”或任何标题，也不要编号）：用一段连贯的话（约110–180字）直接给出该概念、思潮流派、人物或著作是什么，下定义并点明其核心属性或学科/历史定位（例如“**审美意识形态**，是指……”“**浪漫主义**是18世纪末至19世纪初……文学思潮”“**文心雕龙**，是南朝刘勰撰著的……”）。第一句就直接陈述条目本身是什么，严禁以“某教材在第几章论述它”“该概念下设几节”这类目录或位置信息开头。"
        "2. 主体部分（用 2–4 个简短小标题或分点，标题概括具体内涵要点）：依据参考资料把概念本身讲透——核心内涵的几个规定层面、基本特征、理论渊源或典型例证/代表观点。必须写出实质性的学术内容与界定原句，不要空泛复述“第几章第几节讲什么”；课堂讲义与任课教师口径与教材正文并重参考。"
        "3. 末尾补充小节（仅当参考资料里含有标为【教材对照参考】的材料时才写，标题固定用“教材对照与位置”）：用 2–4 句话简要说明该概念在不同教材中的位置安排或界定侧重有何异同（引用对应 [资料n]）。如果资料里没有这类对照材料则直接省略本节。本节篇幅不超过全文的五分之一。"
        "通用要求：引用处在句末标注 [资料n]；OCR 与转写偶有同音错字（如“凤间”即“民间”、“意志文明”即“异质文明”），请按语境理解勿照抄错字；参考资料不足以支撑的部分明确说明，不要编造。"
    )


CONCEPT_SYSTEM_PROMPT_PLAIN = concept_system_prompt("")


def local_answer(question, hits):
    if not hits:
        return ("在知识库中未检索到与问题直接相关的段落。可以换用更具体的关键词，例如“校勘四法”“辑佚的方法”“《七略》六分法”“数字文献学的研究对象”，或检查教材对照中的相关主题单元。", [])
    toks = set(RAG.tokenize(question))
    core = query_core(question)
    concept_q = is_concept_query(question)
    cand = []
    main_hits = [h for h in hits if h.get("role") != "theme_map" and h.get("source") != "教材对照"] or hits
    main_hits = sorted(main_hits, key=lambda h: 0 if h.get("role") == "concept_entry" else 1)
    for rank, h in enumerate(main_hits[:5]):
        for s in _sentences(clean_cjk(h["text"])):
            s = s.strip()
            if len(s) < 10:
                continue
            ov = len(toks & set(RAG.tokenize(s)))
            if ov:
                score = ov * 1.2 + min(len(s), 90) / 90 * 0.6 + (0.35 if rank == 0 else 0.15 if rank == 1 else 0)
                if concept_q and re.search(r"是指|指的是|定义为|所谓.{1,30}[，,]?[是指]|是一种|的一种基本|具体说|^.{1,26}是", s) and len(s) <= 230:
                    score += 3.5 + (1.2 if core and core in s else 0)
                cand.append((score, rank, s, h))
    cand.sort(key=lambda x: -x[0])
    picked, seen = [], set()
    for sc, rank, s, h in cand:
        key = s[:18]
        if key in seen:
            continue
        seen.add(key)
        picked.append((h, s))
        if len(picked) >= 4:
            break
    if concept_q:
        lines = []
        if picked:
            first_s = picked[0][1].replace("\n", " ").strip()[:260]
            fh = picked[0][0]
            lines.append(f"{first_s}\n　　—— {fh['title']}" + (f"（{fh['loc']}）" if fh.get("loc") else ""))
            for h, s in picked[1:]:
                lines.append(f"· {s.replace(chr(10), ' ').strip()[:220]}\n　　—— {h['title']}")
        else:
            for h in main_hits[:2]:
                lines.append(f"{h['text'].replace(chr(10), ' ')[:240]}…\n　　—— {h['title']}")
        cmp_hits = [h for h in hits if h.get("role") == "theme_map"]
        if cmp_hits:
            ch = cmp_hits[0]
            lines.append(f"教材对照（补充）：{clean_cjk(ch['text']).replace(chr(10), ' ')[:200]}…\n　　—— {ch['title']}（{ch.get('loc', '')}）")
        lines.append("提示：当前为本地检索摘要模式。配置星火 API 后可生成按百科词条结构组织的完整释义。")
        return "\n".join(lines), hits
    lines = [f"在本地知识库中检索到 {len(hits)} 条相关材料，摘录要点如下："]
    if picked:
        for i, (h, s) in enumerate(picked, 1):
            s = s.replace("\n", " ").strip()
            if len(s) > 240:
                s = s[:240] + "…"
            src = h["title"] + (f"（{h['loc']}）" if h.get("loc") else "")
            lines.append(f"{i}. {s}\n　　—— {src}")
    else:
        for i, h in enumerate(hits[:3], 1):
            body = h["text"].replace("\n", " ")[:220]
            lines.append(f"{i}. {body}…\n　　—— {h['title']}（{h.get('loc', '')}）")
    lines.append("提示：当前为本地检索摘要模式。在左下角「设置」中填入星火大模型 API Password 后，系统会把上述检索材料交给星火生成更连贯的综述式回答，并保留出处。")
    return "\n".join(lines), hits


_ROLE_LABEL = {
    "concept_entry": "概念词条标准释义", "term_qa": "名词解释标准释义", "book_body": "教材正文原文", "lecture": "讲义/笔记/课件阐述",
    "quiz": "复习问答要点", "paper": "学术论述", "rec": "课堂讲授", "theme_map": "教材对照参考（只供最后对照小节用）",
    "toc": "目录位置参考", "other": "参考资料",
}


def qa_answer(question, cfg, history=None, subject="", source="", mode="hybrid"):
    t0 = time.time()
    RAG_INSTANCE.last_retrieval = "keyword"
    concept_q = is_concept_query(question) and source != "教材对照"
    search_topk = 6 if concept_q else 8
    hits = RAG_INSTANCE.search(question, topk=search_topk, subject=subject, source=source, mode=mode)
    retrieval = getattr(RAG_INSTANCE, "last_retrieval", "keyword")
    sources = [{
        "id": h["id"], "source": h["source"], "sub": h.get("sub", ""), "title": h["title"],
        "loc": h.get("loc", ""), "snippet": _snippet(h["text"], question),
        "text": h["text"][:1800], "meta": h.get("meta") or {}, "score": h["score"],
        "role": h.get("role") or content_role(h),
        **({"vec_sim": h["vec_sim"]} if "vec_sim" in h else {}),
    } for h in hits]
    if spark.spark_ok(cfg) and hits:
        if concept_q:
            use_hits = hits[:6]
            ctx = []
            for i, h in enumerate(use_hits, 1):
                lbl = _ROLE_LABEL.get(h.get("role") or content_role(h), "参考资料")
                ctx.append(f"[资料{i}] 【{lbl}】{h['sub'] or h['title']}｜{h['title']}｜{h.get('loc', '')}\n{h['text'][:1150]}")
        else:
            use_hits = [h for h in hits[:6] if (h.get("role") or content_role(h)) != "toc"][:6] or hits[:6]
            ctx = [f"[资料{i}] {h['source']}｜{h['sub'] or h['title']}｜{h['title']}｜{h.get('loc', '')}\n{h['text'][:1100]}"
                   for i, h in enumerate(use_hits, 1)]
        scope_note = ""
        if subject or source:
            scope_note = "用户已将检索范围限定为" + (f"课程「{subject}」" if subject else "") + (f"、资料类型「{source}」" if source else "") + "。"
        sys_prompt = concept_system_prompt(scope_note) if concept_q else (
            "你是「文衡·多课程教材对照与问学」的问学助手，熟悉汉语言文学专业各门课程。" + scope_note +
            "请仅依据给定的参考资料回答，用自然、有条理的中文给出综合回答，分点清晰、正文控制在 700 字左右（优先把核心论点与关键依据讲透，不要写成冗长论文），引用处标注 [资料n]。"
            "资料含教材目录、研究论文、复习问答、课程讲义、教材正文、课件要点、课堂录音纪要等：回答课程复习与考试类问题时，课堂录音和任课教师讲义体现的课堂口径优先；"
            "OCR 与语音转写资料偶有同音错字（如“凤间”即“民间”、“意志文明”即“异质文明”），请按语境理解勿照抄错字；"
            "若参考资料不足以回答，请明确说明并给出可检索的关键词，不要编造。"
        )
        messages = [{"role": "system", "content": sys_prompt}]
        for m in (history or [])[-4:]:
            if m.get("role") in ("user", "assistant") and m.get("content"):
                messages.append({"role": m["role"], "content": str(m["content"])[:1200]})
        messages.append({"role": "user", "content": "参考资料：\n" + "\n\n".join(ctx)[:8500] + "\n\n问题：" + question})
        try:
            ans = spark.spark_chat(cfg, messages)
            return {"answer": ans, "sources": sources, "mode": "spark", "retrieval": retrieval, "concept": concept_q, "ms": int((time.time() - t0) * 1000)}
        except Exception as e:
            ans, _ = local_answer(question, hits)
            return {"answer": ans + f"\n\n（星火大模型调用失败：{e}；已回退为本地检索摘要。）",
                    "sources": sources, "mode": "local-fallback", "retrieval": retrieval, "concept": concept_q, "ms": int((time.time() - t0) * 1000)}
    ans, _ = local_answer(question, hits)
    return {"answer": ans, "sources": sources, "mode": "local", "retrieval": retrieval, "concept": concept_q, "ms": int((time.time() - t0) * 1000)}


def meta_payload():
    reg = get_courses()
    courses = sorted(reg["courses"], key=lambda x: x.get("order", 99))
    total_books = sum(c.get("stats", {}).get("full_toc_books", 0) for c in courses)
    total_units = sum(c.get("stats", {}).get("units", 0) for c in courses)
    total_debates = sum(c.get("stats", {}).get("debates", 0) for c in courses)
    total_compared = sum(c.get("stats", {}).get("compared_books", 0) for c in courses)
    corpus = _cache.get("corpus_counts")
    if corpus is None:
        try:
            corpus = jload("qa_corpus.json")["counts"]
            _cache["corpus_counts"] = corpus
        except Exception:
            corpus = {"total": 0, "textbook": 0, "paper": 0, "papers": get_data("papers") and len(get_data("papers"))}
    by_src = dict(corpus.get("by_source") or {})
    total_chunks = corpus.get("total", 0)
    subjects = list(corpus.get("subjects") or [])
    if os.path.isfile(os.path.join(DATA, "local_corpus.json")):
        try:
            lc = jload("local_corpus.json").get("counts") or {}
            total_chunks += lc.get("total", 0)
            for k, v in (lc.get("by_source") or {}).items():
                by_src[k] = by_src.get(k, 0) + v
            for s in lc.get("subjects") or []:
                if s not in subjects:
                    subjects.append(s)
        except Exception:
            pass
    return {
        "app": {"name": APP_NAME, "subtitle": APP_SUBTITLE},
        "stats": {
            "courses": len(courses), "textbooks": total_books, "full_toc_books": total_books,
            "compared_books": total_compared, "units": total_units,
            "debates": total_debates, "papers": len(get_data("papers")),
            "chunks": total_chunks,
            "textbook_chunks": by_src.get("教材对照", corpus.get("textbook", 0)),
            "paper_chunks": by_src.get("研究论文", corpus.get("paper", 0)),
            "by_source": by_src, "subjects": subjects,
            "has_local_corpus": os.path.isfile(os.path.join(DATA, "local_corpus.json")),
            "vector": {"model": "bge-small-zh-v1.5", "dim": 512, "available": VEC_BRIDGE.status()["available"]},
        },
        "courses": [{
            "id": c["id"], "name": c["name"], "short": c["short"], "desc": c.get("desc", ""),
            "stats": c.get("stats", {}), "ui": c.get("ui", {}),
        } for c in courses],
        "settings": public_settings(),
    }


_LOADERS = {"textbook": _load_textbook, "papers": _load_papers}


# ------------------------------------------------------------------ HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "Jigu/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        if "/api/health" in str(args[0] if args else ""):
            return
        sys.stderr.write("[%s] %s\n" % (time.strftime("%H:%M:%S"), fmt % args))

    # ---------- 响应辅助
    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, (dict, list)):
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        elif isinstance(body, str):
            data = body.encode("utf-8")
        else:
            data = body or b""
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store" if ctype.startswith("application/json") else "no-cache")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def _json_body(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n) if n > 0 else b"{}"
            return json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            return {}

    def _send_file(self, full, mime):
        if not os.path.isfile(full):
            return self._send(404, {"error": "文件不存在"})
        size = os.path.getsize(full)
        start, end = 0, size - 1
        status = 200
        rng = self.headers.get("Range")
        if rng:
            m = re.match(r"bytes=(\d*)-(\d*)$", rng.strip())
            if m and (m.group(1) or m.group(2)):
                if m.group(1):
                    start = int(m.group(1))
                    end = int(m.group(2)) if m.group(2) else size - 1
                else:
                    n = int(m.group(2))
                    start = max(0, size - n)
                end = min(end, size - 1)
                if start > end or start >= size:
                    return self._send(416, b"", "text/plain", {"Content-Range": f"bytes */{size}"})
                status = 206
        length = end - start + 1
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        if self.command == "HEAD":
            return
        try:
            with open(full, "rb") as f:
                f.seek(start)
                remain = length
                while remain > 0:
                    chunk = f.read(min(65536, remain))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remain -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

    # ---------- 路由
    def do_GET(self):
        try:
            return self.route_get()
        except Exception as e:
            return self._send(500, {"error": f"服务器内部错误：{e}"})

    def do_HEAD(self):
        return self.do_GET()

    def do_POST(self):
        try:
            return self.route_post()
        except Exception as e:
            return self._send(500, {"error": f"服务器内部错误：{e}"})

    def route_get(self):
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)

        if path == "/api/health":
            return self._send(200, {"ok": True, "app": APP_NAME})
        if path == "/api/meta":
            return self._send(200, meta_payload())
        if path == "/api/settings":
            return self._send(200, public_settings())
        if path == "/api/courses":
            return self._send(200, courses_public())
        if path == "/api/textbook":
            qs = urllib.parse.parse_qs(parsed.query)
            meta = course_meta((qs.get("course") or [""])[0])
            if not meta:
                return self._send(404, {"error": "课程不存在"})
            tb, _ = get_course(meta["id"])
            return self._send(200, {
                "course": meta["id"], "meta": {k: meta.get(k) for k in ("id", "name", "short", "desc", "ui", "stats")},
                "data": tb, "notes": notes_for(meta["id"]),
                "courses": courses_public()["courses"],
            })
        if path.startswith("/files/textbook/"):
            part = path.rsplit("/", 1)[1]
            full = os.path.join(TEXTBOOK_PDF_DIR, part + ".pdf")
            if part in TEXTBOOK_PARTS and os.path.isfile(full):
                return self._send_file(full, "application/pdf")
            ep = os.path.join(TEXTBOOK_PDF_DIR, part + ".epub")
            if part in TEXTBOOK_PARTS and os.path.isfile(ep):
                return self._send_file(ep, MIME[".epub"])
            return self._send(404, {"error": "教材不存在"})
        if path.startswith("/files/paper/"):
            try:
                i = int(path.rsplit("/", 1)[1])
            except ValueError:
                return self._send(404, {"error": "论文不存在"})
            papers = get_data("papers")
            if 0 <= i < len(papers):
                return self._send_file(os.path.join(PAPER_PDF_DIR, papers[i]["file"]), "application/pdf")
            return self._send(404, {"error": "论文不存在"})
        if path == "/" or path == "/index.html":
            return self._send_file(os.path.join(WEB, "index.html"), MIME[".html"])
        if path == "/quiz.html":
            return self._send_file(os.path.join(WEB, "quiz.html"), MIME[".html"])
        if path.startswith("/static/"):
            rel = path[len("/static/"):]
            full = os.path.normpath(os.path.join(WEB, rel))
            if not full.startswith(WEB + os.sep):
                return self._send(403, {"error": "forbidden"})
            if os.path.isfile(full):
                mime = MIME.get(os.path.splitext(full)[1].lower(), "application/octet-stream")
                return self._send_file(full, mime)
        if path == "/favicon.ico":
            return self._send(204, b"", "image/x-icon")
        return self._send(404, {"error": "not found"})

    def route_post(self):
        path = urllib.parse.urlparse(self.path).path

        if path == "/api/qa":
            body = self._json_body()
            q = str(body.get("question") or "").strip()
            if not q:
                return self._send(400, {"error": "请输入问题"})
            if len(q) > 500:
                return self._send(400, {"error": "问题过长，请控制在 500 字以内"})
            hist = body.get("history") if isinstance(body.get("history"), list) else []
            subj = str(body.get("subject") or "").strip()[:40]
            src = str(body.get("source") or "").strip()[:20]
            mode = str(body.get("mode") or "hybrid").strip()[:16]
            return self._send(200, qa_answer(q, load_settings(), hist, subject=subj, source=src, mode=mode))

        if path == "/api/settings":
            body = self._json_body()
            cfg = load_settings()
            if body.get("clear"):
                cfg["spark_password"] = ""
            elif str(body.get("spark_password") or "").strip():
                cfg["spark_password"] = str(body["spark_password"]).strip()[:200]
            if body.get("spark_model"):
                mdl = str(body["spark_model"]).strip()[:40]
                if mdl in SPARK_MODELS or re.match(r"^[A-Za-z0-9._-]+$", mdl):
                    cfg["spark_model"] = mdl
            save_settings(cfg)
            return self._send(200, public_settings(cfg))

        if path == "/api/textbook/note":
            try:
                body = self._json_body()
                rec = add_note(body)
                return self._send(200, {"ok": True, "record": rec, "notes": notes_for(rec["course"])})
            except ValueError as e:
                return self._send(400, {"error": str(e)})

        if path == "/api/textbook/note/del":
            try:
                body = self._json_body()
                res = del_note(body)
                cid = _norm_course(body.get("course")) or "gudwen"
                return self._send(200, {"ok": True, "notes": notes_for(cid), **res})
            except ValueError as e:
                return self._send(400, {"error": str(e)})

        return self._send(404, {"error": "not found"})


def warmup():
    try:
        get_courses()
        get_data("textbook")
        get_course("lilun")
        get_data("papers")
        RAG_INSTANCE.ensure()
        if not os.path.exists(os.path.join(DATA, "qa_corpus.json")):
            sys.stderr.write("[warn] 缺少 data/qa_corpus.json，请先运行 scripts/build_qa_corpus.py\n")
    except Exception as e:
        sys.stderr.write(f"[warn] warmup failed: {e}\n")


def main():
    port = int(os.environ.get("PORT", "8765"))
    host = os.environ.get("HOST", "127.0.0.1")
    srv = ThreadingHTTPServer((host, port), Handler)
    srv.daemon_threads = True
    print(f"◆ {APP_NAME} · {APP_SUBTITLE} 已启动： http://{host}:{port}")
    threading.Thread(target=warmup, daemon=True).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        srv.shutdown()


if __name__ == "__main__":
    main()
