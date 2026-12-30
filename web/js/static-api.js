/* static-api.js —— GitHub Pages 静态演示版：用静态 JSON + 浏览器内本地检索模拟后端接口。
   仅当页面先设置 window.__JIGU_STATIC__ = true 时由 core.js 调用；本地 python3 server.py 版不加载。 */
(function () {
  const J = window.JiguStatic = {};

  async function jget(name) {
    const resp = await fetch("./api/" + name, { cache: "force-cache" });
    if (!resp.ok) throw new Error("静态数据读取失败（HTTP " + resp.status + "）：" + name);
    return resp.json();
  }

  /* ---------------- 用户补录：存浏览器 localStorage ---------------- */
  function notesKey(cid) { return "jigu.notes." + (cid || "gudwen"); }
  function loadNotes(cid) {
    try {
      const v = JSON.parse(localStorage.getItem(notesKey(cid)) || "[]");
      return Array.isArray(v) ? v : [];
    } catch (e) { return []; }
  }
  function saveNotes(cid, arr) {
    try { localStorage.setItem(notesKey(cid), JSON.stringify(arr)); } catch (e) { /* ignore */ }
  }
  function nowStr() {
    const d = new Date();
    const p = n => String(n).padStart(2, "0");
    return d.getFullYear() + "-" + p(d.getMonth() + 1) + "-" + p(d.getDate()) + " " + p(d.getHours()) + ":" + p(d.getMinutes());
  }

  /* ---------------- 本地 RAG（与 server.py 的 RAG 同算法） ---------------- */
  const RAG = {
    chunks: null, inv: null, lens: null, N: 0, avg: 1, ready: null,
    tokenize(text) {
      text = (window.JiguVec ? JiguVec.cleanCJK(text || "") : String(text || "").replace(/([\u4e00-\u9fff])\s+([\u4e00-\u9fff])/g, "$1$2")).toLowerCase();
      const toks = [];
      const re = /[\u4e00-\u9fff]+|[a-z0-9]+/g;
      let m;
      while ((m = re.exec(text)) !== null) {
        const seq = m[0];
        if (/^[a-z0-9]/.test(seq)) toks.push(seq);
        else if (seq.length === 1) toks.push(seq);
        else for (let i = 0; i < seq.length - 1; i++) toks.push(seq.slice(i, i + 2));
      }
      return toks;
    },
    ensure() {
      if (this.ready) return this.ready;
      this.ready = (async () => {
        const corpus = await jget("qa_corpus.json");
        const chunks = corpus.chunks || [];
        const inv = new Map();
        const lens = new Array(chunks.length);
        for (let cid = 0; cid < chunks.length; cid++) {
          const ch = chunks[cid];
          const toks = this.tokenize(ch.title + "\n" + ch.text);
          lens[cid] = toks.length;
          const tf = new Map();
          for (const t of toks) tf.set(t, (tf.get(t) || 0) + 1);
          tf.forEach((n, tok) => {
            let arr = inv.get(tok);
            if (!arr) { arr = []; inv.set(tok, arr); }
            arr.push([cid, n]);
          });
        }
        this.chunks = chunks;
        this.inv = inv;
        this.lens = lens;
        this.N = chunks.length;
        this.avg = lens.reduce((a, b) => a + b, 0) / Math.max(1, this.N);
      })();
      return this.ready;
    },
    async bm25Map(query, subject = "", source = "") {
      await this.ensure();
      const toks = this.tokenize(query);
      const weights = new Map();
      for (const t of toks) weights.set(t, (weights.get(t) || 0) + 1);
      const scores = new Map();
      weights.forEach((w, tok) => {
        const postings = this.inv.get(tok);
        if (!postings) return;
        const idf = Math.log(1 + this.N / (1 + postings.length));
        for (const [cid, tf] of postings) {
          if (subject || source) {
            const ch = this.chunks[cid];
            if (source && ch.source !== source) continue;
            if (subject) {
              const m = ch.meta || {};
              if ((m.subject || "") !== subject && !(Array.isArray(m.subjects) && m.subjects.indexOf(subject) >= 0)) continue;
            }
          }
          const dl = this.lens[cid];
          const sc = w * idf * (tf * 2.2) / (tf * 1.2 + 0.25 + 0.75 * dl / this.avg);
          scores.set(cid, (scores.get(cid) || 0) + sc);
        }
      });
      return scores;
    },
    _row(cid, sc, vecSim, role) {
      const ch = this.chunks[cid];
      const r = {
        id: cid, source: ch.source, sub: ch.sub || "", title: ch.title,
        loc: ch.loc || "", text: ch.text, meta: ch.meta || {}, score: Math.round(sc * 10) / 10,
        role: role || (window.JiguVec ? JiguVec.contentRole(ch) : ""),
      };
      if (vecSim !== undefined && vecSim !== null && vecSim >= 0) r.vec_sim = Math.round(vecSim * 10000) / 10000;
      return r;
    },
    async search(query, topk = 6, subject = "", source = "", mode = "hybrid") {
      const scores = await this.bm25Map(query, subject, source);
      let sims = null;
      if (mode !== "keyword" && window.JiguVec && JiguVec.getState().state === "ready") {
        try { sims = await JiguVec.similarity(query, subject, source, this.chunks); } catch (e) { sims = null; }
      }
      const inScope = (ch) => (!source || ch.source === source) && (!subject || ((ch.meta || {}).subject || "") === subject || (Array.isArray((ch.meta || {}).subjects) && ch.meta.subjects.indexOf(subject) >= 0));
      let pool;
      if (sims) {
        pool = JiguVec.fuse(scores, sims, this.chunks, topk, inScope).rows;
        this.lastRetrieval = "hybrid";
      } else {
        this.lastRetrieval = "keyword";
        const bmArr = Array.from(scores.entries()).sort((a, b) => b[1] - a[1]);
        const topSc = bmArr.length && bmArr[0][1] > 0 ? bmArr[0][1] : 1.0;
        pool = bmArr.slice(0, 300).map(([cid, sc]) => ({ cid, kw: sc, sim: undefined, final: Math.min(1, sc / topSc) }));
      }
      const picked = window.JiguVec
        ? JiguVec.rerank(query, this.chunks, pool, topk, source)
        : pool.slice(0, topk);
      const out = [];
      let prevSc = null;
      for (const r of picked) {
        let scShow = Math.round(Math.min(1, Math.max(0, r.final)) * 1000) / 10;
        if (prevSc !== null && scShow >= prevSc) scShow = Math.round((prevSc - 0.5) * 10) / 10;
        prevSc = scShow;
        out.push(this._row(r.cid, scShow, r.sim, r.role));
      }
      return out;
    },
  };

  function snippet(text, query, width = 74) {
    const toks = Array.from(new Set(RAG.tokenize(query))).sort((a, b) => b.length - a.length);
    for (const tok of toks) {
      if (tok.length < 2) continue;
      const i = text.indexOf(tok);
      if (i >= 0) {
        const a = Math.max(0, i - width);
        const b = Math.min(text.length, i + tok.length + width);
        return (a > 0 ? "…" : "") + text.slice(a, b).replace(/\n/g, " ") + (b < text.length ? "…" : "");
      }
    }
    return text.slice(0, width * 2).replace(/\n/g, " ") + (text.length > width * 2 ? "…" : "");
  }

  function sentences(text) {
    let t = String(text || "");
    t = t.replace(/\n+/g, "\n");
    t = t.replace(/(?<=[\u4e00-\u9fff，。；：！？、）】》”])\n(?=[\u4e00-\u9fff（《【“])/g, "");
    t = t.replace(/\s+/g, " ");
    t = t.replace(/(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])/g, "");
    const parts = t.split(/(?<=[。！？；!?;])/);
    const bad = /^(关键词|摘要|中图分类号|文献标识码|文章编号|基金项目|作者简介|收稿日期|参考文献|\[?\d+\]|\d{1,3}\s)/;
    const out = [];
    for (let p of parts) {
      p = p.trim();
      if (p.length < 12 || p.length > 220 || bad.test(p)) continue;
      const cjk = (p.match(/[\u4e00-\u9fff]/g) || []).length;
      if (cjk >= 8 && cjk / p.length >= 0.55) out.push(p);
    }
    return out;
  }

  function localAnswer(question, hits) {
    if (!hits.length) {
      return "在知识库中未检索到与问题直接相关的段落。可以换用更具体的关键词，例如“校勘四法”“辑佚的方法”“《七略》六分法”“数字文献学的研究对象”，或检查教材对照中的相关主题单元。";
    }
    const conceptQ = window.JiguVec && JiguVec.isConceptQuery(question);
    const core = window.JiguVec ? JiguVec.queryCore(question) : question;
    const toks = new Set(RAG.tokenize(question));
    const cand = [];
    const mainHits = hits.filter(h => h.role !== "theme_map" && h.source !== "教材对照")
      .sort((a, b) => (a.role === "concept_entry" ? 0 : 1) - (b.role === "concept_entry" ? 0 : 1));
    (mainHits.length ? mainHits : hits).slice(0, 5).forEach((h, rank) => {
      for (const s of sentences(h.text)) {
        const st = new Set(RAG.tokenize(s));
        let ov = 0;
        toks.forEach(t => { if (st.has(t)) ov++; });
        if (!ov) continue;
        let score = ov * 1.2 + Math.min(s.length, 90) / 90 * 0.6 + (rank === 0 ? 0.35 : rank === 1 ? 0.15 : 0);
        if (conceptQ && /是指|指的是|定义为|所谓.{1,30}[，,]?[是指]|是一种|的一种基本|具体说|^.{1,26}是/.test(s) && s.length <= 230) {
          score += 3.5 + (core && s.indexOf(core) >= 0 ? 1.2 : 0);
        }
        cand.push({ score, rank, s, h });
      }
    });
    cand.sort((a, b) => b.score - a.score);
    const picked = [], seen = new Set();
    for (const c of cand) {
      const key = c.s.slice(0, 18);
      if (seen.has(key)) continue;
      seen.add(key);
      picked.push(c);
      if (picked.length >= 4) break;
    }
    if (conceptQ) {
      const lines = [];
      if (picked.length) {
        lines.push(picked[0].s.slice(0, 260) + "\n　　—— " + picked[0].h.title);
        picked.slice(1).forEach(c => {
          lines.push("· " + c.s.replace(/\n/g, " ").slice(0, 220) + "\n　　—— " + c.h.title);
        });
      } else {
        (mainHits.length ? mainHits : hits).slice(0, 2).forEach(h => {
          lines.push(h.text.replace(/\n/g, " ").slice(0, 240) + "…\n　　—— " + h.title);
        });
      }
      const cmp = hits.find(h => h.role === "theme_map");
      if (cmp) lines.push("教材对照（补充）：" + String(cmp.text).replace(/\s+/g, "").slice(0, 200) + "…\n　　—— " + cmp.title);
      lines.push("提示：当前为本地检索摘要模式（星火未就绪时的兜底摘录）。");
      return lines.join("\n");
    }
    const lines = ["在知识库中检索到 " + hits.length + " 条相关材料，摘录要点如下："];
    if (picked.length) {
      picked.forEach((c, i) => {
        const h = hits[Math.min(c.rank, hits.length - 1)];
        let s = c.s.replace(/\n/g, " ").trim();
        if (s.length > 240) s = s.slice(0, 240) + "…";
        const src = h.title + (h.loc ? "（" + h.loc + "）" : "");
        lines.push((i + 1) + ". " + s + "\n　　—— " + src);
      });
    } else {
      hits.slice(0, 3).forEach((h, i) => {
        lines.push((i + 1) + ". " + h.text.replace(/\n/g, " ").slice(0, 220) + "…\n　　—— " + h.title + "（" + (h.loc || "") + "）");
      });
    }
    lines.push("提示：本页为 GitHub Pages 静态演示版，回答由浏览器内本地检索整理；星火生成式问答仅本地运行版提供。");
    return lines.join("\n");
  }

  function workerUrl() {
    return String(window.__JIGU_WORKER_URL__ || "").replace(/\/+$/, "");
  }

  const CONCEPT_SYS_PROMPT =
    "你是「文衡·问学」的汉语言文学概念释义助手，熟悉汉语言文学专业各门课程，写作风格参考维基百科百科词条的准确、直白与条理。" +
    "用户正在检索一个专业概念或文学主题，请严格按以下结构与分寸回答：" +
    "1. 开篇第一段（不要加“综合回答”“概念释义”或任何标题，也不要编号）：用一段连贯的话（约110–180字）直接给出该概念、思潮流派、人物或著作是什么，下定义并点明其核心属性或学科/历史定位（例如“**审美意识形态**，是指……”“**浪漫主义**是18世纪末至19世纪初……文学思潮”“**文心雕龙**，是南朝刘勰撰著的……”）。第一句就直接陈述条目本身是什么，严禁以“某教材在第几章论述它”“该概念下设几节”这类目录或位置信息开头。" +
    "2. 主体部分（用 2–4 个简短小标题或分点，标题概括具体内涵要点）：依据参考资料把概念本身讲透——核心内涵的几个规定层面、基本特征、理论渊源或典型例证/代表观点。必须写出实质性的学术内容与界定原句，不要空泛复述“第几章第几节讲什么”；课堂讲义与任课教师口径与教材正文并重参考。" +
    "3. 末尾补充小节（仅当参考资料里含有标为【教材对照参考】的材料时才写，标题固定用“教材对照与位置”）：用 2–4 句话简要说明该概念在不同教材中的位置安排或界定侧重有何异同（引用对应 [资料n]）。如果资料里没有这类对照材料则直接省略本节。本节篇幅不超过全文的五分之一。" +
    "通用要求：引用处在句末标注 [资料n]；OCR 与转写偶有同音错字（如“凤间”即“民间”、“意志文明”即“异质文明”），请按语境理解勿照抄错字；参考资料不足以支撑的部分明确说明，不要编造。";
  const ROLE_LABEL = {
    concept_entry: "概念词条标准释义", term_qa: "名词解释标准释义", book_body: "教材正文原文", lecture: "讲义/笔记/课件阐述",
    quiz: "复习问答要点", paper: "学术论述", rec: "课堂讲授", theme_map: "教材对照参考（只供最后对照小节用）",
    toc: "目录位置参考", other: "参考资料",
  };

  async function answer(question, history, subject, source, retrievalMode) {
    const t0 = performance.now();
    RAG.lastRetrieval = "keyword";
    const conceptQ = (window.JiguVec ? JiguVec.isConceptQuery(question) : false) && source !== "教材对照";
    const hits = await RAG.search(question, conceptQ ? 6 : 8, subject || "", source || "", retrievalMode || "hybrid");
    const retrieval = RAG.lastRetrieval || "keyword";
    const sources = hits.map(h => {
      const meta = Object.assign({}, h.meta || {});
      delete meta.paper_id; // 静态版不含论文 PDF
      const s = {
        id: h.id, source: h.source, sub: h.sub || "", title: h.title, loc: h.loc || "",
        snippet: snippet(h.text, question), text: String(h.text).slice(0, 1800), meta, score: h.score, role: h.role,
      };
      if (h.vec_sim !== undefined) s.vec_sim = h.vec_sim;
      return s;
    });
    let text = localAnswer(question, hits);
    let mode = "local";
    const wu = workerUrl();
    const sendHits = (conceptQ ? hits.slice(0, 6) : (hits.filter(h => h.role !== "toc").slice(0, 6).length ? hits.filter(h => h.role !== "toc").slice(0, 6) : hits.slice(0, 6)));
    if (wu && sendHits.length) {
      try {
        const resp = await fetch(wu + "/qa", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            question,
            concept: conceptQ,
            history: (history || []).slice(-6),
            hits: sendHits.map(h => ({
              source: h.source, sub: h.sub || "", title: h.title, loc: h.loc,
              role_label: ROLE_LABEL[h.role] || "参考资料",
              text: String(h.text).slice(0, 1100),
            })),
          }),
        });
        const d = await resp.json().catch(() => null);
        if (resp.ok && d && d.answer) { text = d.answer; mode = "spark"; }
        else throw new Error((d && d.error) || ("HTTP " + resp.status));
      } catch (e) {
        text = text + "\n\n（星火大模型调用失败：" + e.message + "；已回退为本地检索摘要。）";
        mode = "local-fallback";
      }
    }
    return { answer: text, sources, mode, retrieval, concept: conceptQ, ms: Math.round(performance.now() - t0) };
  }

  /* ---------------- 路由 ---------------- */
  J.api = async function (path, opts) {
    const o = opts || {};
    const method = (o.method || "GET").toUpperCase();
    const [p, qs] = String(path).split("?");
    if (p === "/api/meta") {
      const m = await jget("meta.json");
      return m;
    }
    if (p === "/api/settings") {
      return workerUrl()
        ? { has_spark: true, spark_model: "spark-x2.6", models: ["spark-x2.6"] }
        : { has_spark: false, spark_model: "", models: [] };
    }
    if (p === "/api/courses") return jget("courses.json");
    if (p === "/api/textbook") {
      const params = new URLSearchParams(qs || "");
      const cid = params.get("course") || "gudwen";
      const payload = await jget("textbook_" + encodeURIComponent(cid) + ".json");
      payload.notes = loadNotes(cid);
      return payload;
    }
    if (p === "/api/textbook/note") {
      const b = o.body || {};
      const cid = b.course || "gudwen";
      const arr = loadNotes(cid);
      const book = String(b.book || "").trim();
      const locator = String(b.locator || "").trim().slice(0, 120);
      const quote = String(b.quote || "").trim().slice(0, 1200);
      const memo = String(b.note || "").trim().slice(0, 400);
      if (!book) throw new Error("请填写对照教材");
      if (!locator && !quote) throw new Error("请至少填写章节位置或摘录原文之一");
      arr.push({ id: String(Date.now()), course: cid, unit: String(b.unit || ""), book: book.slice(0, 60), locator, quote, note: memo, ts: nowStr() });
      saveNotes(cid, arr);
      return { notes: arr, note: arr[arr.length - 1] };
    }
    if (p === "/api/textbook/note/del") {
      const b = o.body || {};
      const cid = b.course || "gudwen";
      const left = loadNotes(cid).filter(n => n.id !== String(b.id || ""));
      saveNotes(cid, left);
      return { ok: true, notes: left, removed: String(b.id || "") };
    }
    if (p === "/api/qa") {
      const q = String((o.body && o.body.question) || "").trim();
      return answer(q, (o.body && o.body.history) || [], String((o.body && o.body.subject) || ""), String((o.body && o.body.source) || ""), String((o.body && o.body.mode) || "hybrid"));
    }
    throw new Error("静态演示版不支持该操作：" + path);
  };
})();