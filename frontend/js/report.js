/* ============================================================
   EF Financial Portal — Report generation & history logic
   ============================================================ */
'use strict';

/* ================================================================
   GENERATE REPORT PAGE  (generate-report.html)
   ================================================================ */
let _reportState = {
  clientId: null,
  reportId:  null,
  client:    null,
  form:      null,          // from generate-report-form endpoint
  previous:  null,          // previous quarter values
  balances:  { sacs: {}, tcc: {} },
  validation: null,
  status:    null,          // 'draft' | 'completed'
};

const _debouncedSave = debounce(pushBalances, 800);

async function initReportPage() {
  _reportState.clientId = getParam('client_id') || sessionStorage.getItem('ef_cid');
  if (!_reportState.clientId) { toast.error('No client ID provided.'); return; }

  loadingOverlay.show('Loading report form…');
  try {
    // Load client
    _reportState.client = await api.getClient(_reportState.clientId);
    document.getElementById('client-name').textContent =
      `${_reportState.client.first_name} ${_reportState.client.last_name}`;

    // Determine quarter
    const { quarter, year } = getCurrentQuarter();
    document.getElementById('quarter-label').textContent = `Q${quarter} ${year}`;

    // Check for existing draft or create one
    const history = await api.getClientReports(_reportState.clientId, 1, 20);
    let draft = history.data.find(r => r.report_quarter === quarter && r.report_year === year && r.status === 'draft');
    let completed = history.data.find(r => r.report_quarter === quarter && r.report_year === year && r.status === 'completed');

    if (completed) {
      _reportState.reportId = completed.id;
      _reportState.status   = 'completed';
      showCompletedBanner(completed);
    } else if (draft) {
      _reportState.reportId = draft.id;
      _reportState.status   = 'draft';
    } else {
      const newDraft = await api.createDraft(_reportState.clientId, { report_quarter: quarter, report_year: year });
      _reportState.reportId = newDraft.id;
      _reportState.status   = 'draft';
    }

    // Load form definition and previous values in parallel
    [_reportState.form, _reportState.previous] = await Promise.all([
      api.getReportForm(_reportState.clientId, quarter, year),
      api.getPreviousValues(_reportState.clientId),
    ]);

    // Fetch current validation (contains the snapshot balances as field_statuses)
    _reportState.validation = await api.getValidation(_reportState.reportId);

    // Extract current balances from report
    extractCurrentBalances(_reportState.validation);

    // Render form
    renderSacsFields();
    renderTccFields();
    updateCalculations(_reportState.validation);
    updateCompletionStatus(_reportState.validation);

    // Enable/disable submit button
    syncActionButtons();
  } catch (err) {
    toast.error('Failed to load report: ' + err.message);
    document.getElementById('sacs-fields').innerHTML =
      `<div class="alert alert-error" style="justify-content:space-between;align-items:center;gap:var(--sp-4)">
        <span><strong>Could not load report</strong> — ${esc(err.message)}</span>
        <a href="index.html" class="btn btn-sm btn-secondary">Back to Clients</a>
      </div>`;
  } finally {
    loadingOverlay.hide();
  }
}

function extractCurrentBalances(validation) {
  // field_statuses keys tell us which fields exist; balances in snapshot come via form defaults
  const prevSacs = _reportState.previous?.sacs || {};
  const prevTcc  = _reportState.previous?.tcc  || {};

  // Use form fields to seed balances with their default values if not already set
  (_reportState.form?.sacs_fields || []).forEach(f => {
    if (_reportState.balances.sacs[f.field_id] === undefined) {
      _reportState.balances.sacs[f.field_id] = f.default_value !== null ? f.default_value : null;
    }
  });
  (_reportState.form?.tcc_fields || []).forEach(f => {
    if (_reportState.balances.tcc[f.field_id] === undefined) {
      _reportState.balances.tcc[f.field_id] = null;
    }
  });
}

function renderSacsFields() {
  const container = document.getElementById('sacs-fields');
  const fields    = _reportState.form?.sacs_fields || [];
  const prevSacs  = _reportState.previous?.sacs || {};

  container.innerHTML = fields.map(f => {
    const currentVal = _reportState.balances.sacs[f.field_id];
    const prevVal    = prevSacs[f.field_id] ?? f.last_known_value;
    const isDefault  = f.default_value !== null && f.default_value !== undefined;

    return renderReportField({
      fieldId:   f.field_id,
      section:   'sacs',
      label:     f.label,
      isRequired: f.is_required,
      currentVal,
      prevVal,
      isDefault,
      status:    _reportState.validation?.field_statuses?.[f.field_id],
    });
  }).join('');

  attachFieldListeners(container, 'sacs');
}

function renderTccFields() {
  const container = document.getElementById('tcc-fields');
  const fields    = _reportState.form?.tcc_fields || [];
  const prevTcc   = _reportState.previous?.tcc || {};

  // Group by section label via label text (accounts vs liabilities)
  const acctFields = fields.filter(f => f.field_id.startsWith('acc_'));
  const liabFields = fields.filter(f => f.field_id.startsWith('liab_'));

  let html = '';
  if (acctFields.length) {
    html += `<h3 style="font-size:var(--fs-sm);font-weight:700;color:var(--c-text-2);margin-bottom:var(--sp-3);text-transform:uppercase;letter-spacing:.5px">Investment Accounts</h3>`;
    html += acctFields.map(f => {
      const prevVal = prevTcc[f.field_id] ?? f.last_known_value;
      return renderReportField({
        fieldId: f.field_id, section: 'tcc',
        label: f.label, isRequired: f.is_required,
        currentVal: _reportState.balances.tcc[f.field_id],
        prevVal, isDefault: false,
        status: _reportState.validation?.field_statuses?.[f.field_id],
      });
    }).join('');
  }
  if (liabFields.length) {
    html += `<h3 style="font-size:var(--fs-sm);font-weight:700;color:var(--c-text-2);margin:var(--sp-5) 0 var(--sp-3);text-transform:uppercase;letter-spacing:.5px">Liabilities</h3>`;
    html += liabFields.map(f => {
      const prevVal = prevTcc[f.field_id] ?? f.last_known_value;
      return renderReportField({
        fieldId: f.field_id, section: 'tcc',
        label: f.label, isRequired: f.is_required,
        currentVal: _reportState.balances.tcc[f.field_id],
        prevVal, isDefault: false,
        status: _reportState.validation?.field_statuses?.[f.field_id],
      });
    }).join('');
  }
  if (!fields.length) {
    html = '<p style="color:var(--c-text-2);font-size:var(--fs-sm)">No accounts or liabilities found. Add them to the client profile first.</p>';
  }
  container.innerHTML = html;
  attachFieldListeners(container, 'tcc');
}

function renderReportField({ fieldId, section, label, isRequired, currentVal, prevVal, isDefault, status }) {
  const hasPrev    = prevVal != null && prevVal !== '';
  const isComplete = currentVal != null && currentVal !== '';
  const borderCls  = isComplete ? 'complete' : (isRequired ? 'required-missing' : '');
  const disabled   = _reportState.status === 'completed' ? 'disabled' : '';
  const inputVal   = currentVal != null ? parseFloat(currentVal).toFixed(2) : '';

  return `
    <div class="report-field ${borderCls}" data-field="${fieldId}" data-section="${section}">
      <div class="rf-label">
        <div class="rf-label-text">${esc(label)} ${isRequired ? '<span style="color:var(--c-error)">*</span>' : ''}</div>
        ${hasPrev ? `<div class="rf-label-hint">Last: ${formatCurrency(prevVal)}</div>` : ''}
      </div>
      <div class="rf-input-wrap currency-field">
        <span class="currency-prefix">$</span>
        <input class="input" type="number" min="0" step="0.01"
               value="${inputVal}" placeholder="0.00"
               data-field="${fieldId}" data-section="${section}" ${disabled}
               aria-label="${esc(label)}">
      </div>
      <div class="rf-actions">
        ${hasPrev && !disabled ? `<button class="btn btn-sm btn-ghost use-last-btn" data-prev="${prevVal}" data-field="${fieldId}" data-section="${section}" title="Use value from last quarter">Use Last</button>` : ''}
      </div>
      <div class="rf-status">${isComplete ? '<span style="color:var(--c-success)">&#10003;</span>' : (isRequired ? '<span style="color:var(--c-error)">!</span>' : '')}</div>
    </div>`;
}

function attachFieldListeners(container, section) {
  container.querySelectorAll(`input[data-section="${section}"]`).forEach(input => {
    input.addEventListener('input', () => {
      const fieldId = input.dataset.field;
      const val = input.value.trim();
      _reportState.balances[section][fieldId] = val !== '' ? val : null;
      updateFieldStatus(input, val !== '');
      _debouncedSave();
    });
  });
  container.querySelectorAll(`.use-last-btn[data-section="${section}"]`).forEach(btn => {
    btn.addEventListener('click', () => {
      const fieldId = btn.dataset.field;
      const prev    = btn.dataset.prev;
      const input   = container.querySelector(`input[data-field="${fieldId}"]`);
      if (input) {
        input.value = parseFloat(prev).toFixed(2);
        input.dispatchEvent(new Event('input'));
      }
    });
  });
}

function updateFieldStatus(input, filled) {
  const row = input.closest('.report-field');
  if (!row) return;
  const required = row.querySelector('span[style*="c-error"]');
  row.classList.toggle('complete', filled);
  row.classList.toggle('required-missing', !filled && !!required);
  const status = row.querySelector('.rf-status');
  if (status) {
    status.innerHTML = filled
      ? '<span style="color:var(--c-success)">&#10003;</span>'
      : (required ? '<span style="color:var(--c-error)">!</span>' : '');
  }
}

async function pushBalances() {
  if (_reportState.status === 'completed') return;
  try {
    const result = await api.updateBalances(_reportState.reportId, _reportState.balances);
    // Refresh validation quietly
    _reportState.validation = await api.getValidation(_reportState.reportId);
    updateCalculations(_reportState.validation);
    updateCompletionStatus(_reportState.validation);
    syncActionButtons();
  } catch (err) {
    // Swallow auto-save errors silently — don't spam toasts
    console.warn('Auto-save error:', err.message);
  }
}

function updateCalculations(v) {
  if (!v?.calculated_values) return;
  const cv = v.calculated_values;
  const vals = [
    ['Monthly Excess',              cv.excess,                    parseFloat(cv.excess) < 0],
    ['Private Reserve Target',      cv.private_reserve_target,    false],
    ['Client 1 Retirement Total',   cv.client1_retirement_total,  false],
    ['Client 2 Retirement Total',   cv.client2_retirement_total,  false],
    ['Non-Retirement Total',        cv.non_retirement_total,      false],
    ['Trust Total',                 cv.trust_total,               false],
    ['Grand Total Net Worth',       cv.grand_total_net_worth,     false],
    ['Liabilities Total',           cv.liabilities_total,         false],
    ['Net Worth − Liabilities',     cv.net_worth_minus_liabilities, parseFloat(cv.net_worth_minus_liabilities) < 0],
  ];
  const container = document.getElementById('calculations');
  if (!container) return;
  container.innerHTML = vals.map(([label, val, neg], i) => {
    const isTotal = i === 6;
    return `<div class="calc-row ${isTotal ? 'total' : ''} ${neg ? 'negative' : ''}">
      <span class="calc-label">${label}</span>
      <span class="calc-value">${formatCurrency(val)}</span>
    </div>`;
  }).join('');
}

function updateCompletionStatus(v) {
  const banner  = document.getElementById('completion-banner');
  const barFill = document.getElementById('completion-bar');
  if (!v || !banner) return;

  const total    = Object.keys(v.field_statuses).length;
  const complete = Object.values(v.field_statuses).filter(Boolean).length;
  const pct      = total > 0 ? Math.round((complete / total) * 100) : 0;

  banner.className = `completion-banner ${v.is_complete ? 'complete' : 'incomplete'}`;
  banner.innerHTML = `
    <div class="completion-fraction">${complete}/${total}</div>
    <div style="flex:1">
      <div style="font-weight:600;margin-bottom:var(--sp-2)">
        ${v.is_complete ? 'All fields complete — ready to submit!' : `${total - complete} required field(s) still needed`}
      </div>
      <div class="progress-bar"><div class="progress-fill ${v.is_complete ? 'complete' : ''}" style="width:${pct}%"></div></div>
    </div>
    <div>${pct}%</div>`;

  if (barFill) barFill.style.width = pct + '%';
}

function syncActionButtons() {
  const isComplete  = _reportState.validation?.is_complete;
  const isCompleted = _reportState.status === 'completed';

  const submitBtn  = document.getElementById('btn-submit');
  const sacsBtn    = document.getElementById('btn-sacs');
  const tccBtn     = document.getElementById('btn-tcc');
  const bothBtn    = document.getElementById('btn-both');

  if (submitBtn) submitBtn.disabled = !isComplete || isCompleted;
  if (sacsBtn)   sacsBtn.disabled = false; // allow preview even incomplete
  if (tccBtn)    tccBtn.disabled = false;
  if (bothBtn)   bothBtn.disabled = false;

  if (isCompleted) {
    submitBtn && (submitBtn.textContent = 'Submitted');
  }
}

function showCompletedBanner(report) {
  const el = document.getElementById('completed-notice');
  if (el) {
    el.hidden = false;
    el.innerHTML = `<div class="alert alert-success"><strong>This report has been submitted.</strong> Q${report.report_quarter} ${report.report_year} is finalized. Downloads are available below.</div>`;
  }
}

async function submitReport() {
  if (!_reportState.reportId) return;
  modal.show(
    'Submit Report',
    'Are you sure? Once submitted, the report cannot be edited. All values will be locked.',
    async () => {
      loadingOverlay.show('Submitting report…');
      try {
        await api.submitReport(_reportState.reportId);
        _reportState.status = 'completed';
        toast.success('Report submitted successfully!');
        // Refresh
        _reportState.validation = await api.getValidation(_reportState.reportId);
        updateCompletionStatus(_reportState.validation);
        syncActionButtons();
        showCompletedBanner({ report_quarter: _reportState.form?.suggested_quarter, report_year: _reportState.form?.suggested_year });
        // Re-render as read-only
        renderSacsFields();
        renderTccFields();
      } catch (err) {
        toast.error('Submit failed: ' + err.message);
      } finally {
        loadingOverlay.hide();
      }
    }, 'Submit', 'btn-success'
  );
}

async function downloadReport(type) {
  if (!_reportState.reportId) return;
  const labels = { sacs: 'SACS PDF', tcc: 'TCC PDF', both: 'ZIP archive' };
  loadingOverlay.show(`Generating ${labels[type] || 'PDF'}…`);
  try {
    const blob = await api.downloadReport(_reportState.reportId, type);
    const ext  = type === 'both' ? 'zip' : 'pdf';
    const fname = `EF_Report_${type.toUpperCase()}_Q${_reportState.form?.suggested_quarter}_${_reportState.form?.suggested_year}.${ext}`;
    downloadBlob(blob, fname);
    toast.success(`${labels[type]} downloaded.`);
  } catch (err) {
    if (err.status === 422) {
      toast.error('Some required fields are missing. Fill in all required SACS fields before downloading.');
    } else {
      toast.error('Download failed: ' + err.message);
    }
  } finally {
    loadingOverlay.hide();
  }
}

/* ================================================================
   REPORT HISTORY PAGE  (report-history.html)
   ================================================================ */
let _histPage = 1, _histPerPage = 10, _histClientId = null;

async function initHistoryPage() {
  _histClientId = getParam('client_id') || sessionStorage.getItem('ef_cid');
  if (!_histClientId) { toast.error('No client ID.'); return; }

  loadingOverlay.show('Loading history…');
  try {
    const client = await api.getClient(_histClientId);
    document.getElementById('client-name').textContent = `${client.first_name} ${client.last_name}`;
    document.title = `Report History — ${client.first_name} ${client.last_name} — EF Portal`;
    document.querySelectorAll('.breadcrumb-client').forEach(el => {
      el.textContent = `${client.first_name} ${client.last_name}`;
    });
  } catch {
    toast.warning('Could not load client details. Some labels may be missing.');
  }

  await loadHistory();
  loadingOverlay.hide();
}

async function loadHistory() {
  const container = document.getElementById('reports-table');
  container.innerHTML = '<div class="skeleton skeleton-row" style="height:200px;border-radius:12px"></div>';
  try {
    const data = await api.getClientReports(_histClientId, _histPage, _histPerPage);
    renderHistoryTable(data.data, data.meta);
  } catch (err) {
    container.innerHTML = `
      <div class="alert alert-error" style="justify-content:space-between;align-items:center;gap:var(--sp-4)">
        <span><strong>Failed to load report history</strong> — ${esc(err.message)}</span>
        <button class="btn btn-sm btn-secondary" onclick="loadHistory()">Retry</button>
      </div>`;
  }
}

function renderHistoryTable(reports, meta) {
  const container = document.getElementById('reports-table');
  if (!reports.length) {
    container.innerHTML = `
      <div class="card">
        <div class="empty-state">
          <div class="empty-icon">📋</div>
          <div class="empty-title">No reports yet</div>
          <div class="empty-desc">Generate the first quarterly report for this client.</div>
          <a href="generate-report.html?client_id=${_histClientId}" class="btn btn-primary">Generate Report</a>
        </div>
      </div>`;
    document.getElementById('pagination').innerHTML = '';
    return;
  }

  const rows = reports.map(r => `
    <tr>
      <td><strong>${formatQuarter(r.report_quarter, r.report_year)}</strong></td>
      <td>${formatDate(r.report_date)}</td>
      <td>${statusBadge(r.status)}</td>
      <td>${formatDate(r.created_at)}</td>
      <td>
        <div class="td-actions">
          <button class="btn btn-sm btn-primary" onclick="dlReport('${r.id}','sacs')">SACS PDF</button>
          <button class="btn btn-sm btn-primary" onclick="dlReport('${r.id}','tcc')">TCC PDF</button>
          <button class="btn btn-sm btn-secondary" onclick="dlReport('${r.id}','both')">ZIP Both</button>
          ${r.status === 'draft' ? `
            <a href="generate-report.html?client_id=${_histClientId}" class="btn btn-sm btn-ghost">Continue</a>
            <button class="btn btn-sm btn-ghost" style="color:var(--c-error)" onclick="confirmDeleteReport('${r.id}','${formatQuarter(r.report_quarter,r.report_year)}')">Delete</button>
          ` : ''}
        </div>
      </td>
    </tr>`).join('');

  container.innerHTML = `
    <div class="table-container">
      <table>
        <thead><tr>
          <th>Quarter</th><th>Report Date</th><th>Status</th><th>Created</th><th>Actions</th>
        </tr></thead>
        <tbody>${rows}</tbody>
      </table>
      <div class="pagination">
        <div class="pagination-info">Showing ${((_histPage-1)*_histPerPage)+1}–${Math.min(_histPage*_histPerPage, meta.total)} of ${meta.total} reports</div>
        <div class="pagination-controls">
          <button class="page-btn" onclick="changeHistPage(${_histPage-1})" ${!meta.has_previous?'disabled':''}>&laquo; Prev</button>
          <button class="page-btn active">${_histPage}</button>
          <button class="page-btn" onclick="changeHistPage(${_histPage+1})" ${!meta.has_next?'disabled':''}>Next &raquo;</button>
        </div>
      </div>
    </div>`;
}

function changeHistPage(p) { _histPage = p; loadHistory(); }

async function dlReport(reportId, type) {
  loadingOverlay.show('Preparing download…');
  try {
    const blob  = await api.downloadReport(reportId, type);
    const ext   = type === 'both' ? 'zip' : 'pdf';
    const fname = `EF_${type.toUpperCase()}_${reportId.slice(0,8)}.${ext}`;
    downloadBlob(blob, fname);
    toast.success('Download started.');
  } catch (err) {
    if (err.status === 422) toast.error('SACS data not complete enough to generate PDF.');
    else toast.error('Download failed: ' + err.message);
  } finally {
    loadingOverlay.hide();
  }
}

function confirmDeleteReport(id, label) {
  modal.show(
    'Delete Draft Report',
    `Delete the ${label} draft report? This cannot be undone.`,
    async () => {
      try {
        await api.deleteReport(id);
        toast.success('Draft report deleted.');
        loadHistory();
      } catch (err) {
        toast.error('Delete failed: ' + err.message);
      }
    }, 'Delete', 'btn-error'
  );
}

/* ── Init ── */
document.addEventListener('DOMContentLoaded', () => {
  if (document.getElementById('sacs-fields'))    initReportPage();
  if (document.getElementById('reports-table'))  initHistoryPage();
});
