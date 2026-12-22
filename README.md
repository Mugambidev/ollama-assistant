# Ollama Assistant

A web interface for AI models that run on your own computer. It helps with writing and code, and answers questions about a library of your documents. Prompts and files are only sent to your Ollama server.

<img src="Images/documents.png" alt="The Documents tab with two saved files and an answer drawn from one of them" width="600">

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
| Documents | Saves files and answers questions about them | "What is the notice period?" then "And for the landlord?" |
| Debug | Shows the raw reply from Ollama | Check that a model works |

Writing and Code questions stand alone. In Documents you can ask follow-up questions; choose **New conversation** to change the subject.

### Documents

Add PDF, DOCX, TXT or Markdown files once and they stay in the library. Tick the ones to search, then ask. Open **Passages used** under an answer to see the text it was based on, with page numbers for PDFs.

Scanned PDFs need text recognition first. Models make mistakes, so check anything important against the passages.

The text is stored unencrypted in `data/library.db`. The original files are not kept. Removing a document deletes its passages from the library.

## Settings

Set these as environment variables:

| Variable | Default | Purpose |
|---|---|---|
| `WRITING_MODEL` | `mistral` | Writing and document answers |
| `CODE_MODEL` | `codellama` | Code answers |
| `EMBED_MODEL` | `nomic-embed-text` | Searching documents; after changing it, add your documents again |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Where Ollama runs |
| `CONTEXT_WINDOW` | `8192` | Tokens used for document answers; lower it if memory runs out |
| `DATA_DIR` | `data` | Where the library is saved |
| `MAX_UPLOAD_MB` | `20` | Largest upload |
| `REQUEST_TIMEOUT` | `300` | Seconds to wait for Ollama |

For example, on a computer with little memory:

```bash
ollama pull llama3.2:1b
WRITING_MODEL=llama3.2:1b CODE_MODEL=llama3.2:1b python app.py
```

## How document answers work

1. A new file is split into passages, and `nomic-embed-text` turns each one into numbers that represent its meaning.
2. The text and numbers are saved in SQLite.
3. Each question is compared with the saved passages, and the five closest go to the writing model with your recent messages.

Every search reads all passages from the ticked documents. That suits a personal library; for a very large one, move the search to a vector index such as pgvector.

## Before sharing it with other people

The app has no login or usage limits, and everyone would share one library, so it only accepts connections from your own computer. Add a login and HTTPS before opening it to a network, and never expose Ollama's own port (11434).

## Tests

The tests use a stand-in for Ollama, so they need no models:

```bash
pip install -r requirements-dev.txt
python -m pytest
```

## License

[MIT](LICENSE)
