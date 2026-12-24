// Cards 9-14: the production paths around the pipeline. Every button calls the real API.

const LIVE_STAGES = ['queued', 'extracting', 'transforming', 'chunking', 'embedding', 'indexing', 'completed'];
const timers = {};

function stagePills(stage) {
  const i = LIVE_STAGES.indexOf(stage);
  return `<div class="stages">${LIVE_STAGES.map((s, k) => `<span class="stg ${stage === 'failed' ? (k === 0 ? 'done' : '') : (stage === 'completed' || k < i) ? 'done' : k === i ? 'cur' : ''}">${s}</span>`).join('')}${stage === 'failed' ? '<span class="stg fail">failed</span>' : ''}</div>`;
}

// Poll one task; `seen` records the first time each stage was observed (the dashboard's own clock).
function trackTask(t, onChange) {
  t.seen = t.seen || { queued: 0 };
  const poll = async () => {
    try {
      const r = await api(`/api/v1/tasks/${t.taskId}`);
      if (r.ok) {
        const ms = performance.now() - t.t0;
        if (r.data.stage !== t.stage || (r.data.error || '') !== (t.error || '')) {
          t.log = [...(t.log || []), { ms, stage: r.data.stage, error: r.data.error || '' }];
        }
        t.stage = r.data.stage; t.error = r.data.error || '';
        if (!(t.stage in t.seen)) t.seen[t.stage] = ms;
        if (t.stage === 'completed' || t.stage === 'failed') { t.done = true; t.elapsed = ms; clearInterval(timers[t.taskId]); }
      }
    } catch { /* transient: keep polling */ }
    onChange();
  };
  clearInterval(timers[t.taskId]);
  timers[t.taskId] = setInterval(poll, 500);
}

function timeline(t) {
  const end = t.done ? t.elapsed : performance.now() - t.t0;
  const keys = LIVE_STAGES.filter((s) => s in t.seen);
  return `<div class="tl mono">${keys.map((s, k) => {
    const a = t.seen[s], b = k + 1 < keys.length ? t.seen[keys[k + 1]] : end;
    return `<span>${s}</span><span class="track"><i style="left:${(a / end * 100).toFixed(1)}%;width:${Math.max(0.8, (b - a) / end * 100).toFixed(1)}%"></i></span><span>${((b - a) / 1000).toFixed(1)} s</span>`;
  }).join('')}</div>`;
}

// ---------------------------------------------------------------- 9. live worker
function bodyLive() {
  const L = S.live;
  let out = '';
  if (L) {
    out = `<div class="sub">Request · priority ${esc(L.request.metadata.priority)} → queue <span class="mono">${L.request.metadata.priority === 'high' ? 'high_priority' : 'default'}</span></div>${jsonBox(L.request)}
      <div class="sub">Response · HTTP ${L.status} · ${L.ms} ms <span class="muted">(the API only records and queues; the worker does the rest)</span></div>${jsonBox(L.response)}`;
    if (L.taskId) out += `<div class="sub">Worker progress <span class="muted">(GET /api/v1/tasks/${esc(L.taskId.slice(0, 8))}…, every 500 ms)</span></div>
      <div id="liveOut">${liveProgress(L)}</div>`;
    else if (L.status === 401) out += '<div class="notice bad" style="margin-top:12px;">401: wrong API key (top right).</div>';
  }
  return `<p class="muted" style="margin-bottom:12px;">Needs the Celery worker running. A copy of the step 1 document (plus one unique line, so it is not a duplicate) goes through POST /api/v1/documents.</p>
    <div class="row" style="align-items:flex-end;">
      <div class="field" style="max-width:220px;"><label>metadata.priority</label><select id="livePrio"><option value="normal">normal → default queue</option><option value="high">high → high_priority queue</option></select></div>
      <button class="btn primary" id="liveSubmit" ${L && L.taskId && !L.done ? 'disabled' : ''}>Submit via POST /api/v1/documents</button>
    </div>${out}`;
}

function liveProgress(L) {
  return `${stagePills(L.stage)}
    <div style="margin-top:14px;">${timeline(L)}</div>
    <p class="muted mono" style="margin-top:8px;">${L.done ? `finished in ${(L.elapsed / 1000).toFixed(1)} s` : `${((performance.now() - L.t0) / 1000).toFixed(1)} s elapsed`}${L.error ? ` · ${esc(L.error)}` : ''}</p>
    ${L.stage === 'completed' ? '<div class="notice ok" style="margin-top:12px;">The worker finished every stage. Search finds it on the next card.</div>' : ''}`;
}

async function liveSubmit() {
  const prio = $('livePrio').value;
  const { request, r, ms, t0 } = await submitCopy('live', prio);
  S.live = { request, status: r.status, ms, response: r.data, t0 };
  if (r.status === 202) {
    Object.assign(S.live, { taskId: r.data.task_id, stage: 'queued' });
    trackTask(S.live, () => { if ($('liveOut')) $('liveOut').innerHTML = liveProgress(S.live); if (S.live.done) renderStage(); });
  }
  renderStage();
  if ($('livePrio')) $('livePrio').value = prio;
}

// ---------------------------------------------------------------- 10. hybrid search
function bodySearch() {
  const q = S.search, canScope = !!S.storedDocId;
  const flow = `<div class="flow">
    <div class="st"><b><span class="n">1</span>Embed the question</b>With bge's query instruction; same model as the children.</div>
    <div class="st"><b><span class="n">2</span>Dense search</b>30 nearest children by meaning.</div>
    <div class="st"><b><span class="n">3</span>BM25 search</b>30 best children by exact words (codes, names, ids).</div>
    <div class="st"><b><span class="n">4</span>RRF fusion</b>Merge both lists by rank.</div>
    <div class="st"><b><span class="n">5</span>Cross-encoder</b>Re-reads the top 10 (question, child) pairs.</div>
    <div class="st out"><b><span class="n">6</span>Parents</b>Each parent once, at its best child's rank.</div></div>`;
  return `${flow}
    <div class="sub">Ask a question</div>
    ${S.queries.length ? `<div class="pills" style="margin-bottom:10px;"><span class="muted">Try:</span>${S.queries.map((x) => `<button class="pill" data-q="${esc(x)}">${esc(x)}</button>`).join('')}</div>` : ''}
    <div class="row">
      <div class="field" style="flex:3 1 300px;"><label>Question</label><input type="text" id="sQuery" value="${esc(q.query)}" placeholder="e.g. What embedding model is used?"></div>
      <div class="field" style="max-width:100px;"><label>top_k</label><input type="number" id="sTopK" value="${q.topK}" min="1" max="100"></div>
      <div class="field" style="max-width:170px;"><label>source_type filter</label><select id="sSource">${['', 'wiki', 'email', 'messaging', 'ticketing'].map((t) => `<option value="${t}" ${t === q.source ? 'selected' : ''}>${t || 'any source'}</option>`).join('')}</select></div>
    </div>
    <div class="row" style="align-items:center;">
      <label class="muted"><input type="checkbox" id="sOnly" ${q.onlyDoc && canScope ? 'checked' : ''} ${canScope ? '' : 'disabled'}> Only this document (document_id filter)</label>
      <button class="btn primary" id="sGo">Search</button>
    </div>
    <div id="sOut">${q.out}</div>`;
}

async function runSearch() {
  const q = S.search;
  Object.assign(q, { query: $('sQuery').value.trim(), topK: Number($('sTopK').value) || 5, onlyDoc: $('sOnly').checked, source: $('sSource').value });
  if (!q.query) { $('sOut').innerHTML = '<div class="notice warn">Type a question first.</div>'; return; }
  const body = { query: q.query, top_k: q.topK, filters: {} };
  if (q.onlyDoc && S.storedDocId) body.filters.document_id = S.storedDocId;
  if (q.source) body.filters.source_type = q.source;
  $('sOut').innerHTML = '<div class="center"><span class="spin"></span><p style="margin-top:10px;">Embedding, searching both indexes, fusing and reranking…</p></div>';
  const t0 = performance.now();
  let html;
  try {
    const r = await api('/api/v1/search', 'POST', body);
    const ms = Math.round(performance.now() - t0);
    const head = `<div class="tiles"><div class="tile"><div class="v"><span class="status ${r.ok ? 'ok' : 'bad'}">HTTP ${r.status}</span></div><div class="l">response</div></div>${tile(ms + ' ms', 'browser round trip (limit 2 s)')}${r.ok ? tile(r.data.total_count, 'results') : ''}</div>`;
    if (!r.ok) html = head + `<div class="notice bad">${esc(typeof r.data === 'string' ? r.data : JSON.stringify(r.data.detail || r.data))}${r.headers.get('Retry-After') ? ` · Retry-After: ${esc(r.headers.get('Retry-After'))} s` : ''}</div>`;
    else if (!r.data.results.length) html = head + '<div class="notice info">No chunks matched.</div>';
    else html = head + '<p class="muted" style="margin-bottom:10px;">The score is the reranker\'s probability, not cosine. It is not calibrated; the order is what matters.</p>'
      + r.data.results.map((res, i) => {
        const m = res.source_metadata || {};
        return `<div class="chunk ${res.modality === 'image_derived' ? 'img' : ''}"><div class="chunk-top"><span class="mono" style="font-weight:600;">#${i + 1} · ${esc(m.source_type)}:${esc(m.source_document_id)} · parent ${res.chunk_index + 1}/${res.total_chunks} ${res.modality === 'image_derived' ? '<span class="badge">from an image</span>' : ''}</span><span class="score">rerank ${res.relevance_score.toFixed(4)}</span></div>
          <div class="muted mono" style="margin-bottom:6px;">title: ${esc(m.title || '-')} · author: ${esc(m.author || '-')}</div>
          <div class="chunk-text">${esc(res.chunk_text)}</div></div>`;
      }).join('') + `<details><summary>Request and raw response</summary>${jsonBox({ request: body, response: r.data })}</details>`;
  } catch (e) {
    html = `<div class="notice bad">Network error: ${esc(e.message)}</div>`;
  }
  q.out = html;
  if ($('sOut')) $('sOut').innerHTML = html;
}

// ---------------------------------------------------------------- 11. guardrails
const GUARDS = [
  ['Same text again, new source id', 'dedup by SHA-256 of the content', 200, () => api('/api/v1/documents', 'POST', { source_type: S.doc.type, source_document_id: `dup-${Date.now()}`, content: expanded(S.doc.text) }), (r) => r.data.status === 'duplicate'],
  ['Blank content', 'schema validation', 422, () => api('/api/v1/documents', 'POST', { source_type: 'wiki', source_document_id: 'blank', content: '   ' })],
  ['Unknown source_type "fax"', 'schema validation', 422, () => api('/api/v1/documents', 'POST', { source_type: 'fax', source_document_id: 'x', content: 'Hello.' })],
  ['No X-API-Key header', 'authentication', 401, () => api('/api/v1/documents', 'POST', { source_type: 'wiki', source_document_id: 'x', content: 'Hello.' }, null)],
  ['Wrong API key', 'authentication', 401, () => api('/api/v1/search', 'POST', { query: 'hello' }, 'not-a-key')],
  ['Search with top_k = 101', 'limit 1..100', 422, () => api('/api/v1/search', 'POST', { query: 'hello', top_k: 101 })],
  ['Search with an empty query', 'schema validation', 422, () => api('/api/v1/search', 'POST', { query: '' })],
  ['Status of a task that does not exist', 'not found', 404, () => api('/api/v1/tasks/00000000-0000-0000-0000-000000000000')],
];

function bodyGuards() {
  const rows = S.guards || [];
  const passed = rows.filter((g) => g.pass).length;
  return `<p class="muted" style="margin-bottom:12px;">Each row sends one real request that the API must refuse or short-circuit. Nothing is queued by any of them. (Bodies over 50 MB get 413; that one is covered by the test suite, not sent from a browser.)</p>
    <button class="btn primary" id="gRun">Run all ${GUARDS.length} checks</button>
    ${rows.length ? `<div class="tiles" style="margin-top:14px;">${tile(`${passed} / ${GUARDS.length}`, 'checks passed')}</div>` : ''}
    <div class="tbl-wrap" style="margin-top:12px;"><table><thead><tr><th>Request</th><th>Rule</th><th>Expected</th><th>Got</th><th></th><th>Response</th></tr></thead><tbody>
      ${GUARDS.map(([name, rule, want], i) => {
        const g = rows[i];
        return `<tr><td>${esc(name)}</td><td class="muted">${esc(rule)}</td><td class="mono">${want}</td><td class="mono">${g ? g.status : '-'}</td><td>${g ? (g.pass ? '<span class="pass">✓ pass</span>' : '<span class="fail">✗ fail</span>') : ''}</td><td class="mono" style="max-width:360px;word-break:break-word;">${g ? esc(JSON.stringify(g.data).slice(0, 180)) : ''}</td></tr>`;
      }).join('')}
    </tbody></table></div>`;
}

async function runGuards() {
  S.guards = [];
  for (const [, , want, send, extra] of GUARDS) {
    let g;
    try { const r = await send(); g = { status: r.status, data: r.data, pass: r.status === want && (!extra || extra(r)) }; } catch (e) { g = { status: 'error', data: e.message, pass: false }; }
    S.guards.push(g);
    renderStage();
  }
}

// ---------------------------------------------------------------- 12. webhooks
const EVENTS = ['document.created', 'document.updated', 'document.deleted', 'indexing.completed', 'indexing.failed'];

function bodyHooks() {
  const H = S.hooks;
  H.sinkUrl = H.sinkUrl || `${ORIGIN}/api/v1/visualize/webhook-sink`;
  return `<p class="muted" style="margin-bottom:12px;">A subscriber registers a URL, the events it wants and a secret. Every delivery is signed: <span class="mono">X-Webhook-Signature = hex HMAC-SHA256(body, secret)</span>. Here the subscriber is a small demo receiver inside the API, and this page checks every signature itself. Deliveries go out from the worker on the low_priority queue, with retries at 1, 2, 4, 8, 16 s.</p>
    <div class="row" style="align-items:flex-end;">
      <div class="field" style="flex:3 1 340px;"><label>Subscriber URL (the worker calls it; in Docker use http://app:8000/…)</label><input type="text" id="hUrl" class="mono" value="${esc(H.sinkUrl)}"></div>
      <button class="btn primary" id="hReg" ${H.subId ? 'disabled' : ''}>1. Register subscriber</button>
      <button class="btn primary" id="hSend" ${H.subId ? '' : 'disabled'}>2. Ingest a document</button>
      <button class="btn" id="hDel" ${H.subId ? '' : 'disabled'}>Remove subscriber</button>
    </div>
    <div id="hLog">${H.log.map((x) => `<div class="sub">${esc(x.title)}</div>${jsonBox(x.data)}`).join('')}</div>
    <div class="sub">Deliveries received <span class="muted">(GET /api/v1/visualize/webhook-sink, every second)</span></div>
    <div id="hOut">${hookTable()}</div>`;
}

function hookTable() {
  const H = S.hooks;
  if (!H.deliveries.length) return '<p class="muted">None yet.</p>';
  return `<div class="tbl-wrap"><table><thead><tr><th>Received</th><th>Event</th><th>Status</th><th>Document</th><th>Signature</th><th>HMAC check</th></tr></thead><tbody>
    ${H.deliveries.map((d, i) => { const b = JSON.parse(d.body); const v = H.verified[i]; return `<tr><td class="mono">${new Date(d.received_at).toLocaleTimeString()}</td><td><span class="badge">${esc(d.event_type)}</span></td><td class="mono">${esc(b.processing_status)}</td><td class="mono">${esc((b.document_id || '').slice(0, 8))}…</td><td class="mono">${esc((d.signature || '').slice(0, 16))}…</td><td>${v === undefined ? '…' : v ? '<span class="pass">✓ valid</span>' : '<span class="fail">✗ invalid</span>'}</td></tr>`; }).join('')}
  </tbody></table></div>`;
}

async function hookRegister() {
  const H = S.hooks;
  H.sinkUrl = $('hUrl').value.trim();
  H.secret = `demo-${crypto.getRandomValues(new Uint32Array(2)).join('')}`;
  await getJson(`${API_BASE}/api/v1/visualize/webhook-sink`, { method: 'DELETE' });
  const r = await api('/api/v1/webhooks', 'POST', { url: H.sinkUrl, event_types: EVENTS, secret: H.secret });
  H.log = [{ title: `POST /api/v1/webhooks → HTTP ${r.status} (the secret is write-only: it is never returned)`, data: r.data }];
  H.deliveries = []; H.verified = {};
  if (r.status === 201) {
    H.subId = r.data.subscriber_id;
    clearInterval(timers.hooks);
    timers.hooks = setInterval(hookPoll, 1000);
  }
  renderStage();
}

async function hookPoll() {
  const H = S.hooks;
  const r = await getJson(`${API_BASE}/api/v1/visualize/webhook-sink`).catch(() => null);
  if (!r || !r.ok) return;
  H.deliveries = r.data;
  for (let i = 0; i < H.deliveries.length; i++) {
    if (H.verified[i] === undefined) H.verified[i] = (await hmacHex(H.secret, H.deliveries[i].body)) === H.deliveries[i].signature;
  }
  if ($('hOut')) $('hOut').innerHTML = hookTable();
}

async function hookSend() {
  const { r } = await submitCopy('webhook');
  S.hooks.log.push({ title: `POST /api/v1/documents → HTTP ${r.status}: watch document.created, then indexing.completed arrive`, data: r.data });
  renderStage();
}

async function hookRemove() {
  const H = S.hooks;
  const r = await api(`/api/v1/webhooks/${H.subId}`, 'DELETE');
  H.log.push({ title: `DELETE /api/v1/webhooks/${H.subId.slice(0, 8)}… → HTTP ${r.status}`, data: r.status === 204 ? 'removed: no more deliveries' : r.data });
  H.subId = null;
  clearInterval(timers.hooks);
  renderStage();
}

// ---------------------------------------------------------------- 13. outage and recovery
function bodyOutage() {
  const O = S.outage;
  const light = O.online === null ? '<span class="light"><i></i>checking Qdrant…</span>' : O.online ? '<span class="light up"><i></i>Qdrant is UP</span>' : '<span class="light down"><i></i>Qdrant is DOWN</span>';
  return `<p class="muted" style="margin-bottom:12px;">What happens when the vector store disappears mid-demo. Run the commands in a terminal; this card watches Qdrant every 2 seconds.</p>
    <div class="tiles"><div class="tile"><div class="v" id="oLight">${light}</div><div class="l">live status (/api/v1/visualize/qdrant-status)</div></div></div>
    <div class="flow">
      <div class="st"><b><span class="n">1</span>Stop it</b><span class="cmd">docker stop rag-qdrant</span></div>
      <div class="st"><b><span class="n">2</span>Search</b>Answers 503 with Retry-After: 30, instead of hanging or crashing.</div>
      <div class="st"><b><span class="n">3</span>Ingest</b>The API still accepts (202). The worker fails at indexing, puts the task back to queued with the reason, retries in 5, 10, 20 s.</div>
      <div class="st out"><b><span class="n">4</span>Start it within ~30 s</b><span class="cmd">docker start rag-qdrant</span> The next retry completes the task.</div>
    </div>
    <div class="row" style="margin-top:14px;">
      <button class="btn" id="oSearch">Search now</button>
      <button class="btn primary" id="oSend" ${O.task && !O.task.done ? 'disabled' : ''}>Ingest a document now</button>
    </div>
    <div id="oSearchOut">${O.searchOut}</div>
    <div id="oTask">${outageTask()}</div>`;
}

function outageTask() {
  const t = S.outage.task;
  if (!t) return '';
  return `<div class="sub">Task ${esc(t.taskId.slice(0, 8))}… <span class="muted">(every change the worker made, as seen by polling)</span></div>
    ${stagePills(t.stage)}
    <div class="tbl-wrap" style="margin-top:10px;"><table class="mono"><thead><tr><th>At</th><th>Stage</th><th>tasks.error</th></tr></thead><tbody>
      ${(t.log || []).map((x) => `<tr><td>${(x.ms / 1000).toFixed(1)} s</td><td><span class="status ${x.stage === 'completed' ? 'ok' : x.stage === 'failed' ? 'bad' : x.error ? 'warn' : 'run'}">${esc(x.stage)}</span></td><td>${esc(x.error || '-')}</td></tr>`).join('')}
    </tbody></table></div>
    ${t.stage === 'completed' && (t.log || []).some((x) => x.error) ? '<div class="notice ok" style="margin-top:12px;">Recovered: the task failed while Qdrant was down, kept its reason, and completed on a retry. No manual step.</div>' : ''}`;
}

function startOutageWatch() {
  const check = async () => {
    const r = await getJson(`${API_BASE}/api/v1/visualize/qdrant-status`).catch(() => null);
    S.outage.online = !!(r && r.ok && r.data.online);
    if ($('oLight')) $('oLight').innerHTML = S.outage.online ? '<span class="light up"><i></i>Qdrant is UP</span>' : '<span class="light down"><i></i>Qdrant is DOWN</span>';
  };
  check();
  clearInterval(timers.outage);
  timers.outage = setInterval(check, 2000);
}

async function outageSearch() {
  $('oSearchOut').innerHTML = '<p class="muted">searching…</p>';
  const r = await api('/api/v1/search', 'POST', { query: S.queries[0] || 'pipeline', top_k: 3 });
  const ra = r.headers.get('Retry-After');
  S.outage.searchOut = `<div class="notice ${r.ok ? 'ok' : 'warn'}" style="margin-top:12px;"><b>HTTP ${r.status}</b>${ra ? ` · Retry-After: ${esc(ra)}` : ''} · ${esc(r.ok ? `${r.data.total_count} results` : JSON.stringify(r.data.detail || r.data))}</div>`;
  $('oSearchOut').innerHTML = S.outage.searchOut;
}

async function outageSend() {
  const { r, t0 } = await submitCopy('outage');
  if (r.status !== 202) { S.outage.searchOut = `<div class="notice bad">HTTP ${r.status}: ${esc(JSON.stringify(r.data))}</div>`; renderStage(); return; }
  S.outage.task = { taskId: r.data.task_id, stage: 'queued', t0, log: [{ ms: performance.now() - t0, stage: 'queued', error: '' }] };
  trackTask(S.outage.task, () => { if ($('oTask')) $('oTask').innerHTML = outageTask(); });
  renderStage();
}

// ---------------------------------------------------------------- 14. delete
function bodyDelete() {
  const d = pgDoc(), D = S.del;
  if (!d && !D) return '<div class="notice warn">No stored document to delete (the run was not stored, or its row is not among the latest 50).</div>';
  const doc = D ? D.doc : d;
  const before = D ? D.before : { chunks: d.chunk_count, points: S.points.length };
  return `<p class="muted" style="margin-bottom:12px;">DELETE removes the vectors from Qdrant first, then the Postgres row (its chunks and tasks cascade). If Qdrant is down it answers 503 and leaves Postgres untouched, so the two stores never disagree. A document still being ingested gets 409.</p>
    <div class="tiles">
      ${tile(`${doc.source_type}:${doc.source_document_id}`, 'document (source key)', true)}
      ${tile(before.chunks, 'Postgres chunk rows before')}
      ${tile(before.points, 'Qdrant points before')}
      ${D && D.after ? tile(D.after.points, 'Qdrant points after') : ''}
      ${D && D.after ? tile(D.after.get, 'GET /documents/{id} after') : ''}
    </div>
    <div class="row"><button class="btn primary" id="dGo">${D && D.done ? 'Delete again (expect 404)' : `DELETE /api/v1/documents/${esc(doc.source_type)}/${esc(doc.source_document_id)}`}</button></div>
    ${D ? D.log.map((x) => `<div class="sub">${esc(x.title)}</div>${jsonBox(x.data)}`).join('') : ''}
    ${D && D.after ? `<div class="notice ${D.after.points === 0 && D.after.get === 404 ? 'ok' : 'bad'}">${D.after.points === 0 && D.after.get === 404 ? 'Gone from both stores: no points left in Qdrant, and the API answers 404 for the row.' : 'Something is left behind; see the counts above.'}</div>` : ''}`;
}

async function runDelete() {
  const d = pgDoc();
  S.del = S.del || { doc: d, before: { chunks: d.chunk_count, points: S.points.length }, log: [] };
  const doc = S.del.doc;
  const r = await api(`/api/v1/documents/${doc.source_type}/${encodeURIComponent(doc.source_document_id)}`, 'DELETE');
  S.del.log.push({ title: `DELETE → HTTP ${r.status}`, data: r.data });
  if (r.status === 200) {
    S.del.done = true;
    const [g, pts] = await Promise.all([api(`/api/v1/documents/${doc.id}`), scrollPoints(doc.id, false).catch(() => null)]);
    S.del.after = { get: g.status, points: pts ? pts.length : '?' };
  }
  renderStage();
}
