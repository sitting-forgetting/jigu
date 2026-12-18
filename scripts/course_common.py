# -*- coding: utf-8 -*-
"""多课程教材对照数据的公共辅助函数。"""
import re


def norm(s):
    return re.sub(r"[\s　·,，。；;：:（）()《》〈〉“”\"'\-–—/]", "", str(s)).lower()


def sec(title, page=None, subs=None):
    d = {"title": title}
    if page is not None:
        d["page"] = page
    if subs:
        d["subs"] = [{"title": z[0], **({"page": z[1]} if len(z) > 1 and z[1] is not None else {})} for z in subs]
    return d


def ch(no, title, sections=None, part=None, page=None):
    d = {"no": no, "title": title, "sections": sections or []}
    if part:
        d["part"] = part
    if page is not None:
        d["page"] = page
    return d


def V(ref, view):
    """对照教材在本主题下的写法：跳到该教材目录 ref 处，并展示说明。"""
    return ("v", ref, view)


def A(none, note=""):
    """对照教材未设专章/未涉及。"""
    return ("a", none, note)


def units_from_specs(specs):
    out = []
    for (uid, no, title, tagline, base_sections, comp_map) in specs:
        secs = []
        for s in base_sections:
            if isinstance(s, dict):
                secs.append(s)
            elif isinstance(s, tuple):
                secs.append(sec(s[0], s[1] if len(s) > 1 else None))
            else:
                secs.append({"title": s})
        out.append({"id": uid, "no": no, "title": title, "tagline": tagline, "sections": secs, "comp_map": comp_map})
    return out


def companion(cid, short, author, name, edition, year, publisher, structure, structure_detail, toc,
              pages=None, isbn=None, pdf=None, toc_unit="章", sec_unit="节", profile_src="目录据公开书目信息整理，未标页码，待与纸本核对", note=None):
    sections = sum(len(c.get("sections", [])) for c in toc)
    c = {
        "id": cid, "short": short, "category": "core",
        "book": f"{author}《{name}》", "author": author, "name": name,
        "edition": edition, "year": year, "publisher": publisher,
        "structure": structure, "structure_detail": structure_detail,
        "pdf": pdf, "toc_unit": toc_unit, "sec_unit": sec_unit,
        "chapters": len(toc), "sections": sections,
        "count_text": (f"{len(toc)} {toc_unit} · {sections} {sec_unit}" if sections else f"{len(toc)} {toc_unit}"),
        "toc_unit": toc_unit, "sec_unit": sec_unit,
        "profile_src": profile_src, "toc": toc,
    }
    if pages:
        c["pages"] = pages
    if isbn:
        c["isbn"] = isbn
    if note:
        c["note"] = note
    return c


def assemble(cid, name, short, desc, lede, main, toc, unit_specs, companions,
             editions=None, debates=None, resources=None, skel_note="", end_matter=None):
    comp_ids = [c["id"] for c in companions]
    for c in companions:
        c["map"] = {}
    units = []
    for u in units_from_specs(unit_specs):
        cm = u.pop("comp_map", {})
        other = []
        for c in companions:
            entry = cm.get(c["id"], ("a", "未设专章", ""))
            if entry[0] == "v":
                _, ref, view = entry
                other.append({"book": c["book"], "companion": c["id"], "view": view})
                c["map"][u["id"]] = {"ref": ref}
            else:
                _, none, note = entry
                other.append({"book": c["book"], "companion": c["id"], "absent": True, "none": none, "note": note})
                c["map"][u["id"]] = {"none": none, "note": note}
        u["other"] = other
        units.append(u)

    # 校验每个对照教材的 ref 都能在其目录中检索命中
    for c in companions:
        hay = []
        for chn in c["toc"]:
            hay.append(norm(str(chn.get("no", "")) + str(chn.get("title", ""))))
            for s in chn.get("sections", []):
                hay.append(norm(s.get("title", "")))
                for z in s.get("subs", []) or []:
                    hay.append(norm(z.get("title", "")))
        for uid, m in c["map"].items():
            if m.get("ref"):
                r = norm(m["ref"])
                if not any(r and r in h for h in hay):
                    raise AssertionError(f"{cid}/{c['id']} ref 未在目录中命中: {m['ref']} (单元 {uid})")
    # 校验单元基准骨架标题都能在基准目录里找到（除非显式标记 loose）
    base_hay = norm(" ".join(
        str(ch.get("no", "")) + str(ch.get("title", "")) + " " + " ".join(
            s.get("title", "") + " " + " ".join(z.get("title", "") for z in (s.get("subs") or []))
            for s in ch.get("sections", [])) for ch in toc))
    for u in units:
        for s in u["sections"]:
            if not s.get("loose") and norm(s["title"]) not in base_hay:
                raise AssertionError(f"{cid} 单元 {u['id']} 的基准骨架「{s['title']}」不在基准目录中")

    main = dict(main)
    main["chapters"] = len(toc)
    main["sections"] = sum(len(c.get("sections", [])) for c in toc)
    main.setdefault("count_text", f"{main['chapters']} {main.get('toc_unit', '章')} · {main['sections']} {main.get('sec_unit', '节')}")
    chapters = len(toc)

    stats = {
        "chapters": main["chapters"], "sections": main["sections"], "items": 0,
        "units": len(units), "debates": len(debates or []),
        "compared_books": len(companions) + 1, "full_toc_books": len(companions) + 1,
        "companions": len(companions), "papers": 0,
    }
    data = {
        "course_id": cid, "title": name, "subtitle": desc,
        "main": main, "toc": toc, "end_matter": end_matter or [],
        "units": units, "debates": debates or [],
        "editions": editions or {"source": "", "comprehensive": [], "monograph": [], "labelA": "教材书单", "labelB": "专题类著作"},
        "companions": companions, "resources": resources or [], "stats": stats,
    }
    meta = {
        "id": cid, "name": name, "short": short, "file": f"course_{cid}.json",
        "desc": desc, "stats": stats,
        "ui": {"lede": lede, "skel_note": skel_note or "各列独立滚动，对照章节安排（据公开目录整理）"},
    }
    return data, meta


def booklist_editions(main, companions, source):
    """教材书单（按年份）：基准本 + 各对照教材。"""
    items = [{
        "name": main["name"], "author": main["author"], "year": main.get("year", ""),
        "tag": "教材", "in_site": True, "companion": main["id"],
        "note": f'{main.get("edition", "")}，{main.get("publisher", "")}',
    }]
    for c in companions:
        items.append({
            "name": c["name"], "author": c["author"], "year": c.get("year", ""),
            "tag": c.get("edition", ""), "in_site": True, "companion": c["id"],
            "note": f'{c.get("publisher", "")}，{c.get("edition", "")}',
        })
    items.sort(key=lambda x: str(x.get("year", "")))
    return {"source": source, "labelA": "教材书单（按出版年份）", "labelB": "专题类著作", "comprehensive": items, "monograph": []}
