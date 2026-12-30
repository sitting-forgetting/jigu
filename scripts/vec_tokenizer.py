# -*- coding: utf-8 -*-
"""bge-small-zh-v1.5 中文 WordPiece 分词器（纯标准库，与浏览器端 bert-tokenizer 逻辑严格一致）。"""
import json
import os
import re
import unicodedata

QUERY_PREFIX = "为这个句子生成表示以用于检索相关文章："
MAX_LEN = 256
UNK_ID = 100
CLS_ID = 101
SEP_ID = 102


class BertWordPiece:
    def __init__(self, vocab_path):
        self.vocab = {}
        with open(vocab_path, encoding="utf-8") as f:
            for i, line in enumerate(f):
                tok = line.rstrip("\n")
                if tok not in self.vocab:
                    self.vocab[tok] = i

    @staticmethod
    def _clean(text):
        out = []
        for ch in text:
            cp = ord(ch)
            if cp in (0, 0xFFFD) or unicodedata.category(ch).startswith("C"):
                if cp in (9, 10, 13):
                    out.append(" ")
                continue
            out.append(ch)
        return "".join(out)

    @staticmethod
    def _is_ws(ch):
        return ch in (" ", "\t", "\n", "\r") or unicodedata.category(ch) == "Zs"

    @staticmethod
    def _is_punc(ch):
        cp = ord(ch)
        return (33 <= cp <= 47) or (58 <= cp <= 64) or (91 <= cp <= 96) or (123 <= cp <= 126) or unicodedata.category(ch).startswith("P")

    @staticmethod
    def _is_cjk(ch):
        cp = ord(ch)
        return (0x4E00 <= cp <= 0x9FFF) or (0x3400 <= cp <= 0x4DBF) or (0xF900 <= cp <= 0xFAFF) or (0x20000 <= cp <= 0x2FA1F)

    def _basic(self, text):
        text = self._clean(text).lower()
        spaced = []
        for ch in text:
            if self._is_ws(ch):
                spaced.append(" ")
            elif self._is_cjk(ch) or self._is_punc(ch):
                spaced.append(" " + ch + " ")
            else:
                spaced.append(ch)
        return "".join(spaced).split()

    def _wordpiece(self, word):
        if len(word) > 100:
            return [UNK_ID]
        ids, start = [], 0
        while start < len(word):
            end = len(word)
            cur = None
            while start < end:
                sub = word[start:end]
                if start > 0:
                    sub = "##" + sub
                if sub in self.vocab:
                    cur = self.vocab[sub]
                    break
                end -= 1
            if cur is None:
                return [UNK_ID]
            ids.append(cur)
            start = end
        return ids

    def encode(self, text, max_len=MAX_LEN):
        pieces = []
        for w in self._basic(text or ""):
            pieces.extend(self._wordpiece(w))
        ids = pieces[:max(8, max_len - 2)]
        return [CLS_ID] + ids + [SEP_ID]


def to_int64(arr):
    import numpy as np
    return np.asarray(arr, dtype=np.int64)


def encode_texts(sess, tokenizer, texts, is_query=False, batch_size=8, max_len=MAX_LEN):
    import numpy as np
    out = []
    for i in range(0, len(texts), batch_size):
        batch = []
        for t in texts[i:i + batch_size]:
            s = (QUERY_PREFIX + t) if is_query else t
            batch.append(tokenizer.encode(s, max_len=max_len))
        mx = max(len(b) for b in batch)
        ids, mask, tt = [], [], []
        for b in batch:
            pad = mx - len(b)
            ids.append(b + [0] * pad)
            mask.append([1] * len(b) + [0] * pad)
            tt.append([0] * mx)
        feeds = {
            "input_ids": np.asarray(ids, dtype=np.int64),
            "attention_mask": np.asarray(mask, dtype=np.int64),
            "token_type_ids": np.asarray(tt, dtype=np.int64),
        }
        hid = sess.run(None, feeds)[0]  # [B, L, 512]
        cls = hid[:, 0, :].astype(np.float32)  # CLS 池化
        norm = np.linalg.norm(cls, axis=1, keepdims=True) + 1e-12
        out.append(cls / norm)
    return np.vstack(out)


if __name__ == "__main__":
    import onnxruntime as ort
    base = os.path.expanduser("~/.cache/jigu-rag")
    tok = BertWordPiece(os.path.join(base, "vocab.txt"))
    print("sample tokens:", tok.encode("莎翁（Shakespeare）与《哈姆雷特》"))
    sess = ort.InferenceSession(os.path.join(base, "model_quantized.onnx"), providers=["CPUExecutionProvider"])
    qs = ["沙翁的悲剧作品", "Shakespeare 的悲剧", "莎士比亚的戏剧", "今天早餐吃了包子"]
    vs = encode_texts(sess, tok, qs, is_query=True)
    import numpy as np
    sim = (vs @ vs.T).round(3)
    for q, row in zip(qs, sim):
        print(q, "->", row.tolist())
