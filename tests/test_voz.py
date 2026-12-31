import httpx

from app.channels import stt


def test_sin_llave_no_sale_ningun_audio(monkeypatch):
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    monkeypatch.setattr(stt.httpx, "post", lambda *a, **k: (_ for _ in ()).throw(AssertionError("llamó")))
    assert stt.transcribe(b"audio") is None


def test_lee_la_transcripcion_de_deepgram(monkeypatch):
    def fake(url, **kwargs):
        assert url == stt.URL and kwargs["headers"]["Authorization"] == "Token clave-falsa"
        body = {"results": {"channels": [{"alternatives": [{"transcript": " quiero una cita "}]}]}}
        return httpx.Response(200, json=body, request=httpx.Request("POST", url))
    monkeypatch.setenv("DEEPGRAM_API_KEY", "clave-falsa")
    monkeypatch.setattr(stt.httpx, "post", fake)
    assert stt.transcribe(b"audio") == "quiero una cita"


def test_si_deepgram_falla_no_revienta(monkeypatch):
    monkeypatch.setenv("DEEPGRAM_API_KEY", "clave-falsa")
    monkeypatch.setattr(stt.httpx, "post", lambda url, **k: httpx.Response(401, request=httpx.Request("POST", url)))
    assert stt.transcribe(b"audio") is None
