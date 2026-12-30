/* core.js —— 文衡 · 多课程教材对照与问学：路由、接口、弹窗与设置 */
(function () {
  const App = window.App = {
    views: {},
    state: { meta: null, settings: null, title: "" },
    pendingCompare: null,
    onSettingsChanged: null,
  };

  App.esc = function (s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  };

  App.fmt = function (n) {
    return Number(n || 0).toLocaleString("zh-CN");
  };

  App.api = async function (path, opts) {
    if (window.__JIGU_STATIC__ && window.JiguStatic) return window.JiguStatic.api(path, opts);
    const o = opts || {};
    const init = { method: o.method || "GET", headers: {} };
    if (o.body !== undefined) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(o.body);
    }
    const resp = await fetch(path, init);
    let data = null;
    try { data = await resp.json(); } catch (e) { data = null; }
    if (!resp.ok) {
      throw new Error((data && data.error) || ("请求失败（HTTP " + resp.status + "）"));
    }
    return data;
  };

  App.toast = function (msg, kind) {
    let host = document.querySelector(".toast-host");
    if (!host) {
      host = document.createElement("div");
      host.className = "toast-host";
      document.body.appendChild(host);
    }
    const el = document.createElement("div");
    el.className = "toast " + (kind || "");
    el.textContent = msg;
    host.appendChild(el);
    setTimeout(() => { el.classList.add("out"); setTimeout(() => el.remove(), 260); }, 2400);
  };

  /* ---------------- 弹窗 ---------------- */
  App.modal = function (opts) {
    const root = document.getElementById("modal-root");
    const prevFocus = document.activeElement;
    const wrap = document.createElement("div");
    wrap.className = "modal-mask";
    wrap.innerHTML = `
      <div class="modal ${opts.wide ? "wide" : ""}" role="dialog" aria-modal="true">
        <div class="modal-head">
          <h3>${App.esc(opts.title || "")}</h3>
          <button class="modal-x" type="button" aria-label="关闭">×</button>
        </div>
        <div class="modal-body">${opts.html || ""}</div>
        ${opts.footer ? `<div class="modal-foot">${opts.footer}</div>` : ""}
      </div>`;
    root.appendChild(wrap);
    const close = () => {
      wrap.remove();
      document.removeEventListener("keydown", onKey);
      if (prevFocus && document.contains(prevFocus) && prevFocus.focus) {
        try { prevFocus.focus({ preventScroll: true }); } catch (e) { /* ignore */ }
      }
    };
    const focusables = () => Array.from(wrap.querySelectorAll(
      'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
    )).filter(el => el.offsetParent !== null);
    const onKey = e => {
      if (e.key === "Escape") { close(); return; }
      if (e.key === "Tab") {
        const f = focusables();
        if (!f.length) return;
        const first = f[0], last = f[f.length - 1];
        if (e.shiftKey && (document.activeElement === first || !wrap.contains(document.activeElement))) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && (document.activeElement === last || !wrap.contains(document.activeElement))) { e.preventDefault(); first.focus(); }
      }
    };
    document.addEventListener("keydown", onKey);
    wrap.addEventListener("click", e => { if (e.target === wrap) close(); });
    wrap.querySelector(".modal-x").onclick = close;
    requestAnimationFrame(() => {
      const f = wrap.querySelector(".modal-body input:not([type=hidden]):not([disabled]), .modal-body textarea, .modal-body select")
        || wrap.querySelector(".modal-foot .btn.primary, .modal-foot .btn.danger") || wrap.querySelector(".modal-x");
      if (f) { try { f.focus({ preventScroll: true }); } catch (e) { /* ignore */ } }
    });
    return { el: wrap, close, body: wrap.querySelector(".modal-body"), foot: wrap.querySelector(".modal-foot") };
  };

  App.confirm = function (message, onYes) {
    const m = App.modal({
      title: "请确认",
      html: `<p class="confirm-text">${App.esc(message)}</p>`,
      footer: `<button class="btn ghost" data-act="no">取消</button><button class="btn danger" data-act="yes">确定</button>`,
    });
    m.foot.querySelector('[data-act="no"]').onclick = m.close;
    m.foot.querySelector('[data-act="yes"]').onclick = () => { m.close(); onYes(); };
  };

  /* ---------------- 设置 ---------------- */
  App.refreshSettingsUI = function () {
    const s = App.state.settings || {};
    const pill = document.getElementById("model-pill");
    const label = document.getElementById("model-label");
    const dot = document.getElementById("model-dot");
    if (!pill) return;
    if (s.has_spark) {
      label.textContent = "星火 · " + (s.spark_model || "已连接");
      dot.classList.add("on");
      pill.classList.remove("local");
    } else {
      label.textContent = "本地检索模式";
      dot.classList.remove("on");
      pill.classList.add("local");
    }
  };

  App.openSettings = async function () {
    if (window.__JIGU_STATIC__) {
      const sm = App.modal({
        title: "接口设置",
        html: `<div class="settings-status">
          <span class="status-dot"></span>
          <div>
            <b>${window.__JIGU_WORKER_URL__ ? "GitHub Pages 静态版 · 星火已启用" : "GitHub Pages 静态演示版"}</b>
            <p>${window.__JIGU_WORKER_URL__
              ? "问学先在浏览器内检索本地知识库，再把命中材料发给 Cloudflare Worker 调用星火生成回答；密钥保存在 Worker 环境变量中，不写入前端页面。原书 PDF 翻阅仅在本机运行 <code>python3 server.py</code> 时提供。"
              : "本站为纯静态部署：问答由浏览器内本地检索整理并附出处；星火大模型生成式问答、原书 PDF 翻阅仅在本机运行 <code>python3 server.py</code> 时提供，密钥不会写入前端页面。"}</p>
          </div>
        </div>`,
        footer: `<button class="btn ghost" data-act="close">关闭</button>`,
      });
      sm.foot.querySelector('[data-act="close"]').onclick = sm.close;
      return;
    }
    let s = App.state.settings;
    try { s = await App.api("/api/settings"); App.state.settings = s; } catch (e) { /* 保留已有状态 */ }
    s = s || { has_spark: false, spark_model: "4.0Ultra", models: ["4.0Ultra", "3.5Max", "3.0", "generalv3.5", "lite"] };
    const models = s.models || ["4.0Ultra", "3.5Max", "3.0", "generalv3.5", "lite"];
    const opts = models.map(m => `<option value="${App.esc(m)}" ${m === s.spark_model ? "selected" : ""}>${App.esc(m)}</option>`).join("");
    const m = App.modal({
      title: "接口设置 · 星火大模型",
      html: `
        <div class="settings-status ${s.has_spark ? "on" : ""}">
          <span class="status-dot"></span>
          <div>
            <b>${s.has_spark ? "星火大模型已配置" : "当前为本地检索摘要模式"}</b>
            <p>${s.has_spark
              ? "提问时先检索本地知识库，再把命中材料交给星火生成综述式回答，出处照常保留。"
              : "未配置密钥时，回答由本地检索命中的原文片段整理而成，附出处与相关度；配置后自动切换为生成式 RAG。"}</p>
          </div>
        </div>
        <label class="field">
          <span>API Password</span>
          <input type="password" id="st-pwd" autocomplete="off" placeholder="${s.has_spark ? "已保存，留空表示不修改" : "填入讯飞开放平台星火 API Password"}">
        </label>
        <label class="field">
          <span>模型</span>
          <select id="st-model">${opts}</select>
        </label>
        <p class="fine">密钥仅保存在本机 <code>data/settings.json</code>，不写入前端代码，也不上传到其他服务。也可通过环境变量 <code>SPARK_PASSWORD</code> 提供。接口走星火 OpenAI 兼容 HTTP 端点。</p>`,
      footer: `${s.has_spark ? '<button class="btn ghost danger-text" data-act="clear">清除密钥</button>' : ""}
        <button class="btn ghost" data-act="cancel">取消</button>
        <button class="btn primary" data-act="save">保存设置</button>`,
    });
    m.foot.querySelector('[data-act="cancel"]').onclick = m.close;
    const clearBtn = m.foot.querySelector('[data-act="clear"]');
    if (clearBtn) clearBtn.onclick = async () => {
      try {
        const res = await App.api("/api/settings", { method: "POST", body: { clear: true } });
        App.state.settings = res;
        if (App.state.meta) App.state.meta.settings = res;
        App.refreshSettingsUI();
        if (App.onSettingsChanged) App.onSettingsChanged(res);
        m.close();
        App.toast("已清除密钥，切回本地检索模式", "ok");
      } catch (e) { App.toast("操作失败：" + e.message, "err"); }
    };
    m.foot.querySelector('[data-act="save"]').onclick = async () => {
      const pwd = m.el.querySelector("#st-pwd").value.trim();
      const model = m.el.querySelector("#st-model").value;
      const body = { spark_model: model };
      if (pwd) body.spark_password = pwd;
      try {
        const res = await App.api("/api/settings", { method: "POST", body });
        App.state.settings = res;
        if (App.state.meta) App.state.meta.settings = res;
        App.refreshSettingsUI();
        if (App.onSettingsChanged) App.onSettingsChanged(res);
        m.close();
        App.toast(res.has_spark ? "已保存，星火大模型已启用" : "已保存", "ok");
      } catch (e) { App.toast("保存失败：" + e.message, "err"); }
    };
  };

  /* ---------------- 跨视图跳转：从问答出处跳到教材对照 ---------------- */
  App.openTextbook = function (deep) {
    App.pendingCompare = deep || {};
    if (location.hash === "#/compare" || location.hash === "#/compare/") {
      if (App.views.compare && App.views.compare.applyDeep) App.views.compare.applyDeep(deep || {});
    } else {
      location.hash = "#/compare";
    }
  };

  /* ---------------- 路由 ---------------- */
  App.route = function () {
    const raw = (location.hash || "#/ask").replace(/^#\/?/, "").split("?")[0];
    const name = raw === "compare" || raw === "textbook" ? "compare" : (raw === "quiz" ? "quiz" : "ask");
    document.querySelectorAll(".rail-link").forEach(a => {
      a.classList.toggle("active", a.dataset.nav === name);
    });
    const view = App.views[name] || App.views.ask;
    const main = document.getElementById("main");
    if (!main) return;
    const quizPanel = document.getElementById("quiz-embed");
    if (name === "quiz" && quizPanel) {
      const frame = document.getElementById("quiz-frame");
      if (frame && !frame.getAttribute("src")) {
        const src = frame.getAttribute("data-src") || "quiz.html";
        frame.setAttribute("src", src);
      }
      main.style.display = "none";
      quizPanel.hidden = false;
      document.body.classList.add("in-quiz-route");
      window.scrollTo(0, 0);
      document.title = "刷题 · 文衡";
      if (App.updateToTop) App.updateToTop();
      return;
    }
    if (quizPanel) quizPanel.hidden = true;
    document.body.classList.remove("in-quiz-route");
    main.style.display = "";
    main.innerHTML = "";
    const host = document.createElement("div");
    host.className = "route-host";
    main.appendChild(host);
    window.scrollTo(0, 0);
    document.title = view.title + " · 文衡";
    if (App.updateToTop) App.updateToTop();
    Promise.resolve(view.render(host)).catch(err => {
      host.innerHTML = `<div class="fatal"><h2>页面加载失败</h2><p>${App.esc(err.message || String(err))}</p></div>`;
    });
  };

  App.updateToTop = function () {
    const btn = document.getElementById("to-top");
    if (!btn) return;
    const hideForChat = !!document.querySelector(".chat-shell.has-chat");
    btn.classList.toggle("show", window.scrollY > 520 && !hideForChat);
  };

  App.start = async function () {
    try {
      const meta = await App.api("/api/meta");
      App.state.meta = meta;
      App.state.settings = meta.settings || {};
    } catch (e) {
      App.state.settings = App.state.settings || { has_spark: false };
    }
    App.refreshSettingsUI();
    document.getElementById("btn-settings").onclick = App.openSettings;
    document.getElementById("model-pill").onclick = App.openSettings;
    const toTop = document.getElementById("to-top");
    if (toTop) {
      toTop.addEventListener("click", () => window.scrollTo({ top: 0, behavior: "smooth" }));
      let ticking = false;
      window.addEventListener("scroll", () => {
        if (ticking) return;
        ticking = true;
        requestAnimationFrame(() => { ticking = false; App.updateToTop(); });
      }, { passive: true });
    }
    window.addEventListener("hashchange", App.route);
    App.route();
  };

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", App.start);
  else App.start();
})();
