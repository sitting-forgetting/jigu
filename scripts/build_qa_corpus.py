#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""构建知识问答语料库 data/qa_corpus.json。

来源三类：
1. 教材对照知识：五门课程各教材全书概览与章节目录、主题单元对照、异同实录、教材谱系；
2. 研究论文：24 篇数字文献学 / 目录学 / 校勘学论文全文分段；
3. 类书原典：《初学记》《太平广记》《白氏六帖》条目。

用法：python3 scripts/build_qa_corpus.py
"""
import json
import os
import re
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")


def load(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as f:
        return json.load(f)


def clean(text):
    return re.sub(r"[ \t]+", " ", str(text or "")).strip()


def _pg(o):
    return f"（p.{o['page']}）" if o.get("page") not in (None, "") else ""


def build_textbook_chunks(tb, cmeta=None, cid=None, cname=None):
    """把一门课程的教材对照数据切成可检索的文本切片。"""
    cmeta = cmeta or {}
    cid = cid or tb.get("course_id") or "gudwen"
    cname = cname or tb.get("title") or "古典文献学"
    chunks = []
    main = tb["main"]
    main_id = main.get("id") or "zhangsanxi"
    main_short = main.get("short") or "基准本"
    toc_unit = main.get("toc_unit") or "章"
    sec_unit = main.get("sec_unit") or "节"
    main_book = {
        "id": main_id, "short": main_short, "category": "main",
        "book": f'{main["author"]}《{main["name"]}》', "author": main["author"], "name": main["name"],
        "edition": main.get("edition", "基准教材"), "year": main.get("year", ""),
        "publisher": main.get("publisher", ""), "pages": main.get("pages", ""),
        "pdf": main.get("pdf", ""), "structure": main.get("structure", ""),
        "structure_detail": main.get("structure_detail", ""), "blurb": main.get("note", ""),
        "apparatus": main.get("apparatus", ""), "toc": tb["toc"], "end_matter": tb.get("end_matter", []),
        "chapters": tb["stats"].get("chapters", len(tb["toc"])), "sections": tb["stats"].get("sections", 0),
        "toc_unit": toc_unit, "sec_unit": sec_unit,
    }
    books = [main_book] + tb["companions"]

    for bk in books:
        bid = bk["id"]
        short = bk.get("short", main_short)
        # 全书概览
        year = bk.get("year", "")
        lines = [
            f"《{bk['name']}》{bk.get('author', '')}，{bk.get('publisher', '')}{('，' + str(year) + '年') if year else ''}"
            + (f"，{bk.get('edition')}" if bk.get("edition") else "") + (f"，{bk.get('pages')} 页。" if bk.get("pages") else "。"),
            f"所属课程：{cname}。结构：{bk.get('structure', '')}。{bk.get('structure_detail', '')}",
        ]
        if bk.get("blurb"):
            lines.append("内容提要：" + clean(bk["blurb"]))
        if bk.get("features"):
            lines.append("本书特点：" + "；".join(clean(x) for x in bk["features"]))
        if bk.get("apparatus"):
            lines.append("全书体例：" + bk["apparatus"])
        if bk.get("profile_src"):
            lines.append("版本信息：" + bk["profile_src"])
        if bk.get("note"):
            lines.append("说明：" + bk["note"])
        chunks.append({
            "source": "教材对照", "sub": f"{cname} · {bk['book']}", "title": f"《{bk['name']}》· 全书概览",
            "loc": f"{cname} · {short} · 导读", "text": "\n".join(lines),
            "meta": {"kind": "textbook", "course": cid, "book": bid, "tab": "toc", "unit": None},
        })

        # 章节目录
        for ch in bk.get("toc", []):
            head = (ch.get("no", "") + "　" + ch.get("title", "")).strip() if ch.get("no") != ch.get("title") else ch.get("title", "")
            body = [f"{head}{_pg(ch)}"]
            for sec in ch.get("sections", []):
                body.append(f"{sec.get('title', '')}{_pg(sec)}")
                for sub in (sec.get("subs") or sec.get("items") or []):
                    nm = sub.get("title") or sub.get("name") or ""
                    body.append(f"　　{nm}{_pg(sub)}")
            if ch.get("back"):
                body.append("章末：" + "、".join(f"{a[0]}（p.{a[1]}）" for a in ch["back"] if isinstance(a, (list, tuple))))
            if ch.get("items") and not ch.get("sections"):
                for it in ch["items"]:
                    body.append(f"{it.get('title') or it.get('name')}{_pg(it)}")
            loc = f"{cname} · {short} · {ch.get('part') or ch.get('no', '')}"
            chunks.append({
                "source": "教材对照", "sub": f"{cname} · {bk['book']}",
                "title": f"《{bk['name']}》· {head}",
                "loc": loc, "text": "\n".join(body),
                "meta": {"kind": "textbook", "course": cid, "book": bid, "tab": "toc", "unit": None},
            })
        if bk.get("end_matter"):
            chunks.append({
                "source": "教材对照", "sub": f"{cname} · {bk['book']}", "title": f"《{bk['name']}》· 书末附录与参考文献",
                "loc": f"{cname} · {short} · 书末",
                "text": "书末内容：" + "；".join(f"{e['name']}{_pg(e)}" for e in bk["end_matter"]),
                "meta": {"kind": "textbook", "course": cid, "book": bid, "tab": "toc", "unit": None},
            })

    # 各主题单元对照
    for u in tb["units"]:
        page_txt = f"，{main_short} p.{u['page']}" if u.get("page") not in (None, "") else ""
        lines = [
            f"课程：{cname}。主题：{u['title']}（{u.get('no', '')}{page_txt}）。",
            "内容要点：" + (u.get("tagline") or ""),
        ]
        if u.get("note"):
            lines.append("基准本说明：" + u["note"])
        lines.append(f"基准本【{main['author']}《{main['name']}》】{u.get('no', '')} {u.get('title', '')}{('（p.' + str(u['page']) + '）') if u.get('page') not in (None, '') else ''}下设 {len(u.get('sections', []))} {sec_unit}：")
        for sec in u.get("sections", []):
            subs = sec.get("items") or sec.get("subs") or []
            lines.append(f"· {sec.get('title', '')}{_pg(sec)}" + ("：" + "；".join(f"{(it.get('name') or it.get('title'))}{_pg(it)}" for it in subs) if subs else ""))
        if u.get("classics"):
            lines.append("相关经典与注记：" + "；".join(f"{c['name']}（{c.get('note', '')}）" for c in u["classics"]))
        lines.append("各家教材如何处理同一主题：")
        for o in u.get("other", []):
            if not o.get("book"):
                continue
            if o.get("absent"):
                lines.append(f"【{o['book']}】未设专章：{o.get('none', '')}。{o.get('note', '')}")
            elif o.get("status") == "待补":
                lines.append(f"【{o['book']}】暂未录入。")
            else:
                lines.append(f"【{o['book']}】{o.get('view', '')}")
                if o.get("quote"):
                    lines.append(f"　引文：{o['quote']}")
        chunks.append({
            "source": "教材对照", "sub": f"{cname} · 主题对照",
            "title": f"{cname} · 主题对照 · {u.get('no', '')} {u['title']}",
            "loc": f"{cname} · {main_short}" + (f" p.{u['page']} 起" if u.get("page") not in (None, "") else ""),
            "text": "\n".join(lines),
            "meta": {"kind": "textbook", "course": cid, "book": main_id, "tab": "units", "unit": u["id"]},
        })

    # 异同实录
    for d in tb.get("debates", []):
        lines = [f"课程：{cname}。专题：{d.get('topic', '')}｜{d.get('title', '')}", "综述：" + (d.get("summary") or "")]
        for it in d.get("items", []):
            seg = f"【{it.get('book', '')}】（{it.get('kind', '')}）{it.get('view', '')}"
            if it.get("quote"):
                seg += f"\n原文：{it['quote']}"
            if it.get("locator"):
                seg += f"\n位置：{it['locator']}"
            lines.append(seg)
        if d.get("proposal"):
            lines.append(f"{d.get('proposal_label', '方案')}：{d['proposal']}")
        if d.get("proposal_quote"):
            lines.append("方案引文：" + d["proposal_quote"])
        if d.get("commentary"):
            lines.append("评述：" + " ".join(d["commentary"]))
        if d.get("source"):
            lines.append("来源：" + d["source"].get("cite", ""))
        chunks.append({
            "source": "教材对照", "sub": f"{cname} · 异同实录",
            "title": f"{cname} · 异同实录 · {d.get('title', '')}",
            "loc": f"{cname} · {d.get('topic', '')} · 异同实录", "text": "\n".join(lines),
            "meta": {"kind": "textbook", "course": cid, "book": None, "tab": "debates", "unit": None},
        })

    # 教材谱系
    ed = tb.get("editions", {})
    lines = [f"课程：{cname}。教材谱系（综合类与专题类书单）："]
    for e in ed.get("comprehensive", []):
        line = f"· 《{e['name']}》{e.get('author', '')}，{e.get('year', '')}年，{e.get('tag', '')}"
        if e.get("in_site"):
            line += "（本站已录入完整目录）"
        lines.append(line)
    for g in ed.get("monograph", []):
        lines.append(f"专题·{g['field']}：" + "；".join(
            f"《{i['name']}》{i.get('author', '')}（{i.get('year', '')}）" for i in g.get("items", [])))
    if ed.get("source"):
        lines.append("说明：" + ed["source"])
    chunks.append({
        "source": "教材对照", "sub": f"{cname} · 教材谱系", "title": f"{cname} · 教材谱系",
        "loc": f"{cname} · 教材谱系", "text": "\n".join(lines),
        "meta": {"kind": "textbook", "course": cid, "book": None, "tab": "editions", "unit": None},
    })
    return chunks


def normalize_paper_text(text):
    """PDF 抽取文本的清洗：合并行内断行与汉字间空格，保留段落句读。"""
    t = re.sub(r"[ \t]+", " ", str(text or "").replace("\r", ""))
    for _ in range(2):
        t = re.sub(r"(?<=[\u4e00-\u9fff，。；：！？、）】》”])\s+(?=[\u4e00-\u9fff（《【“])", "", t)
    t = re.sub(r"\s+", " ", t)
    return t.strip()


def build_paper_chunks(papers):
    chunks = []
    for idx, p in enumerate(papers):
        txt = normalize_paper_text(p.get("text"))
        sents = [s.strip() for s in re.findall(r"[^。！？；]*[。！？；]|[^。！？；]+$", txt) if s.strip()]
        title = f"《{p['title']}》（{p['author']}）"
        buf, seg = "", 0
        for s in sents:
            # 超长单句先硬切，避免整段超限
            while len(s) > 720:
                if buf:
                    seg += 1
                    chunks.append(_paper_chunk(idx, p, title, seg, buf))
                    buf = ""
                seg += 1
                chunks.append(_paper_chunk(idx, p, title, seg, s[:720]))
                s = s[720:]
            if len(buf) + len(s) > 560 and buf:
                seg += 1
                chunks.append(_paper_chunk(idx, p, title, seg, buf))
                buf = ""
            buf += s
        if buf:
            seg += 1
            chunks.append(_paper_chunk(idx, p, title, seg, buf))
    return chunks


def _paper_chunk(idx, p, title, seg, text):
    return {
        "source": "研究论文", "sub": p["author"], "title": title,
        "loc": f"第 {seg} 节", "text": text.strip(),
        "meta": {"kind": "paper", "paper_id": idx, "paper_title": p["title"], "author": p["author"]},
    }


def build_leishu_chunks():
    chunks = []
    cx = load("chuxueji.json")
    for s in cx["sections"]:
        for part in s["parts"]:
            chunks.append({
                "source": "类书原典", "sub": "初学记",
                "title": f"{s['juan']} {s['dept']} · {s['cat']} · {part['type']}",
                "loc": s["cat"], "text": part["text"],
                "meta": {"kind": "leishu", "book": "chuxueji"},
            })
    tp = load("taiping.json")
    for v in tp["volumes"]:
        for e in v["entries"]:
            text = e[1][:900] + ("\n【白话】" + e[2][:700] if len(e) > 2 and e[2] else "")
            chunks.append({
                "source": "类书原典", "sub": "太平广记",
                "title": f"{v['id']} {v['name']} · {e[0]}",
                "loc": v["name"], "text": text,
                "meta": {"kind": "leishu", "book": "taiping"},
            })
    bs = load("baishi.json")
    for j in bs["juan"]:
        for c in j["cats"]:
            lines = []
            for t, note, typ in c["entries"][:60]:
                lines.append(f"{t}：{note}" + (f"（{typ}）" if typ else ""))
            chunks.append({
                "source": "类书原典", "sub": "白氏六帖",
                "title": f"卷{j['juan']} · {c['cat']}",
                "loc": c["cat"], "text": "\n".join(lines)[:1600],
                "meta": {"kind": "leishu", "book": "baishi"},
            })
    return chunks


def main():
    t0 = time.time()
    reg = load("courses.json")
    papers = load("papers.json")
    chunks = []
    for c in sorted(reg["courses"], key=lambda x: x.get("order", 99)):
        tb = load(c["file"])
        chunks.extend(build_textbook_chunks(tb, c, c["id"], c["name"]))
    n_tb = len(chunks)
    chunks.extend(build_paper_chunks(papers))
    n_paper = len(chunks) - n_tb
    chunks.extend(build_leishu_chunks())
    n_leishu = len(chunks) - n_tb - n_paper
    for i, ch in enumerate(chunks):
        ch["id"] = i
    out = {
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "counts": {
            "total": len(chunks), "textbook": n_tb, "paper": n_paper, "leishu": n_leishu,
            "papers": len(papers),
        },
        "chunks": chunks,
    }
    path = os.path.join(DATA, "qa_corpus.json")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)
    os.replace(tmp, path)
    print("语料构建完成：", out["counts"], f"耗时 {time.time() - t0:.1f}s，大小 {os.path.getsize(path) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
