import httpx

from tagsoul_advisor.embeddings import OllamaEncoder
from tagsoul_advisor.model import OllamaModel


def test_local_ollama_ignores_inherited_socks_proxy(client, monkeypatch):
    monkeypatch.setenv("ALL_PROXY", "socks5://127.0.0.1:1")
    monkeypatch.setenv("NO_PROXY", "")
    original_client = httpx.Client

    def reply(request):
        assert request.url.host == "127.0.0.1"
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [
                {"name": "fake-qwen", "digest": "chat-digest"},
                {"name": "bge-m3:latest", "digest": "embed-digest"},
            ]})
        assert request.url.path == "/api/chat"
        return httpx.Response(200, json={"message": {"content": "目录待确认。"}})

    def mock_client(*args, **kwargs):
        assert kwargs.get("trust_env") is False
        return original_client(*args, transport=httpx.MockTransport(reply), **kwargs)

    monkeypatch.setattr(httpx, "Client", mock_client)
    monkeypatch.setattr(httpx._api, "Client", mock_client)
    assert client.get("/readyz").json()["status"] == "ready"
    assert OllamaEncoder("http://127.0.0.1:11434").digest() == "embed-digest"
    assert OllamaModel("http://127.0.0.1:11434", "fake-qwen").answer(
        "可以留货吗？", {}, group="free_ai",
    ) == "目录待确认。"
