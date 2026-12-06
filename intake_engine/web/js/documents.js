// Documents view: document list, source viewer with evidence highlights,
// records with field verdicts, checks, flags, routing, corrections and approval.

import * as api from "./api.js";
import { ctx, errorText, reloadState, requireReviewer, statusBadge, toast } from "./app.js";
import { add, badge, clear, code, emptyNote, fmtValue, h, section } from "./dom.js";
import {
  checkStatus,
  describeCheck,
  describeFlag,
  describeFormula,
  describeReason,
  fieldLabel,
  kindInfo,
  routeInfo,
  supportInfo,
  supportRule,
} from "./glossary.js";

const PRIMARY_POLICY = "evidence_neutral";
const KIND_TONE = {
  observed: "neutral",
  derived: "derived",
  ambiguous: "warn",
  unreadable: "danger",
  absent: "muted",
  unknown: "muted",
  human_corrected: "human",
  assumed: "assumed",
  inherited: "neutral",
  unresolved: "warn",
};
const SUPPORT_TONE = { anchored: "ok", model_reported: "warn", unsupported: "danger", not_applicable: "muted" };
const ROUTE_TONE = { clean: "ok", review: "warn", exception: "danger" };
const SEVERITY_TONE = { info: "neutral", review: "warn", blocking: "danger" };
const CHECK_TONE = { pass: "ok", fail: "danger", unverifiable: "warn", not_applicable: "muted" };
const RECORD_LABEL = { receipt: "Receipt", invoice: "Invoice", bank_line: "Bank line" };

let viewer = null; // { highlight(ids, doc) }

export function routeBadge(route, small = false) {
  const info = routeInfo(route);
  return badge(info.label, ROUTE_TONE[route] || "neutral", info.text + (small ? "" : ""));
}

export function recordTitle(record) {
  return `${RECORD_LABEL[record.record_type] || record.record_type} ${record.record_id}`;
}

function currentDoc() {
  const docs = ctx.state.documents;
  return docs.find((d) => d.source_id === ctx.selection.sourceId) || docs[0];
}

export function renderDocuments(main) {
  const doc = currentDoc();
  if (!doc) {
    main.append(emptyNote("This batch has no documents."));
    return;
  }
  ctx.selection.sourceId = doc.source_id;
  const layout = h("div", { class: "doc-layout" });
  layout.append(renderDocList(doc), renderViewer(doc), renderPanel(doc));
  main.append(layout);
  if (ctx.selection.fieldPath) highlightSelection(doc);
}

// --------------------------------------------------------------------------- document list

function routeCounts(doc) {
  const counts = {};
  for (const record of doc.records) {
    const route = record.entry_route || "review";
    counts[route] = (counts[route] || 0) + 1;
  }
  if (!doc.records.length) {
    const routing = doc.document_routings.find((r) => r.policy_id === PRIMARY_POLICY);
    if (routing) counts[routing.route] = (counts[routing.route] || 0) + 0;
  }
  return counts;
}

function renderDocList(selected) {
  const nav = h("nav", { class: "doc-list", "aria-label": "Documents" });
  for (const doc of ctx.state.documents) {
    const counts = routeCounts(doc);
    const docRoute = doc.document_routings.find((r) => r.policy_id === PRIMARY_POLICY);
    const button = h(
      "button",
      {
        type: "button",
        class: ["doc-item", doc.source_id === selected.source_id && "doc-item-active"],
        "aria-current": doc.source_id === selected.source_id ? "true" : null,
        onclick: () => {
          ctx.selection = { sourceId: doc.source_id, recordKey: null, fieldPath: null };
          location.hash = `#/b/${encodeURIComponent(ctx.batchId)}/documents/${encodeURIComponent(doc.source_id)}`;
        },
      },
      h("span", { class: "doc-item-name" }, doc.filename),
      h(
        "span",
        { class: "doc-item-meta" },
        doc.status === "failed" ? badge("Error", "danger") : null,
        doc.replayed ? badge("Replayed", "demo") : null,
        h("span", { class: "muted small" }, `${doc.records.length} record${doc.records.length === 1 ? "" : "s"}`),
      ),
      h(
        "span",
        { class: "doc-item-routes" },
        Object.entries(counts).map(([route, n]) => (n ? badge(`${n} ${routeInfo(route).label.toLowerCase()}`, ROUTE_TONE[route]) : null)),
        !doc.records.length && docRoute ? routeBadge(docRoute.route) : null,
      ),
    );
    nav.append(button);
  }
  return nav;
}

// --------------------------------------------------------------------------- source viewer

function boxFor(item, page) {
  const region = item.region;
  if (!region || !page) return null;
  const reps = [...page.images, ...page.texts];
  const rep = reps.find((r) => r.representation_id === region.representation_id);
  const display = page.display;
  if (!rep || !rep.width || !rep.height || !display) return null;
  if (rep.representation_id !== display.representation_id && display.width && display.height) {
    // A different frame for the same page: only map it when the aspect ratio agrees.
    const a = rep.width / rep.height;
    const b = display.width / display.height;
    if (Math.abs(a - b) / b > 0.02) return null;
  }
  const bb = region.bbox;
  return {
    left: (bb.x0 / rep.width) * 100,
    top: (bb.y0 / rep.height) * 100,
    width: Math.max(((bb.x1 - bb.x0) / rep.width) * 100, 0.4),
    height: Math.max(((bb.y1 - bb.y0) / rep.height) * 100, 0.4),
    precision: region.precision,
  };
}

function renderViewer(doc) {
  const hasImages = doc.pages.some((p) => p.display);
  const hasText = doc.pages.some((p) => p.texts.length);
  let mode = hasImages ? "image" : "text";
  if (ctx.viewMode === "text" && hasText) mode = "text";
  const wrap = h("section", { class: "viewer", "aria-label": "Source document" });
  const body = h("div", { class: "viewer-body" });
  const support = h("div", { class: "support-panel", "aria-live": "polite" });
  const overlays = new Map(); // page -> overlay element
  let textLines = []; // { el, rep, start, end, page }
  let textLoaded = null;

  const toolbar = h(
    "div",
    { class: "viewer-toolbar" },
    h("strong", { class: "viewer-title" }, doc.filename),
    doc.source ? h("span", { class: "muted small" }, `${doc.source.media_type} · ${doc.source.page_count} page${doc.source.page_count === 1 ? "" : "s"}`) : null,
  );
  if (hasImages && hasText) {
    const group = h("div", { class: "segmented", role: "group", "aria-label": "Source view" });
    for (const [id, label] of [
      ["image", "Page image"],
      ["text", "Text layer"],
    ]) {
      group.append(
        h(
          "button",
          {
            type: "button",
            class: ["seg", id === mode && "seg-active"],
            "aria-pressed": id === mode ? "true" : "false",
            onclick: () => {
              mode = id;
              ctx.viewMode = id;
              for (const b of group.children) {
                const on = b.textContent === label;
                b.classList.toggle("seg-active", on);
                b.setAttribute("aria-pressed", on ? "true" : "false");
              }
              draw();
            },
          },
          label,
        ),
      );
    }
    toolbar.append(group);
  }

  function drawImages() {
    overlays.clear();
    for (const page of doc.pages) {
      if (!page.display) continue;
      const overlay = h("div", { class: "overlay" });
      overlays.set(page.page, overlay);
      body.append(
        h(
          "figure",
          { class: "page" },
          h("figcaption", { class: "muted small" }, `Page ${page.page}`),
          h(
            "div",
            { class: "page-canvas" },
            h("img", {
              src: api.imageUrl(ctx.batchId, doc.source_id, page.display.representation_id),
              alt: `Page ${page.page} of ${doc.filename}`,
              loading: "lazy",
            }),
            overlay,
          ),
        ),
      );
    }
  }

  async function drawText() {
    textLines = [];
    const box = h("div", { class: "text-source" });
    body.append(box);
    try {
      textLoaded = textLoaded || (await api.get(api.batchUrl(ctx.batchId, `/sources/${encodeURIComponent(doc.source_id)}/text`)));
    } catch (error) {
      box.append(emptyNote(`The text could not be loaded: ${error.message}`));
      return;
    }
    if (textLoaded.email) {
      const e = textLoaded.email;
      box.append(
        h(
          "dl",
          { class: "email-head" },
          h("dt", {}, "From"),
          h("dd", {}, fmtValue(e.sender)),
          h("dt", {}, "To"),
          h("dd", {}, (e.recipients || []).join(", ") || "—"),
          h("dt", {}, "Subject"),
          h("dd", {}, fmtValue(e.subject)),
          h("dt", {}, "Sent"),
          h("dd", {}, fmtValue(e.sent_at)),
        ),
      );
    }
    if (!textLoaded.pages.length) box.append(emptyNote("This source has no text layer."));
    for (const page of textLoaded.pages) {
      const pre = h("pre", { class: "source-text" });
      let offset = 0;
      for (const line of page.text.split("\n")) {
        const el = h("span", { class: "source-line" }, line || " ");
        textLines.push({ el, rep: page.representation_id, start: offset, end: offset + line.length, page: page.page });
        pre.append(el, "\n");
        offset += line.length + 1;
      }
      box.append(h("div", { class: "muted small" }, `Page ${page.page} · ${page.origin === "native_text_layer" ? "text layer of the file" : "text of the file"}`), pre);
    }
    if (currentIds) mark(currentIds);
  }

  let currentIds = null;
  function draw() {
    clear(body);
    if (mode === "image") drawImages();
    else drawText();
    if (currentIds) mark(currentIds);
  }

  function mark(ids) {
    currentIds = ids;
    for (const overlay of overlays.values()) clear(overlay);
    for (const line of textLines) line.el.classList.remove("source-line-hit");
    clear(support);
    if (!ids) return;
    const evidence = doc.evidence.filter((e) => ids.ids.includes(e.evidence_id));
    const rows = [];
    let firstTarget = null;
    for (const item of evidence) {
      const page = doc.pages.find((p) => p.page === item.page);
      const box = mode === "image" ? boxFor(item, page) : null;
      let shown = false;
      if (box && overlays.has(item.page)) {
        const el = h("div", {
          class: ["hl", item.independent ? "hl-independent" : "hl-model", box.precision === "approximate" && "hl-approx", ids.verifier.includes(item.evidence_id) && "hl-verified"],
          title: item.text || item.reported_text || "",
          style: { left: `${box.left}%`, top: `${box.top}%`, width: `${box.width}%`, height: `${box.height}%` },
        });
        overlays.get(item.page).append(el);
        firstTarget = firstTarget || el;
        shown = true;
      }
      if (mode === "text" && item.char_start != null) {
        for (const line of textLines) {
          if (line.rep === item.representation_id && line.start < item.char_end && line.end >= item.char_start) {
            line.el.classList.add("source-line-hit");
            firstTarget = firstTarget || line.el;
            shown = true;
          }
        }
      }
      rows.push(
        h(
          "li",
          {},
          badge(item.independent ? "Independent" : "Extractor's quote", item.independent ? "ok" : "warn", item.independent ? "Evidence produced outside the model (text layer or OCR)." : "Quoted by the extracting model itself."),
          ids.verifier.includes(item.evidence_id) ? badge("Verifier matched", "ok") : badge("Cited by extractor", "neutral"),
          h("span", { class: "muted small" }, ` page ${item.page} · `),
          code(item.evidence_id),
          h("div", { class: "evidence-text" }, item.text ?? item.reported_text ?? "(no text)"),
          h("div", { class: "muted small" }, shown ? (mode === "image" ? `Box shown on the page${box && box.precision === "approximate" ? " (approximate position)" : ""}.` : "Highlighted in the text.") : "No reliable position for this evidence; the text above is what supports the value."),
        ),
      );
    }
    const missing = ids.ids.filter((id) => !evidence.some((e) => e.evidence_id === id));
    add(support, 
      h("h4", { class: "support-title" }, `Evidence for ${ids.label}`),
      rows.length ? h("ul", { class: "evidence-list" }, rows) : emptyNote(ids.note || "No evidence is linked to this field."),
      missing.length ? h("p", { class: "small warn-text" }, "Cited but not found: ", missing.join(", ")) : null,
    );
    if (firstTarget) firstTarget.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }

  viewer = { mark };
  draw();
  wrap.append(toolbar, body, support);
  if (!doc.pages.length) body.append(emptyNote("No page could be shown for this file."));
  return wrap;
}

function highlightSelection(doc) {
  if (!viewer) return;
  const record = doc.records.find((r) => r.key === ctx.selection.recordKey);
  const rows = record ? allFields(record) : doc.statement ? doc.statement.fields : [];
  const field = rows.find((f) => f.path === ctx.selection.fieldPath);
  if (!field) {
    viewer.mark(null);
    return;
  }
  const verifier = (field.verdict && field.verdict.supporting_evidence) || [];
  const cited = field.observation.evidence_refs || [];
  const ids = [...new Set([...verifier, ...cited])];
  let note = null;
  if (field.kind === "derived") note = "A derived value has no evidence of its own; see its inputs.";
  else if (field.kind === "absent") note = "The field is not on the document.";
  viewer.mark({ ids, verifier, label: fieldLabel(field.name), note });
}

// --------------------------------------------------------------------------- record panel

function allFields(record) {
  return [...record.fields, ...record.children.flatMap((c) => c.fields)];
}

function renderPanel(doc) {
  const panel = h("section", { class: "record-panel", "aria-label": "Extracted records" });
  const ex = doc.extraction;
  panel.append(
    h(
      "div",
      { class: "panel-head" },
      h("h2", {}, doc.filename),
      h(
        "div",
        { class: "panel-meta" },
        statusBadge(doc.status),
        ex ? badge(`Type: ${ex.document_type.replaceAll("_", " ")}`, "neutral") : null,
        ex ? badge(ex.records_complete === "complete" ? "Record list complete" : `Record list ${ex.records_complete}`, ex.records_complete === "complete" ? "neutral" : "warn", "The extractor's own claim about whether it found every record.") : null,
        doc.cost_usd != null ? h("span", { class: "muted small" }, `cost $${doc.cost_usd}${doc.replayed ? " (recorded)" : ""}`) : null,
      ),
    ),
  );
  if (doc.error) panel.append(errorText(doc.error));
  if (doc.statement) panel.append(renderStatement(doc));
  if (!doc.records.length) {
    panel.append(
      section(
        "No records",
        emptyNote(doc.error ? "This file produced no records because processing failed. It stays in the batch." : "The extractor found no bookkeeping record in this file."),
        renderRouting(doc.document_routings),
        renderChecks(doc.document_checks),
        renderFlags(doc.document_flags),
      ),
    );
  }
  for (const record of doc.records) panel.append(renderRecord(doc, record));
  if (doc.records.length && (doc.document_checks.length || doc.document_flags.length)) {
    panel.append(section("Document-level checks and flags", renderChecks(doc.document_checks), renderFlags(doc.document_flags)));
  }
  panel.append(renderTechnical(doc));
  return panel;
}

function renderStatement(doc) {
  const table = fieldTable(doc, null, doc.statement.fields);
  // A statement field opens the same detail panel as a record field (support,
  // normalisation, assumptions); it has no correction form.
  const detail = h("div", { class: "field-detail-slot" });
  const field = ctx.selection.recordKey === null ? doc.statement.fields.find((f) => f.path === ctx.selection.fieldPath) : null;
  if (field) detail.append(renderFieldDetail(doc, null, field));
  return section(
    "Statement",
    h("p", { class: "muted small" }, "Facts printed once for the whole statement. Lines complete: ", code(doc.statement.lines_complete)),
    table,
    detail,
  );
}

function renderRecord(doc, record) {
  const card = h("article", { class: ["record", ctx.selection.recordKey === record.key && "record-active"], id: `rec-${cssId(record.key)}` });
  const row = ctx.state.worksheet.find((w) => w.entry_id === record.entry_id);
  const head = h(
    "header",
    { class: "record-head" },
    h("h3", {}, recordTitle(record)),
    routeBadge(record.entry_route),
    reviewBadge(record.entry_review_state),
    badge(`Revision ${record.revision}`, record.revision ? "human" : "muted", "Raised by one with each applied correction."),
    row && row.possible_double_counting ? badge("Possible double counting", "warn", "A proposed or ambiguous link joins this record to another row.") : null,
    h("span", { class: "spacer" }),
    row ? approvalButtons(row) : null,
  );
  card.append(head);
  card.append(fieldTable(doc, record, record.fields));
  for (const child of record.children) {
    const title = `${fieldLabel(child.list.replace(/s$/, ""))} ${child.id}` + (child.attributes.kind ? ` · ${child.attributes.kind}` : "") + (child.attributes.effect ? ` · ${child.attributes.effect}` : "") + (child.attributes.role ? ` · ${child.attributes.role}` : "");
    card.append(h("div", { class: "child-title" }, title), fieldTable(doc, record, child.fields));
  }
  const detail = h("div", { class: "field-detail-slot" });
  card.append(detail);
  const field = allFields(record).find((f) => f.path === ctx.selection.fieldPath && ctx.selection.recordKey === record.key);
  if (field) detail.append(renderFieldDetail(doc, record, field));
  if (record.assumptions.length) card.append(section("Assumptions applied", renderAssumptions(record.assumptions)));
  card.append(
    h(
      "div",
      { class: "record-grid" },
      section("Checks", renderChecks(record.checks, record)),
      section("Routing", renderRouting(record.routings)),
      section("Flags", renderFlags(record.flags), entryFlags(record)),
    ),
  );
  return card;
}

function cssId(text) {
  return String(text).replace(/[^A-Za-z0-9_-]/g, "_");
}

export function reviewBadge(state) {
  const labels = { unreviewed: "Not reviewed", approved: "Approved", rejected: "Rejected", needs_info: "Needs info" };
  const tones = { unreviewed: "muted", approved: "ok", rejected: "danger", needs_info: "warn" };
  return badge(labels[state] || state || "—", tones[state] || "neutral");
}

export function approvalButtons(row) {
  const act = (action) => async () => {
    const actor = requireReviewer();
    if (!actor) return;
    await sendEvent({ type: "approval", actor, entry_id: row.entry_id, action, expected_revisions: row.revisions });
  };
  const box = h("div", { class: "btn-row" });
  if (row.review_state === "approved") box.append(h("button", { class: "btn btn-small", type: "button", onclick: act("withdraw") }, "Withdraw approval"));
  else {
    box.append(h("button", { class: "btn btn-small btn-primary", type: "button", onclick: act("approve"), title: row.members.length > 1 ? "Approves the whole worksheet row." : null }, "Approve"));
    if (row.review_state !== "needs_info") box.append(h("button", { class: "btn btn-small", type: "button", onclick: act("needs_info") }, "Needs info"));
    if (row.review_state !== "rejected") box.append(h("button", { class: "btn btn-small btn-ghost", type: "button", onclick: act("reject") }, "Reject row"));
    else box.append(h("button", { class: "btn btn-small", type: "button", onclick: act("withdraw") }, "Reopen"));
  }
  return box;
}

export async function sendEvent(payload) {
  try {
    const result = await api.postEvent(ctx.batchId, payload);
    if (result.outcome === "applied") toast("Saved.", "ok");
    else toast(`Not applied (${result.reason_code}): ${result.detail || ""}`, "danger");
    await reloadState();
    return result;
  } catch (error) {
    toast(error.message, "danger");
    return null;
  }
}

function entryFlags(record) {
  const own = new Set(record.flags.map((f) => f.code));
  const extra = record.entry_flags.filter((code) => !own.has(code));
  if (!extra.length) return null;
  return h(
    "div",
    {},
    h("div", { class: "muted small" }, "Worksheet flags"),
    h("ul", { class: "plain-list" }, extra.map((c) => h("li", {}, describeFlag(c) || c, " ", code(c)))),
  );
}

// --------------------------------------------------------------------------- field table

function kindBadge(field) {
  const info = kindInfo(field.kind);
  return badge(info.label, KIND_TONE[field.kind] || "neutral", info.text);
}

function supportBadge(field) {
  if (!field.verdict) return badge("Not verified", "muted", "The verifier gave no verdict for this field.");
  const level = field.verdict.support;
  const info = supportInfo(level);
  if (level === "not_applicable") return h("span", { class: "muted small", title: info.text }, "—");
  return badge(info.label, SUPPORT_TONE[level] || "neutral", info.text);
}

function valueCell(field) {
  const current = field.current || {};
  const cell = h("td", { class: "value-cell" });
  if (field.kind === "ambiguous") {
    cell.append(h("span", { class: "muted" }, "No single value"));
    if (field.candidates.length) cell.append(h("div", { class: "small" }, "Candidates: ", field.candidates.join(" · ")));
    return cell;
  }
  cell.append(h("span", { class: current.value == null ? "muted" : "value" }, fmtValue(current.value)));
  if (field.kind === "assumed") cell.append(h("div", { class: "small assumed-text" }, "declared, not printed"));
  if (field.kind === "inherited") cell.append(h("div", { class: "small muted" }, "from the document's header"));
  if (current.origin === "statement_header") cell.append(h("div", { class: "small muted" }, "from the statement header"));
  if (field.kind === "human_corrected") {
    const original = field.observation.value ?? field.observation.raw_text;
    cell.append(h("div", { class: "small muted" }, "was ", h("s", {}, fmtValue(original))));
  }
  return cell;
}

function fieldTable(doc, record, fields) {
  const tbody = h("tbody", {});
  for (const field of fields) {
    const selected = ctx.selection.fieldPath === field.path && ctx.selection.recordKey === (record ? record.key : null);
    const select = () => {
      ctx.selection.recordKey = record ? record.key : null;
      ctx.selection.fieldPath = field.path;
      const scroll = window.scrollY;
      const main = document.querySelector("main.view");
      clear(main);
      renderDocuments(main);
      window.scrollTo({ top: scroll });
      const again = document.querySelector(`[data-path="${cssEscape(field.path)}"][data-record="${cssEscape(record ? record.key : "")}"]`);
      if (again) again.focus({ preventScroll: true });
    };
    tbody.append(
      h(
        "tr",
        {
          class: ["field-row", selected && "field-row-active", field.required && "field-required"],
          tabindex: "0",
          dataset: { path: field.path, record: record ? record.key : "" },
          "aria-selected": selected ? "true" : "false",
          onclick: select,
          onkeydown: (event) => {
            if (event.key === "Enter" || event.key === " ") {
              event.preventDefault();
              select();
            }
          },
        },
        h("th", { scope: "row" }, fieldLabel(field.name), field.required ? h("span", { class: "req", title: "Required for this record type" }, " *") : null),
        valueCell(field),
        h("td", { class: "raw-cell" }, field.observation.raw_text == null ? h("span", { class: "muted" }, "—") : h("span", { class: "raw" }, field.observation.raw_text)),
        h("td", {}, kindBadge(field)),
        h("td", {}, supportBadge(field)),
      ),
    );
  }
  return h(
    "table",
    { class: "table fields" },
    h("thead", {}, h("tr", {}, ["Field", "Value", "Printed", "Status", "Evidence"].map((t) => h("th", { scope: "col" }, t)))),
    tbody,
  );
}

function cssEscape(text) {
  return window.CSS && CSS.escape ? CSS.escape(text) : String(text).replace(/["\\]/g, "\\$&");
}

// --------------------------------------------------------------------------- field detail

function renderFieldDetail(doc, record, field) {
  const obs = field.observation;
  const verdict = field.verdict;
  const info = kindInfo(field.kind);
  const box = h("div", { class: "field-detail", role: "region", "aria-label": `Detail of ${fieldLabel(field.name)}` });
  box.append(
    h("div", { class: "detail-head" }, h("h4", {}, fieldLabel(field.name)), code(field.path), kindBadge(field)),
    h("p", { class: "small" }, info.text),
  );
  const dl = h("dl", { class: "kv" });
  const add = (label, ...value) => dl.append(h("dt", {}, label), h("dd", {}, ...value));
  add("Value in use", fmtValue(field.current.value), " ", h("span", { class: "muted small" }, `(${field.current.origin.replaceAll("_", " ")})`));
  add("Original reading", `status ${obs.status}`, obs.value != null ? ` · value ${obs.value}` : "", obs.raw_text != null ? h("span", {}, " · printed ", h("q", { class: "raw" }, obs.raw_text)) : "");
  if (obs.normalization) {
    add(
      "Normalisation",
      obs.normalization.outcome,
      obs.normalization.rule_id ? h("span", {}, " ", code(obs.normalization.rule_id)) : "",
      obs.normalization.candidates.length ? ` · candidates: ${obs.normalization.candidates.join(", ")}` : "",
    );
  }
  if (verdict) {
    const sup = supportInfo(verdict.support);
    add(
      "Verifier support",
      supportBadge(field),
      " ",
      sup.text,
      verdict.support_rule_id ? h("div", { class: "small" }, supportRule(verdict.support_rule_id) || "", " ", code(verdict.support_rule_id)) : null,
    );
    const resolution = verdict.resolution;
    if (resolution.origin === "derived") {
      const inputs = resolution.input_fields.map((path) => {
        const input = (record ? allFields(record) : doc.statement ? doc.statement.fields : []).find((f) => f.path === path);
        return h("li", {}, input ? `${fieldLabel(input.name)} = ${fmtValue(input.current.value)}` : path, " ", code(path));
      });
      add("Formula", describeFormula(resolution.formula_id) || "", " ", code(resolution.formula_id), h("ul", { class: "plain-list" }, inputs));
    }
  }
  for (const a of field.assumptions) {
    add("Assumption", assumptionText(a));
  }
  box.append(dl);
  if (field.corrections.length) {
    box.append(
      h("h5", {}, "Corrections"),
      h(
        "ol",
        { class: "plain-list" },
        field.corrections.map((c) => h("li", {}, `${c.actor} · ${new Date(c.at).toLocaleString()} · `, h("s", {}, fmtValue(c.old_value)), " → ", fmtValue(c.new_value), c.reason ? h("div", { class: "muted small" }, c.reason) : null)),
      ),
    );
  }
  if (record && !record.added) box.append(correctionForm(record, field));
  else if (!record) box.append(h("p", { class: "muted small" }, "Statement-level facts cannot be corrected in contract v0.1; correct the affected lines instead."));
  return box;
}

function assumptionText(a) {
  const authority = { batch_policy: "Reviewer declaration (batch setting)", document_context: "From the document itself", owner_instruction: "Owner instruction" }[a.authority] || a.authority;
  return h("span", {}, h("strong", {}, `${a.kind}: ${a.value}`), " · ", authority, " ", code(a.policy_id), h("div", { class: "small muted" }, a.explanation));
}

function renderAssumptions(items) {
  return h("ul", { class: "plain-list" }, items.map((a) => h("li", {}, assumptionText(a))));
}

function correctionForm(record, field) {
  const form = h("form", { class: "correction", "aria-label": "Correct this field" });
  const id = cssId(field.path);
  const mark = { value: "value" };
  const valueInput = h("input", { class: "input", type: "text", id: `nv-${id}`, placeholder: "New value", autocomplete: "off" });
  const reason = h("textarea", { class: "input", id: `rs-${id}`, rows: "2", placeholder: "Why (required)", required: true });
  const radios = h("div", { class: "radio-row", role: "radiogroup", "aria-label": "Correction type" });
  for (const [value, label] of [
    ["value", "New value"],
    ["unreadable", "Mark unreadable"],
    ["absent", "Mark absent"],
  ]) {
    radios.append(
      h(
        "label",
        {},
        h("input", {
          type: "radio",
          name: `mk-${id}`,
          value,
          checked: value === "value",
          onchange: () => {
            mark.value = value;
            valueInput.disabled = value !== "value";
          },
        }),
        " ",
        label,
      ),
    );
  }
  const hint = field.name.includes("date") ? "Dates as YYYY-MM-DD." : /amount|total|price|quantity|balance|tendered|change/.test(field.name) ? "Amounts as plain decimals, e.g. 12.50 (negative for outflows on bank lines)." : field.name === "currency" ? "Three-letter ISO code." : null;
  add(form, 
    h("h5", {}, "Correct this field"),
    h("p", { class: "muted small" }, `The original reading stays visible. Applying raises the record to revision ${record.revision + 1}.`),
    radios,
    h("label", { class: "visually-hidden", for: `nv-${id}` }, "New value"),
    valueInput,
    hint ? h("p", { class: "muted small" }, hint) : null,
    h("label", { class: "visually-hidden", for: `rs-${id}` }, "Reason"),
    reason,
    h("div", { class: "btn-row" }, h("button", { class: "btn btn-primary btn-small", type: "submit" }, "Apply correction")),
  );
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const actor = requireReviewer();
    if (!actor) return;
    if (!reason.value.trim()) {
      toast("Give a reason for the correction.", "warn");
      reason.focus();
      return;
    }
    if (mark.value === "value" && !valueInput.value.trim()) {
      toast("Enter the new value, or mark the field unreadable or absent.", "warn");
      valueInput.focus();
      return;
    }
    await sendEvent({
      type: "correction",
      actor,
      reason: reason.value.trim(),
      record: record.ref,
      field: field.path,
      expected_revision: record.revision,
      old_value: field.current.value,
      new_value: mark.value === "value" ? valueInput.value.trim() : null,
      mark: mark.value,
    });
  });
  return form;
}

// --------------------------------------------------------------------------- checks, flags, routing

export function renderChecks(checks, record) {
  if (!checks || !checks.length) return emptyNote("No checks were run.");
  const rows = checks.map((c) => {
    const st = checkStatus(c.status);
    const inputs = c.inputs.map((path) => {
      const name = path.split("/").pop();
      return fieldLabel(name);
    });
    return h(
      "tr",
      { class: `check-${c.status}` },
      h("td", {}, badge(`${st.icon} ${st.label}`, CHECK_TONE[c.status] || "neutral", st.text)),
      h("td", {}, h("div", {}, describeCheck(c.check_id) || c.check_id), code(c.check_id), c.reason_code ? h("span", { class: "muted small" }, " · ", c.reason_code) : null),
      h("td", { class: "num" }, fmtValue(c.observed)),
      h("td", { class: "num" }, fmtValue(c.expected)),
      h(
        "td",
        {},
        c.explanation,
        inputs.length ? h("div", { class: "muted small" }, "Inputs: ", [...new Set(inputs)].join(", ")) : null,
        c.assumptions.length ? h("div", { class: "small assumed-text" }, "Assumes: ", c.assumptions.join("; ")) : null,
        c.tolerance != null && c.tolerance !== "0" ? h("div", { class: "muted small" }, `Tolerance ${c.tolerance}`) : null,
      ),
    );
  });
  const counts = {};
  for (const c of checks) counts[c.status] = (counts[c.status] || 0) + 1;
  return h(
    "div",
    {},
    h("p", { class: "small" }, Object.entries(counts).map(([status, n]) => badge(`${n} ${checkStatus(status).label.toLowerCase()}`, CHECK_TONE[status]))),
    h(
      "table",
      { class: "table checks" },
      h("thead", {}, h("tr", {}, ["Result", "Check", "Observed", "Expected", "Explanation"].map((t) => h("th", { scope: "col" }, t)))),
      h("tbody", {}, rows),
    ),
  );
}

export function renderFlags(flags) {
  if (!flags || !flags.length) return emptyNote("No flags.");
  return h(
    "ul",
    { class: "flag-list" },
    flags.map((f) =>
      h(
        "li",
        {},
        badge(f.severity, SEVERITY_TONE[f.severity] || "neutral"),
        " ",
        h("span", {}, describeFlag(f.code) || f.code),
        " ",
        code(f.code),
        f.explanation ? h("div", { class: "muted small" }, f.explanation) : null,
      ),
    ),
  );
}

export function renderRouting(routings) {
  if (!routings || !routings.length) return emptyNote("No routing decision.");
  const ordered = [...routings].sort((a, b) => (a.policy_id === PRIMARY_POLICY ? -1 : b.policy_id === PRIMARY_POLICY ? 1 : 0));
  return h(
    "div",
    { class: "routing" },
    ordered.map((r) =>
      h(
        "div",
        { class: ["routing-item", r.policy_id === PRIMARY_POLICY && "routing-primary"] },
        h(
          "div",
          {},
          routeBadge(r.route),
          " ",
          h("strong", {}, r.policy_id === PRIMARY_POLICY ? "Used for the worksheet" : "Strict provenance (comparison)"),
          " ",
          code(`${r.policy_id} ${r.policy_version}`),
        ),
        h("p", { class: "small muted" }, routeInfo(r.route).text),
        r.reasons.length
          ? h(
              "ul",
              { class: "plain-list" },
              r.reasons.map((reason) => h("li", {}, describeReason(reason) || reason, " ", code(reason))),
            )
          : h("p", { class: "small muted" }, "No reasons: every condition for a clean route is met."),
      ),
    ),
  );
}

function renderTechnical(doc) {
  const ex = doc.extraction;
  const details = h("details", { class: "technical" }, h("summary", {}, "Technical details"));
  const dl = h("dl", { class: "kv" });
  const add = (k, ...v) => dl.append(h("dt", {}, k), h("dd", {}, ...v));
  add("Source ID", code(doc.source_id));
  if (doc.source) add("SHA-256", code(doc.source.content_sha256));
  if (ex) {
    add("Run", code(ex.run.run_id), ` · ${ex.run.mode} · ${ex.run.extractor_id} ${ex.run.extractor_version}`);
    if (ex.run.model) add("Model", code(ex.run.model.model), ex.run.model.version ? ` (reported ${ex.run.model.version})` : "");
    add("Inputs shown to the model", (ex.run.inputs_used || []).join(", ") || "—");
    if (ex.run.prompt_sha256) add("Prompt hash", code(ex.run.prompt_sha256));
    add("Diagnostics", ex.diagnostics.length ? h("ul", { class: "plain-list" }, ex.diagnostics.map((d) => h("li", {}, code(d)))) : "—");
  }
  if (doc.timings_ms) add("Timings (ms)", Object.entries(doc.timings_ms).map(([k, v]) => `${k} ${v}`).join(" · ") || "—");
  if (doc.rules_version) add("Rules", code(doc.rules_version));
  if (doc.evidence_gaps.length) add("Evidence gaps", h("ul", { class: "plain-list" }, doc.evidence_gaps.map((g) => h("li", {}, g.page ? `page ${g.page}: ` : "", g.reason))));
  details.append(dl);
  return details;
}
