// Shared state, helpers and backend calls for the dashboard. Cards live in cards_*.js, navigation in wizard.js.

// Backend base URL: same origin when served by FastAPI (any port), the default local API when opened as a file.
const API_BASE = window.location.protocol.startsWith('http') ? '' : 'http://127.0.0.1:8000';
const ORIGIN = API_BASE || window.location.origin;
// Qdrant's own REST port, read directly so the real stored vectors (dense + bm25) can be shown.
const QDRANT = `http://${new URL(ORIGIN).hostname}:6333`;

const SAMPLES = {
  wiki: { type: 'wiki', title: 'WIKI Sample Ingestion Document', text: `# Enterprise RAG Data Ingestion Pipeline (Service 1A)
The Enterprise RAG Data Ingestion Pipeline ingests unstructured corporate knowledge across emails, chat transcripts, tickets, and wiki pages.
It extracts clean plaintext, computes SHA-256 deduplication hashes, and splits text into token-bounded chunks respecting sentence boundaries.

## Embeddings
Vectors are generated using the sentence-transformers BAAI/bge-small-en-v1.5 embedding model with 384 dimensions.
Each point also stores a BM25 keyword vector, so exact identifiers are found as well as paraphrases.

## Search
Hybrid search fuses dense and keyword results, then a cross-encoder reranks the best candidates, well inside the 2 second SLA.`,
    queries: ['which model creates the vectors?', 'how fast is search?'] },
  email: { type: 'email', title: 'EMAIL Sample Ingestion Document', text: `From: alice.dev@company.internal
To: rag-team@company.internal
Subject: Q3 Knowledge Ingestion Updates
Team, please note that we have completed Sprint 4 and Sprint 5 of the pipeline.
Celery is configured with 3-tier priority queues: high_priority, default, and low_priority.
All embeddings enforce L2 unit normalization so that cosine distance is accurately computed via dot products.
Please ensure the Qdrant collection is initialized before running the load generator.`,
    queries: ['what queues does the worker use?', 'which sprints are finished?'] },
  ticket: { type: 'ticketing', title: 'TICKET Sample Ingestion Document', text: `Issue: INC-9481 - Support Portal Search Latency Spike
Reporter: Bob Martinez (Platform Operations)
Description:
Customer reported that semantic searches on knowledge base articles were timing out.
Investigation revealed that Qdrant payload indices on metadata.source_type were missing in the older cluster.
Fix applied: Re-indexed the collection with keyword and datetime payload schema indices.
Query latency returned to under 45ms.`,
    queries: ['INC-9481', 'why were searches timing out?'] },
};

// The image sample: a notice whose key fact exists only as pixels, so only OCR can make it searchable.
function imageSample() {
  const code = String(1000 + Math.floor(Math.random() * 9000));
  const c = document.createElement('canvas');
  c.width = 900; c.height = 330;
  const g = c.getContext('2d');
  g.fillStyle = '#ffffff'; g.fillRect(0, 0, c.width, c.height);
  g.strokeStyle = '#18181b'; g.lineWidth = 6; g.strokeRect(12, 12, c.width - 24, c.height - 24);
  g.fillStyle = '#09090b'; g.font = 'bold 52px Arial';
  g.fillText('VISITOR NOTICE', 60, 95);
  g.font = '40px Arial';
  g.fillText('Badge office closes at 6 PM', 60, 175);
  g.fillText(`Gate code MARIGOLD ${code}`, 60, 250);
  const ref = `generated:notice-${code}.png`;
  S.images = { [ref]: c.toDataURL('image/png') };
  return { type: 'wiki', title: 'Visitor Access Policy', text: `# Visitor Access Policy
Visitors must sign in at reception and wear a visitor badge at all times inside the building.
Lost badges are reported to security the same day.

## Badge office
The photo of the notice board below shows the current badge office hours and the gate code.

![notice board photo](${ref} "badge office notice")`,
    queries: ['when does the badge office close?', `MARIGOLD ${code}`] };
}

const S = {
  idx: 0, maxReached: 0,
  doc: { type: 'wiki', id: '', title: '', author: 'eng-team@company.internal', text: '' },
  images: {},           // placeholder ref -> data: URI, swapped in when the document is sent (keeps the textarea readable)
  queries: [],          // suggested questions for the loaded sample
  run: { state: 'idle', error: '', key: '' },     // idle | running | done | error
  result: null,         // /visualize/process response
  qstatus: null,        // /visualize/qdrant-status
  pg: null,             // /visualize/db-tables
  storedDocId: null,    // Postgres UUID the vectors are stored under (own, or the original on a duplicate)
  points: [],           // Qdrant points (child chunks, with dense + bm25 vectors) for storedDocId
  pointsError: '',
  vecSel: 0,            // selected child, index into result.embeddings
  live: null, search: { query: '', topK: 5, onlyDoc: true, source: '', out: '' },
  guards: null, hooks: { subId: null, secret: '', sinkUrl: '', log: [], deliveries: [], verified: {} },
  outage: { online: null, log: [], task: null, searchOut: '' }, del: null,
};

const $ = (id) => document.getElementById(id);
const esc = (v) => (v === null || v === undefined) ? '' : String(v).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
const jsonBox = (o) => `<pre class="json mono">${esc(JSON.stringify(o, null, 2))}</pre>`;
const norm = (v) => Math.sqrt(v.reduce((s, x) => s + x * x, 0));
const fmtTime = (iso) => iso ? new Date(iso).toLocaleString() : '-';
const tile = (v, l, sm) => `<div class="tile"><div class="v ${sm ? 'sm mono' : ''}">${esc(v)}</div><div class="l">${esc(l)}</div></div>`;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function newSourceId() { return `${S.doc.type}-${Date.now().toString().slice(-7)}`; }
function loadSample(key) {
  const s = key === 'image' ? imageSample() : SAMPLES[key];
  if (key !== 'image') S.images = {};
  Object.assign(S.doc, { type: s.type, title: s.title, text: s.text, id: newSourceId() });
  S.queries = s.queries;
  renderStage();
}
const expanded = (text) => Object.entries(S.images).reduce((t, [ref, uri]) => t.split(ref).join(uri), text);

// ---------------------------------------------------------------- backend calls
async function getJson(url, opts) {
  const res = await fetch(url, opts);
  const text = await res.text();
  let data; try { data = JSON.parse(text); } catch { data = text; }
  return { ok: res.ok, status: res.status, data, headers: res.headers };
}
// An authenticated call to the real API (the header field holds the key).
function api(path, method = 'GET', body, key = S.apiKey()) {
  const headers = { 'Content-Type': 'application/json' };
  if (key !== null) headers['X-API-Key'] = key;
  return getJson(`${API_BASE}${path}`, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
}
S.apiKey = () => ($('apiKey') ? $('apiKey').value.trim() : 'default-dev-key');

// One call runs the real stages (transform + OCR, chunk, embed, store in Qdrant + Postgres); then everything the cards show is read back.
async function runPipeline() {
  S.run = { state: 'running', error: '', key: runKey() };
  Object.assign(S, { result: null, pg: null, points: [], pointsError: '', storedDocId: null, live: null, guards: null, del: null, vecSel: 0 });
  S.search.out = '';
  renderStage();
  try {
    const r = await getJson(`${API_BASE}/api/v1/visualize/process`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ content: expanded(S.doc.text), source_document_id: S.doc.id, title: S.doc.title, author: S.doc.author, source_type: S.doc.type, store_in_qdrant: true }),
    });
    if (!r.ok) throw new Error(`HTTP ${r.status}: ${typeof r.data === 'string' ? r.data.slice(0, 300) : JSON.stringify(r.data.detail || r.data)}`);
    S.result = r.data;
    await loadStorage();
    S.run.state = 'done';
  } catch (e) {
    S.run = { state: 'error', error: `${e.message}. Is the API running at ${ORIGIN}?`, key: '' };
  }
  renderStage();
}
const runKey = () => JSON.stringify([S.doc.type, S.doc.id, S.doc.title, S.doc.author, S.doc.text]);

async function loadStorage() {
  const [qs, pg] = await Promise.all([
    getJson(`${API_BASE}/api/v1/visualize/qdrant-status`).catch(() => null),
    getJson(`${API_BASE}/api/v1/visualize/db-tables`).catch(() => null),
  ]);
  S.qstatus = qs && qs.ok ? qs.data : null;
  S.pg = pg && pg.ok && pg.data.success ? pg.data : null;
  const q = S.result.qdrant || {};
  if (q.stored) {
    S.storedDocId = S.result.document.document_id;
  } else if (q.status === 'duplicate' && S.pg) {
    // Identical text is already stored under another document: its vectors are the ones this text produces.
    const at = q.duplicate_of.indexOf(':');
    const orig = S.pg.documents.find((d) => d.source_type === q.duplicate_of.slice(0, at) && d.source_document_id === q.duplicate_of.slice(at + 1));
    S.storedDocId = orig ? orig.id : null;
  }
  await loadPoints();
}

async function loadPoints() {
  S.points = []; S.pointsError = '';
  if (!S.storedDocId || !S.qstatus || !S.qstatus.collection_name) return;
  try {
    S.points = await scrollPoints(S.storedDocId, true);
  } catch (e) {
    S.pointsError = `Could not read vectors from Qdrant at ${QDRANT} (${e.message}).`;
  }
}

async function scrollPoints(documentId, withVector) {
  const r = await getJson(`${QDRANT}/collections/${S.qstatus.collection_name}/points/scroll`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ filter: { must: [{ key: 'document_id', match: { value: documentId } }] }, limit: 512, with_payload: true, with_vector: withVector }),
  });
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return r.data.result.points.sort((a, b) => a.payload.chunk_id.localeCompare(b.payload.chunk_id, undefined, { numeric: true }));
}

const pgDoc = () => S.pg && S.storedDocId ? S.pg.documents.find((d) => d.id === S.storedDocId) : null;
const pointFor = (childId) => S.points.find((p) => p.payload.chunk_id === childId);
const denseOf = (p) => p && p.vector && Array.isArray(p.vector.dense) ? p.vector.dense : null;
const childrenOf = (parent) => S.result.embeddings.filter((e) => e.chunk_id.startsWith(`${parent.chunk_id}_c`));
// "P2.c1" for the dashboard: parent number and child position, read from the child id `{parent}_c{j}`.
const childLabel = (e) => `P${e.chunk_index + 1}.c${e.chunk_id.slice(e.chunk_id.lastIndexOf('_c') + 2)}`;

function docStatus() {
  if (S.run.state === 'running') return ['Running pipeline…', 'run'];
  if (S.run.state === 'error') return ['Failed', 'bad'];
  if (S.run.state !== 'done') return ['Draft: not ingested', ''];
  if (S.del && S.del.done) return ['Deleted from both stores', 'warn'];
  const q = S.result.qdrant || {};
  if (q.status === 'duplicate') return ['Duplicate: nothing re-stored', 'warn'];
  if (q.error) return ['Store failed', 'bad'];
  const d = pgDoc();
  return d ? [`${d.status} · ${d.chunk_count} parents · ${S.points.length} points`, d.status === 'completed' ? 'ok' : 'warn'] : ['Processed', 'ok'];
}

// ---------------------------------------------------------------- BM25 labels (mirror of vector_store._terms / _term_id)
const CRC_TABLE = Array.from({ length: 256 }, (_, n) => { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1; return c >>> 0; });
function crc32(str) {
  let c = 0xFFFFFFFF;
  for (const b of new TextEncoder().encode(str)) c = CRC_TABLE[(c ^ b) & 0xFF] ^ (c >>> 8);
  return (c ^ 0xFFFFFFFF) >>> 0;
}
function bm25Terms(text) {
  const whole = text.toLowerCase().match(/[a-z0-9]+(?:[./-][a-z0-9]+)*/g) || [];
  const parts = whole.filter((t) => /[./-]/.test(t)).flatMap((t) => t.split(/[./-]/).filter(Boolean));
  return new Map([...whole, ...parts].map((t) => [crc32(t), t]));
}

async function hmacHex(secret, body) {
  const enc = new TextEncoder();
  const key = await crypto.subtle.importKey('raw', enc.encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  return [...new Uint8Array(await crypto.subtle.sign('HMAC', key, enc.encode(body)))].map((b) => b.toString(16).padStart(2, '0')).join('');
}

// Submit a copy of the current document through the real API (a unique line keeps it from being a duplicate).
async function submitCopy(label, priority = 'normal') {
  const request = {
    source_type: S.doc.type, source_document_id: `${S.doc.id}-${label}-${Date.now().toString().slice(-6)}`,
    title: S.doc.title, author: S.doc.author,
    content: `${expanded(S.doc.text)}\n\n${label} run ${new Date().toISOString()}`, metadata: { priority },
  };
  const t0 = performance.now();
  const r = await api('/api/v1/documents', 'POST', request);
  return { request: { ...request, content: `${S.doc.text.slice(0, 160)}…` }, r, ms: Math.round(performance.now() - t0), t0 };
}
