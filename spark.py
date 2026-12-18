#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星火大模型（星辰 MaaS，OpenAI 兼容 HTTP 接口）调用封装，仅用标准库。

密钥不入库：由 data/settings.json 或环境变量 SPARK_PASSWORD 提供。
"""
import json
import os
import urllib.error
import urllib.request

DEFAULT_ENDPOINT = "https://maas-api.cn-huabei-1.xf-yun.com/v2/chat/completions"
DEFAULT_MODEL = "spark-x2.6"


def _get(cfg, key, env):
    v = (cfg or {}).get(key)
    if v:
        return str(v).strip()
    return os.environ.get(env, "").strip()


def spark_ok(cfg):
    return bool(_get(cfg, "spark_password", "SPARK_PASSWORD"))


def spark_model(cfg):
    return _get(cfg, "spark_model", "SPARK_MODEL") or DEFAULT_MODEL


def spark_chat(cfg, messages, model=None, temperature=0.25, timeout=60):
    """调用星火对话接口，返回回答文本；失败抛出带原因的 RuntimeError。"""
    password = _get(cfg, "spark_password", "SPARK_PASSWORD")
    if not password:
        raise RuntimeError("未配置星火大模型 API Password")
    endpoint = _get(cfg, "spark_endpoint", "SPARK_ENDPOINT") or DEFAULT_ENDPOINT
    model_name = str(model or spark_model(cfg))
    payload = {
        "model": model_name,
        "messages": messages,
        "temperature": temperature,
        "stream": False,
    }
    if model_name.startswith("spark-"):
        payload["enable_thinking"] = False  # 关闭思考模式，RAG 综述答复从 ~20s 降到 ~6s
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(endpoint, data=body, headers={
        "Content-Type": "application/json",
        "Authorization": "Bearer " + password,
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "ignore")[:300]
        raise RuntimeError(f"星火接口返回 HTTP {e.code}：{detail}")
    except Exception as e:
        raise RuntimeError(f"星火接口请求失败：{e}")
    if data.get("choices") is None:
        raise RuntimeError("星火接口错误：" + json.dumps(data, ensure_ascii=False)[:300])
    try:
        return data["choices"][0]["message"]["content"].strip()
    except Exception:
        raise RuntimeError("星火接口返回格式异常：" + json.dumps(data, ensure_ascii=False)[:300])
