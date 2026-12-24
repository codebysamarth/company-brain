// Managers tab: create one onboarding link per manager (POST /api/v1/managers) and watch each manager's checklist
// (Slack, Notion, Gmail, Jira) fill in as they connect their apps on their own page.

const APPS = [['slack', 'Slack'], ['notion', 'Notion'], ['gmail', 'Gmail'], ['jira', 'Jira']];

function managerRow(m) {
  const on = Object.fromEntries(m.connections.map((c) => [c.provider, c]));
  const done = m.connections.filter((c) => c.connected && !(c.last_sync_result && c.last_sync_result.error)).length;
  const cells = APPS.map(([key, name]) => {
    const c = on[key] || {};
    const failed = c.connected && c.last_sync_result && c.last_sync_result.error;
    if (failed) return `<td title="Last sync: ${esc(failed)}"><span class="status bad">sync failed</span></td>`;
    return `<td>${c.connected ? `<span class="status on">${esc(c.account || name)}</span>` : '<span class="muted">-</span>'}</td>`;
  }).join('');
  return `<tr>
    <td><b>${esc(m.name)}</b>${m.email ? `<br><span class="muted">${esc(m.email)}</span>` : ''}</td>
    ${cells}
    <td><b>${done}/4</b></td>
    <td><input class="link" readonly value="${esc(m.link)}" onclick="this.select()">
      <button class="btn" data-copy="${esc(m.link)}">Copy</button>
      <button class="btn" data-remove="${esc(m.id)}" data-name="${esc(m.name)}">Remove</button></td>
  </tr>`;
}

async function renderConnect() {
  const view = $('connectView');
  const r = await api('/api/v1/managers');
  if (!r.ok) {
    view.innerHTML = `<div class="notice bad">Could not load managers (HTTP ${r.status}). Check the X-API-Key field.</div>`;
    return;
  }
  const typed = $('newManagers') ? $('newManagers').value : '';
  view.innerHTML = `<div class="src-card">
      <h3>Add managers</h3>
      <p class="muted">One per line: <code>Name, email</code> (email optional). Each gets a link to a page where they
        connect Slack, Notion, Gmail and Jira themselves.</p>
      <textarea id="newManagers" rows="4" placeholder="Asha Rao, asha@company.com&#10;Vikram Shah"></textarea>
      <button class="btn primary" id="addManagers">Create links</button>
    </div>
    <div class="src-card managers">
      <h3>Managers <span class="status">${r.data.length}</span></h3>
      ${r.data.length ? `<table><thead><tr><th>Manager</th>${APPS.map(([, n]) => `<th>${n}</th>`).join('')}<th>Done</th><th>Link</th></tr></thead>
        <tbody>${r.data.map(managerRow).join('')}</tbody></table>` : '<p class="muted">No managers yet.</p>'}
    </div>`;
  $('newManagers').value = typed;
  $('addManagers').onclick = addManagers;
  view.querySelectorAll('[data-copy]').forEach((b) => { b.onclick = () => navigator.clipboard.writeText(b.dataset.copy).then(() => { b.textContent = 'Copied'; }); });
  view.querySelectorAll('[data-remove]').forEach((b) => {
    b.onclick = async () => {
      if (!confirm(`Remove ${b.dataset.name}? Their link stops working and their app tokens are deleted.`)) return;
      await api(`/api/v1/managers/${encodeURIComponent(b.dataset.remove)}`, 'DELETE');
      renderConnect();
    };
  });
}

async function addManagers() {
  const lines = $('newManagers').value.split('\n').map((l) => l.trim()).filter(Boolean);
  for (const line of lines) {
    const [name, email] = line.split(',').map((s) => s.trim());
    const r = await api('/api/v1/managers', 'POST', { name, email: email || null });
    if (!r.ok) { alert(`Could not add "${line}": HTTP ${r.status}`); return; }
  }
  $('newManagers').value = '';
  renderConnect();
}

function showConnect(on) {
  $('connectView').hidden = !on;
  // style, not `hidden`: their CSS display rules would override the attribute
  $('stepper').style.display = on ? 'none' : '';
  document.querySelector('.stage-row').style.display = on ? 'none' : '';
  $('connectBtn').textContent = on ? 'Pipeline' : 'Managers';
  if (on) renderConnect();
}

$('connectBtn').onclick = () => showConnect($('connectView').hidden);
// A manager may connect while this is open: refresh when the tab regains focus.
window.addEventListener('focus', () => { if (!$('connectView').hidden && !$('newManagers').value) renderConnect(); });
