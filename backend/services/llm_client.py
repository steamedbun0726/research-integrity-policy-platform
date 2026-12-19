import asyncio
import json
import re
import time
from typing import Any

import httpx


def normalize_chat_url(base_url: str) -> str:
    url = base_url.strip().rstrip("/")
    if url.endswith("/chat/completions"):
        return url
    if url.endswith("/v1") or url.endswith("/v3") or re.search(r"/v\d+$", url):
        return f"{url}/chat/completions"
    return f"{url}/v1/chat/completions"


def normalize_models_url(base_url: str) -> str:
    chat_url = normalize_chat_url(base_url)
    return re.sub(r"/chat/completions$", "/models", chat_url)


def strip_thinking_tags(text: str) -> str:
    return re.sub(r"<think>[\s\S]*?</think>", "", text, flags=re.IGNORECASE).strip()


def extract_json_object(raw_text: str) -> dict[str, Any]:
    """Robustly parse a JSON object from LLM response text."""
    cleaned = strip_thinking_tags(raw_text)
    m = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", cleaned, flags=re.IGNORECASE)
    candidates = []
    if m:
        candidates.append(m.group(1))
    candidates.append(cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        candidates.append(cleaned[start : end + 1])

    for cand in candidates:
        try:
            obj = json.loads(cand)
            if isinstance(obj, dict):
                return obj
        except Exception:
            fixed = re.sub(r",\s*([}\]])", r"\1", cand)
            try:
                obj = json.loads(fixed)
                if isinstance(obj, dict):
                    return obj
            except Exception:
                continue
    raise ValueError(f"模型未返回合法 JSON 对象，原始输出前 200 字：{cleaned[:200]}")


async def call_chat_completion(
    base_url: str,
    api_key: str,
    model_id: str,
    messages: list[dict[str, str]],
    temperature: float = 0.1,
    max_tokens: int = 4096,
    timeout: float = 180.0,
    max_retries: int = 1,
    json_mode: bool = False,
    verify_ssl: bool = True,
    bypass_proxy: bool = False,
    extra_params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Call an OpenAI-compatible Chat Completions API (supports private SSL/no-proxy & extra params)."""
    if not base_url.strip().startswith(("http://", "https://")):
        raise RuntimeError(f"模型接口地址无效（{base_url}），请先在“大模型配置”中填写完整的 http(s):// 地址")

    url = normalize_chat_url(base_url)
    headers = {
        "Authorization": f"Bearer {api_key.strip()}",
        "Content-Type": "application/json",
    }
    payload: dict[str, Any] = {
        "model": model_id.strip(),
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if extra_params and isinstance(extra_params, dict):
        for k, v in extra_params.items():
            if k not in ("model", "messages"):
                payload[k] = v
    if json_mode:
        payload["response_format"] = {"type": "json_object"}

    last_err: Exception | None = None
    attempt = 0
    param_fixes = 0
    while attempt <= max_retries:
        t0 = time.perf_counter()
        try:
            async with httpx.AsyncClient(
                timeout=timeout,
                verify=verify_ssl,
                trust_env=not bypass_proxy,
            ) as client:
                resp = await client.post(url, headers=headers, json=payload)
            latency_ms = int((time.perf_counter() - t0) * 1000)

            if resp.status_code == 400 and json_mode and "response_format" in resp.text.lower() and param_fixes < 3:
                payload.pop("response_format", None)
                json_mode = False
                param_fixes += 1
                continue

            if resp.status_code == 400 and "temperature" in resp.text.lower() and payload.get("temperature") != 1 and param_fixes < 3:
                if "only 1" in resp.text.lower():
                    payload["temperature"] = 1
                else:
                    payload.pop("temperature", None)
                param_fixes += 1
                continue

            if resp.status_code in (429, 500, 502, 503, 504) and attempt < max_retries:
                attempt += 1
                await asyncio.sleep(2.0 * attempt)
                continue

            if resp.status_code >= 400:
                raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:400]}")

            data = resp.json()
            choices = data.get("choices") or []
            if not choices:
                raise RuntimeError(f"响应中缺少 choices 字段: {str(data)[:300]}")
            msg = choices[0].get("message") or {}
            content = msg.get("content") or msg.get("reasoning_content") or ""
            usage = data.get("usage") or {}
            return {
                "content": content,
                "prompt_tokens": int(usage.get("prompt_tokens") or 0),
                "completion_tokens": int(usage.get("completion_tokens") or 0),
                "latency_ms": latency_ms,
            }
        except Exception as e:
            last_err = e
            if attempt < max_retries:
                attempt += 1
                await asyncio.sleep(1.5 * attempt)
            else:
                break

    err_detail = f"{type(last_err).__name__}: {last_err}" if last_err else "未知错误"
    if "EOF occurred" in err_detail or "ConnectError" in err_detail:
        err_detail += "（目标网关无法建立连接或服务已下线，请确认服务状态为“服务中”且域名正确）"
    raise RuntimeError(f"大模型调用失败 ({model_id}): {err_detail}")


async def test_model_connection(
    base_url: str,
    api_key: str,
    model_id: str,
    verify_ssl: bool = True,
    bypass_proxy: bool = False,
    extra_params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not base_url.strip().startswith(("http://", "https://")):
        raise RuntimeError("请先填写有效的 http:// 或 https:// 正式服务外部地址")

    served_models: list[str] = []
    try:
        async with httpx.AsyncClient(timeout=15.0, verify=verify_ssl, trust_env=not bypass_proxy) as client:
            mr = await client.get(
                normalize_models_url(base_url),
                headers={"Authorization": f"Bearer {api_key.strip()}"},
            )
            if mr.status_code == 200:
                mdata = mr.json()
                served_models = [x.get("id", "") for x in (mdata.get("data") or []) if x.get("id")]
    except Exception:
        pass

    res = await call_chat_completion(
        base_url=base_url,
        api_key=api_key,
        model_id=model_id,
        messages=[
            {"role": "system", "content": "你是一个连通性测试助手。"},
            {"role": "user", "content": "17+25=? 只回复数字。"},
        ],
        temperature=0.0,
        max_tokens=2048,
        timeout=60.0,
        max_retries=0,
        verify_ssl=verify_ssl,
        bypass_proxy=bypass_proxy,
        extra_params=extra_params,
    )
    return {
        "ok": True,
        "reply": strip_thinking_tags(res["content"]).strip()[:80],
        "latency_ms": res["latency_ms"],
        "tokens": res["prompt_tokens"] + res["completion_tokens"],
        "served_models": served_models,
    }
