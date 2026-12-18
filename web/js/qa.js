/* qa.js —— 问学：本地知识库检索增强问答（可选星火生成） */
(function () {
  const App = window.App;
  const SUGGESTS = [
    { tag: "古典文献学", q: "六种古典文献学教材分别怎么讲“校勘四法”？" },
    { tag: "文学理论", q: "童庆炳《文学理论教程》（第五版）十六章怎么安排？与《文学理论新编》、马工程本、韦勒克本、文学原理本有何不同？" },
    { tag: "古代文学", q: "袁行霈《中国文学史》与游国恩本、章培恒本对先秦两汉文学的编次有何异同？" },
    { tag: "现当代文学", q: "朱栋霖本《中国现代文学史》与钱理群《中国现代文学三十年》、洪子诚《中国当代文学史》的章节如何对应？" },
    { tag: "古代汉语", q: "王力《古代汉语》的通论（一）至（三十二）讲了哪些内容？郭锡良本对应哪些常识？" },
    { tag: "语言学", q: "叶蜚声《语言学纲要》与董秀芳《语言学引论》、索绪尔《普通语言学教程》都把“语言是符号系统”放在哪一章？三家的讲法有何不同？" },
    { tag: "批评史", q: "张少康《中国文学理论批评史教程》与王运熙、顾易生《中国文学批评史新编》、罗根泽《中国文学批评史》、黄霖主编《中国文学理论批评史》都把刘勰《文心雕龙》放在哪一章？各家的写法有何不同？" },
    { tag: "目录学", q: "《七略》的六分法与《隋书·经籍志》的四分法有何不同？" },
    { tag: "概念方法", q: "什么是辑佚？辑佚的基本方法与主要资源有哪些？" },
    { tag: "前沿论文", q: "数字文献学的研究对象与议题有哪些？" },
  ];

  function metaStats() {
    const m = (App.state.meta && App.state.meta.stats) || {};
    return {
      courses: m.courses || 6, books: m.full_toc_books || m.textbooks || 24, papers: m.papers || 24, leishu: m.leishu_titles || 3,
      chunks: m.chunks || 0, tbChunks: m.textbook_chunks || 0, pChunks: m.paper_chunks || 0, lChunks: m.leishu_chunks || 0,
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
    if (source === "教材对照") return "k-textbook";
    if (source === "研究论文") return "k-paper";
    return "k-leishu";
  }

  function kindLabel(s) {
    const sub = s.sub ? " · " + s.sub : "";
    return (s.source || "知识") + sub;
  }

  function formatAnswer(text) {
    const esc = App.esc;
    return String(text || "").split("\n").map(line => {
      const t = line.trim();
      if (!t) return "";
      const safe = esc(t).replace(/\[资料(\d+)\]/g, '<span class="cite-inline">[资料$1]</span>');
      if (/^——/.test(t) || /^——/.test(t.replace(/^　+/, ""))) return `<p class="ans-cite">${safe}</p>`;
      if (/^\d+[.、]\s?/.test(t)) return `<p class="ans-num">${safe}</p>`;
      return `<p class="ans-p">${safe}</p>`;
    }).join("");
  }

  function sourceModal(s, closeCurrent) {
    const meta = s.meta || {};
    const actions = [];
    if (meta.kind === "textbook") {
      actions.push(`<button class="btn primary" data-act="goto">前往教材对照 →</button>`);
    }
    if (meta.kind === "paper" && meta.paper_id !== undefined && !window.__JIGU_STATIC__) {
      actions.push(`<a class="btn" href="/files/paper/${meta.paper_id}" target="_blank" rel="noopener">查看论文原文 PDF ↗</a>`);
    }
    const m = App.modal({
      title: s.title || "来源摘录",
      wide: true,
      html: `
        <div class="src-modal-meta">
          <span class="sc-kind ${kindClass(s.source)}">${App.esc(s.source || "")}</span>
          ${s.sub ? `<span class="meta-chip">${App.esc(s.sub)}</span>` : ""}
          ${s.loc ? `<span class="meta-chip">${App.esc(s.loc)}</span>` : ""}
          <span class="meta-chip">相关度 ${Number(s.score || 0).toFixed(2)}</span>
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
      const ph = narrow ? "输入问题…" : "键入问题，例如：童庆炳本与韦勒克本对“文学的本质”各放在哪一章？";

      const wrap = document.createElement("div");
      wrap.className = "view ask-view";
      wrap.innerHTML = `
        <header class="view-head">
          <div class="kicker"><span>问 学</span><i></i>检索增强问答</div>
          <h1>向 ${st.courses} 门课程的教材与 ${st.papers} 篇论文提问</h1>
          <p class="lede">回答只依据本地知识库：古典文献学、文学理论、中国古代文学、中国现当代文学、古代汉语、语言学概论、中国文学批评史七门课程 ${st.books} 种教材的完整目录与主题对照，${st.papers} 篇数字文献学与目录校勘研究论文，以及《初学记》《太平广记》《白氏六帖》原典条目。每条回答都附可核查的出处。</p>
          <div class="stat-strip">
            <div class="stat"><b>${st.courses}</b><span>门课程</span></div>
            <div class="stat"><b>${st.books}</b><span>教材全目录</span></div>
            <div class="stat"><b>${st.papers}</b><span>研究论文</span></div>
            <div class="stat" title="教材 ${st.tbChunks} · 论文 ${st.pChunks} · 原典 ${st.lChunks}"><b>${App.fmt(st.chunks)}</b><span>知识切片</span></div>
          </div>
        </header>

        <section class="about-card" aria-label="关于文衡">
          <div class="about-mark">衡</div>
          <div class="about-body">
            <div class="about-head"><b>关于文衡</b><span class="about-tag">面向汉语言文学专业 · 爱好者</span></div>
            <p>文衡是一座给中文系同学和文学、语言爱好者用的「教材对照台」：把同一门课各家常用教材的目录按知识主题横向对齐，配自选 2–3 本对比、选书排行与带出处的问学，帮你在选教材、期末复习、考研备考和论文选题时，快速摸清每门课各家教材的路数。</p>
            <p class="about-note">目前收录 7 门课程、${st.books} 种教材，内容还不算全面，正在持续更新：<b>现代汉语、比较文学概论</b>等课程，以及<b>古代汉语</b>等已有课程的更多教材版本会陆续补充；已有目录、页码与对照也会继续校订。内容仅供学习研读参考，发现错漏欢迎反馈。</p>
          </div>
        </section>

        <section class="chat-shell">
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
            <p>可以问一个概念，可以比较两门课程里几家教材的章节安排，也可以让助手核对某段论述的出处。</p>
            <div class="suggest-grid">
              ${SUGGESTS.map(s => `<button class="suggest-card" type="button" data-q="${App.esc(s.q)}">
                <span class="sg-tag">${App.esc(s.tag)}</span>
                <span class="sg-q">${App.esc(s.q)}</span>
                <span class="sg-arrow">↗</span>
              </button>`).join("")}
            </div>
          </div>`;
        stream.querySelectorAll(".suggest-card").forEach(b => b.onclick = () => send(b.dataset.q));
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

      function fillAnswer(el, data) {
        const sources = data.sources || [];
        const mode = data.mode || "local";
        const modeCls = mode === "spark" ? "m-spark" : mode === "local-fallback" ? "m-fallback" : "m-local";
        const modeLabel = mode === "spark" ? "星火生成" : mode === "local-fallback" ? "星火失败 · 本地回退" : "本地检索摘要";
        el.innerHTML = `
          <div class="msg-avatar bot">答</div>
          <div class="msg-body">
            <div class="answer-card">
              <div class="answer-text">${formatAnswer(data.answer)}</div>
              <div class="answer-meta">
                <span class="mode-tag ${modeCls}"><i></i>${modeLabel}</span>
                <span>命中 ${sources.length} 条依据</span>
                <span>${App.fmt(data.ms || 0)} ms</span>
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
                      <span class="sc-score" title="BM25 相关度">${Number(s.score || 0).toFixed(1)}</span>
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
        try {
          const data = await App.api("/api/qa", { method: "POST", body: { question: q, history: history.slice(-6) } });
          fillAnswer(pending, data);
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
