/* Ledgerline: live reviewer screens for the Intake API.
   renderVals() adapts GET /api/batches/{id}/state to the view model the template binds to.
   Every decision is a review event that the server validates and records; this file never
   confirms a match, approves a record or changes a value on its own. */
const Component = (() => {
  'use strict';

  const REVIEWER_KEY = 'intake.reviewer';
  const CLIENT_HEADER = 'X-Intake-Client';
  const BUSY = new Set(['queued', 'processing']);
  const OPEN_LINK = new Set(['proposed', 'ambiguous']);
  const TEA_REASONS = ['Read from a clearer copy', 'Confirmed with the client', 'Other'];
  const AMOUNT_PRIMARY = ['total', 'amount', 'amount_due', 'amount_paid'];
  const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const MAX_TEXT_LINES = 160;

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
    const parts = String(name || '').trim().split(/\s+/).filter(Boolean);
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
    currency: 'Currency', amount_paid: 'Paid', amount_due: 'Balance due', payment_state: 'Payment',
    payment_method: 'Payment method', card_last4: 'Card', tendered: 'Cash given', change: 'Change', payer: 'Payer',
    bill_to: 'Billed to', posting_date: 'Posted', transaction_date: 'Transaction date', description: 'Description',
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
  const SHORT_WHY = {
    PROMPT_INJECTION_SUSPECTED: 'contains instructions to the system',
    CHECK_FAILED: 'a check failed',
    CHECK_UNVERIFIABLE: 'amounts couldn’t be checked',
    REQUIRED_UNREADABLE: 'a required field is unreadable',
    REQUIRED_ABSENT: 'a required field is missing',
    REQUIRED_UNRESOLVED: 'a required field has no value',
    REQUIRED_AMBIGUOUS: 'a field reads two ways',
    REQUIRED_UNSUPPORTED: 'a value isn’t found on the page',
    UNSUPPORTED_MATERIAL_VALUE: 'a value isn’t found on the page',
    NOT_ANCHORED: 'a value isn’t found on the page',
    NO_ARITHMETIC_OR_ALTERNATIVE_CHECK: 'no amount check passed',
    PAYMENT_AMOUNTS_INCONSISTENT: 'paid and due amounts disagree',
    PAYMENT_PARTIALLY_PAID: 'partly paid',
    RECORDS_INCOMPLETE: 'may be missing records',
    INCOMPLETE_RECORD_LIST: 'may be missing records',
    DATE_YEAR_NOT_PRINTED: 'year not printed',
    DATE_ORDER_UNCONFIRMED: 'date order unclear',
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
    CASH_CHANGE: 'Cash given minus change equals the amount paid',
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
  const LINK_WARN = {
    DATE_CONFLICT_BANK_BEFORE_DOCUMENT: ['Bank date comes first.', 'The bank line is dated before the document. That can be legitimate, but check.'],
    DATE_GAP_EXCEEDS_WINDOW: ['Dates are far apart.', 'More days separate them than is usual for one payment.'],
    DATE_AMBIGUOUS_FOR_LINK: ['The document date reads two ways.', 'How far apart the dates are depends on which reading is right.'],
    DATE_UNAVAILABLE_FOR_LINK: ['A date is missing.', 'The dates couldn’t be compared.'],
    ATTRIBUTION_CONFLICT: ['Different names.', 'The billed party and the bank account holder differ.'],
    ATTRIBUTION_UNRESOLVED: ['Whose account is it?', 'The statement doesn’t name the account owner, so whose payment this is hasn’t been checked.'],
    CURRENCY_UNRESOLVED_FOR_LINK: ['Currency not printed.', 'At least one record shows no currency, so the amounts match only as numbers.'],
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

  /** Evidence IDs linked to a field. Derived values pull supporting inputs only. */
  function fieldEvidence(f, rec) {
    const byPath = {};
    (rec.fields || []).forEach((x) => { byPath[x.path] = x; });
    (rec.children || []).forEach((c) => (c.fields || []).forEach((x) => { byPath[x.path] = x; }));
    const cited = [];
    const verifier = [];
    const add = (field) => {
      if (!field) return;
      ((field.observation && field.observation.evidence_refs) || []).forEach((id) => cited.push(id));
      ((field.verdict && field.verdict.supporting_evidence) || []).forEach((id) => verifier.push(id));
    };
    add(f);
    if (f.kind === 'derived') {
      (((f.verdict && f.verdict.resolution && f.verdict.resolution.input_fields) || [])).forEach((p) => add(byPath[p]));
    }
    const ids = [...new Set(cited.concat(verifier))];
    let note = null;
    if (f.kind === 'derived') note = 'Calculated values have no printed location. Highlighting the supporting inputs.';
    else if (f.kind === 'absent') note = 'This field is not on the document.';
    else if (f.kind === 'assumed' || f.kind === 'declared') note = 'Declared values are not read from the page.';
    else if (!ids.length) note = 'No linked evidence for this field.';
    return { ids, verifier: [...new Set(verifier)], note, label: fieldLabel(f.name, rec.record_type) };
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
  function kindLine(type, kind) {
    if (type === 'bank_line') return 'Bank line';
    if (kind === 'obligation') return (type === 'invoice' ? 'Invoice' : humanize(type) || 'Record') + ' · obligation';
    if (type === 'invoice') return 'Invoice · payment record';
    if (type === 'receipt') return 'Receipt · payment record';
    return humanize(type) || 'Record';
  }

  // ------------------------------------------------------------------ state helpers

  const refKey = (r) => r.source_id + '/' + r.run_id + '/' + r.record_id;
  const fieldOf = (rec, name) => (rec && rec.fields ? rec.fields.find((f) => f.name === name) : null) || null;
  const curVal = (f) => (f && f.current ? f.current.value : null);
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

  /** Queue items, worksheet links and lookups, derived only from the /state payload. */
  function buildModel(data, accepted) {
    const M = {
      ready: false, docs: [], recs: [], recByKey: {}, docBySource: {}, entries: [], entryByKey: {}, sumByKey: {},
      links: [], linkById: {}, items: [], itemById: {}, itemOfKey: {}, readyRows: [], readyApproved: [],
      failed: [], policy: null, settings: {}, declaredInReview: false, declaredCode: null,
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
    M.docs.forEach((d) => {
      M.docBySource[d.source_id] = d;
      (d.records || []).forEach((rec) => {
        const R = { key: rec.key, rec, doc: d };
        R.sum = M.sumByKey[rec.key] || null;
        R.entry = M.entryByKey[rec.key] || null;
        R.route = recRoute(rec, M.policy);
        R.amountF = amountIssue(rec);
        R.dateF = dateIssue(rec);
        R.curF = currencyIssue(rec, M.declaredInReview);
        R.name = counterparty(rec, R.sum) || d.filename;
        M.recs.push(R);
        M.recByKey[rec.key] = R;
      });
    });

    const claimed = new Set();
    const add = (it) => {
      M.items.push(it);
      M.itemById[it.id] = it;
      it.keys.forEach((k) => { if (!M.itemOfKey[k]) M.itemOfKey[k] = it; });
    };
    M.links.filter((l) => OPEN_LINK.has(l.status)).forEach((l) => {
      const keys = [refKey(l.a), refKey(l.b)];
      keys.forEach((k) => claimed.add(k));
      add(matchItem(l, M));
    });
    M.recs.forEach((R) => {
      if (claimed.has(R.key)) return;
      const kind = R.amountF ? 'tea' : R.dateF ? 'wick' : null;
      if (!kind) return;
      claimed.add(R.key);
      add(recordItem(R, kind, accepted));
    });
    const tansyAll = M.recs.filter((R) => R.curF);
    if (tansyAll.length) {
      const own = tansyAll.filter((R) => !claimed.has(R.key));
      own.forEach((R) => claimed.add(R.key));
      const it = tansyItem(tansyAll, own);
      if (it) add(it);
    }
    M.recs.forEach((R) => {
      if (claimed.has(R.key)) return;
      const st = R.entry ? R.entry.review_state : 'unreviewed';
      if (R.route === 'clean' && (st === 'unreviewed' || st === 'approved')) return;
      claimed.add(R.key);
      add(recordItem(R, 'generic', accepted));
    });
    M.links.filter((l) => l.status === 'confirmed' || l.status === 'rejected').forEach((l) => {
      const keys = [refKey(l.a), refKey(l.b)];
      if (keys.some((k) => claimed.has(k) || !M.recByKey[k])) return;
      keys.forEach((k) => claimed.add(k));
      add(matchItem(l, M));
    });
    const seen = new Set();
    M.recs.forEach((R) => {
      const e = R.entry;
      if (claimed.has(R.key) || !e || seen.has(e.entry_id)) return;
      seen.add(e.entry_id);
      if ((e.source_records || []).some((r) => claimed.has(refKey(r)))) return;
      (e.review_state === 'approved' ? M.readyApproved : M.readyRows).push(e);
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

    function matchItem(l, Mx) {
      const keys = [refKey(l.a), refKey(l.b)];
      const entries = uniqEntries(keys.map((k) => Mx.entryByKey[k]));
      const open = OPEN_LINK.has(l.status);
      const state = open ? 'decide' : groupState(entries);
      const sm = [l.a_summary, l.b_summary].find((x) => x && x.record_type !== 'bank_line') || l.a_summary || l.b_summary || {};
      const why = state === 'decide' ? (l.status === 'ambiguous' ? 'One of several possible matches · blocks approval' : 'Possible same payment · blocks approval')
        : state === 'approve' ? (l.status === 'confirmed' ? 'Matched · ' : 'Kept separate · ') + 'approve both rows' : '';
      return { id: 'm:' + l.link_id, kind: 'match', name: sm.counterparty || sm.filename || 'Possible match', why, state, keys, entries, link: l, route: 'review' };
    }
    function recordItem(R, kind, acc) {
      const entries = uniqEntries([R.entry]);
      let state = groupState(entries);
      if (state === 'approve') {
        if (kind === 'tea') {
          const f = R.amountF;
          state = curVal(f) == null || (f.kind === 'derived' && !acc[R.key]) ? 'decide' : 'approve';
        } else if (kind === 'wick') state = curVal(R.dateF) == null ? 'decide' : 'approve';
        else state = 'decide';
      }
      let why = '';
      if (state === 'parked') why = 'Waiting for more information';
      else if (kind === 'tea') {
        const f = R.amountF;
        if (state === 'decide') why = f.kind === 'derived' ? 'Total unreadable · recovered from math' : obsStatus(f) === 'absent' ? 'Total not printed · enter it' : 'Total unreadable · enter it';
        else if (state === 'approve') why = f.kind === 'human_corrected' ? 'Total corrected' : 'Provisional total accepted';
      } else if (kind === 'wick') {
        const partly = curVal(fieldOf(R.rec, 'payment_state')) === 'partially_paid';
        if (state === 'decide') why = 'Date reads two ways' + (partly ? ' · partly paid' : '');
        else if (state === 'approve') why = 'Date chosen';
      } else if (state === 'decide') {
        const codes = [].concat(...(R.rec.routings || []).filter((r) => r.policy_id === M.policy).map((r) => r.reasons || []), (R.rec.flags || []).map((f) => f.code));
        const short = codes.map((c) => SHORT_WHY[String(c).split(':')[0]]).find(Boolean);
        why = R.route === 'exception' ? 'Blocking problem' + (short ? ' · ' + short : '') : R.route === 'review' ? 'Worth a look' + (short ? ' · ' + short : '') : 'Looks clean';
      }
      return { id: 'r:' + R.key, kind, name: R.name, why, state, keys: [R.key], entries, R, route: R.route };
    }
    function tansyItem(all, own) {
      const missing = all.filter((R) => curVal(R.curF) == null);
      const entries = uniqEntries(own.map((R) => R.entry));
      let state;
      if (missing.length) state = 'decide';
      else if (!entries.length) return null;
      else state = groupState(entries);
      const names = [...new Set(all.map((R) => R.name))];
      const codes = [...new Set(all.map((R) => curVal(R.curF)).filter(Boolean))];
      const why = state === 'decide' ? 'Currency not printed · ' + plural(all.length, 'record')
        : state === 'approve' ? (codes.join(', ') || 'Currency') + ' declared' : state === 'parked' ? 'Waiting for more information' : '';
      return { id: 'tansy', kind: 'tansy', name: names.length === 1 ? names[0] : 'Records without a currency', why, state, keys: own.map((R) => R.key), entries, all, route: 'review' };
    }
  }

  const KIND_ORDER = { match: 0, tea: 1, wick: 2, tansy: 3, generic: 4 };
  const ROUTE_ORDER = { exception: 0, review: 1, clean: 2 };

  // ------------------------------------------------------------------ component

  class Component extends DCLogic {
    constructor(p) {
      super(p);
      let reviewer = '';
      try { reviewer = localStorage.getItem(REVIEWER_KEY) || ''; } catch (err) { reviewer = ''; }
      this.state = {
        screen: 'home', nav: 'review', sel: null, hovField: null, hovRow: null, legend: false,
        exp: false, expStage: 0, expCsv: true, expJson: true, toast: null,
        excl: {}, open: {}, fixing: null, teaFix: '', teaWhy: TEA_REASONS[0], accepted: {}, reopen: {},
        reviewer, batchName: '', currency: '',
        config: null, batches: [], batchId: null, status: null, data: null, texts: {}, busy: false,
      };
      this._poll = null;
      this._toastT = null;
      this._lastHash = null;
      this._textReq = {};
      this._acting = false;
      this._model = null;
    }

    componentDidMount() {
      window.addEventListener('hashchange', this.onHash);
      document.addEventListener('change', this.onDocChange);
      document.addEventListener('dragover', this.onDragOver);
      document.addEventListener('drop', this.onDrop);
      this.loadConfig();
      this.onHash();
    }

    componentWillUnmount() {
      window.removeEventListener('hashchange', this.onHash);
      document.removeEventListener('change', this.onDocChange);
      document.removeEventListener('dragover', this.onDragOver);
      document.removeEventListener('drop', this.onDrop);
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
      if (m && m.data === s.data && m.accepted === s.accepted) return m.M;
      const M = buildModel(s.data, s.accepted);
      this._model = { data: s.data, accepted: s.accepted, M };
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
      this.setState(patch);
      this.writeHash();
    }

    select = (id) => this.go({ sel: id, nav: 'review', hovField: null, hovRow: null, fixing: null, teaFix: '' });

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
        if (R) {
          const it = M.itemOfKey[R.key];
          return it ? it.id : 'r:' + R.key;
        }
      }
      const R = M.recs.find((x) => x.rec.ref && x.rec.ref.source_id === sid);
      if (!R) return null;
      const it = M.itemOfKey[R.key];
      return it ? it.id : 'r:' + R.key;
    }

    onDocChange = (e) => {
      const t = e.target;
      if (!t || t.id !== 'file-input') return;
      if (t.__h && t.__h.change) return; // the template's own onChange binding handles it
      this.onFiles(e);
    };
    onDragOver = (e) => { if (this.state.screen === 'home') e.preventDefault(); };
    onDrop = (e) => {
      if (this.state.screen !== 'home') return;
      e.preventDefault();
      const files = e.dataTransfer ? Array.from(e.dataTransfer.files || []) : [];
      if (files.length) this.upload(files);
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
      this.setState({
        batchId: id, status: null, data: null, texts: {}, sel: null, hovField: null, hovRow: null, excl: {}, open: {},
        accepted: {}, reopen: {}, fixing: null, teaFix: '', exp: false, expStage: 0, legend: false,
      });
    }

    toHome(write) {
      this.stopPoll();
      this.setState({ screen: 'home', exp: false, legend: false });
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
      if (files.length) this.upload(files);
    };

    upload = async (files) => {
      if (this.state.busy) return;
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
      const name = (this.state.batchName || '').trim();
      if (name) fd.append('name', name);
      if (dec.code) { fd.append('currency', dec.code); fd.append('declared_by', this.state.reviewer.trim()); }
      this.setState({ busy: true });
      try {
        const r = await call('/api/batches', { method: 'POST', body: fd });
        if (!r.ok) throw apiError(r);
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

    decideLink(l, decision) {
      return this.act(async () => {
        const res = await this.postEvent({ type: 'link_decision', link_id: l.link_id, decision, expected_revisions: l.expected_revisions });
        if (res.outcome === 'applied') {
          this.setState((p) => { const r = Object.assign({}, p.reopen); delete r[l.link_id]; return { reopen: r }; });
          this.toast(decision === 'confirm' ? 'Match confirmed. These records now count once.' : 'Kept separate. Both records stay as their own rows.');
        } else this.toast(eventOutcomeMessage(res));
      });
    }

    declareCurrency(item, code) {
      const M = this.model();
      return this.act(async () => {
        if (!M.settings.locked) {
          const r = await call(bu(this.state.batchId, '/settings'), { method: 'PUT', json: { currency: code, declared_by: this.state.reviewer.trim() } });
          if (!r.ok) throw apiError(r);
          this.toast(code + ' declared for the batch. Records without a printed currency now use it, marked as declared.');
          return;
        }
        let applied = 0;
        let refusal = null;
        for (const R of item.all) {
          if (curVal(R.curF) != null) continue;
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

    renderVals() {
      const s = this.state;
      const set = (o) => this.setState(o);
      const M = this.model();
      const batch = (s.data && s.data.batch) || null;
      const me = (s.reviewer || '').trim();

      // ---- queue ----
      const sortKey = (it) => (KIND_ORDER[it.kind] ?? 9) * 10 + (it.kind === 'generic' ? ROUTE_ORDER[it.route] ?? 3 : 0);
      const items = M.items.slice().sort((a, b) => sortKey(a) - sortKey(b));
      const readyItem = M.readyRows.length ? { id: 'ready', kind: 'ready', name: plural(M.readyRows.length, 'clean record'), why: 'Nothing unusual found · approve together', state: 'approve', keys: [], entries: M.readyRows } : null;
      const decideList = items.filter((it) => it.state === 'decide' || it.state === 'parked');
      const approveList = items.filter((it) => it.state === 'approve').concat(readyItem ? [readyItem] : []);
      const doneList = items.filter((it) => it.state === 'approved' || it.state === 'rejected');
      if (!readyItem && M.readyApproved.length) doneList.push({ id: 'ready', kind: 'ready', name: plural(M.readyApproved.length, 'clean record'), why: '', state: 'approved', keys: [], entries: M.readyApproved });

      const fallbackSel = (decideList[0] || approveList[0] || {}).id || 'ready';
      const item = this.resolveItem(s.sel, M) || this.resolveItem(fallbackSel, M) || { id: 'ready', kind: 'ready', name: 'Clean records', state: 'approve', keys: [], entries: [] };
      const sel = item.id;
      const mk = (it) => ({
        name: it.name, why: it.why, cls: 'qi' + (sel === it.id ? ' on' : ''),
        dot: it.route === 'exception' || it.kind === 'tea' ? '#A3261F' : '#B7791F',
        pick: () => this.select(it.id),
      });
      const decideItems = decideList.map(mk);
      const approveItems = approveList.map(mk);
      const approvedItems = doneList.map((it) => Object.assign(mk(it), { name: it.state === 'rejected' ? it.name + ' · rejected' : it.name, why: '' }));
      const failedItems = M.failed.map(mk);

      const ordered = decideList.concat(approveList);
      const next = ordered.find((it) => it.id !== sel) || null;
      const cont = () => {
        if (next) this.select(next.id);
        else this.openExport();
      };
      const decLeft = decideList.length;
      const recordTotal = M.recs.length;
      const apprCount = M.recs.filter((R) => R.entry && R.entry.review_state === 'approved').length;
      let headline, subline, contLabel;
      if (decLeft > 0) {
        headline = plural(decLeft, 'decision') + ' left';
        subline = 'Then approve and export.';
        contLabel = next ? 'Continue: ' + next.name + ' →' : 'Continue →';
      } else if (approveList.length > 0) {
        headline = 'Ready to approve';
        subline = 'All questions answered.';
        contLabel = 'Continue →';
      } else {
        headline = recordTotal ? 'All ' + recordTotal + ' approved' : 'Nothing to review';
        subline = recordTotal ? 'Nothing left to review.' : 'No records were found in this batch.';
        contLabel = 'Export →';
      }
      if (!next && (decLeft > 0 || approveList.length > 0)) contLabel = 'Export →';

      const isReview = s.nav === 'review';
      const isDecision = s.screen === 'work' && isReview && item.kind === 'match';
      const isPane = s.screen === 'work' && isReview && !isDecision;
      const nav = (k) => 'nv' + (s.nav === k ? ' on' : '');

      // ---- panels ----
      const P = isPane ? this.paneVals(item, M, s, me) : this.paneVals(null, M, s, me);
      const D = isDecision ? this.matchVals(item, M, s) : this.matchVals(null, M, s);
      const W = this.sheetVals(M, s);
      const H = this.historyVals(M);
      const X = this.exportVals(M, W);
      const R = this.procVals(M, s, decLeft);

      const recentBatches = (s.batches || []).map((b) => {
        const st = b.status === 'ready' ? (b.event_count ? ['In review', 'ok'] : ['Ready to review', 'm2'])
          : BUSY.has(b.status) ? ['Processing…', 'm3'] : b.status === 'failed' ? ['Failed', 'er'] : b.status === 'interrupted' ? ['Interrupted', 'wn'] : [humanize(b.status), 'm3'];
        const meta = [when(b.created_at), plural(b.document_count || 0, 'file'), b.synthetic_demo ? 'synthetic · recorded responses' : b.mode === 'live' ? 'live' : b.mode]
          .concat(b.failed_count ? [plural(b.failed_count, 'file') + ' couldn’t be read'] : []).filter(Boolean).join(' · ');
        return { title: b.name || b.batch_id, meta, status: st[0], tone: st[1], open: () => this.openBatch(b.batch_id, { tab: 'review' }) };
      });

      return Object.assign({
        isHome: s.screen === 'home', isProc: s.screen === 'proc', isWork: s.screen === 'work',
        reviewer: s.reviewer, setReviewer: this.setReviewer, reviewerInitials: initials(s.reviewer),
        batchName: s.batchName, setBatchName: this.setBatchName, currency: s.currency, setCurrency: this.setCurrency,
        pickFiles: this.pickFiles, onFiles: this.onFiles, startDemo: this.startDemo, startUpload: this.pickFiles,
        recentBatches, noRecent: recentBatches.length === 0,
        goHome: this.goHome, openRecent: () => {},
        batchTitle: batch ? batch.name : '', batchLabel: batch ? batch.name : (s.status ? 'New batch' : ''),
        batchMode: batch ? (batch.synthetic_demo ? 'Synthetic demonstration · recorded responses' : batch.mode === 'live' ? 'Live processing' : humanize(batch.mode)) : '',
        exportBtnCls: X.allDone ? 'btn p' : 'btn', openExport: this.openExport,
        toggleLegend: () => set({ legend: !s.legend }), legend: s.legend,
        navR: nav('review'), navS: nav('sheet'), navF: nav('files'), navH: nav('history'),
        goReview: () => this.go({ nav: 'review', hovField: null, hovRow: null }), goSheet: () => this.go({ nav: 'sheet' }),
        goFiles: () => this.go({ nav: 'files' }), goHistory: () => this.go({ nav: 'history' }),
        decLeftText: decLeft > 0 ? decLeft + ' to decide' : 'Done', rowCount: M.entries.length, histCount: H.length,
        fileCount: M.docs.length,
        isReview, isSheet: s.nav === 'sheet', isFiles: s.nav === 'files', isHistory: s.nav === 'history',
        headline, subline, contLabel, cont,
        hasDecide: decideItems.length > 0, decideItems, hasApprove: approveItems.length > 0, approveItems,
        hasApproved: approvedItems.length > 0, approvedItems, failedOn: failedItems.length > 0, failedItems,
        failedCls: 'qi' + (sel.startsWith('f:') ? ' on' : ''), pickFailed: () => { if (M.failed[0]) this.select(M.failed[0].id); },
        apprCount, recordTotal, apprPct: (recordTotal ? Math.round((apprCount / recordTotal) * 100) : 0) + '%',
        isDecision, isPane,
        hist: H, fileRows: this.fileRows(M),
        toastOn: !!s.toast, toast: s.toast || '',
      }, R, P, D, W, X);
    }

    resolveItem(sel, M) {
      if (!sel) return null;
      if (M.itemById[sel]) return M.itemById[sel];
      if (sel === 'ready') {
        return M.readyRows.length || M.readyApproved.length || !M.items.length
          ? { id: 'ready', kind: 'ready', name: 'Clean records', state: 'approve', keys: [], entries: M.readyRows } : null;
      }
      if (sel.startsWith('m:')) {
        const l = M.linkById[sel.slice(2)];
        if (!l) return null;
        const keys = [refKey(l.a), refKey(l.b)];
        const entries = uniqEntries(keys.map((k) => M.entryByKey[k]));
        const open = OPEN_LINK.has(l.status);
        const sm = [l.a_summary, l.b_summary].find((x) => x && x.record_type !== 'bank_line') || l.a_summary || {};
        return { id: sel, kind: 'match', name: sm.counterparty || 'Possible match', why: '', state: open ? 'decide' : groupState(entries), keys, entries, link: l, route: 'review' };
      }
      if (sel.startsWith('r:')) {
        const R = M.recByKey[sel.slice(2)];
        if (!R) return null;
        const kind = R.amountF ? 'tea' : R.dateF ? 'wick' : 'generic';
        const entries = uniqEntries([R.entry]);
        let state = groupState(entries);
        if (state === 'approve') {
          if (kind === 'tea') state = curVal(R.amountF) == null || (R.amountF.kind === 'derived' && !this.state.accepted[R.key]) ? 'decide' : 'approve';
          else if (kind === 'wick') state = curVal(R.dateF) == null ? 'decide' : 'approve';
          else state = 'decide';
        }
        return { id: sel, kind, name: R.name, why: '', state, keys: [R.key], entries, R, route: R.route };
      }
      return null;
    }

    preview(d, page, highlight) {
      const out = {
        docName: d ? d.filename : '', docMeta: '', dImg: false, docImgUrl: '', dRc: false, dFail: false, rcLines: [],
        hlBoxes: [], hlNote: '', hlNoteOn: false, hlQuotes: [], hlQuotesOn: false,
      };
      if (!d) return out;
      const src = d.source;
      const pages = d.pages || [];
      out.docMeta = d.status === 'failed' ? (src ? mediaLabel(src.media_type) + ' · ' : '') + 'couldn’t be processed'
        : mediaLabel(src && src.media_type) + ' · ' + plural((src && src.page_count) || pages.length || 0, 'page');
      const hl = highlight && highlight.ids && highlight.ids.length ? highlight : null;
      const evid = (d.evidence || []).filter((e) => hl && hl.ids.includes(e.evidence_id));
      let pageNo = page;
      if (hl) {
        const located = evid.find((e) => e.region);
        if (located) pageNo = located.page;
      }
      const pg = pages.find((p) => p.page === pageNo && p.display) || pages.find((p) => p.display);

      const applyNotes = (shownSpatial) => {
        if (!hl) return;
        const quotes = evid.map((e) => {
          const text = e.text || e.reported_text || '';
          if (!text) return null;
          const verified = hl.verifier.includes(e.evidence_id);
          return {
            text, badge: e.independent === false ? 'Model quote' : verified ? 'Verified' : 'Independent',
            tone: e.independent === false ? 'wn' : 'ok',
          };
        }).filter(Boolean);
        let note = hl.note || '';
        if (evid.length && !shownSpatial) {
          note = (note ? note + ' ' : '') + 'No reliable position on this page view; linked text is shown below.';
        } else if (!evid.length) {
          note = note || 'No linked evidence for this field.';
        }
        out.hlNote = note;
        out.hlNoteOn = !!note;
        out.hlQuotes = quotes;
        out.hlQuotesOn = quotes.length > 0 && !shownSpatial;
      };

      if (pg) {
        out.dImg = true;
        out.docImgUrl = bu(this.state.batchId, '/sources/' + enc(d.source_id) + '/representations/' + enc(pg.display.representation_id));
        let shown = false;
        if (hl) {
          evid.forEach((item) => {
            if (item.page !== pg.page) return;
            const box = boxFor(item, pg);
            if (!box) return;
            const verified = hl.verifier.includes(item.evidence_id);
            const cls = ['hl-box', item.independent === false ? 'hl-model' : 'hl-ind', box.precision === 'approximate' ? 'hl-approx' : '', verified ? 'hl-ver' : '']
              .filter(Boolean).join(' ');
            out.hlBoxes.push({
              cls,
              style: 'left:' + box.left + '%;top:' + box.top + '%;width:' + box.width + '%;height:' + box.height + '%',
              title: item.text || item.reported_text || '',
            });
            shown = true;
          });
        }
        applyNotes(shown);
        return out;
      }
      if (d.status === 'failed' || !src) { out.dFail = true; applyNotes(false); return out; }
      out.dRc = true;
      const t = this.state.texts[d.source_id];
      if (!t) { this.ensureText(d.source_id); out.rcLines = [{ t: 'Loading the document text…', a: '', cls: '' }]; applyNotes(false); return out; }
      if (t.error) { out.rcLines = [{ t: 'The document text couldn’t be loaded.', a: '', cls: '' }]; applyNotes(false); return out; }

      const hitRanges = [];
      if (hl) {
        evid.forEach((e) => {
          if (e.char_start == null || e.char_end == null || !e.representation_id) return;
          hitRanges.push({ rep: e.representation_id, start: e.char_start, end: e.char_end });
        });
      }
      const lineHit = (rep, start, end) => hitRanges.some((h) => h.rep === rep && start < h.end && end >= h.start);

      const rcLines = [];
      const em = (src && src.email) || t.email;
      if (em) {
        if (em.sender) rcLines.push({ t: 'From  ' + em.sender, a: '', cls: '' });
        if (em.recipients && em.recipients.length) rcLines.push({ t: 'To  ' + em.recipients.join(', '), a: '', cls: '' });
        if (em.sent_at) rcLines.push({ t: 'Date  ' + when(em.sent_at), a: '', cls: '' });
        if (em.subject) rcLines.push({ t: 'Subject  ' + em.subject, a: '', cls: '' });
        rcLines.push({ t: ' ', a: '', cls: '' });
      }
      let lineCount = 0;
      let shownText = false;
      (t.pages || []).forEach((p, i) => {
        if (i) rcLines.push({ t: ' ', a: '', cls: '' });
        let offset = 0;
        String(p.text || '').split(/\r?\n/).forEach((x) => {
          if (lineCount >= MAX_TEXT_LINES) return;
          const start = offset;
          const end = offset + x.length;
          const on = lineHit(p.representation_id, start, end);
          if (on) shownText = true;
          rcLines.push({ t: x || ' ', a: '', cls: on ? 'hl' : '' });
          offset = end + 1;
          lineCount += 1;
        });
      });
      if (lineCount >= MAX_TEXT_LINES) rcLines.push({ t: '… more lines', a: '', cls: '' });
      out.rcLines = rcLines.length ? rcLines : [{ t: 'No text is stored for this document.', a: '', cls: '' }];
      applyNotes(shownText);
      return out;
    }

    fieldRows(R, s, me, accepted) {
      const rec = R.rec;
      const cur = recCurrency(rec, R.sum);
      return (rec.fields || []).filter((f) => f.kind !== 'absent' || f.required || f.name === 'currency').map((f) => {
        const k = KIND[f.kind] || [humanize(f.kind), 'k-o'];
        let label = k[0];
        let value;
        if (f.kind === 'ambiguous' && (f.candidates || []).length) value = f.candidates.map((c) => formatValue(f.name, c, cur) || c).join(' or ');
        else value = formatValue(f.name, curVal(f), cur);
        if (value == null) value = f.kind === 'unreadable' ? 'unreadable' : f.kind === 'absent' ? 'Not shown' : f.kind === 'unresolved' ? 'Withdrawn' : 'Unclear';
        let note = '';
        const raw = f.observation && f.observation.raw_text;
        if (f.kind === 'derived') {
          const inputs = ((f.verdict && f.verdict.resolution && f.verdict.resolution.input_fields) || []).map((p) => fieldLabel(p.split('/').pop(), rec.record_type).toLowerCase());
          note = accepted ? 'accepted as provisional' : inputs.length ? [...new Set(inputs)].join(' + ') : 'calculated';
        } else if (f.kind === 'human_corrected') {
          const c = lastCorrection(f);
          const first = (f.corrections || [])[0];
          if (c && c.actor && c.actor !== me) label = 'Corrected by ' + c.actor;
          const was = first && first.old_value != null ? formatValue(f.name, first.old_value, cur) : blankLabel(f);
          note = 'was ' + was + (c && c.reason ? ' · ' + c.reason : '');
        } else if (f.kind === 'assumed') {
          const a = (f.assumptions || [])[0];
          note = a && a.authority === 'batch_policy' ? 'batch setting' : 'declared';
        } else if (f.kind === 'inherited') note = 'from the statement header';
        else if (f.kind === 'ambiguous' && raw) note = 'printed “' + raw + '”';
        const selected = s.hovField === f.path;
        return {
          label: fieldLabel(f.name, rec.record_type), value, vcls: VC[f.kind] || '', kind: label, kcls: k[1], note,
          rowCls: 'fr' + (selected ? ' on' : ''),
          select: () => this.setState({ hovField: selected ? null : f.path }),
        };
      });
    }

    checkRows(R, M) {
      const rows = [];
      (R.rec.checks || []).forEach((c) => {
        if (c.status === 'not_applicable') return;
        const label = CHECK_TEXT[c.check_id];
        if (c.status === 'pass') rows.push({ g: '✓', cls: 'ok', t: label ? label + '.' : c.explanation });
        else if (c.status === 'fail') {
          const detail = c.observed != null && c.expected != null ? ' (read ' + c.observed + ', expected ' + c.expected + ')' : '';
          rows.push({ g: '!', cls: 'er', t: (label ? 'Doesn’t agree: ' + label.charAt(0).toLowerCase() + label.slice(1) : c.explanation) + detail + '.' });
        } else rows.push({ g: '?', cls: 'wn', t: label ? 'Couldn’t check: ' + label.charAt(0).toLowerCase() + label.slice(1) + '.' : c.explanation });
      });
      const seen = new Set();
      (R.rec.flags || []).forEach((f) => {
        const t = FLAG_TEXT[f.code] || f.explanation;
        if (!t || seen.has(t)) return;
        seen.add(t);
        rows.push({ g: '!', cls: f.severity === 'blocking' ? 'er' : 'wn', t });
      });
      if (R.entry && (R.entry.open_link_ids || []).length) rows.push({ g: '!', cls: 'wn', t: 'A possible match with another record is undecided. Approval waits for your decision.' });
      const amt = R.amountF;
      if (amt && amt.kind === 'derived') rows.push({ g: 'ƒ', cls: 'k-d', t: 'The amount is calculated, not read. It is not confirmed cash, and exports mark it as derived.' });
      if (!rows.length) rows.push({ g: '–', cls: 'm3', t: 'No automatic checks applied to this record.' });
      return rows;
    }

    changeLine(R, me) {
      const rec = R.rec;
      const cur = recCurrency(rec, R.sum);
      const parts = [];
      (rec.fields || []).forEach((f) => (f.corrections || []).forEach((c) => {
        const who = c.actor === me ? 'you' : c.actor;
        parts.push(fieldLabel(f.name, rec.record_type) + ' set to ' + (formatValue(f.name, c.new_value, cur) || 'blank') + ' by ' + who + (c.reason ? ' (' + c.reason + ')' : ''));
      }));
      const st = R.entry && R.entry.review_state;
      if (st && st !== 'unreviewed') parts.push({ approved: 'Approved', rejected: 'Rejected', needs_info: 'Marked as needing information' }[st] + '.');
      return parts.length ? parts.join('; ') : 'None yet.';
    }

    paneVals(item, M, s, me) {
      const V = {
        pType: '', pTitle: '', pLead: '', fields: [], checks: [], hasFields: false, techLine: '', changeLine: 'None yet.',
        docName: '', docMeta: '', dImg: false, docImgUrl: '', dRc: false, dFail: false, dStmt: false, dInv: false, dMail: false,
        stmt: [], stmtNote: false, rcLines: [], rcWrapStyle: '', mailDateCls: '', invDate: '', invDateCls: '', invDueCls: '',
        hlBoxes: [], hlNote: '', hlNoteOn: false, hlQuotes: [], hlQuotesOn: false,
        rcPaperStyle: 'padding:22px 22px 20px;font-size:12px;line-height:1.55;color:#25282C',
        iTea: false, iWick: false, iTansy: false, iFailed: false, iReady: false, iGeneric: false,
        teaShown: '', teaShownNote: '', teaSub: '', teaTax: '', teaCalc: '', teaAcceptLabel: 'Accept as provisional',
        teaEyebrow: '', teaAssume: '', teaUnknown: '',
        teaIdle: false, teaFixing: false, teaDone: false, teaDoneText: '', teaFix: s.teaFix, teaFixBad: true,
        teaAccept: () => {}, teaStartFix: () => {}, teaCancelFix: () => {}, teaType: () => {}, teaReason: () => {},
        teaSaveFix: () => {}, teaUndo: () => {},
        wickRaw: '', wickOptA: '', wickOptB: '', wickOptAHint: '', wickOptBHint: '', wickOptANote: '', wickOptBNote: '',
        optA: 'opt', optB: 'opt', pickA: () => {}, pickB: () => {}, wickDone: false, wickChosen: '', wickUndo: () => {},
        wickPartial: false, wickPartialText: '',
        tansyRows: [], tansyOpen: false, tansyDone: false, tansyDeclareLabel: '', tansyLead: '', tansyDoneText: '',
        tansyDeclare: () => {}, tansyUndo: () => {},
        readyEmpty: false, readyHasRows: false, readyRows: [], readyCount: 0, readyTotal: 0,
        genericQTitle: '', genericQBody: '', genericActions: [],
        barApprove: false, barParked: false, barApproved: false, approveLabel: 'Approve', approveOff: true, approveWhy: '',
        doApprove: () => {}, doInfo: () => {}, doReject: () => {}, doWithdrawState: () => {}, doWithdraw: () => {},
        parkedText: '', approvedBanner: '',
      };
      if (!item) return V;
      const kind = item.kind;
      const entries = item.entries || [];

      if (kind === 'failed') {
        const d = item.doc;
        Object.assign(V, this.preview(d, 1, null), {
          iFailed: true, pType: docTypeLabel(d), pTitle: d.filename,
          pLead: d.status === 'interrupted' ? 'Processing stopped before this file was finished, so nothing was extracted from it.' : 'This file couldn’t be processed, so nothing was extracted from it.',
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
            enter: () => this.setState({ hovRow: firstKey }), leave: () => this.setState({ hovRow: null }),
            tog: () => this.setState((p) => ({ excl: Object.assign({}, p.excl, { [e.entry_id]: !p.excl[e.entry_id] }) })),
          };
        });
        V.readyCount = count;
        V.readyTotal = rows.length;
        V.readyEmpty = rows.length === 0;
        V.readyHasRows = rows.length > 0;
        V.iReady = true;
        V.pType = 'Clean records';
        V.pTitle = rows.length ? plural(rows.length, 'record') + (rows.length === 1 ? ' looks clean' : ' look clean') : 'No clean records waiting';
        V.pLead = rows.length ? 'Arithmetic checks pass, nothing has two readings, and none has a possible match. Clean means nothing unusual was found, not that it’s proven correct. Hover a row to see its source.'
          : 'Every record without a question has been approved.';
        const hk = s.hovRow || (rows[0] && rows[0].source_records[0] ? refKey(rows[0].source_records[0]) : null);
        const HR = hk ? M.recByKey[hk] : null;
        if (HR) Object.assign(V, this.preview(HR.doc, ((HR.rec.attributes || {}).pages || [])[0] || 1, null));
        if (rows.length) {
          const chosen = rows.filter((e) => !s.excl[e.entry_id]);
          Object.assign(V, {
            barApprove: true, approveLabel: 'Approve ' + plural(count, 'record'), approveOff: count === 0,
            approveWhy: count === 0 ? 'Select at least one record.' : '',
            doApprove: () => this.runApproval(chosen, 'approve', plural(chosen.length, 'record') + ' approved.'),
            doInfo: () => this.toast('Open a single record from Files to mark it as needing information.'),
            doReject: () => this.toast('Open a single record from Files to reject it.'),
          });
        }
        return V;
      }

      // record-based items: tea, wick, generic (one record) and tansy (a group)
      const recsOf = kind === 'tansy' ? item.all : [item.R];
      const R = recsOf[0];
      const rec = R.rec;
      const d = R.doc;
      const cur = recCurrency(rec, R.sum);
      const accepted = !!s.accepted[R.key];
      const allFields = (rec.fields || []).concat(...(rec.children || []).map((c) => c.fields || []));
      const focus = s.hovField ? allFields.find((f) => f.path === s.hovField) : null;
      Object.assign(V, this.preview(d, ((rec.attributes || {}).pages || [])[0] || 1, focus ? fieldEvidence(focus, rec) : null));
      V.fields = this.fieldRows(R, s, me, accepted);
      V.hasFields = V.fields.length > 0;
      V.checks = this.checkRows(R, M);
      V.changeLine = this.changeLine(R, me);
      const odd = (rec.fields || []).filter((f) => f.kind !== 'observed' && f.kind !== 'absent').map((f) => f.name + '.kind ' + f.kind);
      const reasons = [].concat(...(rec.routings || []).filter((r) => r.policy_id === M.policy).map((r) => r.reasons || []));
      V.techLine = ['record ' + rec.record_id, 'source ' + d.filename, 'route ' + R.route, 'revision ' + rec.revision]
        .concat(odd, reasons.length ? ['reasons ' + reasons.join(', ')] : []).join(' · ');
      const type = rec.record_type;
      const media = d.source && d.source.media_type;
      V.pType = type === 'receipt' ? (media && media.startsWith('image/') ? 'Receipt · photo' : d.extraction && d.extraction.document_type === 'email_receipt' ? (media === 'message/rfc822' ? 'Forwarded email · receipt' : 'Email printout · receipt') : 'Receipt')
        : type === 'invoice' ? 'Invoice · obligation' : type === 'bank_line' ? 'Bank line · statement' : humanize(type);
      V.pTitle = kind === 'tansy' ? item.name : R.name;
      const amt = primaryAmount(rec, R.sum);
      const ref = curVal(fieldOf(rec, 'document_ref'));

      if (kind === 'tea') {
        const f = R.amountF;
        const v = curVal(f);
        const corrected = f.kind === 'human_corrected';
        const derived = f.kind === 'derived';
        const absent = obsStatus(f) === 'absent';
        const label = fieldLabel(f.name, type);
        V.iTea = true;
        V.pLead = corrected ? 'The printed ' + label.toLowerCase() + ' couldn’t be read. You entered it from the original.'
          : derived ? 'The printed ' + label.toLowerCase() + ' couldn’t be read. The amounts that could be read give a provisional ' + label.toLowerCase() + '.'
            : absent ? 'No ' + label.toLowerCase() + ' is printed. Enter it from the original if you have it.'
              : 'The printed ' + label.toLowerCase() + ' couldn’t be read, and the other amounts aren’t enough to calculate it. Enter it from the original.';
        V.teaShown = v == null ? '—' : money(v, cur);
        V.teaShownNote = corrected ? 'entered by you' : derived ? (accepted ? 'accepted as provisional' : 'provisional · calculated') : absent ? 'not printed' : 'can’t be read or calculated';
        const sub = fieldOf(rec, 'subtotal');
        const inputs = (derived && f.verdict && f.verdict.resolution && f.verdict.resolution.input_fields) || [];
        const allFields = (rec.fields || []).concat(...(rec.children || []).map((c) => c.fields || []));
        const byPath = (p) => allFields.find((x) => x.path === p);
        let taxCents = null;
        inputs.filter((p) => !/\/subtotal$/.test(p)).forEach((p) => { const c = cents(curVal(byPath(p))); if (c != null) taxCents = (taxCents || 0) + c; });
        if (taxCents == null) {
          (rec.children || []).forEach((c) => {
            const isTax = Object.values(c.attributes || {}).some((x) => typeof x === 'string' && /tax/i.test(x));
            if (!isTax) return;
            const af = (c.fields || []).find((x) => x.name === 'amount');
            const cc = cents(curVal(af));
            if (cc != null) taxCents = (taxCents || 0) + cc;
          });
        }
        V.teaSub = curVal(sub) != null ? money(curVal(sub), cur) : 'not read';
        V.teaTax = taxCents != null ? money(taxCents / 100, cur) : 'not read';
        V.teaCalc = derived && v != null ? money(v, cur) : '—';
        V.teaEyebrow = corrected ? label + ' corrected by you'
          : derived ? label + ' unreadable · recovered with arithmetic'
            : absent ? label + ' not printed' : label + ' unreadable · enter it';
        V.teaAssume = derived ? 'Assumes no tip, fee or discount below the tax line that wasn’t already included in the amounts above.' : '';
        V.teaUnknown = derived || (!corrected && !absent)
          ? 'Still unknown what the printed ' + label.toLowerCase() + ' said. This is not a confirmed amount, and exports will say so.'
          : '';
        const hasDerived = derived && v != null;
        const fixing = s.fixing === R.key;
        const done = !fixing && (corrected || (derived && accepted));
        V.teaIdle = !done && !fixing && hasDerived;
        V.teaFixing = !done && (fixing || !hasDerived);
        V.teaDone = done;
        V.teaAcceptLabel = 'Accept ' + V.teaShown + ' as provisional';
        V.teaDoneText = corrected ? 'Saved your correction (' + V.teaShown + '). The original is kept.' : 'Accepted ' + V.teaShown + ' as provisional. Exports mark it as calculated.';
        const typed = String(s.teaFix || '').replace(/[$,\s]/g, '');
        const typedOk = /^\d+(\.\d{1,2})?$/.test(typed) && Number(typed) > 0;
        V.teaFixBad = !typedOk;
        V.teaAccept = () => {
          if (!hasDerived) return;
          this.setState((p) => ({ accepted: Object.assign({}, p.accepted, { [R.key]: true }) }));
          this.toast('Accepted as provisional. It stays marked as calculated, not confirmed cash.');
        };
        V.teaStartFix = () => this.setState({ fixing: R.key, teaFix: '' });
        V.teaCancelFix = () => this.setState({ fixing: null, teaFix: '' });
        V.teaType = (e) => this.setState({ teaFix: e.target.value });
        V.teaReason = (e) => this.setState({ teaWhy: e.target.value });
        V.teaSaveFix = () => {
          if (!typedOk) return;
          const value = Number(typed).toFixed(2);
          this.correct(R, f, value, s.teaWhy || TEA_REASONS[0], label + ' saved as ' + money(value, cur) + '. The original is kept.')
            .then(() => this.setState({ fixing: null, teaFix: '' }));
        };
        V.teaUndo = () => {
          if (corrected) {
            this.setState({ fixing: R.key, teaFix: '' });
            this.toast('Enter the new amount. Your earlier correction stays in History.');
          } else {
            this.setState((p) => { const a = Object.assign({}, p.accepted); delete a[R.key]; return { accepted: a }; });
          }
        };
      } else if (kind === 'wick') {
        const f = R.dateF;
        const cands = f.candidates || [];
        const raw = (f.observation && f.observation.raw_text) || cands.join(' / ');
        const chosen = curVal(f);
        V.iWick = true;
        const docTotal = num(curVal(fieldOf(rec, 'total')));
        const leadAmt = docTotal != null ? docTotal : amt.value;
        const due = num(curVal(fieldOf(rec, 'amount_due')));
        V.pLead = roleName(type) + (ref ? ' ' + ref : '') + (leadAmt != null ? ' for ' + money(leadAmt, cur) : '') + '. ' +
          (f.kind === 'human_corrected' && chosen ? 'You chose ' + dLong(chosen) + ' from the two readings of the printed date.' : 'The printed date reads two ways.') +
          (curVal(fieldOf(rec, 'payment_state')) === 'partially_paid' ? ' It is partly paid' + (due != null ? ' (' + money(due, cur) + ' still due)' : '') + '.' : '');
        V.wickRaw = raw;
        const digits = (String(raw).match(/\d+/g) || []).map(Number);
        const others = M.entries.filter((e) => e !== R.entry).map((e) => dayNo(e.entry_date)).filter((x) => x != null);
        const nearest = (iso) => {
          const dn = dayNo(iso);
          if (dn == null || !others.length) return null;
          return Math.min(...others.map((o) => Math.abs(o - dn)));
        };
        const opt = (iso) => {
          const p = parseIso(iso);
          const hint = p && digits.length >= 2 ? (digits[0] === p.m && digits[1] === p.d ? 'Month first (US style)' : digits[0] === p.d && digits[1] === p.m ? 'Day first' : 'Another reading') : '';
          const n = nearest(iso);
          const note = n == null ? '' : n === 0 ? 'Same day as another document here' : 'Nearest other document: ' + plural(n, 'day') + ' away';
          return { label: dLong(iso), hint, note, n };
        };
        const A = opt(cands[0]);
        const B = opt(cands[1]);
        V.wickOptA = A.label; V.wickOptAHint = A.hint; V.wickOptANote = A.note;
        V.wickOptB = B.label; V.wickOptBHint = B.hint; V.wickOptBNote = B.note;
        V.optA = 'opt' + (chosen && chosen === cands[0] ? ' on' : '');
        V.optB = 'opt' + (chosen && chosen === cands[1] ? ' on' : '');
        const pick = (iso) => () => {
          if (chosen === iso) { this.toast('That date is already recorded.'); return; }
          this.correct(R, f, iso, 'Chosen from the two readings of the printed date “' + raw + '”', 'Date recorded as ' + dLong(iso) + ', as your correction.');
        };
        V.pickA = pick(cands[0]);
        V.pickB = pick(cands[1]);
        V.wickDone = chosen != null && f.kind === 'human_corrected';
        V.wickChosen = chosen ? dLong(chosen) : '';
        V.wickUndo = () => this.toast('Corrections can’t be erased. Pick the other date to change it; History keeps both.');
        const payState = curVal(fieldOf(rec, 'payment_state'));
        const paid = num(curVal(fieldOf(rec, 'amount_paid')));
        if (payState === 'partially_paid' && due != null) {
          V.wickPartial = true;
          V.wickPartialText = money(due, cur) + ' is still owed'
            + (paid != null ? ' after a ' + money(paid, cur) + ' payment shown on the document' : '')
            + '. This is an obligation, not cash. No bank line in this batch pays it.';
        }
      } else if (kind === 'tansy') {
        const all = item.all;
        const missing = all.filter((x) => curVal(x.curF) == null);
        const code = M.declaredCode || (s.currency || '').trim().toUpperCase() || 'USD';
        V.iTansy = true;
        V.pLead = plural(all.length, 'record') + (all.length === 1 ? ' shows' : ' show') + ' no currency. The amounts were read; only the currency is missing.';
        V.tansyLead = (all.length === 1 ? 'This record shows' : 'These records show') + ' no currency symbol. '
          + (M.declaredCode ? 'This batch is declared as ' + code + '.' : 'Declare ' + code + ' to apply it, marked as declared rather than read.');
        V.tansyRows = all.map((x) => {
          const pa = primaryAmount(x.rec, x.sum);
          const pd = primaryDate(x.rec, x.sum);
          return { file: x.doc.filename, meta: [x.name, pa.value != null ? plainSigned(pa.value) : null, pd.value ? dShort(pd.value) : null].filter(Boolean).join(' · ') };
        });
        V.tansyOpen = missing.length > 0;
        V.tansyDone = missing.length === 0;
        V.tansyDoneText = code + ' declared for ' + plural(all.length, 'record') + '.';
        V.tansyDeclareLabel = 'Declare ' + code + (missing.length > 1 ? ' for all ' + missing.length : '');
        V.tansyDeclare = () => {
          if (!/^[A-Z]{3}$/.test(code)) { this.toast('Set a three-letter currency first.'); return; }
          this.declareCurrency(item, code);
        };
        V.tansyUndo = () => {
          if (M.declaredInReview && !M.settings.locked) {
            this.act(async () => {
              const r = await call(bu(this.state.batchId, '/settings'), { method: 'PUT', json: { currency: null, declared_by: this.state.reviewer.trim() } });
              if (!r.ok) throw apiError(r);
              this.toast('Currency declaration removed. History keeps a note of it.');
            });
          } else {
            this.toast('This can’t be undone now: review decisions were made after it. History keeps the declaration.');
          }
        };
      } else {
        V.iGeneric = true;
        const codes = [].concat(reasons, (rec.flags || []).map((f) => f.code), R.entry ? R.entry.flags || [] : []);
        const texts = [];
        codes.forEach((c) => {
          const base = String(c).split(':')[0];
          const t = REASON_TEXT[base] || FLAG_TEXT[base];
          if (t && !texts.includes(t)) texts.push(t);
        });
        V.genericQTitle = R.route === 'exception' ? 'Blocking problem' : R.route === 'review' ? 'Worth a look' : 'Looks clean';
        V.genericQBody = texts.slice(0, 3).join(' ') || (R.route === 'clean' ? 'Nothing unusual was found. Clean means no check raised a question, not that the record is proven correct.' : 'Something about this record needs a human look. Compare it with the original before approving.');
        V.pLead = R.route === 'clean' ? 'Nothing unusual was found in this record.' : R.route === 'exception' ? 'A blocking problem was found. You can still record a decision, but blocked records stay out of posting.' : 'Something here is worth checking against the original.';
        const linkIds = (R.entry && R.entry.open_link_ids) || [];
        V.genericActions = linkIds.filter((id) => M.linkById[id]).map((id) => ({ label: 'Review the possible match', cls: 'btn', run: () => this.select('m:' + id) }));
      }

      // ---- action bar ----
      const ownEntries = kind === 'tansy' ? entries : uniqEntries([R.entry]);
      const allApproved = ownEntries.length > 0 && ownEntries.every((e) => e.review_state === 'approved');
      const parked = ownEntries.filter((e) => e.review_state === 'needs_info' || e.review_state === 'rejected');
      const pending = ownEntries.filter((e) => e.review_state === 'unreviewed');
      const openLinked = ownEntries.some((e) => (e.open_link_ids || []).length);
      V.barApproved = allApproved;
      V.barParked = !allApproved && parked.length > 0 && pending.length === 0;
      V.barApprove = !V.barApproved && !V.barParked && ownEntries.length > 0;
      V.approveLabel = kind === 'tea' ? (R.amountF.kind === 'human_corrected' ? 'Approve corrected total' : R.amountF.kind === 'derived' ? 'Approve with derived total' : 'Approve receipt')
        : kind === 'tansy' ? (pending.length > 1 ? 'Approve all ' + pending.length + ' records' : 'Approve record')
          : 'Approve ' + roleName(type).toLowerCase();
      let why = '';
      if (openLinked) why = 'Decide the possible match first.';
      else if (item.state === 'decide' && kind === 'tea') why = R.amountF.kind === 'derived' ? 'Accept or enter the total first.' : 'Enter the total first.';
      else if (item.state === 'decide' && kind === 'wick') why = 'Choose the date first.';
      else if (item.state === 'decide' && kind === 'tansy') why = 'Declare the currency first.';
      V.approveOff = !!why || pending.length === 0;
      if (!why && R.route === 'exception' && kind !== 'tansy') why = 'Approval is recorded, but a blocked record stays out of posting.';
      V.approveWhy = why;
      V.doApprove = () => {
        if (V.approveOff) return;
        this.runApproval(pending, 'approve', pending.length > 1 ? plural(pending.length, 'record') + ' approved.' : 'Approved.');
      };
      V.doInfo = () => this.runApproval(pending, 'needs_info', 'Parked as needing more information.');
      V.doReject = () => this.runApproval(pending, 'reject', 'Rejected. It stays visible but won’t be used for posting.');
      V.doWithdrawState = () => this.runApproval(parked, 'withdraw', 'Back to unreviewed.');
      V.doWithdraw = () => this.runApproval(ownEntries.filter((e) => e.review_state === 'approved'), 'withdraw', 'Approval withdrawn.');
      V.parkedText = parked.some((e) => e.review_state === 'needs_info') ? 'Parked: needs more information.' : 'Rejected: won’t be used for posting.';
      const derivedApproved = kind === 'tea' && R.amountF.kind === 'derived';
      const correctedApproved = (rec.fields || []).some((f) => f.kind === 'human_corrected');
      const notPosting = ownEntries.some((e) => e.review_state === 'approved' && !e.posting_eligible);
      V.approvedBanner = 'Approved' + (derivedApproved ? ' with a calculated total' : correctedApproved ? ' with your correction' : '') + (notPosting ? ' · stays out of posting' : '');
      return V;
    }

    matchVals(item, M, s) {
      const V = {
        matchEyebrow: '', matchLead: '', matchFor: [], matchAgainst: [], matchTech: '',
        matchARole: '', matchAFile: '', matchAAmt: '', matchAMeta: '', matchAName: '', matchADateLabel: '', matchADate: '', matchAAmtLabel: '', matchAAmtPlain: '', matchAExtra: '',
        matchBRole: '', matchBFile: '', matchBAmt: '', matchBMeta: '', matchBName: '', matchBDateLabel: '', matchBDate: '', matchBAmtLabel: '', matchBAmtPlain: '', matchBExtra: '',
        matchOpen: false, matchDecided: false, matchConfirmOff: true, matchConfirmWhy: '', matchSeparateWhy: '',
        confirmMatch: () => {}, keepSeparate: () => {}, leaveOpen: () => {}, undoMatch: () => {},
        matchResultTitle: '', matchResultSub: '', matchCanUndo: false, matchCanApprove: false, matchApproved: false,
        approveMatch: () => {}, withdrawMatch: () => {},
      };
      if (!item || !item.link) return V;
      const l = item.link;
      let A = l.a_summary || {};
      let B = l.b_summary || {};
      if (A.record_type === 'bank_line' && B.record_type !== 'bank_line') { const t = A; A = B; B = t; }
      const f = l.features || {};
      const open = OPEN_LINK.has(l.status);
      const reopened = !open && !!s.reopen[l.link_id];
      const entries = item.entries;
      const approvedAll = entries.length > 0 && entries.every((e) => e.review_state === 'approved');
      const anyApproved = entries.some((e) => e.review_state === 'approved');
      const side = (sm) => {
        const R = M.recByKey[sm.key];
        const isBank = sm.record_type === 'bank_line';
        const a = num(sm.amount);
        const extraRef = R ? curVal(fieldOf(R.rec, 'document_ref')) : null;
        const card = R ? curVal(fieldOf(R.rec, 'card_last4')) : null;
        return {
          role: roleName(sm.record_type), file: sm.filename || '',
          amt: a == null ? '—' : money(isBank ? a : Math.abs(a), sm.currency),
          meta: (isBank ? 'Posted ' : 'Dated ') + dLong(sm.date) + (sm.currency ? '' : ' · currency not printed'),
          name: sm.counterparty || sm.filename || '', dateLabel: fieldLabel(sm.date_field || 'document_date', sm.record_type),
          date: dLong(sm.date), amtLabel: fieldLabel(sm.amount_field || 'total', sm.record_type),
          amtPlain: a == null ? '—' : isBank ? plainSigned(a) : f2(a),
          extra: extraRef ? 'Ref ' + extraRef : card ? 'Card ····' + card : '',
        };
      };
      const a = side(A);
      const b = side(B);
      const pre = (x, p) => Object.keys(x).forEach((k) => { V['match' + p + k.charAt(0).toUpperCase() + k.slice(1)] = x[k]; });
      pre(a, 'A');
      pre(b, 'B');
      const openLinks = M.links.filter((x) => OPEN_LINK.has(x.status));
      const idx = openLinks.indexOf(l);
      V.matchEyebrow = open ? (l.status === 'ambiguous' ? 'One of several possible matches' : 'Possible same payment') + (openLinks.length > 1 && idx >= 0 ? ' · ' + (idx + 1) + ' of ' + openLinks.length : '')
        : l.status === 'confirmed' ? 'Match confirmed' : 'Kept separate';
      const roleA = a.role.toLowerCase();
      const roleB = b.role.toLowerCase();
      const art = (w) => (/^[aeiou]/.test(w) ? 'An ' : 'A ');
      V.matchLead = art(roleA) + roleA + (A.counterparty ? ' from ' + A.counterparty : '') + ' and a ' + roleB + ' have the same amount. ' + (open
        ? 'If they are one payment, it should be counted once. Until you decide, both records are blocked from approval and both stay on the worksheet.'
        : l.status === 'confirmed'
          ? 'You confirmed they are one payment, so the worksheet counts it once. Both source rows are kept and can be shown.'
          : 'You kept them separate, so each counts on its own.');

      const pros = [];
      const cons = [];
      const ov = num(f.merchant_token_overlap);
      const days = num(f.days_apart);
      if (f.amount === 'exact') pros.push({ a: 'Amount is identical.', b: a.amt + ' on the ' + roleA + ', ' + b.amt + ' on the ' + roleB + '.' });
      if (f.reference === 'match') pros.push({ a: 'A reference matches.', b: 'The same reference appears on both.' });
      if (ov != null && ov >= 0.5) pros.push({ a: ov >= 1 ? 'Name matches.' : 'Names overlap.', b: f.merchant_tokens_matched ? '“' + f.merchant_tokens_matched + '” appears on both.' : 'The merchant appears on both.' });
      if (f.card_last4 === 'match') pros.push({ a: 'Same card.', b: 'The last four digits agree.' });
      if (f.date_check === 'in_window') pros.push({ a: 'Dates fit.', b: days == null ? 'The dates fall inside the usual window.' : days === 0 ? 'Same date on both.' : 'The ' + roleB + ' is ' + plural(Math.abs(days), 'day') + ' after the ' + roleA + ', inside the usual ' + String(f.date_window_days || '').replace('..', '–') + ' days.' });
      if (f.attribution === 'consistent') pros.push({ a: 'Names on the accounts fit.', b: 'The billed party and the account holder don’t conflict.' });
      if (f.reference !== 'match') cons.push({ a: 'Only these clues link them.', b: 'Neither document names the other.' });
      if (l.status === 'ambiguous') cons.push({ a: 'Not the only candidate.', b: 'Another pairing for one of these records is also plausible.' });
      const rivals = (l.competing_summaries || []).filter(Boolean);
      if (rivals.length) cons.push({ a: 'Another record also fits.', b: rivals.map((r) => (r.counterparty || r.filename) + ' (' + money(r.amount, r.currency) + ')').join(', ') + (rivals.length === 1 ? ' has' : ' have') + ' the same amount.' });
      if (f.card_last4 === 'mismatch') cons.push({ a: 'Card numbers differ.', b: 'The last four digits don’t agree.' });
      else if (f.card_last4 !== 'match') cons.push({ a: 'No card to compare.', b: 'At least one record shows no card number.' });
      if (ov != null && ov < 0.5 && f.reference === 'match') cons.push({ a: 'Names only partly match.', b: 'The link rests on the reference.' });
      if (f.date_check === 'gap_exceeds_window' && days != null) cons.push({ a: 'Dates are far apart.', b: plural(Math.abs(days), 'day') + ' between them, more than usual for one payment.' });
      String(f.warnings || '').split(/\s+/).filter(Boolean).forEach((w) => {
        const t = LINK_WARN[w];
        cons.push(t ? { a: t[0], b: t[1] } : { a: humanize(w.toLowerCase()) + '.', b: '' });
      });
      const dedupe = (list) => list.filter((x, i) => list.findIndex((y) => y.a === x.a) === i);
      V.matchFor = dedupe(pros);
      V.matchAgainst = dedupe(cons.length ? cons : [{ a: 'Nothing obvious argues against it.', b: 'That still isn’t proof. Check the originals if unsure.' }]);
      V.matchTech = [l.link_id, l.relation, 'status ' + l.status, l.score != null ? 'score ' + l.score : null, l.policy_id + ' ' + l.policy_version]
        .concat(Object.keys(f).sort().map((k) => k + '=' + f[k])).filter(Boolean).join(' · ') + (l.explanation ? ' — ' + l.explanation : '');

      let confirmWhy = 'They’ll count once. Both source rows stay visible.';
      let confirmOff = false;
      const pair = [refKey(l.a), refKey(l.b)];
      if (A.currency && B.currency && A.currency !== B.currency) { confirmOff = true; confirmWhy = 'These records use different currencies, so they can’t be one payment.'; }
      else if (entries.some((e) => e.review_state === 'rejected')) { confirmOff = true; confirmWhy = 'One of these records was rejected. Withdraw that first.'; }
      else if (M.links.some((x) => x !== l && x.status === 'confirmed' && (pair.includes(refKey(x.a)) || pair.includes(refKey(x.b))))) { confirmOff = true; confirmWhy = 'One of these records is already in a confirmed match.'; }
      V.matchOpen = open || reopened;
      V.matchDecided = !open && !reopened;
      V.matchConfirmOff = confirmOff || (reopened && l.status === 'confirmed');
      V.matchConfirmWhy = reopened && l.status === 'confirmed' ? 'This is the current decision.' : confirmWhy;
      V.matchSeparateWhy = reopened && l.status === 'rejected' ? 'This is the current decision.' : 'Both rows stay and are counted separately. Both can then be approved.';
      const clearReopen = () => this.setState((p) => { const r = Object.assign({}, p.reopen); delete r[l.link_id]; return { reopen: r }; });
      V.confirmMatch = () => {
        if (V.matchConfirmOff) return;
        this.decideLink(l, 'confirm');
      };
      V.keepSeparate = () => {
        if (reopened && l.status === 'rejected') { clearReopen(); return; }
        this.decideLink(l, 'reject');
      };
      V.leaveOpen = () => {
        if (reopened) { clearReopen(); this.toast('Decision unchanged.'); return; }
        this.toast('Left unresolved. Both records stay blocked from approval.');
        const nextIt = M.items.find((it) => (it.state === 'decide' || it.state === 'parked') && it.id !== item.id);
        if (nextIt) this.select(nextIt.id);
      };
      const amount = money(B.record_type === 'bank_line' ? B.amount : A.amount, B.record_type === 'bank_line' ? B.currency : A.currency);
      V.matchApproved = !open && approvedAll;
      V.matchResultTitle = l.status === 'confirmed' ? 'Confirmed: one payment of ' + amount.replace(/^−/, '') : 'Kept separate';
      const blockedElsewhere = entries.some((e) => (e.open_link_ids || []).length);
      V.matchResultSub = approvedAll ? 'Both records are approved.' : l.status === 'confirmed'
        ? 'The records now count once on the worksheet. Both source rows stay visible.' + (blockedElsewhere ? ' Another possible match still blocks approval.' : '')
        : 'Neither record is treated as paying the other. Both rows stay, and both can now be approved.' + (blockedElsewhere ? ' Another possible match still blocks approval.' : '');
      V.matchCanUndo = !open && !reopened && !anyApproved;
      V.matchCanApprove = !open && !reopened && !approvedAll && !blockedElsewhere && entries.some((e) => e.review_state === 'unreviewed');
      V.undoMatch = () => {
        this.setState((p) => ({ reopen: Object.assign({}, p.reopen, { [l.link_id]: true }) }));
        this.toast('Choose again. Your earlier decision stays in History.');
      };
      V.approveMatch = () => {
        const todo = entries.filter((e) => e.review_state === 'unreviewed');
        this.runApproval(todo, 'approve', todo.length > 1 ? 'Both records approved.' : 'Approved.');
      };
      V.withdrawMatch = () => this.runApproval(entries.filter((e) => e.review_state === 'approved'), 'withdraw', 'Approval withdrawn.');
      return V;
    }

    entryStatus(e, M) {
      const recs = (e.source_records || []).map((r) => M.recByKey[refKey(r)]).filter(Boolean);
      const derived = recs.some((R) => R.amountF && R.amountF.kind === 'derived');
      const corrected = recs.some((R) => (R.rec.fields || []).some((f) => f.kind === 'human_corrected'));
      const declared = recs.some((R) => R.curF && curVal(R.curF) != null);
      if (e.review_state === 'approved') {
        const extra = derived ? ' · calculated total' : corrected ? ' · corrected' : declared ? ' · currency declared' : '';
        return ['Approved' + extra + (e.posting_eligible ? '' : ' · not for posting'), 'ok'];
      }
      if (e.review_state === 'rejected') return ['Rejected', 'er'];
      if (e.review_state === 'needs_info') return ['Needs info', 'wn'];
      if ((e.open_link_ids || []).length) return ['Waiting on match', 'wn'];
      if (derived) return ['Total calculated, not confirmed', 'wn'];
      if (e.signed_amount == null && e.transaction_kind !== 'obligation') return ['Amount unknown', 'wn'];
      if (recs.some((R) => R.dateF && curVal(R.dateF) == null)) return ['Date unconfirmed', 'wn'];
      if (recs.some((R) => R.curF && curVal(R.curF) == null)) return ['Currency not printed', 'wn'];
      if (e.route === 'exception') return ['Needs a decision', 'wn'];
      if (e.route === 'review') return ['Worth a look', 'm2'];
      return ['Looks clean', 'm2'];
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
      let derivedN = 0;
      const rows = [];
      const sorted = M.entries.slice().sort((x, y) => ((dayNo(x.entry_date) ?? 1e9) - (dayNo(y.entry_date) ?? 1e9)) || String(x.description || '').localeCompare(String(y.description || '')));
      sorted.forEach((e) => {
        const members = (e.members || []).filter(Boolean);
        const multi = members.length > 1;
        const recs = (e.source_records || []).map((r) => M.recByKey[refKey(r)]).filter(Boolean);
        const lead = members.find((m) => m.record_type !== 'bank_line') || members[0] || {};
        const derived = recs.some((R) => R.amountF && R.amountF.kind === 'derived');
        const st = this.entryStatus(e, M);
        const rejected = e.review_state === 'rejected';
        let amt;
        let acls = '';
        let amtCents = null;
        if (e.transaction_kind === 'obligation') {
          const R = recs[0];
          const due = R ? curVal(fieldOf(R.rec, 'amount_due')) ?? curVal(fieldOf(R.rec, 'total')) : null;
          amt = due != null ? money(due, e.currency) + ' due' : 'Amount due unknown';
          acls = 'm3';
          if (due != null && !rejected && e.currency && e.currency === main) owed += cents(due);
        } else if (e.signed_amount == null) {
          amt = 'Unknown';
          acls = 'wn';
        } else {
          amt = money(e.signed_amount, e.currency);
          amtCents = cents(e.signed_amount);
          acls = rejected ? 'm3' : derived ? 'v-d' : amtCents > 0 ? 'ok' : '';
        }
        if (amtCents != null && !rejected) {
          if (!e.currency) noCur += 1;
          else if (e.currency !== main) otherCur += 1;
          else if (amtCents < 0) out += -amtCents;
          else inn += amtCents;
          if (derived) derivedN += 1;
        }
        const kids = !!s.open[e.entry_id];
        const files = [...new Set(members.map((m) => m.filename).filter(Boolean))];
        rows.push({
          date: dShort(e.entry_date), name: lead.counterparty || e.description || lead.filename || 'Record',
          kind: multi ? members.map((m) => roleName(m.record_type)).join(' + ') + ' · counted once'
            : kindLine(lead.record_type, e.transaction_kind) + (e.possible_double_counting ? ' · may duplicate another row' : ''),
          file: files.join(' + '), amt, acls, status: st[0], scls: st[1],
          canToggle: multi, toggleText: kids ? 'Hide sources' : 'Show sources',
          toggle: () => this.setState((p) => ({ open: Object.assign({}, p.open, { [e.entry_id]: !p.open[e.entry_id] }) })),
          pad: '0px', bg: 'transparent',
        });
        if (multi && kids) {
          members.forEach((m) => rows.push({
            date: dShort(m.date), name: roleName(m.record_type), kind: 'Source row kept', file: m.filename || '',
            amt: m.amount == null ? '—' : money(m.amount, m.currency), acls: 'm3', status: 'Source', scls: 'm3',
            canToggle: false, toggleText: '', toggle: () => {}, pad: '14px', bg: '#FAF9F5',
          }));
        }
      });
      const warn = [];
      const openLinks = M.links.filter((l) => OPEN_LINK.has(l.status));
      if (openLinks.length) {
        let over = 0;
        openLinks.forEach((l) => {
          const x = Math.abs(cents((l.a_summary || {}).amount) || 0);
          const y = Math.abs(cents((l.b_summary || {}).amount) || 0);
          over += Math.min(x, y);
        });
        warn.push(plural(openLinks.length, 'possible match', 'possible matches') + (openLinks.length === 1 ? ' is' : ' are') + ' undecided. Until you decide, the same money may appear twice' + (over ? ', so totals may be overstated by up to ' + money(over / 100, main) : '') + '.');
      }
      if (derivedN) warn.push(plural(derivedN, 'amount') + (derivedN === 1 ? ' is' : ' are') + ' calculated, not read from the document, and not confirmed cash.');
      if (noCur) warn.push(plural(noCur, 'row') + ' with no currency ' + (noCur === 1 ? 'is' : 'are') + ' left out of these totals.');
      if (otherCur) warn.push(plural(otherCur, 'row') + ' in other currencies ' + (otherCur === 1 ? 'is' : 'are') + ' left out of these totals.');
      return {
        wsRows: rows, sumOut: money(out / 100, main), sumIn: money(inn / 100, main), sumOwed: money(owed / 100, main),
        sheetWarn: warn.length > 0, sheetWarnText: warn.join(' '),
        _openLinks: openLinks.length, _derived: derivedN,
      };
    }

    fileRows(M) {
      return M.docs.map((d) => {
        const recs = M.recs.filter((R) => R.doc === d);
        let detail;
        let tone = 'm2';
        let target = null;
        if (d.status === 'failed' || d.status === 'interrupted') { detail = d.status === 'interrupted' ? 'Processing was interrupted' : 'Couldn’t be read'; tone = 'er'; target = 'f:' + d.source_id; }
        else if (BUSY.has(d.status)) { detail = 'Still reading…'; tone = 'm3'; }
        else if (!recs.length) { detail = 'No financial content'; tone = 'm3'; }
        else {
          const issues = recs.map((R) => M.itemOfKey[R.key]).filter((it) => it && it.state !== 'approved' && it.state !== 'rejected');
          const first = issues[0];
          const label = (it) => ({ match: 'Possible match', tea: 'Total unreadable', wick: 'Date reads two ways', tansy: 'Currency not printed' }[it.kind]
            || (it.route === 'exception' ? 'Blocking problem' : 'Worth a look'));
          if (recs.length > 1) detail = plural(recs.length, recs[0].rec.record_type === 'bank_line' ? 'transaction' : 'record') + (issues.length ? ' · ' + issues.length + ' to check' : '');
          else detail = first ? label(first) : recs[0].entry && recs[0].entry.review_state === 'approved' ? 'Approved' : 'Looks clean';
          tone = issues.length ? 'wn' : 'm2';
          target = first ? first.id : M.itemOfKey[recs[0].key] ? M.itemOfKey[recs[0].key].id : 'r:' + recs[0].key;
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
      const cap = (t) => t.charAt(0).toUpperCase() + t.slice(1);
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
          out.text = 'Corrected ' + fieldLabel(name, sm && sm.record_type).toLowerCase() + ' · ' + ((sm && (sm.counterparty || sm.filename)) || 'record');
          out.hasDiff = true;
          out.from = ev.before != null ? formatValue(name, ev.before, cur) || String(ev.before) : 'blank';
          out.to = mark ? 'marked ' + mark[1] : ev.after != null ? formatValue(name, ev.after, cur) || String(ev.after) : 'blank';
          out.why = reason;
        } else out.text = humanize(ev.event_type || 'event');
        return out;
      };
      const all = [];
      (data.history.applied || []).forEach((ev) => all.push(Object.assign({ at: ev.at, who: ev.actor }, describe(ev))));
      (data.history.rejected || []).forEach((ev) => {
        const d = describe(ev);
        all.push({ at: ev.at, who: ev.actor, text: 'Not applied: ' + d.text.charAt(0).toLowerCase() + d.text.slice(1) + '. ' + eventOutcomeMessage({ outcome: 'rejected', reason_code: ev.reason_code, detail: ev.detail }), hasDiff: false });
      });
      (data.history.settings || []).forEach((ev) => all.push({
        at: ev.at, who: ev.actor,
        text: ev.after ? 'Declared the batch currency as ' + ev.after + '. Records without a printed currency use it, marked as declared.' : 'Removed the batch currency declaration.',
        hasDiff: !!ev.before, from: ev.before || '', to: ev.after || 'none', why: 'batch setting',
      }));
      all.sort((x, y) => String(y.at || '').localeCompare(String(x.at || '')));
      return all.map((h) => ({
        t: when(h.at), who: h.who === me ? h.who + ' (you)' : h.who || '', text: cap(h.text || ''),
        hasDiff: !!h.hasDiff, from: h.from || '', to: h.to || '', why: h.why || '',
      }));
    }

    openExport = () => {
      const M = this.model();
      if (!M.ready) { this.toast('Export is available once the batch has finished processing.'); return; }
      this.setState({ exp: true, expStage: 0 });
    };

    exportVals(M, W) {
      const s = this.state;
      const id = s.batchId;
      const unapp = M.recs.filter((R) => !R.entry || R.entry.review_state === 'unreviewed' || R.entry.review_state === 'needs_info').length;
      const rejected = M.recs.filter((R) => R.entry && R.entry.review_state === 'rejected').length;
      const openLinks = W._openLinks || 0;
      const allDone = M.ready && M.recs.length > 0 && unapp === 0 && openLinks === 0;
      const notes = [];
      if (unapp > 0) notes.push({ g: '!', cls: 'wn', t: unapp + ' of ' + plural(M.recs.length, 'record') + (unapp === 1 ? ' isn’t' : ' aren’t') + ' approved yet. They export marked as not approved.' });
      if (openLinks > 0) notes.push({ g: '!', cls: 'wn', t: plural(openLinks, 'possible match', 'possible matches') + (openLinks === 1 ? ' is' : ' are') + ' undecided. Both rows export, flagged, so a payment may be counted twice.' });
      M.recs.filter((R) => R.amountF && R.amountF.kind === 'derived').forEach((R) => {
        notes.push({ g: 'ƒ', cls: 'k-d', t: R.name + '’s amount (' + money(curVal(R.amountF), recCurrency(R.rec, R.sum)) + ') is calculated, not read. Both files mark it as derived.' });
      });
      const noCur = M.recs.filter((R) => R.curF && curVal(R.curF) == null).length;
      if (noCur) notes.push({ g: '!', cls: 'wn', t: plural(noCur, 'record') + (noCur === 1 ? ' has' : ' have') + ' no currency.' });
      if (rejected) notes.push({ g: '–', cls: 'm3', t: plural(rejected, 'rejected record') + ' still ' + (rejected === 1 ? 'appears' : 'appear') + ', marked rejected.' });
      notes.push({ g: '✓', cls: 'ok', t: 'Every source row is included. Matches never remove rows from the export.' });
      const dl = (url) => () => {
        const a = document.createElement('a');
        a.href = url;
        a.download = '';
        document.body.appendChild(a);
        a.click();
        a.remove();
      };
      const files = [];
      if (id && s.expCsv) files.push({ name: id + '.csv', meta: 'Cash review worksheet · ' + plural(M.entries.length, 'row') + ' with approval state and match status', dl: dl(bu(id, '/export.csv')) });
      if (id && s.expJson) files.push({ name: id + '.json', meta: plural(M.recs.length, 'record') + ' with value origins, match decisions and corrections', dl: dl(bu(id, '/export.json')) });
      return {
        allDone, expOpen: s.exp, expIdle: s.expStage === 0, expBuilding: s.expStage === 1, expReady: s.expStage === 2, expBuildingText: '',
        expTitle: allDone ? 'Everything is approved' : 'Export this batch',
        expLead: allDone ? 'All ' + M.recs.length + ' records are approved and every match is decided.' : 'You can export now. Anything unfinished is marked clearly in the files.',
        expNotes: notes, expCsv: s.expCsv, expJson: s.expJson,
        togCsv: () => this.setState({ expCsv: !s.expCsv }), togJson: () => this.setState({ expJson: !s.expJson }),
        expNone: !s.expCsv && !s.expJson, closeExport: () => this.setState({ exp: false, expStage: 0 }),
        runExport: () => { if (s.expCsv || s.expJson) this.setState({ expStage: 2 }); },
        expFiles: files, expCaveat: unapp > 0 || openLinks > 0,
        expCaveatText: unapp > 0 ? plural(unapp, 'record') + (unapp === 1 ? ' is' : ' are') + ' marked as not approved in these files. Finish review and export again for a clean set.'
          : 'A possible match is undecided and flagged in the files.',
      };
    }

    procVals(M, s, decLeft) {
      const st = s.status;
      const docs = (st && st.documents) || [];
      const busy = !!st && BUSY.has(st.status);
      const done = !!st && st.status === 'ready' && M.ready;
      const finished = docs.filter((d) => !BUSY.has(d.status)).length;
      const procFiles = docs.map((d) => {
        const D = M.docBySource[d.source_id];
        const isRead = d.status === 'processing';
        const isQ = d.status === 'queued';
        const isDone = !isRead && !isQ;
        let detail = isRead ? 'Reading…' : isQ ? 'Waiting' : '';
        let tone = 'm3';
        let dtone = 'm3';
        let glyph = '–';
        if (isDone) {
          if (d.status === 'failed') { detail = (D ? docTypeLabel(D) : 'Unknown') + ' · couldn’t be read'; tone = 'er'; dtone = 'er'; glyph = '×'; }
          else if (d.status === 'interrupted') { detail = 'Interrupted'; tone = 'wn'; dtone = 'wn'; glyph = '!'; }
          else {
            const recs = M.recs.filter((R) => R.doc.source_id === d.source_id);
            const issue = recs.some((R) => { const it = M.itemOfKey[R.key]; return it && it.state !== 'approved'; });
            const n = d.records == null ? recs.length : d.records;
            detail = (D ? docTypeLabel(D) : 'Read') + ' · ' + (n ? plural(n, recs[0] && recs[0].rec.record_type === 'bank_line' ? 'transaction' : 'record') : 'no financial content');
            tone = !n ? 'm3' : issue ? 'wn' : 'ok';
            dtone = !n ? 'm3' : issue ? 'wn' : 'm2';
            glyph = !n ? '–' : issue ? '!' : '✓';
          }
        }
        return { name: d.filename, isRead, isQ, isDone, detail, tone, dtone, glyph };
      });
      const routes = { clean: 0, review: 0, exception: 0 };
      M.recs.forEach((R) => { routes[R.route] = (routes[R.route] || 0) + 1; });
      const failedN = docs.filter((d) => d.status === 'failed').length;
      const openN = M.links.filter((l) => OPEN_LINK.has(l.status)).length;
      let title = 'Reading your documents';
      let sub = 'This usually takes under a minute.';
      if (done) { title = 'Here’s what we found'; sub = plural(docs.length, 'file') + ' read. Originals are kept untouched.'; }
      else if (st && (st.status === 'failed' || st.status === 'interrupted')) { title = 'Processing stopped'; sub = st.status_detail || 'The batch couldn’t be finished. Files that were read are kept.'; }
      else if (!st) sub = 'Uploading…';
      return {
        procTitle: title, procSub: sub, procFiles, procDone: done, procBusy: busy || !st, procCount: finished, procTotal: docs.length,
        foundRecords: M.recs.length, foundSub: 'records from ' + plural(docs.length, 'file'),
        foundClean: routes.clean || 0, foundReview: routes.review || 0, foundException: routes.exception || 0, foundMatches: openN,
        foundNote: 'Clean means no check raised a question, not that a record is proven correct.' + (failedN ? ' ' + plural(failedN, 'file') + ' couldn’t be read and produced no records.' : ''),
        startReview: () => this.go({ screen: 'work', nav: 'review', sel: null, hovField: null, hovRow: null }),
        startReviewLabel: decLeft > 0 ? 'Start with ' + plural(decLeft, 'decision') : 'Review and approve',
        startReviewHint: 'Nothing is posted anywhere. You can export at any point.',
      };
    }
  }

  return Component;
})();
