// Cards 1-8: one document's journey through the stages, read back from Postgres and Qdrant.

function bodyInput() {
  const d = S.doc;
  const [stText, stCls] = docStatus();
  let notice = '';
  if (S.run.state === 'error') notice = `<div class="notice bad">${esc(S.run.error)}</div>`;
  else if (S.run.state === 'done' && S.run.key !== runKey()) notice = '<div class="notice info">You edited the document after the last run. Pressing the right arrow will run it again.</div>';
  const imgs = Object.entries(S.images).filter(([ref]) => d.text.includes(ref));
  return `
    <div class="tiles">
      <div class="tile"><div class="v"><span class="status ${stCls}">${esc(stText)}</span></div><div class="l">Current status of this document</div></div>
      ${tile(d.text.length, 'characters')}
      ${tile(d.text.trim() ? d.text.trim().split(/\s+/).length : 0, 'words')}
      ${tile(imgs.length, 'embedded images')}
    </div>
    ${notice}
    <div class="pills" style="margin-bottom:12px;">
      <span class="muted">Load:</span>
      <button class="pill" data-sample="wiki">Wiki sample</button>
      <button class="pill" data-sample="email">Email sample</button>
      <button class="pill" data-sample="ticket">Ticket sample</button>
      <button class="pill" data-sample="image">Image sample (OCR)</button>
      <label class="pill" style="cursor:pointer;">Upload file<input type="file" id="fileIn" accept=".txt,.md,.html,.htm,.eml,.csv,.json" hidden></label>
    </div>
    <div class="row">
      <div class="field"><label>Source type</label>
        <select id="fType">${['wiki', 'email', 'messaging', 'ticketing'].map((t) => `<option ${t === d.type ? 'selected' : ''}>${t}</option>`).join('')}</select></div>
      <div class="field"><label>Source document id</label><input type="text" id="fId" value="${esc(d.id)}" class="mono"></div>
      <div class="field"><label>Title</label><input type="text" id="fTitle" value="${esc(d.title)}"></div>
      <div class="field"><label>Author</label><input type="text" id="fAuthor" value="${esc(d.author)}"></div>
    </div>
    <div class="field"><label>Document content (text, Markdown or HTML)</label><textarea id="fText" placeholder="Paste or type the document here...">${esc(d.text)}</textarea></div>
    ${imgs.map(([ref, uri]) => `<div class="sub">Image <span class="mono muted">${esc(ref)}</span> (sent inline as a data: URI; the text on it is only pixels)</div><img class="thumb" src="${esc(uri)}" alt="generated notice">`).join('')}
    <p class="muted" style="margin-top:10px;">Nothing has been processed yet. Identical text that was ingested before (under any id) is recognised and not stored twice, so change the text to see a fresh run.</p>`;
}

function bodyTransform() {
  const r = S.result, doc = r.document, q = r.qdrant || {};
  let verdict;
  if (q.status === 'duplicate') verdict = `<div class="notice warn"><b>Duplicate.</b> The cleaned text has the same fingerprint as <span class="mono">${esc(q.duplicate_of)}</span>. Nothing was queued or stored again. The cards after this one show the vectors of that stored copy, which are identical to what this text produces.</div>`;
  else if (q.error) verdict = `<div class="notice bad"><b>Storing failed:</b> ${esc(q.error)}. The remaining cards show the preview only.</div>`;
  else verdict = '<div class="notice ok"><b>New content.</b> The fingerprint is not in the database yet, so the document was registered and processed.</div>';
  const raw = expanded(S.doc.text).length;
  return `
    ${verdict}
    <div class="tiles">
      ${tile(raw, 'characters submitted')}
      ${tile(doc.char_count, 'characters after cleaning')}
      ${tile(doc.sections.length, 'sections (split at headings)')}
      ${tile(doc.image_count, 'images found')}
      ${tile(doc.content_hash.slice(0, 20) + '…', 'SHA-256 of the cleaned text', true)}
    </div>
    <div class="sub">Sections: parent chunks never cross these</div>
    <div class="stages">${doc.sections.map((h) => `<span class="stg">${esc(h)}</span>`).join('') || '<span class="muted">one section</span>'}</div>
    <div class="sub">Before: raw text as submitted ${Object.keys(S.images).length ? '<span class="muted">(image data shortened to its placeholder)</span>' : ''}</div>
    <div class="textbox mono">${esc(S.doc.text)}</div>
    <div class="arrow-down">&darr; strip markup &bull; split at headings &bull; collect images &bull; OCR &bull; SHA-256 &bull; duplicate check &darr;</div>
    <div class="sub">After: the parent chunks, joined (this is what search returns)</div>
    <div class="textbox mono">${esc(r.chunks.map((c) => c.text).join('\n\n— chunk boundary —\n\n'))}</div>
    <details><summary>Full SHA-256</summary><pre class="json mono">${esc(doc.content_hash)}</pre></details>`;
}

function bodyImages() {
  const imgs = S.result.document.images;
  if (!imgs.length) return `<div class="notice info">This document has no images. Go back to the first card and load <b>Image sample (OCR)</b>: a notice whose opening hours and gate code exist only as pixels.</div>`;
  const imgChunks = S.result.chunks.filter((c) => c.modality === 'image_derived');
  const src = (url) => (S.images[url] || (/^(data:image\/|https?:)/.test(url || '') ? url : ''));
  const shown = (url) => (url || '').startsWith('data:') ? `inline data: URI (${Math.round(url.length / 1024)} KB)` : url;
  return `
    <div class="tiles">
      ${tile(imgs.length, 'images found')}
      ${tile(imgs.filter((i) => i.ocr_text).length, 'images with text read')}
      ${tile(imgChunks.length, 'image_derived parent chunks')}
      ${tile('RapidOCR', 'OCR engine (ONNX, CPU)')}
    </div>
    ${imgs.map((im) => `
      <div class="img-row">
        <div>${src(im.url) ? `<img class="thumb" src="${esc(src(im.url))}" alt="${esc(im.alt_text || '')}">` : '<div class="notice warn">No preview (relative link or not an image URL).</div>'}</div>
        <div class="kv">
          <div><b>source</b><span class="mono">${esc(shown(im.url))}</span></div>
          <div><b>alt text</b>${esc(im.alt_text || '-')}</div>
          <div><b>caption</b>${esc(im.caption || '-')}</div>
          <div class="sub" style="margin-top:12px;">Text read from the pixels</div>
          ${im.ocr_text ? `<div class="textbox mono" style="font-size:.95rem;">${esc(im.ocr_text)}</div>` : '<div class="notice warn">Nothing read. Either the image has no text, or it was skipped: only data: URIs and hosts in IMAGE_FETCH_ALLOWED_HOSTS are fetched (SSRF guard). Its alt text and caption still make a chunk.</div>'}
        </div>
      </div>`).join('')}
    <div class="arrow-down">&darr; becomes text, windowed like any section, tagged image_derived, embedded with the same model &darr;</div>
    ${imgChunks.map((c) => `<div class="chunk img"><div class="chunk-top"><span class="mono" style="font-weight:600;">${esc(c.chunk_id)}</span><span class="badge">image_derived</span></div>
      <div class="chunk-text">${esc(c.text).replace(/(Text in image: [^|]*)/, '<mark>$1</mark>')}</div></div>`).join('')}
    <p class="muted">The base64 picture itself never enters a chunk. Try the search card with a question only the picture answers.</p>`;
}

function bodyChunk() {
  const ps = S.result.chunks, kids = S.result.embeddings;
  const total = ps.reduce((s, c) => s + c.token_count, 0);
  return `
    <div class="tiles">
      ${tile(ps.length, 'parents (Postgres rows, what search returns)')}
      ${tile(kids.length, 'children (Qdrant points, what search matches)')}
      ${tile(total, 'parent tokens in total')}
      ${tile('512 / 0', 'parent size / overlap (cl100k tokens)')}
      ${tile('128 / 16', 'child size / overlap (bge tokens)')}
    </div>
    <div class="notice info">A small child matches a narrow question precisely; its parent brings the surrounding section back as the answer. Each child starts with a header (title &gt; heading | source | date), so the heading's words count when matching.</div>
    ${ps.map((p) => `<div class="chunk ${p.modality === 'image_derived' ? 'img' : ''}">
        <div class="chunk-top"><span class="mono" style="font-weight:600;">Parent ${p.chunk_index + 1} of ${p.total_chunks} · ${esc(p.chunk_id)}</span>
          <span class="muted mono">${esc(p.modality)} · ${childrenOf(p).length} children</span></div>
        <div class="muted mono">${p.token_count} / 512 tokens</div>
        <div class="bar"><i style="width:${Math.min(100, p.token_count / 512 * 100)}%"></i></div>
        <div class="chunk-text">${esc(p.text)}</div>
        ${childrenOf(p).map((e) => {
          const nl = e.embedded_text.indexOf('\n');
          return `<div class="child"><div class="hdr mono">${esc(childLabel(e))} · ${esc(e.chunk_id)} · header: <b>${esc(e.embedded_text.slice(0, nl))}</b></div><div class="chunk-text">${esc(e.embedded_text.slice(nl + 1))}</div></div>`;
        }).join('')}
      </div>`).join('')}`;
}

// Greyscale scale: black positive, grey negative, strength by |value| relative to the largest in the vector.
function heat(vec) {
  const m = Math.max(...vec.map(Math.abs)) || 1;
  return `<div class="heat">${vec.map((v, i) => {
    const a = (0.12 + 0.88 * Math.abs(v) / m).toFixed(2);
    return `<i style="background:${v >= 0 ? `rgba(9,9,11,${a})` : `rgba(161,161,170,${a})`}" title="dim ${i}: ${v.toFixed(5)}"></i>`;
  }).join('')}</div>`;
}

function bm25Bars(point, text) {
  const sp = point && point.vector && point.vector.bm25;
  if (!sp) return '<div class="notice warn">The keyword vector could not be read from Qdrant.</div>';
  const names = bm25Terms(text);
  const rows = sp.indices.map((id, k) => ({ term: names.get(id) || `#${id}`, w: sp.values[k] })).sort((a, b) => b.w - a.w);
  const max = rows[0] ? rows[0].w : 1;
  return `<div class="wbars mono">${rows.slice(0, 24).map((x) => `<span>${esc(x.term)}</span><span class="track"><i style="width:${(x.w / max * 100).toFixed(1)}%"></i></span><span>${x.w.toFixed(3)}</span>`).join('')}</div>
    ${rows.length > 24 ? `<p class="muted" style="margin-top:6px;">Top 24 of ${rows.length} terms.</p>` : ''}`;
}

function bodyEmbed() {
  const kids = S.result.embeddings, sel = Math.min(S.vecSel, kids.length - 1), e = kids[sel];
  const point = pointFor(e.chunk_id), full = denseOf(point);
  const vec = full || e.sample_values;
  const flow = `<div class="flow">
    <div class="st"><b><span class="n">1</span>Child text + header</b>Passages get no instruction prefix; only queries do.</div>
    <div class="st"><b><span class="n">2</span>WordPiece tokens</b><span class="mono">[CLS]</span> … <span class="mono">[SEP]</span>, at most 128 + header.</div>
    <div class="st"><b><span class="n">3</span>Transformer</b>12 layers, hidden size 384.</div>
    <div class="st"><b><span class="n">4</span>CLS pooling + L2</b>One vector of length 1.</div>
    <div class="st out"><b><span class="n">5</span>dense + bm25</b>Qdrant stores both on the same point.</div></div>`;
  return `
    <div class="sub" style="margin-top:0;">How one child becomes two vectors</div>
    ${flow}
    <div class="sub">Pick a child</div>
    <div class="pills">${kids.map((k, i) => `<button class="pill ${i === sel ? 'on' : ''}" data-vec="${i}">${esc(childLabel(k))}</button>`).join('')}</div>
    <div class="sub">Input: ${esc(childLabel(e))}, exactly as embedded</div>
    <div class="textbox mono" style="max-height:140px;">${esc(e.embedded_text)}</div>
    <div class="arrow-down">&darr; bge-small-en-v1.5 (meaning) &nbsp;&bull;&nbsp; BM25 term weights (exact words) &darr;</div>
    <div class="tiles">
      ${tile(e.vector_dimension, 'dense dimensions')}
      ${tile((full ? norm(full) : e.l2_norm).toFixed(5), 'L2 norm (should be 1)')}
      ${full ? tile(Math.min(...full).toFixed(4), 'smallest value') : ''}
      ${full ? tile(Math.max(...full).toFixed(4), 'largest value') : ''}
      ${point && point.vector && point.vector.bm25 ? tile(point.vector.bm25.indices.length, 'bm25 terms (non-zero)') : ''}
    </div>
    ${full ? '' : `<div class="notice warn">Only the first ${vec.length} dense values are available. ${esc(S.pointsError || 'The point could not be read back from Qdrant.')}</div>`}
    <div class="sub">Dense vector: all ${vec.length} numbers <span class="muted">(black = positive, grey = negative, darker = larger; hover for the value)</span></div>
    ${heat(vec)}
    <div class="sub">Keyword (BM25) vector: weight per word <span class="muted">(rare query words that hit these score high; identifiers like INC-9481 are kept whole)</span></div>
    ${bm25Bars(point, e.embedded_text)}
    <details><summary>Every dense value</summary><div class="nums mono">${vec.map((v, i) => `<span class="${v < 0 ? 'neg' : 'pos'}"><em>${i}:</em> ${v.toFixed(4)}</span>`).join('')}</div></details>`;
}

function bodySim() {
  const kids = S.result.embeddings, n = kids.length;
  if (n < 2) return '<div class="notice info">This document produced a single child, so there is nothing to compare it with. Use a longer document to see this stage.</div>';
  const vecs = kids.map((k) => denseOf(pointFor(k.chunk_id)));
  const haveAll = vecs.every(Boolean);
  const dot = (a, b) => a.reduce((s, x, i) => s + x * b[i], 0);
  const m = haveAll ? vecs.map((a) => vecs.map((b) => dot(a, b))) : S.result.similarity_matrix;
  const cap = Math.min(n, 15);
  const color = (v) => `rgba(9,9,11,${Math.max(0.04, Math.min(1, v)).toFixed(2)})`;
  let best = { v: -1, i: 0, j: 0 };
  for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) if (m[i][j] > best.v) best = { v: m[i][j], i, j };
  const lab = (i) => childLabel(kids[i]);
  return `
    <div class="tiles">
      ${tile(`${n} × ${n}`, 'child comparisons')}
      ${tile(best.v.toFixed(4), `most similar pair: ${lab(best.i)} and ${lab(best.j)}`)}
      ${tile(haveAll ? 'stored vectors' : 'API preview', 'computed from')}
    </div>
    <div class="tbl-wrap"><table class="matrix mono"><thead><tr><th></th>${Array.from({ length: cap }, (_, j) => `<th style="text-align:center;">${esc(lab(j))}</th>`).join('')}</tr></thead>
      <tbody>${m.slice(0, cap).map((row, i) => `<tr><th>${esc(lab(i))}</th>${row.slice(0, cap).map((v) => `<td style="background:${color(v)};color:${v > 0.45 ? '#fafafa' : '#09090b'}">${v.toFixed(3)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
    ${n > cap ? `<p class="muted" style="margin-top:8px;">Showing the first ${cap} of ${n} children.</p>` : ''}
    <p class="muted" style="margin-top:12px;">The diagonal is 1.000 (a child against itself). Children of the same parent share a header and topic, so they usually score higher. Search does this same dot product between the question and every child.</p>`;
}

function bodyQdrant() {
  const q = S.result.qdrant || {}, st = S.qstatus;
  let top = '';
  if (q.status === 'duplicate') top = `<div class="notice warn">This text is a duplicate, so nothing new was upserted. The points below belong to the original, <span class="mono">${esc(q.duplicate_of)}</span>.</div>`;
  else if (q.error) top = `<div class="notice bad">Qdrant upsert failed: ${esc(q.error)}</div>`;
  else if (q.stored) top = `<div class="notice ok">Upserted ${q.points_upserted} points (one per child), after deleting this document's old points.</div>`;
  const stats = st && st.online ? `<div class="tiles">
      ${tile(String(st.status).toUpperCase(), 'collection health')}
      ${tile(st.collection_name, 'collection', true)}
      ${tile(`${st.vector_dimension}-d ${st.distance_metric}`, 'dense vector')}
      ${tile('sparse', 'bm25 vector')}
      ${tile(st.points_count, 'total points in collection')}
      ${tile(S.points.length, 'points for this document')}
    </div>` : '<div class="notice bad">Qdrant status unavailable.</div>';
  const pts = S.points.length ? `
    <div class="sub">Points stored for this document</div>
    <div class="tbl-wrap"><table class="mono"><thead><tr><th>Point id (uuid5 of child id)</th><th>Child id</th><th>Parent</th><th>Modality</th><th>dense</th><th>bm25</th><th>Norm</th></tr></thead>
      <tbody>${S.points.map((p) => { const d = denseOf(p); return `<tr><td>${esc(p.id)}</td><td>${esc(p.payload.chunk_id)}</td><td>${p.payload.chunk_index + 1}/${p.payload.total_chunks}</td><td>${esc(p.payload.modality)}</td><td>${d ? d.length : '-'} floats</td><td>${p.vector && p.vector.bm25 ? p.vector.bm25.indices.length : '-'} terms</td><td>${d ? norm(d).toFixed(4) : '-'}</td></tr>`; }).join('')}</tbody></table></div>
    <div class="sub">Payload as stored (what filters and search results read)</div>
    ${S.points.map((p) => {
      const { chunk_text, embedded_text, ...rest } = p.payload;
      const cut = (t) => (t || '').length > 160 ? `${t.slice(0, 160)}…` : t;
      return `<details><summary class="mono">${esc(p.payload.chunk_id)} payload</summary>${jsonBox({ ...rest, embedded_text: cut(embedded_text), chunk_text: cut(chunk_text) })}</details>`;
    }).join('')}` : `<div class="notice warn">No points could be listed for this document. ${esc(S.pointsError)}</div>`;
  return top + stats + pts;
}

function bodyPg() {
  if (!S.pg) return '<div class="notice bad">Could not read PostgreSQL through <span class="mono">/api/v1/visualize/db-tables</span>.</div>';
  const d = pgDoc();
  if (!d) return `<div class="notice warn">The stored document row was not found in the latest 50 documents. ${S.result.qdrant && S.result.qdrant.error ? esc(S.result.qdrant.error) : ''}</div>
    <button class="btn" data-act="refreshPg">Refresh</button>`;
  const chunks = S.pg.chunks.filter((c) => c.document_id === d.id);
  const tasks = S.pg.tasks.filter((t) => t.document_id === d.id);
  const agree = S.points.length >= d.chunk_count && d.chunk_count > 0 && new Set(S.points.map((p) => p.payload.chunk_index)).size === d.chunk_count;
  return `
    <div class="notice ${agree ? 'ok' : 'warn'}">${agree ? `Both stores agree: Postgres holds ${d.chunk_count} parent chunks, Qdrant holds ${S.points.length} child points, and every parent has at least one child.` : `Postgres chunk_count is ${d.chunk_count}; Qdrant points read: ${S.points.length}.`}</div>
    <div class="tiles">
      <div class="tile"><div class="v"><span class="status ${d.status === 'completed' ? 'ok' : 'warn'}">${esc(d.status)}</span></div><div class="l">documents.status</div></div>
      ${tile(d.chunk_count, 'documents.chunk_count (parents)')}
      ${tile(d.source_type + ':' + d.source_document_id, 'source key (unique)', true)}
      ${tile(d.id, 'documents.id (also the Qdrant document_id)', true)}
      ${tile(d.raw_content_hash, 'raw_content_hash (dedup key)', true)}
      ${tile(fmtTime(d.created_at), 'created')}
    </div>
    <div class="sub">tasks: the lifecycle record of this document's processing</div>
    <div class="tbl-wrap"><table class="mono"><thead><tr><th>Task id</th><th>Stage</th><th>History entries</th><th>Error</th><th>Created</th><th>Updated</th></tr></thead>
      <tbody>${tasks.map((t) => `<tr><td>${esc(t.id.slice(0, 8))}…</td><td><span class="status ${t.stage === 'completed' ? 'ok' : t.stage === 'failed' ? 'bad' : 'run'}">${esc(t.stage)}</span></td><td>${t.history_count}</td><td>${esc(t.error || '-')}</td><td>${fmtTime(t.created_at)}</td><td>${fmtTime(t.updated_at)}</td></tr>`).join('') || '<tr><td colspan="6" class="muted">No task rows in the latest 50.</td></tr>'}</tbody></table></div>
    <div class="sub">chunks: one row per parent (text only; the vectors live in Qdrant)</div>
    <div class="tbl-wrap"><table class="mono"><thead><tr><th>#</th><th>Tokens</th><th>Char offset</th><th>Modality</th><th>Text (first 120 chars)</th></tr></thead>
      <tbody>${chunks.map((c) => `<tr><td>${c.chunk_index + 1}/${c.total_chunks}</td><td>${c.token_count}</td><td>${c.char_offset}</td><td>${esc(c.modality)}</td><td>${esc(c.text)}</td></tr>`).join('') || '<tr><td colspan="5" class="muted">Chunk rows are not among the 100 latest returned by the API.</td></tr>'}</tbody></table></div>
    <p style="margin-top:12px;"><button class="btn" data-act="refreshPg">Refresh from database</button></p>`;
}
