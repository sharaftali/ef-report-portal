/* ============================================================
   EF Financial Portal — Client list & form logic
   ============================================================ */
'use strict';

/* ── Constants ── */
const ACCOUNT_CATEGORY_TYPES = {
  retirement:     ['IRA', 'Roth IRA', '401K', 'pension'],
  non_retirement: ['brokerage', 'joint'],
  trust:          ['trust'],
};
const CATEGORY_LABELS = {
  retirement: 'Retirement', non_retirement: 'Non-Retirement', trust: 'Trust',
};
const LIABILITY_TYPES = ['mortgage', 'auto_loan', 'personal_loan', 'credit_card', 'other'];
const BELONGS_TO = ['client1', 'client2', 'joint'];

/* ================================================================
   CLIENT LIST PAGE  (index.html)
   ================================================================ */

let _page = 1, _search = '', _perPage = 10;

async function initClientList() {
  const searchInput = document.getElementById('search');
  if (!searchInput) return;

  searchInput.addEventListener('input', debounce(e => {
    _search = e.target.value.trim();
    _page = 1;
    loadClients();
  }, 400));

  await loadClients();
}

async function loadClients() {
  const container = document.getElementById('client-table-container');
  container.innerHTML = '<div class="skeleton skeleton-row" style="height:280px;border-radius:12px"></div>';

  try {
    const data = await api.getClients(_page, _perPage, _search);
    renderClientTable(data.data, data.meta);
  } catch (err) {
    container.innerHTML = `
      <div class="alert alert-error" style="justify-content:space-between;align-items:center;gap:var(--sp-4)">
        <span><strong>Failed to load clients</strong> — ${esc(err.message)}</span>
        <button class="btn btn-sm btn-secondary" onclick="loadClients()">Retry</button>
      </div>`;
  }
}

function renderClientTable(clients, meta) {
  const container = document.getElementById('client-table-container');

  if (!clients.length) {
    container.innerHTML = `
      <div class="table-container">
        <div class="empty-state">
          <div class="empty-icon">👤</div>
          <div class="empty-title">No clients found</div>
          <div class="empty-desc">${_search ? 'Try a different search term.' : 'Get started by adding your first client.'}</div>
          ${!_search ? '<a href="add-client.html" class="btn btn-primary">+ Add Client</a>' : ''}
        </div>
      </div>`;
    return;
  }

  const rows = clients.map(c => `
    <tr>
      <td>
        <div style="font-weight:600">${esc(c.first_name)} ${esc(c.last_name)}</div>
        <div style="font-size:var(--fs-xs);color:var(--c-text-2)">Age ${c.age}${c.is_married ? ' · Married' : ''}</div>
      </td>
      <td>${formatCurrency(c.monthly_salary)}</td>
      <td>${c.last_report_date ? formatDate(c.last_report_date) : '<span class="badge badge-neutral">No reports</span>'}</td>
      <td>
        <div class="td-actions">
          <a href="generate-report.html?client_id=${c.id}" onclick="sessionStorage.setItem('ef_cid','${c.id}')" class="btn btn-sm btn-primary">Generate Report</a>
          <a href="edit-client.html?id=${c.id}" onclick="sessionStorage.setItem('ef_edit_id','${c.id}')" class="btn btn-sm btn-secondary">Edit</a>
          <a href="report-history.html?client_id=${c.id}" onclick="sessionStorage.setItem('ef_cid','${c.id}')" class="btn btn-sm btn-ghost">History</a>
          <button class="btn btn-sm btn-ghost" style="color:var(--c-error)"
                  onclick="confirmDeleteClient('${c.id}','${esc(c.first_name)} ${esc(c.last_name)}')">Delete</button>
        </div>
      </td>
    </tr>`).join('');

  container.innerHTML = `
    <div class="table-container">
      <table>
        <thead><tr>
          <th>Client</th><th>Monthly Income</th><th>Last Report</th><th>Actions</th>
        </tr></thead>
        <tbody>${rows}</tbody>
      </table>
    </div>
    <div class="pagination">
      <div class="pagination-info">Showing ${((_page-1)*_perPage)+1}–${Math.min(_page*_perPage, meta.total)} of ${meta.total} clients</div>
      <div class="pagination-controls">
        <button class="page-btn" onclick="changePage(${_page-1})" ${!meta.has_previous ? 'disabled' : ''}>&laquo; Prev</button>
        <button class="page-btn active">${_page}</button>
        <button class="page-btn" onclick="changePage(${_page+1})" ${!meta.has_next ? 'disabled' : ''}>Next &raquo;</button>
      </div>
    </div>`;
}

function changePage(p) { _page = p; loadClients(); }

function confirmDeleteClient(id, name) {
  modal.show(
    'Delete Client',
    `Are you sure you want to delete ${name}? This will also delete all their reports and accounts. This cannot be undone.`,
    async () => {
      try {
        loadingOverlay.show('Deleting…');
        await api.deleteClient(id);
        toast.success(`${name} has been deleted.`);
        loadClients();
      } catch (err) {
        toast.error('Delete failed: ' + err.message);
      } finally {
        loadingOverlay.hide();
      }
    },
    'Delete', 'btn-error'
  );
}

/* ================================================================
   CLIENT FORM PAGE  (client-form.html)
   ================================================================ */

let _editId = null;
let _accounts = [];     // { id?, category, type, name, balance, last_four, cash_balance, belongs_to }
let _liabilities = [];  // { id?, type, balance, interest_rate, institution }
let _removedAccountIds = [];
let _removedLiabilityIds = [];

function _attachFormListeners() {
  document.getElementById('is_married').addEventListener('change', toggleSpouseSection);
  document.getElementById('dob').addEventListener('change', updateAgeDisplay);
  document.getElementById('spouse_dob')?.addEventListener('change', updateSpouseAge);
  document.getElementById('accounts-list').addEventListener('change', e => {
    if (e.target.matches('select[name="category"]')) syncAccountTypes(e.target);
  });
}

async function initAddClientForm() {
  _editId = null;
  sessionStorage.removeItem('ef_edit_id');
  document.querySelectorAll('.form-title').forEach(el => { el.textContent = 'New Client'; });
  document.title = 'New Client — EF Portal';
  _attachFormListeners();
  renderAccountsList();
  renderLiabilitiesList();
}

async function initEditClientForm() {
  _editId = getParam('id') || sessionStorage.getItem('ef_edit_id');

  document.querySelectorAll('.form-title').forEach(el => { el.textContent = 'Edit Client'; });
  document.title = 'Edit Client — EF Portal';
  _attachFormListeners();

  if (!_editId) {
    toast.error('No client ID found — please return to the client list and click Edit again.');
    renderAccountsList();
    renderLiabilitiesList();
    return;
  }

  await loadClientForEdit(_editId);
}

async function initClientForm() {
  _editId = getParam('id');
  document.querySelectorAll('#form-title, .form-title').forEach(el => { el.textContent = _editId ? 'Edit Client' : 'New Client'; });
  document.title = (_editId ? 'Edit Client' : 'New Client') + ' — EF Portal';
  _attachFormListeners();
  if (_editId) {
    await loadClientForEdit(_editId);
  } else {
    renderAccountsList();
    renderLiabilitiesList();
  }
}

async function loadClientForEdit(id) {
  loadingOverlay.show('Loading client…');
  try {
    const client = await api.getClient(id);
    populateForm(client);
    _accounts = (client.accounts_by_category?.retirement || [])
      .concat(client.accounts_by_category?.non_retirement || [])
      .concat(client.accounts_by_category?.trust || [])
      .map(a => ({
        id: a.id, category: a.account_category, type: a.account_type,
        name: a.account_name, balance: a.balance,
        last_four: a.last_four || '', cash_balance: a.cash_balance || '',
        belongs_to: a.belongs_to_client,
      }));
    _liabilities = (client.liabilities || []).map(l => ({
      id: l.id, type: l.liability_type, balance: l.balance,
      interest_rate: l.interest_rate || '', institution: l.institution || '',
    }));
    renderAccountsList();
    renderLiabilitiesList();
  } catch (err) {
    toast.error('Failed to load client: ' + err.message);
  } finally {
    loadingOverlay.hide();
  }
}

function populateForm(c) {
  const set = (id, val) => { const el = document.getElementById(id); if (el) el.value = val ?? ''; };
  set('first_name', c.first_name); set('last_name', c.last_name);
  set('dob', c.dob); set('ssn_last4', c.ssn_last4);
  set('monthly_salary', c.monthly_salary);
  set('monthly_expense_budget', c.monthly_expense_budget);
  set('private_reserve_target', c.private_reserve_target || '');
  document.getElementById('is_married').checked = c.is_married;
  toggleSpouseSection();
  if (c.is_married) {
    set('spouse_first_name', c.spouse_first_name);
    set('spouse_last_name', c.spouse_last_name);
    set('spouse_dob', c.spouse_dob);
  }
  updateAgeDisplay();
  updateSpouseAge();
}

function toggleSpouseSection() {
  const married = document.getElementById('is_married').checked;
  document.getElementById('spouse-section').hidden = !married;
}

function updateAgeDisplay() {
  const dob = document.getElementById('dob').value;
  const age = calculateAge(dob);
  const el  = document.getElementById('age-display');
  if (el) el.textContent = age != null ? `Age: ${age}` : '';
}
function updateSpouseAge() {
  const dob = document.getElementById('spouse_dob')?.value;
  const age = calculateAge(dob);
  const el  = document.getElementById('spouse-age-display');
  if (el) el.textContent = age != null ? `Age: ${age}` : '';
}

/* ── Account list rendering ── */
function addAccount() {
  _accounts.push({ category: 'retirement', type: 'IRA', name: '', balance: '', last_four: '', cash_balance: '', belongs_to: 'client1' });
  renderAccountsList();
}
function removeAccount(idx) {
  const a = _accounts[idx];
  if (a?.id) _removedAccountIds.push(a.id);
  _accounts.splice(idx, 1);
  renderAccountsList();
}
function syncAccountTypes(catSelect) {
  const item = catSelect.closest('.dynamic-item');
  const typeSelect = item.querySelector('select[name="type"]');
  const cat = catSelect.value;
  const types = ACCOUNT_CATEGORY_TYPES[cat] || [];
  typeSelect.innerHTML = types.map(t => `<option value="${t}">${t}</option>`).join('');
}

function renderAccountsList() {
  const list = document.getElementById('accounts-list');
  if (!_accounts.length) {
    list.innerHTML = '<p style="color:var(--c-text-2);font-size:var(--fs-sm);padding:var(--sp-2) 0">No accounts added yet.</p>';
    return;
  }
  list.innerHTML = _accounts.map((a, i) => {
    const types = ACCOUNT_CATEGORY_TYPES[a.category] || [];
    return `
    <div class="dynamic-item">
      <div class="dynamic-item-header">
        <span class="dynamic-item-title">Account ${i + 1}</span>
        <button type="button" class="dynamic-item-remove" onclick="removeAccount(${i})" aria-label="Remove account">&times;</button>
      </div>
      <div class="field-row cols-2">
        <div class="field">
          <label class="field-label">Category <span class="required">*</span></label>
          <select class="input" name="category" onchange="syncAccountTypesOnChange(this,${i})" required>
            ${Object.keys(ACCOUNT_CATEGORY_TYPES).map(c => `<option value="${c}" ${a.category===c?'selected':''}>${CATEGORY_LABELS[c]}</option>`).join('')}
          </select>
        </div>
        <div class="field">
          <label class="field-label">Account Type <span class="required">*</span></label>
          <select class="input" name="type" required>
            ${types.map(t => `<option value="${t}" ${a.type===t?'selected':''}>${t}</option>`).join('')}
          </select>
        </div>
        <div class="field">
          <label class="field-label">Account Name <span class="required">*</span></label>
          <input class="input" name="name" type="text" value="${esc(a.name)}" placeholder="e.g. Alice IRA" required>
        </div>
        <div class="field">
          <label class="field-label">Belongs To <span class="required">*</span></label>
          <select class="input" name="belongs_to" required>
            ${BELONGS_TO.map(b => `<option value="${b}" ${a.belongs_to===b?'selected':''}>${b}</option>`).join('')}
          </select>
        </div>
        <div class="field">
          <label class="field-label">Current Balance</label>
          <div class="currency-field"><span class="currency-prefix">$</span>
          <input class="input" name="balance" type="number" min="0" step="0.01" value="${a.balance}" placeholder="0.00"></div>
        </div>
        <div class="field">
          <label class="field-label">Cash Balance <span style="font-size:var(--fs-xs);color:var(--c-text-2)">(shows inner circle)</span></label>
          <div class="currency-field"><span class="currency-prefix">$</span>
          <input class="input" name="cash_balance" type="number" min="0" step="0.01" value="${a.cash_balance || ''}" placeholder="0.00 (optional)"></div>
        </div>
        <div class="field">
          <label class="field-label">Last 4 Digits</label>
          <input class="input" name="last_four" type="text" maxlength="4" pattern="\\d{4}" value="${esc(a.last_four)}" placeholder="1234">
        </div>
      </div>
    </div>`;
  }).join('');
}

function syncAccountTypesOnChange(sel, idx) {
  const cat = sel.value;
  _accounts[idx].category = cat;
  _accounts[idx].type = ACCOUNT_CATEGORY_TYPES[cat]?.[0] || '';
  renderAccountsList();
}

/* ── Liability list rendering ── */
function addLiability() {
  _liabilities.push({ type: 'mortgage', balance: '', interest_rate: '', institution: '' });
  renderLiabilitiesList();
}
function removeLiability(idx) {
  const l = _liabilities[idx];
  if (l?.id) _removedLiabilityIds.push(l.id);
  _liabilities.splice(idx, 1);
  renderLiabilitiesList();
}
function renderLiabilitiesList() {
  const list = document.getElementById('liabilities-list');
  if (!_liabilities.length) {
    list.innerHTML = '<p style="color:var(--c-text-2);font-size:var(--fs-sm);padding:var(--sp-2) 0">No liabilities added yet.</p>';
    return;
  }
  list.innerHTML = _liabilities.map((l, i) => `
    <div class="dynamic-item">
      <div class="dynamic-item-header">
        <span class="dynamic-item-title">Liability ${i + 1}</span>
        <button type="button" class="dynamic-item-remove" onclick="removeLiability(${i})" aria-label="Remove">&times;</button>
      </div>
      <div class="field-row cols-2">
        <div class="field">
          <label class="field-label">Type <span class="required">*</span></label>
          <select class="input" name="liab_type" required>
            ${LIABILITY_TYPES.map(t => `<option value="${t}" ${l.type===t?'selected':''}>${t.replace(/_/g,' ')}</option>`).join('')}
          </select>
        </div>
        <div class="field">
          <label class="field-label">Institution</label>
          <input class="input" name="institution" type="text" value="${esc(l.institution)}" placeholder="Lender name">
        </div>
        <div class="field">
          <label class="field-label">Balance <span class="required">*</span></label>
          <div class="currency-field"><span class="currency-prefix">$</span>
          <input class="input" name="liab_balance" type="number" min="0.01" step="0.01" value="${l.balance}" required></div>
        </div>
        <div class="field">
          <label class="field-label">Interest Rate (%)</label>
          <input class="input" name="interest_rate" type="number" min="0" max="100" step="0.01" value="${l.interest_rate}" placeholder="4.25">
        </div>
      </div>
    </div>`).join('');
}

/* ── Collect form data ── */
function collectFormData() {
  const v = id => document.getElementById(id)?.value?.trim() || null;
  const n = id => parseFloat(document.getElementById(id)?.value) || null;
  const married = document.getElementById('is_married').checked;

  const payload = {
    first_name: v('first_name'), last_name: v('last_name'),
    dob: v('dob'), ssn_last4: v('ssn_last4'),
    is_married: married,
    monthly_salary: n('monthly_salary'),
    monthly_expense_budget: n('monthly_expense_budget'),
    private_reserve_target: n('private_reserve_target') || null,
  };
  if (married) {
    payload.spouse_first_name = v('spouse_first_name');
    payload.spouse_last_name  = v('spouse_last_name');
    payload.spouse_dob        = v('spouse_dob') || null;
  }
  return payload;
}

function collectAccounts() {
  const items = document.querySelectorAll('#accounts-list .dynamic-item');
  return Array.from(items).map(item => ({
    account_category: item.querySelector('[name=category]').value,
    account_type:     item.querySelector('[name=type]').value,
    account_name:     item.querySelector('[name=name]').value.trim(),
    belongs_to_client:item.querySelector('[name=belongs_to]').value,
    balance:          parseFloat(item.querySelector('[name=balance]').value) || 0,
    last_four:        item.querySelector('[name=last_four]').value.trim() || null,
    cash_balance:     parseFloat(item.querySelector('[name=cash_balance]')?.value) || null,
  }));
}

function collectLiabilities() {
  const items = document.querySelectorAll('#liabilities-list .dynamic-item');
  return Array.from(items).map(item => ({
    liability_type: item.querySelector('[name=liab_type]').value,
    institution:    item.querySelector('[name=institution]').value.trim() || null,
    balance:        parseFloat(item.querySelector('[name=liab_balance]').value) || 0,
    interest_rate:  parseFloat(item.querySelector('[name=interest_rate]').value) || null,
  }));
}

/* ── Form validation ── */
function validateClientForm() {
  let ok = true;
  const require = (id, msg) => {
    const el = document.getElementById(id);
    if (!el) return;
    if (!el.value?.trim()) { markError(el, msg); ok = false; }
    else clearError(el);
  };
  require('first_name', 'First name is required');
  require('last_name',  'Last name is required');
  require('dob',        'Date of birth is required');
  require('ssn_last4',  'SSN last 4 digits required');

  const ssn = document.getElementById('ssn_last4');
  if (ssn?.value && !/^\d{4}$/.test(ssn.value)) { markError(ssn, 'Must be exactly 4 digits'); ok = false; }

  const salary = document.getElementById('monthly_salary');
  if (!salary?.value || parseFloat(salary.value) <= 0) { markError(salary, 'Must be greater than 0'); ok = false; }
  else clearError(salary);

  const budget = document.getElementById('monthly_expense_budget');
  if (!budget?.value || parseFloat(budget.value) <= 0) { markError(budget, 'Must be greater than 0'); ok = false; }
  else clearError(budget);

  if (document.getElementById('is_married').checked) {
    require('spouse_first_name', 'Spouse first name required');
    require('spouse_last_name',  'Spouse last name required');
  }
  return ok;
}

/* ── Save ── */
async function saveClient(goToReport = false) {
  if (!validateClientForm()) { toast.error('Please fix the form errors above.'); return; }

  loadingOverlay.show(_editId ? 'Updating client…' : 'Creating client…');
  try {
    const payload = collectFormData();
    let clientId;

    if (_editId) {
      console.log('PUT /api/clients/' + _editId, payload);

      // Update core fields
      const updated = await api.updateClient(_editId, payload);
      clientId = _editId;
      console.log('Update response:', updated);

      // Remove deleted accounts/liabilities
      let deletionFailed = false;
      for (const id of _removedAccountIds)  { try { await api.deleteAccount(id);   } catch { deletionFailed = true; } }
      for (const id of _removedLiabilityIds){ try { await api.deleteLiability(id); } catch { deletionFailed = true; } }
      if (deletionFailed) toast.warning('Client saved, but some removed items could not be deleted. Please try again.');

      // Add new accounts (those without an id)
      const newAccounts = collectAccounts().filter((_, i) => !_accounts[i]?.id);
      for (const a of newAccounts) { await api.addAccount(clientId, a); }

      // Add new liabilities
      const newLiabs = collectLiabilities().filter((_, i) => !_liabilities[i]?.id);
      for (const l of newLiabs) { await api.addLiability(clientId, l); }

      _removedAccountIds = [];
      _removedLiabilityIds = [];
      toast.success('Client updated successfully.');

      if (goToReport) {
        sessionStorage.setItem('ef_cid', clientId);
        navigate(`generate-report.html?client_id=${clientId}`);
      } else {
        // Reload the form in-place with the latest saved data
        await loadClientForEdit(clientId);
      }
    } else {
      payload.accounts    = collectAccounts();
      payload.liabilities = collectLiabilities();
      console.log('POST /api/clients', payload);
      const result = await api.createClient(payload);
      clientId = result.id;
      console.log('Create response:', result);
      toast.success('Client created successfully.');

      if (goToReport) {
        sessionStorage.setItem('ef_cid', clientId);
        navigate(`generate-report.html?client_id=${clientId}`);
      } else {
        navigate('index.html');
      }
    }
  } catch (err) {
    if (err.raw && Array.isArray(err.raw)) showFormErrors(err.raw);
    else toast.error(err.message);
  } finally {
    loadingOverlay.hide();
  }
}

function saveAndGenerate() { saveClient(true); }

/* ── Init on DOMContentLoaded ── */
document.addEventListener('DOMContentLoaded', () => {
  if (document.getElementById('client-table-container')) initClientList();
  if (document.getElementById('add-client-form'))        initAddClientForm();
  if (document.getElementById('edit-client-form'))       initEditClientForm();
  if (document.getElementById('client-form'))            initClientForm();
});
