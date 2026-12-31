"""Modelo de lenguaje intercambiable.

Cualquier proveedor es un objeto con chat(messages, tools) que devuelve
{"content": str | None, "tool_calls": [{"id", "name", "arguments"}]}.
"""
import json

import httpx

from app import config
from app.agent.simulated import SimulatedModel


class OpenAICompatible:
    """DeepSeek o cualquier API con el formato de OpenAI."""

    def __init__(self, base_url: str, api_key: str, model: str):
        self.base_url, self.api_key, self.model = base_url.rstrip("/"), api_key, model

    def chat(self, messages: list[dict], tools: list[dict]) -> dict:
        payload = {"model": self.model, "messages": messages, "tools": tools,
                   "temperature": 0.3, "max_tokens": 700}
        if "deepseek" in self.base_url:
            # Sin modo de razonamiento: responde más rápido y cuesta menos.
            payload["thinking"] = {"type": "disabled"}
        response = httpx.post(f"{self.base_url}/chat/completions", json=payload, timeout=45,
                              headers={"Authorization": f"Bearer {self.api_key}"})
        response.raise_for_status()
        message = response.json()["choices"][0]["message"]
        calls = []
        for call in message.get("tool_calls") or []:
            try:
                arguments = json.loads(call["function"]["arguments"] or "{}")
            except json.JSONDecodeError:
                arguments = {}
            calls.append({"id": call["id"], "name": call["function"]["name"],
                          "arguments": arguments if isinstance(arguments, dict) else {}})
        return {"content": message.get("content"), "tool_calls": calls}


def get_model():
    if config.get("LLM_PROVIDER") != "simulado" and config.get("DEEPSEEK_API_KEY"):
        return OpenAICompatible(config.get("LLM_BASE_URL", "https://api.deepseek.com"),
                                config.get("DEEPSEEK_API_KEY"), config.get("LLM_MODEL", "deepseek-flash"))
    return SimulatedModel()
