# Ollama Assistant

A web interface for AI models that run on your own computer. It helps with writing and code, and answers questions about your documents. Prompts and files are only sent to your Ollama server.

<img src="Images/Screenshot from 2025-04-22 15-48-11.png" alt="Ollama Assistant answering a question in the writing tab" width="600">

## Run it

You need [Ollama](https://ollama.com/download) and Python 3.10 or newer. The three default models need about 9 GB of disk space. Allow 8 GB of memory at the very least; 16 GB or a graphics card is much more comfortable.

Download the models:

```bash
ollama pull mistral
ollama pull codellama
ollama pull nomic-embed-text
```

Install and start the app:

```bash
git clone https://github.com/Mugambidev/ollama-assistant.git
cd ollama-assistant
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Open <http://localhost:5000>.

### With Docker

This runs Ollama as well, and downloads the models the first time:

```bash
docker compose up --build
```

It uses the processor only. To use an NVIDIA card, follow [Ollama's Docker guide](https://github.com/ollama/ollama/blob/main/docs/docker.mdx).

## Use it

| Tab | What it does | Example |
|---|---|---|
| Writing | Drafts and rewrites text | "Write a polite email asking for a deadline extension" |
| Code | Explains, fixes and writes code | Paste a function and ask why it fails |
| Doc Q&A | Answers a question about one PDF, DOCX, TXT or Markdown file | "What is the notice period?" |
| Debug | Shows the raw reply from Ollama | Check that a model works |

Each question stands alone: the assistant doesn't remember earlier ones. Scanned PDFs need text recognition first. Models make mistakes, so check anything important.

## Settings

Set these as environment variables:

| Variable | Default | Purpose |
|---|---|---|
| `WRITING_MODEL` | `mistral` | Writing and document answers |
| `CODE_MODEL` | `codellama` | Code answers |
| `EMBED_MODEL` | `nomic-embed-text` | Searching documents |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Where Ollama runs |
| `CONTEXT_WINDOW` | `8192` | Tokens used for document answers; lower it if memory runs out |
| `MAX_UPLOAD_MB` | `20` | Largest upload |
| `REQUEST_TIMEOUT` | `300` | Seconds to wait for Ollama |

For example, on a computer with little memory:

```bash
ollama pull llama3.2:1b
WRITING_MODEL=llama3.2:1b CODE_MODEL=llama3.2:1b python app.py
```

## Before sharing it with other people

The app has no login or usage limits, so it only accepts connections from your own computer. Add a login and HTTPS before opening it to a network, and never expose Ollama's own port (11434).

## Tests

The tests use a stand-in for Ollama, so they need no models:

```bash
pip install -r requirements-dev.txt
python -m pytest
```

## License

[MIT](LICENSE)
