// Tab 6 "Live Pipeline" (Sprint 6 demo): drives the REAL authenticated path end to end,
// POST /api/v1/documents -> Celery worker -> Postgres + Qdrant -> POST /api/v1/search,
// unlike tabs 1-5 which use the synchronous /api/v1/visualize/* shortcuts.
// Loaded after the main dashboard script; reuses its globals API_BASE, escapeHtml, SAMPLES.
(() => {
  const STAGES = ['queued', 'extracting', 'transforming', 'chunking', 'embedding', 'indexing', 'completed'];
  const POLL_MS = 600;
  const tasks = new Map(); // task_id -> { sourceType, sourceId, queue, stage, error, startedAt, finishedAt }
  let pollTimer = null;

  const $ = (id) => document.getElementById(id);
  const fmtJson = (obj) => escapeHtml(JSON.stringify(obj, null, 2));
  const isoOrNull = (localValue) => (localValue ? new Date(localValue).toISOString() : null);

  // Every call goes through here so status, latency and Retry-After are always visible.
  async function api(method, path, body, { withKey = true, key } = {}) {
    const headers = { 'Content-Type': 'application/json' };
    const apiKey = key !== undefined ? key : $('lpApiKey').value.trim();
    if (withKey && apiKey) headers['X-API-Key'] = apiKey;
    const t0 = performance.now();
    const res = await fetch(`${API_BASE}${path}`, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
    const ms = Math.round(performance.now() - t0);
    const text = await res.text();
    let data;
    try { data = JSON.parse(text); } catch { data = text; }
    return { status: res.status, ms, data, retryAfter: res.headers.get('Retry-After') };
  }

  function statusTag(status) {
    const color = status < 300 ? '#34d399' : status < 500 ? 'var(--amber)' : '#f87171';
    return `<span class="tag mono" style="color:${color}; background: rgba(148,163,184,0.12);">HTTP ${status}</span>`;
  }

  // ---------------------------------------------------------------- markup
  function render() {
    const style = document.createElement('style');
    style.textContent = `
      .lp-stages { display:flex; gap:4px; flex-wrap:wrap; }
      .lp-stage { font-size:0.68rem; padding:2px 7px; border-radius:10px; border:1px solid var(--border); color:var(--text-muted); }
      .lp-stage.done { border-color:#10b981; color:#34d399; background:rgba(16,185,129,0.12); }
      .lp-stage.current { border-color:var(--cyan); color:var(--cyan); background:var(--cyan-glow); }
      .lp-stage.failed { border-color:#ef4444; color:#f87171; background:rgba(239,68,68,0.12); }
      .lp-pre { background:#020617; border:1px solid var(--border); border-radius:6px; padding:10px; font-size:0.74rem; max-height:260px; overflow:auto; white-space:pre-wrap; color:#cbd5e1; }
      .lp-pass { color:#34d399; font-weight:600; } .lp-fail { color:#f87171; font-weight:600; } .lp-warn { color:#fbbf24; font-weight:600; }
      #step6 .card { margin-bottom:20px; }
      #step6 .input-field input, #step6 .input-field select { width:100%; }
    `;
    document.head.appendChild(style);

    $('step6').innerHTML = `
      <div class="card" style="border-left: 3px solid var(--cyan);">
        <div class="card-title">
          <span>Live Pipeline &bull; real production path (Sprint 6)</span>
          <div class="input-field" style="flex-direction:row; align-items:center; gap:8px; margin:0;">
            <label style="margin:0;">X-API-Key</label>
            <input type="text" id="lpApiKey" value="default-dev-key" class="mono" style="width:170px;" />
          </div>
        </div>
        <p style="font-size:0.8rem; color:var(--text-muted); line-height:1.5;">
          Submit &rarr; the API enqueues a Celery task (202) &rarr; the worker runs extract, transform, chunk, embed, index &rarr;
          verify Postgres and Qdrant agree &rarr; search through <code class="mono">POST /api/v1/search</code> with filters.
          Identical text (any source type) is stored once: a re-submit returns 200 "duplicate" and queues nothing.
          Requires the API and the Celery worker to be running.
        </p>
      </div>

      <div class="grid-2">
        <div class="card">
          <div class="card-title">
            <span>1 &bull; Submit document <code class="mono">POST /api/v1/documents</code></span>
            <div style="display:flex; gap:6px;">
              <span class="sample-pill" data-lp-sample="wiki">Wiki</span>
              <span class="sample-pill" data-lp-sample="email">Email</span>
              <span class="sample-pill" data-lp-sample="ticket">Ticket</span>
              <span class="sample-pill" id="lpUseStep1">Use Step 1 text</span>
            </div>
          </div>
          <div class="input-row">
            <div class="input-field"><label>Source Type</label>
              <select id="lpSourceType">
                <option value="wiki">wiki</option><option value="email">email</option>
                <option value="messaging">messaging</option><option value="ticketing">ticketing</option>
              </select></div>
            <div class="input-field"><label>Source Document ID</label><input type="text" id="lpSourceId" /></div>
          </div>
          <div class="input-row">
            <div class="input-field"><label>Title</label><input type="text" id="lpTitle" value="Live pipeline demo" /></div>
            <div class="input-field"><label>Author</label><input type="text" id="lpAuthor" value="demo@company.internal" /></div>
          </div>
          <div class="input-row">
            <div class="input-field"><label>Timestamp (for date filters)</label><input type="datetime-local" id="lpTimestamp" /></div>
            <div class="input-field"><label>Queue</label>
              <select id="lpPriority"><option value="">default</option><option value="high">high_priority</option></select></div>
          </div>
          <textarea class="text-input" id="lpContent" style="min-height:140px;" placeholder="Document content (text, Markdown or HTML)..."></textarea>
          <div style="display:flex; justify-content:space-between; align-items:center; gap:10px; margin-top:10px;">
            <span id="lpSubmitStatus" style="font-size:0.78rem; color:var(--text-muted);"></span>
            <button class="btn btn-primary" id="lpSubmit">Submit for ingestion &rarr;</button>
          </div>
        </div>

        <div class="card">
          <div class="card-title"><span>Last API response</span></div>
          <pre class="lp-pre mono" id="lpSubmitResponse">No request sent yet.</pre>
        </div>
      </div>

      <div class="card">
        <div class="card-title">
          <span>2 &bull; Task lifecycle <code class="mono">GET /api/v1/tasks/{id}</code> (polled every ${POLL_MS} ms)</span>
        </div>
        <div id="lpTasks" style="overflow-x:auto;"><p style="color:var(--text-muted); font-size:0.8rem;">Submitted tasks appear here.</p></div>
      </div>

      <div class="card">
        <div class="card-title"><span>3 &bull; Storage check: Postgres chunks vs Qdrant points &bull; delete from both</span></div>
        <div id="lpVerify"><p style="color:var(--text-muted); font-size:0.8rem;">Click <strong>Verify</strong> on a completed task.</p></div>
      </div>

      <div class="card">
        <div class="card-title"><span>4 &bull; Semantic search <code class="mono">POST /api/v1/search</code></span></div>
        <div class="search-bar">
          <input type="text" class="search-input" id="lpQuery" placeholder="Ask a question..." />
          <button class="btn btn-primary" id="lpSearch">Search</button>
        </div>
        <div class="input-row">
          <div class="input-field"><label>top_k (1-100)</label><input type="number" id="lpTopK" value="5" /></div>
          <div class="input-field"><label>source_type</label>
            <select id="lpFilterSource"><option value="">any</option><option>wiki</option><option>email</option><option>messaging</option><option>ticketing</option></select></div>
          <div class="input-field"><label>document_id (Postgres UUID)</label><input type="text" id="lpFilterDoc" class="mono" /></div>
        </div>
        <div class="input-row">
          <div class="input-field"><label>date_from</label><input type="datetime-local" id="lpDateFrom" /></div>
          <div class="input-field"><label>date_to</label><input type="datetime-local" id="lpDateTo" /></div>
        </div>
        <div id="lpSearchResults"><p style="color:var(--text-muted); font-size:0.8rem;">Results, request body, latency and raw JSON appear here.</p></div>
      </div>

      <div class="card">
        <div class="card-title">
          <span>5 &bull; API contract checks (auth, validation)</span>
          <button class="btn btn-secondary" id="lpRunChecks">Run checks</button>
        </div>
        <div id="lpChecks"></div>
        <p style="font-size:0.78rem; color:var(--text-muted); margin-top:10px; line-height:1.5;">
          Outage check by hand: run <code class="mono">docker stop rag-qdrant</code>, search in step 4 &rarr; expect
          <strong>HTTP 503</strong> with <strong>Retry-After: 30</strong>. Then <code class="mono">docker start rag-qdrant</code> and search again &rarr; 200.
        </p>
      </div>
    `;
  }

  // ---------------------------------------------------------------- 1. submit
  function loadPreset(key) {
    $('lpContent').value = SAMPLES[key] || '';
    $('lpSourceType').value = key === 'email' ? 'email' : key === 'ticket' ? 'ticketing' : 'wiki';
    $('lpTitle').value = `${key.toUpperCase()} live demo`;
    $('lpSourceId').value = `${key}-live-${Date.now().toString().slice(-6)}`;
  }

  async function submitDocument() {
    const content = $('lpContent').value.trim();
    const sourceId = $('lpSourceId').value.trim();
    if (!content || !sourceId) { $('lpSubmitStatus').innerHTML = '<span class="lp-fail">Content and Source Document ID are required.</span>'; return; }

    const metadata = { title: $('lpTitle').value.trim(), author: $('lpAuthor').value.trim() };
    const ts = isoOrNull($('lpTimestamp').value);
    if (ts) metadata.timestamp = ts;
    if ($('lpPriority').value) metadata.priority = $('lpPriority').value;
    const body = { source_type: $('lpSourceType').value, source_document_id: sourceId, content, metadata };

    try {
      const r = await api('POST', '/api/v1/documents', body);
      $('lpSubmitResponse').innerHTML = `${statusTag(r.status)} &bull; ${r.ms} ms\n\nRequest:\n${fmtJson(body)}\n\nResponse:\n${fmtJson(r.data)}`;
      if (r.status === 200 && r.data.status === 'duplicate') {
        // Same cleaned text is already stored (any source type): nothing queued. Show the stored copy instead.
        $('lpSubmitStatus').innerHTML = `<span class="lp-warn">Already ingested: duplicate of ${escapeHtml(r.data.duplicate_of)}. Edit the text to run the pipeline again.</span>`;
        verifyDocument(r.data.duplicate_of.slice(r.data.duplicate_of.indexOf(':') + 1));
        return;
      }
      if (r.status !== 202) { $('lpSubmitStatus').innerHTML = `<span class="lp-fail">Rejected: HTTP ${r.status}</span>`; return; }
      $('lpSubmitStatus').innerHTML = `<span class="lp-pass">Accepted (202) in ${r.ms} ms</span>`;
      tasks.set(r.data.task_id, {
        sourceType: body.source_type, sourceId, queue: metadata.priority === 'high' ? 'high_priority' : 'default',
        stage: 'queued', error: null, startedAt: performance.now(), finishedAt: null,
      });
      $('lpSourceId').value = `${body.source_type}-live-${Date.now().toString().slice(-6)}`; // next submit is a new doc by default
      renderTasks();
      startPolling();
    } catch (e) {
      $('lpSubmitResponse').textContent = `Network error: ${e.message}. Is the API running at ${API_BASE || window.location.origin}?`;
    }
  }

  // ---------------------------------------------------------------- 2. task lifecycle
  function startPolling() {
    if (!pollTimer) pollTimer = setInterval(pollTasks, POLL_MS);
  }

  async function pollTasks() {
    const pending = [...tasks.entries()].filter(([, t]) => !t.finishedAt);
    if (!pending.length) { clearInterval(pollTimer); pollTimer = null; return; }
    await Promise.all(pending.map(async ([id, t]) => {
      try {
        const r = await api('GET', `/api/v1/tasks/${id}`);
        if (r.status !== 200) return;
        t.stage = r.data.stage;
        t.error = r.data.error;
        if (t.stage === 'completed' || t.stage === 'failed') t.finishedAt = performance.now();
      } catch { /* transient network error: keep polling */ }
    }));
    renderTasks();
  }

  // Polling can skip fast stages; stages are strictly ordered, so everything before the current one is done.
  function stagePills(t) {
    const idx = STAGES.indexOf(t.stage);
    return `<div class="lp-stages">${STAGES.map((s, i) => {
      const cls = t.stage === 'failed' ? (i === 0 ? 'done' : '') : i < idx || t.stage === 'completed' ? 'done' : i === idx ? 'current' : '';
      return `<span class="lp-stage ${cls}">${s}</span>`;
    }).join('')}${t.stage === 'failed' ? '<span class="lp-stage failed">failed</span>' : ''}</div>`;
  }

  function renderTasks() {
    const rows = [...tasks.entries()].reverse();
    $('lpTasks').innerHTML = `
      <table class="matrix-table mono" style="font-size:0.74rem; text-align:left;">
        <thead><tr><th>Source</th><th>Task ID</th><th>Queue</th><th>Stages</th><th>Elapsed</th><th></th></tr></thead>
        <tbody>${rows.map(([id, t]) => `
          <tr>
            <td>${escapeHtml(`${t.sourceType}:${t.sourceId}`)}</td>
            <td style="color:var(--cyan);">${escapeHtml(id.slice(0, 8))}&hellip;</td>
            <td>${t.queue}</td>
            <td>${stagePills(t)}${t.error ? `<div class="lp-fail" style="margin-top:4px;">${escapeHtml(t.error)}</div>` : ''}</td>
            <td>${(((t.finishedAt || performance.now()) - t.startedAt) / 1000).toFixed(1)} s</td>
            <td>${t.stage === 'completed' ? `<button class="btn btn-secondary" style="padding:3px 10px; font-size:0.72rem;" data-lp-verify="${escapeHtml(t.sourceId)}">Verify</button>` : ''}</td>
          </tr>`).join('')}
        </tbody>
      </table>`;
  }

  // ---------------------------------------------------------------- 3. storage check
  async function verifyDocument(sourceId) {
    const box = $('lpVerify');
    box.innerHTML = '<p style="color:var(--cyan); font-size:0.8rem;">Checking Postgres and Qdrant...</p>';
    try {
      const pg = await api('GET', '/api/v1/visualize/db-tables', undefined, { withKey: false });
      const doc = (pg.data.documents || []).find((d) => d.source_document_id === sourceId);
      if (!doc) { box.innerHTML = `<p class="lp-fail">Document ${escapeHtml(sourceId)} not found in Postgres (only the latest 50 are listed).</p>`; return; }
      // ponytail: Qdrant per-document count via the search document_id filter; caps at top_k=100 chunks per doc.
      const q = await countPoints(doc.id, doc.title || sourceId);
      const points = q.status === 200 ? q.data.total : null;
      const ok = points === doc.chunk_count && doc.status === 'completed';
      box.innerHTML = `
        <table class="matrix-table mono" style="font-size:0.76rem; text-align:left;">
          <tr><th>Postgres document id</th><td style="color:var(--cyan);">${escapeHtml(doc.id)}</td></tr>
          <tr><th>Status</th><td>${escapeHtml(doc.status)}</td></tr>
          <tr><th>Postgres chunk_count</th><td>${doc.chunk_count}</td></tr>
          <tr><th>Qdrant points (search filtered by document_id)</th><td>${points === null ? `HTTP ${q.status}` : points}</td></tr>
          <tr><th>Content hash</th><td>${escapeHtml(doc.raw_content_hash)}</td></tr>
          <tr><th>Result</th><td class="${ok ? 'lp-pass' : 'lp-fail'}">${ok ? 'PASS: both stores agree' : 'FAIL: stores disagree'}</td></tr>
        </table>
        <button class="btn btn-secondary" style="margin-top:10px; font-size:0.75rem;" id="lpUseDocFilter">Use this document_id as search filter</button>
        <button class="btn btn-secondary" style="margin-top:10px; font-size:0.75rem; border-color:#f87171; color:#f87171;" id="lpDelete">Delete from Qdrant + Postgres</button>
        <div id="lpDeleteResult"></div>`;
      $('lpUseDocFilter').onclick = () => { $('lpFilterDoc').value = doc.id; $('lpQuery').focus(); };
      $('lpDelete').onclick = () => deleteDocument(doc);
    } catch (e) {
      box.innerHTML = `<p class="lp-fail">Network error: ${escapeHtml(e.message)}</p>`;
    }
  }

  // ponytail: Qdrant per-document count via the search document_id filter; caps at top_k=100 chunks per doc.
  const countPoints = (documentId, query) => api('POST', '/api/v1/search', { query, top_k: 100, document_id: documentId });

  async function deleteDocument(doc) {
    const source = `${doc.source_type}:${doc.source_document_id}`;
    if (!confirm(`Delete ${source} from Qdrant and Postgres? This cannot be undone.`)) return;
    const box = $('lpDeleteResult');
    const path = `/api/v1/documents/${encodeURIComponent(doc.source_type)}/${encodeURIComponent(doc.source_document_id)}`;
    try {
      const r = await api('DELETE', path);
      if (r.status !== 200) {
        box.innerHTML = `<p class="lp-fail" style="margin-top:10px;">HTTP ${r.status}${r.retryAfter ? ` (Retry-After: ${r.retryAfter})` : ''}: ${escapeHtml(r.data.detail || '')}</p>`;
        return;
      }
      // Prove both stores dropped it: a second DELETE must 404 (row gone) and the document_id filter must find 0 points.
      const [again, q] = await Promise.all([api('DELETE', path), countPoints(doc.id, doc.title || doc.source_document_id)]);
      const ok = again.status === 404 && q.status === 200 && q.data.total === 0;
      box.innerHTML = `
        <table class="matrix-table mono" style="font-size:0.76rem; text-align:left; margin-top:10px;">
          <tr><th>DELETE ${escapeHtml(path)}</th><td>HTTP 200 &bull; ${r.ms} ms &bull; ${r.data.chunks_deleted} chunks, ${r.data.points_deleted} points</td></tr>
          <tr><th>Postgres row (second DELETE)</th><td>HTTP ${again.status}${again.status === 404 ? ' (gone)' : ''}</td></tr>
          <tr><th>Qdrant points for ${escapeHtml(doc.id.slice(0, 8))}...</th><td>${q.status === 200 ? q.data.total : `HTTP ${q.status}`}</td></tr>
          <tr><th>Result</th><td class="${ok ? 'lp-pass' : 'lp-fail'}">${ok ? 'PASS: removed from both stores' : 'FAIL: stores out of sync'}</td></tr>
        </table>`;
    } catch (e) {
      box.innerHTML = `<p class="lp-fail">Network error: ${escapeHtml(e.message)}</p>`;
    }
  }

  // ---------------------------------------------------------------- 4. search
  function searchBody() {
    const body = { query: $('lpQuery').value, top_k: Number($('lpTopK').value) };
    const filters = {
      source_type: $('lpFilterSource').value,
      document_id: $('lpFilterDoc').value.trim(),
      date_from: isoOrNull($('lpDateFrom').value),
      date_to: isoOrNull($('lpDateTo').value),
    };
    for (const [k, v] of Object.entries(filters)) if (v) body[k] = v;
    return body;
  }

  async function runSearch() {
    const out = $('lpSearchResults');
    const body = searchBody();
    out.innerHTML = '<p style="color:var(--cyan); font-size:0.8rem;">Searching...</p>';
    let r;
    try { r = await api('POST', '/api/v1/search', body); } catch (e) {
      out.innerHTML = `<p class="lp-fail">Network error: ${escapeHtml(e.message)}</p>`; return;
    }
    const header = `<div style="font-size:0.78rem; margin-bottom:10px; display:flex; gap:12px; align-items:center; flex-wrap:wrap;">
        ${statusTag(r.status)} <span>${r.ms} ms (browser round trip)</span>
        ${r.retryAfter ? `<span class="tag" style="color:var(--amber);">Retry-After: ${escapeHtml(r.retryAfter)}</span>` : ''}
        ${r.status === 200 ? `<span>total: <strong>${r.data.total}</strong></span>` : ''}
      </div>`;
    const raw = `<details style="margin-top:10px;"><summary style="cursor:pointer; font-size:0.78rem; color:var(--text-muted);">Request body and raw response</summary>
        <pre class="lp-pre mono">Request:\n${fmtJson(body)}\n\nResponse:\n${fmtJson(r.data)}</pre></details>`;
    if (r.status !== 200) { out.innerHTML = header + `<pre class="lp-pre mono">${fmtJson(r.data)}</pre>` + raw; return; }
    if (!r.data.results.length) { out.innerHTML = header + '<p style="color:var(--text-muted);">No results match these filters.</p>' + raw; return; }
    out.innerHTML = header + r.data.results.map((res, i) => {
      const m = res.source_metadata || {};
      return `<div class="chunk-card" style="border-left-color:${res.relevance_score > 0.5 ? '#10b981' : '#38bdf8'};">
          <div class="chunk-header">
            <span class="mono" style="color:#fff;">#${i + 1} &bull; ${escapeHtml(m.source_type)}:${escapeHtml(m.source_document_id)} &bull; chunk ${res.chunk_index + 1}/${res.total_chunks} &bull; ${escapeHtml(res.modality)}</span>
            <span class="tag tag-text" style="background:rgba(16,185,129,0.2); color:#34d399;">score ${res.relevance_score.toFixed(4)}</span>
          </div>
          <div style="font-size:0.72rem; color:var(--text-muted); margin-bottom:6px;" class="mono">
            title: ${escapeHtml(m.title || '-')} &bull; author: ${escapeHtml(m.author || '-')} &bull; timestamp: ${escapeHtml(m.timestamp || '-')} &bull; document_id: ${escapeHtml(res.document_id)}
          </div>
          <div class="chunk-body">${escapeHtml(res.chunk_text)}</div>
        </div>`;
    }).join('') + raw;
  }

  // ---------------------------------------------------------------- 5. contract checks
  const CHECKS = [
    { name: 'search without API key', expect: 401, run: () => api('POST', '/api/v1/search', { query: 'x' }, { withKey: false }) },
    { name: 'search with wrong API key', expect: 401, run: () => api('POST', '/api/v1/search', { query: 'x' }, { key: 'wrong-key' }) },
    { name: 'search top_k = 0', expect: 422, run: () => api('POST', '/api/v1/search', { query: 'x', top_k: 0 }) },
    { name: 'search top_k = 101', expect: 422, run: () => api('POST', '/api/v1/search', { query: 'x', top_k: 101 }) },
    { name: 'search empty query', expect: 422, run: () => api('POST', '/api/v1/search', { query: '' }) },
    { name: 'search unknown source_type', expect: 422, run: () => api('POST', '/api/v1/search', { query: 'x', source_type: 'fax' }) },
    { name: 'ingest without API key', expect: 401, run: () => api('POST', '/api/v1/documents', {}, { withKey: false }) },
    { name: 'ingest missing content', expect: 422, run: () => api('POST', '/api/v1/documents', { source_type: 'wiki', source_document_id: 'x' }) },
    { name: 'unknown task id', expect: 404, run: () => api('GET', '/api/v1/tasks/does-not-exist') },
    { name: 'delete without API key', expect: 401, run: () => api('DELETE', '/api/v1/documents/wiki/x', undefined, { withKey: false }) },
    { name: 'delete unknown document', expect: 404, run: () => api('DELETE', '/api/v1/documents/wiki/does-not-exist') },
    { name: 'valid search', expect: 200, run: () => api('POST', '/api/v1/search', { query: 'pipeline', top_k: 1 }) },
  ];

  async function runChecks() {
    $('lpChecks').innerHTML = '<p style="color:var(--cyan); font-size:0.8rem;">Running...</p>';
    const results = [];
    for (const c of CHECKS) {
      try { const r = await c.run(); results.push({ ...c, got: r.status, ms: r.ms }); }
      catch (e) { results.push({ ...c, got: `error: ${e.message}`, ms: '-' }); }
    }
    const passed = results.filter((r) => r.got === r.expect).length;
    $('lpChecks').innerHTML = `
      <p style="font-size:0.8rem; margin-bottom:8px;" class="${passed === results.length ? 'lp-pass' : 'lp-fail'}">${passed}/${results.length} checks passed</p>
      <table class="matrix-table mono" style="font-size:0.74rem; text-align:left;">
        <thead><tr><th>Check</th><th>Expected</th><th>Got</th><th>ms</th><th></th></tr></thead>
        <tbody>${results.map((r) => `<tr><td>${r.name}</td><td>${r.expect}</td><td>${escapeHtml(r.got)}</td><td>${r.ms}</td>
          <td class="${r.got === r.expect ? 'lp-pass' : 'lp-fail'}">${r.got === r.expect ? 'PASS' : 'FAIL'}</td></tr>`).join('')}</tbody>
      </table>`;
  }

  // ---------------------------------------------------------------- wiring
  function init() {
    render();
    loadPreset('wiki');
    document.querySelectorAll('[data-lp-sample]').forEach((el) => { el.onclick = () => loadPreset(el.dataset.lpSample); });
    $('lpUseStep1').onclick = () => { $('lpContent').value = $('rawContent').value; $('lpTitle').value = $('docTitle').value; };
    $('lpSubmit').onclick = submitDocument;
    $('lpSearch').onclick = runSearch;
    $('lpQuery').onkeydown = (e) => { if (e.key === 'Enter') runSearch(); };
    $('lpRunChecks').onclick = runChecks;
    // Verify buttons are re-rendered on every poll, so delegate from the stable container.
    $('lpTasks').onclick = (e) => { const id = e.target.dataset && e.target.dataset.lpVerify; if (id) verifyDocument(id); };
  }

  init();
})();
