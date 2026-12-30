#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用无头 Chromium + CDP 对「文衡」平台做端到端检查，并输出截图到 /tmp/jigu-shots/。

用法：python3 scripts/e2e.py
"""
import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import time
import urllib.request
from urllib.parse import urlparse

BASE = os.environ.get("BASE", "http://127.0.0.1:8765")
PORT = int(os.environ.get("CDP_PORT", "9224"))
SHOTS = "/tmp/jigu-shots"
CHROME = os.path.expanduser(
    "~/Library/Caches/ms-playwright/chromium_headless_shell-1247/chrome-headless-shell-mac-arm64/chrome-headless-shell")
os.makedirs(SHOTS, exist_ok=True)


class WSClient:
    """最小 RFC6455 客户端（仅本机 CDP 调试用）。"""

    def __init__(self, url, timeout=30):
        u = urlparse(url)
        self.host, self.port = u.hostname, u.port or 80
        self.path = (u.path or "/") + (("?" + u.query) if u.query else "")
        self.sock = socket.create_connection((self.host, self.port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        req = (f"GET {self.path} HTTP/1.1\r\nHost: {self.host}:{self.port}\r\nUpgrade: websocket\r\n"
               f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\nOrigin: http://127.0.0.1:{PORT}\r\n\r\n")
        self.sock.sendall(req.encode())
        self.buf = b""
        while b"\r\n\r\n" not in self.buf:
            self.buf += self.sock.recv(4096)
        head, self.buf = self.buf.split(b"\r\n\r\n", 1)
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise RuntimeError("WebSocket handshake failed: " + head[:200].decode("latin1"))

    def _read(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(max(4096, n - len(self.buf)))
            if not chunk:
                raise ConnectionError("socket closed")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def send(self, data):
        if isinstance(data, str):
            data = data.encode("utf-8")
        mask = os.urandom(4)
        header = bytes([0x81])
        n = len(data)
        if n < 126:
            header += bytes([0x80 | n])
        elif n < 65536:
            header += bytes([0x80 | 126]) + struct.pack("!H", n)
        else:
            header += bytes([0x80 | 127]) + struct.pack("!Q", n)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        self.sock.sendall(header + mask + masked)

    def recv(self):
        frag = b""
        while True:
            b1, b2 = self._read(2)
            fin, opcode, ln = b1 & 0x80, b1 & 0x0F, b2 & 0x7F
            if ln == 126:
                ln = struct.unpack("!H", self._read(2))[0]
            elif ln == 127:
                ln = struct.unpack("!Q", self._read(8))[0]
            mask = self._read(4) if (b2 & 0x80) else None
            payload = self._read(ln)
            if mask:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            if opcode == 0x9:
                continue
            if opcode == 0x8:
                raise ConnectionError("ws closed")
            frag += payload
            if fin:
                return frag.decode("utf-8", "replace")


class CDP:
    def __init__(self, ws_url):
        self.ws = WSClient(ws_url)
        self.i = 0
        self.events = []

    def call(self, method, params=None):
        self.i += 1
        mid = self.i
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})
            self.events.append(msg)

    def ev(self, expr):
        r = self.call("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
        if "exceptionDetails" in r:
            ed = r["exceptionDetails"]
            raise RuntimeError("JS exception: " + str(ed.get("exception", {}).get("description", ed.get("text")))[:500])
        return r.get("result", {}).get("value")

    def wait(self, expr, timeout=12, desc=""):
        t0 = time.time()
        while time.time() - t0 < timeout:
            try:
                if self.ev(expr):
                    return True
            except RuntimeError:
                pass
            time.sleep(0.12)
        raise TimeoutError(f"等待超时: {desc or expr}")

    def shot(self, name, full=False):
        params = {"format": "png"}
        if full:
            m = self.call("Page.getLayoutMetrics")
            cs = m.get("cssContentSize") or m.get("contentSize") or {}
            w = self.ev("window.innerWidth") or 1440
            h = min(int(cs.get("height", 900)), 4200)
            params.update({"clip": {"x": 0, "y": 0, "width": w, "height": h, "scale": 1}, "captureBeyondViewport": True})
        r = self.call("Page.captureScreenshot", params)
        path = os.path.join(SHOTS, name + ".png")
        with open(path, "wb") as f:
            f.write(base64.b64decode(r["data"]))
        return path

    def errors(self):
        out = []
        for e in self.events:
            m, p = e.get("method"), e.get("params", {})
            if m == "Runtime.exceptionThrown":
                d = p.get("exceptionDetails", {})
                out.append("EXCEPTION: " + str(d.get("text")) + " " + str((d.get("exception") or {}).get("description", ""))[:200])
            elif m == "Runtime.consoleAPICalled" and p.get("type") == "error":
                out.append("CONSOLE: " + " ".join(str(a.get("value", a.get("description", ""))) for a in p.get("args", []))[:250])
            elif m == "Log.entryAdded" and p.get("entry", {}).get("level") == "error":
                out.append("LOG: " + str(p["entry"].get("text"))[:200] + " " + str(p["entry"].get("url", ""))[:100])
        self.events = []
        return out


def main():
    profile = "/tmp/gu-e2e-profile"
    shutil.rmtree(profile, ignore_errors=True)
    proc = subprocess.Popen([
        CHROME, "--headless", "--no-sandbox", "--disable-gpu", "--hide-scrollbars", "--no-first-run", "--no-default-browser-check",
        f"--remote-debugging-port={PORT}", "--remote-allow-origins=*", f"--user-data-dir={profile}", "--window-size=1440,1000", "about:blank",
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        ws_url = None
        for _ in range(60):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json", timeout=2) as r:
                    tabs = json.loads(r.read())
                for t in tabs:
                    if t.get("type") == "page":
                        ws_url = t["webSocketDebuggerUrl"]
                        break
                if ws_url:
                    break
            except Exception:
                time.sleep(0.2)
        if not ws_url:
            raise RuntimeError("无法连接无头浏览器 CDP")
        c = CDP(ws_url)
        c.call("Page.enable")
        c.call("Runtime.enable")
        c.call("Log.enable")
        c.call("Emulation.setDeviceMetricsOverride", {"width": 1440, "height": 1000, "deviceScaleFactor": 1, "mobile": False})
        c.call("Page.navigate", {"url": BASE + "/#/ask"})
        c.wait("document.readyState==='complete' && !!document.querySelector('.ask-view')", 15, "首页加载")
        c.wait("document.querySelectorAll('.chat-empty .suggest-card').length>=8", 8, "问答首页建议")
        c.wait("document.querySelector('#model-label') && document.querySelector('#model-label').textContent.length>0", 6, "模型状态")
        print("ASK HOME:", c.ev("JSON.stringify({nav:document.querySelector('.rail-link.active b').textContent, stats:[...document.querySelectorAll('.stat b')].map(x=>x.textContent), suggests:document.querySelectorAll('.suggest-card').length, model:document.querySelector('#model-label').textContent})"))
        c.ev("document.querySelector('.suggest-card[data-q*=\"校勘四法\"]').click()")
        c.wait("!!document.querySelector('.msg-bot .answer-card:not(.pending)') && document.querySelectorAll('.msg-bot .source-card').length>0", 90, "首次问答回答")
        print("QA ANSWER:", c.ev("JSON.stringify({ans:(document.querySelector('.answer-text')||{}).innerText.slice(0,120), mode:(document.querySelector('.mode-tag')||{}).textContent, sources:document.querySelectorAll('.msg-bot .source-card').length, meta:(document.querySelector('.answer-meta')||{}).innerText.replace(/\\n/g,' | ')})"))
        time.sleep(0.35)
        c.shot("01-ask-answer", full=True)
        errs = c.errors()
        print("ERRORS after ask:", errs)

        # 第二问：从出处跳转到教材对照（主题单元）
        c.ev("""(()=>{document.querySelector('#qa-source').value='教材对照'; const i=document.querySelector('#qa-input'); i.value='周少川《古籍目录学》为什么没有设校勘专章？'; i.dispatchEvent(new Event('input')); document.querySelector('#qa-send').click(); return true;})()""")
        c.wait("document.querySelectorAll('.msg-bot .answer-card:not(.pending)').length>=2", 90, "第二问回答")
        c.wait("document.querySelectorAll('.msg-bot .source-card').length>=8", 90, "第二问来源")
        print("QA2:", c.ev("JSON.stringify({mode:[...document.querySelectorAll('.mode-tag')].map(x=>x.textContent), cards:[...document.querySelectorAll('.msg-bot .source-card')].slice(0,6).map(x=>x.querySelector('.sc-title').textContent)})"))
        # 清空对话，检验清空按钮
        c.ev("document.querySelector('#qa-clear').click()")
        c.wait("!!document.querySelector('#qa-empty')", 5, "清空对话")
        # 重问校勘单元，再点第一个来源跳转
        c.ev("""(()=>{document.querySelector('#qa-source').value='教材对照'; const i=document.querySelector('#qa-input'); i.value='周少川《古籍目录学》为什么没有设校勘专章？'; i.dispatchEvent(new Event('input')); document.querySelector('#qa-send').click(); return true;})()""")
        c.wait("!!document.querySelector('.msg-bot .answer-card:not(.pending)') && document.querySelectorAll('.msg-bot .source-card').length>0", 90, "第三问回答")
        c.ev("document.querySelector('.msg-bot .source-card').click()")
        c.wait("!!document.querySelector('.modal .src-excerpt')", 6, "来源摘录弹窗")
        print("SOURCE MODAL:", c.ev("JSON.stringify({title:document.querySelector('.modal-head h3').textContent, meta:document.querySelector('.src-modal-meta').innerText.replace(/\\n/g,' '), excerpt:(document.querySelector('.src-excerpt')||{}).innerText.slice(0,70), hasGoto:!!document.querySelector('.modal-foot [data-act=\"goto\"]')})"))
        time.sleep(0.35)
        c.shot("02-source-modal")
        jumped = c.ev("""(()=>{const cards=[...document.querySelectorAll('.msg-bot .source-card')]; for(const card of cards){ const m=document.querySelector('.modal'); if(m){ const cl=m.querySelector('[data-act="close"]'); if(cl) cl.click(); } card.click(); const g=document.querySelector('.modal [data-act="goto"]'); if(g){ g.click(); if(location.hash==='#/compare' && document.querySelector('.unit-layout')) return true; } const m2=document.querySelector('.modal'); if(m2){ const cl2=m2.querySelector('[data-act="close"]'); if(cl2) cl2.click(); } } return false;})()""")
        print("GOTO TRIED:", jumped)
        c.wait("location.hash==='#/compare' && !!document.querySelector('.unit-layout')", 10, "跳转主题对照")
        c.wait("!!document.querySelector('.unit-item.active')", 5, "单元激活")
        print("GOTO UNIT:", c.ev("JSON.stringify({hash:location.hash, active:document.querySelector('.unit-item.active .ui-text b').textContent, navActive:document.querySelector('.rail-link.active b').textContent, modalGone:!document.querySelector('.modal')})"))
        c.wait("document.querySelectorAll('.mcard').length===3 && document.querySelectorAll('.pick-chip.on').length===3", 5, "自选对照卡（默认 3 种）")
        print("UNIT DETAIL:", c.ev("JSON.stringify({mcards:document.querySelectorAll('.mcard').length, picks:[...document.querySelectorAll('.pick-chip.on b')].map(x=>x.textContent), absent:document.querySelectorAll('.mcard.is-absent').length, others:document.querySelectorAll('.other-card').length, related:document.querySelectorAll('.rel-card').length, baseSecs:document.querySelectorAll('.base-sec').length})"))
        c.shot("03-compare-unit", full=True)

        # 结构对照
        c.ev("document.querySelector('.subnav-btn[data-tab=\"compare\"]').click()")
        c.wait("!!document.querySelector('.matrix')", 6, "结构对照")
        print("COMPARE:", c.ev("JSON.stringify({cards:document.querySelectorAll('.cmp-card').length, rows:document.querySelectorAll('.matrix tbody tr').length, cols:document.querySelectorAll('.matrix thead th').length, skel:document.querySelectorAll('.skel-col').length, badges:document.querySelectorAll('.cmp-card .cc-tag, .pick-bar .pick-chip:not(.on)').length})"))
        # 自选对比：已选满 3 种时再点第 4 种 → 不生效；点掉一种 → 2 种；再点一种 → 3 种；刷新后保持
        c.ev("document.querySelector('.pick-chip[data-pick=\"guo\"]').click()")
        c.wait("document.querySelectorAll('.pick-chip.on').length===3 && document.querySelectorAll('.cmp-card').length===3", 4, "满 3 不可再加")
        c.ev("document.querySelector('.pick-chip.on[data-pick=\"zhou\"]').click()")
        c.wait("document.querySelectorAll('.pick-chip.on').length===2 && document.querySelectorAll('.cmp-card').length===2 && document.querySelectorAll('.matrix thead th').length===3 && document.querySelectorAll('.skel-col').length===2", 5, "取消一种后 2 种对比")
        print("PICK TWO:", c.ev("JSON.stringify({picks:[...document.querySelectorAll('.pick-chip.on b')].map(x=>x.textContent), cards:[...document.querySelectorAll('.cmp-card h3')].map(x=>x.textContent), cols:document.querySelectorAll('.matrix thead th').length, skel:document.querySelectorAll('.skel-col').length, store:JSON.parse(localStorage.getItem('jigu.cmp.pick.gudwen')||'[]')})"))
        c.ev("document.querySelector('.pick-chip[data-pick=\"guo\"]').click()")
        c.wait("document.querySelectorAll('.pick-chip.on').length===3 && document.querySelectorAll('.cmp-card').length===3 && document.querySelectorAll('.matrix thead th').length===4", 5, "换成三种对比")
        c.ev("document.querySelector('.pick-chip.on[data-pick=\"guo\"]').click()")
        c.wait("document.querySelectorAll('.pick-chip.on').length===2", 4, "回到两种")
        c.ev("document.querySelector('.pick-chip[data-pick=\"zhou\"]').click()")
        c.wait("document.querySelectorAll('.pick-chip.on').length===3 && document.querySelectorAll('.pick-chip.on[data-pick=\"zhou\"]').length===1", 5, "恢复默认三种")
        print("PICK THREE:", c.ev("JSON.stringify({picks:[...document.querySelectorAll('.pick-chip.on b')].map(x=>x.textContent), cards:document.querySelectorAll('.cmp-card').length, cols:document.querySelectorAll('.matrix thead th').length, skel:document.querySelectorAll('.skel-col').length})"))
        c.shot("04-compare-matrix", full=True)
        # 矩阵跳转目录
        c.ev("document.querySelector('.mx-cell[data-gotoc=\"zhou\"]').click()")
        c.wait("!!document.querySelector('#toc-q') && document.querySelector('.book-tab.active b').textContent==='周少川本'", 6, "矩阵跳转周少川本目录")
        print("MATRIX JUMP:", c.ev("JSON.stringify({book:document.querySelector('.book-tab.active b').textContent, q:document.querySelector('#toc-q').value, count:document.querySelector('#toc-count').textContent, chs:document.querySelectorAll('.toc-ch').length})"))
        c.shot("05-toc-filtered", full=True)
        # 清空筛选
        c.ev("(()=>{const i=document.querySelector('#toc-q'); i.value=''; i.dispatchEvent(new Event('input')); return true;})()")
        c.wait("document.querySelectorAll('.toc-ch').length===5", 5, "周少川本完整目录")
        print("ZHOU TOC:", c.ev("JSON.stringify({chs:document.querySelectorAll('.toc-ch').length, subs:document.querySelectorAll('.toc-sub').length, end:document.querySelectorAll('.toc-end-item').length, count:document.querySelector('#toc-count').textContent, kicker:document.querySelector('.book-bar h2').textContent})"))
        # 打开 PDF
        c.ev("document.querySelector('[data-viewer=\"zhou\"]').click()")
        c.wait("!!document.querySelector('.pdf-pane iframe')", 5, "PDF 面板")
        print("PDF PANE:", c.ev("JSON.stringify({src:document.querySelector('.pdf-pane iframe').getAttribute('src'), name:document.querySelector('.pdf-name').textContent, withViewer:!!document.querySelector('.toc-layout.with-viewer')})"))
        c.shot("06-toc-pdf")
        c.ev("document.querySelector('#pdf-close').click()")
        c.wait("!document.querySelector('.pdf-pane')", 4, "关闭 PDF")
        # 筛选郑樵
        c.ev("(()=>{const i=document.querySelector('#toc-q'); i.value='郑樵'; i.dispatchEvent(new Event('input')); return true;})()")
        c.wait("document.querySelectorAll('.toc-ch').length===1", 4, "筛选郑樵")
        print("ZHOU FILTER:", c.ev("JSON.stringify({chs:document.querySelectorAll('.toc-ch').length, subs:document.querySelectorAll('.toc-sub').length, secs:document.querySelectorAll('.toc-sec').length, count:document.querySelector('#toc-count').textContent, sub:document.querySelector('.toc-sub')?document.querySelector('.toc-sub').innerText.replace(/\\n/g,' '):''})"))
        # 切基准本
        c.ev("document.querySelector('.book-tab[data-tocbook=\"zhangsanxi\"]').click()")
        c.wait("document.querySelectorAll('.toc-ch').length===11 && document.querySelector('#toc-count').textContent.includes('11 章')", 6, "基准本目录")
        print("BASE TOC:", c.ev("JSON.stringify({chs:document.querySelectorAll('.toc-ch').length, subs:document.querySelectorAll('.toc-sub').length, backs:document.querySelectorAll('.toc-ch-back').length, count:document.querySelector('#toc-count').textContent})"))
        c.shot("07-toc-base", full=True)

        # 教材谱系
        c.ev("document.querySelector('.subnav-btn[data-tab=\"editions\"]').click()")
        c.wait("!!document.querySelector('.timeline')", 6, "教材谱系")
        print("EDITIONS:", c.ev("JSON.stringify({timeline:document.querySelectorAll('.tl-row').length, inSite:document.querySelectorAll('.tl-row.in-site').length, mono:document.querySelectorAll('.mono-card').length, links:document.querySelectorAll('.timeline [data-gotoc]').length})"))
        c.shot("08-editions", full=True)
        c.ev("document.querySelector('.mono-row.in-site [data-gotoc=\"zhou\"]').click()")
        c.wait("!!document.querySelector('#toc-q') && document.querySelector('.book-tab.active b').textContent==='周少川本'", 6, "谱系跳目录")

        # 异同实录
        c.ev("document.querySelector('.subnav-btn[data-tab=\"debates\"]').click()")
        c.wait("document.querySelectorAll('.debate-card').length===5", 6, "异同实录")
        print("DEBATES:", c.ev("JSON.stringify({cards:document.querySelectorAll('.debate-card').length, items:document.querySelectorAll('.dc-item').length, quotes:document.querySelectorAll('.debate-card blockquote').length, proposals:document.querySelectorAll('.dc-proposal').length})"))
        c.shot("09-debates", full=True)

        # 返回主题对照，补录/删除
        c.ev("document.querySelector('.subnav-btn[data-tab=\"units\"]').click()")
        c.wait("!!document.querySelector('.unit-layout')", 5, "返回主题对照")
        c.ev("document.querySelector('.unit-item[data-unit=\"collation\"]').click()")
        c.wait("document.querySelector('.unit-item.active .ui-text b').textContent.includes('校勘')", 4, "选中校勘单元")
        c.ev("document.querySelector('[data-patch]').click()")
        c.wait("!!document.querySelector('#nf-book')", 4, "补录表单")
        c.ev("""(()=>{document.querySelector('#nf-book').value='黄永年《古籍版本学》'; document.querySelector('#nf-loc').value='第二章（p.40）'; document.querySelector('#nf-quote').value='测试引文一条'; document.querySelector('#nf-note').value='e2e 补录'; document.querySelector('.modal-foot [data-act=\"save\"]').click(); return true;})()""")
        c.wait("document.querySelectorAll('.note-card').length===1 && !document.querySelector('.modal')", 6, "补录保存")
        print("NOTE ADD:", c.ev("JSON.stringify({note:document.querySelector('.note-card b').textContent, loc:document.querySelector('.note-card .nc-loc').textContent, pill:document.querySelector('.notes-block .count-pill').textContent})"))
        c.shot("10-note-added")
        c.ev("document.querySelector('[data-delnote]').click()")
        c.wait("!!document.querySelector('.modal [data-act=\"yes\"]')", 4, "删除确认")
        c.ev("document.querySelector('.modal [data-act=\"yes\"]').click()")
        c.wait("!document.querySelector('.note-card') && document.querySelector('.notes-block .count-pill').textContent==='0'", 6, "补录删除")
        print("NOTE DELETE: ok, empty:", c.ev("!!document.querySelector('.empty-line')"))

        # ---------- 多课程：文学理论 ----------
        c.ev("location.hash='#/compare'")
        c.wait("!!document.querySelector('.course-tabs') && document.querySelectorAll('.course-tab').length===7", 8, "课程切换条")
        print("COURSE TABS:", c.ev("JSON.stringify([...document.querySelectorAll('.course-tab')].map(b=>b.innerText.replace(/\\n/g,' ')))"))
        c.ev("document.querySelector('.course-tab[data-course=\"lilun\"]').click()")
        c.wait("document.querySelector('.course-tab.active') && document.querySelector('.course-tab.active').dataset.course==='lilun' && !!document.querySelector('.unit-layout')", 10, "切换到文学理论")
        print("LILUN UNITS:", c.ev("JSON.stringify({h1:document.querySelector('.view-head h1').textContent, lede:document.querySelector('.view-head .lede').textContent.slice(0,40), rail:document.querySelectorAll('.unit-item').length, active:document.querySelector('.unit-item.active .ui-text b').textContent, baseSecs:document.querySelectorAll('.base-sec').length, cards:[...document.querySelectorAll('.mcard-id b')].map(x=>x.textContent), others:document.querySelectorAll('.other-card').length, tabs:[...document.querySelectorAll('.subnav-btn b')].map(x=>x.textContent), relGrid:!!document.querySelector('.related-grid')})"))
        c.shot("14-lilun-unit", full=True)
        # 切到第二章，看对照
        c.ev("document.querySelectorAll('.unit-item')[1].click()")
        c.wait("document.querySelector('.unit-item.active').dataset.unit==='ch2'", 5, "文学理论第二章")
        print("LILUN CH2:", c.ev("JSON.stringify({active:document.querySelector('.unit-item.active .ui-text b').textContent, base:document.querySelector('.base-sec .bs-line span').textContent, cards:document.querySelectorAll('.mcard').length})"))
        # 结构对照
        c.ev("document.querySelector('.subnav-btn[data-tab=\"compare\"]').click()")
        c.wait("!!document.querySelector('.matrix') && document.querySelectorAll('.cmp-card').length===3 && document.querySelectorAll('.matrix tbody tr').length===16", 8, "文学理论结构对照")
        print("LILUN MATRIX:", c.ev("JSON.stringify({cards:[...document.querySelectorAll('.cmp-card h3')].map(x=>x.textContent), cols:document.querySelectorAll('.matrix thead th').length, rows:document.querySelectorAll('.matrix tbody tr').length, absent:document.querySelectorAll('.mx-none').length, skel:document.querySelectorAll('.skel-col').length, skelHead:document.querySelector('.skel-col .skel-head small').textContent})"))
        c.shot("15-lilun-matrix", full=True)
        # 矩阵点击 → 跳新编本目录
        c.ev("document.querySelector('.matrix tbody tr:nth-child(1) .mx-cell[data-gotoc=\"xinbian\"]').click()")
        c.wait("!!document.querySelector('#toc-q') && document.querySelector('.book-tab.active b').textContent==='新编本' && document.querySelectorAll('.toc-ch').length===1", 8, "新编本目录筛选")
        print("XINBIAN TOC:", c.ev("JSON.stringify({book:document.querySelector('.book-tab.active b').textContent, count:document.querySelector('#toc-count').textContent, chs:document.querySelectorAll('.toc-ch').length, secs:document.querySelectorAll('.toc-sec').length})"))
        c.ev("(()=>{const i=document.querySelector('#toc-q'); i.value=''; i.dispatchEvent(new Event('input')); return true;})()")
        c.wait("document.querySelectorAll('.toc-ch').length===13", 5, "新编本完整目录")
        print("XINBIAN FULL:", c.ev("JSON.stringify({chs:document.querySelectorAll('.toc-ch').length, secs:document.querySelectorAll('.toc-sec').length, count:document.querySelector('#toc-count').textContent, chips:document.querySelector('.bb-chips').innerText.replace(/\\n/g,' | ')})"))
        c.shot("16-lilun-xinbian-toc", full=True)
        # 基准本（童庆炳）目录 + PDF
        c.ev("document.querySelector('.book-tab[data-tocbook=\"tongqingbing\"]').click()")
        c.wait("document.querySelectorAll('.toc-ch').length===16 && document.querySelector('#toc-count').textContent.includes('16 章')", 6, "童庆炳本目录")
        print("TQB TOC:", c.ev("JSON.stringify({chs:document.querySelectorAll('.toc-ch').length, subs:document.querySelectorAll('.toc-sub').length, count:document.querySelector('#toc-count').textContent, firstPage:document.querySelector('.toc-pg').textContent, end:document.querySelectorAll('.toc-end-item').length, viewerBtn:document.querySelector('.bb-actions .btn').textContent})"))
        c.ev("(()=>{const i=document.querySelector('#toc-q'); i.value='典型'; i.dispatchEvent(new Event('input')); return true;})()")
        c.wait("document.querySelectorAll('.toc-ch').length===1", 4, "童庆炳本筛选典型")
        print("TQB FILTER:", c.ev("JSON.stringify({chs:document.querySelectorAll('.toc-ch').length, count:document.querySelector('#toc-count').textContent})"))
        c.ev("(()=>{const i=document.querySelector('#toc-q'); i.value=''; i.dispatchEvent(new Event('input')); return true;})()")
        c.ev("document.querySelector('[data-viewer=\"full\"]').click()")
        c.wait("!!document.querySelector('.pdf-pane iframe')", 5, "童庆炳 PDF 面板")
        print("TQB PDF:", c.ev("JSON.stringify({src:document.querySelector('.pdf-pane iframe').getAttribute('src'), name:document.querySelector('.pdf-name').textContent})"))
        c.shot("17-lilun-tqb-toc", full=False)
        c.ev("document.querySelector('#pdf-close').click()")
        c.wait("!document.querySelector('.pdf-pane')", 4, "关闭童庆炳 PDF")
        # 马工程本目录：绪论 + 十章、节/目、带页码、PDF
        c.ev("document.querySelector('.book-tab[data-tocbook=\"makesi\"]').click()")
        c.wait("document.querySelectorAll('.toc-ch').length===11 && document.querySelector('#toc-count').textContent.includes('34 节') && document.querySelectorAll('.toc-sub').length>60", 8, "马工程本目录")
        print("MAKESI TOC:", c.ev("JSON.stringify({chs:document.querySelectorAll('.toc-ch').length, secs:document.querySelectorAll('.toc-sec').length, subs:document.querySelectorAll('.toc-sub').length, count:document.querySelector('#toc-count').textContent, firstCh:document.querySelector('.toc-ch h3').textContent, firstPage:document.querySelector('.toc-pg').textContent, end:document.querySelectorAll('.toc-end-item').length, chips:document.querySelector('.bb-chips').innerText.replace(/\\n/g,' | '), detail:document.querySelector('.bb-detail').innerText.slice(0,30), btn:document.querySelector('.bb-actions .btn').textContent})"))
        c.ev("(()=>{const i=document.querySelector('#toc-q'); i.value='意蕴'; i.dispatchEvent(new Event('input')); return true;})()")
        c.wait("document.querySelectorAll('.toc-ch').length===1", 5, "马工程本筛选意蕴")
        print("MAKESI FILTER:", c.ev("JSON.stringify({hs:document.querySelector('.toc-ch h3').textContent, count:document.querySelector('#toc-count').textContent, subs:document.querySelectorAll('.toc-sub').length})"))
        c.ev("(()=>{const i=document.querySelector('#toc-q'); i.value=''; i.dispatchEvent(new Event('input')); return true;})()")
        c.wait("document.querySelectorAll('.toc-ch').length===11", 5, "马工程本完整目录")
        c.shot("21-lilun-makesi-toc", full=True)
        c.ev("document.querySelector('[data-viewer=\"makesi\"]').click()")
        c.wait("!!document.querySelector('.pdf-pane iframe')", 5, "马工程本 PDF 面板")
        print("MAKESI PDF:", c.ev("JSON.stringify({src:document.querySelector('.pdf-pane iframe').getAttribute('src'), name:document.querySelector('.pdf-name').textContent})"))
        c.ev("document.querySelector('#pdf-close').click()")
        c.wait("!document.querySelector('.pdf-pane')", 4, "关闭马工程本 PDF")
        # 韦勒克本目录：四部十九章、部级分栏、带页码、PDF
        c.ev("document.querySelector('.book-tab[data-tocbook=\"weilek\"]').click()")
        c.wait("document.querySelectorAll('.toc-ch').length===19 && document.querySelectorAll('.part-title').length===4", 8, "韦勒克本目录")
        print("WEILEK TOC:", c.ev("JSON.stringify({chs:document.querySelectorAll('.toc-ch').length, parts:[...document.querySelectorAll('.part-title')].map(x=>x.textContent), pages:[...document.querySelectorAll('.toc-pg')].slice(0,4).map(x=>x.textContent), lastPage:document.querySelectorAll('.toc-pg')[18].textContent, count:document.querySelector('#toc-count').textContent, end:[...document.querySelectorAll('.toc-end-item')].map(x=>x.innerText.replace(/\\n/g,' ')), chips:document.querySelector('.bb-chips').innerText.replace(/\\n/g,' | '), btn:document.querySelector('.bb-actions .btn').textContent})"))
        c.ev("(()=>{const i=document.querySelector('#toc-q'); i.value='142'; i.dispatchEvent(new Event('input')); return true;})()")
        c.ev("(()=>{const i=document.querySelector('#toc-q'); i.value='格律'; i.dispatchEvent(new Event('input')); return true;})()")
        c.wait("document.querySelectorAll('.toc-ch').length===1", 5, "韦勒克本筛选格律")
        print("WEILEK FILTER:", c.ev("JSON.stringify({hs:document.querySelector('.toc-ch h3').textContent, count:document.querySelector('#toc-count').textContent})"))
        c.ev("(()=>{const i=document.querySelector('#toc-q'); i.value=''; i.dispatchEvent(new Event('input')); return true;})()")
        c.wait("document.querySelectorAll('.toc-ch').length===19", 5, "韦勒克本完整目录")
        c.shot("22-lilun-weilek-toc", full=True)
        c.ev("document.querySelector('[data-viewer=\"weilek\"]').click()")
        c.wait("!!document.querySelector('.pdf-pane iframe')", 5, "韦勒克本 PDF 面板")
        print("WEILEK PDF:", c.ev("JSON.stringify({src:document.querySelector('.pdf-pane iframe').getAttribute('src'), name:document.querySelector('.pdf-name').textContent})"))
        c.ev("document.querySelector('#pdf-close').click()")
        c.wait("!document.querySelector('.pdf-pane')", 4, "关闭韦勒克本 PDF")
        # 文学原理本目录：导言 + 六章、节/目三级、带页码、PDF
        c.ev("document.querySelector('.book-tab[data-tocbook=\"yuanli\"]').click()")
        c.wait("document.querySelectorAll('.toc-ch').length===7 && document.querySelector('#toc-count').textContent.includes('17 节') && document.querySelectorAll('.toc-sub').length===40", 8, "文学原理本目录")
        print("YUANLI TOC:", c.ev("JSON.stringify({chs:document.querySelectorAll('.toc-ch').length, secs:document.querySelectorAll('.toc-sec').length, subs:document.querySelectorAll('.toc-sub').length, count:document.querySelector('#toc-count').textContent, firstCh:document.querySelector('.toc-ch h3').textContent, firstPage:document.querySelector('.toc-pg').textContent, lastPage:[...document.querySelectorAll('.toc-pg')].pop().textContent, end:[...document.querySelectorAll('.toc-end-item')].map(x=>x.innerText.replace(/\\n/g,' ')), chips:document.querySelector('.bb-chips').innerText.replace(/\\n/g,' | '), detail:document.querySelector('.bb-detail').innerText.slice(0,26), btn:document.querySelector('.bb-actions .btn').textContent})"))
        c.ev("(()=>{const i=document.querySelector('#toc-q'); i.value='意境'; i.dispatchEvent(new Event('input')); return true;})()")
        c.wait("document.querySelectorAll('.toc-ch').length===1", 5, "文学原理本筛选意境")
        print("YUANLI FILTER:", c.ev("JSON.stringify({hs:document.querySelector('.toc-ch h3').textContent, secs:document.querySelectorAll('.toc-sec').length, subs:document.querySelectorAll('.toc-sub').length, count:document.querySelector('#toc-count').textContent})"))
        c.ev("(()=>{const i=document.querySelector('#toc-q'); i.value=''; i.dispatchEvent(new Event('input')); return true;})()")
        c.wait("document.querySelectorAll('.toc-ch').length===7", 5, "文学原理本完整目录")
        c.shot("23-lilun-yuanli-toc", full=True)
        c.ev("document.querySelector('[data-viewer=\"yuanli\"]').click()")
        c.wait("!!document.querySelector('.pdf-pane iframe')", 5, "文学原理本 PDF 面板")
        print("YUANLI PDF:", c.ev("JSON.stringify({src:document.querySelector('.pdf-pane iframe').getAttribute('src'), name:document.querySelector('.pdf-name').textContent})"))
        c.ev("document.querySelector('#pdf-close').click()")
        c.wait("!document.querySelector('.pdf-pane')", 4, "关闭文学原理本 PDF")
        # 补录隔离测试
        c.ev("document.querySelector('.subnav-btn[data-tab=\"units\"]').click()")
        c.wait("!!document.querySelector('.unit-layout')", 5, "回文学理论主题")
        c.ev("document.querySelector('[data-patch]').click()")
        c.wait("!!document.querySelector('#nf-book')", 4, "文学理论补录表单")
        c.ev("""(()=>{document.querySelector('#nf-book').value='测试本《文学理论》'; document.querySelector('#nf-loc').value='第一章'; document.querySelector('#nf-quote').value='e2e 引文'; document.querySelector('.modal-foot [data-act=\"save\"]').click(); return true;})()""")
        c.wait("document.querySelectorAll('.note-card').length===1 && !document.querySelector('.modal')", 6, "文学理论补录保存")
        print("LILUN NOTE:", c.ev("JSON.stringify({notes:document.querySelectorAll('.note-card').length})"))
        c.ev("document.querySelector('[data-delnote]').click()")
        c.wait("!!document.querySelector('.modal [data-act=\"yes\"]')", 4, "删除文学理论补录确认")
        c.ev("document.querySelector('.modal [data-act=\"yes\"]').click()")
        c.wait("!document.querySelector('.note-card')", 6, "文学理论补录删除")

        # 其余三门课程：结构对照与目录
        for cid, nbooks, nrows, ntocs in [("gudai", 4, 9, 4), ("xiandangdai", 3, 37, 3), ("gudaihanyu", 2, 14, 2), ("yuyan", 3, 10, 3), ("piping", 7, 18, 7)]:
            c.ev(f"document.querySelector('.course-tab[data-course=\"{cid}\"]').click()")
            c.wait(f"document.querySelector('.course-tab.active') && document.querySelector('.course-tab.active').dataset.course==='{cid}' && !!document.querySelector('.unit-layout')", 10, "切换课程 " + cid)
            c.ev("document.querySelector('.subnav-btn[data-tab=\"compare\"]').click()")
            exp_cards = min(3, nbooks)
            c.wait(f"!!document.querySelector('.matrix') && document.querySelectorAll('.cmp-card').length==={exp_cards} && document.querySelectorAll('.matrix tbody tr').length==={nrows} && document.querySelectorAll('.matrix thead th').length==={exp_cards + 1}", 8, "结构对照 " + cid)
            info = c.ev("JSON.stringify({h1:document.querySelector('.view-head h1').textContent, cards:[...document.querySelectorAll('.cmp-card h3')].map(x=>x.textContent), cols:document.querySelectorAll('.matrix thead th').length, rows:document.querySelectorAll('.matrix tbody tr').length, absent:document.querySelectorAll('.mx-none').length})")
            print(f"COURSE {cid} MATRIX:", info)
            c.shot(f"18-{cid}-matrix", full=True)
            c.ev("document.querySelector('.subnav-btn[data-tab=\"toc\"]').click()")
            c.wait(f"document.querySelectorAll('.book-tab').length==={ntocs} && !!document.querySelector('#toc-list')", 6, "目录 " + cid)
            print(f"COURSE {cid} TOC:", c.ev("JSON.stringify({tabs:[...document.querySelectorAll('.book-tab b')].map(x=>x.textContent), chs:document.querySelectorAll('.toc-ch').length, secs:document.querySelectorAll('.toc-sec').length, count:document.querySelector('#toc-count').textContent, chips:document.querySelector('.bb-chips').innerText.replace(/\\n/g,' | ')})"))
            c.shot(f"19-{cid}-toc", full=True)
            # 选书排行（四张从夯到拉榜单，点击榜名切换）
            c.ev("document.querySelector('.subnav-btn[data-tab=\"tier\"]').click()")
            c.wait(f"!!document.querySelector('.rank-tabs') && document.querySelectorAll('.rank-tab').length===4 && document.querySelectorAll('.tier-row').length===5 && document.querySelectorAll('.cl-pool-drop .bk').length==={nbooks}", 6, "选书排行 " + cid)
            print(f"COURSE {cid} TIER:", c.ev("JSON.stringify({tabs:[...document.querySelectorAll('.rank-tab b')].map(x=>x.textContent), active:document.querySelector('.rank-tab.active b').textContent, tiers:[...document.querySelectorAll('.tier-label b')].map(x=>x.textContent), pool:document.querySelectorAll('.cl-pool-drop .bk').length, photos:document.querySelectorAll('.cl-pool-drop .bk img.bk-img').length, names:[...document.querySelectorAll('.cl-pool-drop .bk-short')].map(x=>x.textContent)})"))
            c.shot(f"19b-{cid}-tier", full=True)
            c.wait(f"document.querySelectorAll('.cl-pool-drop .bk img.bk-img').length==={nbooks} && [...document.querySelectorAll('.cl-pool-drop .bk img.bk-img')].every(i=>i.complete && i.naturalWidth>0)", 6, "原书书影加载 " + cid)

        # 选书排行（语言学课程）：点选入档 → 切换榜（各榜独立）→ 拖拽入档 → 放回待排 → 重置本榜
        c.ev("document.querySelector('.course-tab[data-course=\"yuyan\"]').click()")
        c.wait("document.querySelector('.course-tab.active').dataset.course==='yuyan' && !!document.querySelector('.unit-layout')", 8, "切回语言学")
        c.ev("document.querySelector('.subnav-btn[data-tab=\"tier\"]').click()")
        c.wait("!!document.querySelector('.rank-tabs') && document.querySelectorAll('.cl-pool-drop .bk').length===3", 6, "语言学选书排行")
        c.wait("document.querySelectorAll('.cl-pool-drop .bk img.bk-img').length===3 && [...document.querySelectorAll('.cl-pool-drop .bk img.bk-img')].every(i=>i.complete && i.naturalWidth>0)", 6, "原书书影加载")
        print("COVER IMGS:", c.ev("JSON.stringify([...document.querySelectorAll('.cl-pool-drop .bk img.bk-img')].map(i=>({src:i.getAttribute('src'), w:i.naturalWidth, h:i.naturalHeight})))"))
        c.ev("document.querySelector('.cl-pool-drop .bk[data-book=\"yefeisheng\"]').click()")
        c.wait("document.querySelectorAll('.cl-pool-drop .bk.picked').length===1", 4, "选中书影")
        c.ev("document.querySelector('.tier-row[data-tier=\"hang\"] .tier-label').click()")
        c.wait("document.querySelectorAll('.cl-drop[data-tier=\"hang\"] .bk').length===1 && document.querySelectorAll('.cl-pool-drop .bk').length===2", 5, "点选入档")
        print("TIER PICK:", c.ev("JSON.stringify({hang:[...document.querySelectorAll('.cl-drop[data-tier=\"hang\"] .bk')].map(x=>x.dataset.book), pool:document.querySelectorAll('.cl-pool-drop .bk').length, tabCount:document.querySelector('.rank-tab.active [data-rank-count]').textContent, store:JSON.parse(localStorage.getItem('jigu.tierboard.yuyan')||'null')})"))
        c.ev("document.querySelector('.rank-tab[data-rank=\"kaoyan\"]').click()")
        c.wait("document.querySelector('.rank-tab.active').dataset.rank==='kaoyan' && document.querySelectorAll('.cl-drop[data-tier=\"hang\"] .bk').length===0 && document.querySelectorAll('.cl-pool-drop .bk').length===3", 5, "切换榜单")
        print("TIER SWITCH:", c.ev("JSON.stringify({active:document.querySelector('.rank-tab.active b').textContent, pool:document.querySelectorAll('.cl-pool-drop .bk').length, tiers:[...document.querySelectorAll('.tier-label b')].map(x=>x.textContent)})"))
        c.ev("""(()=>{const card=document.querySelector('.cl-pool-drop .bk[data-book=\"dongxiufang\"]'); const row=document.querySelector('.tier-row[data-tier=\"la\"]'); const dt=new DataTransfer();
          card.dispatchEvent(new DragEvent('dragstart',{bubbles:true,cancelable:true,dataTransfer:dt}));
          row.dispatchEvent(new DragEvent('dragover',{bubbles:true,cancelable:true,dataTransfer:dt}));
          row.dispatchEvent(new DragEvent('drop',{bubbles:true,cancelable:true,dataTransfer:dt}));
          card.dispatchEvent(new DragEvent('dragend',{bubbles:true,cancelable:true,dataTransfer:dt})); return true;})()""")
        c.wait("document.querySelectorAll('.cl-drop[data-tier=\"la\"] .bk').length===1 && document.querySelectorAll('.cl-pool-drop .bk').length===2", 5, "拖拽入档")
        print("TIER DRAG:", c.ev("JSON.stringify({la:[...document.querySelectorAll('.cl-drop[data-tier=\"la\"] .bk')].map(x=>x.dataset.book), pool:document.querySelectorAll('.cl-pool-drop .bk').length, store:JSON.parse(localStorage.getItem('jigu.tierboard.yuyan')||'null')})"))
        c.shot("19c-yuyan-tier-moved", full=True)
        c.ev("document.querySelector('.cl-drop[data-tier=\"la\"] .bk').click()")
        c.wait("document.querySelectorAll('.cl-drop[data-tier=\"la\"] .bk.picked').length===1", 4, "选档上书影")
        c.ev("document.querySelector('.cl-pool .pool-head').click()")
        c.wait("document.querySelectorAll('.cl-drop[data-tier=\"la\"] .bk').length===0 && document.querySelectorAll('.cl-pool-drop .bk').length===3", 5, "放回待排")
        c.ev("document.querySelector('#tier-reset').click()")
        c.wait("!!document.querySelector('.modal [data-act=\"yes\"]')", 4, "重置本榜确认")
        c.ev("document.querySelector('.modal [data-act=\"yes\"]').click()")
        c.wait("document.querySelectorAll('.cl-pool-drop .bk').length===3 && !document.querySelector('.modal')", 5, "重置本榜")
        print("TIER RESET:", c.ev("JSON.stringify({pool:document.querySelectorAll('.cl-pool-drop .bk').length, active:document.querySelector('.rank-tab.active').dataset.rank, store:JSON.parse(localStorage.getItem('jigu.tierboard.yuyan')||'null')})"))
        c.ev("document.querySelector('.rank-tab[data-rank=\"beginner\"]').click()")
        c.wait("document.querySelector('.rank-tab.active').dataset.rank==='beginner' && document.querySelectorAll('.cl-drop[data-tier=\"hang\"] .bk').length===1 && document.querySelectorAll('.cl-pool-drop .bk').length===2", 5, "切回初学榜首")
        print("TIER INDEP:", c.ev("JSON.stringify({active:document.querySelector('.rank-tab.active b').textContent, hang:[...document.querySelectorAll('.cl-drop[data-tier=\"hang\"] .bk')].map(x=>x.dataset.book), tabCounts:[...document.querySelectorAll('.rank-tab')].map(x=>x.dataset.rank+':'+(x.querySelector('[data-rank-count]').textContent||'-'))})"))
        c.ev("document.querySelector('#tier-reset').click()")
        c.wait("!!document.querySelector('.modal [data-act=\"yes\"]')", 4, "重置初学榜确认")
        c.ev("document.querySelector('.modal [data-act=\"yes\"]').click()")
        c.wait("document.querySelectorAll('.cl-drop .bk').length===0 && !document.querySelector('.modal')", 5, "重置初学榜")
        print("TIER RESET ALL:", c.ev("JSON.stringify({store:localStorage.getItem('jigu.tierboard.yuyan'), pool:document.querySelectorAll('.cl-pool-drop .bk').length})"))
        # ---------- 问学：文学理论问题 → 出处跳转文学理论对照 ----------
        c.ev("location.hash='#/ask'")
        c.wait("!!document.querySelector('.ask-view')", 6, "回问学")
        c.ev("(()=>{const i=document.querySelector('#qa-input'); i.value='童庆炳 文学理论教程 文学创造 价值追求'; i.dispatchEvent(new Event('input')); document.querySelector('#qa-send').click(); return true;})()")
        c.wait("!!document.querySelector('.msg-bot .answer-card:not(.pending)') && document.querySelectorAll('.msg-bot .source-card').length>0", 90, "文学理论问答")
        print("LILUN QA:", c.ev("JSON.stringify({mode:document.querySelector('.mode-tag').textContent, sources:[...document.querySelectorAll('.msg-bot .source-card')].slice(0,4).map(x=>x.querySelector('.sc-title').textContent), ans:(document.querySelector('.answer-text')||{}).innerText.slice(0,80)})"))
        # 点开第一个教材来源并跳转
        jumped = c.ev("""(()=>{const cards=[...document.querySelectorAll('.msg-bot .source-card')]; for(const card of cards){ card.click(); const g=document.querySelector('.modal [data-act=\"goto\"]'); if(g){ g.click(); return true;} document.querySelector('.modal [data-act=\"close\"]').click(); } return false;})()""")
        c.wait("location.hash==='#/compare' && !!document.querySelector('.course-tab.active') && document.querySelector('.course-tab.active').dataset.course==='lilun'", 10, "跳转文学理论对照")
        c.wait("!!document.querySelector('.unit-layout') && !!document.querySelector('.unit-item.active')", 6, "文学理论单元定位")
        print("LILUN QA JUMP:", c.ev("JSON.stringify({jumped:%s, course:document.querySelector('.course-tab.active').dataset.course, unit:document.querySelector('.unit-item.active .ui-text b').textContent, activeTab:document.querySelector('.subnav-btn.active b').textContent})" % ("true" if jumped else "false")))
        c.shot("20-lilun-qa-jump", full=True)

        # 设置弹窗
        c.ev("document.querySelector('#btn-settings').click()")
        c.wait("!!document.querySelector('.modal #st-pwd')", 4, "设置弹窗")
        print("SETTINGS:", c.ev("JSON.stringify({title:document.querySelector('.modal-head h3').textContent, models:document.querySelectorAll('#st-model option').length, status:document.querySelector('.settings-status b').textContent, hasClear:!!document.querySelector('[data-act=\"clear\"]')})"))
        time.sleep(0.3)
        c.shot("11-settings")
        c.ev("document.querySelector('.modal [data-act=\"cancel\"]').click()")
        c.wait("!document.querySelector('.modal')", 3, "关闭设置")

        # 移动端
        c.call("Emulation.setDeviceMetricsOverride", {"width": 390, "height": 844, "deviceScaleFactor": 2, "mobile": True})
        c.ev("location.hash='#/ask'")
        c.wait("!!document.querySelector('.ask-view .chat-empty')", 6, "移动端问答页")
        print("MOBILE ASK:", c.ev("JSON.stringify({w:window.innerWidth, sw:document.documentElement.scrollWidth, overflow:document.documentElement.scrollWidth>window.innerWidth+1})"))
        time.sleep(0.5)
        c.shot("12-mobile-ask", full=True)
        c.ev("location.hash='#/compare'")
        c.wait("!!document.querySelector('.compare-view')", 6, "移动端对照页")
        c.ev("document.querySelector('.subnav-btn[data-tab=\"units\"]').click()")
        c.wait("!!document.querySelector('.unit-layout')", 5, "移动端主题对照")
        print("MOBILE COMPARE:", c.ev("JSON.stringify({w:window.innerWidth, sw:document.documentElement.scrollWidth, overflow:document.documentElement.scrollWidth>window.innerWidth+1, cards:document.querySelectorAll('.mcard').length})"))
        time.sleep(0.5)
        c.shot("13-mobile-compare", full=False)

        errs = c.errors()
        print("ERRORS final:", errs)
        if errs:
            print("FAIL: console/runtime errors found")
            return 1
        print("DONE: all e2e checks passed")
        return 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    sys.exit(main())
