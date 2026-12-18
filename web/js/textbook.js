/* textbook.js —— 对照：多课程教材的主题、结构、目录、谱系与异同 */
(function () {
  const App = window.App;
  const esc = App.esc;

  let D = null;
  let NOTES = [];
  let COURSES = [];
  let META = null;
  let panelEl = null;
  let wrapEl = null;
  let pendingDeep = null;
  const state = { tab: "units", unit: "", tocBook: "", tocQ: "", viewer: false, viewerPart: "a", picked: "", picks: null };

  /* ---------------- 小工具 ---------------- */
  function mainId() { return D.main.id; }
  function mainShort() { return D.main.short || "教材"; }
  function tu() { return D.main.toc_unit || "章"; }
  function su() { return D.main.sec_unit || "节"; }
  function bu() { return D.main.sub_unit || "目"; }
  function hasPages() { return D.main.pages != null || (D.units || []).some(u => u.page != null) || (D.toc || []).some(ch => ch.page != null); }
  function pageTag(o) { return o && o.page != null && o.page !== "" ? `<i>p.${esc(o.page)}</i>` : ""; }
  function tabsDef() {
    const list = [
      { id: "units", label: "主题对照", hint: `${D.units.length} 个知识单元` },
      { id: "compare", label: "结构对照", hint: "同一主题各家放哪" },
      { id: "toc", label: "教材目录", hint: `${bookOrder().length} 种完整目录` },
      { id: "tier", label: "选书排行", hint: "四个榜单拖一拖" },
      { id: "editions", label: "教材谱系", hint: "综合与专题书目" },
    ];
    if ((D.debates || []).length) list.push({ id: "debates", label: "异同实录", hint: "逐条核对原文" });
    return list;
  }

  function bookOrder() {
    return [mainId()].concat(D.companions.map(c => c.id));
  }

  /* ---- 自选对比：任选 2–3 本教材横向对比 ---- */
  function pickKey() { return "jigu.cmp.pick." + (D.course_id || "gudwen"); }
  function defaultPicks() { return bookOrder().slice(0, Math.min(3, bookOrder().length)); }
  function ensurePicks(force) {
    const all = bookOrder();
    if (!force && Array.isArray(state.picks) && state.picks.length >= 2 && state.picks.every(id => all.includes(id))) return state.picks;
    let saved = null;
    try { saved = JSON.parse(localStorage.getItem(pickKey()) || "null"); } catch (e) { saved = null; }
    let pick = defaultPicks();
    if (Array.isArray(saved)) {
      const valid = saved.filter(id => all.includes(id));
      if (valid.length >= 2 && valid.length <= 3 && valid.length === saved.length) pick = all.filter(id => valid.includes(id));
    }
    state.picks = pick;
    return pick;
  }
  function savePicks() {
    try { localStorage.setItem(pickKey(), JSON.stringify(state.picks || [])); } catch (e) { /* ignore */ }
  }
  function pickedIds() { return ensurePicks(false); }
  function pickedBooks() { return pickedIds().map(bookById).filter(Boolean); }
  function togglePick(id) {
    if (!bookOrder().includes(id)) return false;
    const cur = pickedIds().slice();
    const i = cur.indexOf(id);
    if (i >= 0) {
      if (cur.length <= 2) { App.toast("至少留两种教材才能横向对比", "err"); return false; }
      cur.splice(i, 1);
    } else {
      if (cur.length >= 3) { App.toast("最多同时对比三种教材，先点掉一种再选", "err"); return false; }
      cur.push(id);
    }
    state.picks = bookOrder().filter(x => cur.includes(x));
    savePicks();
    return true;
  }
  function pickBarHtml() {
    const cur = pickedIds();
    const books = bookOrder().map(bookById).filter(Boolean);
    const total = books.length;
    const hint = total <= 2
      ? "本课程共 2 种教材，已全部上桌"
      : (cur.length === 3 ? "已选满 3 种 · 点掉一本可换别的" : `还可再加 ${3 - cur.length} 种`);
    return `<section class="pick-bar" aria-label="自选对比教材">
      <div class="pick-lead"><b>自选对比</b><span>任选 2–3 种教材 · 已选 ${cur.length} 种</span></div>
      <div class="pick-chips">
        ${books.map(b => `<button class="pick-chip ${cur.includes(b.id) ? "on" : ""}" type="button" data-pick="${esc(b.id)}" aria-pressed="${cur.includes(b.id)}">
          <i class="pick-dot" aria-hidden="true"></i><b>${esc(b.short || "")}</b><small>${esc(b.author || "")}</small></button>`).join("")}
      </div>
      <span class="pick-hint">${esc(hint)}</span>
    </section>`;
  }
  function bindPick(scope) {
    scope.querySelectorAll("[data-pick]").forEach(btn => btn.onclick = () => {
      if (togglePick(btn.dataset.pick)) renderPanel();
    });
  }

  function pdfFor(id) {
    const c = D.companions.find(x => x.id === id);
    return c && c.pdf ? c.pdf : "";
  }

  function basePdfs() {
    if (D.main.pdf) return [{ key: "full", label: "翻阅原书 PDF", short: "原书", url: D.main.pdf }];
    if (mainId() === "zhangsanxi") return [
      { key: "a", label: "翻阅上册", short: "上册", url: "/files/textbook/a" },
      { key: "b", label: "翻阅下册", short: "下册", url: "/files/textbook/b" },
    ];
    return [];
  }

  function bookById(id) {
    if (id === mainId() || !id) {
      const m = D.main;
      return {
        id: m.id, short: m.short || "主教材", isBase: true,
        book: m.author + "《" + m.name + "》", name: m.name, author: m.author,
        year: m.year || "", publisher: m.publisher || "",
        edition: m.edition || "",
        pages: m.pages, chapters: D.stats.chapters, sections: D.stats.sections,
        structure: m.structure || "", structure_detail: m.structure_detail || "",
        toc_unit: m.toc_unit, sec_unit: m.sec_unit,
        toc: D.toc.map(ch => ({
          no: ch.no, title: ch.title, page: ch.page, part: ch.part, back: ch.back,
          sections: (ch.sections || []).map(s => ({
            title: s.title, page: s.page,
            subs: (s.items || s.subs || []).map(it => ({ title: it.name || it.title, page: it.page })),
          })),
        })),
        end_matter: D.end_matter || [],
      };
    }
    const c = D.companions.find(x => x.id === id);
    if (!c) return null;
    return Object.assign({}, c, { isBase: false });
  }

  function navTo(tab, fn) {
    state.tab = tab;
    syncTabs();
    if (fn) fn();
    renderPanel();
  }

  function syncTabs() {
    if (!wrapEl) return;
    wrapEl.querySelectorAll(".subnav-btn").forEach(b => {
      b.classList.toggle("active", b.dataset.tab === state.tab);
    });
  }

  function scrollToPanel() {
    if (!wrapEl) return;
    const sub = wrapEl.querySelector(".subnav");
    if (!sub) return;
    const top = sub.getBoundingClientRect().top + window.scrollY - 14;
    if (window.scrollY > top + 4) window.scrollTo({ top: Math.max(0, top), behavior: "auto" });
  }

  function gotoToc(book, q) {
    state.tab = "toc";
    if (book) state.tocBook = book;
    state.tocQ = q || "";
    state.viewer = false;
    syncTabs();
    renderPanel();
    scrollToPanel();
  }

  function gotoUnit(id) {
    state.tab = "units";
    state.unit = id;
    syncTabs();
    renderPanel();
    scrollToPanel();
  }

  function gotoDebate(id) {
    state.tab = "debates";
    syncTabs();
    renderPanel();
    setTimeout(() => {
      const el = document.getElementById("debate-" + id);
      if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
    }, 30);
  }

  /* ---------------- 主题对照（units） ---------------- */
  function unitSecCount(u) {
    return u.sections ? u.sections.length : 0;
  }
  function unitItemCount(u) {
    return (u.sections || []).reduce((a, s) => a + ((s.items || []).length), 0);
  }

  function companionCard(c, entry) {
    let body = "";
    if (!entry) {
      body = `<div class="mc-status absent">未录入</div><button class="mini-btn" data-patch-book="${esc(c.book)}">＋ 补录此条</button>`;
    } else if (entry.absent) {
      body = `<div class="mc-status absent">未设专章</div>
        <p class="mc-note">${entry.none ? `<b>${esc(entry.none)}</b>` : ""}${entry.note ? "　" + esc(entry.note) : ""}</p>
        ${entry.quote ? `<blockquote class="mc-quote">${esc(entry.quote)}</blockquote>` : ""}
        ${entry.debate ? `<button class="mini-link" data-debate="${esc(entry.debate)}">相关异同实录 →</button>` : ""}`;
    } else if (entry.status === "待补") {
      body = `<div class="mc-status todo">暂未录入</div><button class="mini-btn" data-patch-book="${esc(c.book)}">＋ 补录此条</button>`;
    } else {
      body = `<p class="mc-view">${esc(entry.view || "")}</p>
        ${entry.quote ? `<blockquote class="mc-quote">${esc(entry.quote)}</blockquote>` : ""}
        ${entry.debate ? `<button class="mini-link" data-debate="${esc(entry.debate)}">相关异同实录 →</button>` : ""}`;
    }
    return `<article class="mcard ${entry && entry.absent ? "is-absent" : ""}">
      <header class="mcard-head">
        <div class="mcard-id"><b>${esc(c.short)}</b><span>${esc(c.author)}《${esc(c.name)}》</span></div>
        <button class="mini-link" data-gotoc="${c.id}">目录 →</button>
      </header>
      <div class="mcard-body">${body}</div>
    </article>`;
  }

  function mainUnitCard(u) {
    const m = D.main;
    const mq = u.no === u.title ? u.title : u.no + " " + u.title;
    const secs = (u.sections || []).map(s => `
      <div class="base-sec">
        <div class="bs-line"><span>${esc(s.title)}</span>${pageTag(s)}</div>
        ${((s.items || s.subs) || []).length ? `<div class="bs-items">${(s.items || s.subs).map(it => `<span class="bs-item"><span>${esc(it.name || it.title)}</span>${pageTag(it)}</span>`).join("")}</div>` : ""}
      </div>`).join("");
    return `<article class="mcard is-main">
      <header class="mcard-head">
        <div class="mcard-id"><b>${esc(m.short || "")}</b><span>${esc(m.author)}《${esc(m.name)}》</span></div>
        <button class="mini-link" data-gotoc="${esc(m.id)}" data-q="${esc(mq)}">目录 →</button>
      </header>
      <div class="mcard-body">
        <div class="base-card">${secs || `<p class="mc-note">本单元在该教材目录中未单列章节。</p>`}</div>
        <button class="mini-link" data-gotoc="${esc(m.id)}">看完整目录 →</button>
      </div>
    </article>`;
  }

  function noteModal(unitId, presetBook) {
    const u = D.units.find(x => x.id === unitId);
    const m = App.modal({
      title: `补录 · ${u.no} ${u.title}`,
      html: `
        <div class="field"><span>教材（作者 + 书名）</span>
          <input id="nf-book" value="${esc(presetBook || "")}" placeholder="如：黄永年《古籍版本学》" maxlength="60"></div>
        <div class="field"><span>章节 / 页码位置</span>
          <input id="nf-loc" placeholder="如：第二章第二节（p.45–48）" maxlength="120"></div>
        <div class="field"><span>摘录原文（与位置至少填一项）</span>
          <textarea id="nf-quote" rows="4" placeholder="摘录该教材对此主题的原文表述…" maxlength="1200"></textarea></div>
        <div class="field"><span>说明 / 按语（可选）</span>
          <input id="nf-note" placeholder="一句话说明此条异同" maxlength="400"></div>
        <p class="fine" id="nf-err"></p>`,
      footer: `<button class="btn ghost" data-act="cancel">取消</button><button class="btn primary" data-act="save">保存补录</button>`,
    });
    m.foot.querySelector('[data-act="cancel"]').onclick = m.close;
    m.foot.querySelector('[data-act="save"]').onclick = async () => {
      const body = {
        course: D.course_id || App.state.course || "gudwen",
        unit: unitId,
        book: m.el.querySelector("#nf-book").value.trim(),
        locator: m.el.querySelector("#nf-loc").value.trim(),
        quote: m.el.querySelector("#nf-quote").value.trim(),
        note: m.el.querySelector("#nf-note").value.trim(),
      };
      const errEl = m.el.querySelector("#nf-err");
      if (!body.book) { errEl.textContent = "请填写对照教材"; return; }
      if (!body.locator && !body.quote) { errEl.textContent = "请至少填写章节位置或摘录原文之一"; return; }
      try {
        const res = await App.api("/api/textbook/note", { method: "POST", body });
        NOTES = res.notes || [];
        m.close();
        App.toast("补录已保存", "ok");
        renderPanel();
      } catch (e) { errEl.textContent = e.message; }
    };
  }

  function delNote(id) {
    App.confirm("确定删除这条补录吗？删除后无法恢复。", async () => {
      try {
        const res = await App.api("/api/textbook/note/del", { method: "POST", body: { id, course: D.course_id || "gudwen" } });
        NOTES = res.notes || [];
        App.toast("已删除", "ok");
        renderPanel();
      } catch (e) { App.toast("删除失败：" + e.message, "err"); }
    });
  }

  function renderUnits() {
    const u = D.units.find(x => x.id === state.unit) || D.units[0];
    state.unit = u.id;
    const comps = D.companions;
    const byComp = {};
    (u.other || []).forEach(o => { if (o.companion) byComp[o.companion] = o; });
    const others = (u.other || []).filter(o => !o.companion);
    const unitNotes = NOTES.filter(n => n.unit === u.id);
    const noteCounts = {};
    NOTES.forEach(n => { noteCounts[n.unit] = (noteCounts[n.unit] || 0) + 1; });
    const relDebates = (u.debates || []).map(id => D.debates.find(d => d.id === id)).filter(Boolean);
    const relPapers = u.papers || [];
    const classics = u.classics || [];

    const selBooks = pickedBooks();
    panelEl.innerHTML = `
      ${pickBarHtml()}
      <div class="unit-layout">
        <aside class="unit-rail" aria-label="知识单元">
          <div class="rail-label">知识单元 · ${D.units.length}</div>
          ${D.units.map(x => `
            <button class="unit-item ${x.id === u.id ? "active" : ""}" type="button" data-unit="${x.id}">
              <span class="ui-no">${esc(x.no)}</span>
              <span class="ui-text"><b>${esc(x.title)}</b><small>${unitSecCount(x)} ${su()}${unitItemCount(x) ? " · " + unitItemCount(x) + " " + bu() : ""}${noteCounts[x.id] ? `<span class="ui-note">补录 ${noteCounts[x.id]}</span>` : ""}</small></span>
              <span class="ui-page">${x.page != null ? x.page : ""}</span>
            </button>`).join("")}
        </aside>
        <div class="unit-main">
          <section class="unit-hero">
            <div class="uh-kicker">${esc(u.no)}<span class="sep"></span>${unitSecCount(u)} ${su()}${unitItemCount(u) ? " · " + unitItemCount(u) + " " + bu() : ""}</div>
            <h2>${esc(u.title)}</h2>
            ${u.tagline ? `<p class="uh-tagline">${esc(u.tagline)}</p>` : ""}
            ${u.note ? `<p class="uh-note">${esc(u.note)}</p>` : ""}
          </section>

          <section class="block">
            <div class="block-head">
              <h3>同一主题，各家怎么放</h3>
              <span class="block-sub">你选中的 ${selBooks.length} 种教材${hasPages() ? " · 页码为原书页码" : ""}</span>
              <button class="mini-link block-right" type="button" data-to-compare>看结构对照 →</button>
            </div>
            <div class="mcards">
              ${selBooks.map(b => b.isBase ? mainUnitCard(u) : companionCard(b, byComp[b.id])).join("")}
            </div>
            ${others.length ? `
              <div class="sub-block">
                <div class="sub-head">其他教材与专著 <small>${others.length} 种</small></div>
                <div class="other-grid">
                  ${others.map(o => `
                    <article class="other-card ${o.status === "待补" ? "is-todo" : ""}">
                      <div class="oc-book">${esc(o.book || "")}${o.debate ? `<button class="mini-link" data-debate="${esc(o.debate)}">异同 →</button>` : ""}</div>
                      ${o.status === "待补"
                        ? `<div class="oc-todo">暂未录入 <button class="mini-btn" data-patch-book="${esc(o.book || "")}">＋ 补录</button></div>`
                        : `<p class="oc-view">${esc(o.view || "")}</p>${o.quote ? `<blockquote class="mc-quote">${esc(o.quote)}</blockquote>` : ""}`}
                    </article>`).join("")}
                </div>
              </div>` : ""}
          </section>

          <section class="block notes-block">
            <div class="block-head">
              <h3>我的补录 <span class="count-pill">${unitNotes.length}</span></h3>
              <span class="block-sub">记录其他版本的异同与原文出处，保存在本机</span>
              <button class="btn small primary block-right" data-patch>＋ 补录一条</button>
            </div>
            ${unitNotes.length ? `<div class="notes-list">
              ${unitNotes.map(n => `
                <article class="note-card">
                  <div class="nc-head">
                    <b>${esc(n.book)}</b>
                    ${n.locator ? `<span class="nc-loc">${esc(n.locator)}</span>` : ""}
                    <span class="nc-ts">${esc(n.ts || "")}</span>
                    <button class="mini-link danger" data-delnote="${esc(n.id)}">删除</button>
                  </div>
                  ${n.quote ? `<blockquote class="mc-quote">${esc(n.quote)}</blockquote>` : ""}
                  ${n.note ? `<p class="nc-note">${esc(n.note)}</p>` : ""}
                </article>`).join("")}
            </div>` : `<div class="empty-line">还没有补录。遇到其他版本的异同时，可以点「补录一条」记下章节位置与摘录原文。</div>`}
          </section>

          ${(relDebates.length || relPapers.length || classics.length) ? `
          <section class="related-grid">
            ${relDebates.length ? `<div class="rel-card">
              <h4>同题异论 <span>${relDebates.length}</span></h4>
              ${relDebates.map(d => `<button class="rel-item" data-debate="${esc(d.id)}"><b>${esc(d.title)}</b><small>${esc(d.topic)}</small></button>`).join("")}
            </div>` : ""}
            ${relPapers.length ? `<div class="rel-card">
              <h4>延伸论文 <span>${relPapers.length}</span></h4>
              ${relPapers.map(p => `<a class="rel-item" href="/files/paper/${p.id}" target="_blank" rel="noopener"><b>《${esc(p.title)}》</b><small>${esc(p.author)} · 查看 PDF ↗</small></a>`).join("")}
            </div>` : ""}
            ${classics.length ? `<div class="rel-card">
              <h4>经典注记 <span>${classics.length}</span></h4>
              ${classics.map(c => `<div class="rel-note"><b>${esc(c.name)}</b><small>${esc(c.note || "")}</small></div>`).join("")}
            </div>` : ""}
          </section>` : ""}
        </div>
      </div>`;

    panelEl.querySelectorAll(".unit-item").forEach(b => b.onclick = () => {
      state.unit = b.dataset.unit;
      renderPanel();
      scrollToPanel();
    });
    panelEl.querySelectorAll("[data-patch]").forEach(b => b.onclick = () => noteModal(u.id, ""));
    panelEl.querySelectorAll("[data-patch-book]").forEach(b => b.onclick = () => noteModal(u.id, b.dataset.patchBook));
    panelEl.querySelectorAll("[data-delnote]").forEach(b => b.onclick = () => delNote(b.dataset.delnote));
    bindCommon(panelEl);
    bindPick(panelEl);
    panelEl.querySelectorAll("[data-to-compare]").forEach(b => b.onclick = () => {
      state.tab = "compare";
      syncTabs();
      renderPanel();
      scrollToPanel();
    });
    // 让当前单元在横向（移动端）或纵向滚动条中保持可见
    const rail = panelEl.querySelector(".unit-rail");
    const act = rail && rail.querySelector(".unit-item.active");
    if (rail && act) {
      if (rail.scrollWidth > rail.clientWidth + 4) {
        rail.scrollLeft = Math.max(0, act.offsetLeft - 14);
      } else if (rail.scrollHeight > rail.clientHeight + 4) {
        rail.scrollTop = Math.max(0, act.offsetTop - rail.clientHeight / 2 + act.offsetHeight / 2);
      }
    }
  }

  /* ---------------- 结构对照（compare） ---------------- */
  function pageLabel(p) {
    const s = String(p || "").trim();
    return /^p\./i.test(s) ? s : "p." + s;
  }

  function renderCompare() {
    const books = pickedBooks();
    const unitCount = D.units.length;
    const unitLabel = (u) => u.no === u.title ? esc(u.title) : esc(u.no) + "　" + esc(u.title);
    const matrixRows = D.units.map(u => {
      const cells = books.map(b => {
        if (b.isBase) {
          return `<td class="mx-cell-td"><button class="mx-cell" data-goto-unit="${u.id}">${unitLabel(u)}</button>${u.page != null ? `<span class="mx-page">p.${esc(u.page)}</span>` : ""}</td>`;
        }
        const m = (b.map || {})[u.id] || {};
        if (m.none || !m.ref) {
          return `<td class="mx-none-td"><span class="mx-none">— ${esc(m.none || "未设专章")}</span>${m.note ? `<small>${esc(m.note.length > 30 ? m.note.slice(0, 30) + "…" : m.note)}</small>` : ""}</td>`;
        }
        return `<td class="mx-cell-td"><button class="mx-cell" data-gotoc="${b.id}" data-q="${esc(m.ref)}">${esc(m.ref)}</button>${m.page ? `<span class="mx-page">${esc(pageLabel(m.page))}</span>` : ""}</td>`;
      }).join("");
      const tally = books.filter(b => {
        if (b.isBase) return true;
        const mm = (b.map || {})[u.id] || {};
        return !!(mm.ref && !mm.none);
      }).length;
      const tallyCls = tally === 0 ? " all-none" : "";
      return `<tr><th class="mx-topic" scope="row"><button class="mx-unit" data-goto-unit="${u.id}">${u.no === u.title ? "" : `<i>${esc(u.no)}</i>`}<b>${esc(u.title)}</b></button><span class="mx-tally${tallyCls}"><b>${tally}</b> / ${books.length} 家设专章</span></th>${cells}</tr>`;
    }).join("");

    const skelCols = books.map(b => {
      const toc = b.isBase ? b.toc : (D.companions.find(c => c.id === b.id) || {}).toc || [];
      const unitT = b.toc_unit || tu(), secT = b.sec_unit || su();
      return `<div class="skel-col">
        <div class="skel-head">
          <div class="skel-top"><span class="skel-short">${esc(b.short)}</span><button class="mini-link" data-gotoc="${b.id}">目录 →</button></div>
          <b>《${esc(b.name)}》</b>
          <small>${esc(b.author)}${b.year ? " · " + esc(b.year) : ""} · ${b.chapters} ${esc(unitT)}${b.sections ? " · " + b.sections + " " + esc(secT) : ""}</small>
        </div>
        <div class="skel-body">
          ${toc.map(ch => `
            <div class="skel-ch">
              <div class="skel-ch-line"><span>${esc(ch.no === ch.title ? ch.title : ch.no + " " + ch.title)}</span>${pageTag(ch)}</div>
              ${(ch.sections || []).map(s => `<div class="skel-sec"><span>${esc(s.title)}</span>${pageTag(s)}</div>`).join("")}
            </div>`).join("")}
        </div>
      </div>`;
    }).join("");

    panelEl.innerHTML = `
      ${pickBarHtml()}
      <section class="cmp-cards">
        ${books.map(b => `
          <article class="cmp-card">
            <div class="cc-top"><span class="cc-short">${esc(b.short)}</span>${b.year ? `<span class="cc-year">${esc(b.year)}</span>` : ""}</div>
            <h3>《${esc(b.name)}》</h3>
            <div class="cc-author">${esc(b.author)}${b.publisher ? " · " + esc(b.publisher) : ""}</div>
            <p class="cc-struct">${esc(b.structure)}</p>
            <div class="cc-foot"><span>${b.chapters} ${esc(b.toc_unit || tu())}${b.sections ? " · " + b.sections + " " + esc(b.sec_unit || su()) : ""}</span><button class="mini-link" data-gotoc="${b.id}">看目录 →</button></div>
          </article>`).join("")}
      </section>

      <section class="block">
        <div class="block-head">
          <h3>同一主题，各家放在哪</h3>
          <span class="block-sub">行是课程的 ${unitCount} 个知识主题，列是你选中的 ${books.length} 种教材；点击任意格跳到该教材目录的对应位置</span>
        </div>
        <div class="mx-legend">
          <span><i></i>设专章或相关章节</span>
          <span><i class="none"></i>未设专章</span>
          <span class="mx-legend-tip">悬停高亮行列 · 点击单元格跳目录</span>
        </div>
        <div class="matrix-hint">← 左右滑动查看全部 ${books.length} 种教材 →</div>
        <div class="matrix-wrap">
          <table class="matrix">
            <thead><tr><th class="mx-topic">知识主题</th>${books.map(b => `<th>${esc(b.short)}</th>`).join("")}</tr></thead>
            <tbody>${matrixRows}</tbody>
          </table>
        </div>
      </section>

      <section class="block">
        <div class="block-head">
          <h3>${books.length} 种教材骨架并排</h3>
          <span class="block-sub">${esc((META && META.ui && META.ui.skel_note) || "各列独立滚动，逐章对照章节安排")}</span>
          ${books.length > 1 ? `<button class="mini-btn sync-btn block-right on" id="skel-sync" type="button" aria-pressed="true" title="滚动任意一列时，其余各列跟随同步">同步滚动 · 开</button>` : ""}
        </div>
        <div class="skel-scroll"><div class="skel-grid" style="grid-template-columns:repeat(${books.length}, minmax(210px, 1fr)); min-width:${books.length * 216}px; max-width:${books.length * 360}px">${skelCols}</div></div>
      </section>`;

    bindCommon(panelEl);
    bindPick(panelEl);
    panelEl.querySelectorAll("[data-goto-unit]").forEach(b => b.onclick = () => gotoUnit(b.dataset.gotoUnit));

    // 矩阵：悬停时整行整列联动高亮
    const mx = panelEl.querySelector(".matrix");
    if (mx) {
      let lastIdx = -1;
      const clearHot = () => mx.querySelectorAll(".hot-col, .hot-row").forEach(el => el.classList.remove("hot-col", "hot-row"));
      mx.addEventListener("mouseover", e => {
        const cell = e.target.closest("td, th");
        if (!cell || !mx.contains(cell)) return;
        const idx = cell.cellIndex;
        if (idx === lastIdx) return;
        lastIdx = idx;
        clearHot();
        const row = cell.parentElement;
        Array.from(mx.rows).forEach(tr => {
          if (tr === row) Array.from(tr.children).forEach(c => c.classList.add("hot-row"));
          if (tr.children[idx]) tr.children[idx].classList.add("hot-col");
        });
      });
      mx.addEventListener("mouseleave", () => { lastIdx = -1; clearHot(); });
    }

    // 骨架并排：同步滚动开关
    const syncBtn = panelEl.querySelector("#skel-sync");
    const bodies = Array.from(panelEl.querySelectorAll(".skel-body"));
    if (syncBtn && bodies.length > 1) {
      let syncOn = true;
      let lastSync = 0;
      bodies.forEach(b => b.addEventListener("scroll", () => {
        if (!syncOn || Date.now() - lastSync < 90) return;
        lastSync = Date.now();
        const top = b.scrollTop;
        bodies.forEach(o => { if (o !== b && Math.abs(o.scrollTop - top) > 1) o.scrollTop = top; });
      }, { passive: true }));
      syncBtn.onclick = () => {
        syncOn = !syncOn;
        syncBtn.classList.toggle("on", syncOn);
        syncBtn.setAttribute("aria-pressed", String(syncOn));
        syncBtn.textContent = "同步滚动 · " + (syncOn ? "开" : "关");
      };
    }
  }

  /* ---------------- 教材目录（toc） ---------------- */
  function normalizeQuery(s) {
    return String(s || "").replace(/[\s　·,，。；;：:（）()《》〈〉“”"'\-–—\/]/g, "").toLowerCase();
  }

  function makeMatcher(raw) {
    const qRaw = String(raw || "").trim();
    const q = normalizeQuery(qRaw);
    const digits = qRaw.replace(/[^\d]/g, "");
    return {
      active: !!q,
      hit(hay) {
        if (!q) return true;
        const h = normalizeQuery(hay);
        if (!h) return false;
        if (h.includes(q)) return true;
        if (q.length >= 4 && h.length >= 2 && q.includes(h)) return true;
        return false;
      },
      page(p) {
        if (!q) return true;
        const s = String(p);
        if (s.includes(qRaw)) return true;
        return !!digits && digits === qRaw && s === digits;
      },
    };
  }

  /* 把命中的关键词包成 <mark>：先转义再包裹，保持 textContent 不变 */
  function hlText(text, qRaw) {
    const s = String(text == null ? "" : text);
    const q = String(qRaw || "").trim();
    if (!q) return esc(s);
    const tokens = q.split(/\s+/).filter(Boolean).sort((a, b) => b.length - a.length);
    if (!tokens.length) return esc(s);
    let out = "", i = 0;
    while (i < s.length) {
      let hit = 0;
      for (const tk of tokens) {
        if (s.slice(i, i + tk.length).toLowerCase() === tk.toLowerCase()) { hit = tk.length; break; }
      }
      if (hit) { out += `<mark class="hl">${esc(s.slice(i, i + hit))}</mark>`; i += hit; }
      else { out += esc(s[i]); i += 1; }
    }
    return out;
  }

  function renderToc() {
    const b = bookById(state.tocBook) || bookById(mainId());
    state.tocBook = b.id;
    const books = bookOrder().map(bookById);
    const toc = b.isBase ? b.toc : (D.companions.find(c => c.id === b.id) || b).toc || [];
    const endMatter = b.end_matter || [];
    const unitT = b.toc_unit || tu(), secT = b.sec_unit || su();
    const subLabel = D.main.sub_unit || "目";
    const totalSubs = toc.reduce((a, ch) => a + (ch.sections || []).reduce((x, s) => x + ((s.subs || s.items || []).length), 0), 0);
    const baseParts = b.isBase ? basePdfs() : [];
    const viewerSrc = b.isBase
      ? (state.viewerPart && state.viewerPart !== "a" && state.viewerPart !== "b"
          ? `/files/textbook/${state.viewerPart}`
          : ((baseParts[0] && baseParts[0].url) || ""))
      : (pdfFor(b.id) ? (pdfFor(b.id).charAt(0) === "/" ? pdfFor(b.id) : `/files/textbook/${pdfFor(b.id)}`) : "");
    const viewerKey = state.viewer === true ? (b.isBase ? (state.viewerPart || "full") : b.id) : "";
    const viewerUrl = b.isBase && baseParts.length
      ? (baseParts.find(p => p.key === state.viewerPart) || baseParts[0]).url
      : (b.isBase ? "" : viewerSrc);
    const viewerLabel = b.isBase
      ? `${mainShort()} · ${(baseParts.find(p => p.key === state.viewerPart) || baseParts[0] || { short: "" }).short || "原书"}`
      : `${b.short} · 《${b.name}》`;
    const canView = b.isBase ? baseParts.length > 0 : !!viewerSrc;
    const viewerOn = canView && state.viewer;

    const viewerBtns = b.isBase
      ? baseParts.map(p => `<button class="btn ${state.viewer && state.viewerPart === p.key ? "primary" : ""}" data-viewer="${p.key}">${esc(p.label)}</button>`).join("")
      : (canView ? `<button class="btn ${state.viewer ? "primary" : ""}" data-viewer="${b.id}">${state.viewer ? "收起原书" : "翻阅原书"}</button>` : "");

    panelEl.innerHTML = `
      <div class="book-tabs">
        ${books.map(x => `<button class="book-tab ${x.id === b.id ? "active" : ""}" type="button" data-tocbook="${x.id}">
          <b>${esc(x.short)}</b><small>${esc(x.year || x.edition || "教材")}</small>
        </button>`).join("")}
      </div>

      <div class="book-bar">
        <div class="bb-main">
          <h2>《${esc(b.name)}》</h2>
          <p class="bb-line">${esc(b.author)} · ${esc(b.publisher)}${b.year ? " " + esc(b.year) + " 年" : ""}${b.edition ? " · " + esc(b.edition) : ""}</p>
          <div class="bb-chips">
            <span>${esc(b.structure || "")}</span>
            <span>${b.chapters} ${esc(unitT)}${b.sections ? " · " + b.sections + " " + esc(secT) : ""}${totalSubs ? " · " + totalSubs + " " + esc(subLabel) : ""}</span>
            ${b.pages ? `<span>${esc(b.pages)} 页</span>` : ""}
            ${b.isbn ? `<span>ISBN ${esc(b.isbn)}</span>` : ""}
          </div>
          ${b.structure_detail ? `<p class="bb-detail">${esc(b.structure_detail)}</p>` : ""}
          ${!b.isBase && b.blurb ? `<p class="bb-detail">${esc(b.blurb)}</p>` : ""}
        </div>
        <div class="bb-actions">${viewerBtns}</div>
      </div>

      <div class="toc-layout ${viewerOn ? "with-viewer" : ""}">
        <div class="toc-main">
          <div class="toc-tools">
            <div class="search-box">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.6-3.6"/></svg>
              <input id="toc-q" type="search" placeholder="筛选章节、子目${hasPages() ? "或页码" : ""}，如：${esc(toc[0] ? (toc[0].title || "").slice(0, 6) : "主题")}（按 / 聚焦）" value="${esc(state.tocQ)}" autocomplete="off" aria-label="筛选目录">
              <button class="search-clear" id="toc-clear" type="button" aria-label="清空筛选" title="清空筛选（Esc）" hidden>×</button>
            </div>
            <span class="toc-count" id="toc-count"></span>
          </div>
          <div class="toc-list" id="toc-list"></div>
        </div>
        ${viewerOn ? `
        <aside class="pdf-pane">
          <div class="pdf-head">
            <span class="pdf-name">${esc(viewerLabel)}</span>
            <span class="pdf-ops"><a href="${viewerUrl}" target="_blank" rel="noopener">新窗口 ↗</a><button type="button" id="pdf-close">收起</button></span>
          </div>
          <iframe src="${viewerUrl}#view=FitH" title="教材原书"></iframe>
        </aside>` : ""}
      </div>`;

    function drawList() {
      const qRaw = state.tocQ.trim();
      const m = makeMatcher(qRaw);
      const listEl = panelEl.querySelector("#toc-list");
      const countEl = panelEl.querySelector("#toc-count");
      const clearBtn = panelEl.querySelector("#toc-clear");
      if (clearBtn) clearBtn.hidden = !qRaw;
      let keptCh = 0, keptSec = 0, keptSub = 0;
      const html = [];
      let prevPart = null;

      toc.forEach((ch, idx) => {
        const chHit = !m.active || m.hit((ch.no === ch.title ? "" : ch.no) + " " + ch.title) || m.page(ch.page);
        const secs = [];
        (ch.sections || []).forEach(s => {
          const subsAll = s.subs || s.items || [];
          let subs = [];
          let sHit;
          if (chHit) {
            sHit = true;
            subs = subsAll;
          } else {
            sHit = m.hit(s.title) || m.page(s.page);
            if (sHit) subs = subsAll;
            else subs = subsAll.filter(z => m.hit(z.title || z.name) || m.page(z.page));
          }
          if (sHit || subs.length) secs.push({ s, subs, countSubs: subs.length });
        });
        if (!chHit && !secs.length) return;
        keptCh++;
        keptSec += secs.length;
        keptSub += secs.reduce((a, x) => a + x.countSubs, 0);
        if (ch.part && ch.part !== prevPart) html.push(`<div class="part-title">${esc(ch.part)}</div>`);
        prevPart = ch.part || prevPart;
        html.push(`<article class="toc-ch">
          <header class="toc-ch-head">
            <div class="toc-ch-title">${ch.no === ch.title ? "" : `<span class="toc-no">${esc(ch.no)}</span>`}<h3>${hlText(ch.title, qRaw)}</h3></div>
            ${ch.page != null ? `<span class="toc-pg">p.${esc(ch.page)}</span>` : ""}
          </header>
          <div class="toc-secs">
            ${secs.map(({ s, subs }) => `<div class="toc-sec">
              <div class="toc-sec-line"><span>${hlText(s.title, qRaw)}</span>${s.page != null ? `<i>p.${esc(s.page)}</i>` : ""}</div>
              ${subs.length ? `<div class="toc-subs">${subs.map(z => `<span class="toc-sub"><span>${hlText(z.title || z.name, qRaw)}</span>${z.page != null ? `<i>p.${esc(z.page)}</i>` : ""}</span>`).join("")}</div>` : ""}
            </div>`).join("")}
          </div>
          ${(!m.active && ch.back && ch.back.length) ? `<div class="toc-ch-back">${ch.back.map(a => `<span>${esc(a[0])}<i>p.${esc(a[1])}</i></span>`).join("")}</div>` : ""}
        </article>`);
      });

      if (!m.active && endMatter.length) {
        html.push(`<div class="toc-end"><span class="toc-end-label">书末</span>${endMatter.map(e => `<span class="toc-end-item"><span>${esc(e.name)}</span>${e.page != null ? `<i>p.${esc(e.page)}</i>` : ""}</span>`).join("")}</div>`);
      }

      if (!html.length) {
        listEl.innerHTML = `<div class="empty-line">没有找到「${esc(qRaw)}」。可以换用章节名、子目关键词${hasPages() ? "或原书页码" : ""}试试。<br><button class="btn small" type="button" data-clear-q>清除筛选</button></div>`;
        const cb = listEl.querySelector("[data-clear-q]");
        if (cb) cb.onclick = () => setQ("", true);
      } else {
        listEl.innerHTML = html.join("");
      }
      const secTotal = toc.reduce((a, ch) => a + (ch.sections || []).length, 0);
      const unitTxt = `${toc.length} ${unitT}` + (secTotal ? ` · ${secTotal} ${secT}` : "");
      countEl.textContent = m.active
        ? `命中 ${keptCh} ${unitT}` + (secTotal ? ` / ${keptSec} ${secT}` : "") + (totalSubs ? ` / ${keptSub} ${subLabel}` : "")
        : `${unitTxt}${totalSubs ? " · " + totalSubs + " " + subLabel : ""}`;
    }

    panelEl.querySelectorAll("[data-tocbook]").forEach(btn => btn.onclick = () => {
      const id = btn.dataset.tocbook;
      if (id === state.tocBook && !state.viewer) return;
      state.tocBook = id;
      state.tocQ = "";
      state.viewer = false;
      state.viewerPart = "a";
      renderPanel();
    });
    panelEl.querySelectorAll("[data-viewer]").forEach(btn => btn.onclick = () => {
      const v = btn.dataset.viewer;
      if (b.isBase) {
        if (state.viewer && state.viewerPart === v) state.viewer = false;
        else { state.viewer = true; state.viewerPart = v; }
      } else {
        state.viewer = !state.viewer;
      }
      renderPanel();
    });
    function setQ(v, focus) {
      state.tocQ = v;
      if (qInput) qInput.value = v;
      drawList();
      if (focus && qInput) { try { qInput.focus({ preventScroll: true }); qInput.select(); } catch (e) { /* ignore */ } }
    }
    const qInput = panelEl.querySelector("#toc-q");
    qInput.addEventListener("input", () => {
      state.tocQ = qInput.value;
      drawList();
    });
    qInput.addEventListener("keydown", e => {
      if (e.key === "Escape" && qInput.value) { e.preventDefault(); setQ("", true); }
    });
    const clearBtn = panelEl.querySelector("#toc-clear");
    if (clearBtn) clearBtn.onclick = () => setQ("", true);
    if (window.__tocKeyHandler) document.removeEventListener("keydown", window.__tocKeyHandler);
    window.__tocKeyHandler = e => {
      if (e.key !== "/" || e.ctrlKey || e.metaKey || e.altKey) return;
      const t = e.target;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable)) return;
      const inp = panelEl && panelEl.querySelector("#toc-q");
      if (!inp) return;
      e.preventDefault();
      inp.focus();
      inp.select();
    };
    document.addEventListener("keydown", window.__tocKeyHandler);
    const closeBtn = panelEl.querySelector("#pdf-close");
    if (closeBtn) closeBtn.onclick = () => { state.viewer = false; renderPanel(); };
    bindCommon(panelEl);
    drawList();
  }

  /* ---------------- 教材谱系（editions） ---------------- */
  function renderEditions() {
    const ed = D.editions || {};
    panelEl.innerHTML = `
      <p class="source-note"><b>书单来源</b>　${esc(ed.source || "")}</p>
      <section class="block">
        <div class="block-head"><h3>综合类教材</h3><span class="block-sub">按出版年份排列 · 朱印标出本站已录入完整目录的 ${bookOrder().length} 种</span></div>
        <div class="timeline">
          ${(ed.comprehensive || []).map(e => {
            const code = e.companion || (e.in_site ? mainId() : "");
            return `<article class="tl-row ${e.in_site ? "in-site" : ""}">
              <div class="tl-year">${esc(e.year)}</div>
              <div class="tl-card">
                <div class="tl-top">
                  <h4>《${esc(e.name)}》</h4>
                  <span class="tl-author">${esc(e.author || "")}</span>
                  ${!e.in_site && e.tag ? `<span class="tl-tag">${esc(e.tag)}</span>` : ""}
                </div>
                ${e.note ? `<p class="tl-note">${esc(e.note)}</p>` : ""}
                ${e.in_site ? `<div class="tl-inline"><span class="in-site-mark">本站已录完整目录</span>${code ? `<button class="mini-link" data-gotoc="${code}">看该教材目录 →</button>` : ""}</div>` : ""}
              </div>
            </article>`;
          }).join("")}
        </div>
      </section>
      <section class="block">
        <div class="block-head"><h3>专题类著作</h3><span class="block-sub">按传统学术门类与专科方向分组</span></div>
        <div class="mono-grid">
          ${(ed.monograph || []).map(g => `<article class="mono-card">
            <h4>${esc(g.field)}</h4>
            <div class="mono-list">
              ${(g.items || []).map(i => `<div class="mono-row ${i.in_site ? "in-site" : ""}">
                <div><b>《${esc(i.name)}》</b><span>${esc(i.author || "")} · ${esc(i.year || "")}</span></div>
                ${i.in_site ? `<button class="mini-link" data-gotoc="${i.companion || mainId()}">目录 →</button>` : ""}
              </div>`).join("")}
            </div>
          </article>`).join("")}
        </div>
      </section>`;
    bindCommon(panelEl);
  }

  /* ---------------- 异同实录（debates） ---------------- */
  function renderDebates() {
    panelEl.innerHTML = `<div class="debate-list">
      ${(D.debates || []).map(d => `<article class="debate-card" id="debate-${esc(d.id)}">
        <div class="dc-head">
          <div class="dc-tags"><span class="dc-topic">${esc(d.topic || "")}</span>${d.headline ? `<span class="dc-headline">${esc(d.headline)}</span>` : ""}</div>
          <h3>${esc(d.title || "")}</h3>
          ${d.summary ? `<p class="dc-summary">${esc(d.summary)}</p>` : ""}
        </div>
        <div class="dc-items">
          ${(d.items || []).map(it => `<div class="dc-item">
            <div class="dci-left"><b>${esc(it.book || "")}</b>${it.kind ? `<small>${esc(it.kind)}</small>` : ""}</div>
            <div class="dci-right">
              <p class="dci-view">${esc(it.view || "")}</p>
              ${it.quote ? `<blockquote class="mc-quote">${esc(it.quote)}</blockquote>` : ""}
              ${it.locator ? `<div class="dci-loc">${esc(it.locator)}</div>` : ""}
            </div>
          </div>`).join("")}
        </div>
        ${d.proposal ? `<div class="dc-proposal">
          <div class="dcp-label">${esc(d.proposal_label || "改写方案")}</div>
          <p>${esc(d.proposal)}</p>
          ${d.proposal_quote ? `<blockquote class="mc-quote">${esc(d.proposal_quote)}</blockquote>` : ""}
        </div>` : ""}
        ${(d.commentary && d.commentary.length) ? `<ul class="dc-commentary">${d.commentary.map(c => `<li>${esc(c)}</li>`).join("")}</ul>` : ""}
        ${d.source ? `<div class="dc-source">
          <span>来源：${esc(d.source.cite || "")}</span>
          ${d.source.paper !== undefined ? `<a class="mini-link" href="/files/paper/${d.source.paper}" target="_blank" rel="noopener">查看论文原文 PDF ↗</a>` : ""}
        </div>` : ""}
      </article>`).join("")}
    </div>`;
    bindCommon(panelEl);
  }

  /* ---------------- 选书排行（四张从夯到拉榜单 · 点击切换） ---------------- */
  const RANK_DEFS = [
    { id: "beginner", label: "初学首选", sub: "第一次读，先拿这本", cls: "r1" },
    { id: "kaoyan", label: "考研主背", sub: "背诵与答题的底本", cls: "r2" },
    { id: "advanced", label: "进阶拔高", sub: "学有余力再往上走", cls: "r3" },
    { id: "tool", label: "工具查阅", sub: "案头翻查，随用随取", cls: "r4" },
  ];
  const RANK_IDS = RANK_DEFS.map(r => r.id);
  const TIER_DEFS = [
    { id: "hang", label: "夯", tag: "闭眼入 / 第一梯队" },
    { id: "ding", label: "顶", tag: "很好，值得精读" },
    { id: "ren", label: "人上人", tag: "不错，有门槛" },
    { id: "npc", label: "NPC", tag: "中规中矩 / 备查" },
    { id: "la", label: "拉", tag: "先放放 / 慎入" },
  ];
  const TIER_IDS = TIER_DEFS.map(t => t.id);
  const COVER_TONES = [
    ["#7c2a22", "#b0453a"], ["#27415a", "#3f6485"], ["#2f5447", "#4a7765"],
    ["#7a5a20", "#a98238"], ["#4a3356", "#6b4c7d"], ["#6f4227", "#9a5f38"],
    ["#2a5158", "#3f7881"], ["#5e3341", "#854a5c"],
  ];
  const BOOK_COVERS = {
    zhangsanxi: "/static/covers/zhangsanxi.jpg", xiangchu: "/static/covers/xiangchu.jpg", guo: "/static/covers/guo.jpg", zhou: "/static/covers/zhou.jpg",
    sun: "/static/covers/sun.jpg", du: "/static/covers/du.jpg",
    tongqingbing: "/static/covers/tongqingbing.jpg", xinbian: "/static/covers/xinbian.jpg", makesi: "/static/covers/makesi.jpg",
    weilek: "/static/covers/weilek.jpg", yuanli: "/static/covers/yuanli.jpg",
    yefeisheng: "/static/covers/yefeisheng.jpg", dongxiufang: "/static/covers/dongxiufang.jpg", saussure: "/static/covers/saussure.jpg",
    yuanxingpei: "/static/covers/yuanxingpei.jpg", youguoen: "/static/covers/youguoen.jpg", zhangpeihuan: "/static/covers/zhangpeihuan.jpg",
    magongcheng: "/static/covers/magongcheng.jpg", zhudonglin: "/static/covers/zhudonglin.jpg", qianliqun: "/static/covers/qianliqun.jpg",
    hongzicheng: "/static/covers/hongzicheng.jpg", wangli: "/static/covers/wangli.jpg", guoxiliang: "/static/covers/guoxiliang.jpg",
    nanfan: "/static/covers/nanfan.jpg",
    zhangshaokang: "/static/covers/zsk.jpg", wangshang: "/static/covers/wangshang.jpg", wangxia: "/static/covers/wangxia.jpg",
    luoshang: "/static/covers/luoshang.jpg", luoxia: "/static/covers/luoxia.jpg", huanglin: "/static/covers/huanglin.jpg",
    guoshaoyu: "/static/covers/guoshaoyu.jpg",
  };
  let TIER_ST = null, rankTab = "beginner";

  function coverIndex(id) { const i = bookOrder().indexOf(id); return i < 0 ? 0 : i; }
  function bookTone(id) { return COVER_TONES[coverIndex(id) % COVER_TONES.length]; }
  function coverAuthor(a) {
    return String(a || "").split("；")[0].replace(/[（(][^）)]*[）)]/g, "")
      .replace(/\s*(著|主编|合编|编|修订|译|校注).*$/, "").trim();
  }
  function coverTitle(name) {
    const t = String(name || "").replace(/[（(].*$/, "").replace(/〔.*?〕/g, "").trim();
    return t || String(name || "");
  }
  function bookCardHtml(id) {
    const b = bookById(id);
    if (!b) return "";
    const tone = bookTone(id);
    const t = coverTitle(b.name);
    const pub = [b.publisher, b.year].filter(Boolean).join(" · ");
    const au = coverAuthor(b.author);
    const cover = BOOK_COVERS[id];
    const coverStyle = cover ? "" : ` style="--c1:${tone[0]};--c2:${tone[1]}"`;
    return `<div class="bk ${state.picked === id ? "picked" : ""}" data-book="${esc(id)}" draggable="true" role="button" tabindex="0"
        aria-label="${esc(b.short || b.name || "")}" title="${esc(b.book || b.name || "")}${b.publisher ? " · " + esc(b.publisher) : ""}">
      <span class="bk-cover ${cover ? "bk-photo" : ""}"${coverStyle}>
        ${cover
          ? `<img class="bk-img" src="${cover}" alt="${esc(b.name || "")}" loading="lazy" draggable="false">`
          : `<span class="bk-pub">${esc(pub)}</span>
        <b class="bk-title ${t.length > 9 ? "long" : ""}">${esc(t)}</b>
        <span class="bk-auth">${esc(au)}</span>`}
      </span>
      <span class="bk-short">${esc(b.short || "")}</span>
    </div>`;
  }
  function setHint(text) {
    const hint = panelEl && panelEl.querySelector("#tier-pick-hint");
    if (hint) hint.textContent = text || "";
  }
  function rankDef(id) { return RANK_DEFS.find(r => r.id === id) || RANK_DEFS[0]; }

  /* 状态：每个榜各自一张五档表 { tabs: { beginner: {hang..la, pool}, kaoyan: ... } } */
  function boardStoreKey() { return "jigu.tierboard." + (D.course_id || "gudwen"); }
  function freshBoard() { const o = {}; TIER_IDS.forEach(k => { o[k] = []; }); o.pool = bookOrder(); return o; }
  function freshBoards() { const o = {}; RANK_IDS.forEach(k => { o[k] = freshBoard(); }); return o; }
  function sanitizeBoard(raw) {
    const all = bookOrder();
    const out = {}; TIER_IDS.forEach(k => { out[k] = []; });
    const seen = {};
    TIER_IDS.forEach(k => (raw && Array.isArray(raw[k]) ? raw[k] : []).forEach(id => {
      if (all.indexOf(id) >= 0 && !seen[id]) { seen[id] = 1; out[k].push(id); }
    }));
    out.pool = all.filter(id => !seen[id]);
    return out;
  }
  function loadBoards() {
    const out = freshBoards();
    try {
      const raw = JSON.parse(localStorage.getItem(boardStoreKey()) || "null");
      if (!raw || typeof raw !== "object") return out;
      RANK_IDS.forEach(k => { if (raw[k] && typeof raw[k] === "object") out[k] = sanitizeBoard(raw[k]); });
    } catch (e) {}
    return out;
  }
  function boardsState() {
    if (!TIER_ST || TIER_ST.course !== D.course_id) TIER_ST = { course: D.course_id, data: loadBoards() };
    return TIER_ST.data;
  }
  function saveBoards() {
    try {
      const st = boardsState();
      const empty = RANK_IDS.every(k => TIER_IDS.every(t => !(st[k][t] || []).length));
      if (empty) localStorage.removeItem(boardStoreKey());
      else localStorage.setItem(boardStoreKey(), JSON.stringify(st));
    } catch (e) {}
  }
  function curBoard() {
    const st = boardsState();
    if (RANK_IDS.indexOf(rankTab) < 0) rankTab = "beginner";
    return st[rankTab];
  }
  function moveInBoard(id, to) {
    if (TIER_IDS.indexOf(to) < 0 && to !== "pool") return;
    const b = curBoard();
    TIER_IDS.forEach(k => { b[k] = b[k].filter(x => x !== id); });
    b.pool = b.pool.filter(x => x !== id);
    b[to].push(id);
    saveBoards();
  }

  function paintLadder() {
    const body = panelEl && panelEl.querySelector("#tier-body");
    if (!body) return;
    const st = boardsState();
    if (RANK_IDS.indexOf(rankTab) < 0) rankTab = "beginner";
    const total = bookOrder().length;
    body.querySelectorAll(".rank-tab").forEach(tab => {
      const k = tab.dataset.rank;
      tab.classList.toggle("active", k === rankTab);
      tab.setAttribute("aria-selected", k === rankTab ? "true" : "false");
      const cnt = tab.querySelector("[data-rank-count]");
      const placed = total - ((st[k] && st[k].pool) ? st[k].pool.length : total);
      if (cnt) cnt.textContent = placed ? `${placed} 本` : "";
    });
    const ladder = body.querySelector(".tier-classic");
    if (ladder) ladder.dataset.rank = rankTab;
    const b = curBoard();
    TIER_DEFS.forEach(t => {
      const drop = body.querySelector(`.cl-drop[data-tier="${t.id}"]`);
      if (!drop) return;
      const ids = b[t.id] || [];
      drop.innerHTML = ids.length ? ids.map(id => bookCardHtml(id)).join("")
        : `<span class="cl-empty">把书影拖到这一档，或先点书影再点这里</span>`;
      const cnt = body.querySelector(`[data-cl-count="${t.id}"]`);
      if (cnt) cnt.textContent = ids.length ? `${ids.length} 本` : "";
    });
    const pool = body.querySelector(".cl-pool-drop");
    if (pool) pool.innerHTML = (b.pool || []).map(id => bookCardHtml(id)).join("");
    const pc = body.querySelector("#cl-pool-count");
    if (pc) pc.textContent = `还剩 ${(b.pool || []).length} 本待排`;
    setHint(state.picked ? `已选「${(bookById(state.picked) || {}).short || ""}」—— 点某一档放进/移动；点「待排书影」放回待排（再点一次书影取消）` : "");
  }

  function bindTier(body) {
    let dragId = "";
    const clear = () => { body.querySelectorAll(".tier-row.drag-over,.cl-pool.drag-over").forEach(x => x.classList.remove("drag-over")); };
    body.onclick = (e) => {
      const tab = e.target.closest(".rank-tab");
      if (tab) {
        if (rankTab !== tab.dataset.rank) { rankTab = tab.dataset.rank; state.picked = ""; paintLadder(); }
        return;
      }
      const el = e.target.closest(".bk");
      if (el) {
        const id = el.dataset.book;
        state.picked = state.picked === id ? "" : id;
        paintLadder();
        return;
      }
      const row = e.target.closest(".tier-row");
      if (row && state.picked) { moveInBoard(state.picked, row.dataset.tier); state.picked = ""; paintLadder(); return; }
      const pool = e.target.closest(".cl-pool");
      if (pool && state.picked && curBoard().pool.indexOf(state.picked) < 0) {
        moveInBoard(state.picked, "pool"); state.picked = ""; paintLadder();
      }
    };
    body.onkeydown = (e) => {
      if ((e.key === "Enter" || e.key === " ") && e.target.classList && e.target.classList.contains("bk")) { e.preventDefault(); e.target.click(); }
    };
    body.ondragstart = (e) => {
      const el = e.target.closest && e.target.closest(".bk");
      if (!el || !el.dataset.book) return;
      dragId = el.dataset.book;
      try { e.dataTransfer.setData("text/plain", dragId); e.dataTransfer.effectAllowed = "move"; } catch (err) {}
      el.classList.add("dragging");
      state.picked = "";
    };
    body.ondragend = () => {
      body.querySelectorAll(".dragging").forEach(x => x.classList.remove("dragging"));
      clear(); dragId = "";
    };
    body.ondragover = (e) => {
      const row = e.target.closest && e.target.closest(".tier-row");
      const pool = e.target.closest && e.target.closest(".cl-pool");
      if (!row && !pool) return;
      e.preventDefault();
      try { e.dataTransfer.dropEffect = "move"; } catch (err) {}
      clear();
      if (row) row.classList.add("drag-over"); else pool.classList.add("drag-over");
    };
    body.ondrop = (e) => {
      let id = dragId;
      try { id = e.dataTransfer.getData("text/plain") || dragId; } catch (err) {}
      if (!id) return;
      const row = e.target.closest && e.target.closest(".tier-row");
      const pool = e.target.closest && e.target.closest(".cl-pool");
      if (row) { e.preventDefault(); moveInBoard(id, row.dataset.tier); clear(); paintLadder(); return; }
      if (pool) { e.preventDefault(); moveInBoard(id, "pool"); clear(); paintLadder(); }
    };
  }

  function tierCopyText() {
    const st = boardsState();
    const lines = [`【${D.title || ""} · 教材选书排行（四榜 · 从夯到拉）】`];
    RANK_DEFS.forEach(r => {
      const b = st[r.id] || {};
      const parts = TIER_DEFS.map(t => {
        const arr = (b[t.id] || []).map(id => (bookById(id) || {}).short || id);
        return `${t.label}：${arr.length ? arr.join("、") : "—"}`;
      });
      lines.push(`${r.label}榜｜${parts.join(" ｜ ")}`);
    });
    return lines.join("\n");
  }
  function fallbackCopy(text, done) {
    const ta = document.createElement("textarea");
    ta.value = text; ta.style.position = "fixed"; ta.style.opacity = "0";
    document.body.appendChild(ta); ta.select();
    try { document.execCommand("copy"); done(); } catch (e) { App.toast("复制失败，请手动选择文本", "err"); }
    ta.remove();
  }
  function copyTier() {
    const text = tierCopyText();
    const done = () => App.toast("排行文本已复制", "ok");
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done, () => fallbackCopy(text, done));
    } else fallbackCopy(text, done);
  }

  function renderTier() {
    TIER_ST = null;
    state.picked = ""; rankTab = "beginner";
    const st = boardsState();
    panelEl.innerHTML = `
      <section class="tier-wrap">
        <div class="tier-head">
          <div>
            <h3 class="tier-title">四个榜，各排各的从夯到拉</h3>
            <p class="tier-tip"><b>点榜名切换</b>：<b>初学首选榜</b>（第一次读拿这本）、<b>考研主背榜</b>（背诵答题的底本）、<b>进阶拔高榜</b>（学有余力往上走）、<b>工具查阅榜</b>（案头翻查，随用随取）。每个榜里各有一张 <b>夯／顶／人上人／NPC／拉</b> 五档表：把「待排书影」拖进档位（手机/触屏：先点书影，再点档名），想换档直接拖过去或点过去，点待排区可放回待排。四个榜互不影响，各存各的。</p>
            <p class="tier-live" id="tier-pick-hint"></p>
          </div>
          <div class="tier-acts">
            <button class="btn ghost small" id="tier-reset" type="button">重置本榜</button>
            <button class="btn small" id="tier-copy" type="button">复制我的排行</button>
          </div>
        </div>
        <div id="tier-body">
        <div class="rank-tabs" role="tablist" aria-label="选书排行榜">
          ${RANK_DEFS.map(r => `<button class="rank-tab ${r.cls} ${r.id === rankTab ? "active" : ""}" type="button" role="tab" aria-selected="${r.id === rankTab}" data-rank="${r.id}">
            <span class="rank-crown">榜</span>
            <span class="rank-tb-t"><b>${r.label}榜</b><small>${r.sub}</small></span>
            <i class="rk-count" data-rank-count="${r.id}">${(st[r.id] && st[r.id].pool && st[r.id].pool.length < bookOrder().length) ? (bookOrder().length - st[r.id].pool.length) + " 本" : ""}</i>
          </button>`).join("")}
        </div>
          <div class="tier-classic" data-rank="${rankTab}">
            <div class="tier-rows">${TIER_DEFS.map((t, i) => `<div class="tier-row t${i + 1}" data-tier="${t.id}">
                <div class="tier-label"><b>${t.label}</b><small>${t.tag}</small><span class="tl-count" data-cl-count="${t.id}"></span></div>
                <div class="tier-drop cl-drop" data-tier="${t.id}"></div>
              </div>`).join("")}</div>
            <aside class="tier-pool cl-pool">
              <div class="pool-head"><h3>待排书影</h3><span class="block-sub" id="cl-pool-count"></span></div>
              <p class="pool-tip">拖到左侧对应档位（或先点书影、再点档名）</p>
              <div class="pool-drop cl-pool-drop"></div>
            </aside>
          </div>
        </div>
        <p class="tier-foot">提示：书目人人平等，没有哪本是标准答案——每张榜都是你自己的读法；排行只存在本机浏览器里，点「重置本榜」清空当前榜。</p>
      </section>`;
    const body = panelEl.querySelector("#tier-body");
    bindTier(body);
    paintLadder();
    panelEl.onclick = (e) => {
      if (e.target.closest("#tier-reset")) {
        const r = rankDef(rankTab);
        App.confirm(`确定重置「${r.label}榜」的夯到拉排行？该榜五档会清空，其他榜不受影响。`, () => {
          try { boardsState()[rankTab] = freshBoard(); saveBoards(); } catch (err) {}
          state.picked = "";
          paintLadder();
          App.toast("已重置本榜", "ok");
        });
        return;
      }
      if (e.target.closest("#tier-copy")) copyTier();
    };
  }

  /* ---------------- 公共点击绑定 ---------------- */
  function bindCommon(scope) {
    scope.querySelectorAll("[data-gotoc]").forEach(b => b.onclick = () => gotoToc(b.dataset.gotoc, b.dataset.q || ""));
    scope.querySelectorAll("[data-debate]").forEach(b => b.onclick = () => gotoDebate(b.dataset.debate));
  }

  /* ---------------- 面板路由 ---------------- */
  function renderPanel() {
    if (!panelEl) return;
    panelEl.onclick = null;
    panelEl.onkeydown = null;
    panelEl.ondragstart = null;
    panelEl.ondragend = null;
    panelEl.ondragover = null;
    panelEl.ondrop = null;
    if (state.tab === "compare") renderCompare();
    else if (state.tab === "toc") renderToc();
    else if (state.tab === "tier") renderTier();
    else if (state.tab === "editions") renderEditions();
    else if (state.tab === "debates") renderDebates();
    else renderUnits();
  }

  function applyDeep(deep) {
    if (!deep) return;
    if (!D || !panelEl) { pendingDeep = deep; return; }
    if (deep.course && deep.course !== (D.course_id || "")) {
      loadCourse(deep.course).then(() => {
        if (deep.tab) state.tab = deep.tab;
        if (deep.unit) state.unit = deep.unit;
        if (deep.tab === "toc" && deep.book) state.tocBook = deep.book;
        if (deep.tab === "toc") { state.tocQ = deep.q || ""; state.viewer = false; }
        syncTabs();
        renderPanel();
        scrollToPanel();
      });
      return;
    }
    if (deep.tab) state.tab = deep.tab;
    if (deep.unit) { state.unit = deep.unit; if (!deep.tab) state.tab = "units"; }
    if (deep.tab === "toc") {
      if (deep.book) state.tocBook = deep.book;
      state.tocQ = deep.q || "";
      state.viewer = false;
      if (!deep.book && state.tocBook === mainId()) state.viewerPart = "a";
    } else if (deep.tab === "debates" && deep.debate) {
      state.tab = "debates";
    }
    syncTabs();
    renderPanel();
    scrollToPanel();
  }

  function resetForCourse(cid) {
    state.tab = "units";
    state.unit = "";
    state.tocBook = "";
    state.tocQ = "";
    state.viewer = false;
    state.viewerPart = "a";
    state.picked = "";
    state.picks = null;
    TIER_ST = null; rankTab = "beginner";
    if (!D) return;
    const first = D.units[0] || {};
    state.unit = first.id || "";
    state.tocBook = mainId();
    ensurePicks(true);
  }

  async function loadCourse(cid) {
    const payload = await App.api("/api/textbook?course=" + encodeURIComponent(cid || ""));
    D = payload.data;
    D.course_id = payload.course;
    NOTES = payload.notes || [];
    if (payload.courses) COURSES = payload.courses;
    META = payload.meta || {}
    App.state.course = payload.course;
    App.state.courses = COURSES;
    resetForCourse(payload.course);
  }

  function courseTabsHtml(cur) {
    return `<div class="course-tabs" role="tablist" aria-label="课程切换">
      <span class="ct-label" aria-hidden="true">课程</span>
      ${COURSES.map(c => `<button class="course-tab ${c.id === cur ? "active" : ""}" type="button" role="tab" aria-selected="${c.id === cur}" data-course="${esc(c.id)}">
        <b>${esc(c.name)}</b><small>${(c.stats && c.stats.full_toc_books) || 0} 种教材</small></button>`).join("")}
    </div>`;
  }

  App.views.compare = {
    title: "对照",
    async render(root) {
      let payload;
      try {
        payload = await App.api("/api/textbook?course=" + encodeURIComponent(App.state.course || ""));
      } catch (e) {
        root.innerHTML = `<div class="fatal"><h2>教材数据加载失败</h2><p>${esc(e.message)}</p></div>`;
        return;
      }
      D = payload.data;
      D.course_id = payload.course;
      NOTES = payload.notes || [];
      COURSES = payload.courses || [];
      META = payload.meta || {};
      App.state.course = payload.course;
      App.state.courses = COURSES;

      const deep = pendingDeep || App.pendingCompare || null;
      pendingDeep = null;
      App.pendingCompare = null;
      resetForCourse(payload.course);
      if (deep) {
        if (deep.course && deep.course !== D.course_id) {
          await loadCourse(deep.course);
        }
        if (deep.tab) state.tab = deep.tab;
        if (deep.unit) state.unit = deep.unit;
        if (deep.tab === "units" && deep.unit) state.tab = "units";
        if (deep.tab === "toc" && deep.book) state.tocBook = deep.book;
        if (deep.tab === "toc") { state.tocQ = deep.q || ""; state.viewer = false; }
      }
      if (!D.units.some(u => u.id === state.unit)) state.unit = (D.units[0] || {}).id || "";
      if (!bookById(state.tocBook)) state.tocBook = mainId();
      if (state.tab === "debates" && !(D.debates || []).length) state.tab = "units";

      const st = D.stats || {};
      const books = bookOrder().length;
      const lede = (META.ui && META.ui.lede) || "";
      wrapEl = document.createElement("div");
      wrapEl.className = "view compare-view";
      wrapEl.innerHTML = `
        <header class="view-head">
          <div class="kicker"><span>${esc(D.title || "")}</span><i></i>教材结构对照</div>
          <div class="vh-row">
            <h1>${books} 种教材，一张结构地图</h1>
            <div class="stat-strip">
              <div class="stat"><b>${st.full_toc_books || books}</b><span>教材全目录</span></div>
              <div class="stat"><b>${st.units || D.units.length}</b><span>知识单元</span></div>
              <div class="stat"><b>${books}</b><span>可选教材</span></div>
              ${(st.debates || (D.debates || []).length) ? `<div class="stat"><b>${st.debates || (D.debates || []).length}</b><span>组异同实录</span></div>` : ""}
            </div>
          </div>
          <p class="lede">${esc(lede)}</p>
        </header>
        ${courseTabsHtml(D.course_id)}
        <div class="subnav" role="tablist" aria-label="对照子页">
          ${tabsDef().map((t, i) => `<button class="subnav-btn ${state.tab === t.id ? "active" : ""}" role="tab" type="button" data-tab="${t.id}">
            <span class="sn-num">${String(i + 1).padStart(2, "0")}</span><b>${t.label}</b><small>${t.hint}</small>
          </button>`).join("")}
        </div>
        <div class="tb-panel" id="tb-panel"></div>`;
      root.appendChild(wrapEl);
      panelEl = wrapEl.querySelector("#tb-panel");

      wrapEl.querySelectorAll("[data-course]").forEach(btn => btn.onclick = async () => {
        const cid = btn.dataset.course;
        if (cid === D.course_id) return;
        try {
          await loadCourse(cid);
          App.route();
        } catch (e) { App.toast("切换课程失败：" + e.message, "err"); }
      });

      wrapEl.querySelectorAll(".subnav-btn").forEach(b => b.onclick = () => {
        if (state.tab === b.dataset.tab) return;
        state.tab = b.dataset.tab;
        syncTabs();
        renderPanel();
        scrollToPanel();
      });

      syncTabs();
      renderPanel();
    },
    applyDeep,
  };
})();
