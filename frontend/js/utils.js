/* ============================================================
   EF Financial Portal — Shared utilities
   ============================================================ */

'use strict';

/* ── Currency formatting ── */
const _CURRENCY_FMT = new Intl.NumberFormat('en-US', {
  style: 'currency', currency: 'USD', minimumFractionDigits: 2,
});
function formatCurrency(val) {
  if (val == null || val === '') return '$0.00';
  const n = typeof val === 'string' ? parseFloat(val) : +val;
  return isNaN(n) ? '$0.00' : _CURRENCY_FMT.format(n);
}
function formatPercent(val) {
  if (val == null || val === '') return '—';
  return parseFloat(val).toFixed(2) + '%';
}
function formatDate(str) {
  if (!str) return '—';
  const d = new Date(str + (str.includes('T') ? '' : 'T00:00:00'));
  return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
}
function formatQuarter(q, y) { return `Q${q} ${y}`; }

/* ── Age calculation ── */
function calculateAge(dob) {
  if (!dob) return null;
  const b = new Date(dob + 'T00:00:00'), t = new Date();
  let age = t.getFullYear() - b.getFullYear();
  const m = t.getMonth() - b.getMonth();
  if (m < 0 || (m === 0 && t.getDate() < b.getDate())) age--;
  return age >= 0 ? age : null;
}

/* ── Current financial quarter ── */
function getCurrentQuarter() {
  const d = new Date();
  return { quarter: Math.floor(d.getMonth() / 3) + 1, year: d.getFullYear() };
}

/* ── URL helpers ── */
function getParam(name) {
  return new URLSearchParams(window.location.search).get(name);
}
function navigate(href) { window.location.href = href; }
function openPage(href) { window.open(href, '_blank'); }

/* ── HTML escaping ── */
function esc(str) {
  const d = document.createElement('div');
  d.textContent = str ?? '';
  return d.innerHTML;
}

/* ── Debounce ── */
function debounce(fn, ms) {
  let t;
  return function (...a) { clearTimeout(t); t = setTimeout(() => fn.apply(this, a), ms); };
}

/* ── Status badge HTML ── */
function statusBadge(status) {
  const map = { draft: ['badge-warning', 'Draft'], completed: ['badge-success', 'Completed'] };
  const [cls, label] = map[status] || ['badge-neutral', status];
  return `<span class="badge ${cls}">${label}</span>`;
}

/* ── Download blob ── */
function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = filename;
  document.body.appendChild(a);
  a.click();
  setTimeout(() => { URL.revokeObjectURL(url); a.remove(); }, 100);
}

/* ── Loading overlay ── */
const loadingOverlay = {
  el: null,
  msgEl: null,
  init() {
    this.el = document.getElementById('loading-overlay');
    this.msgEl = document.querySelector('#loading-overlay .loading-msg');
  },
  show(msg = 'Loading…') {
    if (!this.el) this.init();
    if (this.msgEl) this.msgEl.textContent = msg;
    this.el?.classList.add('active');
  },
  hide() { this.el?.classList.remove('active'); },
};

/* ── Toast notifications ── */
const toast = {
  _container: null,
  _getContainer() {
    if (!this._container) {
      this._container = document.createElement('div');
      this._container.id = 'toast-container';
      document.body.appendChild(this._container);
    }
    return this._container;
  },
  show(message, type = 'info', duration = 5000) {
    const icons = { success: '✓', error: '✕', info: 'ℹ', warning: '⚠' };
    const el = document.createElement('div');
    el.className = `toast toast-${type}`;
    el.innerHTML = `
      <span class="toast-icon">${icons[type] || '•'}</span>
      <span class="toast-body">${esc(message)}</span>
      <button class="toast-close" aria-label="Close">&times;</button>
    `;
    el.querySelector('.toast-close').onclick = () => el.remove();
    this._getContainer().appendChild(el);
    setTimeout(() => el.remove(), duration);
  },
  success(msg) { this.show(msg, 'success'); },
  error(msg)   { this.show(msg, 'error', 7000); },
  info(msg)    { this.show(msg, 'info'); },
  warning(msg) { this.show(msg, 'warning'); },
};

/* ── Confirm modal ── */
const modal = {
  show(title, body, onConfirm, confirmLabel = 'Confirm', confirmClass = 'btn-primary') {
    let el = document.getElementById('confirm-modal');
    if (!el) {
      el = document.createElement('div');
      el.id = 'confirm-modal';
      el.className = 'modal-backdrop';
      el.innerHTML = `
        <div class="modal" role="dialog" aria-modal="true">
          <div class="modal-header">
            <h2 class="modal-title" id="modal-title"></h2>
            <button class="modal-close" aria-label="Close">&times;</button>
          </div>
          <div class="modal-body" id="modal-body"></div>
          <div class="modal-footer">
            <button class="btn btn-secondary" id="modal-cancel">Cancel</button>
            <button class="btn" id="modal-confirm"></button>
          </div>
        </div>`;
      document.body.appendChild(el);
      el.querySelector('.modal-close').onclick = () => modal.close();
      el.querySelector('#modal-cancel').onclick = () => modal.close();
      el.addEventListener('click', e => { if (e.target === el) modal.close(); });
    }
    el.querySelector('#modal-title').textContent = title;
    el.querySelector('#modal-body').textContent  = body;
    const btn = el.querySelector('#modal-confirm');
    btn.textContent  = confirmLabel;
    btn.className    = `btn ${confirmClass}`;
    btn.onclick = () => { modal.close(); onConfirm(); };
    el.classList.add('active');
  },
  close() { document.getElementById('confirm-modal')?.classList.remove('active'); },
};

/* ── Form validation helpers ── */
function markError(input, message) {
  input.classList.add('error');
  let errEl = input.parentElement.querySelector('.field-error');
  if (!errEl) {
    errEl = document.createElement('div');
    errEl.className = 'field-error';
    input.after(errEl);
  }
  errEl.textContent = message;
}
function clearError(input) {
  input.classList.remove('error');
  input.parentElement.querySelector('.field-error')?.remove();
}
function clearAllErrors(form) {
  form.querySelectorAll('.error').forEach(el => el.classList.remove('error'));
  form.querySelectorAll('.field-error').forEach(el => el.remove());
}
function showFormErrors(errors) {
  // errors: array of {field, message} or a single message string
  if (typeof errors === 'string') { toast.error(errors); return; }
  if (Array.isArray(errors)) {
    errors.forEach(e => toast.error(e.msg || e.message || JSON.stringify(e)));
  }
}
