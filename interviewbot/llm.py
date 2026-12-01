"""Provider-agnostic LLM client: any OpenAI-compatible /chat/completions endpoint."""
from __future__ import annotations

import json
import re
import time

import httpx


class LLMError(RuntimeError):
    pass


class LLMClient:
    def __init__(self, base_url: str, api_key: str, model: str, timeout: float = 60.0, retries: int = 3):
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.retries = retries

    def chat(self, messages: list[dict], temperature: float = 0.6, json_mode: bool = False) -> str:
        if not self.api_key:
            raise LLMError("LLM_API_KEY is empty. Set it in .env.")
        body = {"model": self.model, "messages": messages, "temperature": temperature}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        last = ""
        for attempt in range(self.retries):
            try:
                r = httpx.post(self.url, json=body, headers=headers, timeout=self.timeout)
            except httpx.HTTPError as e:
                last = f"network error: {e}"
            else:
                if r.status_code == 200:
                    return extract_content(r.json())
                last = f"HTTP {r.status_code}: {r.text[:300]}"
                if r.status_code in (400, 401, 403, 404):
                    if json_mode and r.status_code == 400:
                        body.pop("response_format", None)  # endpoint may not support JSON mode
                        json_mode = False
                        continue
                    raise LLMError(last)
            time.sleep(2 ** attempt)
        raise LLMError(last)


def extract_content(resp: dict) -> str:
    try:
        content = resp["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as e:
        raise LLMError(f"unexpected response shape: {str(resp)[:300]}") from e
    if not content:
        raise LLMError("empty completion")
    return content.strip()


def parse_json_object(text: str) -> dict:
    """Parse a JSON object from model output, tolerating code fences and surrounding prose."""
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.I)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        pass
    start, end = t.find("{"), t.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(t[start : end + 1])
        except json.JSONDecodeError:
            pass
    raise LLMError("could not parse JSON from grading output")
