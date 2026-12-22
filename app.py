import json
import os
import tempfile

import requests
from flask import Flask, Response, jsonify, render_template, request
from llama_index.core import SimpleDirectoryReader, VectorStoreIndex
from llama_index.embeddings.ollama import OllamaEmbedding
from llama_index.llms.ollama import Ollama
from werkzeug.utils import secure_filename

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
WRITING_MODEL = os.getenv("WRITING_MODEL", "mistral")
CODE_MODEL = os.getenv("CODE_MODEL", "codellama")
EMBED_MODEL = os.getenv("EMBED_MODEL", "nomic-embed-text")
# LlamaIndex would otherwise ask for the model's maximum, which can exhaust memory
CONTEXT_WINDOW = int(os.getenv("CONTEXT_WINDOW", "8192"))
REQUEST_TIMEOUT = int(os.getenv("REQUEST_TIMEOUT", "300"))
MODELS = {"writing": WRITING_MODEL, "code": CODE_MODEL}

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = int(os.getenv("MAX_UPLOAD_MB", "20")) * 1024 * 1024


class OllamaError(Exception):
    """A problem talking to Ollama, with a message that can be shown to the user."""


@app.errorhandler(OllamaError)
def handle_ollama_error(error):
    return jsonify({"error": str(error)}), 502


@app.errorhandler(413)
def handle_large_upload(_error):
    limit = app.config["MAX_CONTENT_LENGTH"] // (1024 * 1024)
    return jsonify({"error": f"That file is too large. The limit is {limit} MB."}), 413


def call_ollama(method, path, **kwargs):
    try:
        response = requests.request(method, f"{OLLAMA_BASE_URL}{path}", **kwargs)
    except requests.exceptions.RequestException as error:
        app.logger.warning("Ollama request failed: %s", error)
        raise OllamaError(f"Could not reach Ollama at {OLLAMA_BASE_URL}. Is it running?") from error
    if not response.ok:
        try:
            detail = response.json().get("error", "")
        except ValueError:
            detail = ""
        response.close()
        raise OllamaError(detail or f"Ollama returned status {response.status_code}")
    return response


def installed_models():
    models = call_ollama("GET", "/api/tags", timeout=5).json().get("models", [])
    return [model["name"].removesuffix(":latest") for model in models]


def json_text(data, key):
    value = data.get(key) if isinstance(data, dict) else None
    return value.strip() if isinstance(value, str) else ""


@app.get("/")
def index():
    return render_template("index.html", models=list(dict.fromkeys(MODELS.values())), embed_model=EMBED_MODEL)


@app.get("/status")
def status():
    try:
        installed = installed_models()
    except OllamaError as error:
        return jsonify({"running": False, "error": str(error)})
    needed = dict.fromkeys([WRITING_MODEL, CODE_MODEL, EMBED_MODEL])
    missing = [name for name in needed if name.removesuffix(":latest") not in installed]
    return jsonify({"running": True, "models": installed, "missing": missing})


@app.post("/ask/<any(writing, code):mode>")
def ask(mode):
    """Stream the answer as one JSON object per line."""
    prompt = json_text(request.get_json(silent=True), "prompt")
    if not prompt:
        return jsonify({"error": "Please enter a prompt."}), 400

    # Connect before replying so that failures get a proper status code
    upstream = call_ollama(
        "POST",
        "/api/generate",
        json={"model": MODELS[mode], "prompt": prompt, "stream": True},
        stream=True,
        timeout=REQUEST_TIMEOUT,
    )

    def generate():
        # Closing the connection when the browser cancels also stops Ollama
        with upstream:
            try:
                for line in upstream.iter_lines():
                    if not line:
                        continue
                    data = json.loads(line)
                    if data.get("error"):
                        yield json.dumps({"error": data["error"]}) + "\n"
                        return
                    if data.get("response"):
                        yield json.dumps({"response": data["response"]}) + "\n"
            except (requests.exceptions.RequestException, ValueError):
                app.logger.exception("Stream from Ollama was interrupted")
                yield json.dumps({"error": "The connection to Ollama was interrupted."}) + "\n"

    return Response(generate(), mimetype="application/x-ndjson", headers={"X-Accel-Buffering": "no"})


@app.post("/ask/docs")
def ask_docs():
    file = request.files.get("file")
    question = request.form.get("question", "").strip()
    if not file or not file.filename:
        return jsonify({"error": "Please choose a file."}), 400
    if not question:
        return jsonify({"error": "Please enter a question."}), 400

    installed_models()  # fail early with a clear message if Ollama is down

    with tempfile.TemporaryDirectory() as folder:
        # The browser controls this name, so never use it as a path
        extension = os.path.splitext(secure_filename(file.filename))[1].lower()
        path = os.path.join(folder, f"document{extension}")
        file.save(path)
        try:
            documents = SimpleDirectoryReader(input_files=[path], raise_on_error=True).load_data()
        except Exception:
            app.logger.exception("Could not read upload")
            return jsonify({"error": "That file could not be read. Try a PDF, DOCX, TXT or Markdown file."}), 400

    if not any(document.text.strip() for document in documents):
        return jsonify({"error": "No text was found. Scanned documents need text recognition first."}), 400

    try:
        # Both models run in Ollama, so the document stays on this machine
        doc_index = VectorStoreIndex.from_documents(
            documents,
            embed_model=OllamaEmbedding(
                model_name=EMBED_MODEL,
                base_url=OLLAMA_BASE_URL,
                client_kwargs={"timeout": REQUEST_TIMEOUT},
            ),
        )
        llm = Ollama(
            model=WRITING_MODEL,
            base_url=OLLAMA_BASE_URL,
            context_window=CONTEXT_WINDOW,
            request_timeout=REQUEST_TIMEOUT,
        )
        answer = doc_index.as_query_engine(llm=llm).query(question)
    except Exception as error:
        app.logger.exception("Document question failed")
        raise OllamaError(
            f"Ollama could not answer. Check that {EMBED_MODEL} and {WRITING_MODEL} are installed."
        ) from error
    return jsonify({"response": str(answer)})


@app.post("/debug/ollama")
def debug_ollama():
    data = request.get_json(silent=True)
    model, endpoint, prompt = (json_text(data, key) for key in ("model", "endpoint", "prompt"))
    if endpoint not in ("generate", "chat") or not model or not prompt:
        return jsonify({"error": "Choose a model and endpoint, and enter a prompt."}), 400
    body = {"model": model, "stream": False}
    if endpoint == "chat":
        body["messages"] = [{"role": "user", "content": prompt}]
    else:
        body["prompt"] = prompt
    return jsonify(call_ollama("POST", f"/api/{endpoint}", json=body, timeout=REQUEST_TIMEOUT).json())


if __name__ == "__main__":
    app.run(port=int(os.getenv("PORT", "5000")), debug=os.getenv("FLASK_DEBUG") == "1")
