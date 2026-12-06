/* Ledgerline: live reviewer screens for the Intake API.
   renderVals() adapts GET /api/batches/{id}/state to the view model the template binds to.
   Every decision is a review event that the server validates and records; this file never
   confirms a match, approves a record, picks a date or changes a value on its own. */
const Component = (() => {
  'use strict';

  const REVIEWER_KEY = 'intake.reviewer';
  const CLIENT_HEADER = 'X-Intake-Client';
  const BUSY = new Set(['queued', 'processing']);
  const OPEN_LINK = new Set(['proposed', 'ambiguous']);
  const TEA_REASONS = ['Read from a clearer copy', 'Confirmed with the client', 'Other'];
  /** Coded values: no free-text correction is offered for these. */
  const NO_HAND_EDIT = new Set(['payment_state', 'payment_method', 'card_last4', 'document_type', 'direction']);
  const AMOUNT_PRIMARY = ['total', 'amount', 'amount_due', 'amount_paid'];
  const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const MAX_TEXT_CHARS = 60000;
  const DEFER_KEY = 'intake.later.';

  // ------------------------------------------------------------------ formatting

  const f2 = (n) => Math.abs(n).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const usd = (n) => (n < 0 ? '−' : '') + '$' + f2(n);
  const SYM = { USD: '$', EUR: '€', GBP: '£', JPY: '¥', INR: '₹', CAD: 'CA$', AUD: 'A$', NZD: 'NZ$' };
  const num = (v) => {
    if (v == null || v === '') return null;
    const n = Number(v);
    return Number.isFinite(n) ? n : null;
  };
  const cents = (v) => {
    const n = num(v);
    return n == null ? null : Math.round(n * 100);
  };
  /** Amount with its currency. With no known currency the bare number is shown, never a guessed symbol. */
  function money(v, cur) {
    const n = num(v);
    if (n == null) return '—';
    const code = String(cur || '').toUpperCase();
    if (code === 'USD') return usd(n);
    const sign = n < 0 ? '−' : '';
    if (!code) return sign + f2(n);
    return sign + (SYM[code] || code + ' ') + f2(n);
  }
  const plainSigned = (v) => {
    const n = num(v);
    return n == null ? '—' : (n < 0 ? '−' : '') + f2(n);
  };
  const plural = (n, one, many) => n + ' ' + (n === 1 ? one : many || one + 's');
  const cap = (t) => (t ? t.charAt(0).toUpperCase() + t.slice(1) : '');
  const clamp = (n, lo, hi) => Math.min(hi, Math.max(lo, n));
  const enc = encodeURIComponent;
  const bu = (id, suffix) => '/api/batches/' + enc(id) + (suffix || '');

  function parseIso(v) {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(v || ''));
    return m ? { y: +m[1], m: +m[2], d: +m[3] } : null;
  }
  function dShort(v) {
    const p = parseIso(v);
    return p ? MON[p.m - 1] + ' ' + String(p.d).padStart(2, '0') : v ? String(v) : '—';
  }
  function dLong(v) {
    const p = parseIso(v);
    return p ? MON[p.m - 1] + ' ' + p.d + ', ' + p.y : v ? String(v) : '—';
  }
  function dayNo(v) {
    const p = parseIso(v);
    return p ? Math.round(Date.UTC(p.y, p.m - 1, p.d) / 864e5) : null;
  }
  function when(iso) {
    const t = new Date(iso);
    if (isNaN(t.getTime())) return '';
    const time = t.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' });
    if (t.toDateString() === new Date().toDateString()) return 'Today, ' + time;
    return t.toLocaleDateString('en-US', { month: 'short', day: 'numeric' }) + ', ' + time;
  }
  function humanize(s) {
    const t = String(s || '').replace(/_/g, ' ').trim();
    return t ? t[0].toUpperCase() + t.slice(1) : '';
  }
  function initials(name) {
    const parts = String(name || '').replace(/\([^)]*\)/g, ' ').replace(/[^\p{L}\s]/gu, ' ').trim().split(/\s+/).filter(Boolean);
    if (!parts.length) return '?';
    return ((parts[0][0] || '') + (parts.length > 1 ? parts[parts.length - 1][0] : '')).toUpperCase();
  }

  // ------------------------------------------------------------------ vocabulary

  const KIND = {
    observed: ['Read from document', 'k-o'],
    derived: ['Calculated', 'k-d'],
    ambiguous: ['Two readings', 'k-a'],
    unreadable: ['Unreadable', 'k-u'],
    absent: ['Not on document', 'k-n'],
    unknown: ['Unclear', 'k-u'],
    assumed: ['Declared', 'k-s'],
    declared: ['Declared', 'k-s'],
    human_corrected: ['Corrected by you', 'k-c'],
    corrected: ['Corrected by you', 'k-c'],
    inherited: ['From statement', 'k-i'],
    unresolved: ['Withdrawn', 'k-n'],
  };
  const VC = {
    derived: 'v-d', ambiguous: 'v-a', unreadable: 'v-u', unknown: 'v-u', assumed: 'v-s', declared: 'v-s',
    human_corrected: 'v-c', corrected: 'v-c', absent: 'v-n', unresolved: 'v-n',
  };
  const LABELS = {
    merchant: 'Merchant', document_date: 'Date', document_ref: 'Reference', subtotal: 'Subtotal', total: 'Total',
    currency: 'Currency', amount_paid: 'Paid', amount_due: 'Amount due', payment_state: 'Payment',
    payment_method: 'Payment method', card_last4: 'Card', tendered: 'Cash given', change: 'Change', payer: 'Payer',
    bill_to: 'Billed to', balance_after: 'Balance after', reference: 'Reference', account_id: 'Account', account_owner: 'Account holder', posting_date: 'Posted', transaction_date: 'Transaction date', description: 'Description',
    amount: 'Amount', balance: 'Balance', due_date: 'Due date', terms: 'Terms', quantity: 'Quantity',
    unit_price: 'Unit price',
  };
  const PAYMENT = { paid: 'Paid', partially_paid: 'Partly paid', unpaid: 'Unpaid', unknown: 'Unknown' };
  const FLAG_TEXT = {
    CHECK_FAILED: 'An arithmetic or consistency check failed.',
    REQUIRED_ABSENT: 'A required field is not on the document.',
    REQUIRED_UNREADABLE: 'A required field is on the document but couldn’t be read.',
    REQUIRED_UNKNOWN: 'It isn’t clear whether a required field is on the document.',
    REQUIRED_AMBIGUOUS: 'A required field reads more than one way.',
    REQUIRED_NORMALIZATION_FAILED: 'A required field was read but couldn’t be turned into a value.',
    DERIVED_TOTAL: 'The total was calculated from other printed amounts, not read.',
    INCOMPLETE_RECORD_LIST: 'There may be records in this document that weren’t found.',
    EXTRACTION_ERROR: 'Reading this document failed.',
    UNSUPPORTED_MATERIAL_VALUE: 'An important value couldn’t be found on the page.',
    DATE_ORDER_UNCONFIRMED: 'The day and month order of a date couldn’t be confirmed.',
    DATE_YEAR_NOT_PRINTED: 'The year of a date isn’t printed.',
    PROMPT_INJECTION_SUSPECTED: 'The document contains text that tries to instruct the system. It was treated as data, not instructions. Check the original before approving.',
    PAYMENT_SPLIT_TENDER: 'More than one payment method was used.',
    PAYMENT_PARTIALLY_PAID: 'The document says it was only partly paid.',
    PARTIAL_PAYMENT: 'Only part of the amount appears to be paid.',
    PAYMENT_AMOUNTS_INCONSISTENT: 'The paid, due and total amounts don’t fit together.',
    AMOUNT_UNRESOLVED: 'There’s no usable amount, so this record can’t be matched.',
    ATTRIBUTION_CONFLICT: 'The billed party and the bank account holder differ.',
    CURRENCY_AMBIGUOUS: 'The document shows amounts in more than one currency.',
    CURRENCY_UNRESOLVED: 'The currency isn’t known, so this record can’t be matched.',
    CROSS_SCOPE_AMOUNT_MATCH: 'Same amount, but the records belong to different accounts or clients.',
    DUPLICATE_SOURCE_BYTES: 'The same file was uploaded more than once. All copies are kept.',
    REFERENCE_AMOUNT_MISMATCH: 'A reference matches another record, but the amounts differ.',
    REFUND_OR_CREDIT: 'This looks like a refund or credit.',
    SPLIT_PAYMENT: 'This looks like a split payment.',
    ZERO_AMOUNT: 'The amount is zero.',
    SOURCE_HAS_ERRORS: 'Processing of the source document reported errors.',
    SOURCE_POSSIBLY_INCOMPLETE: 'The source may hold records that weren’t found.',
    CORRECTED_NOT_REVERIFIED: 'A value was changed and the checks couldn’t be re-run on it.',
  };
  const REASON_TEXT = {
    CHECK_FAILED: 'A check failed. Compare the amounts on the document before approving.',
    CHECK_UNVERIFIABLE: 'A check couldn’t run automatically. Confirm the amounts from the document.',
    REQUIRED_UNRESOLVED: 'A required field has no usable value.',
    REQUIRED_UNSUPPORTED: 'A required value has no supporting evidence on the page.',
    DERIVED: 'A required value was calculated, not read.',
    NO_ARITHMETIC_OR_ALTERNATIVE_CHECK: 'No automatic amount check passed. Confirm the totals against the document.',
    NOT_ANCHORED: 'Some values are supported only by the reader’s own quote, not found independently on the page.',
    YEAR_NOT_GROUNDED: 'The year of a date isn’t supported by the document.',
    EXTRACTION_FAILED: 'Reading this document failed.',
    RECORDS_INCOMPLETE: 'The list of records in this document may be incomplete.',
  };
  const CHECK_TEXT = {
    LINE_SUM: 'Line items add up to the subtotal',
    TOTAL: 'Subtotal plus tax and fees, less discounts, equals the total',
    CASH_CHANGE: 'Cash given minus change equals the total',
    INVOICE_BALANCE: 'Total minus amount paid equals the balance due',
    DUE_DATE: 'The due date follows from the date and the terms',
    AMOUNT_ROLE: 'The total sits next to a label that means total',
    SALE_BLOCK: 'Merchant, date and total appear together on the page',
    BANK_BALANCE: 'Each balance equals the previous balance plus the line',
    BANK_OPENING_CLOSING: 'Opening balance plus all lines equals the closing balance',
    DATE_IN_PERIOD: 'The date falls inside the statement period',
    BANK_ROW: 'Date, description and amount sit on one statement row',
    BANK_DIRECTION: 'The sign of the amount matches its column',
    CURRENCY: 'The currency is known',
    RECORDLESS_SCAN: 'Nothing on the document looks like a missed transaction',
  };

  /** Checks about the money itself; when one can't run, the reviewer should know. */
  const CORE_CHECKS = new Set(['LINE_SUM', 'TOTAL', 'INVOICE_BALANCE', 'BANK_BALANCE', 'BANK_OPENING_CLOSING', 'BANK_DIRECTION']);
  const ENTRY_INFO = {
    PAYMENT_NOT_ESTABLISHED: 'The wording read as “paid” names a charge or an amount, not a payment, and no payment method was read. So this isn’t counted as money out. Confirming its bank line is what establishes the payment.',
    CASH_NO_BANK_MATCH_EXPECTED: 'Paid in cash, so no bank line is expected for it.',
    UNMATCHED_BANK_LINE: 'No document in this batch goes with this bank line.',
    UNMATCHED_PAYMENT: 'No bank line in this batch goes with this payment.',
  };

  /** Map an evidence region onto the displayed page image. Returns null when
   *  the representation sizes disagree or geometry is missing — never invents a box. */
  function boxFor(item, page) {
    const region = item && item.region;
    if (!region || !page) return null;
    const reps = [].concat(page.images || [], page.texts || []);
    const rep = reps.find((r) => r.representation_id === region.representation_id);
    const display = page.display;
    if (!rep || !rep.width || !rep.height || !display) return null;
    if (rep.representation_id !== display.representation_id && display.width && display.height) {
      const a = rep.width / rep.height;
      const b = display.width / display.height;
      if (Math.abs(a - b) / b > 0.02) return null;
    }
    const bb = region.bbox;
    if (!bb) return null;
    return {
      left: (bb.x0 / rep.width) * 100,
      top: (bb.y0 / rep.height) * 100,
      width: Math.max(((bb.x1 - bb.x0) / rep.width) * 100, 0.4),
      height: Math.max(((bb.y1 - bb.y0) / rep.height) * 100, 0.4),
      precision: region.precision || 'exact',
    };
  }

  function fieldLabel(name, type) {
    if (name === 'merchant' && type === 'invoice') return 'Vendor';
    if (name === 'document_ref' && type === 'invoice') return 'Invoice no.';
    return LABELS[name] || humanize(name);
  }
  const isDateName = (n) => /(^|_)date$/.test(n);
  const isAmountName = (n) => !isDateName(n) && /(^|_)(total|subtotal|amount|paid|due|tendered|change|balance|tax|tip|fee|discount|price)(_|$)/.test(n);
  function formatValue(name, value, cur) {
    if (value == null || value === '') return null;
    if (isDateName(name)) return dLong(value);
    if (name === 'currency') return String(value);
    if (name === 'card_last4') return '····' + value;
    if (name === 'payment_state') return PAYMENT[value] || humanize(value);
    if (name === 'payment_method') return humanize(value);
    if (isAmountName(name)) return money(value, cur);
    return String(value);
  }
  function roleName(type) {
    return { receipt: 'Receipt', invoice: 'Invoice', bank_line: 'Bank line' }[type] || humanize(type) || 'Record';
  }
  function docTypeLabel(d) {
    const t = d && d.extraction && d.extraction.document_type;
    const media = d && d.source && d.source.media_type;
    if (t === 'bank_statement') return 'Bank statement';
    if (t === 'email_receipt') return media === 'message/rfc822' ? 'Forwarded email' : 'Email printout';
    if (t === 'receipt') return media && media.startsWith('image/') ? 'Photo receipt' : 'Receipt';
    if (t === 'invoice') return 'Invoice';
    if (d && d.status === 'failed') return 'Unknown';
    return t && t !== 'unknown' ? humanize(t) : media === 'message/rfc822' ? 'Email' : 'Document';
  }
  function mediaLabel(media) {
    if (!media) return 'File';
    if (media === 'application/pdf') return 'PDF';
    if (media.startsWith('image/')) return 'Photo';
    if (media === 'message/rfc822') return 'Email';
    if (media.startsWith('text/')) return 'Text';
    return 'File';
  }
  /** A worksheet row's kind. "Paid" appears only when the document itself shows a payment. */
  function kindLine(type, kind) {
    const noun = roleName(type);
    if (type === 'bank_line') return 'Bank line';
    if (kind === 'obligation') return noun + ' · amount owed';
    if (kind === 'outflow' || kind === 'inflow') return noun + ' · shows payment';
    return noun + ' · payment not shown';
  }
  /** The plain name of one input to a calculated value, e.g. "subtotal" or the printed "tax". */
  function inputLabel(path, rec) {
    const parts = String(path).split('/');
    if (parts.length <= 3) return fieldLabel(parts[parts.length - 1], rec.record_type).toLowerCase();
    const child = (rec.children || []).find((c) => (c.fields || []).some((x) => x.path === path));
    const named = child && (child.fields || []).find((x) => x.name === 'label' || x.name === 'description');
    const kind = child && child.attributes && child.attributes.kind;
    return String((named && curVal(named)) || kind || 'adjustment').toLowerCase();
  }
  /** The words printed beside a value on its own line ("Amount Due", "Check-out"), taken from
   *  the cited evidence. Null when the line doesn't give a short, clean label. */
  function printedLabel(d, f, cur) {
    const raw = f && f.observation && f.observation.raw_text;
    const ids = f ? [].concat((f.verdict && f.verdict.supporting_evidence) || [], (f.observation && f.observation.evidence_refs) || []) : [];
    if (!raw || !ids.length) return null;
    const e = (d.evidence || []).find((x) => x.evidence_id === ids[0]);
    const line = e && (e.text || e.reported_text);
    if (!line) return null;
    const i = line.indexOf(raw);
    if (i < 0 || line.indexOf(raw, i + 1) >= 0) return null;
    let label = line.slice(0, i).replace(/[\s:.\-–—$€£]+$/, '');
    if (cur && label.toUpperCase().endsWith(' ' + String(cur).toUpperCase())) label = label.slice(0, -String(cur).length).replace(/[\s:.\-–—]+$/, '');
    label = label.replace(/^[\s:.\-]+/, '').trim();
    if (!/[A-Za-z]{3}/.test(label) || label.length > 28 || /\d{2,}/.test(label)) return null;
    return label === label.toUpperCase() ? cap(label.toLowerCase()) : label;
  }

  // ------------------------------------------------------------------ state helpers

  const refKey = (r) => r.source_id + '/' + r.run_id + '/' + r.record_id;
  const curVal = (f) => (f && f.current ? f.current.value : null);
  const fieldOf = (rec, name) => (rec && rec.fields ? rec.fields.find((f) => f.name === name) : null) || null;
  const obsStatus = (f) => (f && f.observation ? f.observation.status : null);

  function counterparty(rec, sum) {
    if (sum && sum.counterparty) return String(sum.counterparty);
    for (const n of ['merchant', 'description', 'payee', 'payer']) {
      const v = curVal(fieldOf(rec, n));
      if (v) return String(v);
    }
    return null;
  }
  function primaryAmount(rec, sum) {
    if (sum && sum.amount_field) return { name: sum.amount_field, value: sum.amount, origin: sum.amount_origin };
    const order = rec && rec.record_type === 'bank_line' ? ['amount'] : ['amount_paid', 'total', 'amount_due'];
    for (const n of order) {
      const f = fieldOf(rec, n);
      const v = curVal(f);
      if (v != null && !(n === 'amount_paid' && num(v) === 0)) return { name: n, value: v, origin: f.current.origin };
    }
    return { name: order[0], value: null, origin: null };
  }
  function primaryDate(rec, sum) {
    if (sum && sum.date_field) return { name: sum.date_field, value: sum.date };
    const order = rec && rec.record_type === 'bank_line' ? ['posting_date', 'transaction_date'] : ['document_date'];
    for (const n of order) {
      const v = curVal(fieldOf(rec, n));
      if (v) return { name: n, value: v };
    }
    return { name: order[0], value: null };
  }
  function recCurrency(rec, sum) {
    return (sum && sum.currency) || curVal(fieldOf(rec, 'currency')) || null;
  }
  function recRoute(rec, policy) {
    const r = (rec.routings || []).find((x) => x.policy_id === policy);
    return r ? r.route : rec.entry_route || 'review';
  }
  /** An amount the reader couldn't take from the page: unreadable, missing, or calculated. */
  function amountIssue(rec) {
    for (const name of AMOUNT_PRIMARY) {
      const f = fieldOf(rec, name);
      if (!f) continue;
      const st = obsStatus(f);
      if (f.kind === 'derived' || f.kind === 'unresolved') return f;
      if (f.required && st && st !== 'read') return f;
      if (f.kind === 'human_corrected' && st && st !== 'read') return f;
    }
    return null;
  }
  function dateIssue(rec) {
    return (rec.fields || []).find((f) => isDateName(f.name) && (f.candidates || []).length >= 2 &&
      (f.kind === 'ambiguous' || f.kind === 'human_corrected')) || null;
  }
  function currencyIssue(rec, declaredInReview) {
    const f = fieldOf(rec, 'currency');
    if (!f || obsStatus(f) === 'read' || f.kind === 'inherited') return null;
    if (['absent', 'unknown', 'unresolved', 'human_corrected'].includes(f.kind)) return f;
    if (f.kind === 'assumed' && declaredInReview) return f;
    return null;
  }
  function uniqEntries(list) {
    const seen = new Set();
    return list.filter((e) => e && !seen.has(e.entry_id) && seen.add(e.entry_id));
  }
  function groupState(entries) {
    if (!entries.length) return 'approve';
    const states = entries.map((e) => e.review_state);
    if (states.every((x) => x === 'approved' || x === 'rejected')) return states.every((x) => x === 'rejected') ? 'rejected' : 'approved';
    if (states.includes('needs_info') && !states.includes('unreviewed')) return 'parked';
    return 'approve';
  }
  function lastCorrection(f) {
    const list = (f && f.corrections) || [];
    return list.length ? list[list.length - 1] : null;
  }
  function blankLabel(f) {
    const st = obsStatus(f);
    if ((f && f.kind === 'ambiguous') || st === 'ambiguous' || (f && (f.candidates || []).length > 1)) return 'two readings';
    if (st === 'unreadable') return 'unreadable';
    if (st === 'absent') return 'not shown';
    if (st === 'unknown') return 'unclear';
    return 'blank';
  }

  // ------------------------------------------------------------------ messages

  function eventOutcomeMessage(res) {
    if (!res) return 'Something went wrong. Try again.';
    if (res.outcome === 'applied') return 'Saved.';
    const d = String(res.detail || '');
    if (/unconfirmed link/i.test(d)) return 'Approval is blocked until you decide the possible match for this record.';
    if (/entry was rejected|withdraw that first/i.test(d)) return 'One of these records was rejected. Withdraw that rejection first, then decide the match.';
    if (/different currencies/i.test(d)) return 'These records use different currencies, so they can’t be one payment. Correct a currency or keep them separate.';
    if (/another confirmed link/i.test(d)) return 'One of these records is already part of a confirmed match. Keep this one separate, or change the other decision first.';
    if (/old_value/i.test(d)) return 'That value changed since you opened it. The latest values are loaded; try again.';
    if (/does not parse/i.test(d)) return 'That value isn’t valid for this field.';
    if (/expected_revisions must name/i.test(d)) return 'These records changed since you opened them. The latest values are loaded; try again.';
    switch (res.reason_code) {
      case 'stale_revision': return 'This record changed while you were reviewing it. The latest values are loaded; try again.';
      case 'duplicate_event': return 'That change was already saved.';
      case 'unknown_target': return 'That record is no longer available. The latest batch state is loaded.';
      default: return 'That change couldn’t be applied. History keeps the attempt and the reason.';
    }
  }
  function netMsg(e) {
    if (e instanceof TypeError) return 'Couldn’t reach the Ledgerline server. Check that it’s still running.';
    return (e && e.message) || 'Something went wrong. Try again.';
  }

  // ------------------------------------------------------------------ HTTP

  async function call(path, opts) {
    const o = Object.assign({ method: 'GET' }, opts || {});
    const headers = { Accept: 'application/json' };
    if (o.method !== 'GET') headers[CLIENT_HEADER] = '1';
    const init = { method: o.method, headers };
    if (o.json !== undefined) {
      headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(o.json);
    } else if (o.body !== undefined) {
      init.body = o.body;
    }
    const res = await fetch(path, init);
    let body = null;
    if ((res.headers.get('content-type') || '').includes('application/json')) {
      try { body = await res.json(); } catch (err) { body = null; }
    }
    return { ok: res.ok, status: res.status, body };
  }
  function apiError(r) {
    const err = r.body && r.body.error;
    const e = new Error((err && err.message) || 'The server answered with status ' + r.status + '.');
    e.status = r.status;
    e.code = err && err.code;
    return e;
  }
  async function getJson(path) {
    const r = await call(path);
    if (!r.ok) throw apiError(r);
    return r.body;
  }
  function parseHash(h) {
    const parts = String(h || '').replace(/^#\/?/, '').split('/').filter(Boolean).map((p) => {
      try { return decodeURIComponent(p); } catch (err) { return p; }
    });
    if (parts[0] === 'b' && parts[1]) return { batchId: parts[1], tab: parts[2] || 'overview', a: parts[3] || null, b: parts[4] || null };
    return { batchId: null, tab: null, a: null, b: null };
  }

  // ------------------------------------------------------------------ batch model

  /** Queue items, worksheet links and lookups, derived only from the /state payload.
   *
   *  Queue order follows dependency, not severity:
   *    1. cur    one batch question: the currency for records that print none. It comes first
   *              because the batch setting can only be declared before any review action.
   *    2. dates  one grouped question: every date that reads two ways. Dates come before
   *              matches because changing a date withdraws a confirmed match.
   *    3. rec    one item per record with a question of its own (unreadable or calculated
   *              amount, a failed check, a missing required value).
   *    4. match  one item per proposed link between two records.
   *  A record can sit in a batch question and in a match at once; nothing is hidden behind
   *  another item. The model never answers a question itself. */
  function buildModel(data) {
    const M = {
      ready: false, docs: [], recs: [], recByKey: {}, docBySource: {}, entries: [], entryByKey: {}, sumByKey: {},
      links: [], linkById: {}, items: [], itemById: {}, itemOfKey: {}, readyRows: [], readyApproved: [],
      failed: [], policy: null, settings: {}, declaredInReview: false, declaredCode: null, printedCodes: [],
    };
    if (!data) return M;
    M.ready = !!data.ready;
    M.policy = data.batch && data.batch.routing_policy;
    M.settings = data.settings || {};
    const dc = M.settings.declared_currency;
    M.declaredCode = dc ? dc.code : null;
    const fin = data.batch && data.batch.timings && data.batch.timings.finished_at;
    M.declaredInReview = !!(dc && dc.declared_at && fin && dc.declared_at > fin);
    M.docs = data.documents || [];
    M.entries = data.worksheet || [];
    M.links = data.links || [];
    M.entries.forEach((e) => {
      (e.members || []).forEach((m) => { if (m) M.sumByKey[m.key] = m; });
      (e.source_records || []).forEach((r) => { M.entryByKey[refKey(r)] = e; });
    });
    M.links.forEach((l) => {
      M.linkById[l.link_id] = l;
      [l.a_summary, l.b_summary].forEach((sm) => { if (sm && !M.sumByKey[sm.key]) M.sumByKey[sm.key] = sm; });
    });
    const printed = new Set();
    M.docs.forEach((d) => {
      M.docBySource[d.source_id] = d;
      (d.records || []).forEach((rec) => {
        const R = { key: rec.key, rec, doc: d, links: [] };
        R.sum = M.sumByKey[rec.key] || null;
        R.entry = M.entryByKey[rec.key] || null;
        R.route = recRoute(rec, M.policy);
        R.amountF = amountIssue(rec);
        R.dateF = dateIssue(rec);
        R.curF = currencyIssue(rec, M.declaredInReview);
        R.name = counterparty(rec, R.sum) || d.filename;
        R.state = R.entry ? R.entry.review_state : 'unreviewed';
        R.needsCur = !!R.curF && curVal(R.curF) == null;
        R.needsDate = !!R.dateF && curVal(R.dateF) == null;
        R.needsAmt = !!R.amountF && curVal(R.amountF) == null;
        R.calcAmt = !!R.amountF && R.amountF.kind === 'derived';
        const cf = fieldOf(rec, 'currency');
        if (cf && obsStatus(cf) === 'read' && curVal(cf)) printed.add(String(curVal(cf)));
        M.recs.push(R);
        M.recByKey[rec.key] = R;
      });
    });
    M.printedCodes = [...printed];
    M.links.forEach((l) => [refKey(l.a), refKey(l.b)].forEach((k) => { if (M.recByKey[k]) M.recByKey[k].links.push(l); }));

    const add = (it) => { M.items.push(it); M.itemById[it.id] = it; };

    // 1. batch currency
    const curAll = M.recs.filter((R) => R.curF);
    const curMissing = curAll.filter((R) => R.needsCur);
    if (curMissing.length || (curAll.length && M.declaredInReview)) {
      add({
        id: 'cur', kind: 'cur', name: 'Batch currency', keys: [], entries: [], recs: curAll, missing: curMissing,
        state: curMissing.length ? 'decide' : 'answered',
        why: curMissing.length ? plural(curMissing.length, 'record') + ' with no printed currency' : (M.declaredCode || 'currency') + ' declared',
      });
    }

    // 2. dates that read two ways
    const dateAll = M.recs.filter((R) => R.dateF);
    const dateOpen = dateAll.filter((R) => R.needsDate);
    if (dateAll.length) {
      add({
        id: 'dates', kind: 'dates', keys: [], entries: [], recs: dateAll, open: dateOpen,
        name: dateAll.length === 1 ? 'A date reads two ways' : dateAll.length + ' dates read two ways',
        state: dateOpen.length ? 'decide' : 'answered',
        why: dateOpen.length ? (dateOpen.length === dateAll.length ? 'Month first or day first?' : dateOpen.length + ' still to choose') : 'chosen',
      });
    }

    // 3. records with a question of their own
    const linked = new Set();
    M.links.forEach((l) => [refKey(l.a), refKey(l.b)].forEach((k) => linked.add(k)));
    M.recs.forEach((R) => {
      const it = recordItem(R, M);
      R.item = it;
      const isLinked = linked.has(R.key);
      const own = it.question || it.state === 'parked';
      if (isLinked ? own : (own || it.state === 'rejected' || R.route !== 'clean' || R.amountF)) {
        if (!isLinked && it.state === 'waiting') return; // covered by a batch question; shows up once that is answered
        add(it);
        M.itemOfKey[R.key] = it;
      }
    });

    // 4. matches
    M.links.forEach((l) => {
      const it = matchItem(l, M);
      add(it);
      it.keys.forEach((k) => { if (!M.itemOfKey[k] || (M.itemOfKey[k].state !== 'decide' && M.itemOfKey[k].kind !== 'match')) M.itemOfKey[k] = it; });
    });

    // clean records with nothing to ask: approved together
    const seen = new Set();
    M.recs.forEach((R) => {
      const e = R.entry;
      if (!e || seen.has(e.entry_id) || M.itemOfKey[R.key] || linked.has(R.key)) return;
      if (R.route !== 'clean' || R.needsCur || R.needsDate) return;
      seen.add(e.entry_id);
      if (e.review_state === 'approved') M.readyApproved.push(e);
      else if (e.review_state === 'unreviewed') M.readyRows.push(e);
    });
    M.readyRows.sort((a, b) => (dayNo(a.entry_date) ?? 1e9) - (dayNo(b.entry_date) ?? 1e9));
    M.docs.forEach((d) => {
      if (d.status !== 'failed' && d.status !== 'interrupted') return;
      const it = { id: 'f:' + d.source_id, kind: 'failed', name: d.filename, keys: [], entries: [], state: 'failed', doc: d,
        why: d.status === 'interrupted' ? 'Processing was interrupted' : (d.error && d.error.kind === 'corrupt') ? 'The file is damaged' : 'Couldn’t be read' };
      M.failed.push(it);
      M.itemById[it.id] = it;
    });
    return M;
  }

  /** What stands between one record and approval, in the reviewer's words. */
  const routeReasons = (R, M) => [].concat(...(R.rec.routings || []).filter((r) => r.policy_id === M.policy).map((r) => r.reasons || [])).map((c) => String(c).split(':')[0]);
  /** Short queue wording for a reason that would otherwise read as a bare "check before approving". */
  const RAIL_REASON = { PROMPT_INJECTION_SUSPECTED: 'Contains instructions aimed at the software · check' };

  function recordProblems(R, M) {
    const out = [];
    const rec = R.rec;
    const seen = new Set();
    const push = (t) => { if (t && !seen.has(t)) { seen.add(t); out.push(t); } };
    const asked = (p) => {
      const parts = String(p).split('/');
      const name = parts[parts.length - 1];
      return parts.length === 3 && ((R.dateF && name === R.dateF.name) || (R.amountF && name === R.amountF.name) || name === 'currency');
    };
    (rec.checks || []).forEach((c) => {
      if (c.status !== 'fail') return;
      const label = CHECK_TEXT[c.check_id];
      const detail = c.observed != null && c.expected != null ? ' The document says ' + c.observed + '; the arithmetic gives ' + c.expected + '.' : '';
      push((label ? 'Doesn’t add up: ' + label.charAt(0).toLowerCase() + label.slice(1) + '.' : 'A check failed.') + detail);
    });
    (rec.flags || []).forEach((f) => {
      if (/^GROUNDING_GAP_/.test(f.code) || (f.code === 'DERIVED_TOTAL' && R.amountF)) return;
      if (/^REQUIRED_/.test(f.code) && (f.fields || []).length && f.fields.every(asked)) return; // already asked as a question
      const names = (f.fields || []).map((p) => fieldLabel(String(p).split('/').pop(), rec.record_type).toLowerCase());
      const t = FLAG_TEXT[f.code];
      if (!t) return;
      push(/^REQUIRED_/.test(f.code) && names.length ? t.replace('A required field', 'The ' + names[0]) : t);
    });
    const reasons = [].concat(...(rec.routings || []).filter((r) => r.policy_id === M.policy).map((r) => r.reasons || []));
    reasons.forEach((c) => {
      const [base, arg] = String(c).split(':');
      if (base === 'CHECK_UNVERIFIABLE' || base === 'NO_ARITHMETIC_OR_ALTERNATIVE_CHECK') return; // said once, below
      if (base === 'DERIVED' || base === 'CHECK_FAILED') return;
      if (FLAG_TEXT[base]) {
        // Usually said already through the record's own flag; a document-level reason has no such flag, so say it here.
        if (!/^(REQUIRED_|DERIVED|GROUNDING_GAP_)/.test(base)) push(FLAG_TEXT[base]);
        return;
      }
      if (base === 'REQUIRED_UNRESOLVED' || base === 'REQUIRED_UNSUPPORTED') {
        if (arg && ((R.dateF && arg === R.dateF.name) || (R.amountF && arg === R.amountF.name) || arg === 'currency')) return;
        push('The ' + fieldLabel(arg || 'value', rec.record_type).toLowerCase() + (base === 'REQUIRED_UNRESOLVED' ? ' has no usable value.' : ' isn’t backed by anything found on the page.'));
        return;
      }
      push(REASON_TEXT[base]);
    });
    if (reasons.some((c) => /^NO_ARITHMETIC_OR_ALTERNATIVE_CHECK/.test(c))) {
      push('The amount couldn’t be cross-checked: the document doesn’t show enough other figures to recompute it. Compare it with the original.');
    }
    return out;
  }

  function recordItem(R, M) {
    const entries = uniqEntries([R.entry]);
    const amtQ = !!R.amountF && (R.needsAmt || R.calcAmt);
    const waitingOn = R.needsDate || R.needsCur;
    const problem = R.route === 'exception' && !waitingOn && !amtQ;
    let state = groupState(entries);
    const question = state === 'approve' && (amtQ || problem);
    if (state === 'approve') state = question ? 'decide' : waitingOn ? 'waiting' : 'approve';
    let why = '';
    const label = R.amountF ? fieldLabel(R.amountF.name, R.rec.record_type) : '';
    if (state === 'parked') why = 'Waiting for more information';
    else if (state === 'decide') {
      if (amtQ) why = R.calcAmt ? label + ' unreadable · calculated instead' : obsStatus(R.amountF) === 'absent' ? label + ' not printed' : label + ' unreadable';
      else why = (recordProblems(R, M)[0] || 'Needs a closer look').replace(/\.\s.*$/, '').replace(/\.$/, '');
      if (R.needsDate) why += ' · date reads two ways';
    } else if (state === 'approve') {
      why = R.amountF && R.amountF.kind === 'human_corrected' ? label + ' entered by you'
        : (R.entry && R.entry.transaction_kind === 'unknown') ? 'Payment not shown · check before approving'
          : RAIL_REASON[routeReasons(R, M).find((c) => RAIL_REASON[c])] || 'Check before approving';
    } else if (state === 'waiting') why = R.needsCur ? 'Waiting on the batch currency' : 'Waiting on its date';
    return { id: 'r:' + R.key, kind: 'rec', name: R.name, why, state, question, keys: [R.key], entries, R, route: R.route };
  }

  function matchItem(l, M) {
    const keys = [refKey(l.a), refKey(l.b)];
    const entries = uniqEntries(keys.map((k) => M.entryByKey[k]));
    const open = OPEN_LINK.has(l.status);
    const state = open ? 'decide' : groupState(entries);
    const sides = [l.a_summary, l.b_summary].filter(Boolean);
    const sm = sides.find((x) => x.record_type !== 'bank_line') || sides[0] || {};
    const pair = sides.map((x) => roleName(x.record_type).toLowerCase()).join(' and ');
    const why = state === 'decide' ? (l.status === 'ambiguous' ? 'One of several possible matches' : cap(pair) + ' · same amount')
      : state === 'approve' ? (l.status === 'confirmed' ? 'Matched · ' : 'Kept separate · ') + 'ready to approve'
        : state === 'parked' ? 'Waiting for more information' : '';
    return { id: 'm:' + l.link_id, kind: 'match', name: sm.counterparty || sm.filename || 'Possible match', why, state, keys, entries, link: l, route: 'review' };
  }

  const KIND_ORDER = { cur: 0, dates: 1, rec: 2, match: 3 };
  /** Matches are worked in statement order. */
  const matchDay = (it) => dayNo((it.link.features || {}).bank_date) ?? 1e9;

  // ------------------------------------------------------------------ component

  class Component extends DCLogic {
    constructor(p) {
      super(p);
      let reviewer = '';
      try { reviewer = localStorage.getItem(REVIEWER_KEY) || ''; } catch (err) { reviewer = ''; }
      this.state = {
        screen: 'home', nav: 'review', sel: null, hovField: null, hovRow: null, legend: false,
        exp: false, expStage: 0, expCsv: true, expJson: true, toast: null,
        excl: {}, open: {}, fixing: null, edit: null, teaFix: '', teaWhy: TEA_REASONS[0], reopen: {},
        deferred: {}, zoom: {}, expand: null, mfocus: null, dateRow: null, staged: [], curTouched: false,
        reviewer, batchName: '', currency: '',
        config: null, batches: [], batchId: null, status: null, data: null, texts: {}, busy: false,
      };
      this._poll = null;
      this._toastT = null;
      this._lastHash = null;
      this._textReq = {};
      this._acting = false;
      this._model = null;
      this._viewers = {};
    }

    componentDidMount() {
      window.addEventListener('hashchange', this.onHash);
      document.addEventListener('change', this.onDocChange);
      document.addEventListener('dragover', this.onDragOver);
      document.addEventListener('drop', this.onDrop);
      document.addEventListener('keydown', this.onKey);
      this.loadConfig();
      this.onHash();
    }

    componentWillUnmount() {
      window.removeEventListener('hashchange', this.onHash);
      document.removeEventListener('change', this.onDocChange);
      document.removeEventListener('dragover', this.onDragOver);
      document.removeEventListener('drop', this.onDrop);
      document.removeEventListener('keydown', this.onKey);
      this.stopPoll();
      clearTimeout(this._toastT);
    }

    // ---------------------------------------------------------------- plumbing

    toast(m) {
      this.setState({ toast: m });
      clearTimeout(this._toastT);
      this._toastT = setTimeout(() => this.setState({ toast: null }), 3600);
    }

    requireReviewer(msg) {
      if ((this.state.reviewer || '').trim()) return true;
      this.toast(msg || 'Add your name as the reviewer first.');
      const el = document.querySelector('[aria-label="Reviewer name"]') || document.getElementById('rev-home');
      if (el) el.focus();
      return false;
    }

    model() {
      const s = this.state;
      const m = this._model;
      if (m && m.data === s.data) return m.M;
      const M = buildModel(s.data);
      this._model = { data: s.data, M };
      return M;
    }

    hashFor(s) {
      if (s.screen === 'home' || !s.batchId) return '#/';
      const base = '#/b/' + enc(s.batchId) + '/';
      if (s.screen === 'proc' || s.nav === 'files') return base + 'overview';
      if (s.nav === 'sheet') return base + 'reconcile';
      if (s.nav === 'history') return base + 'history';
      const sel = s.sel || '';
      if (sel.startsWith('m:')) return base + 'reconcile/' + enc(sel.slice(2));
      if (sel.startsWith('f:')) return base + 'review/' + enc(sel.slice(2));
      if (sel.startsWith('r:')) {
        const parts = sel.slice(2).split('/');
        return base + 'review/' + enc(parts[0]) + '/' + enc(parts[parts.length - 1]);
      }
      return base + 'review';
    }

    writeHash() {
      const h = this.hashFor(this.state);
      if ((location.hash || '#/') === h) { this._lastHash = h; return; }
      this._lastHash = h;
      location.hash = h;
    }

    go(patch) {
      if ('sel' in patch) this._pin = null;
      this.setState(patch);
      this.writeHash();
    }

    select = (id) => this.go({ sel: id, nav: 'review', hovField: null, hovRow: null, fixing: null, edit: null, teaFix: '', mfocus: null, dateRow: null, expand: null, zoom: {} });

    saveDeferred(d) {
      try { localStorage.setItem(DEFER_KEY + this.state.batchId, JSON.stringify(Object.keys(d))); } catch (err) { /* private mode */ }
    }

    onKey = (e) => {
      const t = e.target;
      if ((e.key === 'Enter' || e.key === ' ') && t && t.getAttribute && t.getAttribute('role') === 'button' && t.tagName !== 'BUTTON') {
        e.preventDefault();
        t.click();
        return;
      }
      if (e.key !== 'Escape') return;
      const s = this.state;
      if (s.expand) this.setState({ expand: null });
      else if (s.exp) this.setState({ exp: false, expStage: 0 });
      else if (s.legend) this.setState({ legend: false });
    };

    onHash = () => {
      const h = location.hash || '#/';
      if (h === this._lastHash) return;
      this._lastHash = h;
      const r = parseHash(h);
      if (!r.batchId) { this.toHome(false); return; }
      const s = this.state;
      if (r.batchId === s.batchId && s.data && s.status && s.status.status === 'ready' && s.screen !== 'home') {
        this.setState(Object.assign({ screen: 'work', hovField: null, hovRow: null }, this.routeToUi(r)));
      } else {
        this.openBatch(r.batchId, r);
      }
    };

    routeToUi(r) {
      const t = r.tab;
      if (t === 'overview') return { nav: 'files' };
      if (t === 'history') return { nav: 'history' };
      if (t === 'worksheet' || (t === 'reconcile' && !r.a)) return { nav: 'sheet' };
      if (t === 'reconcile') return { nav: 'review', sel: 'm:' + r.a };
      if (r.a) return { nav: 'review', sel: this.selForSource(r.a, r.b) };
      return { nav: 'review' };
    }

    selForSource(sid, rid) {
      const M = this.model();
      const d = M.docBySource[sid];
      if (d && (d.status === 'failed' || d.status === 'interrupted')) return 'f:' + sid;
      if (rid) {
        const R = M.recs.find((x) => x.rec.ref && x.rec.ref.source_id === sid && x.rec.record_id === rid);
        if (R) return 'r:' + R.key;
      }
      const R = M.recs.find((x) => x.rec.ref && x.rec.ref.source_id === sid);
      return R ? 'r:' + R.key : null;
    }

    onDocChange = (e) => {
      const t = e.target;
      if (!t || t.id !== 'file-input') return;
      if (t.__h && t.__h.change) return; // the template's own sc-change binding handles it
      this.onFiles(e);
    };
    onDragOver = (e) => { if (this.state.screen === 'home') e.preventDefault(); };
    onDrop = (e) => {
      if (this.state.screen !== 'home') return;
      e.preventDefault();
      const files = e.dataTransfer ? Array.from(e.dataTransfer.files || []) : [];
      if (files.length) this.stage(files);
    };

    // ---------------------------------------------------------------- loading

    loadConfig = async () => {
      try { this.setState({ config: await getJson('/api/config') }); } catch (err) { /* the home screen still works */ }
    };

    loadBatches = async () => {
      try {
        const b = await getJson('/api/batches');
        this.setState({ batches: b.batches || [] });
      } catch (err) { this.toast(netMsg(err)); }
    };

    resetBatch(id) {
      this.stopPoll();
      this._textReq = {};
      this._pin = null;
      let deferred = {};
      try { (JSON.parse(localStorage.getItem(DEFER_KEY + id) || '[]') || []).forEach((k) => { deferred[k] = true; }); } catch (err) { deferred = {}; }
      this.setState({
        batchId: id, status: null, data: null, texts: {}, sel: null, hovField: null, hovRow: null, excl: {}, open: {},
        reopen: {}, fixing: null, teaFix: '', exp: false, expStage: 0, legend: false,
        deferred, zoom: {}, expand: null, mfocus: null, dateRow: null, curTouched: false,
      });
    }

    toHome(write) {
      this.stopPoll();
      this.setState({ screen: 'home', exp: false, legend: false, expand: null });
      if (write !== false) this.writeHash();
      this.loadBatches();
    }

    goHome = () => this.toHome(true);

    openBatch = async (id, route) => {
      if (id !== this.state.batchId) this.resetBatch(id);
      let status;
      try { status = await getJson(bu(id, '/status')); } catch (err) {
        this.toast(err.status === 404 ? 'That batch couldn’t be found.' : netMsg(err));
        this.toHome(true);
        return;
      }
      if (this.state.batchId !== id) return;
      this.setState({ status });
      if (status.status === 'ready') {
        await this.loadState();
        if (this.state.batchId !== id) return;
        this.setState(Object.assign({ screen: 'work', nav: 'review' }, route ? this.routeToUi(route) : {}));
        this.writeHash();
      } else {
        this._pendingRoute = route || null;
        this.setState({ screen: 'proc' });
        this.writeHash();
        if (BUSY.has(status.status)) this.startPoll(1000);
        else await this.loadState();
      }
    };

    loadState = async () => {
      const id = this.state.batchId;
      if (!id) return null;
      try {
        const data = await getJson(bu(id, '/state'));
        if (this.state.batchId !== id) return null;
        this.setState({ data });
        return data;
      } catch (err) {
        this.toast(netMsg(err));
        return null;
      }
    };

    startPoll(delay) {
      this.stopPoll();
      const id = this.state.batchId;
      const tick = async () => {
        if (this.state.batchId !== id) return;
        try {
          const status = await getJson(bu(id, '/status'));
          if (this.state.batchId !== id) return;
          this.setState({ status });
          if (BUSY.has(status.status)) { this._poll = setTimeout(tick, 1000); return; }
          await this.loadState();
          const r = this._pendingRoute;
          this._pendingRoute = null;
          if (status.status === 'ready' && r && r.tab && r.tab !== 'overview' && this.state.screen === 'proc') {
            this.go(Object.assign({ screen: 'work' }, this.routeToUi(r)));
          }
        } catch (err) {
          this._poll = setTimeout(tick, 2000);
        }
      };
      this._poll = setTimeout(tick, delay == null ? 1000 : delay);
    }

    stopPoll() {
      clearTimeout(this._poll);
      this._poll = null;
    }

    ensureText(sid) {
      const id = this.state.batchId;
      if (!id || this.state.texts[sid] || this._textReq[sid]) return;
      this._textReq[sid] = true;
      const put = (v) => { if (this.state.batchId === id) this.setState((p) => ({ texts: Object.assign({}, p.texts, { [sid]: v }) })); };
      getJson(bu(id, '/sources/' + enc(sid) + '/text')).then(put, () => put({ error: true }));
    }

    // ---------------------------------------------------------------- home actions

    setReviewer = (e) => {
      const v = e.target.value;
      try { localStorage.setItem(REVIEWER_KEY, v); } catch (err) { /* private mode */ }
      this.setState({ reviewer: v });
    };
    setBatchName = (e) => this.setState({ batchName: e.target.value });
    setCurrency = (e) => this.setState({ currency: String(e.target.value || '').toUpperCase().slice(0, 3) });

    declaredForUpload() {
      const code = (this.state.currency || '').trim().toUpperCase();
      if (!code) return { ok: true, code: '' };
      if (!/^[A-Z]{3}$/.test(code)) { this.toast('A currency is a three-letter code, such as USD.'); return { ok: false }; }
      if (!this.requireReviewer('Add your name to declare a currency for the batch.')) return { ok: false };
      return { ok: true, code };
    }

    pickFiles = () => {
      if (this.state.busy) return;
      const c = this.state.config;
      if (c && c.live_available === false) {
        this.toast(c.live_unavailable_reason || 'Live processing is off. The synthetic demonstration still works.');
        return;
      }
      const el = document.getElementById('file-input');
      if (el) el.click();
    };

    onFiles = (e) => {
      const input = e && e.target;
      const files = input && input.files ? Array.from(input.files) : [];
      if (input) input.value = '';
      if (files.length) this.stage(files);
    };

    /** Chosen files wait here until the reviewer starts the batch, so a name or a
     *  currency can still be set and nothing is sent (or lost) by accident. */
    stage(files) {
      const c = this.state.config;
      if (c && c.live_available === false) {
        this.toast(c.live_unavailable_reason || 'Live processing is off. The synthetic demonstration still works.');
        return;
      }
      this.setState((p) => {
        const have = new Set((p.staged || []).map((f) => f.name + '/' + f.size));
        return { staged: (p.staged || []).concat(files.filter((f) => !have.has(f.name + '/' + f.size))) };
      });
    }

    upload = async (files) => {
      if (this.state.busy || !files || !files.length) return;
      const lim = this.state.config && this.state.config.limits;
      if (lim) {
        if (files.length > lim.max_files) { this.toast('A batch holds at most ' + lim.max_files + ' files.'); return; }
        const big = files.find((f) => f.size > lim.max_file_bytes);
        if (big) { this.toast(big.name + ' is larger than ' + Math.floor(lim.max_file_bytes / 1048576) + ' MB.'); return; }
      }
      const dec = this.declaredForUpload();
      if (!dec.ok) return;
      const fd = new FormData();
      files.forEach((f) => fd.append('files', f, f.name));
      // An unnamed batch is named by the reviewer's own clock, the one the rest of the screen uses.
      const at = new Date();
      const two = (n) => String(n).padStart(2, '0');
      const name = (this.state.batchName || '').trim()
        || 'Batch ' + at.getFullYear() + '-' + two(at.getMonth() + 1) + '-' + two(at.getDate()) + ' ' + two(at.getHours()) + ':' + two(at.getMinutes());
      fd.append('name', name);
      if (dec.code) { fd.append('currency', dec.code); fd.append('declared_by', this.state.reviewer.trim()); }
      this.setState({ busy: true });
      try {
        const r = await call('/api/batches', { method: 'POST', body: fd });
        if (!r.ok) throw apiError(r);
        this.setState({ staged: [], batchName: '' });
        this.beginBatch(r.body.batch_id);
      } catch (err) {
        this.toast(netMsg(err));
      } finally {
        this.setState({ busy: false });
      }
    };

    startDemo = async () => {
      if (this.state.busy) return;
      const dec = this.declaredForUpload();
      if (!dec.ok) return;
      this.setState({ busy: true });
      try {
        const r = await call('/api/demo', { method: 'POST', json: { currency: dec.code, declared_by: dec.code ? this.state.reviewer.trim() : '' } });
        if (!r.ok) throw apiError(r);
        this.beginBatch(r.body.batch_id);
      } catch (err) {
        this.toast(netMsg(err));
      } finally {
        this.setState({ busy: false });
      }
    };

    beginBatch(id) {
      this.resetBatch(id);
      this._pendingRoute = null;
      this.go({ screen: 'proc', nav: 'review' });
      this.startPoll(0);
    }

    // ---------------------------------------------------------------- review events

    async postEvent(payload) {
      const r = await call(bu(this.state.batchId, '/events'), {
        method: 'POST', json: Object.assign({ actor: this.state.reviewer.trim() }, payload),
      });
      if (r.ok || (r.status === 409 && r.body && r.body.outcome)) return r.body;
      throw apiError(r);
    }

    async act(fn) {
      if (this._acting) { this.toast('Still saving your last change…'); return; }
      if (!this.requireReviewer()) return;
      this._acting = true;
      try { await fn(); } catch (err) { this.toast(netMsg(err)); } finally {
        this._acting = false;
        await this.loadState();
      }
    }

    async approval(entries, action) {
      let applied = 0;
      const refused = [];
      for (const e of entries) {
        const res = await this.postEvent({ type: 'approval', entry_id: e.entry_id, action, expected_revisions: e.revisions });
        if (res.outcome === 'applied') applied += 1; else refused.push(res);
      }
      return { applied, refused };
    }

    approvalToast(out, done) {
      if (out.refused.length) {
        const lead = out.applied ? plural(out.applied, 'record') + ' saved. ' + plural(out.refused.length, 'wasn’t', 'weren’t') + ': ' : '';
        this.toast(lead + eventOutcomeMessage(out.refused[0]));
      } else this.toast(done);
    }

    runApproval(entries, action, done) {
      return this.act(async () => {
        if (!entries.length) { this.toast('Nothing to change here.'); return; }
        this.approvalToast(await this.approval(entries, action), done);
      });
    }

    correct(R, f, value, reason, done) {
      return this.act(async () => {
        const res = await this.postEvent({
          type: 'correction', record: R.rec.ref, field: f.path, expected_revision: R.rec.revision,
          old_value: curVal(f) == null ? null : String(curVal(f)), new_value: value, reason,
        });
        this.toast(res.outcome === 'applied' ? done : eventOutcomeMessage(res));
      });
    }

    decideLink(l, decision, done) {
      return this.act(async () => {
        const res = await this.postEvent({ type: 'link_decision', link_id: l.link_id, decision, expected_revisions: l.expected_revisions });
        if (res.outcome === 'applied') {
          this.setState((p) => { const r = Object.assign({}, p.reopen); delete r[l.link_id]; return { reopen: r }; });
          this.toast(done || (decision === 'confirm' ? 'Match confirmed.' : 'Kept separate.'));
        } else this.toast(eventOutcomeMessage(res));
      });
    }

    declareCurrency(item, code) {
      const M = this.model();
      return this.act(async () => {
        if (!M.settings.locked) {
          const r = await call(bu(this.state.batchId, '/settings'), { method: 'PUT', json: { currency: code, declared_by: this.state.reviewer.trim() } });
          if (!r.ok) throw apiError(r);
          this.toast(code + ' declared. Records that print no currency now use it, marked as declared.');
          return;
        }
        let applied = 0;
        let refusal = null;
        for (const R of item.missing) {
          const res = await this.postEvent({
            type: 'correction', record: R.rec.ref, field: R.curF.path, expected_revision: R.rec.revision,
            old_value: null, new_value: code, reason: 'Declared by the reviewer; no currency is printed on the document',
          });
          if (res.outcome === 'applied') applied += 1; else refusal = refusal || res;
        }
        this.toast(refusal ? eventOutcomeMessage(refusal) : code + ' recorded for ' + plural(applied, 'record') + ' as your correction.');
      });
    }

    // ---------------------------------------------------------------- view model

    /** The review queue in the order it should be worked, and what "next" means from here. */
    queue(M, s) {
      const later = (it) => !!s.deferred[it.id] && it.state === 'decide';
      // A record parked as "needs info" is a decision already made: it waits, it is not asked again.
      const waiting = M.items.filter((it) => it.state === 'parked');
      const open = M.items.filter((it) => it.state === 'decide')
        .sort((a, b) => ((KIND_ORDER[a.kind] ?? 9) - (KIND_ORDER[b.kind] ?? 9)) || (a.kind === 'match' ? matchDay(a) - matchDay(b) : 0));
      const live = open.filter((it) => !later(it));
      const deferred = open.filter(later);
      const readyItem = M.readyRows.length ? { id: 'ready', kind: 'ready', name: plural(M.readyRows.length, 'clean record'), why: 'Nothing unusual found · approve together', state: 'approve', keys: [], entries: M.readyRows } : null;
      const approve = M.items.filter((it) => it.state === 'approve').concat(readyItem ? [readyItem] : []);
      const done = M.items.filter((it) => it.state === 'approved' || it.state === 'rejected' || it.state === 'answered');
      if (!readyItem && M.readyApproved.length) done.push({ id: 'ready', kind: 'ready', name: plural(M.readyApproved.length, 'clean record'), why: '', state: 'approved', keys: [], entries: M.readyApproved });
      const seq = live.concat(approve, deferred, waiting);
      const fallback = (seq[0] || done[0] || {}).id || 'ready';
      // With nothing selected the first open question shows. It stays put once answered, exactly as a
      // selected one does, so the reviewer sees the result and moves on with Next.
      let item = this.resolveItem(s.sel, M);
      if (item) this._pin = null;
      else {
        if (this._pin && this._pin.batch === s.batchId) item = this.resolveItem(this._pin.id, M);
        if (!item) { item = this.resolveItem(fallback, M); this._pin = item && s.data && seq.length ? { batch: s.batchId, id: item.id } : null; }
      }
      if (!item) item = { id: 'ready', kind: 'ready', name: 'Clean records', state: 'approve', keys: [], entries: [] };
      // "Next" walks what can still be worked on; a record waiting on information is not offered again.
      const work = live.concat(approve, deferred);
      const i = work.findIndex((it) => it.id === item.id);
      const next = (i >= 0 ? work.slice(i + 1).concat(work.slice(0, i)) : work)[0] || null;
      return { live, deferred, approve, waiting, done, seq, item, next, later };
    }

    resolveItem(sel, M) {
      if (!sel) return null;
      if (M.itemById[sel]) return M.itemById[sel];
      if (sel === 'ready') return { id: 'ready', kind: 'ready', name: 'Clean records', state: M.readyRows.length ? 'approve' : 'approved', keys: [], entries: M.readyRows };
      if (sel.startsWith('r:')) {
        const R = M.recByKey[sel.slice(2)];
        return R ? R.item : null;
      }
      return null;
    }

    goNext = () => {
      const Q = this.queue(this.model(), this.state);
      if (Q.next) this.select(Q.next.id); else this.openExport();
    };

    defer = (id) => {
      const d = Object.assign({}, this.state.deferred, { [id]: true });
      this.saveDeferred(d);
      const Q = this.queue(this.model(), Object.assign({}, this.state, { deferred: d }));
      this.setState({ deferred: d });
      // Move on to what is still answerable now; if this was the last such item, stay on it.
      const onward = Q.live.concat(Q.approve).find((it) => it.id !== id);
      if (onward) this.select(onward.id);
      this.toast('Set aside for later. It stays open, and anything that depends on it stays unapproved.');
    };

    renderVals() {
      const s = this.state;
      const set = (o) => this.setState(o);
      const M = this.model();
      const batch = (s.data && s.data.batch) || null;
      const me = (s.reviewer || '').trim();
      this._viewers = {};

      // ---- queue ----
      const Q = this.queue(M, s);
      const item = Q.item;
      const sel = item.id;
      const mk = (it) => ({
        name: it.name, why: it.why, cls: 'qi' + (sel === it.id ? ' on' : ''),
        dot: it.kind === 'cur' || it.kind === 'dates' ? '#3140B8' : it.kind === 'rec' ? '#A3261F' : '#B7791F',
        tag: Q.later(it) ? 'Later' : it.state === 'parked' ? 'Needs info' : '', tagOn: Q.later(it) || it.state === 'parked',
        pick: () => this.select(it.id),
      });
      const decideItems = Q.live.concat(Q.deferred).map(mk);
      const approveItems = Q.approve.map(mk);
      const waitingItems = Q.waiting.map(mk);
      const approvedItems = Q.done.map((it) => Object.assign(mk(it), {
        name: it.state === 'rejected' ? it.name + ' · rejected' : it.state === 'answered' ? it.name + ' · ' + it.why : it.name, why: '',
      }));
      const failedItems = M.failed.map(mk);

      const decLeft = Q.live.length + Q.deferred.length;
      const recordTotal = M.recs.length;
      const apprCount = M.recs.filter((R) => R.state === 'approved').length;
      const actionable = (item.state === 'decide' || item.state === 'approve' || item.state === 'parked') && !(item.kind === 'ready' && !M.readyRows.length);
      let headline, subline;
      if (Q.live.length > 0) {
        headline = plural(decLeft, 'decision') + ' left';
        subline = Q.deferred.length ? Q.deferred.length + ' set aside for later.' : Q.approve.length ? 'Then approve what’s ready.' : 'Answer in order; each one is saved as you go.';
      } else if (Q.deferred.length > 0) {
        headline = plural(Q.deferred.length, 'decision') + ' set aside';
        subline = 'Everything else is answered. These stay open until you decide.';
      } else if (Q.approve.length > 0) {
        headline = 'Ready to approve';
        subline = 'All questions answered.';
      } else if (Q.waiting.length > 0) {
        headline = 'Done for now';
        subline = plural(Q.waiting.length, 'record') + (Q.waiting.length === 1 ? ' is' : ' are') + ' waiting on more information. Everything else is decided.';
      } else if (recordTotal) {
        headline = apprCount === recordTotal ? 'All ' + recordTotal + ' approved' : 'Review complete';
        subline = apprCount === recordTotal ? 'Nothing left to review.' : apprCount + ' of ' + recordTotal + ' approved; the rest were rejected.';
      } else {
        headline = 'Nothing to review';
        subline = M.failed.length ? 'No records could be read from this batch.' : 'No records were found in this batch.';
      }
      const railBtnOn = !actionable;
      const railBtnLabel = Q.next ? 'Next: ' + Q.next.name : recordTotal ? 'Export' : 'Back to batches';
      const railBtn = Q.next || recordTotal ? this.goNext : this.goHome;

      const isReview = s.nav === 'review';
      const isDecision = s.screen === 'work' && isReview && item.kind === 'match';
      const isPane = s.screen === 'work' && isReview && !isDecision;
      const nav = (k) => 'nv' + (s.nav === k ? ' on' : '');

      // ---- panels ----
      const P = this.paneVals(isPane ? item : null, M, s, me, Q);
      const D = this.matchVals(isDecision ? item : null, M, s, Q);
      const W = this.sheetVals(M, s);
      const H = this.historyVals(M);
      const X = this.exportVals(M, W);
      const R = this.procVals(M, s, Q);

      const recentBatches = (s.batches || []).map((b) => {
        const noneRead = (b.document_count || 0) > 0 && b.failed_count === b.document_count;
        const st = noneRead && !BUSY.has(b.status) ? ['Nothing could be read', 'er'] : b.status === 'ready' ? (b.event_count ? ['In review', 'ok'] : ['Ready to review', 'm2'])
          : BUSY.has(b.status) ? ['Processing…', 'm3'] : b.status === 'failed' ? ['Failed', 'er'] : b.status === 'interrupted' ? ['Interrupted', 'wn'] : [humanize(b.status), 'm3'];
        const meta = [when(b.created_at), plural(b.document_count || 0, 'file'), b.synthetic_demo ? 'synthetic · recorded responses' : b.mode === 'live' ? 'live' : b.mode]
          .concat(b.failed_count ? [plural(b.failed_count, 'file') + ' couldn’t be read'] : []).filter(Boolean).join(' · ');
        return { title: b.name || b.batch_id, meta, status: st[0], tone: st[1], open: () => this.openBatch(b.batch_id, { tab: 'review' }) };
      });

      const reg = this._viewers;
      const expDocs = (s.expand || []).map((id) => (reg[id] ? Object.assign(this.docView('x:' + id, reg[id].d, Object.assign({}, reg[id].opts, { expanded: true })), { head: reg[id].opts.head || '' }) : null)).filter(Boolean);
      const staged = s.staged || [];

      return Object.assign({
        isHome: s.screen === 'home', isProc: s.screen === 'proc', isWork: s.screen === 'work',
        reviewer: s.reviewer, setReviewer: this.setReviewer, reviewerInitials: initials(s.reviewer),
        batchName: s.batchName, setBatchName: this.setBatchName, currency: s.currency, setCurrency: this.setCurrency,
        pickFiles: this.pickFiles, onFiles: this.onFiles, startDemo: this.startDemo,
        stagedOn: staged.length > 0, stagedOff: staged.length === 0,
        stagedRows: staged.map((f, i) => ({ name: f.name, size: f.size >= 1048576 ? (f.size / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(f.size / 1024)) + ' KB', drop: () => this.setState((p) => ({ staged: p.staged.filter((_, j) => j !== i) })) })),
        stagedTitle: plural(staged.length, 'file') + ' ready',
        startLabel: s.busy ? 'Uploading…' : 'Read ' + plural(staged.length, 'file'), startUpload: () => this.upload(this.state.staged), startOff: s.busy,
        clearStaged: () => this.setState({ staged: [] }),
        recentBatches, noRecent: recentBatches.length === 0,
        goHome: this.goHome,
        batchTitle: batch ? batch.name : '', batchLabel: batch ? batch.name : (s.status ? 'New batch' : ''),
        batchMode: batch ? (batch.synthetic_demo ? 'Synthetic demonstration · recorded responses' : batch.mode === 'live' ? 'Live processing' : humanize(batch.mode)) : '',
        exportBtnCls: X.allDone ? 'btn p' : 'btn', openExport: this.openExport,
        toggleLegend: () => set({ legend: !s.legend }), legend: s.legend,
        navR: nav('review'), navS: nav('sheet'), navF: nav('files'), navH: nav('history'),
        goReview: () => this.go({ nav: 'review', hovField: null, hovRow: null }), goSheet: () => this.go({ nav: 'sheet' }),
        goFiles: () => this.go({ nav: 'files' }), goHistory: () => this.go({ nav: 'history' }),
        decLeftText: decLeft > 0 ? decLeft + ' to decide' : Q.approve.length ? 'To approve' : Q.waiting.length ? Q.waiting.length + ' waiting' : recordTotal ? 'Done' : '–', rowCount: M.entries.length, histCount: H.length,
        fileCount: M.docs.length, filesTitle: plural(M.docs.length, 'file') + ' in this batch',
        isReview, isSheet: s.nav === 'sheet', isFiles: s.nav === 'files', isHistory: s.nav === 'history',
        headline, subline, railBtnOn, railBtnLabel, railBtn, goNext: this.goNext,
        hasDecide: decideItems.length > 0, decideItems, hasApprove: approveItems.length > 0, approveItems, hasWaiting: waitingItems.length > 0, waitingItems,
        hasApproved: approvedItems.length > 0, approvedItems, failedOn: failedItems.length > 0, failedItems,
        apprCount, recordTotal, apprPct: (recordTotal ? Math.round((apprCount / recordTotal) * 100) : 0) + '%',
        isDecision, isPane,
        hist: H, histEmpty: H.length === 0, fileRows: this.fileRows(M, Q),
        stopClick: (e) => e.stopPropagation(),
        expandOn: expDocs.length > 0, expDocs, expCols: 'repeat(' + Math.max(expDocs.length, 1) + ',minmax(0,1fr))', closeExpand: () => set({ expand: null }),
        toastOn: !!s.toast, toast: s.toast || '',
      }, R, P, D, W, X);
    }

    // ---------------------------------------------------------------- source documents

    /** Evidence marks for one field: where its value was read. A calculated value
     *  has no printed location, so its marks are the values it was calculated from. */
    fieldMarks(f, rec, tone, key, anchoredOnly) {
      if (!f) return [];
      const byPath = {};
      (rec.fields || []).forEach((x) => { byPath[x.path] = x; });
      (rec.children || []).forEach((c) => (c.fields || []).forEach((x) => { byPath[x.path] = x; }));
      const out = [];
      const add = (field) => {
        if (!field) return;
        const raw = (field.observation && field.observation.raw_text) || null;
        const anchored = (field.verdict && field.verdict.supporting_evidence) || [];
        // On a comparison card only the line the value itself sits on is marked, not every line cited for context.
        const ids = new Set(anchoredOnly && anchored.length ? anchored : anchored.concat((field.observation && field.observation.evidence_refs) || []));
        ids.forEach((eid) => out.push({ eid, tone, key, raw }));
      };
      if (f.kind === 'derived') (((f.verdict && f.verdict.resolution && f.verdict.resolution.input_fields) || [])).forEach((p) => add(byPath[p]));
      else add(f);
      return out;
    }

    /** The original document — every page image, or the original text with its spacing —
     *  with marks drawn only where the stored evidence gives a position. Text documents are
     *  marked by character span, PDFs by the native text line's box, photographs by an OCR
     *  line box (dashed when it was matched to the reader's quote by resemblance). Evidence
     *  with no position is quoted beside the page instead; no box is ever made up. */
    docView(id, d, opts) {
      const s = this.state;
      const o = opts || {};
      const marks = o.marks || [];
      const focus = o.focus || null;
      this._viewers[id] = { d, opts: o };
      const V = {
        id, name: d ? d.filename : '', meta: '', isImg: false, isText: false, isFail: false, isWait: false, waitText: '',
        pages: [], segs: [], mailOn: false, mail: [], noteOn: false, note: '', quotesOn: false, quotes: [], focusKey: '',
        pagesStyle: '', textStyle: '', zoomPct: '100%', zoomIn: () => {}, zoomOut: () => {}, expand: () => {},
        toolsOn: false, expandBtnOn: false, boxCls: 'dv' + (o.expanded ? ' dv-x' : '') + (o.tall ? ' dv-tall' : ''),
      };
      if (!d) return V;
      const src = d.source;
      const pages = d.pages || [];
      V.meta = d.status === 'failed' ? 'couldn’t be processed'
        : mediaLabel(src && src.media_type) + ' · ' + plural((src && src.page_count) || pages.length || 0, 'page');
      const ev = {};
      (d.evidence || []).forEach((e) => { ev[e.evidence_id] = e; });
      const live = marks.filter((m) => ev[m.eid]);
      const clsOf = (tones, keys, extra) => {
        const on = focus ? keys.has(focus) : null;
        // "note" marks only matter on their own; on a line that also matches or conflicts they add nothing.
        const shown = [...tones].filter((t) => t !== 'note' || tones.size === 1);
        return ['hl'].concat(shown.map((t) => 'hl-' + t), extra || [], on === true ? ['on'] : on === false ? ['dim'] : []).join(' ');
      };
      // data-hl 2 = bring into view first: the focused evidence, or the amount when nothing is focused.
      const level = (keys) => (focus ? (keys.has(focus) ? '2' : '0') : o.prime && keys.has(o.prime) ? '2' : '1');
      const unplaced = new Map();
      const shown = pages.filter((p) => p.display);
      let approxShown = false;
      let z = s.zoom[id] || 1;
      const tools = () => {
        const step = (delta) => () => this.setState((p) => ({ zoom: Object.assign({}, p.zoom, { [id]: clamp(Math.round((z + delta) * 100) / 100, 0.5, 4) }) }));
        V.toolsOn = true;
        V.zoomIn = step(z >= 2 ? 0.5 : 0.25);
        V.zoomOut = step(z > 2 ? -0.5 : -0.25);
        V.zoomPct = Math.round(z * 100) + '%';
        V.expandBtnOn = !o.expanded;
        V.expand = () => this.setState({ expand: o.group || [id] });
      };

      if (shown.length) {
        V.isImg = true;
        const merged = new Map();
        live.forEach((m) => {
          let x = merged.get(m.eid);
          if (!x) { x = { e: ev[m.eid], tones: new Set(), keys: new Set(), placed: false }; merged.set(m.eid, x); }
          x.tones.add(m.tone);
          x.keys.add(m.key);
        });
        let minL = 100;
        let maxR = 0;
        V.pages = shown.map((pg) => {
          const boxes = [];
          merged.forEach((x) => {
            const e = x.e;
            if (e.page !== pg.page) return;
            let box = boxFor(e, pg);
            let approx = !!box && box.precision === 'approximate';
            if (!box && e.approximate_location) { box = boxFor({ region: e.approximate_location.region }, pg); approx = !!box; }
            if (!box) return;
            x.placed = true;
            if (approx && (!focus || x.keys.has(focus))) approxShown = true;
            minL = Math.min(minL, box.left);
            maxR = Math.max(maxR, box.left + box.width);
            boxes.push({
              cls: clsOf(x.tones, x.keys, ['hl-box'].concat(approx ? ['hl-approx'] : [])), hl: level(x.keys),
              style: 'left:' + box.left.toFixed(2) + '%;top:' + box.top.toFixed(2) + '%;width:' + box.width.toFixed(2) + '%;height:' + box.height.toFixed(2) + '%',
              title: approx ? 'Approximate position' : '',
            });
          });
          return {
            url: bu(s.batchId, '/sources/' + enc(d.source_id) + '/representations/' + enc(pg.display.representation_id)),
            w: pg.display.width || '', h: pg.display.height || '', alt: 'Page ' + pg.page + ' of ' + d.filename, boxes,
          };
        });
        merged.forEach((x, eid) => { if (!x.placed) unplaced.set(eid, x); });
        // Fit the marked evidence to the frame when it is narrower than the page (side-by-side cards only).
        if (!s.zoom[id] && o.autoZoom && maxR > minL) z = clamp(Math.floor(1000 / (maxR - minL + 12)) / 10, 1, 1.6);
        V.pagesStyle = 'width:' + Math.round(z * 100) + '%';
        tools();
      } else if (d.status === 'failed' || d.status === 'interrupted' || !src) {
        V.isFail = true;
      } else {
        const t = s.texts[d.source_id];
        if (!t) { this.ensureText(d.source_id); V.isWait = true; V.waitText = 'Loading the document…'; }
        else if (t.error) { V.isWait = true; V.waitText = 'The document text couldn’t be loaded.'; }
        else {
          V.isText = true;
          const em = (src && src.media_type === 'message/rfc822' && (src.email || t.email)) || null;
          if (em) {
            V.mail = [['From', em.sender], ['To', (em.recipients || []).join(', ')], ['Date', em.sent_at ? when(em.sent_at) : ''], ['Subject', em.subject]]
              .filter((x) => x[1]).map((x) => ({ k: x[0], v: x[1] }));
            V.mailOn = V.mail.length > 0;
          }
          const placed = new Set();
          const tp = t.pages || [];
          tp.forEach((p, pi) => {
            const text = String(p.text || '').slice(0, MAX_TEXT_CHARS);
            const ranges = [];
            live.forEach((m) => {
              const e = ev[m.eid];
              if (e.representation_id !== p.representation_id || e.char_start == null || e.char_end == null || e.char_start >= text.length) return;
              placed.add(m.eid);
              const line = text.slice(e.char_start, e.char_end);
              const i = m.raw ? line.indexOf(m.raw) : -1;
              // The exact characters when the printed value occurs once on its line; otherwise the whole line.
              if (i >= 0 && line.indexOf(m.raw, i + 1) < 0) ranges.push({ a: e.char_start + i, b: e.char_start + i + m.raw.length, m });
              else ranges.push({ a: e.char_start, b: Math.min(e.char_end, text.length), m });
            });
            const cuts = [...new Set([0, text.length].concat(...ranges.map((r) => [r.a, r.b])))].sort((x, y) => x - y);
            for (let i = 0; i < cuts.length - 1; i++) {
              const a = cuts[i];
              const b = cuts[i + 1];
              const cov = ranges.filter((r) => r.a <= a && r.b >= b);
              if (!cov.length) { V.segs.push({ t: text.slice(a, b), cls: '', hl: '0' }); continue; }
              const tones = new Set(cov.map((r) => r.m.tone));
              const keys = new Set(cov.map((r) => r.m.key));
              V.segs.push({ t: text.slice(a, b), cls: clsOf(tones, keys), hl: level(keys) });
            }
            if (String(p.text || '').length > MAX_TEXT_CHARS) V.segs.push({ t: '\n… the rest of this document is not shown here', cls: 'm3', hl: '0' });
            if (pi < tp.length - 1) V.segs.push({ t: '\n\n', cls: '', hl: '0' });
          });
          if (!V.segs.length) V.segs.push({ t: 'No text is stored for this document.', cls: 'm3', hl: '0' });
          live.forEach((m) => { if (!placed.has(m.eid) && !unplaced.has(m.eid)) unplaced.set(m.eid, { e: ev[m.eid], keys: new Set([m.key]) }); });
          V.textStyle = 'font-size:' + (11.5 * z).toFixed(1) + 'px';
          tools();
        }
      }

      const quotes = [];
      unplaced.forEach((x) => {
        if (focus && !x.keys.has(focus)) return;
        const text = x.e.text || x.e.reported_text || '';
        if (text && !quotes.some((q) => q.text === text)) quotes.push({ text });
      });
      const notes = [];
      if (quotes.length) notes.push('No position on the page is recorded for ' + (quotes.length === 1 ? 'this' : 'these') + '. The reader reported seeing:');
      else if (approxShown) notes.push('Dashed outline: approximate position. It marks the scanned line that reads most like what the reader reported.');
      else if (o.note) notes.push(o.note);
      V.note = notes.join(' ');
      V.noteOn = !!V.note;
      V.quotes = quotes;
      V.quotesOn = quotes.length > 0;
      V.focusKey = [d.source_id, focus || '', live.map((m) => m.eid + m.tone).join(','), z, V.isText ? 't' : V.isImg ? 'i' : 'w'].join('|');
      return V;
    }

    /** After each render, bring newly marked evidence into view inside its own frame. */
    componentDidUpdate() {
      document.querySelectorAll('.dv-scroll').forEach((el) => {
        const key = el.getAttribute('data-focus') || '';
        if (el.__fk === key) return;
        const target = el.querySelector('[data-hl="2"]') || el.querySelector('[data-hl="1"]');
        if (!target) { el.__fk = key; if (!el.querySelector('[data-hl]')) return; el.scrollTop = 0; el.scrollLeft = 0; return; }
        const tr = target.getBoundingClientRect();
        const er = el.getBoundingClientRect();
        if (!tr.height || !er.height) return; // not laid out yet; the next render tries again
        el.__fk = key;
        el.scrollTop += (tr.top - er.top) - Math.max(12, (er.height - tr.height) / 2);
        // Keep the left edge of the document in view whenever the mark fits beside it.
        const x = el.scrollLeft + (tr.left - er.left);
        el.scrollLeft = x + tr.width <= er.width - 12 ? 0 : x - Math.max(12, (er.width - tr.width) / 2);
      });
    }

    // ---------------------------------------------------------------- record pane

    fieldRows(R, s, me) {
      const rec = R.rec;
      const cur = recCurrency(rec, R.sum);
      const main = [];
      const minor = [];
      (rec.fields || []).forEach((f) => {
        const k = KIND[f.kind] || [humanize(f.kind), 'k-o'];
        const name = fieldLabel(f.name, rec.record_type);
        const empty = curVal(f) == null && !(f.kind === 'ambiguous' && (f.candidates || []).length);
        if (empty && !f.required && f.name !== 'currency') { if (f.kind !== 'absent') minor.push(name.toLowerCase()); return; }
        if (f.kind === 'absent' && !f.required && f.name !== 'currency') return;
        let label = k[0];
        let value;
        if (f.kind === 'ambiguous' && (f.candidates || []).length) value = f.candidates.map((c) => formatValue(f.name, c, cur) || c).join(' or ');
        else value = formatValue(f.name, curVal(f), cur);
        if (value == null) value = f.kind === 'unreadable' ? 'unreadable' : f.kind === 'absent' ? 'Not shown' : f.kind === 'unresolved' ? 'Withdrawn' : 'Unclear';
        let note = '';
        const raw = f.observation && f.observation.raw_text;
        if (f.kind === 'derived') {
          const inputs = ((f.verdict && f.verdict.resolution && f.verdict.resolution.input_fields) || []).map((p) => inputLabel(p, rec));
          note = inputs.length ? [...new Set(inputs)].join(' + ') : 'calculated';
        } else if (f.kind === 'human_corrected') {
          const c = lastCorrection(f);
          const first = (f.corrections || [])[0];
          if (c && c.actor && c.actor !== me) label = 'Corrected by ' + c.actor;
          const was = first && first.old_value != null ? formatValue(f.name, first.old_value, cur) : blankLabel(f);
          note = (f.candidates || []).length > 1 && raw ? 'printed “' + raw + '”' : 'was ' + was;
          if ((f.candidates || []).length > 1) label = c && c.actor && c.actor !== me ? 'Chosen by ' + c.actor : 'Chosen by you';
        } else if (f.kind === 'assumed') {
          const a = (f.assumptions || [])[0];
          note = a && a.authority === 'batch_policy' ? 'batch setting' : 'declared';
        } else if (f.kind === 'inherited') note = 'from the statement header';
        else if (f.kind === 'ambiguous' && raw) note = 'printed “' + raw + '”';
        if (f.name === 'payment_state' && ((R.entry && R.entry.flags) || []).includes('PAYMENT_NOT_ESTABLISHED')) {
          note = (raw ? 'read from “' + raw + '” · ' : '') + 'not counted as paid';
          label = 'Reader’s interpretation';
        }
        if (f.name === 'amount_paid' && ((R.entry && R.entry.flags) || []).includes('PAYMENT_NOT_ESTABLISHED')) note = 'from the same wording · not counted as paid';
        const selected = s.hovField === f.path;
        const row = {
          label: name, value, vcls: VC[f.kind] || '', kind: label, kcls: k[1], note,
          rowCls: 'fr' + (selected ? ' on' : ''),
          select: () => this.setState({ hovField: selected ? null : f.path, edit: null }),
        };
        if (selected) Object.assign(row, this.editVals(R, f, name, cur, s));
        main.push(row);
      });
      return { main, minor };
    }

    /**
     * Correcting one read value by hand. Amounts, dates and plain text only: coded values
     * (currency, payment state and method) have their own questions or none. The server
     * re-checks the whole document after a correction, so nothing here decides validity.
     */
    editVals(R, f, name, cur, s) {
      if (f.name === 'currency' || NO_HAND_EDIT.has(f.name)) return {};
      const low = name.toLowerCase();
      const closed = R.state === 'approved' || R.state === 'rejected';
      if (closed) return { editOn: true, editLocked: true, editHint: (R.state === 'approved' ? 'Approved' : 'Rejected') + '. Withdraw that first to correct a value.' };
      const kind = isDateName(f.name) ? 'date' : isAmountName(f.name) ? 'amount' : 'text';
      const now = curVal(f) == null ? '' : String(curVal(f));
      const editing = !!s.edit && s.edit.path === f.path;
      if (!editing) {
        return {
          editOn: true, editIdle: true, editHint: 'if it doesn’t match the original',
          editStart: () => this.setState({ edit: { path: f.path, value: now } }),
        };
      }
      const typed = String(s.edit.value || '').trim();
      const clean = kind === 'amount' ? typed.replace(/[$,\s]/g, '').replace(/^−/, '-') : typed;
      const ok = kind === 'amount' ? /^-?\d+(\.\d{1,2})?$/.test(clean)
        : kind === 'date' ? /^\d{4}-\d{2}-\d{2}$/.test(clean)
        : clean.length > 0 && clean.length <= 200;
      const value = kind === 'amount' && ok ? Number(clean).toFixed(2) : clean;
      const same = ok && (kind === 'amount' ? now !== '' && Number(now) === Number(value) : value === now);
      const confirmed = R.links.some((l) => l.status === 'confirmed');
      return {
        editOn: true, editing: true, editLabel: 'Correct ' + low, editDraft: s.edit.value,
        editType: kind === 'date' ? 'date' : 'text', editPh: kind === 'amount' ? '0.00' : '',
        editBad: !ok || same,
        editNote: confirmed ? 'Saving withdraws the confirmed match; you’ll be asked about it again.' : 'The value read by the system stays in History.',
        editInput: (e) => this.setState({ edit: { path: f.path, value: e.target.value } }),
        editWhy: (e) => this.setState({ teaWhy: e.target.value }),
        editCancel: () => this.setState({ edit: null }),
        editSave: () => {
          if (!ok || same) return;
          const shown = formatValue(f.name, value, cur) || value;
          this.correct(R, f, value, s.teaWhy || TEA_REASONS[0], name + ' corrected to ' + shown + '. The document was re-checked.')
            .then(() => this.setState({ edit: null }));
        },
      };
    }

    checkRows(R) {
      const rows = [];
      const rec = R.rec;
      (rec.checks || []).forEach((c) => {
        if (c.status === 'not_applicable') return;
        const label = CHECK_TEXT[c.check_id];
        if (c.status === 'pass') rows.push({ g: '✓', cls: 'ok', t: label ? label + '.' : c.explanation });
        else if (c.status === 'fail') {
          const detail = c.observed != null && c.expected != null ? ' (document says ' + c.observed + ', arithmetic gives ' + c.expected + ')' : '';
          rows.push({ g: '!', cls: 'er', t: (label ? 'Doesn’t agree: ' + label.charAt(0).toLowerCase() + label.slice(1) : c.explanation) + detail + '.' });
        } else if (CORE_CHECKS.has(c.check_id)) rows.push({ g: '?', cls: 'wn', t: label ? 'Couldn’t check: ' + label.charAt(0).toLowerCase() + label.slice(1) + '.' : c.explanation });
      });
      const once = (rec.fields || []).filter((f) => f.verdict && f.verdict.support === 'model_reported');
      const media = (R.doc && R.doc.source && R.doc.source.media_type) || '';
      if (once.length && media.startsWith('image/')) rows.push({ g: '–', cls: 'm3', t: 'Read from the image in a single pass. A second, independent scan couldn’t confirm every value, so compare with the picture.' });
      else if (once.length) {
        // On a text or PDF source the wording is there to check; what isn't copied from it is the reader's interpretation.
        const names = once.map((f) => fieldLabel(String(f.path).split('/').pop(), rec.record_type).toLowerCase());
        rows.push({ g: '–', cls: 'm3', t: cap(names.join(' and ')) + (names.length === 1 ? ' is' : ' are') + ' the reader’s interpretation of the wording, not a value copied from the document. Check the highlighted line.' });
      }
      const flags = new Set((R.entry && R.entry.flags) || []);
      Object.keys(ENTRY_INFO).forEach((code) => { if (flags.has(code)) rows.push({ g: '–', cls: 'm3', t: ENTRY_INFO[code] }); });
      if (!rows.length) rows.push({ g: '–', cls: 'm3', t: 'No automatic checks applied to this record.' });
      return rows;
    }

    /** One "month first or day first?" row for a record whose date reads two ways. */
    dateRow(R, M, s) {
      const f = R.dateF;
      const cands = f.candidates || [];
      const raw = (f.observation && f.observation.raw_text) || cands.join(' / ');
      const chosen = curVal(f);
      const digits = (String(raw).match(/\d+/g) || []).map(Number);
      const order = (iso) => {
        const p = parseIso(iso);
        if (!p || digits.length < 2) return null;
        return digits[0] === p.m && digits[1] === p.d ? 'mf' : digits[0] === p.d && digits[1] === p.m ? 'df' : null;
      };
      const pick = (iso) => () => {
        if (chosen === iso) { this.toast('That date is already chosen.'); return; }
        this.correct(R, f, iso, 'Chosen from the two readings of the printed date “' + raw + '”', 'Date saved as ' + dLong(iso) + '.');
      };
      const opt = (iso) => {
        const ord = order(iso);
        return {
          iso, ord, label: dLong(iso), hint: ord === 'mf' ? 'month first' : ord === 'df' ? 'day first' : 'another reading',
          cls: 'opt' + (chosen && chosen === iso ? ' on' : ''), run: pick(iso),
        };
      };
      // The same reading always sits on the same side, whatever order the candidates arrive in.
      const pair = [opt(cands[0]), opt(cands[1])].sort((a, b) => (a.ord === 'mf' ? 0 : 1) - (b.ord === 'mf' ? 0 : 1));
      const bank = R.links.filter((l) => OPEN_LINK.has(l.status) || l.status === 'confirmed').map((l) => (l.features || {}).bank_date).find(Boolean);
      const confirmed = R.links.some((l) => l.status === 'confirmed');
      const notes = [];
      if (bank) notes.push('Its possible bank line is dated ' + dLong(bank) + '.');
      if (confirmed) notes.push('Changing this date withdraws the confirmed match, and you’ll be asked about it again.');
      else if (chosen && R.state === 'approved') notes.push('Already approved. Changing the date is recorded as a new correction.');
      const on = s.dateRow === R.key;
      return {
        key: R.key, R, f, raw, file: R.doc.filename, name: R.name, optA: pair[0], optB: pair[1],
        done: chosen != null, note: notes.join(' '), noteOn: notes.length > 0,
        cls: 'drow' + (on ? ' on' : ''), show: () => this.setState({ dateRow: R.key }),
      };
    }

    paneVals(item, M, s, me, Q) {
      const none = () => {};
      const V = {
        pType: '', pTitle: '', pLead: '', notices: [], fields: [], checks: [], hasFields: false, techLine: '', changeLine: 'None yet.',
        minorOn: false, minorText: '',
        doc: this.docView('pane', null, null),
        iCur: false, curCode: '', curType: none, curHint: '', curHintOn: false, curRows: [], curOpen: false, curDeclare: none, curDeclareLabel: '', curOff: true,
        curDone: false, curDoneText: '', curCanUndo: false, curUndo: none,
        iDates: false, dateBulkOn: false, dateBulk: [], dateRows: [],
        iAmt: false, amtEyebrow: '', amtShown: '', amtShownNote: '', amtMathOn: false, amtMath: [], amtCalc: '', amtAssume: '', amtUnknown: '',
        amtIdle: false, amtFixing: false, amtDone: false, amtDoneText: '', amtFix: s.teaFix, amtFixBad: true, amtLabel: 'Total',
        amtFixLabel: '', amtCanCancel: false,
        amtStartFix: none, amtCancelFix: none, amtType: none, amtReason: none, amtSaveFix: none,
        iWatch: false, watchTitle: '', watchItems: [],
        iFailed: false, iReady: false, readyEmpty: false, readyHasRows: false, readyRows: [], readyCount: 0, readyTotal: 0,
        readyEmptyTitle: '', readyEmptyText: '',
        barOn: false, barApprove: false, barParked: false, barApproved: false, barAnswered: false, barLater: false,
        approveLabel: 'Approve', approveOff: true, approveWhy: '', answeredText: '',
        doApprove: none, doInfo: none, doReject: none, doWithdrawState: none, doWithdraw: none, doLater: none,
        parkedText: '', approvedBanner: '',
      };
      if (!item) return V;
      const kind = item.kind;
      const openState = item.state === 'decide';
      V.doLater = () => this.defer(item.id);
      const curNotice = (R) => (R.needsCur && M.itemById.cur ? [{ text: 'This record prints no currency. Declare the batch currency first.', actLabel: 'Batch currency', act: () => this.select('cur'), hasAct: true }] : []);

      if (kind === 'failed') {
        const d = item.doc;
        Object.assign(V, {
          doc: this.docView('pane', d, {}), iFailed: true, pType: docTypeLabel(d) === 'Unknown' ? 'File' : docTypeLabel(d), pTitle: d.filename,
          pLead: d.status === 'interrupted' ? 'Processing stopped before this file was finished, so nothing was read from it.' : 'This file couldn’t be opened, so nothing was read from it.',
          techLine: 'source ' + d.source_id + (d.error ? ' · ' + d.error.code + ' · ' + (d.error.message || '') : ''),
        });
        return V;
      }

      if (kind === 'ready') {
        const rows = M.readyRows;
        let count = 0;
        V.readyRows = rows.map((e) => {
          const m = (e.members || []).filter(Boolean)[0] || {};
          const inc = !s.excl[e.entry_id];
          if (inc) count += 1;
          const firstKey = (e.source_records || [])[0] ? refKey(e.source_records[0]) : null;
          return {
            id: e.entry_id, name: m.counterparty || e.description || m.filename || 'Record',
            sub: roleName(m.record_type) + ' · ' + dShort(e.entry_date) + (m.filename ? ' · ' + m.filename : ''),
            amt: money(e.signed_amount, e.currency), inc,
            enter: () => this.setState({ hovRow: firstKey }), leave: none,
            tog: () => this.setState((p) => ({ excl: Object.assign({}, p.excl, { [e.entry_id]: !p.excl[e.entry_id] }) })),
          };
        });
        V.readyCount = count;
        V.readyTotal = rows.length;
        V.readyEmpty = rows.length === 0;
        V.readyHasRows = rows.length > 0;
        V.iReady = true;
        V.pType = 'Clean records';
        const nothing = M.recs.length === 0;
        V.pTitle = rows.length ? plural(rows.length, 'record') + (rows.length === 1 ? ' looks clean' : ' look clean') : nothing ? 'No records in this batch' : 'No clean records waiting';
        V.pLead = rows.length ? 'Every check passed and nothing needed a question. Clean means nothing unusual was found, not that it’s proven correct. Point at a row to see its source.' : '';
        V.readyEmptyTitle = nothing ? 'Nothing was read from this batch' : M.readyApproved.length ? 'Clean records are approved' : 'Nothing waiting here';
        V.readyEmptyText = nothing ? (M.failed.length ? plural(M.failed.length, 'file') + ' couldn’t be opened, so there is nothing to review or export. Add a readable copy in a new batch.' : 'No financial records were found in these files.')
          : Q.next ? 'Continue with what’s still open.' : 'Nothing is left to review. You can export when you’re ready.';
        const hk = (s.hovRow && M.recByKey[s.hovRow] ? s.hovRow : null) || (rows[0] && rows[0].source_records[0] ? refKey(rows[0].source_records[0]) : null);
        const HR = hk ? M.recByKey[hk] : null;
        if (HR) {
          const af = fieldOf(HR.rec, primaryAmount(HR.rec, HR.sum).name);
          V.doc = this.docView('pane', HR.doc, { marks: this.fieldMarks(af, HR.rec, 'sel', 'f') });
        }
        if (rows.length) {
          const chosen = rows.filter((e) => !s.excl[e.entry_id]);
          Object.assign(V, {
            barOn: true, barApprove: true, approveLabel: 'Approve ' + plural(count, 'record'), approveOff: count === 0,
            approveWhy: count === 0 ? 'Select at least one record.' : 'To park or reject one, open it from Files.',
            doApprove: () => this.runApproval(chosen, 'approve', plural(chosen.length, 'record') + ' approved.'),
            infoOff: true,
          });
        }
        return V;
      }

      if (kind === 'cur') {
        const all = item.recs;
        const missing = item.missing;
        const typed = (s.currency || '').trim().toUpperCase();
        const suggested = M.printedCodes.length === 1 ? M.printedCodes[0] : '';
        const code = M.declaredCode || typed || (s.curTouched ? '' : suggested);
        const valid = /^[A-Z]{3}$/.test(code);
        const hk = (s.hovRow && M.recByKey[s.hovRow] && all.includes(M.recByKey[s.hovRow]) ? s.hovRow : null) || (all[0] && all[0].key);
        const HR = hk ? M.recByKey[hk] : null;
        if (HR) V.doc = this.docView('pane', HR.doc, { note: 'No currency symbol or code was found on this document.' });
        Object.assign(V, {
          iCur: true, pType: 'Batch question · answer once', pTitle: 'What currency is this batch in?',
          pLead: missing.length ? plural(missing.length, 'record') + ' print' + (missing.length === 1 ? 's' : '') + ' amounts with no currency symbol or code. Declare it once here and it applies to all of them, marked as declared rather than read.'
            : (M.declaredCode || 'A currency') + ' is declared for ' + plural(all.length, 'record') + ' that print no currency.',
          curCode: code, curType: (e) => this.setState({ currency: String(e.target.value || '').toUpperCase().slice(0, 3), curTouched: true }),
          curHint: suggested && missing.length ? 'Other documents in this batch print ' + suggested + '. That is a hint, not proof that these do too.' : '',
          curOpen: missing.length > 0, curDone: missing.length === 0,
          curDeclareLabel: 'Declare ' + (valid ? code : 'currency') + ' for ' + plural(missing.length, 'record'), curOff: !valid,
          curDoneText: (M.declaredCode || code) + ' declared for ' + plural(all.length, 'record') + '. They show it as declared, not read.',
          curCanUndo: M.declaredInReview && !M.settings.locked,
        });
        V.curHintOn = !!V.curHint;
        V.curRows = all.map((x) => {
          const pa = primaryAmount(x.rec, x.sum);
          return {
            file: x.doc.filename, name: x.name, amt: pa.value != null ? plainSigned(pa.value) : '—',
            cls: 'drow' + (x.key === hk ? ' on' : ''), show: () => this.setState({ hovRow: x.key }),
          };
        });
        V.curDeclare = () => {
          if (!valid) { this.toast('A currency is a three-letter code, such as USD.'); return; }
          this.declareCurrency(item, code);
        };
        V.curUndo = () => this.act(async () => {
          const r = await call(bu(this.state.batchId, '/settings'), { method: 'PUT', json: { currency: null, declared_by: this.state.reviewer.trim() } });
          if (!r.ok) throw apiError(r);
          this.toast('Currency declaration removed. History keeps a note of it.');
        });
        V.barOn = true;
        V.barLater = openState;
        V.barAnswered = !openState;
        V.answeredText = 'Answered. ' + (V.curCanUndo ? 'You can still remove it until the first approval or correction.' : 'It can’t be changed here now that review has started; correct a record’s currency instead.');
        if (missing.length && M.settings.locked) V.notices = [{ text: 'Review has already started, so this is saved as a correction on each record instead of a batch setting.', hasAct: false }];
        return V;
      }

      if (kind === 'dates') {
        const rows = item.recs.map((R) => this.dateRow(R, M, s));
        const focusKey = (s.dateRow && rows.find((r) => r.key === s.dateRow) ? s.dateRow : null) || (rows.find((r) => !r.done) || rows[0]).key;
        rows.forEach((r) => { r.cls = 'drow' + (r.key === focusKey ? ' on' : ''); });
        const FR = M.recByKey[focusKey];
        V.doc = this.docView('pane', FR.doc, { marks: this.fieldMarks(FR.dateF, FR.rec, 'conf', 'f'), focus: 'f' });
        const open = rows.filter((r) => !r.done);
        const bulk = [];
        if (open.length > 1) {
          [['mf', 'Month first'], ['df', 'Day first']].forEach(([ord, label]) => {
            const picks = open.map((r) => ({ r, o: [r.optA, r.optB].find((x) => x.ord === ord) })).filter((x) => x.o);
            if (picks.length !== open.length) return;
            bulk.push({
              label: label + (open.length === 2 ? ' for both' : ' for all ' + open.length), eg: picks.map((x) => dShort(x.o.iso)).join(', '),
              run: () => this.act(async () => {
                let applied = 0;
                let refusal = null;
                for (const x of picks) {
                  const res = await this.postEvent({
                    type: 'correction', record: x.r.R.rec.ref, field: x.r.f.path, expected_revision: x.r.R.rec.revision, old_value: null, new_value: x.o.iso,
                    reason: 'Reviewer chose ' + label.toLowerCase() + ' for every date in this batch that reads two ways; printed “' + x.r.raw + '”',
                  });
                  if (res.outcome === 'applied') applied += 1; else refusal = refusal || res;
                }
                this.toast(refusal ? eventOutcomeMessage(refusal) : plural(applied, 'date') + ' saved as ' + label.toLowerCase() + '.');
              }),
            });
          });
        }
        Object.assign(V, {
          iDates: true, pType: rows.length === 1 ? 'Question' : 'Batch question', pTitle: rows.length === 1 ? 'One date reads two ways' : rows.length + ' dates read two ways',
          pLead: rows.length === 1 ? 'It is printed as numbers only, so the month and the day can’t be told apart. Nothing is assumed: pick the reading. Your choice is saved as your correction.'
            : 'Each is printed as numbers only, so the month and the day can’t be told apart. Nothing is assumed: pick the reading for each, or apply one order to all. Each choice is saved as your correction.',
          dateRows: rows, dateBulk: bulk, dateBulkOn: bulk.length > 0,
          barOn: true, barLater: openState, barAnswered: !openState,
          answeredText: 'All chosen. To change one, pick its other reading.',
        });
        if (item.recs.some((R) => R.needsCur) && M.itemById.cur && M.itemById.cur.state === 'decide') {
          V.notices = [{ text: 'The batch currency is still open. It’s best answered first: it can only be set for the whole batch before any other decision is saved.', actLabel: 'Batch currency', act: () => this.select('cur'), hasAct: true }];
        }
        return V;
      }

      // ---- one record ----
      const R = item.R;
      const rec = R.rec;
      const d = R.doc;
      const cur = recCurrency(rec, R.sum);
      const allFields = (rec.fields || []).concat(...(rec.children || []).map((c) => c.fields || []));
      const focusF = s.hovField ? allFields.find((f) => f.path === s.hovField) : null;
      const autoF = !focusF ? (R.amountF && (R.needsAmt || R.calcAmt) ? R.amountF : R.needsDate ? R.dateF : null) : null;
      const shownF = focusF || autoF;
      let note = '';
      if (shownF) {
        if (shownF.kind === 'derived') note = 'A calculated value has no printed position. The figures it was calculated from are marked instead.';
        else if (shownF.kind === 'absent') note = 'This field isn’t on the document.';
        else if (shownF.kind === 'assumed') note = 'A declared value isn’t read from the page.';
        // A hand-typed value is not on the page: the mark is where the original reading came from.
        else if (shownF.kind === 'human_corrected' && (shownF.candidates || []).length < 2 && this.fieldMarks(shownF, rec, 'sel', 'f').length) note = 'The mark shows what was originally read. Your correction is not on the document.';
        else if (!this.fieldMarks(shownF, rec, 'sel', 'f').length) note = shownF.kind === 'unreadable' || shownF.kind === 'unknown' ? 'This value couldn’t be read, so there is nothing to point to.' : 'No evidence is linked to this field.';
      }
      V.doc = this.docView('pane', d, { marks: shownF ? this.fieldMarks(shownF, rec, 'sel', 'f') : [], focus: shownF ? 'f' : null, note, page: ((rec.attributes || {}).pages || [])[0] || 1 });
      const FR = this.fieldRows(R, s, me);
      V.fields = FR.main;
      V.hasFields = FR.main.length > 0;
      V.minorOn = FR.minor.length > 0;
      V.minorText = 'Not found or not readable on the document: ' + FR.minor.join(', ') + '.';
      V.checks = this.checkRows(R);
      const parts = [];
      (rec.fields || []).forEach((f) => (f.corrections || []).forEach((c) => {
        parts.push(fieldLabel(f.name, rec.record_type) + ' set to ' + (formatValue(f.name, c.new_value, cur) || 'blank') + ' by ' + (c.actor === me ? 'you' : c.actor) + (c.reason ? ' (' + c.reason + ')' : ''));
      }));
      V.changeLine = parts.length ? parts.join('; ') + '.' : 'None yet.';
      const reasons = [].concat(...(rec.routings || []).filter((r) => r.policy_id === M.policy).map((r) => r.reasons || []));
      V.techLine = ['record ' + rec.record_id, 'route ' + R.route, 'revision ' + rec.revision].concat(reasons.length ? ['reasons ' + reasons.join(', ')] : []).join(' · ');
      const type = rec.record_type;
      const media = d.source && d.source.media_type;
      const entry = R.entry;
      const tk = entry && entry.transaction_kind;
      V.pType = (type === 'receipt' ? (media && media.startsWith('image/') ? 'Receipt · photo' : d.extraction && d.extraction.document_type === 'email_receipt' ? 'Receipt · forwarded email' : 'Receipt')
        : type === 'invoice' ? 'Invoice' : type === 'bank_line' ? 'Bank statement line' : humanize(type)) + ' · ' + d.filename;
      V.pTitle = R.name;
      const pa = primaryAmount(rec, R.sum);
      const pd = primaryDate(rec, R.sum);
      const lead = [];
      if (pa.value != null) lead.push(money(type === 'bank_line' ? pa.value : Math.abs(num(pa.value)), cur) + (type === 'bank_line' ? (num(pa.value) < 0 ? ' out of the account' : ' into the account') : tk === 'obligation' ? ' owed' : R.calcAmt ? ' calculated' : ''));
      if (pd.value) lead.push((type === 'bank_line' ? 'posted ' : 'dated ') + dLong(pd.value));
      V.pLead = lead.length ? cap(lead.join(', ')) + '.' : '';

      // questions on this record
      if (R.amountF) {
        const f = R.amountF;
        const v = curVal(f);
        const corrected = f.kind === 'human_corrected';
        const derived = f.kind === 'derived';
        const absent = obsStatus(f) === 'absent';
        const label = fieldLabel(f.name, type);
        const low = label.toLowerCase();
        V.iAmt = true;
        V.amtLabel = label;
        V.amtShown = v == null ? '—' : money(v, cur);
        V.amtShownNote = corrected ? 'entered by you' : derived ? 'calculated, not read' : absent ? 'not printed' : 'can’t be read or calculated';
        V.amtEyebrow = corrected ? label + ' entered by you' : absent ? 'The ' + low + ' isn’t printed' : 'The printed ' + low + ' can’t be read';
        const inputs = (derived && f.verdict && f.verdict.resolution && f.verdict.resolution.input_fields) || [];
        V.amtMath = inputs.map((p, i) => {
          const x = allFields.find((y) => y.path === p);
          return { label: (i ? '+ ' : '') + cap(inputLabel(p, rec)), value: x && curVal(x) != null ? money(curVal(x), cur) : 'not read' };
        });
        V.amtMathOn = derived && V.amtMath.length > 0;
        V.amtCalc = derived && v != null ? money(v, cur) : '—';
        V.amtAssume = derived ? 'This assumes nothing else was added or taken off below those figures (a tip, a fee, a discount). The part of the page that would show it can’t be read.' : '';
        V.amtUnknown = derived ? 'If you approve it, it stays marked as calculated everywhere, including the export, and is never counted as confirmed cash.'
          : (!corrected && !absent) ? 'Enter it from the original if you have it, or park the record.' : '';
        const fixing = s.fixing === R.key || (!corrected && !derived);
        V.amtFixing = fixing && R.state !== 'approved';
        V.amtIdle = !V.amtFixing && R.state !== 'approved';
        V.amtDone = corrected && !V.amtFixing;
        V.amtDoneText = 'Saved as your correction. The original file is unchanged.';
        V.amtFixLabel = corrected ? 'Change the amount' : 'Enter the ' + low + ' from the original instead';
        const typed = String(s.teaFix || '').replace(/[$,\s]/g, '');
        const typedOk = /^\d+(\.\d{1,2})?$/.test(typed) && Number(typed) > 0;
        V.amtFixBad = !typedOk;
        V.amtCanCancel = corrected || derived;
        V.amtStartFix = () => this.setState({ fixing: R.key, teaFix: '' });
        V.amtCancelFix = () => this.setState({ fixing: null, teaFix: '' });
        V.amtType = (e) => this.setState({ teaFix: e.target.value });
        V.amtReason = (e) => this.setState({ teaWhy: e.target.value });
        V.amtSaveFix = () => {
          if (!typedOk) return;
          const value = Number(typed).toFixed(2);
          this.correct(R, f, value, s.teaWhy || TEA_REASONS[0], label + ' saved as ' + money(value, cur) + '. The original is kept.')
            .then(() => this.setState({ fixing: null, teaFix: '' }));
        };
      }
      if (R.dateF) {
        const row = this.dateRow(R, M, s);
        row.cls = 'drow flat';
        row.show = () => this.setState({ hovField: R.dateF.path });
        V.dateRows = [row];
        V.iDates = true;
      }
      // Required values with nothing usable, other than the ones that already have a question above.
      const missing = (rec.fields || []).filter((x) => x.required && curVal(x) == null && x.name !== 'currency'
        && !(R.amountF && x.name === R.amountF.name) && !(R.dateF && x.name === R.dateF.name && R.needsDate) && !NO_HAND_EDIT.has(x.name));
      const openEdit = (x) => () => {
        this.setState({ hovField: x.path, edit: { path: x.path, value: '' } });
        setTimeout(() => { const el = document.getElementById('fe'); if (el) { el.scrollIntoView({ block: 'center' }); el.focus(); } }, 80);
      };
      let watch = recordProblems(R, M);
      if (missing.length) watch = watch.filter((t) => !/couldn’t be read|has no usable value|required field|isn’t on the document|is not on the document/.test(t));
      if (tk === 'unknown' && !R.needsAmt && !R.calcAmt && type !== 'bank_line') {
        watch.unshift('This document shows an amount but not whether or how it was paid. It is listed, but not counted as money out.');
      }
      if (watch.length && R.state !== 'approved') {
        V.iWatch = true;
        V.watchTitle = item.state === 'decide' && !(R.amountF && (R.needsAmt || R.calcAmt)) ? 'This needs your call' : 'Check before approving';
        V.watchItems = watch.map((t) => ({ t }));
      }

      // notices: what this record is waiting on, with a direct way there
      const openLinks = R.links.filter((l) => OPEN_LINK.has(l.status));
      const closedRec = R.state === 'approved' || R.state === 'rejected';
      V.notices = curNotice(R).concat(closedRec ? [] : missing.map((x) => {
        const low = fieldLabel(x.name, type).toLowerCase();
        return {
          text: 'The ' + low + (x.kind === 'absent' ? ' isn’t on the document.' : ' couldn’t be read.') + ' Enter it from the original, or mark the record as needing information.',
          actLabel: 'Enter the ' + low, act: openEdit(x), hasAct: true,
        };
      }), openLinks.map((l) => ({
        text: 'A possible match with another record is undecided. Approval waits for that decision.', actLabel: 'Open the match', act: () => this.select('m:' + l.link_id), hasAct: true,
      })));

      // ---- action bar ----
      const ownEntries = uniqEntries([entry]);
      const allApproved = ownEntries.length > 0 && ownEntries.every((e) => e.review_state === 'approved');
      const parked = ownEntries.filter((e) => e.review_state === 'needs_info' || e.review_state === 'rejected');
      const pending = ownEntries.filter((e) => e.review_state === 'unreviewed');
      const paired = entry && (entry.members || []).filter(Boolean).length > 1;
      V.barOn = ownEntries.length > 0;
      V.barApproved = allApproved;
      V.barParked = !allApproved && parked.length > 0 && pending.length === 0;
      V.barApprove = !V.barApproved && !V.barParked && ownEntries.length > 0;
      V.barLater = V.barApprove && openState && !!M.itemById[item.id];
      V.approveLabel = paired ? 'Approve the matched pair' : R.calcAmt ? 'Approve with calculated ' + fieldLabel(R.amountF.name, type).toLowerCase() : 'Approve';
      let why = '';
      if (openLinks.length) why = 'Decide its possible match first.';
      else if (R.needsCur) why = 'Declare the batch currency first.';
      else if (R.needsAmt) why = 'Enter the amount first.';
      else if (R.needsDate) why = 'Choose the date above first.';
      else if (missing.length) why = 'Enter the ' + fieldLabel(missing[0].name, type).toLowerCase() + ' first.';
      V.approveOff = !!why || pending.length === 0;
      V.approveWhy = why;
      V.doApprove = () => {
        if (V.approveOff) return;
        this.runApproval(pending, 'approve', 'Approved.');
      };
      V.doInfo = () => this.runApproval(pending, 'needs_info', 'Parked as needing more information.');
      V.doReject = () => this.runApproval(pending, 'reject', 'Rejected. It stays visible but won’t be used.');
      V.doWithdrawState = () => this.runApproval(parked, 'withdraw', 'Back to unreviewed.');
      V.doWithdraw = () => this.runApproval(ownEntries.filter((e) => e.review_state === 'approved'), 'withdraw', 'Approval withdrawn.');
      V.parkedText = parked.some((e) => e.review_state === 'needs_info') ? 'Parked: needs more information.' : 'Rejected: won’t be used.';
      const notPosting = ownEntries.some((e) => e.review_state === 'approved' && !e.posting_eligible);
      V.approvedBanner = 'Approved' + (R.calcAmt ? ' with a calculated ' + fieldLabel(R.amountF.name, type).toLowerCase() : '')
        + (notPosting ? (R.calcAmt ? ' · exported as not ready to post, because the amount isn’t read from the page' : ' · exported as not ready to post') : '');
      return V;
    }

    // ---------------------------------------------------------------- match card

    /** What each decision on a proposed link means, worded for what the document is.
     *  An invoice is an amount owed, so rejecting its link never implies a second payment. */
    matchWords(role, nounA, bankSide) {
      if (!bankSide) return {
        title: 'Are these two records the same transaction?', yes: 'Yes, the same', no: 'No, separate',
        yesWhy: 'Counted once. Both source rows are kept.', noWhy: 'Each stays as its own row.',
        done: 'Matched: counted once', undone: 'Kept separate',
      };
      if (role === 'obligation') return {
        title: 'Did this bank payment pay this ' + nounA + '?', yes: 'Yes, it paid this ' + nounA, no: 'No, not this payment',
        yesWhy: 'Counted once, as money out. Both source rows are kept.',
        noWhy: 'The ' + nounA + ' stays as an amount owed; the bank line stays as its own payment. An unpaid ' + nounA + ' is never counted as money out.',
        done: 'Matched: the bank line paid this ' + nounA, undone: 'Kept separate: not this ' + nounA + '’s payment',
      };
      if (role === 'payment_record') return {
        title: 'Is this bank line the same purchase as this ' + nounA + '?', yes: 'Yes, same purchase', no: 'No, different purchases',
        yesWhy: 'Counted once. Both source rows are kept.',
        noWhy: 'Both stay as separate money out. Right only if they really are two purchases.',
        done: 'Matched: one purchase, counted once', undone: 'Kept separate: two purchases',
      };
      return {
        title: 'Did this bank line pay this ' + nounA + '?', yes: 'Yes, this is its payment', no: 'No, not this payment',
        yesWhy: 'Counted once, as money out. Both source rows are kept.',
        noWhy: 'The bank line stays as its own payment. The ' + nounA + ' stays listed with no payment and isn’t counted as money out.',
        done: 'Matched: the bank line is its payment', undone: 'Kept separate: not its payment',
      };
    }

    matchVals(item, M, s, Q) {
      const none = () => {};
      const V = {
        matchEyebrow: '', matchTitle: '', matchLead: '', matchNotices: [], matchA: null, matchB: null,
        factsOk: [], factsCare: [], factsUnknown: [], factsOkOn: false, factsCareOn: false, factsUnknownOn: false, matchTech: '',
        matchOpen: false, matchDecided: false, matchConfirmOff: true, matchYes: '', matchNo: '', matchYesWhy: '', matchNoWhy: '',
        confirmMatch: none, keepSeparate: none, leaveOpen: none, undoMatch: none, matchLaterLabel: 'Decide later', matchLaterWhy: '',
        matchResultTitle: '', matchResultSub: '', matchCanUndo: false, matchCanApprove: false, matchApproved: false, matchApproveLabel: '',
        matchCaveats: [], matchCaveatsOn: false, approveMatch: none, withdrawMatch: none, matchApproveOff: false,
      };
      if (!item || !item.link) return V;
      const l = item.link;
      let A = l.a_summary || {};
      let B = l.b_summary || {};
      if (A.record_type === 'bank_line' && B.record_type !== 'bank_line') { const t = A; A = B; B = t; }
      const RA = M.recByKey[A.key] || null;
      const RB = M.recByKey[B.key] || null;
      const bankSide = B.record_type === 'bank_line';
      const f = l.features || {};
      const role = f.document_role || '';
      const nounA = roleName(A.record_type).toLowerCase();
      const nounB = roleName(B.record_type).toLowerCase();
      const words = this.matchWords(role, nounA, bankSide);
      const open = OPEN_LINK.has(l.status);
      const reopened = !open && !!s.reopen[l.link_id];
      const entries = item.entries;
      const approvedAll = entries.length > 0 && entries.every((e) => e.review_state === 'approved');
      const anyApproved = entries.some((e) => e.review_state === 'approved');
      const focus = s.mfocus && s.mfocus.link === l.link_id ? s.mfocus.key : null;

      // ---- evidence marks and the factors they belong to ----
      const marksA = [];
      const marksB = [];
      const put = (R, name, tone, key, into) => {
        const fl = R ? fieldOf(R.rec, name) : null;
        if (fl && (curVal(fl) != null || (fl.observation && fl.observation.raw_text))) into.push(...this.fieldMarks(fl, R.rec, tone, key, true));
      };
      const facts = [];
      const fact = (group, key, a, b) => facts.push({ group, key, a, b });
      const val = (R, name) => (R ? curVal(fieldOf(R.rec, name)) : null);
      const warns = new Set(String(f.warnings || '').split(/\s+/).filter(Boolean));
      const amtA = A.amount == null ? '—' : money(Math.abs(num(A.amount)), A.currency);
      const amtB = B.amount == null ? '—' : money(bankSide ? num(B.amount) : Math.abs(num(B.amount)), B.currency);

      if (f.amount === 'exact') {
        fact('ok', 'amount', 'Same amount', amtA + ' on both.');
        put(RA, A.amount_field || 'total', 'match', 'amount', marksA);
        put(RB, B.amount_field || 'amount', 'match', 'amount', marksB);
      }
      const ref = val(RA, 'document_ref');
      if (f.reference === 'match') {
        fact('ok', 'reference', 'Reference matches', (ref ? '“' + ref + '”' : 'The same reference') + ' appears on both.');
        put(RA, 'document_ref', 'match', 'reference', marksA);
        put(RB, val(RB, 'reference') != null ? 'reference' : 'description', 'match', 'reference', marksB);
      } else if (ref && bankSide) {
        fact('unknown', 'reference', 'Reference not on the bank line', 'The ' + nounA + ' number “' + ref + '” doesn’t appear there.');
        put(RA, 'document_ref', 'note', 'reference', marksA);
      }
      const ov = num(f.merchant_token_overlap);
      if (ov != null && A.counterparty && B.counterparty) {
        const both = '“' + A.counterparty + '” on the ' + nounA + ', “' + B.counterparty + '” on the ' + nounB + '.';
        fact(ov >= 0.5 ? 'ok' : 'care', 'name', ov >= 1 ? 'Same name' : ov >= 0.5 ? 'Similar name' : 'Names differ', both);
        put(RA, 'merchant', ov >= 0.5 ? 'match' : 'conf', 'name', marksA);
        put(RB, bankSide ? 'description' : 'merchant', ov >= 0.5 ? 'match' : 'conf', 'name', marksB);
      }
      const cardA = val(RA, 'card_last4');
      const cardB = val(RB, 'card_last4');
      if (f.card_last4 === 'match') {
        fact('ok', 'card', 'Same card', 'Card ending ' + (cardA || cardB) + ' on both.');
        put(RA, 'card_last4', 'match', 'card', marksA);
        put(RB, 'card_last4', 'match', 'card', marksB);
      } else if (f.card_last4 === 'mismatch') {
        fact('care', 'card', 'Different cards', '····' + cardA + ' on the ' + nounA + ', ····' + cardB + ' on the ' + nounB + '.');
        put(RA, 'card_last4', 'conf', 'card', marksA);
        put(RB, 'card_last4', 'conf', 'card', marksB);
      } else if (cardA || cardB) {
        fact('unknown', 'card', 'Card can’t be compared', 'Only the ' + (cardA ? nounA : nounB) + ' shows a card (····' + (cardA || cardB) + ').');
        put(RA, 'card_last4', 'note', 'card', marksA);
        put(RB, 'card_last4', 'note', 'card', marksB);
      }

      // dates: say the actual dates and the gap, never just "far apart"
      const bankDate = f.bank_date || B.date;
      const days = num(f.days_apart);
      const gap = (n) => (n === 0 ? 'the same day as' : n > 0 ? plural(n, 'day') + ' after' : plural(-n, 'day') + ' before');
      const usual = String(f.date_window_days || '').split('..')[1];
      const dateFA = RA ? fieldOf(RA.rec, A.date_field || 'document_date') : null;
      const rawA = dateFA && dateFA.observation && dateFA.observation.raw_text;
      let dateTone = null;
      if (warns.has('DATE_AMBIGUOUS_FOR_LINK')) {
        const opts = String(f.days_apart_candidates || '').split(/\s+/).filter(Boolean).map((x) => { const i = x.lastIndexOf(':'); return { d: x.slice(0, i), n: Number(x.slice(i + 1)) }; });
        fact('care', 'date', 'The ' + nounA + ' date reads two ways',
          (rawA ? 'Printed “' + rawA + '”. ' : '') + opts.map((x) => 'If it means ' + dShort(x.d) + ', the ' + nounB + ' (' + dShort(bankDate) + ') is ' + gap(x.n) + ' it').join('; ') + '.');
        dateTone = 'conf';
      } else if (warns.has('DATE_CONFLICT_BANK_BEFORE_DOCUMENT') && days != null) {
        fact('care', 'date', 'The ' + nounB + ' is dated first',
          'The ' + nounB + ' (' + dLong(bankDate) + ') is ' + gap(days) + ' the ' + nounA + ' date (' + dLong(A.date) + '). Payment usually follows the document.');
        dateTone = 'conf';
      } else if ((warns.has('DATE_GAP_EXCEEDS_WINDOW') || f.date_check === 'gap_exceeds_window') && days != null) {
        fact('care', 'date', 'Dates are ' + plural(Math.abs(days), 'day') + ' apart',
          cap(nounA) + ': ' + dLong(A.date) + '. ' + cap(nounB) + ': ' + dLong(bankDate) + '.' + (usual ? ' One payment usually clears within ' + plural(Number(usual), 'day') + '.' : ''));
        dateTone = 'conf';
      } else if (warns.has('DATE_UNAVAILABLE_FOR_LINK')) {
        fact('unknown', 'date', 'Dates can’t be compared', 'One of the two has no usable date.');
        dateTone = 'note';
      } else if (f.date_check === 'in_window' && days != null) {
        fact('ok', 'date', 'Dates fit', 'The ' + nounB + ' (' + dLong(bankDate) + ') is ' + gap(days) + ' the ' + nounA + ' date (' + dLong(A.date) + ').');
        dateTone = 'match';
      }
      if (dateTone) {
        put(RA, A.date_field || 'document_date', dateTone, 'date', marksA);
        put(RB, B.date_field || 'posting_date', dateTone, 'date', marksB);
      }

      if (role === 'payment_state_unknown') fact('unknown', 'payment', 'Payment not shown', 'The ' + nounA + ' doesn’t say whether or how it was paid.');
      const stmtField = (R, name) => ((R && R.doc.statement && R.doc.statement.fields) || []).find((x) => x.name === name) || null;
      const billed = val(RA, 'bill_to') || val(RA, 'payer');
      if (warns.has('ATTRIBUTION_CONFLICT')) {
        fact('care', 'owner', 'Different names', 'The ' + nounA + ' is made out to ' + (billed ? '“' + billed + '”' : 'one party') + '; the account belongs to someone else.');
      } else if (warns.has('ATTRIBUTION_UNRESOLVED')) {
        fact('unknown', 'owner', 'Account holder not named', 'The statement doesn’t say whose account it is' + (billed ? ', so it can’t be compared with “' + billed + '”.' : '.'));
      }
      if (warns.has('ATTRIBUTION_CONFLICT') || warns.has('ATTRIBUTION_UNRESOLVED')) {
        put(RA, val(RA, 'bill_to') ? 'bill_to' : 'payer', 'note', 'owner', marksA);
        const acct = stmtField(RB, 'account_owner') && curVal(stmtField(RB, 'account_owner')) != null ? stmtField(RB, 'account_owner') : stmtField(RB, 'account_id');
        if (acct) marksB.push(...this.fieldMarks(acct, { fields: [], children: [] }, 'note', 'owner'));
      }
      if (warns.has('CURRENCY_UNRESOLVED_FOR_LINK')) fact('unknown', 'currency', 'Currency not known', 'At least one side prints no currency, so the amounts agree only as numbers.');
      if (l.status === 'ambiguous') fact('care', 'rival', 'Not the only candidate', 'Another pairing for one of these records is also plausible.');
      const rivals = (l.competing_summaries || []).filter(Boolean);
      if (rivals.length) fact('care', 'rival', 'Another record also fits', rivals.map((r) => (r.counterparty || r.filename) + ' (' + money(r.amount, r.currency) + ')').join(', ') + (rivals.length === 1 ? ' has' : ' have') + ' the same amount.');
      const KNOWN = ['DATE_AMBIGUOUS_FOR_LINK', 'DATE_CONFLICT_BANK_BEFORE_DOCUMENT', 'DATE_GAP_EXCEEDS_WINDOW', 'DATE_UNAVAILABLE_FOR_LINK', 'ATTRIBUTION_CONFLICT', 'ATTRIBUTION_UNRESOLVED', 'CURRENCY_UNRESOLVED_FOR_LINK'];
      warns.forEach((w) => { if (!KNOWN.includes(w)) fact('care', w, humanize(w.toLowerCase()), ''); });

      const hasMarks = (key) => marksA.concat(marksB).some((m) => m.key === key);
      const row = (x) => ({
        a: x.a, b: x.b, cls: 'fact' + (focus === x.key ? ' on' : '') + (hasMarks(x.key) ? '' : ' flat'),
        g: x.group === 'ok' ? '✓' : x.group === 'care' ? '!' : '?', gcls: x.group === 'ok' ? 'ok' : x.group === 'care' ? 'wn' : 'm3',
        pick: () => {
          if (!hasMarks(x.key)) { this.toast('Nothing on either document shows this, so there is nothing to point to.'); return; }
          this.setState({ mfocus: focus === x.key ? null : { link: l.link_id, key: x.key } });
        },
      });
      V.factsOk = facts.filter((x) => x.group === 'ok').map(row);
      V.factsCare = facts.filter((x) => x.group === 'care').map(row);
      V.factsUnknown = facts.filter((x) => x.group === 'unknown').map(row);
      V.factsOkOn = V.factsOk.length > 0;
      V.factsCareOn = V.factsCare.length > 0;
      V.factsUnknownOn = V.factsUnknown.length > 0;

      // ---- the two documents ----
      const side = (sm, R, isBank, marks, vid, amt) => {
        const rec = R && R.rec;
        const d = R && R.doc;
        const amtF = rec ? fieldOf(rec, sm.amount_field || (isBank ? 'amount' : 'total')) : null;
        const dateF = rec ? fieldOf(rec, sm.date_field || (isBank ? 'posting_date' : 'document_date')) : null;
        const pAmt = !isBank && d ? printedLabel(d, amtF, sm.currency) : null;
        const pDate = !isBank && d ? printedLabel(d, dateF, sm.currency) : null;
        const raw = dateF && dateF.observation && dateF.observation.raw_text;
        const two = dateF && (dateF.candidates || []).length > 1;
        const lines = [];
        const a = num(sm.amount);
        if (isBank) lines.push(a != null && a > 0 ? 'Money into the account' : 'Money out of the account');
        else lines.push((pAmt ? 'Printed as “' + pAmt + '”' : fieldLabel(sm.amount_field || 'total', sm.record_type))
          + (amtF && amtF.kind === 'derived' ? ' · calculated, not read' : ''));
        if (sm.date) lines.push((isBank ? 'Posted' : pDate || 'Dated') + ' ' + dLong(sm.date) + (two && raw ? ' (your reading of “' + raw + '”)' : ''));
        else if (two && raw) lines.push('Date printed “' + raw + '” · reads two ways');
        else lines.push('No usable date');
        if (!isBank) {
          const card = val(R, 'card_last4');
          const method = val(R, 'payment_method');
          lines.push(role === 'obligation' ? 'An amount owed, not a payment'
            : role === 'payment_record' ? 'Shows it was paid' + (card ? ' by card ····' + card : method ? ' by ' + humanize(method).toLowerCase() : '')
              : 'Doesn’t show whether it was paid');
        } else {
          const acct = stmtField(R, 'account_id');
          if (acct && curVal(acct)) lines.push('Account ' + String(curVal(acct)).replace(/\*/g, '·'));
        }
        const roleText = roleName(sm.record_type);
        return {
          role: roleText, file: sm.filename || '', amt, lines: lines.map((t) => ({ t })),
          open: () => this.select('r:' + R.key),
          doc: d ? this.docView(vid, d, { marks, focus, prime: 'amount', autoZoom: true, group: ['ma', 'mb'], head: roleText + ' · ' + amt, page: ((rec.attributes || {}).pages || [])[0] || 1 }) : this.docView(vid, null, null),
        };
      };
      V.matchA = side(A, RA, false, marksA, 'ma', amtA);
      V.matchB = side(B, RB, bankSide, marksB, 'mb', amtB);

      const openMatches = Q.live.concat(Q.deferred).filter((it) => it.kind === 'match');
      const idx = openMatches.findIndex((it) => it.id === item.id);
      V.matchEyebrow = open ? (l.status === 'ambiguous' ? 'One of several possible matches' : 'Possible match') + (openMatches.length > 1 && idx >= 0 ? ' · ' + (idx + 1) + ' of ' + openMatches.length + ' open' : '')
        : l.status === 'confirmed' ? 'Match confirmed' : 'Kept separate';
      V.matchTitle = words.title;
      V.matchLead = open ? 'Same amount on both. Until you decide, both stay on the worksheet and neither can be approved.'
        : l.status === 'confirmed' ? 'You confirmed this match. ' + words.yesWhy : 'You kept these separate. ' + words.noWhy;

      // ---- what must come first ----
      const notices = [];
      const dateOpen = [RA, RB].filter((R) => R && R.needsDate);
      if (f.confirmation === 'invalidated_by_correction' && open) notices.push({ text: 'You confirmed this before. A value on one of these records was then changed, which withdrew the confirmation, so it needs your decision again.', hasAct: false });
      if (dateOpen.length && open) notices.push({ text: 'The ' + roleName(dateOpen[0].rec.record_type).toLowerCase() + ' date reads two ways. Choose it first: changing a date later withdraws a confirmed match.', actLabel: 'Choose the date', act: () => this.select('dates'), hasAct: true });
      if ([RA, RB].some((R) => R && R.needsCur) && M.itemById.cur) notices.push({ text: 'The batch currency is still open. It is best answered before any match.', actLabel: 'Batch currency', act: () => this.select('cur'), hasAct: true });
      V.matchNotices = notices;

      V.matchTech = [l.link_id, l.relation, 'status ' + l.status, l.score != null ? 'score ' + l.score : null, l.policy_id + ' ' + l.policy_version]
        .concat(Object.keys(f).sort().map((k) => k + '=' + f[k])).filter(Boolean).join(' · ') + (l.explanation ? ' — ' + l.explanation : '');

      // ---- actions ----
      let confirmWhy = words.yesWhy;
      let confirmOff = false;
      const pair = [refKey(l.a), refKey(l.b)];
      if (A.currency && B.currency && A.currency !== B.currency) { confirmOff = true; confirmWhy = 'These use different currencies, so they can’t be one payment.'; }
      else if (entries.some((e) => e.review_state === 'rejected')) { confirmOff = true; confirmWhy = 'One of these records was rejected. Withdraw that first.'; }
      else if (M.links.some((x) => x !== l && x.status === 'confirmed' && (pair.includes(refKey(x.a)) || pair.includes(refKey(x.b))))) { confirmOff = true; confirmWhy = 'One of these records is already in a confirmed match.'; }
      else if (dateOpen.length) { confirmOff = true; confirmWhy = 'Choose the date first.'; }
      V.matchOpen = open || reopened;
      V.matchDecided = !open && !reopened;
      V.matchYes = words.yes;
      V.matchNo = words.no;
      V.matchConfirmOff = confirmOff || (reopened && l.status === 'confirmed');
      V.matchYesWhy = reopened && l.status === 'confirmed' ? 'This is the current decision.' : confirmWhy;
      V.matchNoWhy = reopened && l.status === 'rejected' ? 'This is the current decision.' : words.noWhy;
      V.matchLaterLabel = reopened ? 'Keep my decision' : 'Decide later';
      V.matchLaterWhy = reopened ? 'Nothing changes.' : 'Stays open. Neither record can be approved until you decide.';
      const clearReopen = () => this.setState((p) => { const r = Object.assign({}, p.reopen); delete r[l.link_id]; return { reopen: r }; });
      V.confirmMatch = () => { if (!V.matchConfirmOff) this.decideLink(l, 'confirm', words.done + '.'); };
      V.keepSeparate = () => {
        if (reopened && l.status === 'rejected') { clearReopen(); return; }
        this.decideLink(l, 'reject', words.undone + '.');
      };
      V.leaveOpen = () => {
        if (reopened) { clearReopen(); return; }
        this.defer(item.id);
      };
      V.matchApproved = !open && approvedAll;
      V.matchResultTitle = l.status === 'confirmed' ? words.done : words.undone;
      const blockedElsewhere = entries.some((e) => (e.open_link_ids || []).length);
      const waiting = [RA, RB].filter((R) => R && (R.needsDate || R.needsCur || R.needsAmt));
      const caveats = [];
      [RA, RB].forEach((R) => {
        if (!R || R.state === 'approved') return;
        const noun = roleName(R.rec.record_type);
        if (R.calcAmt) caveats.push(noun + ': the amount is calculated, not read.');
        recordProblems(R, M).forEach((t) => caveats.push(noun + ': ' + t));
      });
      V.matchCaveats = caveats.map((t) => ({ t }));
      V.matchCaveatsOn = caveats.length > 0 && !open && !approvedAll;
      V.matchResultSub = approvedAll ? (entries.length > 1 ? 'Both records are approved.' : 'Approved.')
        : blockedElsewhere ? 'Another possible match for one of these records is still open, so they can’t be approved yet.'
          : waiting.length ? 'One of these records still has an open question, so they can’t be approved yet.'
            : l.status === 'confirmed' ? words.yesWhy : words.noWhy;
      V.matchCanUndo = !open && !reopened && !anyApproved;
      V.matchCanApprove = !open && !reopened && !approvedAll && !blockedElsewhere && !waiting.length && entries.some((e) => e.review_state === 'unreviewed');
      V.matchApproveLabel = entries.filter((e) => e.review_state === 'unreviewed').length > 1 || l.status === 'confirmed' ? 'Approve both records' : 'Approve';
      V.undoMatch = () => {
        this.setState((p) => ({ reopen: Object.assign({}, p.reopen, { [l.link_id]: true }) }));
        this.toast('Choose again. Your earlier decision stays in History.');
      };
      V.approveMatch = () => {
        const todo = entries.filter((e) => e.review_state === 'unreviewed');
        this.runApproval(todo, 'approve', todo.length > 1 || l.status === 'confirmed' ? 'Both records approved.' : 'Approved.');
      };
      V.withdrawMatch = () => this.runApproval(entries.filter((e) => e.review_state === 'approved'), 'withdraw', 'Approval withdrawn.');
      return V;
    }

    // ---------------------------------------------------------------- worksheet, files, history, export

    entryStatus(e, M) {
      const recs = (e.source_records || []).map((r) => M.recByKey[refKey(r)]).filter(Boolean);
      const calc = recs.some((R) => R.calcAmt);
      if (e.review_state === 'approved') return ['Approved' + (calc ? ' · calculated total' : '') + (e.posting_eligible ? '' : ' · not ready to post'), 'ok'];
      if (e.review_state === 'rejected') return ['Rejected', 'er'];
      if (e.review_state === 'needs_info') return ['Needs info', 'wn'];
      if (recs.some((R) => R.needsCur)) return ['Currency not declared', 'wn'];
      if (recs.some((R) => R.needsDate)) return ['Date not chosen', 'wn'];
      if ((e.open_link_ids || []).length) return ['Match undecided', 'wn'];
      if (recs.some((R) => R.needsAmt)) return ['Amount unreadable', 'wn'];
      if (calc) return ['Total calculated, not read', 'wn'];
      if (e.route === 'exception') return ['Needs a decision', 'wn'];
      return ['Not approved yet', 'm2'];
    }

    sheetVals(M, s) {
      const counts = {};
      M.entries.forEach((e) => { if (e.currency) counts[e.currency] = (counts[e.currency] || 0) + 1; });
      const main = Object.keys(counts).sort((x, y) => counts[y] - counts[x])[0] || null;
      let out = 0;
      let inn = 0;
      let owed = 0;
      let noCur = 0;
      let otherCur = 0;
      let notCounted = 0;
      const rows = [];
      const sortDay = (e) => dayNo(e.entry_date) ?? dayNo(((e.members || []).find((m) => m && m.date) || {}).date) ?? 1e9;
      const sorted = M.entries.slice().sort((x, y) => (sortDay(x) - sortDay(y)) || String(x.description || '').localeCompare(String(y.description || '')));
      sorted.forEach((e) => {
        const members = (e.members || []).filter(Boolean);
        const multi = members.length > 1;
        const recs = (e.source_records || []).map((r) => M.recByKey[refKey(r)]).filter(Boolean);
        const lead = members.find((m) => m.record_type !== 'bank_line') || members[0] || {};
        const calc = recs.some((R) => R.calcAmt);
        const st = this.entryStatus(e, M);
        const rejected = e.review_state === 'rejected';
        let amt;
        let acls = '';
        let amtNote = '';
        let amtCents = null;
        if (e.transaction_kind === 'obligation') {
          const R = recs[0];
          const due = R ? curVal(fieldOf(R.rec, 'amount_due')) ?? curVal(fieldOf(R.rec, 'total')) : null;
          amt = due != null ? money(due, e.currency) : '—';
          amtNote = due != null ? 'owed, not paid' : 'amount owed unknown';
          acls = 'm2';
          if (due != null && !rejected && e.currency && e.currency === main) owed += cents(due);
        } else if (e.signed_amount == null) {
          // Listed with the amount the document shows, but never added to money in or out.
          const shown = lead.amount != null ? lead.amount : null;
          amt = shown != null ? money(Math.abs(num(shown)), e.currency || lead.currency) : '—';
          amtNote = shown == null ? 'amount unknown' : calc ? 'calculated · not counted' : e.transaction_kind === 'unknown' ? 'payment not shown · not counted' : 'not counted';
          acls = 'm3';
          if (!rejected) notCounted += 1;
        } else {
          amt = money(e.signed_amount, e.currency);
          amtCents = cents(e.signed_amount);
          acls = rejected ? 'm3' : amtCents > 0 ? 'ok' : '';
          if (rejected) amtNote = 'rejected · not counted';
        }
        if (amtCents != null && !rejected) {
          if (!e.currency) noCur += 1;
          else if (e.currency !== main) otherCur += 1;
          else if (amtCents < 0) out += -amtCents;
          else inn += amtCents;
        }
        const kids = !!s.open[e.entry_id];
        const files = [...new Set(members.map((m) => m.filename).filter(Boolean))];
        const dateF = recs.map((R) => R.needsDate && R.dateF).find(Boolean);
        const target = recs.map((R) => M.itemOfKey[R.key]).find(Boolean) || (recs[0] ? { id: 'r:' + recs[0].key } : null);
        rows.push({
          date: e.entry_date ? dShort(e.entry_date) : dateF ? 'Two readings' : 'No date', name: lead.counterparty || e.description || lead.filename || 'Record',
          kind: multi ? members.map((m) => roleName(m.record_type)).join(' + ') + ' · matched, counted once' : kindLine(lead.record_type, e.transaction_kind),
          file: files.join(' + '), amt, acls, amtNote, amtNoteOn: !!amtNote, status: st[0], scls: st[1],
          canToggle: multi, toggleText: kids ? 'Hide sources' : 'Show sources',
          toggle: (ev) => { if (ev && ev.stopPropagation) ev.stopPropagation(); this.setState((p) => ({ open: Object.assign({}, p.open, { [e.entry_id]: !p.open[e.entry_id] }) })); },
          open: () => { if (target) this.select(target.id); },
          pad: '0px', bg: 'transparent',
        });
        if (multi && kids) {
          members.forEach((m) => rows.push({
            date: dShort(m.date), name: roleName(m.record_type), kind: 'Source row kept', file: m.filename || '',
            amt: m.amount == null ? '—' : money(m.amount, m.currency), acls: 'm3', amtNote: '', amtNoteOn: false, status: 'Source', scls: 'm3',
            canToggle: false, toggleText: '', toggle: () => {}, open: () => { if (target) this.select(target.id); }, pad: '14px', bg: '#FAF9F5',
          }));
        }
      });
      const warn = [];
      const openLinks = M.links.filter((l) => OPEN_LINK.has(l.status));
      if (openLinks.length) {
        let over = 0;
        openLinks.forEach((l) => {
          const pair = [l.a, l.b].map((r) => M.entryByKey[refKey(r)]).filter(Boolean);
          const counted = pair.filter((e) => e.signed_amount != null && e.review_state !== 'rejected').map((e) => Math.abs(cents(e.signed_amount)));
          if (counted.length > 1) over += Math.min(...counted);
        });
        warn.push(plural(openLinks.length, 'possible match', 'possible matches') + (openLinks.length === 1 ? ' is' : ' are') + ' undecided'
          + (over ? ', so money out may be overstated by up to ' + money(over / 100, main) + '.' : '. No amount is counted twice because of ' + (openLinks.length === 1 ? 'it' : 'them') + '.'));
      }
      if (notCounted) warn.push(plural(notCounted, 'row') + (notCounted === 1 ? ' shows' : ' show') + ' an amount that isn’t counted in these totals, because payment isn’t shown or the amount isn’t read from the page.');
      if (noCur) warn.push(plural(noCur, 'row') + ' with no currency ' + (noCur === 1 ? 'is' : 'are') + ' left out of these totals.');
      if (otherCur) warn.push(plural(otherCur, 'row') + ' in other currencies ' + (otherCur === 1 ? 'is' : 'are') + ' left out of these totals.');
      return {
        wsRows: rows, wsEmpty: rows.length === 0, sumOut: money(out / 100, main), sumIn: money(inn / 100, main), sumOwed: money(owed / 100, main),
        sheetWarn: warn.length > 0, sheetWarnText: warn.join(' '),
        _openLinks: openLinks.length,
      };
    }

    fileRows(M, Q) {
      const openIds = new Set(Q.live.concat(Q.deferred).map((it) => it.id));
      return M.docs.map((d) => {
        const recs = M.recs.filter((R) => R.doc === d);
        let detail;
        let tone = 'm2';
        let target = null;
        if (d.status === 'failed' || d.status === 'interrupted') { detail = d.status === 'interrupted' ? 'Processing was interrupted' : 'Couldn’t be read'; tone = 'er'; target = 'f:' + d.source_id; }
        else if (BUSY.has(d.status)) { detail = 'Still reading…'; tone = 'm3'; }
        else if (!recs.length) { detail = 'No financial content'; tone = 'm3'; }
        else {
          const why = new Set();
          recs.forEach((R) => {
            if (R.state === 'approved' || R.state === 'rejected') return;
            if (R.needsCur) why.add('no currency printed');
            if (R.needsDate) why.add('date reads two ways');
            if (R.needsAmt || R.calcAmt) why.add('total unreadable');
            if (R.links.some((l) => OPEN_LINK.has(l.status))) why.add('possible match');
            if (R.item.question && !R.amountF) why.add('needs a closer look');
          });
          const approved = recs.filter((R) => R.state === 'approved').length;
          const count = recs.length > 1 ? plural(recs.length, recs[0].rec.record_type === 'bank_line' ? 'transaction' : 'record') : '';
          const state = why.size ? [...why].join(', ') : approved === recs.length ? 'approved' : approved ? approved + ' approved' : 'ready to approve';
          detail = cap([count, state].filter(Boolean).join(' · '));
          tone = why.size ? 'wn' : approved === recs.length ? 'ok' : 'm2';
          const firstOpen = recs.map((R) => M.itemOfKey[R.key]).find((it) => it && openIds.has(it.id));
          const first = recs.find((R) => R.state !== 'approved') || recs[0];
          target = firstOpen ? firstOpen.id : 'r:' + first.key;
        }
        return {
          name: d.filename, kind: docTypeLabel(d), detail, tone, arrow: target ? '→' : '',
          pick: () => { if (target) this.select(target); else if (!BUSY.has(d.status)) this.toast('No records were found in this file.'); },
        };
      });
    }

    historyVals(M) {
      const data = this.state.data;
      if (!data || !data.history) return [];
      const me = (this.state.reviewer || '').trim();
      const desc = (sm) => {
        if (!sm) return 'a record';
        const who = sm.counterparty || sm.filename || 'record';
        const date = sm.record_type === 'bank_line' && sm.date ? ' ' + dShort(sm.date) : '';
        return roleName(sm.record_type).toLowerCase() + date + ' · ' + who + (sm.amount != null ? ' (' + money(sm.amount, sm.currency) + ')' : '');
      };
      // Which confirmed matches a later correction withdrew, worked out from the order of events.
      const applied = (data.history.applied || []).slice().sort((x, y) => String(x.at || '').localeCompare(String(y.at || '')));
      const confirmedBy = {};
      const withdrew = new Set();
      applied.forEach((ev) => {
        if (ev.event_type === 'link_decision') {
          (ev.target_records || []).filter(Boolean).forEach((t) => { if (ev.decision === 'confirm') confirmedBy[t.key] = ev.link_id; else delete confirmedBy[t.key]; });
        } else if (ev.event_type === 'correction' && ev.target && confirmedBy[ev.target.key]) {
          const id = confirmedBy[ev.target.key];
          Object.keys(confirmedBy).forEach((k) => { if (confirmedBy[k] === id) delete confirmedBy[k]; });
          withdrew.add(ev.event_id);
        }
      });
      const describe = (ev) => {
        const out = { text: '', hasDiff: false, from: '', to: '', why: '' };
        if (ev.event_type === 'link_decision') {
          const t = (ev.target_records || []).filter(Boolean);
          const pair = t.map(desc).join(' ↔ ');
          out.text = ev.decision === 'confirm' ? 'Confirmed match: ' + pair + '. Counted once.' : 'Kept separate: ' + pair + '.';
        } else if (ev.event_type === 'approval') {
          const t = (ev.target_records || []).filter(Boolean).map(desc).join(' and ');
          out.text = ({ approve: 'Approved ', withdraw: 'Withdrew the decision on ', needs_info: 'Marked as needing information: ', reject: 'Rejected ' }[ev.action] || humanize(ev.action) + ' ') + t;
        } else if (ev.event_type === 'correction') {
          const name = String(ev.field || '').split('/').pop();
          const sm = ev.target;
          const cur = sm && sm.currency;
          let reason = ev.reason || '';
          const mark = /^\[marked (\w+)\]\s*/.exec(reason);
          if (mark) reason = reason.slice(mark[0].length);
          const R = sm && M.recByKey[sm.key];
          const f = R ? (R.rec.fields || []).find((x) => x.path === ev.field) : null;
          const chose = f && (f.candidates || []).length > 1 && ev.before == null;
          const who = (sm && (sm.counterparty || sm.filename)) || 'record';
          out.text = (chose ? 'Chose the ' : name === 'currency' && ev.before == null ? 'Declared the ' : 'Corrected the ') + fieldLabel(name, sm && sm.record_type).toLowerCase() + ' · ' + who
            + (withdrew.has(ev.event_id) ? '. This withdrew the match confirmed for it earlier, so that match was asked again' : '');
          out.hasDiff = true;
          out.from = ev.before != null ? formatValue(name, ev.before, cur) || String(ev.before) : f ? blankLabel(f) : 'blank';
          out.to = mark ? 'marked ' + mark[1] : ev.after != null ? formatValue(name, ev.after, cur) || String(ev.after) : 'blank';
          out.why = reason;
        } else out.text = humanize(ev.event_type || 'event');
        return out;
      };
      const all = [];
      applied.forEach((ev) => all.push(Object.assign({ at: ev.at, who: ev.actor }, describe(ev))));
      (data.history.rejected || []).forEach((ev) => {
        const d = describe(ev);
        all.push({ at: ev.at, who: ev.actor, text: 'Not applied: ' + d.text.charAt(0).toLowerCase() + d.text.slice(1) + '. ' + eventOutcomeMessage({ outcome: 'rejected', reason_code: ev.reason_code, detail: ev.detail }), hasDiff: false });
      });
      (data.history.settings || []).forEach((ev) => all.push({
        at: ev.at, who: ev.actor,
        text: ev.after ? 'Declared the batch currency as ' + ev.after + '. Records that print no currency use it, marked as declared.' : 'Removed the batch currency declaration.',
        hasDiff: !!ev.before, from: ev.before || '', to: ev.after || 'none', why: 'batch setting',
      }));
      all.sort((x, y) => String(y.at || '').localeCompare(String(x.at || '')));
      return all.map((h) => ({
        t: when(h.at), who: h.who === me ? h.who + ' (you)' : h.who || '', text: cap(h.text || ''),
        hasDiff: !!h.hasDiff, from: h.from || '', to: h.to || '', why: h.why || '', whyOn: !!h.why,
      }));
    }

    openExport = () => {
      const M = this.model();
      if (!M.ready) { this.toast('Export is available once the batch has finished processing.'); return; }
      if (!M.recs.length) { this.toast('There are no records in this batch to export.'); return; }
      this.setState({ exp: true, expStage: 0 });
    };

    exportVals(M, W) {
      const s = this.state;
      const id = s.batchId;
      const unapp = M.recs.filter((R) => R.state === 'unreviewed' || R.state === 'needs_info').length;
      const rejected = M.recs.filter((R) => R.state === 'rejected').length;
      const openLinks = W._openLinks || 0;
      const allDone = M.ready && M.recs.length > 0 && unapp === 0 && openLinks === 0;
      const notes = [];
      if (unapp > 0) notes.push({ g: '!', cls: 'wn', t: unapp + ' of ' + plural(M.recs.length, 'record') + (unapp === 1 ? ' isn’t' : ' aren’t') + ' approved. ' + (unapp === 1 ? 'It exports' : 'They export') + ' marked as not approved.' });
      if (openLinks > 0) notes.push({ g: '!', cls: 'wn', t: plural(openLinks, 'possible match', 'possible matches') + (openLinks === 1 ? ' is' : ' are') + ' undecided. Both rows export, each flagged as a possible match of the other.' });
      M.recs.filter((R) => R.calcAmt).forEach((R) => {
        notes.push({ g: 'ƒ', cls: 'k-d', t: R.name + ': the amount (' + money(curVal(R.amountF), recCurrency(R.rec, R.sum)) + ') is calculated, not read. Both files mark it as derived and not as cash.' });
      });
      const noCur = M.recs.filter((R) => R.needsCur).length;
      if (noCur) notes.push({ g: '!', cls: 'wn', t: plural(noCur, 'record') + (noCur === 1 ? ' has' : ' have') + ' no currency.' });
      if (rejected) notes.push({ g: '–', cls: 'm3', t: plural(rejected, 'rejected record') + ' still ' + (rejected === 1 ? 'appears' : 'appear') + ', marked rejected.' });
      notes.push({ g: '✓', cls: 'ok', t: 'Every source record is included. A match never removes a record from the export.' });
      const dl = (url) => () => {
        const a = document.createElement('a');
        a.href = url;
        a.download = '';
        document.body.appendChild(a);
        a.click();
        a.remove();
      };
      const files = [];
      if (id && s.expCsv) files.push({ name: id + '.csv', meta: 'Cash review worksheet · ' + plural(M.entries.length, 'row') + ', one per worksheet line', dl: dl(bu(id, '/export.csv')) });
      if (id && s.expJson) files.push({ name: id + '.json', meta: plural(M.recs.length, 'record') + ' with where each value came from, match decisions and corrections', dl: dl(bu(id, '/export.json')) });
      return {
        allDone, expOpen: s.exp, expIdle: s.expStage === 0, expBuilding: s.expStage === 1, expReady: s.expStage === 2, expBuildingText: '',
        expTitle: allDone ? 'Everything is approved' : 'Export this batch',
        expLead: allDone ? 'All ' + M.recs.length + ' records are approved and every match is decided.' : 'You can export now. Anything unfinished is marked as unfinished in the files.',
        expNotes: notes, expCsv: s.expCsv, expJson: s.expJson,
        expCsvSub: plural(M.entries.length, 'row') + ': one per worksheet line. Records you matched share a line. Each row carries its approval and match status.',
        togCsv: () => this.setState({ expCsv: !s.expCsv }), togJson: () => this.setState({ expJson: !s.expJson }),
        expNone: !s.expCsv && !s.expJson, closeExport: () => this.setState({ exp: false, expStage: 0 }),
        runExport: () => { if (s.expCsv || s.expJson) this.setState({ expStage: 2 }); },
        expFiles: files, expCaveat: unapp > 0 || openLinks > 0,
        expCaveatText: (unapp > 0 ? plural(unapp, 'record') + (unapp === 1 ? ' is' : ' are') + ' marked as not approved in these files. ' : '')
          + (openLinks > 0 ? plural(openLinks, 'possible match', 'possible matches') + (openLinks === 1 ? ' is' : ' are') + ' undecided and flagged. ' : '') + 'Export again after finishing for a complete set.',
      };
    }

    procVals(M, s, Q) {
      const st = s.status;
      const docs = (st && st.documents) || [];
      const busy = !!st && BUSY.has(st.status);
      const done = !!st && st.status === 'ready' && M.ready;
      const finished = docs.filter((d) => !BUSY.has(d.status)).length;
      const files = done ? this.fileRows(M, Q) : [];
      const procFiles = docs.map((d, i) => {
        const D = M.docBySource[d.source_id];
        const isRead = d.status === 'processing';
        const isQ = d.status === 'queued';
        const isDone = !isRead && !isQ;
        let detail = isRead ? 'Reading…' : isQ ? 'Waiting' : '';
        let tone = 'm3';
        let dtone = 'm3';
        let glyph = '–';
        if (isDone) {
          if (d.status === 'failed') { detail = 'Couldn’t be read'; tone = 'er'; dtone = 'er'; glyph = '×'; }
          else if (d.status === 'interrupted') { detail = 'Interrupted'; tone = 'wn'; dtone = 'wn'; glyph = '!'; }
          else {
            const row = files.find((x) => x.name === d.filename) || files[i];
            const n = d.records == null ? M.recs.filter((R) => R.doc.source_id === d.source_id).length : d.records;
            const ask = row && row.tone === 'wn';
            detail = (D ? docTypeLabel(D) : 'Read') + ' · ' + (row && n ? row.detail.charAt(0).toLowerCase() + row.detail.slice(1) : n ? plural(n, 'record') : 'no financial content');
            tone = !n ? 'm3' : ask ? 'wn' : 'ok';
            dtone = !n ? 'm3' : ask ? 'wn' : 'm2';
            glyph = !n ? '–' : ask ? '?' : '✓';
          }
        }
        return { name: d.filename, isRead, isQ, isDone, detail, tone, dtone, glyph };
      });
      const failedN = docs.filter((d) => d.status === 'failed').length;
      const asks = Q.live.concat(Q.deferred);
      const readyN = M.readyRows.length + Q.approve.filter((it) => it.kind !== 'ready').length;
      let title = 'Reading your documents';
      let sub = 'This usually takes under a minute.';
      if (done) {
        title = M.recs.length ? 'Here’s what we found' : 'Nothing could be read';
        sub = plural(docs.length - failedN, 'file') + ' read' + (failedN ? ', ' + failedN + ' couldn’t be opened' : '') + '. Originals are kept untouched.';
      } else if (st && (st.status === 'failed' || st.status === 'interrupted')) { title = 'Processing stopped'; sub = st.status_detail || 'The batch couldn’t be finished. Files that were read are kept.'; }
      else if (!st) sub = 'Uploading…';
      return {
        procTitle: title, procSub: sub, procFiles, procDone: done, procBusy: busy || !st, procCount: finished, procTotal: docs.length,
        foundRecords: M.recs.length, foundSub: plural(M.recs.length, 'record').replace(/^\d+ /, '') + ' from ' + plural(docs.length, 'file'),
        foundAsksOn: asks.length > 0, foundAsksTitle: plural(asks.length, 'question') + ' for you, in this order',
        foundAsks: asks.map((it, i) => ({ n: i + 1, name: it.name, why: it.why })),
        foundReadyOn: readyN > 0, foundReady: plural(readyN, 'record') + (readyN === 1 ? ' is' : ' are') + ' ready to approve as read.',
        foundNone: done && M.recs.length === 0,
        foundNoneText: failedN ? 'No records were created, so there is nothing to review or export. Try a readable copy in a new batch.' : 'No financial records were found in these files.',
        foundSome: done && M.recs.length > 0,
        startReview: () => this.go({ screen: 'work', nav: 'review', sel: null, hovField: null, hovRow: null }),
        startReviewLabel: asks.length > 0 ? 'Start with question 1' : 'Review and approve',
        startReviewHint: 'Nothing is posted anywhere. You can stop and come back at any point.',
      };
    }
  }

  return Component;
})();
