#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json, os, sys, time
from concurrent.futures import ThreadPoolExecutor, as_completed

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_all_concepts as b

CHILD_SEEDS = [
    "儿童本位论", "儿童观", "游戏精神", "幼儿文学", "儿童视角", "超人体童话", "拟人体童话", "常人体童话",
    "寓言", "寓言诗", "儿歌", "童谣", "摇篮曲", "数数歌", "问答歌", "绕口令", "颠倒歌", "儿童诗", "童话诗",
    "儿童小说", "图画书", "无字书", "桥梁书", "动物小说", "儿童科幻小说", "大自然文学", "宝物母题", "变形母题",
    "禁忌母题", "三叠式", "灰姑娘母题", "原型", "原始思维", "万物有灵论", "纯真美", "稚拙美", "欢愉美",
    "变幻美", "质朴美", "寓教于乐", "儿童文学的双重读者", "补偿心理", "宣泄说", "顽童形象", "小英雄形象",
    "童年书写", "拟人手法", "夸张手法", "类型化人物",
]

def main():
    t0 = time.time()
    data_p = os.path.join(ROOT, "data_src", "concept_cards_all.json")
    existing = json.load(open(data_p, encoding="utf-8"))
    have_pairs = {(c["term"], c["variant"]) for c in existing}
    by_term = {}
    for c in existing:
        by_term.setdefault(c["term"], []).append(c)

    pub = json.load(open(os.path.join(ROOT, "data", "qa_corpus.json"), encoding="utf-8"))["chunks"]
    loc = json.load(open(os.path.join(ROOT, "data", "local_corpus.json"), encoding="utf-8"))["chunks"]
    pool = b.build_context_pool(pub, loc)

    mjs = b.extract_mj_cards(pub, loc)
    new_def_mj = []
    new_detail_jobs = []
    for mc in mjs:
        t = mc["term"]
        if t in by_term:
            for c in by_term[t]:
                for s in mc["subjects"]:
                    if s not in c["subjects"]:
                        c["subjects"].append(s)
            continue
        subs = list(mc["subjects"])
        dc = {"term": t, "title": t, "variant": "def", "body": mc["body"], "subjects": subs,
              "tb_course": mc["tb_course"],
              "loc": "参课程复习资料（名词解释题库）" + (f" · {mc['loc_raw']}" if mc.get("loc_raw") else ""),
              "ref_book": "课程复习题库（名词解释）"}
        new_def_mj.append(dc)
        if t not in [d["term"] for d in new_detail_jobs] and (t, "detail") not in have_pairs:
            new_detail_jobs.append({"kind": "mj_detail", "term": t, "subj": subs[0], "def_body": dc["body"], "ref_c": dc})

    pair_jobs = []
    for term in CHILD_SEEDS:
        if term in by_term or term in [j["term"] for j in pair_jobs]:
            # 若已存在但缺儿童文学导论 subjects，把儿童文学导论加入共享
            if term in by_term:
                for c in by_term[term]:
                    if "儿童文学导论" not in c["subjects"]:
                        c["subjects"].append("儿童文学导论")
            continue
        pair_jobs.append({"kind": "pair", "term": term, "subj": "儿童文学导论", "subs": ["儿童文学导论"]})

    print(f"补漏任务：新名解 def {len(new_def_mj)} 个，待补 detail {len(new_detail_jobs)} 个，儿童文学新双段词 {len(pair_jobs)} 个", flush=True)

    def run(j):
        ctx = b.find_context(j["term"], j["subj"], pool, limit=3)
        if j["kind"] == "pair":
            res = b.llm_pair(j["term"], j["subj"], ctx)
            if res:
                d, det = res
                loc_txt = f"参儿童文学导论教材与课程资料整理"
                for c in pool:
                    if c["source"] in ("课程讲义", "课堂笔记", "课件要点") and j["term"] in c.get("text", ""):
                        loc_txt += f" · {c.get('loc','')}"; break
                return ("pair", j, d, det, loc_txt)
        else:
            det = b.llm_detail_only(j["term"], j["subj"], j["def_body"], ctx)
            if det:
                return ("mj_detail", j, det)
        return None

    add_cards = []
    jobs = new_detail_jobs + pair_jobs
    with ThreadPoolExecutor(max_workers=14) as ex:
        futs = {ex.submit(run, j): j for j in jobs}
        done = 0
        for f in as_completed(futs):
            r = f.result()
            j = futs[f]
            done += 1
            if r and r[0] == "pair":
                _, jj, d, det, loc_txt = r
                add_cards.append({"term": jj["term"], "title": jj["term"], "variant": "def", "body": d,
                                  "subjects": list(jj["subs"]), "tb_course": "",
                                  "loc": loc_txt, "ref_book": "儿童文学导论教材与课程资料"})
                add_cards.append({"term": jj["term"], "title": f"{jj['term']}（内涵与例证）", "variant": "detail",
                                  "body": det, "subjects": list(jj["subs"]), "tb_course": "",
                                  "loc": loc_txt, "ref_book": "儿童文学导论教材与课程资料"})
            elif r and r[0] == "mj_detail":
                rc = j["ref_c"]
                add_cards.append({"term": j["term"], "title": f"{j['term']}（内涵与例证）", "variant": "detail",
                                  "body": r[2], "subjects": list(rc["subjects"]), "tb_course": rc["tb_course"],
                                  "loc": rc["loc"], "ref_book": rc["ref_book"]})
            else:
                print("未成功:", j["term"], j["kind"], flush=True)

    merged = existing + new_def_mj + add_cards
    dedup, order = {}, []
    for c in merged:
        k = (c["term"], c["variant"])
        if k not in dedup:
            dedup[k] = c; order.append(k)
    final = [dedup[k] for k in order]
    json.dump(final, open(data_p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"合并完成：总卡 {len(final)}，unique_terms={len({c['term'] for c in final})}，用时 {time.time()-t0:.0f}s", flush=True)

if __name__ == "__main__":
    main()
