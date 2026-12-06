// Shared projections over batch state for overview, review and reconcile.
// All values come from the live API payload — nothing is hardcoded.

import { fieldLabel, describeReason, describeFlag, routeInfo } from "./glossary.js";

const PRIMARY_POLICY = "evidence_neutral";

const SUMMARY_FIELDS = {
  receipt: ["merchant", "total", "document_date", "payment_method", "amount_paid", "currency"],
  invoice: ["merchant", "total", "document_date", "amount_due", "amount_paid", "payment_method", "currency"],
  bank_line: ["description", "amount", "posting_date", "transaction_date", "currency", "reference"],
};

const HERO_FIELDS = {
  receipt: ["merchant", "total", "document_date", "payment_method"],
  invoice: ["merchant", "total", "document_date", "amount_due"],
  bank_line: ["description", "amount", "posting_date"],
};

export function primaryPolicy() {
  return PRIMARY_POLICY;
}

export function allFields(record) {
  return [...record.fields, ...record.children.flatMap((c) => c.fields)];
}

export function fieldByName(record, name) {
  return record.fields.find((f) => f.name === name) || null;
}

export function recordLabel(record) {
  const type = { receipt: "Receipt", invoice: "Invoice", bank_line: "Bank line" }[record.record_type] || record.record_type;
  return `${type} ${record.record_id}`;
}

export function counterparty(record) {
  const field =
    fieldByName(record, "merchant") ||
    fieldByName(record, "payee") ||
    fieldByName(record, "description") ||
    fieldByName(record, "bill_to");
  return field?.current?.value ?? null;
}

export function primaryAmount(record) {
  if (record.record_type === "bank_line") return fieldByName(record, "amount");
  if (record.record_type === "invoice") {
    return fieldByName(record, "amount_due") || fieldByName(record, "total") || fieldByName(record, "amount_paid");
  }
  return fieldByName(record, "total") || fieldByName(record, "amount_paid");
}

export function primaryDate(record) {
  if (record.record_type === "bank_line") {
    return fieldByName(record, "posting_date") || fieldByName(record, "transaction_date");
  }
  return fieldByName(record, "document_date") || fieldByName(record, "due_date");
}

export function heroFields(record) {
  const names = HERO_FIELDS[record.record_type] || SUMMARY_FIELDS[record.record_type] || [];
  const seen = new Set();
  const out = [];
  for (const name of names) {
    const field = fieldByName(record, name);
    if (field && !seen.has(field.path)) {
      seen.add(field.path);
      out.push(field);
    }
  }
  return out;
}

export function summaryFields(record) {
  const names = SUMMARY_FIELDS[record.record_type] || [];
  return names.map((name) => fieldByName(record, name)).filter(Boolean);
}

export function routeFor(record) {
  return record.entry_route || "review";
}

export function routingReasons(record) {
  const routing = (record.routings || []).find((r) => r.policy_id === PRIMARY_POLICY) || record.routings?.[0];
  return routing?.reasons || [];
}

export function materialQuestions(record) {
  const questions = [];
  const seen = new Set();

  const push = (q) => {
    const key = String(q.code || q.text).split(":")[0];
    if (seen.has(key)) return;
    seen.add(key);
    questions.push(q);
  };

  // Prefer human-readable flags with explanations; skip low-severity noise.
  const flags = [...(record.flags || [])].sort((a, b) => {
    const rank = { blocking: 0, review: 1, info: 2 };
    return (rank[a.severity] ?? 9) - (rank[b.severity] ?? 9);
  });
  for (const flag of flags) {
    if (flag.severity === "info") continue;
    push({
      kind: "flag",
      code: flag.code,
      severity: flag.severity,
      text: describeFlag(flag.code) || flag.code,
      explanation: flag.explanation || null,
    });
  }

  for (const reason of routingReasons(record)) {
    push({
      kind: "reason",
      code: reason,
      text: describeReason(reason) || reason,
    });
  }

  return questions.slice(0, 5);
}

export function worksheetRowFor(state, record) {
  return state.worksheet.find((w) => w.entry_id === record.entry_id) || null;
}

export function openLinks(state) {
  return state.links.filter((l) => l.status === "proposed" || l.status === "ambiguous");
}

export function linkById(state, linkId) {
  return state.links.find((l) => l.link_id === linkId) || null;
}

export function openLinksForRow(state, row) {
  if (!row) return [];
  const ids = new Set([...(row.open_link_ids || []), ...(row.link_ids || [])]);
  return state.links.filter((l) => ids.has(l.link_id) && (l.status === "proposed" || l.status === "ambiguous"));
}

export function openLinksForRecord(state, record) {
  const row = worksheetRowFor(state, record);
  return openLinksForRow(state, row);
}

export function otherSummary(link, record) {
  const a = link.a_summary || {};
  const b = link.b_summary || {};
  if (!record) return b;
  if (a.key === record.key || a.record_id === record.record_id) return b;
  if (b.key === record.key || b.record_id === record.record_id) return a;
  // Fall back by source id
  if (a.source_id && record.ref?.source_id === a.source_id) return b;
  if (b.source_id && record.ref?.source_id === b.source_id) return a;
  return b;
}

export function approvalBlocked(state, row) {
  const links = openLinksForRow(state, row);
  if (!links.length) return null;
  return {
    links,
    reason: "An open payment match must be decided before this row can be approved.",
  };
}

/** Worksheet rows that participate in a link (by member key / record_id). */
export function rowsForLink(state, link) {
  if (!link || !state?.worksheet) return [];
  const keys = new Set();
  for (const side of [link.a_summary, link.b_summary]) {
    if (!side) continue;
    if (side.key) keys.add(side.key);
    if (side.record_id) keys.add(side.record_id);
  }
  // Also use expected_revisions when summaries are incomplete.
  for (const rev of link.expected_revisions || []) {
    const r = rev.record || rev;
    if (r?.record_id) keys.add(r.record_id);
    if (r?.source_id && r?.record_id) keys.add(`${r.source_id}/${r.run_id || ""}/${r.record_id}`.replace(/\/\//, "/"));
  }
  return state.worksheet.filter((row) =>
    (row.members || []).some((m) => keys.has(m.key) || keys.has(m.record_id)),
  );
}

/**
 * Why Confirm match is unavailable (rejected entry, currency clash, etc.).
 * Returns null when confirm is allowed from the current UI state.
 */
export function linkConfirmBlocked(state, link) {
  if (!link || (link.status !== "proposed" && link.status !== "ambiguous")) return null;
  const rows = rowsForLink(state, link);
  const rejected = rows.filter((r) => r.review_state === "rejected");
  if (rejected.length) {
    const labels = rejected.flatMap((r) =>
      (r.members || []).map((m) => m.counterparty || m.filename || m.record_id),
    );
    const who = [...new Set(labels.filter(Boolean))].slice(0, 2).join(" / ") || "one of these records";
    return {
      code: "rejected_entry",
      reason: `Confirm match isn’t available because ${who} was rejected.`,
      action: "Reopen that record first, then come back to confirm.",
      rows: rejected,
    };
  }
  const currencies = new Set(
    [link.a_summary, link.b_summary]
      .map((s) => (s && s.currency ? String(s.currency).toUpperCase() : null))
      .filter(Boolean),
  );
  if (currencies.size > 1) {
    return {
      code: "currency_mismatch",
      reason: `These records use different currencies (${[...currencies].join(" vs ")}).`,
      action: "Correct a currency on one record, or keep them separate.",
      rows: [],
    };
  }
  return null;
}

export function needsAttention(record) {
  return routeFor(record) !== "clean" || (record.entry_review_state && record.entry_review_state !== "unreviewed" && record.entry_review_state !== "approved");
}

/** Build a prioritized review queue across the batch. */
export function reviewQueue(state) {
  const items = [];
  for (const doc of state.documents) {
    if (doc.status === "failed") {
      items.push({
        kind: "document_error",
        key: `err:${doc.source_id}`,
        sourceId: doc.source_id,
        filename: doc.filename,
        priority: 4,
        title: doc.filename,
        subtitle: "Processing failed",
        route: "exception",
        record: null,
        doc,
      });
      continue;
    }
    if (!doc.records.length) {
      const routing = (doc.document_routings || []).find((r) => r.policy_id === PRIMARY_POLICY);
      if (routing && routing.route !== "clean") {
        items.push({
          kind: "document",
          key: `doc:${doc.source_id}`,
          sourceId: doc.source_id,
          filename: doc.filename,
          priority: routing.route === "exception" ? 1 : 2,
          title: doc.filename,
          subtitle: routeInfo(routing.route).label,
          route: routing.route,
          record: null,
          doc,
        });
      }
      continue;
    }
    for (const record of doc.records) {
      const route = routeFor(record);
      const row = worksheetRowFor(state, record);
      const double = row?.possible_double_counting;
      const reviewState = record.entry_review_state || "unreviewed";
      // Completed decisions leave the To do rail; browse them under All records.
      if (reviewState === "approved" || reviewState === "rejected") continue;
      // Queue only outstanding work — not every clean/unreviewed row.
      const needsWork =
        route === "exception" ||
        route === "review" ||
        double ||
        reviewState === "needs_info" ||
        (reviewState !== "unreviewed" && route !== "clean");
      if (!needsWork) continue;
      if (route === "clean" && !double && reviewState === "unreviewed") continue;
      let priority = 5;
      if (double) priority = 0;
      else if (route === "exception") priority = 1;
      else if (route === "review") priority = 2;
      else if (reviewState === "needs_info") priority = 2;
      const open = openLinksForRow(state, row);
      items.push({
        kind: "record",
        key: record.key,
        sourceId: doc.source_id,
        filename: doc.filename,
        priority,
        title: counterparty(record) || recordLabel(record),
        subtitle:
          reviewState === "rejected" && open.length
            ? "Rejected — reopen before confirming match"
            : open.length
              ? "Decide payment match"
              : reviewState === "needs_info"
                ? "Needs info"
                : route === "exception"
                  ? "Needs correction"
                  : `${doc.filename}`,
        route: open.length ? "review" : route,
        record,
        doc,
        row,
        amount: primaryAmount(record),
        date: primaryDate(record),
        questions: materialQuestions(record),
        doubleCounting: Boolean(double),
        openLinks: open,
      });
    }
  }
  items.sort((a, b) => a.priority - b.priority || a.filename.localeCompare(b.filename));
  return items;
}

export function batchStats(state) {
  const docs = state.documents;
  const records = docs.flatMap((d) => d.records);
  const failed = docs.filter((d) => d.status === "failed").length;
  const routes = { clean: 0, review: 0, exception: 0 };
  for (const r of records) routes[routeFor(r)] = (routes[routeFor(r)] || 0) + 1;
  const unreviewed = state.worksheet.filter((w) => w.review_state === "unreviewed").length;
  const approved = state.worksheet.filter((w) => w.review_state === "approved").length;
  const open = openLinks(state);
  const double = state.worksheet.filter((w) => w.possible_double_counting).length;
  const queue = reviewQueue(state);
  return {
    documents: docs.length,
    failed,
    records: records.length,
    clean: routes.clean || 0,
    review: routes.review || 0,
    exception: routes.exception || 0,
    unreviewed,
    approved,
    openLinks: open.length,
    doubleCounting: double,
    attention: queue.length,
    worksheet: state.worksheet.length,
  };
}

export function findRecord(state, sourceId, recordKey) {
  const doc = state.documents.find((d) => d.source_id === sourceId);
  if (!doc) return { doc: null, record: null };
  if (!recordKey) return { doc, record: doc.records[0] || null };
  return { doc, record: doc.records.find((r) => r.key === recordKey) || null };
}

export function fileKind(name) {
  const lower = String(name || "").toLowerCase();
  if (lower.endsWith(".pdf")) return "PDF";
  if (/\.(png|jpe?g|webp|tiff?)$/.test(lower)) return "Image";
  if (/\.(txt|text|md)$/.test(lower)) return "Text";
  if (lower.endsWith(".eml")) return "Email";
  return "File";
}

export function formatMoney(value, currency) {
  if (value == null || value === "") return "—";
  const text = String(value);
  return currency ? `${text} ${currency}` : text;
}

export function fieldDisplayName(field) {
  return fieldLabel(field.name);
}
