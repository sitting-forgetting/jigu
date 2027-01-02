#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""增量收录《诗经·柏舟》古注阅读真题（id: zt_sj28）到刷题本与公开问学向量库（幂等）。

用法（在仓库根目录执行）：
  python3 scripts/add_baizhou_guzhu.py                 # 使用内嵌预编码向量，秒级完成
  python3 scripts/add_baizhou_guzhu.py --re-encode     # 用本地 bge-small-zh ONNX 模型重新计算该条向量
"""
import ast
import base64
import json
import os
import pprint
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import add_zhenti_2027 as zt

ITEM = {'type': 'short',
 'q': '【古注阅读】阅读《诗经·邶风·柏舟》“我心匪石，不可转也。我心匪席，不可卷也”一段古注（含经文、毛传、郑笺及孔颖达正义）：\n'
      '1. 这段古注用了哪几层注解？注本名称是什么？作者是谁？\n'
      '2. 根据注疏说明“我心匪石，不可转也；我心匪席，不可卷也”表达什么意思？',
 'years': [],
 'src': '真题回忆 · 古注阅读第7大题（《柏舟》）',
 'points': ['识别三（四）层注解体例：①《毛传》（旧题汉毛亨作《毛诗诂训传》），紧贴经文直接训释字词、以“笺云”之前的双行小字出现，如“石虽坚，尚可转。席虽平，尚可卷”②《郑笺》（东汉郑玄作《毛诗传笺》），以“笺云”二字领起，如“言己心志坚平，过于石席”③《孔疏》（唐孔颖达奉敕撰《毛诗正义》），以“正义曰”领起，串讲经、传、笺④若卷面有“卷，眷勉反”之类反切注音，则另含唐陆德明《经典释文》音义',
            '注本名称：《毛诗正义》（又称《毛诗注疏》，常用清阮元校刻《十三经注疏》本）；对应作者写全“毛亨传、郑玄笺、孔颖达疏”，朝代对应（西汉毛亨、东汉郑玄、唐孔颖达）',
            '经文校字：“匪”通“非”，不是；“转”转动、移转；“卷”读 juǎn（《释文》“眷勉反”），卷束；“席”为席子。原图回忆里的“食/转眼/昔”是“石/转也/席”的转写误字',
            '三层释义递进：毛传讲字面（石虽坚尚可转、席虽平尚可卷）→ 郑笺点比喻义（“言己心志坚平，过于石席”，我的心志比石席还要坚定端平）→ '
            '孔疏联系全诗“仁人不遇”主旨（“仁人既不遇，故又自陈己德，以怨于君”：贤者遭群小谗毁、君上不察而怀才不遇，仍守志不移）',
            '修辞与情感落点：对偶兼反喻（以石、席之“可转可卷”反衬我心之“不可转不可卷”），表达君子/仁人身处逆境谗毁而节操、志向与信念绝不动摇的坚贞品格与人格尊严'],
 'ans': '【第1问：古注用了哪些注解、注本名称与作者】\n'
        '这段注文出自《毛诗正义》（又称《毛诗注疏》，通行本为清代阮元校刻《十三经注疏》本），是汉唐注疏合刻的典型形态。按卷面实际出现的注文标目，可以辨认出以下几层：\n'
        '\n'
        '1. '
        '《毛传》——毛诗诂训传，旧题西汉毛亨所作（毛诗之学由毛亨、毛苌传授，传统署毛亨为传主）。它的位置最贴近经文，直接训释字词、串讲句义而不加“笺云”“正义曰”等标记。如本题经文下紧接着的“石虽坚，尚可转。席虽平，尚可卷”就是《毛传》。\n'
        '2. 《郑笺》——毛诗传笺，东汉郑玄所作，作用是补充、申发或订正毛传。在古注版式里以“笺云”二字领起，如“笺云：言己心志坚平，过于石席”。\n'
        '3. （若卷面带有反切注音）《经典释文》音义——唐陆德明撰，专门给经文和注文里的难字、异读字标注读音，常用“○”与前后注文隔开，如“卷，眷勉反。注同”（意为“卷”字取上声，折合今音读 juǎn）。\n'
        '4. '
        '《孔疏》——毛诗正义，唐代孔颖达奉敕领衔撰著，排在各层注文之后，以“正义曰”三字领起，既串讲经文大义，又回过头来解释毛传与郑笺（常以“○传‘某某’至‘某某’。正义曰……”的形式标明疏证对象），如“正义曰：仁人既不遇，故又自陈己德……”一段。\n'
        '\n'
        '（考场速记口诀：直接解字的是毛传，标“笺云”的是郑笺，标“正义曰”的是孔疏；问“注本名称与作者”，总答“注本是《毛诗正义》，毛亨传、郑玄笺、孔颖达疏”，朝代写对西汉毛亨、东汉郑玄、唐孔颖达，再按卷面实际片段点明各层即可。）\n'
        '\n'
        '【第2问：“我心匪石，不可转也；我心匪席，不可卷也”的含义】\n'
        '先校正文句：规范经文作“我心匪石，不可转也。我心匪席，不可卷也”。“匪”通“非”，就是“不是”；“卷”在这里读 juǎn（故《经典释文》标“眷勉反”），指把席子卷起来，不可误解为书卷或考卷。\n'
        '\n'
        '根据注疏可分为三层理解：\n'
        '第一层是毛传的字面解释：“石虽坚，尚可转；席虽平，尚可卷。”石头虽然坚硬，却还可以搬动旋转；席子虽然平整，却还可以折叠卷束。世间看似坚硬平整的东西，都还有可以转移、可以弯曲的一面。\n'
        '第二层是郑笺点明的比喻指向：“言己心志坚平，过于石席。”我的心并非石头、并非席子——石头尚可转，而我的心不可转；席子尚可卷，而我的心不可卷。诗人的心志之坚、之正，远远超过了石头与席子。\n'
        '第三层是孔疏结合全篇主旨的发挥：“仁人既不遇，故又自陈己德，以怨于君。”按照《诗序》的解释，《柏舟》写的是卫国仁人君子遭遇群小谗毁、不为国君信用（《诗序》系于卫顷公时；朱熹《诗集传》则别解为卫庄姜自伤，作答以毛郑孔口径为主即可）。诗人自陈己德：不仅内心坚平过于石席，而且外有“威仪棣棣，不可选也”的庄重仪表与完备德行，如今却因君主不察、群小环伺而怀才不遇，故借自明心志抒发深沉的怨愤与不平。\n'
        '\n'
        '概括来说，这两句运用对偶和反喻手法，拿石头、席子的“可转”“可卷”反衬“我心”的“不可转”“不可卷”，语气斩钉截铁，集中表达了贤者在逆境谗毁之中坚守操守、志向与信念毫不动摇的刚正精神，是《诗经》比兴艺术中极有骨力的名句。',
 'flag': '校记：原回忆图第1题“这篇作文用了哪些？作文名称是什么？作者是谁？”中“作文”应为“古注／注文（注本）”之笔误；第2题“我心非食，不可转眼我心非昔不可卷也”应为经文“我心匪石，不可转也。我心匪席，不可卷也”。考场请以原卷实际印出的注疏起止文字为准作答。',
 'exp': '本题考《诗经》毛诗古注的体例识别（传、笺、音义、疏的分辨）与据注释义能力，是北师大《诗经》课期末常见题型。注意“作者”不要只写孔颖达一人：《毛诗正义》是集体汇编注本，毛亨传、郑玄笺、孔颖达疏缺一不可；解释句子时务必先写“匪”通“非”与“卷（juǎn）”的字义，再按毛传、郑笺、孔疏三层递进答义理，最后落到比兴手法与坚贞人格。以上参考答案与解析供复习自评使用，非任课教师官方标准答案。'}

EMBEDDED_VEC_B64 = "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"
QUIZ_ID = "zt_sj28"


def ensure_item_in_source():
    """把新题追加到 data_src/zt_shijing_essay.py 的 ITEMS_ESSAY 末尾（保持全量重建脚本也不丢题）。"""
    p = ROOT / "data_src" / "zt_shijing_essay.py"
    src = p.read_text(encoding="utf-8")
    tree = ast.parse(src)
    target = None
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "ITEMS_ESSAY" for t in node.targets):
            target = node
            break
    assert target is not None and isinstance(target.value, ast.List), "ITEMS_ESSAY not found"
    ns = {}
    exec(compile(ast.Module(body=[target], type_ignores=[]), str(p), "exec"), ns)
    items = ns["ITEMS_ESSAY"]
    exists = any("古注阅读" in x.get("q", "") and "柏舟" in x.get("q", "") for x in items)
    if exists:
        print("source data_src/zt_shijing_essay.py already has Baizhou item (count =", len(items), ")")
        return
    end_line = target.value.end_lineno - 1
    lines = src.splitlines()
    assert lines[end_line].strip() == "]", f"unexpected ITEMS_ESSAY closing line: {lines[end_line]}"
    prev_idx = end_line - 1
    while prev_idx >= 0 and not lines[prev_idx].strip():
        prev_idx -= 1
    if not lines[prev_idx].rstrip().endswith(","):
        lines[prev_idx] = lines[prev_idx].rstrip() + ","
    item_str = pprint.pformat(ITEM, width=110, sort_dicts=False)
    lines = lines[:end_line] + ["", item_str + ","] + lines[end_line:]
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("appended Baizhou item to data_src/zt_shijing_essay.py")


def build_block_and_vec(subs, encode=False):
    sj = next(s for s in subs if s["key"] == "shijing")
    assert len(sj["items"]) == 28, f"expected shijing 28 items, got {len(sj['items'])}"
    it = sj["items"][-1]
    assert it["id"] == QUIZ_ID, f"expected last id {QUIZ_ID}, got {it['id']}"

    # 保持原 1..27 号诗经题 id 顺序不变
    sj_ids = [x["id"] for x in sj["items"]]
    assert sj_ids[:27] == [f"zt_sj{i:02d}" for i in range(1, 28)], sj_ids[:5]

    yrs = "未标年份"
    qlabel = sj["typeLabels"].get(it["type"], it["type"])
    pts = "；".join(it["points"])
    text = f"【真题·{sj['title']}（{yrs}）·{qlabel}】{it['q']}\n采分点：{pts}\n参考答案：{it['ans']}\n"
    block = {
        "source": "复习问答",
        "sub": sj["title"] + "真题",
        "title": it["q"] if len(it["q"]) <= 140 else it["q"][:138] + "…",
        "loc": it["src"] or "诗经真题",
        "text": text,
        "meta": {
            "kind": "quiz",
            "subject": "古代文学",
            "subjects": ["古代文学"],
            "origin": "历年真题",
            "years": [],
            "quiz_batch": zt.BATCH,
            "quiz_id": QUIZ_ID,
            "quiz_key": "shijing",
        },
    }

    if encode:
        import numpy as np
        import onnxruntime as ort
        import build_vectors as bv
        cache = os.path.expanduser("~/.cache/jigu-rag")
        vp = Path(cache) / "vocab.txt"
        mp = Path(cache) / "model_quantized.onnx"
        if not vp.is_file() or not mp.is_file():
            vp = ROOT / "web" / "vendor" / "bge" / "vocab.txt"
            mp = ROOT / "web" / "vendor" / "bge" / "model_quantized.onnx"
        tok = bv.BertWordPiece(str(vp))
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        sess = ort.InferenceSession(str(mp), sess_options=opts, providers=["CPUExecutionProvider"])
        vec = bv.encode_texts(sess, tok, [bv.chunk_text(block)], is_query=False, batch_size=1).astype(np.float32).reshape(-1)
        norm = float(np.linalg.norm(vec))
        print(f"encoded new vector shape={vec.shape}, L2 norm={norm:.4f}")
        assert vec.shape == (512,) and abs(norm - 1.0) < 1e-3
        b64 = base64.b64encode(vec.astype("<f4").tobytes()).decode("ascii")
        sp = Path(__file__)
        s = sp.read_text(encoding="utf-8")
        s = re.sub(r'EMBEDDED_VEC_B64 = "[^"]*"', f'EMBEDDED_VEC_B64 = "{b64}"', s, count=1)
        sp.write_text(s, encoding="utf-8")
        return block, vec

    import numpy as np
    raw = base64.b64decode(EMBEDDED_VEC_B64)
    vec = np.frombuffer(raw, dtype="<f4").astype(np.float32)
    assert vec.shape == (512,), vec.shape
    return block, vec


def apply_all():
    import numpy as np
    ensure_item_in_source()
    subs = zt.build_subjects()
    zt.patch_quiz_html(subs)
    print("web/quiz.html updated (shijing=28, total=1273)")

    # build_block_and_vec(False) 会读取最新写入的 EMBEDDED_VEC_B64（--re-encode 时已回填）
    import importlib
    if "--re-encode" in sys.argv:
        block, vec = build_block_and_vec(subs, encode=True)
    else:
        block, vec = build_block_and_vec(subs, encode=False)

    qp = ROOT / "data" / "qa_corpus.json"
    doc = json.loads(qp.read_text(encoding="utf-8"))
    chunks = doc["chunks"]
    mat_path = ROOT / "data" / "qa_vec.f32"
    mat = np.fromfile(str(mat_path), dtype=np.float32).reshape(-1, 512).copy()
    assert len(chunks) == mat.shape[0], (len(chunks), mat.shape)

    exist_idx = next((i for i, c in enumerate(chunks) if (c.get("meta") or {}).get("quiz_id") == QUIZ_ID), None)
    if exist_idx is not None:
        block["id"] = exist_idx
        chunks[exist_idx] = block
        mat[exist_idx] = vec
        print(f"replaced existing block {QUIZ_ID} at index {exist_idx}")
    else:
        block["id"] = len(chunks)
        chunks.append(block)
        mat = np.vstack([mat, vec])
        print(f"appended new block {QUIZ_ID} at index {block['id']}")

    for i, ch in enumerate(chunks):
        ch["id"] = i
    by_source = {}
    for ch in chunks:
        by_source[ch["source"]] = by_source.get(ch["source"], 0) + 1
    cnt = doc.setdefault("counts", {})
    cnt["total"] = len(chunks)
    cnt["by_source"] = by_source
    doc["chunks"] = chunks
    qp.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    mat.astype("<f4").tofile(str(mat_path))
    print(f"qa_corpus & qa_vec.f32 aligned: {mat.shape}, by_source={by_source}")

    vm_p = ROOT / "data" / "vec_meta.json"
    if vm_p.is_file():
        vm = json.loads(vm_p.read_text(encoding="utf-8"))
        vm["public_chunks"] = len(chunks)
        vm_p.write_text(json.dumps(vm, ensure_ascii=False, indent=2), encoding="utf-8")

    # 同步 docs/（与 build_pages.py 对这几个文件的处理严格一致，不触碰私有语料）
    docs = ROOT / "docs"
    shutil.copyfile(str(ROOT / "web" / "quiz.html"), str(docs / "quiz.html"))
    shutil.copyfile(str(qp), str(docs / "api" / "qa_corpus.json"))
    shutil.copyfile(str(mat_path), str(docs / "api" / "qa_vec.f32"))
    mp = docs / "api" / "meta.json"
    meta = json.loads(mp.read_text(encoding="utf-8"))
    meta["stats"]["chunks"] = cnt.get("total", 0)
    meta["stats"]["textbook_chunks"] = by_source.get("教材对照", cnt.get("textbook", 0))
    meta["stats"]["paper_chunks"] = by_source.get("研究论文", cnt.get("paper", 0))
    meta["stats"]["by_source"] = by_source
    meta["stats"]["subjects"] = cnt.get("subjects") or []
    meta["stats"]["has_local_corpus"] = False
    mp.write_text(json.dumps(meta, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print("docs/ static files synced: quiz.html, api/meta.json, api/qa_corpus.json, api/qa_vec.f32")


if __name__ == "__main__":
    apply_all()
