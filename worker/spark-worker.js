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
const CONCEPT_SYSTEM_PROMPT =
  "你是「文衡·问学」的汉语言文学概念释义助手，熟悉汉语言文学专业各门课程，写作风格参考维基百科百科词条的准确、直白与条理。" +
  "用户正在检索一个专业概念或文学主题，请严格按以下结构与分寸回答：" +
  "1. 开篇第一段（不要加“综合回答”“概念释义”或任何标题，也不要编号）：用一段连贯的话（约110–180字）直接给出该概念、思潮流派、人物或著作是什么，下定义并点明其核心属性或学科/历史定位（例如“**审美意识形态**，是指……”“**浪漫主义**是18世纪末至19世纪初……文学思潮”“**文心雕龙**，是南朝刘勰撰著的……”）。第一句就直接陈述条目本身是什么，严禁以“某教材在第几章论述它”“该概念下设几节”这类目录或位置信息开头。" +
  "2. 主体部分（用 2–4 个简短小标题或分点，标题概括具体内涵要点）：依据参考资料把概念本身讲透——核心内涵的几个规定层面、基本特征、理论渊源或典型例证/代表观点。必须写出实质性的学术内容与界定原句，不要空泛复述“第几章第几节讲什么”；课堂讲义与任课教师口径与教材正文并重参考。" +
  "3. 末尾补充小节（仅当参考资料里含有标为【教材对照参考】的材料时才写，标题固定用“教材对照与位置”）：用 2–4 句话简要说明该概念在不同教材中的位置安排或界定侧重有何异同（引用对应 [资料n]）。如果资料里没有这类对照材料则直接省略本节。本节篇幅不超过全文的五分之一。" +
  "通用要求：引用处在句末标注 [资料n]；OCR 与转写偶有同音错字（如“凤间”即“民间”、“意志文明”即“异质文明”），请按语境理解勿照抄错字；参考资料不足以支撑的部分明确说明，不要编造。";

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

    const concept = !!(body && body.concept);
    const hits = Array.isArray(body.hits) ? body.hits.slice(0, concept ? 6 : 5) : [];
    if (!hits.length) return json({ error: "缺少检索材料" }, 400, request, env);

    const ctx = hits.map((h, i) => {
      const src = String((h && h.source) || "");
      const title = String((h && h.title) || "");
      const loc = String((h && h.loc) || "");
      const lbl = String((h && h.role_label) || "").trim();
      const text = String((h && h.text) || "").slice(0, concept ? 1100 : 900);
      const tag = concept && lbl ? `【${lbl}】` : `${src}｜`;
      return `[资料${i + 1}] ${tag}${src && concept ? src + " · " : ""}${title}｜${loc}\n${text}`;
    });
    const messages = [{ role: "system", content: concept ? CONCEPT_SYSTEM_PROMPT : SYSTEM_PROMPT }];
    const history = Array.isArray(body.history) ? body.history.slice(-4) : [];
    for (const m of history) {
      if (m && (m.role === "user" || m.role === "assistant") && m.content) {
        messages.push({ role: m.role, content: String(m.content).slice(0, 1200) });
      }
    }
    messages.push({ role: "user", content: "参考资料：\n" + ctx.join("\n\n").slice(0, concept ? 8500 : 6000) + "\n\n问题：" + question });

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
