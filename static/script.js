let currentRequest = null;

window.addEventListener('load', () => {
  checkOllamaStatus();
  setInterval(checkOllamaStatus, 30000);
});

async function checkOllamaStatus() {
  const indicator = document.getElementById('status-indicator');
  try {
    const status = await (await fetch('/status')).json();
    if (!status.running) {
      indicator.textContent = `❌ ${status.error}`;
      indicator.className = 'status-error';
    } else if (status.missing.length) {
      indicator.textContent = `⚠️ Ollama is running, but these models are missing: ${status.missing.join(', ')}`;
      indicator.className = 'status-unknown';
    } else {
      indicator.textContent = '✅ Ollama is running';
      indicator.className = 'status-ok';
    }
  } catch {
    indicator.textContent = '❓ Cannot reach the assistant';
    indicator.className = 'status-unknown';
  }
}

function showTab(tabId) {
  document.querySelectorAll('.tab-content').forEach((tab) => {
    tab.style.display = tab.id === tabId ? 'block' : 'none';
  });
}

// Runs one request at a time, with a Cancel button beside its output
async function run(output, url, options, handleResponse) {
  if (currentRequest) currentRequest.abort();
  const request = new AbortController();
  currentRequest = request;

  const cancel = document.createElement('button');
  cancel.textContent = 'Cancel';
  cancel.className = 'cancel';
  cancel.onclick = () => request.abort();
  output.after(cancel);
  output.textContent = 'Working…';

  try {
    const response = await fetch(url, { method: 'POST', signal: request.signal, ...options });
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw new Error(body.error || `Request failed (${response.status})`);
    }
    await handleResponse(response);
  } catch (error) {
    const message = error.name === 'AbortError' ? 'Cancelled.' : `Error: ${error.message}`;
    output.textContent = output.textContent === 'Working…' ? message : `${output.textContent}\n\n${message}`;
  } finally {
    cancel.remove();
    if (currentRequest === request) currentRequest = null;
  }
}

const asJson = (data) => ({
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(data)
});

async function showStream(response, output) {
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = '';
  let answer = '';
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value;
    const lines = buffer.split('\n');
    buffer = lines.pop();
    for (const line of lines.filter(Boolean)) {
      const data = JSON.parse(line);
      if (data.error) throw new Error(data.error);
      answer += data.response;
      output.textContent = answer;
    }
  }
  if (!answer) output.textContent = 'The model returned an empty answer.';
}

function sendPrompt(mode) {
  const output = document.getElementById(`${mode}Response`);

  if (mode === 'docs') {
    const file = document.getElementById('fileUpload').files[0];
    const question = document.getElementById('docQuestion').value.trim();
    if (!file || !question) {
      output.textContent = file ? 'Please enter a question about the document.' : 'Please select a file first.';
      return;
    }
    const body = new FormData();
    body.append('file', file);
    body.append('question', question);
    run(output, '/ask/docs', { body }, async (response) => {
      output.textContent = (await response.json()).response;
    });
    return;
  }

  const prompt = document.getElementById(`${mode}Input`).value;
  if (!prompt.trim()) {
    output.textContent = 'Please enter a prompt first.';
    return;
  }
  run(output, `/ask/${mode}`, asJson({ prompt }), (response) => showStream(response, output));
}

function debugOllama() {
  const output = document.getElementById('debugResponse');
  const value = (id) => document.getElementById(id).value;
  const body = { model: value('debugModel'), endpoint: value('debugEndpoint'), prompt: value('debugPrompt') };
  run(output, '/debug/ollama', asJson(body), async (response) => {
    output.textContent = JSON.stringify(await response.json(), null, 2);
  });
}
