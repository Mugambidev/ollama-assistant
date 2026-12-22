"""Runs the app against a small stand-in for Ollama, so no models are needed."""
import io
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

import app as assistant


class FakeOllama(BaseHTTPRequestHandler):
    calls = []

    def log_message(self, *args):
        pass

    def reply(self, body, status=200):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.reply({"models": [{"name": "mistral:latest"}, {"name": "codellama:latest"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.calls.append((self.path, body))
        if body["model"] == "absent":
            self.reply({"error": "model 'absent' not found"}, 404)
        elif self.path == "/api/embed":
            texts = body["input"] if isinstance(body["input"], list) else [body["input"]]
            self.reply({"model": body["model"], "embeddings": [[0.1, 0.2, 0.3]] * len(texts)})
        elif self.path == "/api/chat":
            self.reply({"model": body["model"], "message": {"role": "assistant", "content": "From the document"}, "done": True})
        elif body["stream"]:
            chunks = [{"response": "Hel"}, {"response": "lo"}, {"response": "", "done": True}]
            self.reply("\n".join(map(json.dumps, chunks)).encode())
        else:
            self.reply({"response": "Hello", "done": True})


@pytest.fixture
def client(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(assistant, "OLLAMA_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    FakeOllama.calls.clear()
    yield assistant.app.test_client()
    server.shutdown()
    server.server_close()


def ask_document(client, name="notes.txt", content=b"The meeting is on Friday."):
    return client.post("/ask/docs", data={"file": (io.BytesIO(content), name), "question": "When?"})


def test_page_loads(client):
    assert b"nomic-embed-text" in client.get("/").data


def test_status_lists_missing_models_without_running_any(client):
    assert client.get("/status").json["missing"] == ["nomic-embed-text"]
    assert FakeOllama.calls == []


@pytest.mark.parametrize("mode, model", [("writing", "mistral"), ("code", "codellama")])
def test_answers_are_streamed(client, mode, model):
    response = client.post(f"/ask/{mode}", json={"prompt": "Hi"})
    parts = [json.loads(line)["response"] for line in response.text.splitlines()]
    assert parts == ["Hel", "lo"]
    assert FakeOllama.calls[0][1]["model"] == model


@pytest.mark.parametrize("body", [None, [], {}, {"prompt": " "}, {"prompt": 1}])
def test_empty_prompts_are_rejected(client, body):
    assert client.post("/ask/writing", json=body).status_code == 400


def test_missing_model_is_reported(client, monkeypatch):
    monkeypatch.setitem(assistant.MODELS, "writing", "absent")
    response = client.post("/ask/writing", json={"prompt": "Hi"})
    assert response.status_code == 502
    assert "not found" in response.json["error"]


def test_ollama_down(client, monkeypatch):
    monkeypatch.setattr(assistant, "OLLAMA_BASE_URL", "http://127.0.0.1:1")
    assert client.get("/status").json["running"] is False
    assert client.post("/ask/code", json={"prompt": "Hi"}).status_code == 502
    assert ask_document(client).status_code == 502


def test_documents_use_only_local_models(client):
    response = ask_document(client)
    assert response.json == {"response": "From the document"}
    assert {path for path, _ in FakeOllama.calls} == {"/api/embed", "/api/chat"}
    assert FakeOllama.calls[-1][1]["options"]["num_ctx"] == assistant.CONTEXT_WINDOW


def test_upload_name_cannot_escape_the_temp_folder(client, tmp_path):
    target = tmp_path / "escaped.txt"
    assert ask_document(client, name=str(target)).status_code == 200
    assert not target.exists()


def test_empty_and_large_documents_are_rejected(client, monkeypatch):
    assert ask_document(client, content=b"  ").status_code == 400
    monkeypatch.setitem(assistant.app.config, "MAX_CONTENT_LENGTH", 10)
    assert ask_document(client).status_code == 413


def test_debug_only_reaches_known_endpoints(client):
    body = {"model": "mistral", "prompt": "Hi"}
    assert client.post("/debug/ollama", json={**body, "endpoint": "generate"}).json["response"] == "Hello"
    assert client.post("/debug/ollama", json={**body, "endpoint": "chat"}).status_code == 200
    assert client.post("/debug/ollama", json={**body, "endpoint": "delete"}).status_code == 400
