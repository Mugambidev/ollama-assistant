let currentRequest = null;

window.addEventListener('load', () => {
  checkOllamaStatus();
  loadDocuments();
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
    return true;
  } catch (error) {
    const message = error.name === 'AbortError' ? 'Cancelled.' : `Error: ${error.message}`;
    output.textContent = output.textContent === 'Working…' ? message : `${output.textContent}\n\n${message}`;
    return false;
  } finally {
    cancel.remove();
    if (currentRequest === request) currentRequest = null;
  }
}

const asJson = (data) => ({
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(data)
});

async function showStream(response, output, onSources) {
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
      if (data.sources) {
        onSources(data.sources);
        continue;
      }
      answer += data.response;
      output.textContent = answer;
    }
  }
  if (!answer) output.textContent = 'The model returned an empty answer.';
  return answer;
}

function sendPrompt(mode) {
  const output = document.getElementById(`${mode}Response`);

  const prompt = document.getElementById(`${mode}Input`).value;
  if (!prompt.trim()) {
    output.textContent = 'Please enter a prompt first.';
    return;
  }
  run(output, `/ask/${mode}`, asJson({ prompt }), (response) => showStream(response, output));
}

// Documents

let history = [];
const unticked = new Set();

function element(tag, text, properties = {}) {
  return Object.assign(document.createElement(tag), { textContent: text }, properties);
}

async function request(url, options) {
  const response = await fetch(url, options);
  if (response.status === 204) return null;
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.error || `Request failed (${response.status})`);
  return body;
}

function showLibraryMessage(text) {
  document.getElementById('libraryMessage').textContent = text;
}

async function loadDocuments() {
  try {
    const documents = await request('/documents');
    const items = documents.map((doc) => {
      const item = element('li', '');
      const label = element('label', '');
      const tick = element('input', '', {
        type: 'checkbox', value: doc.id, checked: doc.usable && !unticked.has(doc.id), disabled: !doc.usable
      });
      tick.onchange = () => (tick.checked ? unticked.delete(doc.id) : unticked.add(doc.id));
      label.append(tick, doc.usable ? doc.name : `${doc.name} (add again: the search model has changed)`);
      const remove = element('button', 'Remove', { type: 'button', ariaLabel: `Remove ${doc.name}` });
      remove.onclick = () => removeDocument(doc);
      item.append(label, remove);
      return item;
    });
    document.getElementById('documentList').replaceChildren(...items);
    if (!documents.length) showLibraryMessage('Your library is empty. Add a file to start.');
  } catch (error) {
    showLibraryMessage(`Error: ${error.message}`);
  }
}

async function removeDocument(doc) {
  if (!confirm(`Remove ${doc.name} from the library?`)) return;
  try {
    await request(`/documents/${doc.id}`, { method: 'DELETE' });
    showLibraryMessage(`Removed ${doc.name}.`);
  } catch (error) {
    showLibraryMessage(`Error: ${error.message}`);
  }
  await loadDocuments();
}

document.getElementById('fileUpload').addEventListener('change', async (event) => {
  const input = event.target;
  const messages = [];
  input.disabled = true;
  for (const file of input.files) {
    showLibraryMessage(`Adding ${file.name}. Long documents can take a few minutes…`);
    const body = new FormData();
    body.append('file', file);
    try {
      const added = await request('/documents', { method: 'POST', body });
      messages.push(added.new ? `Added ${added.name}.` : `${file.name} is already in the library as ${added.name}.`);
    } catch (error) {
      messages.push(`${file.name}: ${error.message}`);
    }
  }
  input.value = '';
  input.disabled = false;
  showLibraryMessage(messages.join(' '));
  await loadDocuments();
});

document.getElementById('questionForm').addEventListener('submit', async (event) => {
  event.preventDefault();
  const input = document.getElementById('docQuestion');
  const question = input.value.trim();
  if (!question) return;
  const documents = [...document.querySelectorAll('#documentList input:checked')].map((tick) => tick.value);
  const conversation = document.getElementById('conversation');
  const output = element('pre', '');
  conversation.append(element('p', question, { className: 'question' }), output);
  input.value = '';

  const asked = history;
  let answer = '';
  const finished = await run(output, '/ask/docs', asJson({ question, documents, history }), async (response) => {
    answer = await showStream(response, output, (sources) => output.after(showSources(sources)));
  });
  // Skip failed answers, and answers that finish after a new conversation has started
  if (finished && answer && asked === history) {
    history = [...history, { role: 'user', content: question }, { role: 'assistant', content: answer }];
  }
});

function showSources(sources) {
  const details = element('details', '');
  details.append(element('summary', 'Passages used'));
  for (const source of sources) {
    details.append(
      element('strong', source.page ? `${source.document}, page ${source.page}` : source.document),
      element('blockquote', source.text)
    );
  }
  return details;
}

document.getElementById('newConversation').addEventListener('click', () => {
  if (currentRequest) currentRequest.abort();
  history = [];
  document.getElementById('conversation').replaceChildren();
});

function debugOllama() {
  const output = document.getElementById('debugResponse');
  const value = (id) => document.getElementById(id).value;
  const body = { model: value('debugModel'), endpoint: value('debugEndpoint'), prompt: value('debugPrompt') };
  run(output, '/debug/ollama', asJson(body), async (response) => {
    output.textContent = JSON.stringify(await response.json(), null, 2);
  });
}
