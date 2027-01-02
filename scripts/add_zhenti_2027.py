#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 2027-01 收集的 6 科新真题（诗经 6 年级、古代汉语 2、中国古代诗歌、外国文学史一、
现代文学经典名著导读、马克思与现代美学）注入刷题本 web/quiz.html，并同步到公开问学库
data/qa_corpus.json 与向量矩阵 data/qa_vec.f32（幂等：重复运行不会重复追加）。

用法：
  /usr/bin/python3 scripts/add_zhenti_2027.py            # 全流程（含自动调用 venv 重算向量）
  ~/.cache/jigu-rag/venv/bin/python scripts/add_zhenti_2027.py --encode-only
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
SRC_DIR = ROOT / "data_src"
CACHE = os.path.expanduser("~/.cache/jigu-rag")
BATCH = "zt2027_01"

SPECS = [
    ("zt_shijing", "zt_sj", "古代文学"),
    ("zt_gu2", "zt_gu2", "古代汉语"),
    ("zt_gushi", "zt_gs", "古代文学"),
    ("zt_fl1", "zt_fl1", "外国文学史（一）"),
    ("zt_xdzj", "zt_xd", "现当代文学"),
    ("zt_mxms", "zt_mx", "文学理论"),
]


def load_mod(name):
    spec = importlib.util.spec_from_file_location(name, str(SRC_DIR / (name + ".py")))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def build_subjects():
    subs = []
    for mod_name, prefix, kb_subject in SPECS:
        m = load_mod(mod_name)
        meta = dict(m.META)
        raw_items = list(m.ITEMS)
        if mod_name == "zt_shijing":
            raw_items += list(load_mod("zt_shijing_essay").ITEMS_ESSAY)
        items = []
        for idx, it in enumerate(raw_items, 1):
            row = {
                "id": f"{prefix}{idx:02d}",
                "mod": it.get("mod", 0),
                "type": it["type"],
                "origin": it.get("origin", "真题"),
                "years": list(it.get("years") or []),
                "set": it.get("set", ""),
                "q": it["q"],
                "ans": it["ans"],
                "points": list(it.get("points") or []),
                "rubric": it.get("rubric", ""),
                "exp": it.get("exp", ""),
                "src": it.get("src", ""),
                "flag": it.get("flag", ""),
            }
            if row["type"] == "blank":
                assert it.get("blanks"), f"blank missing blanks: {it['q']}"
                row["blanks"] = it["blanks"]
            items.append(row)
        # 确保 typeLabels 覆盖该科所有实际出现的 type
        for t in {x["type"] for x in items}:
            meta.setdefault("typeLabels", {}).setdefault(t, t)
        meta["items"] = items
        meta["_kb_subject"] = kb_subject
        subs.append(meta)
    return subs


def patch_quiz_html(new_subs):
    p = ROOT / "web" / "quiz.html"
    s = p.read_text(encoding="utf-8")
    m = re.search(r"const DATA = (\[.*?\]);\n", s, re.S)
    assert m, "cannot find const DATA"
    data = json.loads(m.group(1))
    old_keys = {d["key"] for d in data}
    new_keys = {d["key"] for d in new_subs}
    orig7_keys_fixed = ["ling", "comp", "wx", "et", "xs", "folk", "fl"]
    assert new_keys.isdisjoint(set(orig7_keys_fixed)), f"new key collides with original 7: {new_keys & set(orig7_keys_fixed)}"

    # 保留原有 7 科（按原顺序不动，保留所有 id 与用户进度）；幂等去掉之前已注入的新科
    base = [d for d in data if d["key"] not in new_keys]
    orig7_keys = ["ling", "comp", "wx", "et", "xs", "folk", "fl"]
    assert [d["key"] for d in base] == orig7_keys, f"unexpected base order: {[d['key'] for d in base]}"

    public_subs = []
    for d in new_subs:
        d2 = {k: v for k, v in d.items() if k != "_kb_subject"}
        public_subs.append(d2)
    merged = base + public_subs

    all_ids = [i["id"] for d in merged for i in d["items"]]
    assert len(all_ids) == len(set(all_ids)), "duplicate item id found"
    orig_ids_before = {i["id"] for d in base for i in d["items"]}
    assert len(orig_ids_before) == 1208, f"original item count changed: {len(orig_ids_before)}"

    s = s[:m.start()] + "const DATA = " + json.dumps(merged, ensure_ascii=False) + ";\n" + s[m.end():]

    # freq 过滤分支（多年连考高频题）：计数处 + startSpecial 实际筛选处
    old_cnt = "        else if(t.mode === 'types') n = s.items.filter(i => t.val.indexOf(i.type) !== -1).length;\n"
    new_cnt = old_cnt + "        else if(t.mode === 'freq') n = s.items.filter(i => (i.years || []).length >= Number(t.val)).length;\n"
    if "t.mode === 'freq'" not in s:
        assert old_cnt in s, "count mode anchor missing"
        s = s.replace(old_cnt, new_cnt, 1)

    old_sp = "  else if(mode === 'types') items = s.items.filter(i => val.indexOf(i.type) !== -1);\n"
    new_sp = old_sp + "  else if(mode === 'freq') items = s.items.filter(i => (i.years || []).length >= Number(val)).slice().sort((a, b) => (b.years || []).length - (a.years || []).length);\n"
    if "mode === 'freq'" not in s[s.index("function startSpecial"):]:
        assert old_sp in s, "startSpecial anchor missing"
        s = s.replace(old_sp, new_sp, 1)

    old_yb = "  const yearBadges = yearSet.map(y => '<span class=\"badge red\">' + esc(y) + '</span>').join('');\n"
    new_yb = "  yearSet.sort((a, b) => (/^\\d{4}级$/.test(a) && /^\\d{4}级$/.test(b)) ? a.localeCompare(b) : 0);\n" + old_yb
    if "yearSet.sort(" not in s:
        assert old_yb in s, "yearBadges anchor missing"
        s = s.replace(old_yb, new_yb, 1)
    p.write_text(s, encoding="utf-8")
    print("web/quiz.html updated: total subjects =", len(merged), "total items =", len(all_ids))
    return [d for d in new_subs]


def patch_index_and_qa_js():
    ip = ROOT / "web" / "index.html"
    s = ip.read_text(encoding="utf-8")
    s = s.replace('title="期末七科刷题、模拟考与倒计时"', 'title="期末刷题、历年真题卷、模拟考与倒计时"')
    s = s.replace("<small>期末七科</small>", "<small>七科与真题</small>")
    s = s.replace("期末七科刷题本 · 作答与进度留在当前浏览器", "期末刷题本 · 七科题库＋历年真题卷 · 作答与进度留在当前浏览器")
    ip.write_text(s, encoding="utf-8")

    jp = ROOT / "web" / "js" / "qa.js"
    js = jp.read_text(encoding="utf-8")
    if '"外国文学史（一）"' not in js:
        target = '"文选精读", "外国文学史（二）",'
        assert target in js, "SUBJECT_ORDER anchor missing"
        js = js.replace(target, '"文选精读", "外国文学史（一）", "外国文学史（二）",', 1)
        jp.write_text(js, encoding="utf-8")
        print("qa.js SUBJECT_ORDER updated")


def sync_qa_corpus(subjects):
    qp = DATA_DIR / "qa_corpus.json"
    doc = json.loads(qp.read_text(encoding="utf-8"))
    chunks = [c for c in doc["chunks"] if (c.get("meta") or {}).get("quiz_batch") != BATCH]
    base_n = len(chunks)

    new_blocks = []
    for s in subjects:
        kb_sub = s["_kb_subject"]
        for it in s["items"]:
            yrs = "、".join(it["years"]) if it["years"] else "未标年份"
            qlabel = s["typeLabels"].get(it["type"], it["type"])
            pts = "；".join(it["points"])
            text = f"【真题·{s['title']}（{yrs}）·{qlabel}】{it['q']}\n采分点：{pts}\n参考答案：{it['ans']}\n"
            new_blocks.append({
                "source": "复习问答",
                "sub": s["title"] + "真题",
                "title": it["q"] if len(it["q"]) <= 140 else it["q"][:138] + "…",
                "loc": it["src"] or f"{s['title']}真题",
                "text": text,
                "meta": {
                    "kind": "quiz",
                    "subject": kb_sub,
                    "subjects": [kb_sub],
                    "origin": "历年真题",
                    "years": it["years"],
                    "quiz_batch": BATCH,
                    "quiz_id": it["id"],
                    "quiz_key": s["key"],
                },
            })

    merged = chunks + new_blocks
    for i, ch in enumerate(merged):
        ch["id"] = i
    doc["chunks"] = merged
    doc["built_at"] = time.strftime("%Y-%m-%d %H:%M:%S")

    # 更新 counts 与 subjects 列表
    by_source = {}
    for ch in merged:
        by_source[ch["source"]] = by_source.get(ch["source"], 0) + 1
    cnt = doc.setdefault("counts", {})
    cnt["total"] = len(merged)
    if isinstance(cnt.get("textbook"), int) and "教材对照" in by_source:
        cnt["textbook"] = by_source["教材对照"]
    if isinstance(cnt.get("paper"), int) and "研究论文" in by_source:
        cnt["paper"] = by_source["研究论文"]
    cnt["by_source"] = by_source

    subs_set = set()
    for ch in merged:
        m = ch.get("meta") or {}
        for x in (m.get("subjects") or []):
            subs_set.add(x)
    order = ["比较文学概论", "语言学", "文选精读", "外国文学史（一）", "外国文学史（二）",
             "民间文学概论", "儿童文学导论", "古典文献学", "文学理论", "古代文学",
             "现当代文学", "古代汉语", "文学批评史", "文献学与数字人文"]
    ordered = [x for x in order if x in subs_set] + sorted(subs_set - set(order))
    cnt["subjects"] = ordered

    qp.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"qa_corpus updated: base={base_n}, added quiz blocks={len(new_blocks)}, total={len(merged)}")
    print("subjects list:", ordered)


def encode_vectors():
    sys.path.insert(0, str(ROOT / "scripts"))
    import numpy as np
    import onnxruntime as ort
    import build_vectors as bv

    doc = json.loads((DATA_DIR / "qa_corpus.json").read_text(encoding="utf-8"))
    merged = doc["chunks"]
    parts = os.path.join(CACHE, "qa_vec.f32.parts")
    shutil.rmtree(parts, ignore_errors=True)
    tok = bv.BertWordPiece(os.path.join(CACHE, "vocab.txt"))
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 4
    sess = ort.InferenceSession(os.path.join(CACHE, "model_quantized.onnx"),
                                sess_options=opts, providers=["CPUExecutionProvider"])
    bv.encode_corpus("qa_vec.f32", merged, tok, sess)
    arr = np.fromfile(str(DATA_DIR / "qa_vec.f32"), dtype=np.float32).reshape(-1, 512)
    assert arr.shape == (len(merged), 512), f"shape mismatch {arr.shape} vs {len(merged)}"
    meta_p = DATA_DIR / "vec_meta.json"
    if meta_p.is_file():
        vm = json.loads(meta_p.read_text(encoding="utf-8"))
        vm["public_chunks"] = len(merged)
        meta_p.write_text(json.dumps(vm, ensure_ascii=False, indent=2), encoding="utf-8")
    print("DONE vectors aligned:", arr.shape)


def main():
    if "--encode-only" in sys.argv:
        encode_vectors()
        return
    subs = build_subjects()
    patch_quiz_html(subs)
    patch_index_and_qa_js()
    sync_qa_corpus(subs)
    venv_py = os.path.expanduser("~/.cache/jigu-rag/venv/bin/python")
    subprocess.run([venv_py, __file__, "--encode-only"], check=True)
    subprocess.run(["/usr/bin/python3", str(ROOT / "scripts" / "build_pages.py")], cwd=str(ROOT), check=True)
    print("ALL DONE: quiz.html + qa_corpus + vectors + docs built.")


if __name__ == "__main__":
    main()
