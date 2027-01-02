/* qa.js —— 问学：本地知识库检索增强问答（可选星火生成） */
(function () {
  const App = window.App;
  const SUGGESTS = [
    { tag: "比较文学", subject: "比较文学概论", q: "什么是文学变异学？它和影响研究有什么区别？" },
    { tag: "文选真题", subject: "文选精读", q: "结合鲍照《芜城赋》谈谈它的思想情感与艺术特点。" },
    { tag: "语言学", subject: "语言学", q: "语言与言语为什么要区分开？这一划分对语言学研究有什么意义？" },
    { tag: "外国文学史", subject: "外国文学史（二）", q: "惠特曼《草叶集》的思想内涵与自由体诗风有哪些特点？" },
    { tag: "民间文学", subject: "民间文学概论", q: "民间文学是不是只有现实性和战斗性？它的审美与生活属性怎么理解？" },
    { tag: "儿童文学", subject: "儿童文学导论", q: "儿童文学有哪些基本的儿童观？各自的代表作家作品是什么？" },
    { tag: "教材对照", subject: "语言学", q: "叶蜚声《语言学纲要》与董秀芳《语言学引论》都把“语言是符号系统”放在哪一章？讲法有何不同？" },
    { tag: "古典文献", subject: "古典文献学", q: "六种古典文献学教材分别怎么讲“校勘四法”？" },
  ];

  const SOURCE_ORDER = ["复习问答", "课程讲义", "课堂录音", "教材正文", "课件要点", "课堂笔记", "教材对照", "研究论文"];
  const SUBJECT_ORDER = [
    "比较文学概论", "语言学", "文选精读", "外国文学史（一）", "外国文学史（二）", "民间文学概论", "儿童文学导论",
    "古典文献学", "文学理论", "古代文学", "现当代文学", "古代汉语", "文学批评史", "文献学与数字人文",
  ];

  function metaStats() {
    const m = (App.state.meta && App.state.meta.stats) || {};
    const bySource = m.by_source && Object.keys(m.by_source).length ? m.by_source : { "教材对照": m.textbook_chunks || 0, "研究论文": m.paper_chunks || 0 };
    let subjects = Array.isArray(m.subjects) ? m.subjects.slice() : [];
    subjects.sort((a, b) => {
      const ia = SUBJECT_ORDER.indexOf(a), ib = SUBJECT_ORDER.indexOf(b);
      return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
    });
    return {
      courses: m.courses || 7, books: m.full_toc_books || m.textbooks || 31, papers: m.papers || 24,
      chunks: m.chunks || 0, tbChunks: m.textbook_chunks || 0, pChunks: m.paper_chunks || 0,
      bySource, subjects, hasLocal: !!m.has_local_corpus,
    };
  }

  function modeHint() {
    if (window.__JIGU_STATIC__) {
      return window.__JIGU_WORKER_URL__
        ? "星火大模型（Cloudflare Worker 代理）已启用：先检索本地知识库，再由星火依据命中材料生成回答。"
        : "静态演示版：回答由浏览器内本地检索整理并附出处；星火生成式问答仅本地运行版提供。";
    }
    const s = App.state.settings || {};
    return s.has_spark
      ? `星火大模型（${s.spark_model || "已连接"}）已启用：先检索本地知识库，再由星火依据命中材料生成回答。`
      : "当前为本地检索摘要模式：回答由检索命中的原文片段整理并附出处；可在「接口设置」中配置星火 API Password 启用生成式问答。";
  }

  function kindClass(source) {
    const map = {
      "教材对照": "k-textbook", "研究论文": "k-paper", "复习问答": "k-quiz",
      "课程讲义": "k-lecture", "课堂录音": "k-recording", "教材正文": "k-book",
      "课件要点": "k-slides", "课堂笔记": "k-note", "概念词条": "k-concept",
    };
    return map[source] || "";
  }

  function kindLabel(s) {
    const sub = s.sub ? " · " + s.sub : "";
    return (s.source || "知识") + sub;
  }

  function inlineFmt(t) {
    const esc = App.esc;
    return esc(t)
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/\[资料(\d+)\]/g, '<span class="cite-inline">[资料$1]</span>');
  }

  function formatAnswer(text) {
    return String(text || "").split("\n").map(line => {
      const t = line.trim();
      if (!t || /^-{3,}$/.test(t)) return "";
      if (/^#{1,4}\s+/.test(t)) {
        const h = t.replace(/^#{1,4}\s+/, "");
        return `<p class="ans-h">${inlineFmt(h)}</p>`;
      }
      if (/^——/.test(t) || /^——/.test(t.replace(/^　+/, ""))) return `<p class="ans-cite">${inlineFmt(t)}</p>`;
      if (/^[-*•]\s+/.test(t)) return `<p class="ans-li">${inlineFmt(t.replace(/^[-*•]\s+/, ""))}</p>`;
      if (/^\d+[.、]\s?/.test(t)) return `<p class="ans-num">${inlineFmt(t)}</p>`;
      return `<p class="ans-p">${inlineFmt(t)}</p>`;
    }).join("");
  }

  function sourceModal(s, closeCurrent) {
    const meta = s.meta || {};
    const actions = [];
    if (meta.kind === "textbook") {
      actions.push(`<button class="btn primary" data-act="goto">前往教材对照 →</button>`);
    }
    if (!window.__JIGU_STATIC__ && meta.tqb_added) {
      actions.push(`<a class="btn primary" href="/files/textbook/tqb#page=${meta.pdf_page || 1}" target="_blank" rel="noopener">打开童庆炳教材原页 PDF ↗</a>`);
    }
    if (meta.kind === "paper" && meta.paper_id !== undefined && !window.__JIGU_STATIC__) {
      actions.push(`<a class="btn" href="/files/paper/${meta.paper_id}" target="_blank" rel="noopener">查看论文原文 PDF ↗</a>`);
    }
    if (meta.kind !== "textbook" && meta.tb_course) {
      actions.push(`<button class="btn" data-act="goto-tb" type="button">查看本课教材对照 →</button>`);
    }
    const m = App.modal({
      title: s.title || "来源摘录",
      wide: true,
      html: `
        <div class="src-modal-meta">
          <span class="sc-kind ${kindClass(s.source)}">${App.esc(s.source || "")}</span>
          ${s.sub ? `<span class="meta-chip">${App.esc(s.sub)}</span>` : ""}
          ${s.loc ? `<span class="meta-chip">${App.esc(s.loc)}</span>` : ""}
          <span class="meta-chip">综合相关度 ${Number(s.score || 0).toFixed(1)}</span>
          ${s.vec_sim !== undefined ? `<span class="meta-chip" title="bge 语义嵌入向量的余弦相似度，越接近 1 语义越相近">向量余弦 ${Number(s.vec_sim).toFixed(3)}</span>` : ""}
        </div>
        <div class="src-excerpt">${App.esc(s.text || s.snippet || "")}</div>`,
      footer: `${actions.join("")}<button class="btn ghost" data-act="close">关闭</button>`,
    });
    m.foot.querySelector('[data-act="close"]').onclick = m.close;
    const goto = m.foot.querySelector('[data-act="goto"]');
    if (goto) goto.onclick = () => {
      m.close();
      App.openTextbook({ course: meta.course || "gudwen", tab: meta.tab || "units", unit: meta.unit || undefined, book: meta.book || undefined });
    };
    const gotoTb = m.foot.querySelector('[data-act="goto-tb"]');
    if (gotoTb) gotoTb.onclick = () => {
      m.close();
      App.openTextbook({ course: meta.tb_course, tab: "units" });
    };
  }

  App.views.ask = {
    title: "问学",
    async render(root) {
      if (!App.state.meta) {
        try { App.state.meta = await App.api("/api/meta"); App.state.settings = App.state.meta.settings || App.state.settings; } catch (e) { /* ignore */ }
      }
      const st = metaStats();
      const history = [];
      let busy = false;
      const narrow = (window.innerWidth || 1024) < 640;
      const ph = narrow ? "键入问题或考点…" : "键入问题或考点，例如：《芜城赋》的思想情感与艺术特点";

      const srcEntries = SOURCE_ORDER.filter(k => st.bySource[k] > 0);
      Object.keys(st.bySource).forEach(k => { if (srcEntries.indexOf(k) < 0 && st.bySource[k] > 0) srcEntries.push(k); });
      const tooltip = srcEntries.map(k => k + " " + st.bySource[k]).join(" · ");
      const ledeScope = st.hasLocal
        ? `当前为本机研习版：除教材目录对照、研究论文与复习问答外，已并入本机课程讲义、课件要点、教材正文、课堂笔记与课堂录音纪要，共 ${App.fmt(st.chunks)} 条知识切片。`
        : `当前收录七门课程 ${st.books} 种教材的完整目录与主题对照、${st.papers} 篇研究论文，以及专业课复习问答和《文选》精读笔记整理，共 ${App.fmt(st.chunks)} 条知识切片。`;
      const ledeNote = st.hasLocal
        ? "本机另存的讲义原文、教材 OCR 与课堂录音纪要只在本机研习版检索，不会上传公网。OCR 与录音转写偶有同音错字，引用与答题前请按出处页码核对原书；文选篇目说明另附校勘提示。"
        : "课堂讲义原文、教材全文与课堂录音纪要仅收在本人本机研习版，不在公网发布。回答仅供期末复习与研读参考，文选古诗文引用请以纸本《文选》（中华书局）核对。";

      const wrap = document.createElement("div");
      wrap.className = "view ask-view";
      wrap.innerHTML = `
        <header class="view-head">
          <div class="kicker"><span>问 学</span><i></i>检索增强问答</div>
          <h1>问教材、问讲义，也问课堂与考点</h1>
          <p class="lede"><b>文衡</b>把多门汉语言文学课程的教材目录对照、研究论文与复习资料汇到一处，先检索、后作答，每条结论都附可核查的出处与页码。${ledeScope}</p>
          <p class="lede lede-note">${ledeNote}</p>
          <div class="stat-strip">
            <div class="stat"><b>${st.courses}</b><span>门教材对照课</span></div>
            <div class="stat"><b>${st.books}</b><span>教材全目录</span></div>
            <div class="stat"><b>${st.papers}</b><span>研究论文</span></div>
            <div class="stat" title="${App.esc(tooltip)}"><b>${App.fmt(st.chunks)}</b><span>知识切片</span></div>
          </div>
        </header>

        <section class="chat-shell">
          <div class="qa-filters">
            <div class="qf-item">
              <label for="qa-subject">课程范围</label>
              <select id="qa-subject">
                <option value="">全部课程</option>
                ${st.subjects.map(s => `<option value="${App.esc(s)}">${App.esc(s)}</option>`).join("")}
              </select>
            </div>
            <div class="qf-item">
              <label for="qa-source">资料类型</label>
              <select id="qa-source">
                <option value="">全部类型</option>
                ${srcEntries.map(k => `<option value="${App.esc(k)}">${App.esc(k)}（${st.bySource[k]}）</option>`).join("")}
              </select>
            </div>
            <div class="qf-item">
              <label for="qa-mode">检索方式</label>
              <select id="qa-mode">
                <option value="hybrid">混合检索（全文 + 向量）</option>
                <option value="keyword">仅关键词全文检索</option>
              </select>
            </div>
            <span class="vec-pill" id="qa-vec-pill" title="基于 bge-small-zh 嵌入模型（512 维）与余弦相似度的语义检索">语义向量检测中…</span>
          </div>
          <div class="chat-stream" id="qa-stream"></div>
          <div class="composer">
            <div class="composer-box">
              <textarea id="qa-input" rows="1" placeholder="${ph}" aria-label="输入问题"></textarea>
              <button class="send-btn" id="qa-send" type="button">发送 <span>↗</span></button>
            </div>
            <div class="composer-meta">
              <span class="mode-hint" id="qa-mode-hint"></span>
              <span class="cm-right">
                <span class="key-hint">Enter 发送 · Shift + Enter 换行</span>
                <button class="link-btn" id="qa-clear" type="button">清空对话</button>
              </span>
            </div>
          </div>
        </section>`;
      root.appendChild(wrap);

      const stream = wrap.querySelector("#qa-stream");
      const input = wrap.querySelector("#qa-input");
      const sendBtn = wrap.querySelector("#qa-send");
      const hintEl = wrap.querySelector("#qa-mode-hint");
      const subjectSel = wrap.querySelector("#qa-subject");
      const sourceSel = wrap.querySelector("#qa-source");
      const modeSel = wrap.querySelector("#qa-mode");
      const vecPill = wrap.querySelector("#qa-vec-pill");

      function updateVecPill() {
        if (!vecPill.isConnected) return;
        const st = window.JiguVec ? JiguVec.getState() : { state: "idle" };
        const mInfo = ((App.state.meta || {}).stats || {}).vector || {};
        vecPill.classList.remove("is-ready", "is-loading", "is-err");
        if (!window.__JIGU_STATIC__) {
          if (mInfo.available) {
            vecPill.classList.add("is-ready");
            vecPill.textContent = "● 语义向量已就绪 · 512 维";
            vecPill.title = "本机版由 Python 后端实时计算 bge 嵌入向量（bge-small-zh-v1.5，512 维，余弦相似度）与 BM25 关键词混合检索";
          } else {
            vecPill.textContent = "关键词检索";
          }
          return;
        }
        if (st.state === "ready") {
          vecPill.classList.add("is-ready");
          vecPill.textContent = "● " + (st.message || "语义向量就绪 · 512 维");
        } else if (st.state === "loading") {
          vecPill.classList.add("is-loading");
          vecPill.textContent = st.message || "语义模型加载中…";
        } else if (st.state === "error") {
          vecPill.classList.add("is-err");
          vecPill.textContent = "向量模型加载失败 · 点击重试";
          vecPill.title = (st.message || "") + "（当前仍可正常用关键词检索，点击此处重新加载语义模型）";
        } else {
          vecPill.textContent = "语义向量加载中…";
          vecPill.classList.add("is-loading");
        }
      }
      if (window.__JIGU_STATIC__ && window.JiguVec) {
        JiguVec.onState(updateVecPill);
        vecPill.onclick = () => { if (JiguVec.getState().state === "error") JiguVec.ensure().then(updateVecPill); };
        // 仅公网静态版在浏览器内加载向量模型（本机版由 Python 后端算向量，浏览器无需下载）
        setTimeout(() => { JiguVec.ensure(); }, 400);
      }
      updateVecPill();

      App.onSettingsChanged = () => { hintEl.textContent = modeHint(); };
      hintEl.textContent = modeHint();

      const shell = wrap.querySelector(".chat-shell");

      function scrollToBottom() {
        requestAnimationFrame(() => {
          window.scrollTo(0, document.documentElement.scrollHeight);
        });
      }

      function renderEmpty() {
        stream.innerHTML = `
          <div class="chat-empty" id="qa-empty">
            <div class="empty-mark">问</div>
            <h2>从哪里问起？</h2>
            <p>可以直接点下面的期末考点发问（会自动帮你圈定课程范围），也可以在上方下拉框里自选课程与资料类型。</p>
            <div class="suggest-grid">
              ${SUGGESTS.map(s => `<button class="suggest-card" type="button" data-q="${App.esc(s.q)}" data-subject="${App.esc(s.subject || "")}">
                <span class="sg-tag">${App.esc(s.tag)}</span>
                <span class="sg-q">${App.esc(s.q)}</span>
                <span class="sg-arrow">↗</span>
              </button>`).join("")}
            </div>
          </div>`;
        stream.querySelectorAll(".suggest-card").forEach(b => b.onclick = () => {
          const subj = b.dataset.subject || "";
          const hasOpt = Array.from(subjectSel.options).some(o => o.value === subj);
          subjectSel.value = hasOpt ? subj : "";
          sourceSel.value = "";
          send(b.dataset.q);
        });
      }

      function hideEmpty() {
        const e = stream.querySelector("#qa-empty");
        if (e) e.remove();
      }

      function appendUser(text) {
        hideEmpty();
        shell.classList.add("has-chat");
        const el = document.createElement("div");
        el.className = "msg msg-user";
        el.innerHTML = `
          <div class="msg-avatar user">问</div>
          <div class="msg-body"><div class="bubble-user">${App.esc(text)}</div></div>`;
        stream.appendChild(el);
      }

      function appendPending() {
        const el = document.createElement("div");
        el.className = "msg msg-bot";
        el.innerHTML = `
          <div class="msg-avatar bot">答</div>
          <div class="msg-body">
            <div class="answer-card pending">
              <span class="dots"><i></i><i></i><i></i></span>
              <span class="pending-text">正在检索知识库，整理相关材料…</span>
            </div>
          </div>`;
        stream.appendChild(el);
        scrollToBottom();
        return el;
      }

      function fillAnswer(el, data, scopeLabel) {
        const sources = data.sources || [];
        const mode = data.mode || "local";
        const modeCls = mode === "spark" ? "m-spark" : mode === "local-fallback" ? "m-fallback" : "m-local";
        const modeLabel = mode === "spark" ? "星火生成" : mode === "local-fallback" ? "星火失败 · 本地回退" : "本地检索摘要";
        el.innerHTML = `
          <div class="msg-avatar bot">答</div>
          <div class="msg-body">
            <div class="answer-card${data.concept ? " is-concept" : ""}">
              <div class="answer-text">${formatAnswer(data.answer)}</div>
              <div class="answer-meta">
                <span class="mode-tag ${modeCls}"><i></i>${modeLabel}</span>
                ${data.retrieval === "hybrid" ? `<span class="ret-tag" title="BM25 全文检索与 bge 向量余弦相似度按 0.6 : 0.4 校准加权融合">全文 + 向量混合</span>` : `<span class="ret-tag is-kw">关键词全文检索</span>`}
                <span>命中 ${sources.length} 条依据</span>
                <span>${App.fmt(data.ms || 0)} ms</span>
                ${scopeLabel ? `<span title="本次检索范围">范围：${App.esc(scopeLabel)}</span>` : ""}
                <button class="act-btn" type="button" data-act="copy">复制回答</button>
              </div>
            </div>
            ${sources.length ? `
            <div class="sources-block">
              <div class="sources-head">依据 <span>${sources.length}</span><small>点击卡片查看摘录全文与跳转位置</small></div>
              <div class="sources-grid">
                ${sources.map((s, i) => `
                  <button class="source-card" type="button" data-si="${i}">
                    <div class="sc-top">
                      <span class="sc-kind ${kindClass(s.source)}">${App.esc(s.source || "")}</span>
                      <span class="sc-sub">${App.esc(s.sub || "")}</span>
                      ${s.vec_sim !== undefined ? `<span class="sc-cos" title="语义向量余弦相似度（bge 512 维嵌入计算）">余弦 ${Number(s.vec_sim).toFixed(3)}</span>` : ""}
                      <span class="sc-score" title="综合相关度">${Number(s.score || 0).toFixed(1)}</span>
                    </div>
                    <div class="sc-title">${App.esc(s.title || "")}</div>
                    <div class="sc-loc">${App.esc(s.loc || "")}</div>
                    <div class="sc-snip">${App.esc(s.snippet || "")}</div>
                  </button>`).join("")}
              </div>
            </div>` : ""}
          </div>`;
        el.querySelectorAll(".source-card").forEach(card => {
          card.onclick = () => sourceModal(sources[Number(card.dataset.si)]);
        });
        const copyBtn = el.querySelector('[data-act="copy"]');
        if (copyBtn) copyBtn.onclick = () => {
          const txt = data.answer || "";
          if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(txt).then(() => App.toast("回答已复制", "ok"), () => App.toast("复制失败", "err"));
          } else {
            App.toast("当前浏览器不支持自动复制", "err");
          }
        };
        scrollToBottom();
      }

      async function send(question) {
        const q = String(question != null ? question : input.value).trim();
        if (!q || busy) return;
        busy = true;
        input.value = "";
        input.style.height = "auto";
        sendBtn.disabled = true;
        appendUser(q);
        const pending = appendPending();
        const subj = subjectSel.value || "";
        const src = sourceSel.value || "";
        const scopeLabel = (subj || "全部课程") + " · " + (src || "全部类型");
        try {
          const data = await App.api("/api/qa", { method: "POST", body: { question: q, history: history.slice(-6), subject: subj, source: src, mode: modeSel.value } });
          fillAnswer(pending, data, scopeLabel);
          history.push({ role: "user", content: q });
          history.push({ role: "assistant", content: String(data.answer || "").slice(0, 1500) });
        } catch (e) {
          pending.innerHTML = `<div class="msg-avatar bot">答</div><div class="msg-body"><div class="answer-card error-card">提问失败：${App.esc(e.message)}</div></div>`;
        } finally {
          busy = false;
          sendBtn.disabled = false;
          input.focus({ preventScroll: true });
        }
      }

      sendBtn.onclick = () => send();
      input.addEventListener("keydown", e => {
        if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); }
      });
      input.addEventListener("input", () => {
        input.style.height = "auto";
        input.style.height = Math.min(150, input.scrollHeight) + "px";
      });
      wrap.querySelector("#qa-clear").onclick = () => {
        if (busy) return;
        history.length = 0;
        shell.classList.remove("has-chat");
        renderEmpty();
        input.focus({ preventScroll: true });
      };

      renderEmpty();
      input.focus({ preventScroll: true });
    },
  };
})();
