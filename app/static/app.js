let editing = null;
let documents = [];
const topSources = new Map();

function setBusy(button, busy) {
  button.disabled = busy;
}

async function refresh() {
  const [stats, records] = await Promise.all([api('/api/stats'), api('/api/documents')]);
  documents = records;
  $('documentCount').textContent = stats.documents;
  $('chunkCount').textContent = stats.chunks;
  $('generationStatus').textContent = stats.generation_enabled
    ? 'OpenAI generation available' : 'Local retrieval mode';
  $('generate').disabled = !stats.generation_enabled;
  if (!stats.generation_enabled) $('generate').checked = false;
  const rows = documents.map(doc => (
    '<article class="doc-row"><div class="doc-name">' + esc(doc.title) + '</div>'
    + '<small>' + doc.chunk_count + ' passage' + (doc.chunk_count === 1 ? '' : 's') + '</small>'
    + '<div class="flex"><button class="secondary" data-edit="' + esc(doc.id) + '">Edit</button>'
    + '<button class="danger" data-delete="' + esc(doc.id) + '">Delete</button></div></article>'
  ));
  $('documents').innerHTML = rows.join('') || '<div class="empty">No documents yet. Add one to start searching.</div>';
}

function updateCount() {
  $('charCount').textContent = $('docContent').value.length.toLocaleString('en-US') + ' / 50,000 characters';
}

function showDocument(doc = null) {
  editing = doc?.id || null;
  $('docError').textContent = '';
  $('docHeading').textContent = doc ? 'Edit document' : 'New document';
  $('docTitle').value = doc?.title || '';
  $('docContent').value = doc?.content || '';
  $('docFile').value = '';
  updateCount();
  $('docDialog').showModal();
}

$('addDocument').addEventListener('click', () => showDocument());
$('closeDocument').addEventListener('click', () => $('docDialog').close());
$('refresh').addEventListener('click', guarded(refresh));
$('docContent').addEventListener('input', updateCount);
$('docFile').addEventListener('change', guarded(async () => {
  const file = $('docFile').files[0];
  if (!file) return;
  if (file.size > 200000 || !/\.(txt|md)$/i.test(file.name)) {
    $('docFile').value = '';
    $('docError').textContent = 'Choose a text or Markdown file under 200 KB.';
    return;
  }
  const text = await file.text();
  if (text.length > 50000) {
    $('docFile').value = '';
    $('docError').textContent = 'Imported content must be at most 50,000 characters.';
    return;
  }
  if (!$('docTitle').value.trim()) $('docTitle').value = file.name.replace(/\.[^.]+$/, '').slice(0, 120);
  $('docContent').value = text;
  $('docError').textContent = '';
  updateCount();
}));
$('documents').addEventListener('click', guarded(async event => {
  const button = event.target.closest('button');
  if (!button) return;
  if (button.dataset.edit) {
    const doc = await api('/api/documents/' + encodeURIComponent(button.dataset.edit));
    showDocument(doc);
  } else if (button.dataset.delete) {
    const doc = documents.find(item => item.id === button.dataset.delete);
    if (!doc || !confirm('Delete "' + doc.title + '" and its search passages?')) return;
    await api('/api/documents/' + encodeURIComponent(doc.id), {method: 'DELETE'});
    notify('Document deleted.');
    await refresh();
  }
}));
$('docForm').addEventListener('submit', guarded(async event => {
  event.preventDefault();
  const button = $('saveDocument');
  setBusy(button, true);
  $('docError').textContent = '';
  try {
    const data = {title: $('docTitle').value, content: $('docContent').value};
    await api(editing ? '/api/documents/' + encodeURIComponent(editing) : '/api/documents',
      send(editing ? 'PUT' : 'POST', data));
    $('docDialog').close();
    notify('Document saved and indexed.');
    await refresh();
  } catch (e) {
    $('docError').textContent = e.message;
    throw e;
  } finally {
    setBusy(button, false);
  }
}));

function renderAnswer(result) {
  $('answer').textContent = result.answer;
  const labels = {'retrieval-only': 'Extractive search', 'retrieval-fallback': 'Local fallback', 'openai': 'OpenAI answer'};
  $('answerMode').textContent = labels[result.mode] || result.mode;
  $('answerMode').className = 'badge ' + (result.mode === 'retrieval-fallback' ? 'warn' : '');
  $('answerWarning').hidden = !result.warning;
  $('answerWarning').textContent = result.warning || '';
  topSources.clear();
  $('sources').innerHTML = result.sources.map(source => {
    topSources.set(source.citation, source);
    return '<article class="source"><div class="between"><h3><span class="source-id">[' + esc(source.citation) + ']</span> '
      + esc(source.title) + '</h3><span class="chip">Passage ' + source.position + '</span></div>'
      + '<p>' + esc(source.text) + '</p><div class="between" style="margin-top:10px"><small>BM25 score: '
      + esc(source.score) + '</small><button class="secondary" data-source="' + esc(source.citation) + '">Open document</button></div></article>';
  }).join('') || '<div class="empty">No matching passages.</div>';
}
$('sources').addEventListener('click', guarded(async event => {
  const button = event.target.closest('button[data-source]');
  if (!button) return;
  const source = topSources.get(button.dataset.source);
  if (source) showDocument(await api('/api/documents/' + encodeURIComponent(source.document_id)));
}));
$('askForm').addEventListener('submit', guarded(async event => {
  event.preventDefault();
  const button = $('askButton');
  setBusy(button, true);
  $('answerMode').textContent = 'Searching…';
  try {
    const result = await api('/api/ask', send('POST', {
      question: $('question').value, top_k: 4, generate: $('generate').checked
    }));
    renderAnswer(result);
  } catch (e) {
    $('answerMode').textContent = 'Search failed';
    $('answer').textContent = 'Could not complete the request.';
    $('sources').innerHTML = '';
    $('answerWarning').hidden = true;
    throw e;
  } finally {
    setBusy(button, false);
  }
}));
document.querySelectorAll('[data-question]').forEach(button => {
  button.addEventListener('click', () => {
    $('question').value = button.dataset.question;
    $('question').focus();
  });
});
$('settingsLink').addEventListener('click', event => {
  event.preventDefault();
  $('adminToken').value = sessionStorage.getItem('adminToken') || '';
  $('settingsDialog').showModal();
});
$('closeSettings').addEventListener('click', () => $('settingsDialog').close());
$('settingsForm').addEventListener('submit', event => {
  event.preventDefault();
  const token = $('adminToken').value;
  if (token) sessionStorage.setItem('adminToken', token);
  else sessionStorage.removeItem('adminToken');
  $('settingsDialog').close();
  notify('Workspace settings updated.');
});
guarded(refresh)();
