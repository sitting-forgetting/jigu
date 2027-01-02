#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 GitHub Pages 静态演示版到 docs/：
  · 复制 web/ 前端（CSS/JS/书影），把 /static/ 改成相对路径并启用静态模式
  · 预生成 api/meta.json、courses.json、textbook_<course>.json（剥离 PDF 与论文 PDF 入口）
  · 复制 data/qa_corpus.json 供浏览器内本地检索
运行：python3 scripts/build_pages.py
"""
import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, "web")
DATA = os.path.join(ROOT, "data")
OUT = os.path.join(ROOT, "docs")
sys.path.insert(0, ROOT)
import server  # noqa: E402  复用后端的数据拼装函数


def dump(path, obj, compact=True):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        if compact:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
        else:
            json.dump(obj, f, ensure_ascii=False, indent=2)


def clean_course(tb):
    d = json.loads(json.dumps(tb, ensure_ascii=False))  # 深拷贝
    d.pop("resources", None)  # 里面的 href 指向 /files/... PDF 或 paper:
    main = d.get("main") or {}
    main.pop("pdf", None)
    for c in d.get("companions") or []:
        c.pop("pdf", None)
    for u in d.get("units") or []:
        u.pop("papers", None)  # 延伸论文入口（静态版不带论文 PDF）
    return d


def main():
    if os.path.isdir(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT)

    # 1. 前端静态文件
    for sub in ("css", "js", "covers", "vendor"):
        src = os.path.join(WEB, sub)
        dst = os.path.join(OUT, sub)
        if os.path.isdir(src):
            shutil.copytree(src, dst)
    for dirpath, _, files in os.walk(os.path.join(OUT, "js")):
        for name in files:
            if not name.endswith(".js"):
                continue
            p = os.path.join(dirpath, name)
            s = open(p, encoding="utf-8").read()
            s = s.replace('"/static/covers/', '"./covers/')
            open(p, "w", encoding="utf-8").write(s)

    cfg_path = os.path.join(ROOT, "static-config.json")
    cfg = {}
    if os.path.isfile(cfg_path):
        cfg = json.load(open(cfg_path, encoding="utf-8"))
    worker_url = str(cfg.get("worker_url") or "").rstrip("/")
    spark_model = str(cfg.get("spark_model") or "spark-x2.6")

    html = open(os.path.join(WEB, "index.html"), encoding="utf-8").read()
    html = html.replace("/static/css/app.css", "./css/app.css")
    html = html.replace("/static/js/", "./js/")
    boot = "<script>window.__JIGU_STATIC__ = true;" + (
        " window.__JIGU_WORKER_URL__ = " + json.dumps(worker_url) + ";" if worker_url else "") + "</script>"
    import re as _reboot
    html = _reboot.sub(
        r'<script src="(\./js/core\.js)(\?v=[^"]*)?"></script>',
        lambda m: boot + '\n  <script src="./js/static-api.js"></script>\n  <script src="' + m.group(1) + (m.group(2) or "") + '"></script>',
        html, count=1,
    )
    old_copy = "本机研习版含课程讲义、教材正文与课堂录音纪要，仅供本人复习使用。"
    new_copy = "文衡 · 多课程教材对照与问学（GitHub Pages 静态版）。教材对照、选书排行、「刷题」多科题库（七科期末题库＋新增六科历年真题）、专业课复习问答与《文选》精读笔记完整可用；课程讲义原文、教材全文与课堂录音纪要仅本机研习版收录。"
    html = html.replace(old_copy, new_copy)
    # 资源加内容哈希查询串，避免浏览器/Pages 缓存旧 JS、旧 CSS
    import hashlib

    import re as _re

    def _h(path):
        return hashlib.md5(open(path, "rb").read()).hexdigest()[:8]

    html = _re.sub(r'(\./css/app\.css)(\?v=[^"]*)?', lambda m: m.group(1) + "?v=" + _h(os.path.join(OUT, "css", "app.css")), html)
    for js_name in ("static-api.js", "vec-browser.js", "core.js", "qa.js", "textbook.js"):
        html = _re.sub(r'(\./js/' + _re.escape(js_name) + r')(\?v=[^"]*)?',
                       lambda m, j=js_name: m.group(1) + "?v=" + _h(os.path.join(OUT, "js", j)), html)
    open(os.path.join(OUT, "index.html"), "w", encoding="utf-8").write(html)
    shutil.copyfile(os.path.join(WEB, "quiz.html"), os.path.join(OUT, "quiz.html"))

    # 2. API 静态数据
    static_settings = ({"has_spark": True, "spark_model": spark_model, "models": [spark_model]}
                       if worker_url else {"has_spark": False, "spark_model": "", "models": []})
    meta = server.meta_payload()
    meta["settings"] = static_settings
    # 公网 meta 统计必须按公开的 qa_corpus.json 计算（不能把本机 local_corpus.json 的私有切片算进去）
    with open(os.path.join(DATA, "qa_corpus.json"), encoding="utf-8") as _f:
        pub_counts = (json.load(_f).get("counts") or {})
    by_src = pub_counts.get("by_source") or {}
    meta["stats"]["chunks"] = pub_counts.get("total", 0)
    meta["stats"]["textbook_chunks"] = by_src.get("教材对照", pub_counts.get("textbook", 0))
    meta["stats"]["paper_chunks"] = by_src.get("研究论文", pub_counts.get("paper", 0))
    meta["stats"]["by_source"] = by_src
    meta["stats"]["subjects"] = pub_counts.get("subjects") or []
    meta["stats"]["has_local_corpus"] = False
    meta.setdefault("stats", {})["vector"] = {"model": "bge-small-zh-v1.5", "dim": 512, "available": True}
    dump(os.path.join(OUT, "api", "meta.json"), meta)

    courses = server.courses_public()
    dump(os.path.join(OUT, "api", "courses.json"), courses)

    for c in courses["courses"]:
        cid = c["id"]
        m = server.course_meta(cid)
        tb, _ = server.get_course(cid)
        payload = {
            "course": cid,
            "meta": {k: m.get(k) for k in ("id", "name", "short", "desc", "ui", "stats")},
            "data": clean_course(tb),
            "notes": [],
            "courses": courses["courses"],
        }
        dump(os.path.join(OUT, "api", "textbook_%s.json" % cid), payload)

    shutil.copyfile(os.path.join(DATA, "qa_corpus.json"), os.path.join(OUT, "api", "qa_corpus.json"))
    vec_f32 = os.path.join(DATA, "qa_vec.f32")
    if os.path.isfile(vec_f32):
        shutil.copyfile(vec_f32, os.path.join(OUT, "api", "qa_vec.f32"))

    # 3. GitHub Pages 标记（关闭 Jekyll，避免下划线/大文件处理）
    open(os.path.join(OUT, ".nojekyll"), "w").close()

    total = 0
    for dirpath, _, files in os.walk(OUT):
        for n in files:
            total += os.path.getsize(os.path.join(dirpath, n))
    print("docs/ built: %.1f MB" % (total / 1024 / 1024))


if __name__ == "__main__":
    main()