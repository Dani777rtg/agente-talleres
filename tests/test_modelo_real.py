"""El adaptador para un modelo real, sin salir a la red."""
import httpx

from app.agent import llm


def test_adaptador_compatible_con_openai(monkeypatch):
    seen = {}

    def fake_post(url, json, timeout, headers):
        seen.update(url=url, payload=json)
        body = {"choices": [{"message": {"content": None, "tool_calls": [
            {"id": "1", "function": {"name": "ver_catalogo", "arguments": "{}"}}]}}]}
        return httpx.Response(200, json=body, request=httpx.Request("POST", url))

    monkeypatch.setattr(llm.httpx, "post", fake_post)
    answer = llm.OpenAICompatible("https://api.deepseek.com", "k", "deepseek-flash").chat([], [])
    assert answer["tool_calls"] == [{"id": "1", "name": "ver_catalogo", "arguments": {}}]
    assert seen["url"] == "https://api.deepseek.com/chat/completions"
    assert seen["payload"]["model"] == "deepseek-flash"
