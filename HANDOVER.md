# 文衡 · 多课程教材对照与问学 —— 交接文档

> 交接日期：2026-12-17　｜　工作区：`/Users/zhangzhaoxing/WorkBuddy/2026-12-16-02-55-32`
> 当前服务：`http://127.0.0.1:8765`（`#/ask` 问学、`#/compare` 教材对照），纯 Python 3 标准库，无第三方依赖、无构建步骤。

---

## 1. 项目是什么

「文衡」是一个面向汉语言文学专业课程的**本地研习平台**，做两件事：

1. **教材对照**：把 7 门课程的 31 种教材的完整目录、主题位置、章节骨架横向对齐，回答“同一个知识点，各家教材设专章、并入别章还是换了讲法”。
2. **问学（知识问答）**：基于本地知识库的 RAG 问答。知识库 = 教材对照目录/主题/异同实录（658 条切片）+ 24 篇数字文献学/目录学/校勘学研究论文全文（700 条切片），合计 **1,358 条切片**（类书原典已于 2026-12-31 按要求移除）。未配置大模型时走本地检索摘要；配置讯飞星火 API Password 后走生成式 RAG，失败自动回退。

项目经历过一次“推倒重做”：旧版平台（含更多模块）已按要求清空，现版本从零搭建，只保留「教材对照 + 知识问答」。工作区没有 git 仓库，所有改动直接落在磁盘上。

## 2. 当前状态（接手时的事实）

| 项 | 当前值 |
| --- | --- |
| 课程数 | 7（古典文献学、文学理论、中国古代文学、中国现当代文学、古代汉语、语言学概论、中国文学批评史） |
| 教材总数 | 31 种（每门课 1 本主题编排主线 + 其余可选教材，共 7 门课），全部有完整目录；对照视图改为用户自选 2–3 种（见 §13） |
| 主题单元 | 115 个（11 + 16 + 9 + 37 + 14 + 10 + 18） |
| 异同实录 | 5 组（仅古典文献学有） |
| 研究论文 | 24 篇（PDF 存 `kb/papers/`） |
| 问答切片 | 1,358（教材对照 658 + 论文 700） |
| 用户补录 | `data/notes.json` 为空（`[]`） |
| 星火密钥 | 未配置（无 `data/settings.json`） |
| 本地服务 | 单进程监听 `127.0.0.1:8765`，`/api/health` 返回 200 |

## 3. 马上上手

```bash
cd /Users/zhangzhaoxing/WorkBuddy/2026-12-16-02-55-32

# 启动 / 重启（端口占用时先结束旧进程）
python3 server.py                                  # http://127.0.0.1:8765
lsof -ti tcp:8765 | xargs kill 2>/dev/null; python3 server.py

# 重建课程数据（改完 scripts/course_*.py 后必须执行）
python3 scripts/build_courses.py

# 重建问答语料（改完任何课程数据或论文数据后必须执行）
python3 scripts/build_qa_corpus.py

# 端到端自测（要求服务已启动）
python3 scripts/e2e.py                             # 截图输出到 /tmp/jigu-shots/
```

- 可用环境变量：`PORT`（默认 8765）、`HOST`（默认 127.0.0.1）、`SPARK_PASSWORD`；`e2e.py` 支持 `BASE`、`CDP_PORT`。
- 建议阅读顺序：`README.md`（用户向说明）→ 本文档 → `server.py` → `web/js/textbook.js` → `scripts/course_common.py` → 任选一个 `scripts/course_*.py`。
- 历史细节与每次改动记录见 `.workbuddy/memory/2026-12-16.md`、`.workbuddy/memory/2026-12-17.md`（该目录为项目记忆，勿删）。

## 4. 目录与文件职责

```
server.py            649 行  本地 HTTP 服务、静态文件、API 路由、RAG 检索、缓存、补录/设置持久化
spark.py              60 行  讯飞星火 OpenAI 兼容接口封装（仅标准库）
README.md            131 行  面向使用者的说明（课程/教材/功能/接口）

data/
  courses.json               课程注册表（default + 6 门课程的元数据与统计）
  textbook.json              古典文献学课程数据（原版，未改为 course_ 命名）
  course_lilun.json          文学理论课程数据（16 单元 × 5 种对照教材）
  course_gudai.json          中国古代文学课程数据（9 单元 × 3 种对照教材）
  course_xiandangdai.json    中国现当代文学课程数据（37 单元 × 2 种对照教材）
  course_gudaihanyu.json     古代汉语课程数据（14 单元 × 1 种对照教材）
  course_yuyan.json          语言学概论课程数据（10 单元 × 2 种对照教材；2026-12-17 新建）
  papers.json                24 篇论文题录与全文（约 0.99 MB）
  qa_corpus.json             生成的问答语料（约 1.5 MB，勿手改）
  notes.json                 用户补录（运行时生成，记录带 course 字段）
  settings.json              星火密钥等（运行时生成，当前不存在；不入前端）

kb/
  textbooks/                 扫描件与 EPUB 工作副本（见 §7 的 key 表；合计约 1.23 GB，其中 `dong.pdf` 81 MB、`ye.pdf` 54 MB、`saussure.pdf` 12 MB）
  papers/                    24 篇论文 PDF（约 51 MB）

web/
  index.html          51 行  页面骨架（左侧 rail 导航 + 主区）
  css/app.css        766 行  设计系统与全部样式（含课程切换条、矩阵、骨架、目录、PDF 面板、弹窗）
  js/core.js         210 行  hash 路由、App.api、弹窗/提示/设置、deep-link 排队（App.pendingCompare）
  js/qa.js           284 行  问学视图（建议问题、对话、来源弹窗、跳转对照）
  js/textbook.js    1253 行  对照视图（课程切换 + 6 个子页：主题对照/结构对照/教材目录/选书排行/教材谱系/异同实录 + 补录）

scripts/
  course_common.py   163 行  多课程公共辅助与校验（核心，改数据结构先看它）
  course_lilun.py    440 行  文学理论数据（含逐页目录）
  course_gudai.py    146 行  中国古代文学数据
  course_xiandangdai.py 242 行 中国现当代文学数据
  course_gudaihanyu.py  167 行 古代汉语数据
  course_yuyan.py      457 行 语言学概论数据（三种扫描本逐页核对）
  build_courses.py    61 行  汇总生成 5 个 course_*.json 与 courses.json（古典文献学直接读 textbook.json）
  build_qa_corpus.py       把 7 门课程 + 论文切成检索语料
  e2e.py             449 行  无头 Chromium + 自研最小 WS/CDP 客户端的端到端自测
```

## 5. 架构

### 5.1 服务端（`server.py`）

- `ThreadingHTTPServer` + 自定义 `Handler`；`MIME` 支持 html/css/js/json/svg/png/pdf/epub。
- 数据文件按需读取并进 `_cache`（带 `_cache_lock`）；`get_data(name)` 读 `data/<name>`，`get_courses()` 读 `courses.json`，`get_course(cid)` 按注册表读对应课程文件。
- 静态：`/` 或 `/index.html` → `web/index.html`；`/static/...` → `web/...`（含 Range 支持，供 PDF iframe 使用）。
- 持久化：`notes.json`、`settings.json` 均写临时文件后 `os.replace` 原子替换。
- 补录按课程隔离：记录含 `course` 字段；旧记录无 `course` 时默认视为 `gudwen`。`add_note` 会校验 `course` 存在且 `unit` 属于该课程；删除需带 `id` 与 `course`。

**路由一览**

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health` | 健康检查 |
| GET | `/api/meta` | 全站动态统计 + 课程列表 + 公开设置（密钥只返回是否已配置） |
| GET | `/api/courses` | 课程注册表公开信息（id/name/short/desc/stats/ui/order） |
| GET | `/api/textbook?course=<id>` | 指定课程数据 + 该课程补录 + 课程列表；缺省走 `courses.json` 的 default（`gudwen`） |
| GET/POST | `/api/settings` | 读取公开设置 / 保存 `spark_password`、`spark_model` 等（POST 带 `clear` 可清除） |
| POST | `/api/qa` | 问答，请求 `{question, history}` |
| POST | `/api/textbook/note` | 新增补录：`{course, unit, book, locator, quote, note}` |
| POST | `/api/textbook/note/del` | 删除补录：`{id, course}` |
| GET | `/files/textbook/<key>` | 教材 PDF / EPUB（先找 `<key>.pdf` 再找 `<key>.epub`，支持 Range）；`key` 必须在 `TEXTBOOK_PARTS` 中 |
| GET | `/files/paper/<0..23>` | 论文 PDF |

`TEXTBOOK_PARTS = {a, b, xc, guo, sun, du, zhou, tqb, makesi, weilek, yuanli, ye, dong, saussure, xinbian}` —— **新增教材 PDF 必须同步修改这里**。

### 5.2 问答（RAG）

- 语料 `data/qa_corpus.json` 的每条切片含 `source`（教材对照/研究论文）、`sub`、`title`、`loc`、`text`、`meta`。教材切片的 `meta = {kind:"textbook", course, book, tab, unit}`，`tab` 取值 `toc/units/debates/editions`，用于前端从来源弹窗跳转到对照页的对应位置（`App.openTextbook({course, tab, unit, book})` → `#/compare` + `applyDeep`）。
- `server.py` 的 `RAG` 类对切片做 BM25 式打分检索；`/api/qa` 未配置星火时返回本地检索摘要，配置后把检索材料拼进 prompt 调 `spark.py`，失败回退本地摘要。
- **改完课程/论文数据后务必重跑 `python3 scripts/build_qa_corpus.py`**，否则问答与统计仍是旧语料。

### 5.3 前端

- `core.js`：`App.route()` 解析 hash（`#/ask`、`#/compare`），`App.state = {course, courses, meta, ...}`；`App.api(url, opts)` 统一 JSON 请求；`App.openTextbook(deep)` 把 `deep` 放进 `App.pendingCompare` 再跳 `#/compare`。
- `textbook.js`：`App.views.compare.render(root)` 启动时按 `App.state.course` 拉 `/api/textbook?course=`，填充模块级变量 `D`（课程数据）、`NOTES`、`COURSES`、`META`。
  - `state = {tab, unit, tocBook, tocQ, viewer, viewerPart, picked}`，`renderPanel()` 按 `tab` 分派到 `renderUnits/renderCompare/renderToc/renderTier/renderEditions/renderDebates`（每次重绘前先清掉 `panelEl` 上的 onclick/拖拽事件，防止串到别的子页）。
  - 「选书排行」（`renderTier`）：本课程全部教材（基准本 + 对照本）用 CSS 书影卡片（`.bk`/`.bk-cover`，封面标题取书名去括号、作者取第一作者）呈现。**四张可点击切换的榜**：`RANK_DEFS`（beginner 初学首选 / kaoyan 考研主背 / advanced 进阶拔高 / tool 工具查阅），顶部 `.rank-tab` 标签点击切换（`rankTab`）；每张榜内是各自独立的「从夯到拉」五档表 `TIER_DEFS`（hang 夯 / ding 顶 / ren 人上人 / npc NPC / la 拉）+ 待排区 `.cl-pool`（每本只占一档或待排）。拖拽（dragstart/dragover/drop 委托在 `#tier-body`：`.bk` → `.tier-row[data-tier]` 入档/换档，拖到 `.cl-pool` 放回待排）或点选（点书影 → 点档名/待排区）；状态 `{beginner:{hang..la,pool}, kaoyan:…, advanced:…, tool:…}` 存 `localStorage["jigu.tierboard.<course>"]`（全空时删除 key）；「复制我的排行」输出四榜汇总文本，「重置本榜」清空当前榜（`App.confirm` 确认）；榜名标签右侧显示该榜已排本数。书影样式 `.bk`/`.bk-cover`（8 组配色按 bookOrder 序号；**有原书图时走 `.bk-cover.bk-photo` + `img.bk-img`（`object-fit: cover`、取图居中置顶）**；自选对比改造后已取消「基准」丝带）、梯队 `.tier-row/.tier-label/.cl-drop` 与移动端适配（760px 以下档名横排、2×2 标签）。布局 `.tier-classic` 为 2 列 grid：左侧榜单、右侧待排区 `.cl-pool`（`position: sticky; top` 吸顶、max-height 内滚动、`.pool-tip` 提示），760px 以下回落单列。**原书书影**：`BOOK_COVERS`（24 个 bookId → `/static/covers/<id>.jpg`，文件在 `web/covers/`，统一 305×420、q84，源图：有 PDF 的取首页扫描/扉页，其余 10 本取豆瓣/京东/当当商品图人工裁切去角标）；新增教材时把对应图丢进 `web/covers/<id>.jpg` 并在 `BOOK_COVERS` 加一行键即可，没图的书自动回落 CSS 书影。
  - `bookOrder()` = `[D.main.id, ...D.companions.map(id)]`；`bookById(id)` 对基准本用 `D.main` + `D.toc` 动态构造，对对照本取 `D.companions` 元素。
  - 层级/单位完全由数据驱动：`D.main.toc_unit`（编/章/单元…）、`sec_unit`（章/节）、`sub_unit`（目），无页码时不显示 `p.`、不提供页码筛选；无 `debates` 的课程自动隐藏「异同实录」页签且不显示 0 统计；某主题单元缺少 `debates/papers/classics` 时不渲染空的关联区。
  - 课程切换条 `.course-tabs`：点击后调 `loadCourse(cid)` 重新拉数据并重置视图状态。
- `qa.js`：建议问题（9 张卡，覆盖六门课程，含语言学）、对话渲染、来源卡片弹窗。「前往教材对照」带 `course`。

## 6. 数据模型

### 6.1 `data/courses.json`

```json
{ "default": "gudwen",
  "courses": [ { "id", "name", "short", "file", "desc", "stats", "ui": {"lede","skel_note"}, "order" } ] }
```

由 `scripts/build_courses.py` 生成：古典文献学（`gudwen`，`file: textbook.json`）的元数据在 `build_courses.py::gudwen_meta()` 里，其余五门由各自 `course_*.py::build()` 返回 `(data, meta)`。`order` 决定前端课程条顺序。

### 6.2 课程文件（`course_*.json` / `textbook.json`）

顶层：`course_id`（仅新四门有）、`title`、`subtitle`、`main`、`toc`、`end_matter`、`units`、`debates`、`editions`、`companions`、`resources`、`stats`。

- **`main`（基准本）**：`id, short, author, name, publisher, edition, year, pages, isbn, pdf, toc_unit, sec_unit, sub_unit, structure, structure_detail, note, apparatus, chapters, sections, count_text`。`pdf` 为 `/files/textbook/<key>` 或 `""`。
- **`toc`（基准本目录）**：每项 `{no, title, page?, part?, sections:[{title, page?, items?/subs?}]}`。`items` 是目级 `[{name, page?, note?}]`。
- **`units`（主题单元）**：`{id, no, title, tagline, page?, sections:[{title, page?, items?}], other:[…], back?, classics?, debates?, papers?, note?}`。`other` 每项两种形态：
  - 有对应：`{companion, book, ref, view, page?, quote?}` —— `ref` 是“能在该对照教材目录中命中的章节标题”，点击矩阵格会跳到该教材目录并自动填入 `ref` 筛选。
  - 无对应：`{companion, book, none, note, absent:true}`（`none` 为“未设专章”等短语，`note` 为说明）。
- **`companions`（对照教材）**：`{id, short, category, book, author, name, edition, year, publisher, pages?, isbn?, pdf, structure, structure_detail, profile_src, note?, toc, end_matter?, map, chapters, sections, count_text, toc_unit, sec_unit}`。`map: {unit_id: {ref, view, page?}|{none, note, absent:true}}`。
- **`debates`（异同实录，可空）**：`{id, topic, title, summary, items:[{book, kind, view, quote?, locator?}], proposal?, proposal_label?, proposal_quote?, commentary?, source?}`。
- **`editions`（教材谱系）**：`{source, comprehensive:[{name, author, year, tag, in_site?, companion?}], monograph:[{field, items:[{name, author, year}]}]}`，由 `course_common.booklist_editions` 按年份生成。
- **`resources`**：`[{label, href, note}]`，展示课程可用原书资源。
- **`stats`**：`{chapters, sections, items, units, debates, compared_books, full_toc_books, companions, papers}`。

### 6.3 数据脚本的约定（`scripts/course_common.py`）

- `norm(s)`：归一化标题（去空白/标点），用于校验命中。
- `sec(title, page=None, subs=None)`、`ch(no, title, sections=None, part=None, page=None)`、`V(ref, view)`（有对应）、`A(none, note="")`（无对应）、`companion(...)`（自动算 `chapters/sections/count_text`，默认 `toc_unit="章"`、`sec_unit="节"`）。
- `assemble(cid, name, short, desc, lede, main, toc, unit_specs, companions, …)`：
  - 把每个单元的对照映射转成 `other`，并写入对照本 `map`；
  - **强校验**：每个 `V(ref, …)` 的 `ref` 必须能在对应 `companion.toc` 的章节标题中归一化命中；每个单元 `sections` 的标题必须出现在基准本 `toc` 中。校验不过会直接抛 `AssertionError`，这是有意设计——防止目录对错位。
  - 返回 `(data, meta)`，`meta` 含 `id, name, short, file, desc, stats, ui:{lede, skel_note}`。
- `units_from_specs(specs)`：把 `(uid, no, title, tagline, sections, comp_map)` 列表转成 `units`。
- 各课程脚本的常规结构：`BASE_TOC`（基准本目录，来自扫描件或公开目录）、`COMPANIONS`（对照本列表）、`UNITS`（单元列表 + 各家映射）、`build()`（组装 `main`、调用 `assemble`、补 `editions/resources`）。**文学理论的对照映射有单独的 `YUANLI` 字典**并映射 16 个单元（5 个无专章用 `A`）。

### 6.4 运行时文件

- `data/notes.json`：`[{id, course, unit, book, locator, quote, note, ts}]`。
- `data/settings.json`：`{spark_password, spark_model, spark_endpoint?}`（当前不存在；公开接口不返回密钥本身）。

## 7. 当前 31 种教材盘点（含页码与 PDF 状态）

| 课程 | 教材 key | 版本 | 目录规模 | 页码 | 原书文件（`kb/textbooks/`） |
| --- | --- | --- | --- | --- | --- |
| 古典文献学（基准） | `zhangsanxi` → PDF `a`/`b` | 张三夕《中国古典文献学》第二版，2003 | 导论 + 10 章，39 节 155 目 | 有 | `a.pdf`（上册）、`b.pdf`（下册） |
| 古典文献学 | `zhou` 周少川《古籍目录学》 | — | 5 章 19 节 105 子目 | 有 | `zhou.pdf` |
| 古典文献学 | `sun` 孙钦善《中国古文献学》 | — | 11 章 47 节 | 有 | `sun.pdf` |
| 古典文献学 | `du` 杜泽逊《文献学概要（修订本）》 | — | 14 章 47 节 | 有 | `du.pdf` |
| 古典文献学 | `guo` 郭英德、于雪棠《中国古典文献学的理论与方法》 | — | 绪论 + 7 章 30 节 | 有 | `guo.pdf` |
| 古典文献学 | `xiangchu` 项楚、罗鹭《中国古典文献学》（PDF key 为 `xc`） | — | 导论 + 5 单元 10 课 34 节 | 有（259 页） | `xc.pdf` |
| 文学理论（基准） | `tongqingbing` → PDF `tqb` | 童庆炳主编《文学理论教程》第五版，高教社 2015，425 页，ISBN 978-7-04-042507-9 | 五编 16 章，47 节 145 目 | 有（p.3 起） | `tqb.pdf` |
| 文学理论 | `xinbian` 童庆炳主编《文学理论新编》第4版，北师大社 2016 | 13 章 26 节 | 无 | `xinbian.epub` |
| 文学理论 | `makesi` 《文学理论》编写组（马工程）第二版，高教社·人民社 2020，306 页，ISBN 978-7-04-054362-9 | 绪论 + 10 章，34 节 80 目 | 有（p.1–292，含书末 4 项） | `makesi.pdf` |
| 文学理论 | `weilek` 韦勒克、沃伦《文学理论》新修订版，刘象愚等译，浙江人民社 2017，375 页，ISBN 978-7-213-07727-2 | 四部 19 章（第三、四部各有引言） | 有（p.3–251，书末 p.269/322/344） | `weilek.pdf` |
| 文学理论 | `yuanli` 董学文、张永刚《文学原理》第2版，北大社 2014，255 页，ISBN 978-7-301-23769-4 | 导言 + 6 章，17 节 40 目 | 有（p.1–247，第二版附记 p.247） | `yuanli.pdf` |
| 文学理论 | `nanfan` 南帆、刘小新、练暑生《文学理论》，北大社 2008 | 上/下篇 五部分 26 章 | 无 | 无 |
| 中国古代文学（基准） | 袁行霈主编《中国文学史》第三版 | 四卷 9 编（编下章目已录入，共 87 章） | 无 | 无 |
| 中国古代文学 | 游国恩等《中国文学史》修订本 / 章培恒、骆玉明《中国文学史新著》/ 马工程《中国古代文学史》第二版 | 各 9 编（只录到编级） | 无 | 无 |
| 中国现当代文学（基准） | 朱栋霖、朱晓进、吴义勤《中国现代文学史 1915—2018》第四版 | 上编（导言 + 20 章）+ 下编 16 章，共 37 章 104 节 | 无 | 无 |
| 中国现当代文学 | 钱理群、温儒敏、吴福辉《中国现代文学三十年》修订本 | 三编 29 章 | 无 | 无 |
| 中国现当代文学 | 洪子诚《中国当代文学史》修订版 | 上编 15 章 + 下编 12 章 | 无 | 无 |
| 古代汉语（基准） | 王力主编《古代汉语》校订重排本（中华书局） | 四册 14 单元，通论（一）—（三十二）+ 附录四种 | 无 | 无 |
| 古代汉语 | 郭锡良等《古代汉语》修订本（商务印书馆） | 上、下册（文选 + 常识（一）—（二十一）+ 词义分析举例 + 练习） | 无 | 无 |
| 语言学概论（基准） | `ye` 叶蜚声、徐通锵《语言学纲要》修订版（王洪君、李娟修订，北大社 2010 年第 4 版，2016 年第 18 次印刷），275 页，ISBN 978-7-301-16310-8 | 导言 + 9 章，39 节 117 目（书末“修订版各章主要修订说明” p.273） | 有（p.1–273） | `ye.pdf` |
| 语言学概论 | `dong` 董秀芳、张和友主编《语言学引论》第 1 版，北师大社 2017，383 页，ISBN 978-7-303-22495-1 | 10 章 53 节（含各章思考题与“原典选读”） | 有（p.1–383） | `dong.pdf` |
| 语言学概论 | `saussure` 索绪尔《普通语言学教程》高名凯译，商务印书馆 2009（汉译世界学术名著丛书·珍藏本），337 页，扫描件无 ISBN | 绪论 7 章 + 附录 音位学原理 2 章 + 五编（38 章 89 节）；书末索引 p.325、校后记 p.334 | 有（p.1–337） | `saussure.pdf` |
| 中国文学批评史（基准） | `zhangshaokang` 张少康《中国文学理论批评史教程》修订本，北大社 2011 年第 2 版，354 页，ISBN 978-7-301-19026-5 | 五编 18 章 62 节（每编前“概说”；书末修订后记 p.353、再修订后记 p.354） | 有（p.1–354） | `zsk.pdf` |
| 中国文学批评史 | `wangshang` / `wangxia` 王运熙、顾易生主编《中国文学批评史新编》第 2 版，复旦社 2007，ISBN 978-7-309-05644-0 | 上册 4 编 18 章 56 节（含 4 篇绪论）；下册 3 编 15 章 56 节（含 3 篇绪论） | 有 | `ws.pdf` / `wx.pdf` |
| 中国文学批评史 | `luoshang` / `luoxia` 罗根泽《中国文学批评史》，商务印书馆 2015，中华现代学术名著丛书，ISBN 978-7-100-11588-9 | 上册 4 篇 25 章 201 节；下册 2 篇 16 章 157 节（罗著止于两宋） | 有 | `ls.pdf` / `lx.pdf` |
| 中国文学批评史 | `huanglin` 黄霖主编（马工程）《中国文学理论批评史》，高教社 2016 年第 1 版，ISBN 978-7-04-044628-9 | 绪论 + 5 章 27 节 78 目（阅读文献 p.399、后记 p.409） | 有 | `hl.pdf` |
| 中国文学批评史 | `guoshaoyu` 郭绍虞《中国文学批评史》全二册，商务印书馆 2010，中华现代学术名著丛书（EPUB） | 上册 6 篇 + 下册 5 篇，共 41 章 86 节 158 目（止于清代，无近代编；“款”级未收） | 无（电子本无页码） | `gsy.epub` |

说明：
- 有原书页码的共 **19 种**：古典文献学 6 种（张三夕基准本 + 周、孙、杜、郭、项 5 种对照）、文学理论 4 种（童庆炳、马工程、韦勒克、文学原理）、语言学概论 3 种（叶蜚声本、董秀芳本、索绪尔本）、中国文学批评史 6 种（张少康、王运熙新编上下、罗根泽上下、黄霖马工程本），2026-12-17 据本地 OCR + 目视逐页核对录入。目录逐页据扫描件核对录入，页码均为**原书印刷页码**，不是 PDF 页序号；扫描件正文相对印刷页有偏移（如童庆炳本 PDF 页 ≈ 印刷页 + 3），引用页码时不要拿 PDF 页号。
- 其余 12 种（新编、南帆、古代文学 4 种、现当代 3 种、古代汉语 2 种、郭绍虞本 EPUB）无页码，页面显示「目录据公开资料整理，页码待核」，筛选框也不接受页码。
- `kb/textbooks/` 合计约 1.23 GB：`makesi.pdf` 约 247 MB、`guo.pdf` 约 122 MB、`tqb.pdf` 约 83 MB、`dong.pdf` 约 81 MB、`weilek.pdf` 约 79 MB、`yuanli.pdf` 约 74 MB、`ye.pdf` 约 54 MB，其余较小。原始文件另外保存在 `~/Downloads/文学理论文艺学教材/` 与 `~/Downloads/文献学教材/`（不属于本工作区，未改动）。

## 8. 如何扩展（操作手册）

### 8.1 给现有课程加一种对照教材（以文学理论为例）

1. 打开 `scripts/course_lilun.py`，在 `COMPANIONS` 末尾按 `companion(...)` 模式新增一项；有扫描件时填 `toc`（逐页核对）、`pages/isbn/end_matter/pdf`，无则只写公开目录并留空页码；`companion()` 会自动算 `chapters/sections/count_text`。
2. 给每个单元的映射补充该教材的处理，两种写法：`V("第三章 文学主体性", "说明")`、`A("未设专章", "说明")`；若是独立映射字典（如 `YUANLI`），在 `build()` 的循环里把它并入每个单元的 `cm`。
3. 若有 PDF：复制到 `kb/textbooks/<key>.pdf`，把 `<key>` 加进 `server.py` 的 `TEXTBOOK_PARTS`，教材的 `pdf` 填 `/files/textbook/<key>`。
4. 同步更新本课程脚本里的 `lede`、`resources`、`skel_note`、`editions` 的 `source` 文案（提到“× 种对照教材”处）。
5. 执行：`python3 scripts/build_courses.py && python3 scripts/build_qa_corpus.py`。
6. `scripts/e2e.py` 中矩阵列数（文学理论当前为 6 种教材：基准 + 5 对照）、目录断层断言等按新数量改写（可参考 `YUANLI` 那一段）；`README.md` 与前端 `qa.js` 里的统计/建议问题按需更新。重启 `server.py` 后跑 `e2e.py`。

### 8.2 新增一门课程

1. 新建 `scripts/course_<cid>.py`，仿照 `course_gudaihanyu.py`（最小模板）：
   - 定义 `BASE_TOC`、`COMPANIONS`、`UNITS`、`build()`，`build()` 调 `course_common.assemble(..., cid="<cid>", name="...", short="...", desc="...", lede="...", main=..., toc=BASE_TOC, unit_specs=..., companions=COMPANIONS, editions=..., resources=..., skel_note=...)`，返回 `(data, meta)`；
   - 对照教材的 `ref` 必须能在其目錄中命中，单元 `sections` 标题必须是基准本目录里的原标题（`assemble` 会校验）。
2. 在 `scripts/build_courses.py` 顶部 `import course_<cid>`，并加入 `main()` 的模块列表（`enumerate([...], start=2)`，`meta["order"]` 自动排）；生成 `data/course_<cid>.json` 与 `courses.json`。
3. 教材 PDF/EPUB 复制到 `kb/textbooks/`，在 `server.py` `TEXTBOOK_PARTS` 中加入 key。
4. 跑 `build_courses.py`、`build_qa_corpus.py`（`build_qa_corpus.py` 的 `main()` 已遍历 `courses.json`，无需改）。
5. 前端一般无需改代码：`textbook.js`/`qa.js` 已数据驱动，只需按需在 `qa.js` 的 `SUGGESTS` 增加该课程建议问题，并把 `qa.js` 里阅读统计的默认兜底数字（`courses/books`）更新；`index.html` 里“七门课程”等文字与 `README.md` 同步。
6. 在 `scripts/e2e.py` 的课程循环（`("gudai",4,9,4), ("xiandangdai",3,37,3), ("gudaihanyu",2,14,2), ("yuyan",3,10,3)`）里加一项 `(cid, 教材数, 矩阵行数==单元数, 目录教材数)`，并更新 `.course-tab` 数量与建议卡数量断言；重启服务并跑通。

### 8.3 从扫描件核对目录的标准流程（重要经验）

- 这些扫描 PDF 基本**没有文字层**（`pdftotext` 输出为空），不要指望直接抽文字；`tesseract` 对中文与数字识别率有限，**数字（页码）不可信**。
- 2026-12-17 核对语言学三本时用到的**本地 OCR 工具**：macOS Vision（`swiftc` 编译的小工具，源码 `/tmp/ocr.swift`，二进制 `/tmp/ocrbin`，用法 `/tmp/ocrbin *.png`，按坐标输出每页文字）；`ocrbin` 识别质量高但仍需 **读图目视核对页码**。另有 MinerU 输出的董秀芳本全书 OCR 文本（`~/MinerU/中国语言文学专业原典阅读系列教材 语言学引论.../full.md`，约 27 万字）可检索正文。
- 桌面 iCloud 未下载的 PDF 直接读会报 `OSError 11 Resource deadlock avoided`；可用 `open -g -a Preview <路径>` 等它下载完（或让用户在访达点下载）再 `cp`。
- 定位目录：`pdftoppm -f <起> -l <止> -r 90 -gray -png book.pdf /tmp/dir/p` 逐页渲染，`tesseract p-xxx.png stdout -l chi_sim --psm 3` 粗找“目录”；找到后用 `-r 200` 左右重新渲染，再 `ViewImage` **逐页目视核对**章名、节名、目名和页码。
- 版权页同理用 200+ dpi 渲染目视读取（版次、印次、出版社、ISBN、页数——版权页上的 ISBN 可能 OCR 错位，以图像为准）。
- 基准本目录录入为 `toc`（章/节/目+页码），对照本 `ref` 用其目录里的章节标题原文（可带编号，`norm()` 只做空白与标点归一化，不做模糊匹配）。
- 公开目录来源（无扫描件）只录层级与标题，不臆造页码，`profile_src` 写明“据公开目录整理，未录页码”。

## 9. 测试与验证

- `scripts/e2e.py`：不依赖 Playwright 包，自带最小 WebSocket + CDP 客户端；启动 `~/Library/Caches/ms-playwright/chromium_headless_shell-1247/chrome-headless-shell-mac-arm64/chrome-headless-shell`（参数 `--headless --no-sandbox --disable-gpu --remote-allow-origins=*`，窗口 1440×1000）。
  - 依赖：服务已在 `BASE`（默认 `http://127.0.0.1:8765`）运行；macOS 上该 Chromium 路径存在。若机器上路径不同，改 `e2e.py` 第 22–23 行 `CHROME`。
  - 覆盖：问学首页 9 张建议卡、预设问答与来源弹窗、来源跳转、六门课程切换、各课程结构矩阵（文学理论 16×6、古代文学 4×9、现当代 3×37、古代汉语 2×14、语言学 3×10）、各课程目录、童庆炳/马工程/韦勒克/文学原理的目录筛选与页码、EPUB 新编本目录、`tqb/makesi/weilek/yuanli` PDF 面板、文学理论补录新增与删除、设置弹窗；六门课程切换后各课程「选书排行」渲染（4 个 `.rank-tab`、5 个 `.tier-row`、待排书影数=教材数），以及语言学课程的交互：点选入档（`TIER PICK`）→ 切到考研主背榜验证各榜独立（`TIER SWITCH`）→ 合成拖拽入档（`TIER DRAG`）→ 放回待排 → 重置本榜（`TIER RESET`）→ 切回初学榜验证独立（`TIER INDEP`）→ 再重置直至存档清空（`TIER RESET ALL`）。
  - 测试会在开始时按需清空/结束时删除测试补录（测后 `data/notes.json` 应为 `[]`）；若中途失败，检查该文件并手动校正。
  - 截图输出 `/tmp/jigu-shots/`（14–23 号为多课程相关）。
- 控制台报错检查输出末尾的 `ERRORS` 行；全部通过时尾部会打印 `DONE`。
- 注意：后台任务有时会收到 `task-notification ... failed with exit code 143`。这通常是旧 `server.py` 进程被新实例替换时收到 SIGTERM，**不是故障**；用 `lsof -iTCP:8765 -sTCP:LISTEN` 和 `/api/health` 确认单进程 200 即可。

## 10. 已知限制与建议待办

1. **古代汉语课程只有 1 种对照教材**（郭锡良本），且郭本只录到册级范围；王力本只到单元/通论层级（无节级页码细分）。可继续补全郭本分册目录，或增加其他古代汉语教材。
2. **语言学概论已建课**（2026-12-17，cid=`yuyan`，名「语言学概论」）：基准叶蜚声本，对照董秀芳本、索绪尔本（三本扫描件均入库，目录与页码逐页核对；10 个主题单元，对照映射见 `course_yuyan.py`）。索绪尔本为“按主题节选对照”（其目录按绪论/附录/五编分编，与叶本结构差异大，单元映射为大致对应），可按需增补对照教材（如伍铁平/王庆、陈保亚等）。
3. **游国恩、章培恒、马工程《中国古代文学史》只录到编级**；袁行霈本 9 编 87 章已录到章级但无节/页码。可继续据扫描件补到章/节级。
4. **新编本、南帆本、古代文学、现当代文学、古代汉语各本均无页码**（页面已注明待核）；如需页码需找对应扫描件逐页核对。
5. **文学理论**部分单元对部分对照本标为 `A(“未设专章”, 说明)`（如“社会主义时期文学活动”“叙事性作品”“抒情性作品”对韦勒克本、文学原理本等），这是真实结构差异，不是缺失；理由已写在 `course_lilun.py` 的 `UNITS`/`YUANLI` 注释文案中。
6. **星火密钥未配置**，当前问答是本地检索摘要模式；拿到 `SPARK_PASSWORD` 后在页面「接口设置」填入或设环境变量即可，建议在配置后回归一次 `/api/qa`（生成失败会自动回退，不会挂）。
7. **版权口径**：本平台目前仅供本机研习；若要对外部署/公开分享，请先移除 `kb/` 下全部扫描件 PDF、EPUB、论文 PDF（约 740 MB）与 `data/*.json` 里论文全文的可读内容，只保留目录对照与短引。对外发布前务必确认。
8. 工作区**没有版本控制**，建议交接后先 `git init` 并提交当前基线（`.gitignore` 排除 `kb/`、`data/qa_corpus.json` 等大文件），之后改动可追溯。
9. 旧版平台曾在同一端口运行过，旧后台任务的 143 通知会偶发出现，可忽略；若确实需要重启：`lsof -ti tcp:8765 | xargs kill`，再 `python3 server.py`。
10. 小瑕疵：`data/textbook.json` 的 `main` 是旧结构，缺 `year / edition / isbn / short`，因此古典文献学基准本目录页头不显示年份与版次（其余四门均有）。如需补齐，在 `textbook.json` 的 `main` 中加上 `"year": "2003", "edition": "第二版", "short": "张三夕本"` 即可，前端已按这些字段读取。

## 11. 交接验收清单

- [ ] `curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8765/api/health` 返回 `200`。
- [ ] `curl -s http://127.0.0.1:8765/api/meta` 的 `stats`：`courses=7, textbooks=31, units=115, chunks=8523`。
- [ ] 浏览器打开 `http://127.0.0.1:8765/#/compare`，顶部课程条可切换 7 门课程（含「语言学概论」「中国文学批评史」）；任选课程看矩阵、目录、PDF 面板（有 PDF 的教材）。
- [ ] `python3 scripts/build_courses.py` 与 `python3 scripts/build_qa_corpus.py` 可重复执行且不报错（幂等）。
- [ ] `python3 scripts/e2e.py` 输出 `DONE`、`ERRORS` 无报错，`data/notes.json` 为 `[]`。
- [ ] 通读 §10，与需求方确认待办优先级（尤其是是否对外发布）。

---

### 附：常见问题速查

| 现象 | 原因 / 处理 |
| --- | --- |
| 页面切课程后数据不更新 | 浏览器缓存旧 js；硬刷新；确认 `/api/textbook?course=xxx` 返回 200。 |
| 新增教材后矩阵里点了没跳转 | `V(ref, …)` 的 `ref` 没能在该教材目录标题中命中；`assemble` 本应已拦截，若数据是手改 json 则重跑 `build_courses.py`。 |
| 问答搜不到新教材内容 | 没重跑 `scripts/build_qa_corpus.py`，或服务缓存了旧 `qa_corpus`（重启服务）。 |
| 目录页 PDF 打不开 | `kb/textbooks/<key>.pdf` 不存在，或 `<key>` 未加入 `server.py` 的 `TEXTBOOK_PARTS`。 |
| 补录保存报“知识单元不存在” / “课程不存在” | 请求缺 `course` 或 `unit` 不属于该课程；前端 `D.course_id` 应随课程切换更新。 |
| 后台日志出现 exit code 143 | 旧服务实例被替换收到 SIGTERM，正常；确认当前只有一个监听进程且健康检查 200 即可。 |

---

## 12. 中国文学批评史课程（2026-12-17 新增）

- **cid/data**：`piping` / `data/course_piping.json`；脚本 `scripts/course_piping.py`（课程数据，18 个章级单元 × 6 种对照/7 册映射）+ `scripts/course_piping_toc.py`（七册目录，自动生成后人工修补）。
- **基准本**：张少康《中国文学理论批评史教程》（修订本，北京大学出版社 2011 年第 2 版，354 页，ISBN 978-7-301-19026-5）——以 18 章为 18 个单元（k1–k18），单元骨架直接用基准目录的节（62 节）。
- **对照本（6 种/7 册）**：`wangshang`/`wangxia`（王运熙、顾易生《中国文学批评史新编》第 2 版，上册 18 章 56 节、下册 15 章 56 节）、`luoshang`/`luoxia`（罗根泽《中国文学批评史》，上册 4 篇 25 章 201 节、下册 2 篇 16 章 157 节）、`huanglin`（黄霖主编马工程本，绪论 + 5 章 27 节 78 目）、`guoshaoyu`（郭绍虞《中国文学批评史》全二册，EPUB，41 章 86 节 158 目，无页码）。
- **目录来源**：6 本 PDF 无文本层，用 PyMuPDF 渲染 + macOS Vision OCR（`/tmp/ocrbin`）+ 目视核对；OCR 错字已人工修正（罗根泽若干节号错位 `四四/八一/四二/九四六` 等已改；黄霖若干子目错字已改）。
- **原书文件**：`kb/textbooks/zsk.pdf`（54.7 MB）、`ws.pdf`（23.6 MB）、`wx.pdf`（33.1 MB）、`ls.pdf`（151.5 MB）、`lx.pdf`（133.5 MB）、`hl.pdf`（80.1 MB）、`gsy.epub`（1.4 MB）；`server.py` 的 `TEXTBOOK_PARTS` 已加入 `zsk/ws/wx/ls/lx/hl/gsy`（`/files/textbook/gsy` 走 `.epub` 分支，MIME `application/epub+zip`）。
- **书影**：`web/covers/{zsk,wangshang,wangxia,luoshang,luoxia,huanglin,guoshaoyu}.jpg`（305×420，PDF 第 1 页裁切 / EPUB cover.jpeg），`textbook.js` 的 `BOOK_COVERS` 已登记 7 个 id（基准本 key 用 `zhangshaokang`，文件是 `zsk.jpg`）。
- **接入点**：`build_courses.py` 已 import 并排在 order=7；`qa.js` 增加 1 条批评史建议问题（建议卡变为 10 条，e2e 断言已同步）；`index.html`/`qa.js`/`server.py` 中“六门课程”文案已改“七门课程”；`scripts/e2e.py` 循环加入 `("piping", 7, 18, 7)`，并在循环后先切回 `yuyan` 再跑语言学特化断言；`build_qa_corpus.py` 已重建（8523 条切片，教材对照 658）。
- **验证**：`python3 scripts/e2e.py` 通过（`DONE: all e2e checks passed`，`ERRORS final: []`），截图 `18-piping-matrix.png`、`19-piping-toc.png`、`19b-piping-tier.png` 在 `/tmp/jigu-shots/`。

---

## 13. 对照视图改为「自选 2–3 种横向对比」（2026-12-18）

- **需求**：去掉「基准教材」概念，用户在每门课内任选 2–3 种教材横向对比。
- **前端 `web/js/textbook.js`**：
  - `state.picks` + `pickKey()`（`jigu.cmp.pick.<course>`）→ `ensurePicks/savePicks/pickedIds/pickedBooks/togglePick`；默认选 `bookOrder()` 前 3 种（教材只有 2 种的 `gudaihanyu` 全选）；切换时至少留 2 种、最多 3 种，越界 `App.toast` 提示。
  - `pickBarHtml()/bindPick()`：主题对照、结构对照两页顶部的 `.pick-bar` 自选条（`.pick-chip.on[data-pick]`），选满 3 个再点第 4 个不生效。
  - 主题对照：去掉「基准本骨架」独立块与「N 种对照教材怎么放」，合并为「同一主题，各家怎么放」——只渲染选中的书；选到主线教材时用 `mainUnitCard(u)`（内部仍是 `.base-sec` 骨架），其余用 `companionCard()`；「其他教材与专著」不受选择影响。
  - 结构对照：`books = pickedBooks()`；概览卡 `.cmp-card`、矩阵列、`.skel-col` 都只按所选教材渲染；`mx-tally` 分母为所选数；去掉 `.cc-tag`「基准」。
  - 教材目录 `renderToc` 去掉「基准」小标与 `.base-mark`「基准教材」；`bookById(main)` 的 `edition` 不再拼前缀；`renderTier/bookCardHtml` 去掉 `.bk-base`「基准」丝带和 `has-base`。
  - 样式：`web/css/app.css` 新增 `.pick-bar/.pick-lead/.pick-chips/.pick-chip/.pick-dot/.pick-hint`、`.mcard .base-card` 去边框；移动端 chips 横滑、隐藏 hint。
- **文案**：`data/courses.json`、`data/textbook.json`、`data/course_*.json` 及各 `scripts/course_*.py` 的「为基准，对照」改为「为主线，同时对照」；`booklist_editions` 的 `tag` 由「基准教材」改「教材」；`data/textbook.json` 的 `main.short` 补「张三夕本」。
- **e2e**：默认卡片数改为 `min(3, 教材数)`、矩阵列数 = 所选数 + 1；`scripts/e2e.py` 在古文献学结构对照后新增自选交互断言（满 3 不可加、取消成 2 种后矩阵 3 列 / 骨架 2 列、再换回 3 种并校验 `localStorage`）。`python3 scripts/e2e.py` 全绿（`DONE: all e2e checks passed`、`ERRORS final: []`）。

---

## 14. 更名「文衡」与 GitHub Pages 静态部署（2026-12-18）

- **更名**：站点品牌由「稽古」改为「文衡」（只换站点品牌，仓库名仍为 `jigu`）。改动处：`web/index.html`（title/meta/品牌印「衡」）、`web/js/core.js`（页签后缀）、`web/css/app.css` 注释、`server.py`（`APP_NAME`、问学 system prompt）、`README.md`、`HANDOVER.md`。
- **GitHub**：<https://github.com/sitting-forgetting/jigu>，默认分支 `main`；Pages 源为 `main` 的 `/docs`，站点 <https://sitting-forgetting.github.io/jigu/>。仓库已 `.gitignore` 掉 `kb/`（1.2G 扫描件/PDF）、`data/settings.json`（含星火密钥）、`data/notes.json`、`.workbuddy/`。
- **静态演示版**（`scripts/build_pages.py` → `docs/`，约 15 MB）：
  - `web/js/static-api.js`：页面注入 `window.__JIGU_STATIC__=true` 后，`App.api` 改走静态实现——`/api/meta|courses|textbook` 读 `docs/api/*.json`；`/api/textbook/note[-/del]` 存 `localStorage["jigu.notes.<course>"]`；`/api/qa` 用浏览器内 BM25（同 `server.py` 算法）检索 `docs/api/qa_corpus.json`，`mode: "local"`，不调用星火。
  - `docs/index.html` 由 `web/index.html` 生成：`/static/` 改相对路径 `./`，加载 `static-api.js` 并设置静态标记，侧栏文案改为静态演示说明；`textbook.js` 中 `/static/covers/` 改为 `./covers/`。
  - `build_pages.py` 生成 `textbook_<course>.json` 时剥离 `main.pdf`、`companions[].pdf`、`units[].papers`、`resources`（静态版不含原书/论文 PDF，「翻阅原书」与延伸论文入口自动隐藏）；`meta.json` 的 settings 置为未配置星火。
  - 静态模式下 `core.js` 的「接口设置」只显示说明弹窗；`qa.js` 的 modeHint 与来源弹窗隐藏「查看论文原文 PDF」。
- **验证**：本地 `python -m http.server` 子路径 `/jigu/` 与线上 `https://sitting-forgetting.github.io/jigu/` 均用无头 Chromium 验证通过：品牌「文衡」、10 条建议、问学本地检索 6 条出处、对照默认 3 本 / 矩阵 4 列、选书排行原书书影加载、控制台零报错（截图 `/tmp/jigu-shots/30-static-ask.png`、`31-static-compare.png`、`32-live-compare.png`）。
- **更新线上版**：改完代码/数据后 `python3 scripts/build_pages.py && git add -A && git commit -m "..." && git push`。

---

## 15. 线上星火问答：Cloudflare Worker 代理（2026-12-18）

- **Worker**：`worker/spark-worker.js` + `worker/wrangler.toml`，已部署到 <https://wenheng-spark-proxy.zhaoxingz886.workers.dev>（Worker 名 `wenheng-spark-proxy`）。密钥用 `wrangler secret put SPARK_API_KEY` 存在 Cloudflare 加密变量里，不入仓库。
  - 路由：`GET /health`；`POST /qa`（或 `/api/qa`），请求体 `{question, history[], hits[]}`；Worker 组装 system+history+资料上下文，调 MaaS `spark-x2.6`（`enable_thinking:false`, `temperature:0.25`），返回 `{answer, model, ms}`。
  - 防护：`Origin` 白名单（默认 `https://sitting-forgetting.github.io` + 本地 8898，可用 `ALLOWED_ORIGINS` 扩展）；问题 ≤500 字、最多 5 条材料；isolate 内按 IP 30 次/分钟限流；无 Origin 的 curl 请求仍会放行（Worker URL 不要公开传播）。
- **静态前端**：`web/js/static-api.js` 在命中语料后若 `window.__JIGU_WORKER_URL__` 存在，就把前 5 条材料 POST 给 Worker，成功则 `mode:"spark"`（标签「星火生成」），失败自动回退本地摘要并注明原因（`local-fallback`）；`scripts/build_pages.py` 从根目录 `static-config.json` 读取 `worker_url`/`spark_model` 注入 `docs/index.html` 与 `docs/api/meta.json`（`has_spark:true`）。
- **当前配置** `static-config.json`：`{"worker_url":"https://wenheng-spark-proxy.zhaoxingz886.workers.dev","spark_model":"spark-x2.6"}`。
- **验证**：Worker `/health` OK；带生产 Origin 的 `/qa` 返回星火生成答案（约 4s）；错误 Origin 返回 403；线上 Pages 旧地址已更新，问学问答标签为「星火生成」。
- **重部署**：`cd worker && npx wrangler@4 deploy`（改 key：`npx wrangler@4 secret put SPARK_API_KEY`）；换 Worker 地址后改 `static-config.json` 再 `python3 scripts/build_pages.py` 并推送。


---

## 16. 知识库多源扩容与双层语料架构（2026-12-31）

### 16.1 为什么做两层
姚建彬老师《关于〈比较文学概论〉讲义的说明》明确写“讲义不得分享给第三方”，而 GitHub 仓库是公开的，故不能把私有语料放进 `data/qa_corpus.json` 再只在导出 `docs/` 时过滤。最终方案：
- **公开层**：`data/qa_corpus.json` 只含公开块（2,459 块，约 5.03 MB）：教材对照 658、研究论文 700、复习问答 980（6 门专业课剔除讲义来源题后的题，不含习概）、课堂笔记 121（用户整理的 `文选精读笔记.md` 切块，附核对纸本《文选》提示）。13 个 `meta.subject`。
- **私有层**：`data/local_corpus.json` 只存本机（2,240 块，已 gitignore）：讲义出处复习题 111、课程讲义 346、教材正文 1,307、课堂录音 40（ima 同步到 Obsidian 的 7 篇精修纪要，已剔除串课段落）、课件要点 220、课堂笔记 216。`.gitignore` 已忽略，**切勿 `git add -f`**。
- **合并**：`server.py` `RAG.ensure()` 启动时合并两份并重排 `id`，共 4,699 块。`build_pages.py` 用公开 `qa_corpus.json` 的 counts 覆盖公网 `meta.json`。

### 16.2 检索、生成与前端
- 本地与静态 `RAG.search` / `qa_answer` 支持 `subject`、`source` 过滤；`/api/qa` 请求体可加 `subject`、`source`。
- 本地星火 system prompt 限定检索范围、课堂口径优先、容错 OCR/转写同音错字（“凤间/民间”“意志文明/异质文明”）、正文约 700 字。星火 `stream:false` 非流式生成约 20–45 秒，测试等待超时需 90 秒。
- 本地测静态版星火跨域需用 **8898 端口**（Worker Origin 白名单）。
- 前端：筛选器、8 张带 `data-subject` 推荐卡、8 类来源徽章、Markdown 转义后渲染（粗体/标题/列表/`[资料n]`）、`meta.tb_course` 非对照块显示「查看本课教材对照 →」。
- 手机端防撑宽：聊天态 `.composer::before` 原为 `left:-44px; right:-44px` 绝对定位渐变背景，伪元素会把视口撑到 417px+。已改为 `left:-12px; right:-12px` 并加 `html, body { overflow-x: clip; }`（`clip` 不破坏 `position: sticky`）。

### 16.3 语料重建
`/usr/bin/python3 scripts/build_kb_corpus.py`（幂等：只从 `qa_corpus.json` 保留 `meta.kind in ("textbook","paper")` 的 1,358 块基座，其余重新生成），跑完再跑 `python3 scripts/build_pages.py`。
- 依赖部分 `/tmp` 缓存（`/tmp/quiz_build/final_bank.json`、`folk_ch/`、`etwx_jiangyi_pages.json`、`ling_pages.json`、`/tmp/cl_new/full_txt/`、`/tmp/ocr_tool/comp_book_ocr.json`、`book_ocr_all.json`），若 `/tmp` 被清需从原始材料重新提取。`data/local_corpus.json` 已生成在仓库中，不受 `/tmp` 清理影响。
- Obsidian 库路径读 `~/Library/Application Support/obsidian/obsidian.json`；iCloud dataless 文件由脚本 `ensure_local()` 执行 `brctl download` 并轮询 `st_blocks>0`。

### 16.4 测试、Git 与 Pages 队列
- 回归：先起 `PORT=8765 python3 server.py`，再 `python3 scripts/e2e.py`（期望 `DONE: all e2e checks passed`）。
- 提交前确认不含 `data/local_corpus.json`、`data/settings.json`、`data/notes.json`、`kb/`。本机 token 在 osxkeychain（无 `workflow` scope）。
- GitHub Pages：`8c8b93d` 的 run `52789945340` 自 `2026-12-30T16:18:09Z` 起一直 `PENDING/Waiting`（未分到 runner）。避免手动频繁 `POST /pages/builds`；push 新 commit 会自动触发新 run 替换旧 run。

## 17. 整合「期末刷题本」（侧边栏「刷题」标签页）
- 源文件：`web/quiz.html` 直接复制自 `/Users/zhangzhaoxing/Doubao/chats/2026-12-28/new-chat/期末刷题本.html`（7 科 1,208 题自包含单文件，刷题本更新后重新 `cp` 覆盖此文件并跑 `build_pages.py` 即可）。公网 `quiz.html` 与本机 `data/` 问学语料的公开/私有分层互不影响（刷题本原已在妙搭公开发布）。
- 嵌入方式：`web/index.html` 新增 `data-nav="quiz"` 导航项与 `<main>` 之外的常驻 `<section id="quiz-embed">`（内含 `<iframe data-src="quiz.html">`）；`web/js/core.js` 的 `App.route` 对 `name === "quiz"` 单独分支：首次进入才给 iframe 设 `src`，之后切到其他标签页只设 `hidden` 不销毁 DOM，模拟考与作答状态不丢。CSS 必须保留 `.quiz-embed[hidden] { display: none; }`（否则 flex 会覆盖 `hidden`）。
- 路由与构建：`server.py` 显式支持 `/quiz.html`；`scripts/build_pages.py` 把 `web/quiz.html` 复制到 `docs/quiz.html`（GitHub Pages 子路径 `/jigu/quiz.html`，iframe 用相对路径 `quiz.html` 两端兼容）。
- 进度说明：localStorage 按浏览器源隔离。妙搭旧链接的刷题进度不会自动出现在文衡里，可用刷题本首页的「导出进度备份 / 导入备份」迁移一次；之后文衡内的进度自动留在文衡所在域名下。

## 18. 语义向量混合检索（向量化）
- 模型：`bge-small-zh-v1.5` 量化 ONNX（`Xenova/bge-small-zh-v1.5`，23MB，512 维，CLS 池化 + L2 归一化，**短查询不加检索前缀**——实测去前缀短查询聚焦度更高）。模型与 `vocab.txt` 放在 `web/vendor/bge/`，onnxruntime-web 1.18.0 运行库在 `web/vendor/ort/`（单线程 `numThreads=1`，避开 GitHub Pages 无 COOP/COEP 的 SharedArrayBuffer 限制）。
- 向量文件：`data/qa_vec.f32`（公开 2,459 块 × 512，float32 顺序与 `qa_corpus.json` 严格一致，入 git 并复制到 `docs/api/qa_vec.f32`）；`data/local_vec.f32`（本机私有 2,240 块，顺序与 `local_corpus.json` 一致，已加入 `.gitignore` 绝不提交）。若重建语料，须先删除 `~/.cache/jigu-rag/*.parts` 缓存目录再跑 `~/.cache/jigu-rag/venv/bin/python scripts/build_vectors.py`。
- 推理环境：独立 venv 在 `~/.cache/jigu-rag/venv`（Python 3.13 arm64，含 numpy、onnxruntime；venv 缺失时用环境变量 `JIGU_VEC_PY` 指定装有这两包的 Python）。
- 本机链路：`server.py` 的 `VecBridge` 拉起常驻子进程 `scripts/vec_query_worker.py`（管道传 JSON 行，8 秒超时，故障自动重试 1 次后降级关键词检索），worker 一次矩阵点积返回 Top 200 向量候选及 BM25 前 30 块的余弦值。
- 公网链路：`web/js/vec-browser.js` 提供 JS 版 WordPiece 分词（与 `scripts/vec_tokenizer.py` 20 组用例逐 token ID 验证一致）和 onnxruntime-web 推理，模型与矩阵仅在进入「问学」页时懒加载；本机版不触发浏览器模型下载。同一 query 两端余弦值四位小数吻合。
- 融合公式（两端一致）：BM25 候选取 `kw >= 0.18*top_bm` 前 200，向量候选取余弦 `>=0.50` 前 200，准入需 `kw>0` 或 `sim>=0.53`；`final = 0.6*kw_norm + 0.4*vec_norm`（`kw_norm=kw/top_bm`，`vec_norm=clamp((sim-0.50)/0.30, 0, 1)`）。接口返回 `retrieval`（`hybrid`/`keyword`），来源项带 `vec_sim`（前端显示「余弦 x.xxx」徽章）。

## 19. 概念搜索百科词条化（定义优先、教材对比后置）

用户反馈搜「审美意识形态」等概念时，回答首段变成“基准本在哪一章、下设几节”，而非概念定义。根因与改造如下：

1. **根因**
   - `教材对照` 中 258 块是纯目录页码块（含 ≥4 个 `（p.`），400 块是主题/教材位置映射块（`theme_map`）。它们标题与概念同名、关键词密度高，BM25 和向量都把它们顶进前 6，挤掉正文。
   - 本机语料原来没有童庆炳《文学理论教程》正文 OCR；公开库也完全没有文学理论的概念释义材料。
   - 1,302 块 OCR 文本汉字间夹空格/换行，导致中文 bigram 分词漏词。
2. **语料补充**
   - 用 macOS Vision 对 `kb/textbooks/tqb.pdf`（425 页纯扫描）全书 OCR，缓存于本机 `~/.cache/jigu-rag/tqb_book_ocr.json`，由 `scripts/merge_tqb_ocr.py` 去页眉页脚/目录页、拼段并按章节状态切成 405 块「教材正文」追加进**本机私有 `data/local_corpus.json`**（`meta.subject="文学理论"`，块含 `meta.pdf_page`，前端弹窗可直接打开 `/files/textbook/tqb#page=N` 原页）。`build_kb_corpus.py` 末尾已自动挂载该合并，全量重建也不会丢。
   - 从这 405 块教材正文提炼 72 个文学理论核心概念的精炼百科词条（`data_src/concept_entries.json`，入 git，改写性释义非原文照抄），以 `source="概念词条"` 写入公开 `qa_corpus.json`（`build_kb_corpus.py` 的 `build_concept_entries()` 已挂载）。`build_kb_corpus.py` 重建 `qa_corpus.json` 后须重跑 `scripts/build_vectors.py` 保持向量矩阵行序一致。
3. **检索与重排（两端同构）**
   - `server.py` 的 `clean_cjk` / `static-api.js` 与 `build_vectors.py` 对索引分词与向量编码输入统一去除「汉字+空白+汉字」中的空白（展示原文不动）。
   - 内容角色 `content_role`（JS 为 `JiguVec.contentRole`）：`concept_entry`（概念词条）、`term_qa`（名词解释）、`book_body`（教材正文）、`lecture`（讲义/笔记/课件）、`quiz`、`rec`、`paper`、`theme_map`（真·跨教材主题对比映射：`tab="units"`、带 `unit` 且含“各家教材如何处理同一主题”的正文，共 63 块）、`toc`（其余全部目录页码块、章节小目录与全书概览导读块）。
   - 概念型查询由 `is_concept_query` 判定（短术语、“什么是X/简述X/概念内涵”等；排除问“教材对比/第几章/页码”的查询；“比较文学变异学”不会被误判为动词比较）。
   - `rerank_concept` / `JiguVec.rerank`：输入全量融合候选池（`JiguVec.fuse` 返回全量 `scored`），按角色权重 + 标题命中加成 + “X，是指”定义句式加成重排。**前 5 位给概念词条/教材正文/名词解释/讲义问答（同一教材小节标题的正文块最多 3 条；非同名标题的词条类降权），第 6 位放 1 条 `theme_map` 教材对比参考；`toc` 纯目录块不进概念结果**（除非用户明确问章节页码，此时目录页码块排最前）。普通非概念查询也不让 `toc` 挤占前 6。
   - 问答统一 `topk=6`（5 条概念释义 + 1 条教材对照，卡片与星火引用 [资料1]–[资料6] 一一对应）。
4. **生成提示词**
   - 概念型走百科词条结构：首段独立给完整定义（不加“综合回答”等标题，不以章节目录开头）→ 2–4 个实质内涵小标题/分点 → 最后一个小节「教材对照与位置」（仅当上下文有对照参考时写，篇幅 ≤ 1/5）。上下文给星火时给每条标 `【概念词条标准释义】`/`【教材对照参考（只供最后对照小节用）】` 等标签。
   - 本机走 `server.py` `qa_answer`；公网走 Cloudflare Worker（`worker/spark-worker.js`），前端在 `/qa` body 里传 `concept: true` 与每项 `role_label`，Worker 支持 `concept` 时取 6 条材料并用 `CONCEPT_SYSTEM_PROMPT`。Worker 已部署至 `https://wenheng-spark-proxy.zhaoxingz886.workers.dev`。
   - 概念型回答首段带浅金底导语样式（`.answer-card.is-concept`）。


### 2026-12-31 全库百科词条化升级（842 概念 / 1,684 卡 / 12 科目）
- 源数据：`data_src/concept_cards_all.json`（1,684 张卡、842 个独立 term，无类书词条）。包含：童庆炳《文学理论教程》72 概念双段卡、全题库 275+ 名词解释参考答案直转标准定义卡、各科核心概念/流派/著作补充种子（星火 spark-x2.6 生成 `[定义]`+`[详解]` 双段，0 失败）。同 term 跨科目不重复建卡，改为把科目并入 `meta.subjects` 数组实现跨科共享。
- 入库：`scripts/apply_concept_cards.py` 以 `source="概念词条"` 全量替换公开库中的旧 `concept_entry` 块，公开库共 4,143 块，全量重算 `data/qa_vec.f32`（4143×512，8.08 MB）并同步 `data/vec_meta.json`；本机合并私有库（含童庆炳 405 块等 1,716 块教材正文 OCR，已清洗汉字间空格）共 6,788 块（私有库不入 git）。
- 跨科过滤：`meta.subject == subject or subject in meta.subjects` 已同步到 `server.py` `_in_scope`、`scripts/vec_query_worker.py`、`web/js/static-api.js`、`web/js/vec-browser.js` 共 4 处；重排 `subjects` 加权与 exact_title 1.65 加成一致。
- 概念重排确定性分层（`server.py` `rerank_concept` 与 `vec-browser.js` `rerank`）：① `own_def`（本概念 def 词条）保底第 1 → ② `own_detail`（同概念内涵例证卡）第 2 → ③ `other_mat`（非 `concept_entry` 的教材正文、讲义、复习问答等实质材料，最多 3 张，同名原题库 `term_qa` 块 adj×0.5 避免与第 1 卡重复）→ ④ `theme_map` 教材对照卡收尾；邻近概念词条 `near_entry` 仅在用户主动筛选 `source="概念词条"` 时补位，不再硬塞进「六书」等查询的第 3–5 卡。
- 提示词与 Worker：`CONCEPT_SYSTEM_PROMPT`（`worker/spark-worker.js`）与 `server.py` `concept_system_prompt` 首段兼容概念、流派、人物、著作（如「审美意识形态」「浪漫主义」「文心雕龙」），无对照材料时不强行写对照小节。Worker 因 `npx wrangler` 卡死改用 Cloudflare REST API PUT multipart 部署（`keep_bindings:["secret_text"]` 保留 `SPARK_API_KEY` 等密钥，bindings 内切勿重复声明 `secret_text` 否则报 10021）。
