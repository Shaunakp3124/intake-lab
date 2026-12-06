// Plain-language translations for reviewer-facing copy.
// Technical codes stay available under progressive disclosure.

const WARNINGS = {
  DATE_CONFLICT_BANK_BEFORE_DOCUMENT:
    "The bank date is before the document date. That can be legitimate, but it needs a human check.",
  DATE_GAP_EXCEEDS_WINDOW: "The dates are farther apart than usual for a matching payment.",
  ATTRIBUTION_UNRESOLVED: "The statement does not clearly identify whose account this is.",
  ATTRIBUTION_CONFLICT: "The billed party and the bank account holder look different.",
  CURRENCY_MISMATCH: "The two records appear to use different currencies.",
  REFERENCE_AMOUNT_MISMATCH: "A shared reference was found, but the amounts differ.",
  MERCHANT_WEAK: "The merchant names only partly overlap.",
  CARD_MISMATCH: "Card last-four digits do not agree.",
};

const DATE_CHECKS = {
  bank_before_document: "Bank date is before the document date",
  gap_exceeds_window: "Dates are farther apart than the usual window",
  within_window: "Dates fall inside the usual window",
  exact: "Dates match",
  unavailable: "Date comparison unavailable",
};

const AMOUNT_CHECKS = {
  exact: "Amounts match",
  magnitude: "Amounts match ignoring sign",
  near: "Amounts are close",
  mismatch: "Amounts differ",
};

const EVENT_REASONS = {
  stale_revision: {
    title: "This record changed while you were reviewing it",
    action: "Refresh and try again with the latest values.",
  },
  duplicate_event: {
    title: "That change was already saved",
    action: "Nothing else to do.",
  },
  unknown_target: {
    title: "That record is no longer available",
    action: "Return to the batch overview and reopen the item.",
  },
};

/** Map backend rejection detail text to plain-language guidance. */
function messageFromDetail(detail) {
  const text = String(detail || "");
  if (/unconfirmed link/i.test(text)) {
    return {
      tone: "warn",
      text: "Approval is blocked until you decide the open payment match. Review the potential match first.",
    };
  }
  if (/entry was rejected|withdraw that first/i.test(text)) {
    return {
      tone: "warn",
      text: "Confirm match isn’t available because one of these records was rejected. Reopen that record first, then confirm.",
    };
  }
  if (/different currencies/i.test(text)) {
    return {
      tone: "warn",
      text: "These records use different currencies, so they can’t be confirmed as one payment. Correct a currency or keep them separate.",
    };
  }
  if (/already in another confirmed link/i.test(text)) {
    return {
      tone: "warn",
      text: "One of these records is already in a confirmed match. Keep this one separate, or withdraw the other match first.",
    };
  }
  if (/expected revision|stale/i.test(text)) {
    return {
      tone: "warn",
      text: "This record changed while you were reviewing it. Refresh and try again.",
    };
  }
  return null;
}

export function describeWarningCode(code) {
  const key = String(code || "").trim();
  if (!key) return null;
  if (WARNINGS[key]) return WARNINGS[key];
  return key
    .toLowerCase()
    .split("_")
    .filter(Boolean)
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ");
}

export function warningCodesFromFeatures(features) {
  const raw = features && features.warnings;
  if (!raw) return [];
  if (Array.isArray(raw)) return raw.map(String).filter(Boolean);
  return String(raw)
    .split(/\s+/)
    .map((s) => s.trim())
    .filter(Boolean);
}

export function describeDateCheck(code) {
  return DATE_CHECKS[code] || null;
}

export function describeAmountCheck(code) {
  return AMOUNT_CHECKS[code] || null;
}

export function eventOutcomeMessage(result) {
  if (!result) return { tone: "danger", text: "Something went wrong. Try again." };
  if (result.outcome === "applied") {
    if (result.event_type === "link_decision" || result.decision) {
      const decision = result.decision || (result.event && result.event.decision);
      if (decision === "confirm") {
        return { tone: "ok", text: "Match confirmed. Those records will be counted once." };
      }
      if (decision === "reject") {
        return { tone: "ok", text: "Kept separate. They stay as unrelated records." };
      }
    }
    if (result.action === "approve" || (result.event && result.event.action === "approve")) {
      return { tone: "ok", text: "Approved." };
    }
    return { tone: "ok", text: "Saved." };
  }

  const code = result.reason_code;
  const detail = String(result.detail || "");
  const fromDetail = messageFromDetail(detail);
  if (fromDetail) return { ...fromDetail, code, detail };
  const known = EVENT_REASONS[code];
  if (known) {
    return { tone: "warn", text: `${known.title}. ${known.action}`, code, detail };
  }
  return {
    tone: "danger",
    text: "That change could not be applied. Open technical details if you need the exact reason.",
    code,
    detail,
  };
}

export function roleLabel(summary, features) {
  const type = summary?.record_type;
  // Prefer the record's own type so link-level document_role does not mislabel the bank side.
  if (type === "bank_line") return "Bank payment";
  if (type === "invoice") return "Invoice obligation";
  if (type === "receipt") return "Receipt / payment record";
  const role = features?.document_role;
  if (role === "obligation") return "Invoice obligation";
  if (role === "payment_record") return "Receipt / payment record";
  if (type) return type.replaceAll("_", " ");
  return "Record";
}

export function merchantHeadline(link) {
  const a = link.a_summary || {};
  const b = link.b_summary || {};
  return a.counterparty || b.counterparty || a.filename || b.filename || "Proposed match";
}

export function matchEvidence(link) {
  const f = link.features || {};
  const items = [];
  if (f.amount === "exact" || f.amount === "magnitude") {
    items.push(describeAmountCheck(f.amount) || "Matching amount");
  }
  if (f.reference === "match") items.push("Matching reference");
  if (f.merchant_token_overlap && Number(f.merchant_token_overlap) >= 0.5) {
    const tokens = f.merchant_tokens_matched ? ` (“${f.merchant_tokens_matched}”)` : "";
    items.push(`Merchant name overlap${tokens}`);
  }
  if (f.card_last4 && f.card_last4 !== "unavailable" && f.card_last4 !== "mismatch") {
    items.push("Matching card last four digits");
  }
  const date = describeDateCheck(f.date_check);
  if (f.date_check === "within_window" || f.date_check === "exact") {
    items.push(date);
  }
  if (f.document_role === "obligation") {
    items.push("Invoice is an obligation; the bank line would be its payment");
  }
  return items;
}

export function matchCautions(link) {
  const f = link.features || {};
  const items = [];
  for (const code of warningCodesFromFeatures(f)) {
    items.push(describeWarningCode(code));
  }
  if (f.date_check === "bank_before_document" || f.date_check === "gap_exceeds_window") {
    const days = f.days_apart != null ? Math.abs(Number(f.days_apart)) : null;
    const bank = f.bank_date || (link.b_summary && link.b_summary.date);
    const doc = f.document_date || (link.a_summary && link.a_summary.date);
    if (f.date_check === "bank_before_document" && bank && doc) {
      items.push(`Bank date ${bank} is before document date ${doc}${days != null && !Number.isNaN(days) ? ` (${days} day${days === 1 ? "" : "s"})` : ""}`);
    } else if (dateGapLabel(f)) {
      items.push(dateGapLabel(f));
    }
  }
  // Deduplicate while preserving order
  const seen = new Set();
  return items.filter((t) => {
    if (!t || seen.has(t)) return false;
    seen.add(t);
    return true;
  });
}

function dateGapLabel(f) {
  const days = f.days_apart != null ? Math.abs(Number(f.days_apart)) : null;
  if (days == null || Number.isNaN(days)) return describeDateCheck(f.date_check);
  return `Dates are ${days} day${days === 1 ? "" : "s"} apart`;
}

export function shortMatchBlurb(link) {
  const a = link.a_summary || {};
  const b = link.b_summary || {};
  const other = a.record_type === "bank_line" ? a : b;
  const doc = a.record_type === "bank_line" ? b : a;
  const who = doc.counterparty || other.counterparty || "another record";
  const amount = doc.amount || other.amount;
  if (doc.record_type === "invoice") {
    return `May be the bank payment for ${who}${amount != null ? ` (${amount})` : ""}.`;
  }
  return `May describe the same payment as ${who}${amount != null ? ` (${amount})` : ""}.`;
}
