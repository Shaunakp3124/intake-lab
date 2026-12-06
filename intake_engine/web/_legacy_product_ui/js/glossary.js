// Plain-language descriptions of codes the engine emits.
// Unknown codes are shown as the code itself; nothing here is a fixed list the UI depends on.

const FLAGS = {
  CHECK_FAILED: "An arithmetic or consistency check failed.",
  REQUIRED_ABSENT: "A required field is not on the document.",
  REQUIRED_UNREADABLE: "A required field is on the document but could not be read.",
  REQUIRED_UNKNOWN: "The extractor could not tell whether a required field is present.",
  REQUIRED_AMBIGUOUS: "A required field was read but its value is ambiguous.",
  REQUIRED_NORMALIZATION_FAILED: "A required field was read but could not be turned into a value.",
  DERIVED_TOTAL: "The total was calculated from other printed amounts, not read.",
  INCOMPLETE_RECORD_LIST: "The extractor says it may not have found every record in this document.",
  EXTRACTION_ERROR: "Extraction failed for this document.",
  UNSUPPORTED_MATERIAL_VALUE: "An important value has no supporting evidence on the page.",
  EVIDENCE_REF_UNRESOLVED: "The extractor cited evidence that does not exist.",
  EVIDENCE_BUNDLE_MISMATCH: "Some evidence belongs to a different file and was ignored.",
  DATE_ORDER_UNCONFIRMED: "The day and month order of a date could not be confirmed.",
  DATE_YEAR_NOT_PRINTED: "The year of a date is not printed on the document.",
  PROMPT_INJECTION_SUSPECTED: "The document contains text that tries to instruct the system. It was treated as data.",
  PAYMENT_SPLIT_TENDER: "More than one payment method was used; amounts per method are not modelled.",
  PAYMENT_PARTIALLY_PAID: "The document says it was only partly paid.",
  GROUNDING_GAP: "A check passed only on the extractor's own evidence, not on independent evidence.",
  AMBIGUOUS_LINK: "This row has a possible link to another row that is not the only candidate.",
  AMOUNT_UNRESOLVED: "No usable amount, so this row cannot be matched.",
  ATTRIBUTION_CONFLICT: "The billed party and the bank account holder differ.",
  BANK_CREDIT: "Money coming in; not matched against purchases.",
  CASH_NO_BANK_MATCH_EXPECTED: "Paid in cash, so no bank line is expected.",
  CORRECTED_NOT_REVERIFIED: "A reviewer changed a value; checks were not re-run on the new value.",
  CROSS_SCOPE_AMOUNT_MATCH: "Same amount, but the records belong to different declared accounts or clients.",
  CURRENCY_AMBIGUOUS: "The document shows amounts in more than one currency.",
  CURRENCY_MISMATCH: "The two records are in different currencies.",
  CURRENCY_UNRESOLVED: "The currency is not known, so this row cannot be matched.",
  DUPLICATE_SOURCE_BYTES: "The same file was uploaded more than once. All copies are kept.",
  HUMAN_ADDED_RECORD: "A reviewer added this record.",
  PARTIAL_PAYMENT: "Only part of the amount appears to be paid.",
  PAYMENT_AMOUNTS_INCONSISTENT: "The paid, due and total amounts do not fit together.",
  POSSIBLE_DOUBLE_ENTRY: "Two rows may describe the same money. Both are kept until a reviewer decides.",
  PROPOSED_LINK: "The system proposes a link from this row to another row.",
  REFERENCE_AMOUNT_MISMATCH: "A reference matches another record but the amounts differ.",
  REFUND_OR_CREDIT: "This looks like a refund or credit; not matched automatically.",
  ROUTING_MISSING: "No routing decision was found for this record.",
  SOURCE_HAS_ERRORS: "Processing of the source document reported errors.",
  SOURCE_POSSIBLY_INCOMPLETE: "The source may hold records that were not extracted.",
  SPLIT_PAYMENT: "Split payment; not matched one to one.",
  UNLINKED_SAME_AMOUNT: "Another record has the same amount but nothing else supports a link.",
  UNMATCHED_BANK_LINE: "No document was found for this bank line.",
  UNMATCHED_PAYMENT: "Marked paid, but no bank line was matched.",
  ZERO_AMOUNT: "The amount is zero.",
};

const REASONS = {
  CHECK_FAILED: "A check failed — compare the amounts on the document before approving.",
  CHECK_UNVERIFIABLE: "A check could not run automatically — confirm the amounts from the document.",
  REQUIRED_UNRESOLVED: "A required field has no usable value.",
  REQUIRED_UNSUPPORTED: "A required value has no supporting evidence.",
  DERIVED: "A required value was calculated, not read.",
  NO_ARITHMETIC_OR_ALTERNATIVE_CHECK: "No automatic amount check passed. Confirm totals against the document before treating them as reliable.",
  NOT_ANCHORED: "A value is supported only by the extractor's own evidence.",
  YEAR_NOT_GROUNDED: "The year of a date is not supported by the document.",
  EXTRACTION_FAILED: "Extraction failed.",
  RECORDS_INCOMPLETE: "The record list may be incomplete.",
};

const CHECKS = {
  LINE_SUM: "Line items add up to the subtotal.",
  TOTAL: "Subtotal plus taxes and fees, minus discounts, equals the total.",
  CASH_CHANGE: "Cash tendered minus change equals the amount paid.",
  INVOICE_BALANCE: "Total minus amount paid equals the amount due.",
  DUE_DATE: "The due date follows from the invoice date and the terms.",
  AMOUNT_ROLE: "The total is printed next to a label that means total.",
  SALE_BLOCK: "Merchant, date and total are found together on the page.",
  BANK_BALANCE: "Each balance equals the previous balance plus the line amount.",
  BANK_OPENING_CLOSING: "Opening balance plus all lines equals the closing balance.",
  DATE_IN_PERIOD: "The line date falls inside the statement period.",
  BANK_ROW: "The date, description and amount are found on one statement row.",
  BANK_DIRECTION: "The sign of the amount matches its column (money in or out).",
  CURRENCY: "The line's currency is known, from the line, the statement or a declared setting.",
  RECORDLESS_SCAN: "Nothing on the document looks like a transaction that was missed.",
};

const CHECK_STATUS = {
  pass: { label: "Pass", icon: "✓", text: "The check ran and the numbers agree." },
  fail: { label: "Fail", icon: "✕", text: "The check ran and the numbers disagree." },
  unverifiable: {
    label: "Could not verify",
    icon: "?",
    text: "The check could not run, usually because an input is missing. This is not a pass.",
  },
  not_applicable: { label: "Not applicable", icon: "–", text: "The check does not apply to this record." },
};

const KINDS = {
  observed: { label: "Read", text: "Read from the document." },
  derived: { label: "Derived", text: "Calculated from other values, not read." },
  ambiguous: { label: "Ambiguous", text: "Read, but it could mean more than one value." },
  unreadable: { label: "Unreadable", text: "On the document but could not be read." },
  absent: { label: "Absent", text: "Not on the document." },
  unknown: { label: "Unknown", text: "The extractor could not tell whether it is present." },
  human_corrected: { label: "Corrected", text: "Changed by a reviewer. The original reading is kept." },
  assumed: { label: "Declared", text: "Not printed; filled in by a reviewer's or owner's declaration." },
  inherited: { label: "From header", text: "Not printed on this line; taken from the document's own header." },
  unresolved: { label: "Withdrawn", text: "A calculated value was withdrawn after a correction." },
};

const SUPPORT = {
  anchored: { label: "Found in evidence", text: "The verifier found this value in evidence the extractor did not write." },
  model_reported: { label: "Model's own quote", text: "Only the extractor's own quote supports this value." },
  unsupported: { label: "Not found", text: "The verifier did not find this value in the evidence." },
  not_applicable: { label: "—", text: "Nothing to support (absent, derived or corrected)." },
};

const SUPPORT_RULES = {
  SUP_TEXT_TOKEN: "The text appears in the evidence.",
  SUP_AMOUNT_TOKEN: "The amount appears in the evidence, with its sign.",
  SUP_AMOUNT_MAGNITUDE: "The amount appears in the evidence, sign not confirmed.",
  SUP_DATE_TOKEN: "The date appears in the evidence.",
  SUP_DATE_YEARLESS: "The day and month appear in the evidence, without a year.",
  SUP_CODE_TOKEN: "The code appears in the evidence.",
  SUP_ENUM_INTERPRETED: "An interpreted value (such as a payment state); no literal text to match.",
  SUP_NO_EVIDENCE: "There was no evidence to compare against.",
  SUP_NO_MATCH: "The value was not found in the evidence.",
};

const ROUTES = {
  clean: { label: "Clean", text: "Candidate for quick approval. Not proven correct." },
  review: { label: "Review", text: "Needs a reviewer's attention." },
  exception: { label: "Exception", text: "A check failed or required data is missing." },
};

const LINK_STATUS = {
  proposed: { label: "Proposed", text: "The only supported candidate. Awaiting a reviewer." },
  ambiguous: { label: "Ambiguous", text: "Plausible, but not the only candidate or not fully checked." },
  confirmed: { label: "Confirmed", text: "A reviewer confirmed these records describe the same money." },
  rejected: { label: "Rejected", text: "A reviewer rejected this link." },
};

const LINK_FEATURES = {
  amount: "Amount comparison",
  amount_basis: "Document amount used",
  currency: "Currency",
  days_apart: "Days from document to bank",
  date_window_days: "Allowed date window (days)",
  date_check: "Date check",
  merchant_token_overlap: "Share of merchant name found",
  merchant_tokens_matched: "Merchant words matched",
  reference: "Reference",
  card_last4: "Card last four digits",
  attribution: "Account holder vs billed party",
  confirmation: "Earlier confirmation",
  warnings: "Warnings",
};

const ERROR_KINDS = {
  replay_miss: "No recorded model response exists for this document, so it was not processed. Run record-demo to record one.",
  budget_exceeded: "The spending cap would be exceeded, so the model was not called.",
  corrupt: "The file is damaged or not what its name says.",
  empty: "The file is empty.",
  too_large: "The file is larger than the upload limit.",
  too_many_pages: "The file has more pages than allowed.",
  unsupported_type: "This file type is not supported.",
  encrypted: "The file is encrypted.",
  undecodable: "The text could not be decoded.",
  unreadable_file: "The file could not be read.",
  timeout: "The model did not answer in time. Nothing was retried.",
  http_error: "The model provider returned an error. Nothing was retried.",
  invalid_response: "The model's answer could not be used.",
  refused: "The model refused to answer.",
  schema_violation: "The model's answer did not match the required structure.",
  truncated: "The model's answer was cut off.",
  processing_failed: "An unexpected error stopped processing of this file.",
};

const FORMULAS = {
  subtotal_plus_adjustments: "Subtotal plus or minus the printed adjustments.",
  line_items_plus_adjustments: "Sum of line items plus or minus the printed adjustments.",
};

const FIELD_LABELS = {
  merchant: "Merchant",
  document_date: "Document date",
  document_ref: "Reference",
  subtotal: "Subtotal",
  total: "Total",
  amount_paid: "Amount paid",
  payment_state: "Payment state",
  payment_method: "Payment method",
  card_last4: "Card last 4",
  currency: "Currency",
  tendered: "Cash tendered",
  change: "Change",
  payer: "Payer",
  due_date: "Due date",
  terms: "Terms",
  amount_due: "Amount due",
  bill_to: "Bill to",
  posting_date: "Posting date",
  transaction_date: "Transaction date",
  description: "Description",
  amount: "Amount",
  balance_after: "Balance after",
  reference: "Reference",
  quantity: "Quantity",
  unit_price: "Unit price",
  label: "Label",
  account_id: "Account",
  account_owner: "Account holder",
  period_start: "Period start",
  period_end: "Period end",
  opening_balance: "Opening balance",
  closing_balance: "Closing balance",
};

function base(code) {
  const text = String(code ?? "");
  if (text.startsWith("GROUNDING_GAP_")) return "GROUNDING_GAP";
  return text.split(":")[0];
}

export function describeFlag(code) {
  return FLAGS[base(code)] ?? REASONS[base(code)] ?? null;
}

export function describeReason(code) {
  return REASONS[base(code)] ?? FLAGS[base(code)] ?? null;
}

export function describeCheck(id) {
  return CHECKS[id] ?? null;
}

export function checkStatus(status) {
  return CHECK_STATUS[status] ?? { label: status, icon: "·", text: "" };
}

export function kindInfo(kind) {
  return KINDS[kind] ?? { label: kind, text: "" };
}

export function supportInfo(level) {
  return SUPPORT[level] ?? { label: level ?? "—", text: "" };
}

export function supportRule(id) {
  return SUPPORT_RULES[id] ?? null;
}

export function routeInfo(route) {
  return ROUTES[route] ?? { label: route ?? "—", text: "" };
}

export function linkStatus(status) {
  return LINK_STATUS[status] ?? { label: status, text: "" };
}

export function featureLabel(key) {
  return LINK_FEATURES[key] ?? key;
}

export function describeError(kind) {
  return ERROR_KINDS[kind] ?? null;
}

export function describeFormula(id) {
  return FORMULAS[id] ?? null;
}

export function fieldLabel(name) {
  if (FIELD_LABELS[name]) return FIELD_LABELS[name];
  const words = String(name).replaceAll("_", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

export function suffixOf(code) {
  const text = String(code ?? "");
  const index = text.indexOf(":");
  return index >= 0 ? text.slice(index + 1) : null;
}
