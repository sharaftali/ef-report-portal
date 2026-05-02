/* ============================================================
   EF Financial Portal — API service layer
   ============================================================ */

'use strict';

const API_BASE = (window.API_URL || localStorage.getItem('ef_api_url') || 'http://localhost:8000').replace(/\/$/, '');
const TIMEOUT  = 30_000;

class ApiError extends Error {
  constructor(status, detail) {
    const msg = Array.isArray(detail)
      ? detail.map(e => e.msg || e.message || JSON.stringify(e)).join(' | ')
      : (typeof detail === 'object' ? (detail.message || JSON.stringify(detail)) : String(detail || 'Request failed'));
    super(msg);
    this.status = status;
    this.name   = 'ApiError';
    this.raw    = detail;
  }
}

async function _fetch(path, opts = {}) {
  const ctrl  = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), TIMEOUT);
  const url   = `${API_BASE}${path}`;

  try {
    const res = await fetch(url, {
      headers: { 'Content-Type': 'application/json' },
      ...opts,
      signal: ctrl.signal,
    });
    clearTimeout(timer);

    if (res.status === 204) return null;

    const ct = res.headers.get('Content-Type') || '';
    if (!res.ok) {
      let detail = 'Request failed';
      try {
        const body = await res.json();
        detail = body.detail ?? body.message ?? body;
      } catch {}
      throw new ApiError(res.status, detail);
    }

    if (ct.includes('application/pdf') || ct.includes('application/zip') || ct.includes('octet-stream')) {
      return res.blob();
    }
    return res.json();
  } catch (err) {
    clearTimeout(timer);
    if (err.name === 'AbortError') throw new ApiError(408, 'Request timed out (30s)');
    throw err;
  }
}

function _qs(params) {
  const q = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => { if (v != null && v !== '') q.set(k, v); });
  return q.toString() ? '?' + q.toString() : '';
}

const api = {
  /* ── Clients ── */
  getClients:    (page = 1, perPage = 10, search = '') =>
    _fetch(`/api/clients${_qs({ page, per_page: perPage, search })}`),
  getClient:     id => _fetch(`/api/clients/${id}`),
  createClient:  data => _fetch('/api/clients', { method: 'POST', body: JSON.stringify(data) }),
  updateClient:  (id, data) => _fetch(`/api/clients/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
  deleteClient:  id => _fetch(`/api/clients/${id}`, { method: 'DELETE' }),

  /* ── Accounts ── */
  getClientAccounts: cid => _fetch(`/api/clients/${cid}/accounts`),
  addAccount:    (cid, data) => _fetch(`/api/clients/${cid}/accounts`, { method: 'POST', body: JSON.stringify(data) }),
  deleteAccount: id => _fetch(`/api/accounts/${id}`, { method: 'DELETE' }),

  /* ── Liabilities ── */
  addLiability:    (cid, data) => _fetch(`/api/clients/${cid}/liabilities`, { method: 'POST', body: JSON.stringify(data) }),
  deleteLiability: id => _fetch(`/api/liabilities/${id}`, { method: 'DELETE' }),

  /* ── Reports ── */
  getClientReports: (cid, page = 1, perPage = 10) =>
    _fetch(`/api/clients/${cid}/reports${_qs({ page, per_page: perPage })}`),
  createDraft: (cid, data) =>
    _fetch(`/api/clients/${cid}/quarterly-reports`, { method: 'POST', body: JSON.stringify(data) }),
  getReportForm: (cid, quarter, year) =>
    _fetch(`/api/clients/${cid}/generate-report-form${_qs({ report_quarter: quarter, report_year: year })}`),
  getPreviousValues: cid => _fetch(`/api/clients/${cid}/previous-quarter-values`),
  updateBalances: (rid, data) =>
    _fetch(`/api/quarterly-reports/${rid}/balances`, { method: 'PUT', body: JSON.stringify(data) }),
  getValidation:  rid => _fetch(`/api/quarterly-reports/${rid}/validation-status`),
  submitReport:   rid => _fetch(`/api/quarterly-reports/${rid}/submit`, { method: 'POST' }),
  deleteReport:   rid => _fetch(`/api/quarterly-reports/${rid}`, { method: 'DELETE' }),

  /* ── Downloads (returns Blob) ── */
  downloadReport: (rid, type) => _fetch(`/api/quarterly-reports/${rid}/download${_qs({ report_type: type })}`),

  /* ── Health ── */
  health: () => _fetch('/health'),
};

/* Expose classes for error handling in page scripts */
window.api     = api;
window.ApiError = ApiError;
