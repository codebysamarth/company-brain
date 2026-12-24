// The 14 cards, navigation and rendering. Each card is {title, what, why, body(), bind?(), enter?()}.

const STAGES = [
  { key: 'input', title: 'Input Document', nav: 'Input', body: bodyInput,
    what: 'The document as it exists before the system has seen it. Edit it, pick a sample (the Image sample has text that exists only as pixels) or load a file. The right arrow submits it.',
    why: 'Every later stage is derived from this text and its metadata. The source type and id are the key that recognises a re-submission of the same document.' },
  { key: 'transform', title: 'Clean & Deduplicate', nav: 'Clean', body: bodyTransform,
    what: 'Markup is stripped, the text is split into sections at its headings, images are collected, and a SHA-256 fingerprint of the cleaned text is checked against everything stored.',
    why: 'Markup wastes the model\'s window and pollutes search. The fingerprint makes ingestion idempotent: identical text, from any source, is stored once.' },
  { key: 'images', title: 'Images: Reading the Pixels', nav: 'Images', body: bodyImages,
    what: 'Every image reference is fetched (inline data, or an allowlisted host only) and OCR reads the text written on it. The text joins the alt text and caption as an image_derived chunk.',
    why: 'Screenshots, whiteboard photos and scanned notices carry facts that appear nowhere else in the text. Without OCR, a question about them finds nothing.' },
  { key: 'chunk', title: 'Parent & Child Chunks', nav: 'Chunk',
    body: bodyChunk,
    what: 'Each section is cut into parents of up to 512 tokens, cut only between sentences. Each parent is cut into children of 128 tokens (16 overlap), each prefixed with a header naming where it came from.',
    why: 'Small chunks match precisely but are too little to answer from; big chunks have context but a blurry vector. Matching children and returning parents gets both: answer coverage went from 85% to 100% on the project eval.' },
  { key: 'embed', title: 'Embedding: Two Vectors per Child', nav: 'Embed', body: bodyEmbed,
    what: 'Each child becomes a dense vector (384 numbers from BAAI/bge-small-en-v1.5, length 1) for meaning, and a sparse BM25 vector (one weight per word) for exact terms.',
    why: 'Dense vectors find paraphrases ("food" finds "meals"); BM25 finds exact codes and names (INC-9481) that embeddings blur. Search uses both.' },
  { key: 'sim', title: 'How the Children Relate', nav: 'Similarity', body: bodySim,
    what: 'Every child\'s dense vector is compared with every other by cosine similarity, which for length-1 vectors is just the dot product.',
    why: 'This is the calculation search performs between a question and every stored child. Seeing it between your own children shows whether the embeddings separate topics.' },
  { key: 'qdrant', title: 'Indexed in Qdrant', nav: 'Qdrant', body: bodyQdrant,
    what: 'Each child becomes one point: a deterministic id (uuid5 of the child id), the dense and bm25 vectors, and a payload with the child text, its parent\'s text and metadata. The document\'s old points are deleted first.',
    why: 'Qdrant answers nearest-neighbour and keyword queries in milliseconds and filters by source, date and document. Delete-then-upsert makes re-ingestion idempotent.' },
  { key: 'pg', title: 'Metadata in PostgreSQL', nav: 'Postgres', body: bodyPg,
    what: 'PostgreSQL holds the document row, one row per parent chunk, and the task with its stage history. No vectors.',
    why: 'Postgres is the source of truth for what exists and in what state: deduplication, delete safety and status polling all read it.' },
  { key: 'live', title: 'Live Pipeline (Celery Worker)', nav: 'Live', body: bodyLive,
    what: 'The cards so far ran synchronously for the demo. Here the production path runs: POST /api/v1/documents answers 202 at once, and a Celery worker takes the task through every stage while you watch.',
    why: 'The API stays fast while heavy model work happens in the background. A high priority document skips ahead of the default queue; each queue is first-in first-out.' },
  { key: 'search', title: 'Hybrid Search', nav: 'Search', body: bodySearch,
    what: 'The question is embedded, matched against children by meaning and by exact words, the two lists are fused, a cross-encoder re-reads the top 10, and each parent is returned once.',
    why: 'This is the payoff, filtered by source or document if asked. Hybrid + rerank took the eval from 31 to 37 of 38 questions answered at rank 1, in about half a second.' },
  { key: 'guards', title: 'Guardrails', nav: 'Guards', body: bodyGuards,
    what: 'Real requests the API must refuse: duplicates, invalid payloads, missing or wrong API keys, out-of-range parameters.',
    why: 'Bad input fails fast with a clear status code and never reaches the queue, so a broken client cannot fill the workers with garbage.' },
  { key: 'hooks', title: 'Webhooks', nav: 'Webhooks', body: bodyHooks,
    what: 'Subscribers register a URL, the events they want and a secret. Each event is delivered as signed JSON from the worker, with retries.',
    why: 'Other services learn that a document is ready without polling, and the signature proves the message came from this pipeline and was not altered.' },
  { key: 'outage', title: 'Outage & Recovery', nav: 'Outage', body: bodyOutage, enter: startOutageWatch,
    what: 'Stop Qdrant during the demo. Search answers 503 with Retry-After; ingestion keeps accepting, and the worker retries with backoff, saving the reason on the task.',
    why: 'Dependencies fail. The system degrades with honest status codes and heals itself when the dependency comes back, without losing a document.' },
  { key: 'delete', title: 'Delete', nav: 'Delete', body: bodyDelete,
    what: 'DELETE removes the document from Qdrant first, then from PostgreSQL with its chunks and tasks.',
    why: 'Right-to-be-forgotten and stale content: a deleted document must stop appearing in search. The order guarantees the stores never disagree.' },
];

// Handlers are attached after every render because the card body is rebuilt as a string.
const BINDS = {
  sGo: runSearch, liveSubmit, gRun: runGuards, hReg: hookRegister, hSend: hookSend, hDel: hookRemove,
  oSearch: outageSearch, oSend: outageSend, dGo: runDelete,
};

function canNext() {
  if (S.idx >= STAGES.length - 1 || S.run.state === 'running') return false;
  if (S.idx === 0) return !!S.doc.text.trim();
  return true;
}

async function goNext() {
  if (!canNext()) return;
  if (S.idx === 0 && (S.run.state !== 'done' || S.run.key !== runKey())) {
    collectInput();
    if (!S.doc.text.trim()) return;
    await runPipeline();
    if (S.run.state !== 'done') return;   // stay on the card, which shows the error
  }
  go(S.idx + 1);
}
function go(i) {
  const next = Math.max(0, Math.min(STAGES.length - 1, i));
  if (STAGES[S.idx].key === 'outage' && next !== S.idx) clearInterval(timers.outage);
  S.idx = next;
  S.maxReached = Math.max(S.maxReached, S.idx);
  renderStage();
  if (STAGES[S.idx].enter && S.run.state === 'done') STAGES[S.idx].enter();
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

function collectInput() {
  if (!$('fText')) return;
  Object.assign(S.doc, { type: $('fType').value, id: $('fId').value.trim() || newSourceId(), title: $('fTitle').value.trim() || 'Untitled', author: $('fAuthor').value.trim(), text: $('fText').value });
}

function renderStage() {
  const st = STAGES[S.idx];
  const [stText, stCls] = docStatus();
  $('docPill').innerHTML = `<b>${esc(S.doc.title)}</b><span class="status ${stCls}">${esc(stText)}</span>`;
  $('stepper').innerHTML = STAGES.map((s, i) => `<button class="step-dot ${i === S.idx ? 'active' : i <= S.maxReached ? 'reached' : ''}" data-go="${i}" ${i > S.maxReached ? 'disabled' : ''}><span class="n">${i + 1}</span>${s.nav}</button>`).join('');
  let body;
  if (S.idx > 0 && S.run.state !== 'done') body = '<div class="notice bad">No pipeline run to show. Go back to the first card and run the document.</div>';
  else try { body = st.body(); } catch (e) { body = `<div class="notice bad">Could not render this stage: ${esc(e.message)}</div>`; console.error(e); }
  if (S.run.state === 'running') body = `<div class="center"><span class="spin"></span><p style="margin-top:12px;font-weight:600;">Running the pipeline…</p><p class="muted" style="margin-top:6px;">cleaning → ${Object.keys(S.images).length ? 'OCR (a few seconds per image) → ' : ''}chunking → embedding → indexing into Qdrant and PostgreSQL</p></div>`;
  $('stageCard').innerHTML = `
    <div class="stage-head">
      <div class="stage-kicker">Stage ${S.idx + 1} of ${STAGES.length}</div>
      <div class="stage-title">${esc(st.title)}</div>
      <div class="info-grid">
        <div class="info-box"><h4>What is happening</h4><p>${esc(st.what)}</p></div>
        <div class="info-box"><h4>Why it matters</h4><p>${esc(st.why)}</p></div>
      </div>
    </div>
    <div class="stage-body"><div class="body-title">${S.idx === 0 ? 'The document' : S.idx < 8 ? 'What happened to your text' : 'Try it live'}</div>${body}</div>`;
  $('prevBtn').disabled = S.idx === 0;
  $('nextBtn').disabled = !canNext();
  $('prevLabel').textContent = S.idx > 0 ? STAGES[S.idx - 1].nav : '';
  $('nextLabel').textContent = S.idx === 0 ? 'Run & next' : S.idx < STAGES.length - 1 ? STAGES[S.idx + 1].nav : 'End';
  bindStage();
}

function bindStage() {
  document.querySelectorAll('[data-sample]').forEach((b) => { b.onclick = () => loadSample(b.dataset.sample); });
  document.querySelectorAll('[data-vec]').forEach((b) => { b.onclick = () => { S.vecSel = Number(b.dataset.vec); renderStage(); }; });
  document.querySelectorAll('[data-q]').forEach((b) => { b.onclick = () => { $('sQuery').value = b.dataset.q; runSearch(); }; });
  document.querySelectorAll('[data-act="refreshPg"]').forEach((b) => { b.onclick = async () => { await loadStorage(); renderStage(); }; });
  Object.entries(BINDS).forEach(([id, fn]) => { if ($(id)) $(id).onclick = fn; });
  if ($('sQuery')) $('sQuery').onkeydown = (e) => { if (e.key === 'Enter') runSearch(); };
  const f = $('fileIn');
  if (f) f.onchange = (e) => {
    const file = e.target.files[0]; if (!file) return;
    const rd = new FileReader();
    rd.onload = () => { S.images = {}; Object.assign(S.doc, { id: file.name.replace(/\.[^/.]+$/, '').replace(/[^a-zA-Z0-9_-]/g, '_') || newSourceId(), title: file.name, text: String(rd.result) }); renderStage(); };
    rd.readAsText(file);
  };
  ['fType', 'fId', 'fTitle', 'fAuthor', 'fText'].forEach((id) => { const el = $(id); if (el) el.oninput = () => { collectInput(); $('nextBtn').disabled = !canNext(); $('docPill').querySelector('b').textContent = S.doc.title; }; });
}

$('qdrantLink').href = `${QDRANT}/dashboard`;
$('prevBtn').onclick = () => go(S.idx - 1);
$('nextBtn').onclick = goNext;
$('stepper').onclick = (e) => { const b = e.target.closest('[data-go]'); if (b && !b.disabled) go(Number(b.dataset.go)); };
document.addEventListener('keydown', (e) => {
  if (/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return;
  if (e.key === 'ArrowLeft') go(S.idx - 1); else if (e.key === 'ArrowRight') goNext();
});
S.doc.id = newSourceId();
Object.assign(S.doc, { title: SAMPLES.wiki.title, text: SAMPLES.wiki.text });
S.queries = SAMPLES.wiki.queries;
renderStage();
