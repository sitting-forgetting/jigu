#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""文衡「问学」知识库扩容脚本（幂等，可重复运行）。

产出两份互不混杂的语料：
  1. data/qa_corpus.json   —— 公开语料（可提交 git / 上 GitHub Pages）：
       · 原有「教材对照」「研究论文」切片（补充 meta.subject 供课程筛选）
       · 新增「复习问答」（6 门专业课已校对考点问答，剔除讲义原题大段直引项）
       · 新增「课堂笔记」中的《文选精读笔记》（个人整理，古代篇目原文属公版）
  2. data/local_corpus.json —— 本机私有语料（已加入 .gitignore，绝不提交、不上公网）：
       · 课程讲义（姚建彬 2026 比较文学讲义、儿童文学讲义）
       · 课堂录音（ima 课堂录音纪要精修稿，已剔除串录公共课段落）
       · 教材正文（马工程《比较文学概论》、董秀芳《语言学引论》OCR、民间文学教材书页）
       · 课件要点（语言学 L1–L9 课件、外史重点与章节概要、比较文学学科史）
       · 课堂笔记（外史作家专题与课堂笔记 PDF、儿童文学课堂速记、语言学学习笔记）

本地 python3 server.py 自动合并两份文件建索引；GitHub Pages 只发布 qa_corpus.json。
"""
import ast
import collections
import glob
import json
import os
import re
import subprocess
import sys
import time
import zipfile
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")

YC_PATH = "/tmp/quiz_build"
OCR_DIR = "/tmp/ocr_tool"
JIGU_TXT = "/tmp/cl_new/full_txt"
DESK = "/Users/zhangzhaoxing/Desktop/大三上"
OBSIDIAN = "/Users/zhangzhaoxing/Documents/Obsidian Vault/大三上"
WX = ("/Users/zhangzhaoxing/Library/Containers/com.tencent.xinWeChat/Data/Documents/"
      "xwechat_files/wxid_bvjafxxtikut12_288b")

COURSE_ORDER = [
    "比较文学概论", "语言学", "文选精读", "外国文学史（二）", "民间文学概论", "儿童文学导论",
    "古典文献学", "文学理论", "古代文学", "现当代文学", "古代汉语", "文学批评史", "文献学与数字人文",
]

TB_COURSE_TO_SUBJECT = {
    "gudwen": "古典文献学", "lilun": "文学理论", "gudai": "古代文学",
    "xiandangdai": "现当代文学", "gudaihanyu": "古代汉语", "yuyan": "语言学", "piping": "文学批评史",
}


def ensure_local(p):
    if not os.path.isfile(p):
        return False
    st = os.stat(p)
    if st.st_blocks > 0:
        return True
    try:
        subprocess.run(["brctl", "download", p], capture_output=True, timeout=20)
    except Exception:
        pass
    deadline = time.time() + 45
    while time.time() < deadline:
        try:
            if os.stat(p).st_blocks > 0:
                return True
        except OSError:
            pass
        time.sleep(1.5)
    return os.path.isfile(p)


def read_text(p):
    if not ensure_local(p):
        return ""
    try:
        with open(p, "rb") as f:
            raw = f.read()
    except OSError:
        r = subprocess.run(["/bin/cat", p], capture_output=True, timeout=30)
        raw = r.stdout
    return raw.decode("utf-8", errors="ignore")


def docx_text(p):
    if not ensure_local(p):
        return ""
    try:
        with zipfile.ZipFile(p) as z:
            root = ET.fromstring(z.read("word/document.xml"))
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        paras = []
        for para in root.findall(".//w:p", ns):
            t = "".join(x.text or "" for x in para.findall(".//w:t", ns))
            if t.strip():
                paras.append(t.strip())
        out = "\n".join(paras)
        if len(out) >= 50:
            return out
    except Exception:
        pass
    # 老版 doc 或非标准 docx：尝试 macOS 自带 textutil
    try:
        r = subprocess.run(["textutil", "-convert", "txt", "-stdout", p],
                           capture_output=True, timeout=40)
        return r.stdout.decode("utf-8", errors="ignore")
    except Exception:
        return ""


def pdf_pages(p):
    """用 pdftotext 提取并按 formfeed 分页，返回 [(pdf页码, 文本), ...]。"""
    r = subprocess.run(["pdftotext", p, "-"], capture_output=True, timeout=60)
    raw = r.stdout.decode("utf-8", errors="ignore")
    pages = []
    for i, t in enumerate(raw.split("\x0c"), 1):
        pages.append((i, t))
    return pages


def clean_lines(text, drop_short=0):
    if isinstance(text, str):
        raw_lines = text.split("\n")
    else:
        raw_lines = list(text or [])
    lines = []
    for ln in raw_lines:
        ln = re.sub(r"[\ue000-\uf8ff]", "", ln or "")
        ln = ln.strip()
        if not ln:
            continue
        if re.fullmatch(r"[\s\-—–_=·•\d]{1,5}", ln) and drop_short:
            continue
        lines.append(ln)
    return lines


def join_para(lines):
    """把 OCR 换行合并成自然段：句末标点结尾才换行，其余拼接（去掉中文间多余空格）。"""
    if not lines:
        return ""
    buf = ""
    for ln in lines:
        ln = ln.replace("**", "").strip()
        is_bullet = bool(re.match(r"^[-*]\s+", ln))
        ln = re.sub(r"^[-*]\s+", "", ln)
        if not buf:
            buf = ln
        else:
            # 前一行以句末/冒号标点结尾，或当前行像新标题（一、（一）第X节），则换行
            if is_bullet or re.search(r"[。！？；!?：:]$", buf) or re.match(r"^(?:[一二三四五六七八九十]+[、.]|（[一二三四五六七八九十\d]+）|\d+[.、]|\([一二三四五六七八九十\d]+\)|第[一二三四五六七八九十\d]+[章节讲编]|#+\s)", ln):
                buf += "\n" + ln
            else:
                # 中文之间拼接，英文单词间保留一个空格
                sep = " " if (buf[-1].isascii() and buf[-1].isalnum() and ln[0].isascii() and ln[0].isalnum()) else ""
                buf += sep + ln
    return re.sub(r"\n{3,}", "\n\n", buf).strip()


def strip_boilerplate(pages_texts, ratio=0.22):
    """pages_texts: {pg: text}，删除在超过 ratio 比例页面重复出现的短页眉/页脚行。"""
    total = max(1, len(pages_texts))
    freq = collections.Counter()
    per_page = {}
    for pg, t in pages_texts.items():
        lns = set(x.strip() for x in t.split("\n") if 0 < len(x.strip()) <= 48)
        per_page[pg] = lns
        for x in lns:
            freq[x] += 1
    boiler = {x for x, n in freq.items() if n >= max(4, int(total * ratio))}
    # 邮箱、北京师范大学封面头也视作噪声
    out = {}
    for pg, t in pages_texts.items():
        lns = []
        for x in t.split("\n"):
            s = x.strip()
            if not s:
                continue
            if s in boiler:
                continue
            if re.fullmatch(r"(?:[\w.\-]+@[\w.\-]+|北京师范大学|北京師範大學|1902|N\d{1,3}|\d{4})", s):
                continue
            lns.append(s)
        out[pg] = "\n".join(lns)
    return out


def pack_pages(pages, min_chars=420, max_chars=960):
    """pages: [(pg, text)] 已按顺序排列。返回 [(p_start, p_end, joined_text), ...]。"""
    segs = []  # 先把超长页切开成 (pg, piece)
    for pg, txt in pages:
        txt = txt.strip()
        if not txt:
            continue
        if len(txt) <= max_chars:
            segs.append((pg, txt))
        else:
            cur = ""
            for part in re.split(r"(?<=[。！？；\n])", txt):
                if not part:
                    continue
                if len(cur) + len(part) > max_chars and cur:
                    segs.append((pg, cur.strip()))
                    cur = part
                else:
                    cur += part
            if cur.strip():
                segs.append((pg, cur.strip()))

    blocks = []
    cur_txt = ""
    p_start = p_end = None
    for pg, piece in segs:
        if not cur_txt:
            p_start = p_end = pg
            cur_txt = piece
        else:
            if len(cur_txt) + len(piece) + 1 <= max_chars and (len(cur_txt) < min_chars or p_start == pg):
                cur_txt += "\n" + piece
                p_end = pg
            elif len(cur_txt) < min_chars * 0.55 and len(cur_txt) + len(piece) + 1 <= int(max_chars * 1.35):
                cur_txt += "\n" + piece
                p_end = pg
            else:
                blocks.append((p_start, p_end, cur_txt))
                p_start = p_end = pg
                cur_txt = piece
    if cur_txt.strip():
        blocks.append((p_start, p_end, cur_txt))
    return blocks


def find_heading(text, fallback, limit=24):
    for ln in text.split("\n"):
        s = ln.strip()
        if 4 <= len(s) <= 22 and "姚建彬" not in s and "师范大学" not in s and not s.endswith("。") and not s.endswith("，"):
            if re.match(r"^(?:第[一二三四五六七八九十\d]+[章节讲]|[一二三四五六七八九十]+[、.]|（[一二三四五六七八九十\d]+）|[\u4e00-\u9fff]{2,14}$)", s):
                return s
    s = re.sub(r"\s+", " ", text.strip())[:limit]
    return (s + "…") if s else fallback


def loc_pages(prefix, a, b):
    return prefix + (" P.{}".format(a) if a == b else " P.{}–{}".format(a, b))


def mk_chunk(source, sub, title, loc, text, meta):
    m = dict(meta or {})
    m.setdefault("local_only", True)
    return {"source": source, "sub": sub, "title": title[:80], "loc": loc[:90], "text": text.strip(), "meta": m}


# ================================================================ 各来源构建
def build_quiz(public_out):
    bank = json.load(open(os.path.join(YC_PATH, "final_bank.json"), encoding="utf-8"))
    type_names = {"single": "单选", "multi": "多选", "blank": "填空", "term": "名词解释", "short": "简答", "essay": "论述"}
    n_all = n_pub = 0
    for subj_obj in bank:
        subj_title = subj_obj["title"]
        subject = "语言学" if subj_obj["key"] == "ling" else subj_title
        labels = subj_obj.get("typeLabels") or {}
        for it in subj_obj.get("items", []):
            origin = str(it.get("origin") or "")
            is_local_only = "讲义" in origin
            n_all += 1
            # 选择题展开选项
            opts_raw = it.get("opts")
            opts = []
            if opts_raw:
                try:
                    opts = list(ast.literal_eval(opts_raw)) if isinstance(opts_raw, str) else list(opts_raw)
                except Exception:
                    opts = []
            ans_raw = str(it.get("ans") or it.get("ansText") or "").strip()
            ans_letters = []
            if opts and ans_raw.startswith("["):
                try:
                    ans_letters = list(ast.literal_eval(ans_raw))
                except Exception:
                    ans_letters = []
            elif opts and ans_raw in list("ABCDEFGH"):
                ans_letters = [ans_raw]

            tname = labels.get(it.get("type"), type_names.get(it.get("type"), "问答"))
            parts = ["【{}·{}】{}".format(tname, origin, str(it.get("q") or "").strip())]
            if opts:
                for idx, op in enumerate(opts):
                    parts.append("{}．{}".format(chr(65 + idx), str(op).strip()))
            if ans_letters:
                ans_text = "；".join("{}．{}".format(chr(65 + ord(c[0]) - 65), opts[ord(c[0]) - 65])
                                    for c in ans_letters if isinstance(c, str) and "A" <= c[0] <= "H" and ord(c[0]) - 65 < len(opts))
                parts.append("参考答案：{}（{}）".format(ans_raw, ans_text) if ans_text else "参考答案：" + ans_raw)
            elif ans_raw and ans_raw != "[]":
                parts.append("参考答案：" + ans_raw)

            pts = it.get("points")
            if pts:
                try:
                    pl = list(ast.literal_eval(pts)) if isinstance(pts, str) else list(pts)
                    pl = [str(x).strip() for x in pl if str(x).strip()]
                    if pl:
                        parts.append("得分要点：" + "；".join(pl))
                except Exception:
                    pass
            exp = str(it.get("exp") or "").strip()
            if exp:
                parts.append("解析与课堂提示：" + exp)
            src = str(it.get("src") or "").strip()
            if src:
                parts.append("依据与页码：" + src)

            yrs = it.get("years")
            yr_list = []
            if yrs:
                try:
                    yr_list = list(ast.literal_eval(yrs)) if isinstance(yrs, str) else list(yrs)
                except Exception:
                    pass
            yr_str = "、".join(str(y) for y in yr_list if str(y).strip())
            loc_parts = []
            if yr_str:
                loc_parts.append(yr_str + ("年真题" if yr_str.endswith(("0", "1", "2", "3", "4", "5", "6", "7", "8", "9")) else ("真题" if "真题" not in yr_str else "")))
                if origin != "真题":
                    loc_parts.append(origin)
            else:
                loc_parts.append(origin)
            loc_parts.append(tname)
            if src:
                loc_parts.append(src[:38])

            q_clean = re.sub(r"\s+", " ", str(it.get("q") or "")).strip()
            title = q_clean[:34] + ("…" if len(q_clean) > 34 else "")
            ch = mk_chunk("复习问答", subject, title, " · ".join(loc_parts), "\n".join(parts), {
                "kind": "quiz", "subject": subject, "origin": origin,
                "years": yr_list, "local_only": is_local_only,
            })
            if is_local_only:
                LOCAL_EXTRA.append(ch)
            else:
                PUBLIC_EXTRA.append(ch)
                n_pub += 1
    print("复习问答：共 {} 题（公网 {}，讲义专属仅本地 {}）".format(n_all, n_pub, n_all - n_pub))


def build_wenxuan_note(public_out):
    p = os.path.join(DESK, "文选", "笔记", "文选精读笔记.md")
    md = read_text(p)
    md = re.sub(r"^> .*?\n", "", md, flags=re.M)  # 去掉开头说明引用块（说明放进首块）
    # 按 ## 切篇目
    parts = re.split(r"^## ", md, flags=re.M)
    count = 0
    for part in parts[1:]:
        lines = part.split("\n")
        sec_title = lines[0].strip()
        body = "\n".join(lines[1:])
        # 再按 ### 子目分
        subs = re.split(r"^### ", body, flags=re.M)
        units = []  # (sub_title, text)
        pre = subs[0].strip()
        if pre:
            units.append(("", pre))
        for s in subs[1:]:
            sl = s.split("\n")
            st = sl[0].strip()
            st_txt = "\n".join(sl[1:]).strip()
            # 去掉文选中重复的长篇原文堆砌？保留原文与注释对文选考试极有用，照常入库
            units.append((st, st_txt))

        # 把 units 打包成 550–1150 字的块，每块 title 带篇目名 + 子目名
        groups = []
        cur_t = ""
        cur_names = []
        for st, tx in units:
            if not tx:
                continue
            block_piece = ("【{}】".format(st) + "\n" if st else "") + tx
            if not cur_t:
                cur_t = block_piece
                if st:
                    cur_names.append(st)
            elif len(cur_t) + len(block_piece) <= 1100:
                cur_t += "\n" + block_piece
                if st and len(cur_names) < 3:
                    cur_names.append(st)
            else:
                groups.append((cur_names, cur_t))
                cur_t = block_piece
                cur_names = [st] if st else []
        if cur_t:
            groups.append((cur_names, cur_t))

        for names, gtext in groups:
            # 清理 markdown 粗体标记与多余空行
            clean = gtext.replace("**", "")
            clean = re.sub(r"\n{3,}", "\n\n", clean)
            if len(clean) < 120:
                continue
            # 找课件页码引用（如 课件P123 / P123–125 / 课件第123页）
            pages_ref = re.findall(r"(?:课件[第\s]*)?(P\d+(?:[–—\-]\d+)?)", clean)
            pages_str = ""
            if pages_ref:
                pages_str = "课件页码参考 " + "、".join(pages_ref[:3])
            label = sec_title + ("｜" + "、".join(names[:2]) if names else "")
            ch = mk_chunk("课堂笔记", "文选精读", label, pages_str, clean, {
                "kind": "note", "subject": "文选精读", "local_only": False,
                "note_hint": "据尚学峰老师课件整理的个人笔记，古诗文引用请核对纸本《文选》（中华书局）",
            })
            PUBLIC_EXTRA.append(ch)
            count += 1
    print("文选精读笔记：公网 {} 块".format(count))


def build_jiangyi_yao(local_out):
    files = sorted(glob.glob(os.path.join(JIGU_TXT, "*.txt")))
    total = 0
    for p in files:
        name = os.path.splitext(os.path.basename(p))[0]
        # 简短章节标签
        short = re.sub(r"[（(].*?[)）]", "", name)
        short = short.replace("比较文学概论 ", "").strip()
        raw = read_text(p)
        segs = re.split(r"\[讲义P(\d+)\]", raw)
        page_map = {}
        for i in range(1, len(segs) - 1, 2):
            pg = int(segs[i])
            body = segs[i + 1]
            lns = []
            for ln in body.split("\n"):
                s = ln.strip()
                if not s:
                    continue
                if re.search(r"比较文学概论.*姚建彬|姚建彬.*20\d{2}年|秋季学期.*\)|^v?比较文学", s) and len(s) < 45:
                    continue
                if re.fullmatch(r"[\d\s]+", s):
                    continue
                lns.append(s)
            page_map[pg] = "\n".join(lns)
        # 去掉 [讲义Pn] 跨页页眉噪声再做行清洗
        page_map = strip_boilerplate(page_map, ratio=0.28)
        ordered = [(pg, join_para(clean_lines(page_map[pg]))) for pg in sorted(page_map.keys()) if pg in page_map]
        # 过滤纯目录/封面页（字数极少或大量连续空格填空）
        ordered = [(pg, t) for pg, t in ordered if pg >= 2 and len(t) >= 30 and t.count(" ") / max(1, len(t)) < 0.35]
        for a, b, txt in pack_pages(ordered, min_chars=400, max_chars=940):
            title = find_heading(txt, short + " 讲义")
            loc = "讲义 P.{}".format(a) if a == b else "讲义 P.{}–P.{}".format(a, b)
            ch = mk_chunk("课程讲义", "姚建彬 2026 讲义", "{}｜{}".format(short, title), loc, txt, {
                "kind": "lecture", "subject": "比较文学概论", "local_only": True,
            })
            LOCAL_EXTRA.append(ch)
            total += 1
    print("姚建彬课程讲义：本地 {} 块（来自 {} 份文件）".format(total, len(files)))


def build_jiangyi_et(local_out):
    p = os.path.join(YC_PATH, "etwx_jiangyi_pages.json")
    d = json.load(open(p, encoding="utf-8"))
    items = sorted(d.items(), key=lambda kv: int(kv[0]) if str(kv[0]).isdigit() else 0)
    pages = []
    for k, v in items:
        t = re.sub(r"\n{2,}", "\n", str(v)).strip()
        pages.append((int(k) if str(k).isdigit() else k, t))
    # 以“讲”为边界合并：新讲第一行常含“第X讲”，切分按讲聚组再打包
    groups = []
    cur = []
    for pg, t in pages:
        first = t.split("\n")[0] if t else ""
        if re.search(r"第[一二三四五六七八九十]+讲", first) and cur:
            groups.append(cur)
            cur = []
        cur.append((pg, t))
    if cur:
        groups.append(cur)
    n = 0
    for g in groups:
        for a, b, txt in pack_pages(g, min_chars=350, max_chars=880):
            title = find_heading(txt, "儿童文学导论讲义")
            loc = "讲义 P.{}".format(a) if a == b else "讲义 P.{}–P.{}".format(a, b)
            LOCAL_EXTRA.append(mk_chunk("课程讲义", "课程讲义", title, loc, txt, {
                "kind": "lecture", "subject": "儿童文学导论", "local_only": True,
            }))
            n += 1
    print("儿童文学讲义：本地 {} 块".format(n))


def build_recordings(local_out):
    subdirs = [("比较文学", "比较文学概论"), ("民间文学概论", "民间文学概论"), ("外国文学史2", "外国文学史（二）")]
    total = 0
    for folder, subject in subdirs:
        for p in sorted(glob.glob(os.path.join(OBSIDIAN, folder, "录音纪要-*.md"))):
            name = os.path.basename(p)
            raw = read_text(p)
            if not raw:
                print("  [warn] 录音纪要读取为空:", name)
                continue
            dur_m = re.search(r"时长\s*([\d:]+)|（([\d:]+)）", raw[:160])
            dur = (dur_m.group(1) or dur_m.group(2)) if dur_m else ""
            body = re.sub(r"^# .*?\n", "", raw, count=1)
            body = re.sub(r"^> .*?\n", "", body, flags=re.M)
            topic = name.replace("录音纪要-", "").replace(".md", "")
            sections = re.split(r"^## ", body, flags=re.M)
            pages = []  # 复用打包器（把 section index 当页标签用，但 loc 用时间/小节定位）
            for idx, sec in enumerate(sections):
                sec = sec.strip()
                if not sec:
                    continue
                # 剔除串录公共课（习概/高质量发展）段落
                if re.search(r"新发展理念|高质量发展|新新三样|曹县汉服|新发展阶段|新常态", sec) and subject != "习思想":
                    continue
                pages.append((idx, join_para(clean_lines(sec.split("\n")))))
            for a, b, txt in pack_pages(pages, min_chars=380, max_chars=920):
                title = find_heading(txt, topic)
                loc = "ima 课堂录音" + ("（" + dur + "）" if dur else "") + " · " + topic[:20]
                LOCAL_EXTRA.append(mk_chunk("课堂录音", subject, title, loc, txt, {
                    "kind": "recording", "subject": subject, "local_only": True,
                    "topic": topic, "duration": dur,
                }))
                total += 1
    print("课堂录音（ima 纪要）：本地 {} 块".format(total))


def detect_offset(page_map):
    """从每页开头或结尾的独立数字行推断 书页 = PDF页 - offset 的众数偏移。"""
    diffs = collections.Counter()
    for pg, t in page_map.items():
        lns = [x.strip() for x in t.split("\n") if x.strip()][:4] + [x.strip() for x in t.split("\n") if x.strip()][-4:]
        for ln in lns:
            m = re.fullmatch(r"[—\-\s]*(\d{1,3})[—\-\s]*", ln)
            if m:
                num = int(m.group(1))
                if 0 < num < 600 and 0 <= pg - num <= 40:
                    diffs[pg - num] += 1
    if diffs:
        off, n = diffs.most_common(1)[0]
        if n >= 12:
            return off
    return None


def clean_ocr_pages(raw_dict, key_prefix):
    page_map = {}
    for k, v in raw_dict.items():
        m = re.search(r"p(\d+)$", k)
        if m:
            page_map[int(m.group(1))] = str(v)
    page_map = strip_boilerplate(page_map, ratio=0.18)
    off = detect_offset(page_map)
    ordered = []
    for pg in sorted(page_map.keys()):
        lns = []
        for ln in page_map[pg].split("\n"):
            s = ln.strip()
            if not s:
                continue
            if re.fullmatch(r"[—\-\s]*\d{1,3}[—\-\s]*", s):  # 去掉印刷页码数字行
                continue
            lns.append(s)
        if off is not None and pg - off < 1:
            continue
        body_txt = "\n".join(lns)
        if ("ISBN" in body_txt and ("定价" in body_txt or "CIP" in body_txt or "版次" in body_txt)) and pg < 25:
            continue
        ordered.append((pg, join_para(lns)))
    return ordered, off


def build_books(local_out):
    # 1. 马工程《比较文学概论》（书页 = PDF - 11 由脚本自动检测）
    cb = json.load(open(os.path.join(OCR_DIR, "comp_book_ocr.json"), encoding="utf-8"))
    pages, off = clean_ocr_pages(cb, "compbook")
    n = 0
    for a, b, txt in pack_pages(pages, min_chars=500, max_chars=1020):
        if off is not None and a - off >= 1:
            loc = "书页 P.{}（PDF P.{}）".format(a - off, a) if a == b else "书页 P.{}–{}（PDF P.{}–{}）".format(a - off, b - off, a, b)
        else:
            loc = loc_pages("PDF", a, b)
        title = find_heading(txt, "马工程《比较文学概论》")
        LOCAL_EXTRA.append(mk_chunk("教材正文", "马工程《比较文学概论》", title, loc, txt, {
            "kind": "book", "subject": "比较文学概论", "local_only": True,
        }))
        n += 1
    print("马工程《比较文学概论》：本地 {} 块（书页偏移 {}）".format(n, off))

    # 2. 董秀芳《语言学引论》（关联文衡 yuyan 教材对照）
    lk = json.load(open(os.path.join(OCR_DIR, "book_ocr_all.json"), encoding="utf-8"))
    pages, off = clean_ocr_pages(lk, "book")
    n = 0
    for a, b, txt in pack_pages(pages, min_chars=500, max_chars=1020):
        loc = (("书页 P.{}（PDF P.{}）".format(a - off, a) if a == b else "书页 P.{}–{}（PDF P.{}–{}）".format(a - off, b - off, a, b)) if a - off >= 1 else loc_pages("PDF", a, b)) if off is not None else loc_pages("PDF", a, b)
        title = find_heading(txt, "董秀芳《语言学引论》")
        LOCAL_EXTRA.append(mk_chunk("教材正文", "董秀芳《语言学引论》", title, loc, txt, {
            "kind": "book", "subject": "语言学", "local_only": True, "tb_course": "yuyan",
        }))
        n += 1
    print("董秀芳《语言学引论》：本地 {} 块（书页偏移 {}）".format(n, off))

    # 3. 民间文学教材书页（folk_ch/ch00–ch12 自带 [书页N | ...]）
    page_map = {}
    for p in sorted(glob.glob(os.path.join(YC_PATH, "folk_ch", "ch*.txt"))):
        raw = read_text(p)
        segs = re.split(r"\[书页(\d+)[^\]]*\]", raw)
        for i in range(1, len(segs) - 1, 2):
            pg = int(segs[i])
            body = segs[i + 1]
            # 去掉首行的“第X章标题重复”和页眉孤立词
            lns = [x.strip() for x in body.split("\n") if x.strip()]
            if lns and len(lns[0]) <= 22 and not lns[0].startswith("【"):
                lns = lns[1:]
            page_map[pg] = page_map.get(pg, "") + "\n" + "\n".join(lns)
    ordered = [(pg, join_para(clean_lines(page_map[pg]))) for pg in sorted(page_map.keys()) if len(page_map[pg].strip()) > 40]
    n = 0
    for a, b, txt in pack_pages(ordered, min_chars=500, max_chars=1020):
        loc = "教材书页 P.{}".format(a) if a == b else "教材书页 P.{}–P.{}".format(a, b)
        title = find_heading(txt, "民间文学教材")
        LOCAL_EXTRA.append(mk_chunk("教材正文", "民间文学教材", title, loc, txt, {
            "kind": "book", "subject": "民间文学概论", "local_only": True,
        }))
        n += 1
    print("民间文学教材书页：本地 {} 块（覆盖 {}–{} 书页）".format(n, ordered[0][0] if ordered else 0, ordered[-1][0] if ordered else 0))


def build_slides(local_out):
    # 1. 语言学 L1–L9 课件（ling_pages.json）
    lp = json.load(open(os.path.join(YC_PATH, "ling_pages.json"), encoding="utf-8"))
    groups = collections.defaultdict(dict)
    for k, v in lp.items():
        m = re.match(r"(.+)\.pdf__p(\d+)", k)
        if m:
            groups[m.group(1)][int(m.group(2))] = str(v)
    n = 0
    for deck in sorted(groups.keys()):
        pm = strip_boilerplate(groups[deck], ratio=0.25)
        ordered = [(pg, join_para(clean_lines(pm[pg]))) for pg in sorted(pm.keys()) if len(pm[pg].strip()) > 6]
        # 课件短名（2026-L4 -> L4）
        dshort = deck.replace("2026-", "")
        for a, b, txt in pack_pages(ordered, min_chars=420, max_chars=920):
            title = find_heading(txt, dshort + " 课件")
            loc = ("课件 P.{}".format(a) if a == b else "课件 P.{}–{}".format(a, b)) + "（" + dshort + "）"
            LOCAL_EXTRA.append(mk_chunk("课件要点", dshort + " 课件", title, loc, txt, {
                "kind": "slides", "subject": "语言学", "local_only": True, "tb_course": "yuyan",
            }))
            n += 1
    print("语言学课件要点：本地 {} 块".format(n))

    # 2. 外文史《第一部分重点》与《课堂笔记2》PDF
    fl_pdf = [
        (os.path.join(WX, "temp/drag", "《外国文学史》第一部分重点.pdf"), "课件要点", "课程重点整理", "第一部分重点", True),
        (os.path.join(WX, "temp/drag", "《外国文学史》课堂笔记2.pdf"), "课堂笔记", "课堂笔记整理", "课堂笔记2", True),
        (os.path.join(WX, "temp/drag", "比较文学学科史.pdf"), "课件要点", "学科史补充讲义", "比较文学学科史", False),
    ]
    for p, source, sub, short, is_fl in fl_pdf:
        if not os.path.isfile(p):
            continue
        pages = [(pg, join_para(clean_lines(t.split("\n"), drop_short=1))) for pg, t in pdf_pages(p) if t.strip()]
        subject = "外国文学史（二）" if is_fl else "比较文学概论"
        n = 0
        for a, b, txt in pack_pages(pages, min_chars=420, max_chars=920):
            if len(txt) < 60:
                continue
            title = find_heading(txt, short)
            LOCAL_EXTRA.append(mk_chunk(source, sub, title, loc_pages(short, a, b), txt, {
                "kind": "slides" if source == "课件要点" else "note", "subject": subject, "local_only": True,
            }))
            n += 1
        print("{}《{}》：本地 {} 块".format(source, short, n))

    # 3. 外文史课件概要 docx
    n = 0
    for p in sorted(glob.glob(os.path.join(DESK, "外国文学史2", "课件概要", "*.docx"))):
        txt = docx_text(p)
        if not txt:
            continue
        name = re.sub(r"\(\d+\)", "", os.path.splitext(os.path.basename(p))[0])
        name = name.replace("“外国文学史”", "").strip()
        paras = clean_lines(txt)
        pages = [(i, ln) for i, ln in enumerate(paras, 1)]
        for i, (a, b, chunk_txt) in enumerate(pack_pages(pages, min_chars=350, max_chars=860), 1):
            title = find_heading(chunk_txt, name[:22])
            LOCAL_EXTRA.append(mk_chunk("课件要点", "章节概要", title, name[:36], chunk_txt, {
                "kind": "slides", "subject": "外国文学史（二）", "local_only": True,
            }))
            n += 1
    print("外文史章节概要：本地 {} 块".format(n))


def build_notes_local(local_out):
    # 1. 外文史作家专题 docx（用户课堂速记）
    n = 0
    for p in sorted(glob.glob(os.path.join(DESK, "外国文学史2", "*.docx"))):
        base = os.path.splitext(os.path.basename(p))[0]
        if "已把书中" in base or "张兆兴" in base:
            continue
        txt = docx_text(p)
        if len(txt) < 60:
            continue
        paras = clean_lines(txt)
        pages = [(i, ln) for i, ln in enumerate(paras, 1)]
        for a, b, chunk_txt in pack_pages(pages, min_chars=260, max_chars=780):
            title = find_heading(chunk_txt, base)
            if base not in title:
                title = base + "｜" + title
            LOCAL_EXTRA.append(mk_chunk("课堂笔记", "作家专题笔记", title[:46], "课堂速记 docx", chunk_txt, {
                "kind": "note", "subject": "外国文学史（二）", "local_only": True,
            }))
            n += 1
    print("外文史作家专题课堂速记：本地 {} 块".format(n))

    # 2. 儿童文学课堂笔记 docx（含“黑板上写的考试内容”等独家重点）
    n = 0
    for p in sorted(glob.glob(os.path.join(DESK, "儿童文学导论", "*.docx"))):
        base = os.path.splitext(os.path.basename(p))[0]
        txt = docx_text(p)
        if len(txt) < 50:
            continue
        paras = clean_lines(txt)
        pages = [(i, ln) for i, ln in enumerate(paras, 1)]
        for a, b, chunk_txt in pack_pages(pages, min_chars=240, max_chars=760):
            title = find_heading(chunk_txt, base)
            if base not in title:
                title = base + "｜" + title
            LOCAL_EXTRA.append(mk_chunk("课堂笔记", "课堂速记", title[:46], "课堂笔记 docx", chunk_txt, {
                "kind": "note", "subject": "儿童文学导论", "local_only": True,
            }))
            n += 1
    print("儿童文学课堂速记：本地 {} 块".format(n))

    # 3. 语言学学习笔记 docx 与作业汇总
    ling_dir = os.path.join(DESK, "语言学导论")
    n = 0
    cand = sorted(glob.glob(os.path.join(ling_dir, "*笔记*.docx"))) + sorted(glob.glob(os.path.join(ling_dir, "*作业*.md")))
    for p in cand:
        base = os.path.splitext(os.path.basename(p))[0]
        txt = docx_text(p) if p.endswith(".docx") else read_text(p)
        if len(txt) < 100:
            continue
        txt = txt.replace("**", "")
        paras = clean_lines(txt)
        pages = [(i, ln) for i, ln in enumerate(paras, 1)]
        for a, b, chunk_txt in pack_pages(pages, min_chars=420, max_chars=900):
            LOCAL_EXTRA.append(mk_chunk("课堂笔记", "学习笔记", find_heading(chunk_txt, base[:24]), base[:34], chunk_txt, {
                "kind": "note", "subject": "语言学", "local_only": True, "tb_course": "yuyan",
            }))
            n += 1
    print("语言学学习笔记：本地 {} 块（扫描 {} 个文件）".format(n, len(cand)))


def make_counts(chunks):
    by_src = collections.Counter(ch["source"] for ch in chunks)
    by_subj = set()
    for ch in chunks:
        s = (ch.get("meta") or {}).get("subject")
        if s:
            by_subj.add(s)
    subjects = [s for s in COURSE_ORDER if s in by_subj] + sorted(s for s in by_subj if s not in COURSE_ORDER)
    return {
        "total": len(chunks),
        "textbook": by_src.get("教材对照", 0),
        "paper": by_src.get("研究论文", 0),
        "papers": 24,
        "by_source": dict(by_src),
        "subjects": subjects,
    }


PUBLIC_EXTRA = []
LOCAL_EXTRA = []


def build_concept_entries(out):
    """合并整理好的全库概念百科词条（公开库可发布，非教材全文复制）。优先读取全库统一卡片表。"""
    all_path = os.path.join(os.path.dirname(DATA), "data_src", "concept_cards_all.json")
    if os.path.isfile(all_path):
        cards = json.load(open(all_path, encoding="utf-8"))
        for c in cards:
            subs = list(c.get("subjects") or ["文学理论"])
            meta = {"kind": "concept_entry", "variant": c.get("variant", "def"),
                    "subject": subs[0], "subjects": subs,
                    "ref_book": c.get("ref_book", ""), "term": c.get("term", "")}
            if c.get("tb_course"):
                meta["tb_course"] = c["tb_course"]
            body = c["body"].strip()
            out.append({
                "source": "概念词条",
                "sub": f"{subs[0]}百科词条",
                "title": c["title"],
                "loc": c.get("loc", ""),
                "text": body + "\n",
                "meta": meta,
            })
        return
    src_path = os.path.join(os.path.dirname(DATA), "data_src", "concept_entries.json")
    if not os.path.isfile(src_path):
        return
    entries = json.load(open(src_path, encoding="utf-8"))
    for e in entries:
        term = e["term"].strip()
        body = e["text"].strip()
        out.append({
            "source": "概念词条",
            "sub": "文学理论百科词条",
            "title": term,
            "loc": f"参童庆炳《文学理论教程》（第五版）· {e.get('ref_loc', '')}",
            "text": f"{term}。{body}\n",
            "meta": {"kind": "concept_entry", "variant": "def", "subject": "文学理论", "ref_book": "童庆炳《文学理论教程》（第五版）", "tb_course": "lilun"},
        })
    det_path = os.path.join(os.path.dirname(DATA), "data_src", "concept_details.json")
    if os.path.isfile(det_path):
        for e in json.load(open(det_path, encoding="utf-8")):
            term = e["term"].strip()
            out.append({
                "source": "概念词条",
                "sub": "文学理论百科词条",
                "title": e["title"],
                "loc": f"参童庆炳《文学理论教程》（第五版）· {e.get('ref_loc', '')}",
                "text": f"{term}的内涵特征与例证。{e['text_body'].strip()}\n",
                "meta": {"kind": "concept_entry", "variant": "detail", "subject": "文学理论", "ref_book": "童庆炳《文学理论教程》（第五版）", "tb_course": "lilun"},
            })


def main():
    # 基座：现有公开 qa_corpus 中只保留 textbook / paper（保证脚本幂等，不重复叠加旧生成物）
    base_corpus = json.load(open(os.path.join(DATA, "qa_corpus.json"), encoding="utf-8"))
    base = []
    for ch in base_corpus["chunks"]:
        kind = (ch.get("meta") or {}).get("kind")
        if kind not in ("textbook", "paper"):
            continue
        c = dict(ch)
        meta = dict(c.get("meta") or {})
        if kind == "textbook":
            meta["subject"] = TB_COURSE_TO_SUBJECT.get(meta.get("course"), "")
            meta["local_only"] = False
        else:
            meta["subject"] = "文献学与数字人文"
            meta["local_only"] = False
        c["meta"] = meta
        base.append(c)

    PUBLIC_EXTRA.clear()
    LOCAL_EXTRA.clear()

    build_quiz(PUBLIC_EXTRA)
    build_wenxuan_note(PUBLIC_EXTRA)
    build_jiangyi_yao(LOCAL_EXTRA)
    build_jiangyi_et(LOCAL_EXTRA)
    build_recordings(LOCAL_EXTRA)
    build_books(LOCAL_EXTRA)
    build_slides(LOCAL_EXTRA)
    build_notes_local(LOCAL_EXTRA)

    build_concept_entries(PUBLIC_EXTRA)

    # 二次校验：公开文件绝不能混入 local_only
    public_all = base + [c for c in PUBLIC_EXTRA if not (c.get("meta") or {}).get("local_only")]
    for i, ch in enumerate(public_all):
        ch["id"] = i
    local_all = list(LOCAL_EXTRA)
    for i, ch in enumerate(local_all):
        ch["id"] = i
        ch["meta"]["local_only"] = True

    pub_doc = {"built_at": time.strftime("%Y-%m-%d %H:%M:%S"), "counts": make_counts(public_all), "chunks": public_all}
    loc_doc = {"built_at": time.strftime("%Y-%m-%d %H:%M:%S"), "counts": make_counts(local_all), "chunks": local_all}

    with open(os.path.join(DATA, "qa_corpus.json"), "w", encoding="utf-8") as f:
        json.dump(pub_doc, f, ensure_ascii=False, separators=(",", ":"))
    # 本机私有库同步并入童庆炳教材正文 OCR（若本机有 OCR 缓存）
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from merge_tqb_ocr import merge_into_local_doc
        merge_into_local_doc(loc_doc)
    except Exception as e:
        print("童庆炳正文合并跳过：", e)
    with open(os.path.join(DATA, "local_corpus.json"), "w", encoding="utf-8") as f:
        json.dump(loc_doc, f, ensure_ascii=False, separators=(",", ":"))

    print("\n=== 公开 data/qa_corpus.json ===")
    print(json.dumps(pub_doc["counts"], ensure_ascii=False, indent=2))
    print("文件大小 %.2f MB" % (os.path.getsize(os.path.join(DATA, "qa_corpus.json")) / 1048576))
    print("\n=== 私有 data/local_corpus.json（不入库 git） ===")
    print(json.dumps(loc_doc["counts"], ensure_ascii=False, indent=2))
    print("文件大小 %.2f MB" % (os.path.getsize(os.path.join(DATA, "local_corpus.json")) / 1048576))


if __name__ == "__main__":
    main()
