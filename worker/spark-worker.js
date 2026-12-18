/* 文衡 · 星火代理（Cloudflare Worker）
 * 职责：静态版前端先在浏览器里做本地检索，把命中的几条材料 POST 到这里；
 *        Worker 用环境变量里的 SPARK_API_KEY 调星火 MaaS 接口，返回生成文本。
 * 部署：wrangler deploy，然后 wrangler secret put SPARK_API_KEY
 */
const DEFAULT_ORIGINS = [
  "https://sitting-forgetting.github.io",
  "http://127.0.0.1:8898",
  "http://localhost:8898",
];
const DEFAULT_ENDPOINT = "https://maas-api.cn-huabei-1.xf-yun.com/v2/chat/completions";
const DEFAULT_MODEL = "spark-x2.6";
const SYSTEM_PROMPT =
  "你是「文衡·多课程教材对照与问学」的问学助手，熟悉汉语言文学专业各门课程。请仅依据给定的参考资料回答，" +
  "用简洁有条理的中文先给综合回答，引用处标注 [资料n]；若参考资料不足以回答，请明确说明并给出可检索的关键词，不要编造。";

// 轻量限流：每个 isolate 内按 IP 限制每分钟 30 次（免费额度防误刷，非严格全局）
const HITS = new Map();
function rateLimited(ip) {
  const now = Date.now();
  const win = HITS.get(ip);
  if (!win || now - win.start > 60000) {
    HITS.set(ip, { start: now, n: 1 });
    if (HITS.size > 2000) HITS.clear();
    return false;
  }
  win.n += 1;
  return win.n > 30;
}

function allowedOrigins(env) {
  const extra = String((env && env.ALLOWED_ORIGINS) || "")
    .split(",").map(s => s.trim()).filter(Boolean);
  return DEFAULT_ORIGINS.concat(extra);
}
function corsHeaders(request, env) {
  const origin = request.headers.get("Origin") || "";
  const list = allowedOrigins(env);
  const allow = list.includes(origin) ? origin : list[0];
  return {
    "Access-Control-Allow-Origin": allow,
    "Access-Control-Allow-Methods": "POST, GET, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
    "Access-Control-Max-Age": "86400",
    "Vary": "Origin",
  };
}
function json(obj, status, request, env) {
  return new Response(JSON.stringify(obj), {
    status: status || 200,
    headers: Object.assign({ "Content-Type": "application/json; charset=utf-8" }, corsHeaders(request, env)),
  });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: corsHeaders(request, env) });
    }
    const model = (env && env.SPARK_MODEL) || DEFAULT_MODEL;
    if (url.pathname === "/" || url.pathname === "/health") {
      return json({ ok: true, service: "wenheng-spark-proxy", model }, 200, request, env);
    }
    if (url.pathname !== "/qa" && url.pathname !== "/api/qa") {
      return json({ error: "not found" }, 404, request, env);
    }
    if (request.method !== "POST") return json({ error: "仅支持 POST" }, 405, request, env);

    const origin = request.headers.get("Origin");
    if (origin && !allowedOrigins(env).includes(origin)) {
      return json({ error: "origin not allowed" }, 403, request, env);
    }
    const ip = request.headers.get("CF-Connecting-IP") || "unknown";
    if (rateLimited(ip)) return json({ error: "请求过于频繁，请稍后再试" }, 429, request, env);

    let body;
    try { body = await request.json(); } catch (e) { return json({ error: "请求体不是合法 JSON" }, 400, request, env); }
    const question = String((body && body.question) || "").trim();
    if (!question) return json({ error: "请输入问题" }, 400, request, env);
    if (question.length > 500) return json({ error: "问题过长，请控制在 500 字以内" }, 400, request, env);

    const hits = Array.isArray(body.hits) ? body.hits.slice(0, 5) : [];
    if (!hits.length) return json({ error: "缺少检索材料" }, 400, request, env);

    const ctx = hits.map((h, i) => {
      const src = String((h && h.source) || "");
      const title = String((h && h.title) || "");
      const loc = String((h && h.loc) || "");
      const text = String((h && h.text) || "").slice(0, 900);
      return `[资料${i + 1}] ${src}｜${title}｜${loc}\n${text}`;
    });
    const messages = [{ role: "system", content: SYSTEM_PROMPT }];
    const history = Array.isArray(body.history) ? body.history.slice(-4) : [];
    for (const m of history) {
      if (m && (m.role === "user" || m.role === "assistant") && m.content) {
        messages.push({ role: m.role, content: String(m.content).slice(0, 1200) });
      }
    }
    messages.push({ role: "user", content: "参考资料：\n" + ctx.join("\n\n").slice(0, 6000) + "\n\n问题：" + question });

    const key = env && env.SPARK_API_KEY;
    if (!key) return json({ error: "Worker 尚未配置 SPARK_API_KEY" }, 500, request, env);
    const endpoint = (env && env.SPARK_ENDPOINT) || DEFAULT_ENDPOINT;
    const t0 = Date.now();
    let resp;
    try {
      resp = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json", "Authorization": "Bearer " + key },
        body: JSON.stringify({ model, messages, temperature: 0.25, stream: false, enable_thinking: false }),
      });
    } catch (e) {
      return json({ error: "请求星火失败：" + e.message }, 502, request, env);
    }
    const raw = await resp.text();
    if (!resp.ok) {
      return json({ error: "星火接口 HTTP " + resp.status + "：" + raw.slice(0, 200) }, 502, request, env);
    }
    let data;
    try { data = JSON.parse(raw); } catch (e) { return json({ error: "星火返回非 JSON" }, 502, request, env); }
    const answer = data && data.choices && data.choices[0] && data.choices[0].message && data.choices[0].message.content;
    if (!answer || !String(answer).trim()) return json({ error: "星火返回格式异常" }, 502, request, env);
    return json({ answer: String(answer).trim(), model, ms: Date.now() - t0 }, 200, request, env);
  },
};
