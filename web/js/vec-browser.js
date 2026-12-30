/* vec-browser.js —— 公网静态版浏览器内 bge-small-zh 语义向量检索（bge 512 维嵌入 + 余弦相似度）
   与 server.py 配套的 vec_tokenizer.py / vec_query_worker.py 严格同构：
   1) 同一套中文 WordPiece 分词；2) 同一模型文件（CLS 池化 + L2 归一化，不加查询前缀）；
   3) 同一校准加权融合公式（关键词 0.6 + 向量 0.4）。仅在用户进入「问学」页时后台懒加载。 */
(function () {
  const V = window.JiguVec = {};
  const CLS_ID = 101, SEP_ID = 102, UNK_ID = 100, MAX_LEN = 256;
  let vocab = null;          // Map<string, id>
  let sess = null;           // onnxruntime-web InferenceSession
  let mat = null;            // Float32Array，L2 归一化后的语料向量矩阵
  let dim = 512, N = 0;
  let state = "idle";        // idle | loading | ready | error
  let stateMsg = "";
  let ensurePromise = null;
  const listeners = [];

  function baseUrl(rel) {
    // 页面位于 /jigu/ 根路径，用 origin + pathname 去掉文件名得到目录前缀，避免 hash 干扰
    const b = document.baseURI || location.href.split("#")[0];
    const u = new URL(b);
    if (!u.pathname.endsWith("/")) u.pathname += "/";
    return new URL(rel, u.href).href;
  }

  V.getState = function () {
    return { state, message: stateMsg, count: N, dim };
  };
  V.onState = function (fn) { listeners.push(fn); fn(V.getState()); };
  function setState(s, msg) {
    state = s; stateMsg = msg || "";
    listeners.forEach(fn => { try { fn(V.getState()); } catch (e) { /* ignore */ } });
  }

  /* ---------------- 中文 WordPiece 分词（与 Python vec_tokenizer.py 逐行一致） ---------------- */
  const RE_CTRL = /\p{C}/u;
  const RE_ZS = /\p{Zs}/u;
  const RE_PUN = /\p{P}/u;

  function isCjk(code) {
    return (code >= 0x4E00 && code <= 0x9FFF) || (code >= 0x3400 && code <= 0x4DBF) ||
           (code >= 0xF900 && code <= 0xFAFF) || (code >= 0x20000 && code <= 0x2FA1F);
  }
  function isAsciiPunc(code) {
    return (code >= 33 && code <= 47) || (code >= 58 && code <= 64) ||
           (code >= 91 && code <= 96) || (code >= 123 && code <= 126);
  }
  function basicTokens(text) {
    let out = "";
    const low = String(text || "").toLowerCase();
    for (const ch of low) {
      const code = ch.codePointAt(0);
      if (ch === "\t" || ch === "\n" || ch === "\r") { out += " "; continue; }
      if (code === 0 || code === 0xFFFD || RE_CTRL.test(ch)) continue;
      if (ch === " " || RE_ZS.test(ch)) out += " ";
      else if (isCjk(code) || isAsciiPunc(code) || RE_PUN.test(ch)) out += " " + ch + " ";
      else out += ch;
    }
    return out.trim().split(/\s+/).filter(Boolean);
  }
  function wordPiece(word) {
    if (word.length > 100) return [UNK_ID];
    const ids = [];
    let start = 0;
    while (start < word.length) {
      let end = word.length, cur = null;
      while (start < end) {
        let sub = word.slice(start, end);
        if (start > 0) sub = "##" + sub;
        const id = vocab.get(sub);
        if (id !== undefined) { cur = id; break; }
        end -= 1;
      }
      if (cur === null) return [UNK_ID];
      ids.push(cur);
      start = end;
    }
    return ids;
  }
  V.tokenize = function (text, maxLen) {
    const ml = maxLen || MAX_LEN;
    const pieces = [];
    for (const w of basicTokens(text)) {
      const ws = wordPiece(w);
      for (const id of ws) pieces.push(id);
    }
    const cut = pieces.slice(0, Math.max(8, ml - 2));
    return [CLS_ID].concat(cut, [SEP_ID]);
  };

  function loadScript(src) {
    return new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = src; s.async = true;
      s.onload = () => resolve();
      s.onerror = () => reject(new Error("加载向量运行库失败：" + src));
      document.head.appendChild(s);
    });
  }

  async function fetchBuf(url, onPct) {
    const resp = await fetch(url);
    if (!resp.ok) throw new Error("HTTP " + resp.status + " " + url);
    const total = Number(resp.headers.get("content-length") || 0);
    if (!total || !resp.body) return await resp.arrayBuffer();
    const reader = resp.body.getReader();
    const parts = []; let got = 0;
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      parts.push(value); got += value.length;
      if (onPct) onPct(Math.min(99, Math.round(got * 100 / total)));
    }
    const out = new Uint8Array(got);
    let off = 0;
    for (const p of parts) { out.set(p, off); off += p.length; }
    return out.buffer;
  }

  V.ensure = function () {
    if (ensurePromise) return ensurePromise;
    ensurePromise = (async () => {
      setState("loading", "正在加载词表与向量索引…");
      const vocabP = fetch(baseUrl("vendor/bge/vocab.txt")).then(r => {
        if (!r.ok) throw new Error("词表读取失败 HTTP " + r.status);
        return r.text();
      }).then(txt => {
        const m = new Map();
        txt.split("\n").forEach((line, i) => {
          const tok = line.replace(/\r$/, "");
          if (!m.has(tok)) m.set(tok, i);
        });
        vocab = m;
      });
      const matP = fetchBuf(baseUrl("api/qa_vec.f32")).then(buf => {
        mat = new Float32Array(buf);
        N = mat.length / 512;
      });
      await Promise.all([vocabP, matP]);
      setState("loading", "正在加载语义嵌入模型（约 23MB，首次后走缓存）… 0%");
      if (!window.ort) {
        await loadScript(baseUrl("vendor/ort/ort.min.js"));
      }
      const ort = window.ort;
      ort.env.wasm.numThreads = 1;   // GitHub Pages 无 COOP/COEP，必须单线程，避免 SharedArrayBuffer 报错
      ort.env.wasm.wasmPaths = baseUrl("vendor/ort/");
      const modelBuf = await fetchBuf(baseUrl("vendor/bge/model_quantized.onnx"), pct => {
        setState("loading", `正在加载语义嵌入模型… ${pct}%`);
      });
      setState("loading", "正在初始化语义向量模型…");
      sess = await ort.InferenceSession.create(new Uint8Array(modelBuf), {
        executionProviders: ["wasm"],
        graphOptimizationLevel: "all",
      });
      // 预热一次
      await embed("预热");
      setState("ready", `语义向量就绪 · ${dim} 维`);
      return true;
    })().catch(e => {
      state = "error";
      stateMsg = "语义向量暂不可用（已用关键词检索）";
      console.warn("[jigu-vec]", e);
      ensurePromise = null;  // 允许下次重试
      return false;
    });
    return ensurePromise;
  };

  async function embed(text) {
    const ids = V.tokenize(text, MAX_LEN);
    const n = ids.length;
    const i64 = new BigInt64Array(n), mask = new BigInt64Array(n), tt = new BigInt64Array(n);
    for (let i = 0; i < n; i++) { i64[i] = BigInt(ids[i]); mask[i] = 1n; }
    const out = await sess.run({
      input_ids: new window.ort.Tensor("int64", i64, [1, n]),
      attention_mask: new window.ort.Tensor("int64", mask, [1, n]),
      token_type_ids: new window.ort.Tensor("int64", tt, [1, n]),
    });
    const key = Object.keys(out)[0];
    const data = out[key].data;
    const v = new Float32Array(dim);
    let sum = 0;
    for (let i = 0; i < dim; i++) { v[i] = data[i]; sum += data[i] * data[i]; }
    const norm = Math.sqrt(sum) + 1e-12;
    for (let i = 0; i < dim; i++) v[i] /= norm;
    return v;
  }

  /* 向量余弦相似度检索：返回满足过滤条件的 cid -> 余弦值数组（Float32Array，未命中项为 -1） */
  V.similarity = async function (query, subject, source, chunks) {
    if (!sess || !mat) return null;
    const qv = await embed(query);
    const sims = new Float32Array(chunks.length).fill(-1);
    for (let cid = 0; cid < chunks.length; cid++) {
      const ch = chunks[cid];
      if (source && ch.source !== source) continue;
      if (subject && ((ch.meta || {}).subject || "") !== subject) continue;
      let s = 0;
      let off = cid * dim;
      for (let j = 0; j < dim; j++) s += mat[off + j] * qv[j];
      sims[cid] = s;
    }
    return sims;
  };

  /* 校准加权融合（与 server.py RAG.search 完全同构） */
  V.fuse = function (scoresMap, sims, chunks, topk, inScope) {
    const bmEntries = Array.from(scoresMap.entries()).sort((a, b) => b[1] - a[1]);
    const topBm = bmEntries.length && bmEntries[0][1] > 0 ? bmEntries[0][1] : 1.0;
    const cand = [];
    for (const [cid, kw] of bmEntries.slice(0, 200)) {
      if (kw >= 0.18 * topBm) cand.push(cid);
    }
    const inCand = new Set(cand);
    if (sims) {
      for (let cid = 0; cid < sims.length; cid++) {
        if (sims[cid] >= 0.50 && !inCand.has(cid)) {
          if (inScope && !inScope(chunks[cid])) continue;
          cand.push(cid); inCand.add(cid);
        }
      }
    }
    const scored = [];
    for (const cid of cand) {
      const kw = scoresMap.get(cid) || 0;
      const sim = sims ? sims[cid] : 0;
      if (kw <= 0 && sim < 0.53) continue;
      const kwNorm = kw > 0 ? Math.min(1, kw / topBm) : 0;
      const vecNorm = sim >= 0.50 ? Math.min(1, (sim - 0.50) / 0.30) : 0;
      const final = 0.6 * kwNorm + 0.4 * vecNorm;
      scored.push({ cid, final, kwNorm, sim, kw });
    }
    scored.sort((a, b) => (b.final - a.final) || (b.kwNorm - a.kwNorm) || (b.sim - a.sim));
    return { usedVec: !!(sims), rows: scored.slice(0, topk) };
  };
})();
