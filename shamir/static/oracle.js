'use strict';
let latestResult = null;
const labels = {
  linguistic: 'Análise linguística', numerical: 'Análise numérica',
  historical: 'Contexto histórico', theological: 'Análise teológica',
  generated: 'Gerado pelo modelo', not_generated: 'Geração desativada',
  generation_failed: 'Geração incompleta', no_sources: 'Sem evidências locais',
  complete: 'Análise gerada — confira as fontes', needs_review: 'Revisão das citações necessária',
  retrieval_only: 'Fontes recuperadas — geração desativada', failed: 'Análise incompleta'
};
function appendText(parent, tag, text) {
  const element = document.createElement(tag);
  element.textContent = text;
  parent.appendChild(element);
  return element;
}
function showError(message) {
  document.getElementById('errorSection').classList.remove('hidden');
  document.getElementById('errorMessage').textContent = message;
}
function renderResult(data) {
  latestResult = data;
  const results = document.getElementById('results');
  results.replaceChildren();
  appendText(results, 'h3', labels[data.analysis_status] || 'Resultado');
  for (const warning of data.warnings || []) appendText(results, 'p', warning);
  for (const layer of data.analysis_layers || []) {
    const card = appendText(results, 'article', '');
    card.className = 'result-item';
    appendText(card, 'h3', labels[layer.name] || layer.name);
    appendText(card, 'p', labels[layer.status] || layer.status);
    appendText(card, 'p', layer.content || '');
  }
  appendText(results, 'h3', 'Síntese');
  appendText(results, 'p', data.synthesis?.content || '');
  appendText(results, 'h3', `Fontes recuperadas (${(data.sources || []).length})`);
  for (const source of data.sources || []) {
    const card = appendText(results, 'article', '');
    card.className = 'result-item';
    appendText(card, 'h4', `[${source.label}] ${source.metadata?.title || source.metadata?.source_file || source.id}`);
    appendText(card, 'blockquote', source.text);
    appendText(card, 'pre', JSON.stringify(source.metadata || {}, null, 2));
  }
  if (data.evaluation) {
    appendText(results, 'p', data.evaluation.passed
      ? 'Rótulos de citação conferidos. Isso não prova a correção das interpretações.'
      : 'As citações ainda precisam de revisão ou não houve geração avaliável.');
  }
  document.getElementById('resultsSection').classList.remove('hidden');
}
async function refreshHealth() {
  const status = document.getElementById('status');
  try {
    const response = await fetch('/api/health');
    if (!response.ok) throw new Error('Servidor indisponível');
    const {pipeline} = await response.json();
    status.textContent = `Acervo: ${pipeline.indexed_documents ?? 0} trechos · Geração ${pipeline.generation_enabled ? 'configurada' : 'desativada'}.`;
    if (!pipeline.rag_enabled) status.textContent += ' Ative SHAMIR_ENABLE_RAG=1 e reinicie para importar fontes.';
  } catch (error) { status.textContent = error.message; }
}
document.addEventListener('DOMContentLoaded', () => {
  refreshHealth();
  document.getElementById('analysisForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const button = event.currentTarget.querySelector('button');
    button.disabled = true;
    document.getElementById('errorSection').classList.add('hidden');
    document.getElementById('resultsSection').classList.add('hidden');
    document.getElementById('status').textContent = 'Consultando fontes e preparando análise…';
    try {
      const response = await fetch('/api/analyze', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({query: document.getElementById('queryInput').value.trim()})
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.message || 'Falha na consulta');
      renderResult(data);
    } catch (error) { showError(error.message); }
    finally { button.disabled = false; refreshHealth(); }
  });
  document.getElementById('corpusForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const button = event.currentTarget.querySelector('button');
    const status = document.getElementById('corpusStatus');
    button.disabled = true;
    status.textContent = 'Indexando…';
    try {
      const form = new FormData();
      form.append('file', document.getElementById('corpusFile').files[0]);
      const response = await fetch('/api/corpus', {method: 'POST', headers: {'X-Shamir-Request': 'corpus-import'}, body: form});
      const data = await response.json();
      if (!response.ok) throw new Error(data.message || 'Falha na importação');
      status.textContent = `${data.indexed} trechos indexados. Acervo: ${data.total_documents}.`;
      refreshHealth();
    } catch (error) { status.textContent = error.message; }
    finally { button.disabled = false; }
  });
  document.getElementById('exportResult').addEventListener('click', () => {
    if (!latestResult) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(latestResult, null, 2)], {type: 'application/json'}));
    const link = document.createElement('a');
    link.href = url;
    link.download = `shamir-${latestResult.run?.id || 'pesquisa'}.json`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
});
