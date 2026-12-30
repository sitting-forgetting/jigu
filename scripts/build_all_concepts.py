#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""构建全库百科式概念词条（覆盖 12 个科目分类）。
来源分三类：
1. 童庆炳文学理论已审定的 72 个定义词条 + 72 个内涵例证词条（复用并扩展跨科 subjects）；
2. 题库 247 道名词解释参考答案 -> 干净标准定义词条（detail 缺干净速记时由星火扩写）；
3. 其余各科核心概念补充种子 -> 星火一次生成「定义 + 内涵例证」双段词条。
输出 data_src/concept_cards_all.json，并备份原始抽取稿。绝不含类书相关词条。"""
import json, os, re, sys, time, threading
from concurrent.futures import ThreadPoolExecutor, as_completed

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import server, spark
from concept_seeds_extra import SEED_PLAN, LILUN_CROSS_SHARE

DATA = os.path.join(ROOT, "data")
OUT_PATH = os.path.join(DATA_SRC := os.path.join(ROOT, "data_src"), "concept_cards_all.json")

VALID_SUBJECTS = {"语言学", "比较文学概论", "民间文学概论", "外国文学史（二）", "古代汉语", "古代文学",
                  "文选精读", "文学批评史", "现当代文学", "古典文献学", "文学理论", "儿童文学导论", "文献学与数字人文"}
SUBJECT_TB = {"语言学": "yuyan", "古代汉语": "gudaihanyu", "古代文学": "gudai", "文学批评史": "piping",
              "现当代文学": "xiandangdai", "古典文献学": "gudwen", "文学理论": "lilun"}


def clean_cjk(t):
    prev = None
    while prev != t:
        prev = t
        t = re.sub(r"([\u4e00-\u9fff])\s+([\u4e00-\u9fff])", r"\1\2", t)
    return t


def strip_notes(t):
    t = clean_cjk(t or "")
    # 去掉刷题批注页码，保留干净百科句子
    t = re.sub(r"[（(](?:书|教材|讲义|PDF|课件)?第?\s*\d+(?:\s*[–—-]\s*\d+)?\s*页?[^）)]{0,12}[）)]", "", t)
    t = re.sub(r"\s*\(\s*P\s*\d+(?:\s*[–-]\s*\d+)?\s*\)", "", t)
    t = re.sub(r"（\s*P\s*\d+(?:\s*[–-]\s*\d+)?\s*）", "", t)
    t = t.replace("**", "").replace("##", "").strip()
    return t


def extract_mj_cards(pub, loc):
    def is_mj(c):
        head = (c.get("title") or "")[:50] + (c.get("text") or "")[:80]
        return "名词解释" in head or "名解" in head

    best = {}
    for c in pub + loc:
        if not is_mj(c):
            continue
        raw = c.get("text") or ""
        m = re.search(r"参考答案[:：]\s*([\s\S]*?)(?:\n\s*\n|\n【|\n得分要点|\n解析|\n依据与页码|$)", raw)
        if not m:
            continue
        body = strip_notes(m.group(1))
        body = re.sub(r"^(答|答案)[:：]\s*", "", body).strip()
        if len(body) < 45 or len(body) > 650:
            continue
        if not re.search(r"是|是指|指|称为", body[:100]):
            continue
        t = (c.get("title") or "").strip()
        t = re.sub(r"^[\d一二三四五六七八九十]+[\.、\s]+", "", t)
        t = re.sub(r"^(名词解释|名解)\s*[:：]?\s*", "", t).strip().strip("《》「」 ")
        short = re.split(r"[（(]", t)[0].strip()
        if len(short) < 2 or len(short) > 16 or any(ch in short for ch in "，。？?；"):
            continue
        subj = (c.get("meta") or {}).get("subject") or c.get("sub") or ""
        if subj not in VALID_SUBJECTS:
            continue
        score = (1 if re.match(r"^.{1,24}(是|是指)", body) else 0) + (1 if 100 <= len(body) <= 340 else 0)
        key = short
        # detail 干净速记提取
        dm = re.search(r"【考场速记与提示[^】]*】\s*([\s\S]*?)(?:\n\s*得分要点|\n\s*依据与页码|\n\s*【|$)", raw)
        detail = ""
        if dm:
            seg = dm.group(1)
            if not re.search(r"错[:：]|\b[ABCD]\b|课件定位|选项|第\s*\d+\s*题", seg):
                lines = [re.sub(r"^[•\-\d\.、\s]+", "", ln).strip() for ln in seg.splitlines() if ln.strip()]
                seg2 = "。".join(ln.rstrip("。；") for ln in lines if ln) + "。"
                seg2 = strip_notes(seg2)
                if 55 <= len(seg2) <= 380:
                    detail = seg2
        item = best.get(key)
        cand = {"term": short, "title": short, "variant": "def", "body": body, "subjects": [subj],
                "tb_course": SUBJECT_TB.get(subj, ""), "loc": f"参课程复习资料（名词解释）· {c.get('loc','')}".strip(" ·"),
                "ref_book": "课程复习题库（名词解释）", "detail_from_quiz": detail, "score": score, "loc_raw": c.get("loc", "")}
        if item is None:
            cand["subjects"] = [subj]
            best[key] = cand
        else:
            if subj not in item["subjects"]:
                item["subjects"].append(subj)
            if cand["score"] > item["score"]:
                detail_keep = item.get("detail_from_quiz") or detail
                subs_keep = item["subjects"]
                best[key] = cand
                best[key]["subjects"] = subs_keep
                best[key]["detail_from_quiz"] = detail_keep
    return list(best.values())


def build_context_pool(pub, loc):
    pool = []
    # 公开 theme_map 与复习问答 + 本机教材正文/讲义/课件/笔记
    for c in pub:
        m = c.get("meta") or {}
        if c["source"] == "复习问答" or (c["source"] == "教材对照" and m.get("tab") == "units"):
            pool.append(c)
    for c in loc:
        if c["source"] in ("教材正文", "课程讲义", "课件要点", "课堂笔记"):
            pool.append(c)
    return pool


def find_context(term, subj, pool, limit=3):
    scored = []
    for c in pool:
        txt = c.get("text") or ""
        title = c.get("title") or ""
        cnt = txt.count(term)
        if not cnt:
            continue
        s = cnt * 2 + (8 if term in title else 0)
        sm = (c.get("meta") or {}).get("subject") or c.get("sub") or ""
        if sm == subj:
            s += 6
        scored.append((s, c))
    scored.sort(key=lambda x: -x[0])
    out = []
    for _, c in scored[:limit]:
        out.append(f"【{c.get('sub') or c.get('title','')[:24]}｜{c.get('loc','')[:30]}】{clean_cjk(c.get('text',''))[:520]}")
    return "\n\n".join(out)


SYS_PROMPT = (
    "你是严谨的中文语言文学学科百科撰稿人，写作风格参照维基百科词条。"
    "规则：第一句直接给出准确、完整、规范的定义；不写空话套话；不出现“教材指出”“某某教材认为”“根据材料”“参考答案”“考点”“得分”等字样；"
    "不使用任何 Markdown 符号（如 ** 或 #）；OCR 材料偶有错别字，请一律按规范汉字书写；不要编造具体页码。"
)


def llm_pair(term, subj, ctx, extra_note=""):
    user = (
        f"请为「{subj}」学科中的核心概念/条目「{term}」撰写百科词条的两个部分。\n"
        f"严格按以下格式输出（只输出这两块，不要任何前后说明）：\n"
        f"[定义]\n"
        f"（写 140–200 字：第一句必须以「{term}，是」或「{term}是」开头直接下定义，紧接 1–3 句补充其基本性质、范围或定位，句内不要再用书名号包裹 {term} 本身）\n"
        f"[详解]\n"
        f"（写 180–260 字：具体阐述其核心内涵、构成层面、主要特征、历史发展或经典文本例证，不要重复第一段定义句，不要写成提纲或分点列表，写成连贯的一段话）\n"
        f"{extra_note}\n"
        f"参考资料片段（仅供核对知识，不要照抄长句，也不要提及资料编号）：\n{ctx or '（无直接片段，请依据本学科通行可靠的学术定义撰写）'}"
    )
    for attempt in range(3):
        try:
            raw = spark.spark_chat(server.load_settings(), [
                {"role": "system", "content": SYS_PROMPT},
                {"role": "user", "content": user},
            ], timeout=95) or ""
        except Exception:
            raw = ""
        raw = raw.strip()
        m = re.search(r"\[定义\]\s*([\s\S]*?)\[详解\]\s*([\s\S]*)$", raw)
        if m:
            d, det = m.group(1).strip(), m.group(2).strip()
        else:
            parts = [p.strip() for p in raw.split("|||") if p.strip()]
            if len(parts) == 2:
                d, det = parts
            else:
                lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
                if len(lines) >= 2:
                    d, det = lines[0], " ".join(lines[1:])
                else:
                    continue
        d = re.sub(r"^\*\*|\*\*$", "", d).replace("**", "").strip()
        det = det.replace("**", "").strip()
        d = re.sub(r"^【定义】\s*", "", d)
        det = re.sub(r"^【详解】\s*", "", det)
        # 若模型把首句写成 “X”是... 或 「X」是...，统一去掉包裹词自身的引号让定义更干净
        d = re.sub(r"^[\"“「『](" + re.escape(term) + r")[\"”」』](?=[，,]?\s*是)", r"\1", d)
        if len(d) >= 80 and len(d) <= 420 and "是" in d[:80] and len(det) >= 80 and len(det) <= 460:
            if not any(bad in (d + det) for bad in ("得分要点", "参考答案", "【定义】", "[定义]", "教材指出")):
                return d, det
    return None


def llm_detail_only(term, subj, def_body, ctx):
    user = (
        f"已知「{term}」（属「{subj}」学科）的百科定义段为：\n{def_body}\n\n"
        f"请紧接着这段定义，为词条写第二段「内涵与例证」详解（170–250 字，连贯的一段话）："
        f"具体展开其核心规定、主要特征、内部层次、与相近概念的边界或定义中提到的经典例证。"
        f"不要重复第一句定义，不要出现“教材指出”“参考答案”“考点”“得分”等字样，不要 Markdown 标记，只输出正文一段。\n"
        f"补充参考片段（仅供核对，不要提及来源编号）：\n{ctx or '无'}"
    )
    for attempt in range(3):
        try:
            body = spark.spark_chat(server.load_settings(), [
                {"role": "system", "content": SYS_PROMPT},
                {"role": "user", "content": user},
            ], timeout=90) or ""
        except Exception:
            body = ""
        body = strip_notes(body.strip())
        if 80 <= len(body) <= 420 and "\n" not in body.strip()[:0] and "得分" not in body and "参考答案" not in body:
            return body
    return None


def main():
    t0 = time.time()
    pub = json.load(open(os.path.join(DATA, "qa_corpus.json"), encoding="utf-8"))["chunks"]
    loc = json.load(open(os.path.join(DATA, "local_corpus.json"), encoding="utf-8"))["chunks"]
    pool = build_context_pool(pub, loc)

    cards = []
    # 1. 童庆炳 72 个词条
    ents = json.load(open(os.path.join(DATA_SRC, "concept_entries.json"), encoding="utf-8"))
    dets = json.load(open(os.path.join(DATA_SRC, "concept_details.json"), encoding="utf-8"))
    det_map = {d["term"]: d for d in dets}
    for e in ents:
        term = e["term"]
        subs = ["文学理论"] + [s for s in LILUN_CROSS_SHARE.get(term, []) if s in VALID_SUBJECTS and s != "文学理论"]
        cards.append({"term": term, "title": term, "variant": "def", "body": strip_notes(e["text"]),
                      "subjects": subs, "tb_course": "lilun",
                      "loc": f"参童庆炳《文学理论教程》（第五版）· {e.get('ref_loc','')}".replace("参童庆炳《文学理论教程》（第五版）· 参", "参"),
                      "ref_book": "童庆炳《文学理论教程》（第五版）"})
        if term in det_map:
            cards.append({"term": term, "title": f"{term}（内涵与例证）", "variant": "detail",
                          "body": strip_notes(det_map[term]["text_body"]),
                          "subjects": list(subs), "tb_course": "lilun",
                          "loc": f"参童庆炳《文学理论教程》（第五版）· {det_map[term].get('ref_loc', e.get('ref_loc',''))}".replace("参童庆炳《文学理论教程》（第五版）· 参", "参"),
                          "ref_book": "童庆炳《文学理论教程》（第五版）"})

    # 2. 名解词条（同名合并 subjects）
    by_term_cards = {}
    for c in cards:
        by_term_cards.setdefault(c["term"], []).append(c)

    mj_cards = extract_mj_cards(pub, loc)
    detail_jobs = []  # (term, subj, def_body, subjects_list_ref, tb_course, loc, ref_book)
    for mc in mj_cards:
        term = mc["term"]
        if term in by_term_cards:
            # 已有同名词条（如童庆炳词条）：把名解科目并入共享 subjects，同时 detail 并入
            for c in by_term_cards[term]:
                for s in mc["subjects"]:
                    if s not in c["subjects"]:
                        c["subjects"].append(s)
            # 若该词条已有 detail 就不重复加名解 detail
            continue
        subs = list(mc["subjects"])
        def_card = {k: v for k, v in mc.items() if k not in ("detail_from_quiz", "score", "loc_raw")}
        def_card["loc"] = "参课程复习资料（名词解释题库）" + (f" · {mc['loc_raw']}" if mc.get("loc_raw") else "")
        cards.append(def_card)
        by_term_cards.setdefault(term, []).append(def_card)
        if mc.get("detail_from_quiz"):
            det_card = {"term": term, "title": f"{term}（内涵与例证）", "variant": "detail",
                        "body": mc["detail_from_quiz"], "subjects": subs, "tb_course": mc["tb_course"],
                        "loc": def_card["loc"], "ref_book": def_card["ref_book"]}
            cards.append(det_card)
            by_term_cards[term].append(det_card)
        else:
            detail_jobs.append({"kind": "mj_detail", "term": term, "subj": subs[0], "def_body": def_card["body"],
                                "ref_cards": [def_card]})

    # 3. 补充种子：已存在的共享 subjects，未存在的生成 def+detail
    pair_jobs = []
    added_terms = set(by_term_cards.keys())
    for subj, tbc, items in SEED_PLAN:
        for term, extra_subs in items:
            extra_subs = [s for s in extra_subs if s in VALID_SUBJECTS]
            if term in by_term_cards:
                for c in by_term_cards[term]:
                    for s in [subj] + extra_subs:
                        if s not in c["subjects"]:
                            c["subjects"].append(s)
                    if not c.get("tb_course") and tbc:
                        c["tb_course"] = tbc
                continue
            if "类书" in term:
                continue
            subs = [subj] + [s for s in extra_subs if s != subj]
            placeholder = {"term": term, "title": term, "variant": "def", "subjects": subs, "tb_course": tbc or SUBJECT_TB.get(subj, "")}
            by_term_cards[term] = [placeholder]
            added_terms.add(term)
            pair_jobs.append({"kind": "pair", "term": term, "subj": subj, "subs": subs, "tb_course": placeholder["tb_course"], "placeholder": placeholder})

    print(f"初始化完成：童庆炳卡后 {len(cards)} 张（含待 detail），待补 detail 名解 {len(detail_jobs)} 个，待生成双段新词 {len(pair_jobs)} 个", flush=True)

    total_tasks = len(detail_jobs) + len(pair_jobs)
    done_cnt = [0]
    lock = threading.Lock()

    def run_job(j):
        term, subj = j["term"], j["subj"]
        ctx = find_context(term, subj, pool, limit=3)
        if j["kind"] == "pair":
            res = llm_pair(term, subj, ctx)
            if res:
                d, det = res
                # 参考页码：找最贴近的一块教材正文/讲义 loc
                ref_loc = ""
                for c in pool:
                    if c["source"] in ("教材正文", "课程讲义") and term in c.get("text", ""):
                        ref_loc = c.get("loc", ""); break
                loc_txt = f"参{subj}教材与课程资料整理" + (f" · {ref_loc}" if ref_loc else "")
                pc = j["placeholder"]
                pc["body"] = d
                pc["loc"] = loc_txt
                pc["ref_book"] = f"{subj}教材与课程资料"
                dc = {"term": term, "title": f"{term}（内涵与例证）", "variant": "detail",
                      "body": det, "subjects": list(pc["subjects"]), "tb_course": pc["tb_course"],
                      "loc": loc_txt, "ref_book": pc["ref_book"]}
                return ("pair", j, d, det, dc)
            return ("fail_pair", j)
        else:
            det = llm_detail_only(term, subj, j["def_body"], ctx)
            if det:
                ref_c = j["ref_cards"][0]
                dc = {"term": term, "title": f"{term}（内涵与例证）", "variant": "detail",
                      "body": det, "subjects": list(ref_c["subjects"]), "tb_course": ref_c["tb_course"],
                      "loc": ref_c["loc"], "ref_book": ref_c["ref_book"]}
                return ("mj_detail", j, dc)
            return ("fail_detail", j)

    all_jobs = detail_jobs + pair_jobs
    results_cards_add = []
    fails = []
    with ThreadPoolExecutor(max_workers=14) as ex:
        futs = [ex.submit(run_job, j) for j in all_jobs]
        for f in as_completed(futs):
            try:
                r = f.result()
            except Exception:
                continue
            kind = r[0]
            with lock:
                done_cnt[0] += 1
                n = done_cnt[0]
                if kind == "pair":
                    _, j, d, det, dc = r
                    results_cards_add.append(j["placeholder"])
                    results_cards_add.append(dc)
                elif kind == "mj_detail":
                    results_cards_add.append(r[2])
                elif kind == "fail_pair":
                    fails.append(r[1])
                    # 移除 placeholder 以免留下无 body 空壳
                    ph = j["placeholder"]
                    if ph in results_cards_add:
                        results_cards_add.remove(ph)
                elif kind == "fail_detail":
                    fails.append(r[1])
                if n % 40 == 0 or n == total_tasks:
                    print(f"进度 {n}/{total_tasks}（{time.time()-t0:.0f}s），临时失败 {len(fails)}", flush=True)
                    # 断点备份（合并已有效卡）
                    valid_base = [c for c in cards if c.get("body")]
                    tmp_all = valid_base + results_cards_add
                    json.dump(tmp_all, open(os.path.join(DATA_SRC, "concept_cards_progress.json"), "w", encoding="utf-8"), ensure_ascii=False)

    # 串行补跑失败的 pair 和 detail（最多 2 轮）
    for round_no in range(2):
        if not fails:
            break
        print(f"开始第 {round_no+1} 轮失败补跑，数量 {len(fails)}", flush=True)
        retry = fails[:]
        fails = []
        for j in retry:
            r = run_job(j)
            if r[0] == "pair":
                _, jj, d, det, dc = r
                # 移除 placeholder 后替换为正式 def + detail
                ph = jj["placeholder"]
                for idx, c in enumerate(results_cards_add):
                    if c is ph:
                        results_cards_add[idx] = c  # no-op
                # ph 从未进 results_cards_add（fail 时已过滤），直接 append 正式 def（ph 字段已填好）
                results_cards_add.append(ph)
                results_cards_add.append(dc)
            elif r[0] == "mj_detail":
                results_cards_add.append(r[2])
            else:
                fails.append(j)

    # 清理无 body 的 placeholder（若有彻底失败的 pair 词条，其 detail 也会孤儿，按 term 过滤掉孤儿 detail）
    valid_terms_with_def = {c["term"] for c in cards + results_cards_add if c.get("body") and c["variant"] == "def"}
    final_cards = [c for c in cards if c.get("body")] + [c for c in results_cards_add if c.get("body")]
    # 去重 (term, variant)（同 term 只保留一张 def 和一张 detail）
    dedup = {}
    order_keys = []
    for c in final_cards:
        k = (c["term"], c["variant"])
        if c["variant"] == "detail" and c["term"] not in valid_terms_with_def:
            continue
        if k not in dedup:
            dedup[k] = c
            order_keys.append(k)
    clean_cards = [dedup[k] for k in order_keys]
    # 确保 subjcets 非空且 tb_course 与主 subject 一致（若有）
    for c in clean_cards:
        if not c["subjects"]:
            c["subjects"] = ["文学理论"]
        for s in list(c["subjects"]):
            if s not in VALID_SUBJECTS:
                c["subjects"].remove(s)
        if not c.get("tb_course"):
            c["tb_course"] = SUBJECT_TB.get(c["subjects"][0], "")

    json.dump(clean_cards, open(OUT_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    terms_n = len({c["term"] for c in clean_cards})
    print(f"DONE all concepts: cards={len(clean_cards)}, unique_terms={terms_n}, 最终未成功词条数={len(fails)}, 用时 {time.time()-t0:.0f}s", flush=True)
    if fails:
        print("未成功词条名:", [j["term"] for j in fails], flush=True)


if __name__ == "__main__":
    main()
