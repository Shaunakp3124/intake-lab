// Review stage: prioritized queue, source preview, focused financial summary.

import * as api from "./api.js";
import { ctx, errorText, go, goToMatch, reloadState, requireReviewer, statusBadge, toast } from "./app.js";
import { add, badge, clear, code, emptyNote, fmtValue, h } from "./dom.js";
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
} from "./glossary.js";
import { eventOutcomeMessage, matchCautions, matchEvidence, roleLabel, shortMatchBlurb } from "./messages.js";
import {
  allFields,
  approvalBlocked,
  counterparty,
  fieldDisplayName,
  formatMoney,
  heroFields,
  materialQuestions,
  openLinksForRecord,
  openLinksForRow,
  otherSummary,
  primaryAmount,
  primaryDate,
  primaryPolicy,
  recordLabel,
  reviewQueue,
  routeFor,
  summaryFields,
  worksheetRowFor,
} from "./state.js";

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

let viewer = null;

export function routeBadge(route) {
  const info = routeInfo(route);
  return badge(info.label, ROUTE_TONE[route] || "neutral", info.text);
}

export function recordTitle(record) {
  return recordLabel(record);
}

export function renderDocuments(main) {
  const queue = reviewQueue(ctx.state);
  const selected = resolveSelection(queue);
  const layout = h("div", { class: "review-layout" });
  layout.append(renderQueueRail(queue, selected), renderViewer(selected.doc), renderFocusPanel(selected));
  main.append(layout);
  if (selected.record && ctx.selection.fieldPath) highlightSelection(selected.doc, selected.record);
  bindReviewKeys(queue, selected);
}

let keyHandler = null;
function bindReviewKeys(queue, selected) {
  if (keyHandler) window.removeEventListener("keydown", keyHandler);
  const items = queue.length ? queue : [];
  keyHandler = (event) => {
    const tag = (event.target && event.target.tagName) || "";
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || event.metaKey || event.ctrlKey || event.altKey) return;
    const idx = items.findIndex(
      (item) =>
        (item.record && selected.record && item.record.key === selected.record.key) ||
        (!item.record && selected.doc && item.sourceId === selected.doc.source_id && !selected.record),
    );
    if (event.key === "j" || event.key === "ArrowDown") {
      event.preventDefault();
      const next = items[Math.min(items.length - 1, Math.max(0, idx) + 1)];
      if (next) selectItem(next);
    } else if (event.key === "k" || event.key === "ArrowUp") {
      event.preventDefault();
      const prev = items[Math.max(0, (idx < 0 ? 1 : idx) - 1)];
      if (prev) selectItem(prev);
    }
  };
  window.addEventListener("keydown", keyHandler);
}

function resolveSelection(queue) {
  let sourceId = ctx.selection.sourceId;
  let recordKey = ctx.selection.recordKey;

  if (!sourceId && queue.length) {
    // Prefer an actionable record over a failed empty document.
    const preferred = queue.find((q) => q.record) || queue[0];
    sourceId = preferred.sourceId;
    recordKey = preferred.record?.key || null;
    ctx.selection.sourceId = sourceId;
    ctx.selection.recordKey = recordKey;
  }

  let doc = ctx.state.documents.find((d) => d.source_id === sourceId) || ctx.state.documents[0] || null;
  if (!doc) return { doc: null, record: null, item: null };

  let record = null;
  if (recordKey) record = doc.records.find((r) => r.key === recordKey) || null;
  if (!record) {
    const queued = queue.find((q) => q.sourceId === doc.source_id && q.record);
    record = queued?.record || doc.records.find((r) => routeFor(r) !== "clean") || doc.records[0] || null;
    if (record) ctx.selection.recordKey = record.key;
  }

  const item =
    queue.find((q) => q.record && q.record.key === record?.key) ||
    queue.find((q) => q.sourceId === doc.source_id && !q.record) ||
    null;

  ctx.selection.sourceId = doc.source_id;
  return { doc, record, item };
}

function selectItem(item) {
  ctx.selection = {
    sourceId: item.sourceId,
    recordKey: item.record?.key || null,
    fieldPath: null,
  };
  go(ctx.batchId, "review", item.sourceId);
}

function renderQueueRail(queue, selected) {
  const rail = h("aside", { class: "queue-rail", "aria-label": "Review queue" });
  rail.append(
    h(
      "div",
      { class: "queue-rail-head" },
      h("h2", {}, "To do"),
      h("span", { class: "muted small", title: "Use J / K to move" }, `${queue.length}`),
    ),
  );

  if (!queue.length) {
    rail.append(
      h(
        "div",
        { class: "empty-state", style: { padding: "1rem 0.5rem" } },
        h("strong", {}, "Nothing left in the queue"),
        h("span", { class: "small" }, "Open records below if you want to browse everything."),
      ),
    );
  } else {
    for (const item of queue) rail.append(queueButton(item, selected));
  }

  const queuedKeys = new Set(queue.filter((q) => q.record).map((q) => q.record.key));
  const rest = [];
  for (const doc of ctx.state.documents) {
    for (const record of doc.records) {
      if (!queuedKeys.has(record.key)) {
        rest.push({
          kind: "record",
          key: record.key,
          sourceId: doc.source_id,
          filename: doc.filename,
          title: counterparty(record) || recordLabel(record),
          subtitle: record.entry_review_state === "approved" ? "Approved" : doc.filename,
          route: routeFor(record),
          record,
          doc,
          amount: primaryAmount(record),
        });
      }
    }
  }
  if (rest.length) {
    const browse = h("details", { class: "disclosure", style: { marginTop: "0.65rem", border: "0", background: "transparent" } });
    browse.append(
      h("summary", {}, `All records · ${rest.length}`),
      h(
        "div",
        { class: "disclosure-body", style: { padding: "0.35rem 0 0", borderTop: "0", display: "flex", flexDirection: "column", gap: "0.35rem" } },
        rest.map((item) => queueButton(item, selected)),
      ),
    );
    rail.append(browse);
  }
  return rail;
}

function queueButton(item, selected) {
  const active =
    (item.record && selected.record && item.record.key === selected.record.key) ||
    (!item.record && selected.doc && item.sourceId === selected.doc.source_id && !selected.record);
  return h(
    "button",
    {
      type: "button",
      class: ["queue-item", active && "active"],
      "aria-current": active ? "true" : null,
      onclick: () => selectItem(item),
    },
    h("span", { class: ["status-dot", item.route === "exception" ? "danger" : item.route === "review" ? "warn" : item.route === "clean" ? "ok" : "info"] }),
    h(
      "div",
      { class: "queue-item-body" },
      h("div", { class: "queue-item-title" }, item.title),
      h("div", { class: "queue-item-sub" }, item.subtitle),
    ),
    item.amount?.current?.value != null
      ? h("div", { class: "queue-item-amount" }, formatMoney(item.amount.current.value))
      : null,
  );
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
  const wrap = h("section", { class: "viewer", "aria-label": "Source document" });
  if (!doc) {
    wrap.append(emptyNote("No document selected."));
    viewer = { mark: () => {} };
    return wrap;
  }

  const hasImages = doc.pages.some((p) => p.display);
  const hasText = doc.pages.some((p) => p.texts.length);
  let mode = hasImages ? "image" : "text";
  if (ctx.viewMode === "text" && hasText) mode = "text";
  const body = h("div", { class: "viewer-body" });
  const support = h("div", { class: "support-panel", "aria-live": "polite" });
  const overlays = new Map();
  let textLines = [];
  let textLoaded = null;

  const toolbar = h(
    "div",
    { class: "viewer-toolbar" },
    h("strong", { class: "viewer-title" }, doc.filename),
    doc.source ? h("span", { class: "muted small" }, `${doc.source.page_count} page${doc.source.page_count === 1 ? "" : "s"}`) : null,
  );
  if (hasImages && hasText) {
    const group = h("div", { class: "segmented", role: "group", "aria-label": "Source view" });
    for (const [id, label] of [
      ["image", "Page"],
      ["text", "Text"],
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
      box.append(h("div", { class: "muted small" }, `Page ${page.page}`), pre);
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
          badge(item.independent ? "Independent" : "Model quote", item.independent ? "ok" : "warn"),
          ids.verifier.includes(item.evidence_id) ? badge("Verified", "ok") : null,
          h("span", { class: "muted small" }, ` p.${item.page}`),
          h("div", { class: "evidence-text" }, item.text ?? item.reported_text ?? "(no text)"),
          h("div", { class: "muted small" }, shown ? (mode === "image" ? "Highlighted on page." : "Highlighted in text.") : "No reliable position; text shown above."),
        ),
      );
    }
    add(
      support,
      h("div", { class: "support-title" }, `Evidence · ${ids.label}`),
      rows.length ? h("ul", { class: "evidence-list" }, rows) : emptyNote(ids.note || "No evidence linked to this field."),
    );
    if (firstTarget) firstTarget.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }

  viewer = { mark };
  draw();
  wrap.append(toolbar, body, support);
  if (!doc.pages.length) body.append(emptyNote("No page could be shown for this file."));
  return wrap;
}

function highlightSelection(doc, record) {
  if (!viewer) return;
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
  if (field.kind === "derived") note = "Derived values have no direct evidence; see calculation inputs.";
  else if (field.kind === "absent") note = "This field is not on the document.";
  viewer.mark({ ids, verifier, label: fieldLabel(field.name), note });
}

// --------------------------------------------------------------------------- focus panel

function renderFocusPanel(selected) {
  const panel = h("section", { class: "record-panel", "aria-label": "Record review" });
  const { doc, record } = selected;
  if (!doc) {
    panel.append(emptyNote("Nothing to review."));
    return panel;
  }

  if (doc.error) panel.append(errorText(doc.error));

  if (!record) {
    panel.append(
      h("div", { class: "record-hero" }, h("h2", { class: "record-merchant" }, doc.filename), statusBadge(doc.status)),
      emptyNote(doc.error ? "Processing failed for this file." : "No bookkeeping record was extracted."),
      renderRouting(doc.document_routings),
      renderChecks(doc.document_checks),
      renderFlags(doc.document_flags),
      renderTechnical(doc),
    );
    return panel;
  }

  const row = worksheetRowFor(ctx.state, record);
  const amountField = primaryAmount(record);
  const dateField = primaryDate(record);
  const questions = materialQuestions(record);
  const merchant = counterparty(record) || recordLabel(record);
  const openMatches = openLinksForRecord(ctx.state, record);
  const blocked = approvalBlocked(ctx.state, row);

  panel.append(
    h(
      "div",
      { class: "record-hero" },
      h(
        "div",
        { class: "record-hero-top" },
        routeBadge(routeFor(record)),
        reviewBadge(record.entry_review_state),
        openMatches.length ? badge("Match to decide", "warn") : null,
        record.revision ? badge(`Corrected · rev ${record.revision}`, "human") : null,
      ),
      h("h2", { class: "record-merchant" }, merchant),
      h(
        "div",
        { class: "record-amount" },
        amountField?.current?.value != null ? formatMoney(amountField.current.value, fieldBy(record, "currency")?.current?.value) : h("span", { class: "muted" }, "Amount unresolved"),
      ),
      h(
        "div",
        { class: "record-meta-line" },
        dateField?.current?.value != null ? h("span", {}, dateField.current.value) : null,
        fieldBy(record, "payment_method")?.current?.value ? h("span", {}, fieldBy(record, "payment_method").current.value) : null,
        h("span", { class: "muted" }, doc.filename),
      ),
      row ? h("div", { class: "record-actions" }, approvalButtons(row, record)) : null,
    ),
  );

  if (openMatches.length) {
    for (const link of openMatches) panel.append(renderMatchBlocker(record, link));
  }

  if (amountField?.kind === "derived") panel.append(renderDerivation(record, amountField));
  else {
    for (const field of heroFields(record)) {
      if (field.kind === "derived") panel.append(renderDerivation(record, field));
    }
  }

  if (questions.length && !openMatches.length) {
    panel.append(
      h("h5", {}, "What needs attention"),
      h(
        "ul",
        { class: "question-list" },
        questions.map((q) =>
          h(
            "li",
            { class: ["question", q.severity === "blocking" && "blocking"] },
            h("div", { class: "question-title" }, q.text),
            q.explanation ? h("div", { class: "muted small" }, plainExplanation(q.explanation)) : null,
          ),
        ),
      ),
    );
  } else if (questions.length) {
    panel.append(
      disclosure(
        `Other questions · ${questions.length}`,
        h(
          "ul",
          { class: "question-list" },
          questions.map((q) =>
            h(
              "li",
              { class: ["question", q.severity === "blocking" && "blocking"] },
              h("div", { class: "question-title" }, q.text),
              q.explanation ? h("div", { class: "muted small" }, plainExplanation(q.explanation)) : null,
            ),
          ),
        ),
      ),
    );
  }

  panel.append(h("h5", {}, "Key fields"), renderSummaryFields(doc, record));

  const detail = h("div", { class: "field-detail-slot" });
  panel.append(detail);
  const selectedField = allFields(record).find((f) => f.path === ctx.selection.fieldPath);
  if (selectedField) detail.append(renderFieldDetail(doc, record, selectedField));

  panel.append(
    disclosure("All fields", fieldTable(doc, record, record.fields), ...record.children.map((child) => h("div", {}, h("div", { class: "child-title" }, childTitle(child)), fieldTable(doc, record, child.fields)))),
    disclosure("Verification details", renderChecks(record.checks, record), renderRouting(record.routings), renderFlags(record.flags), entryFlags(record)),
  );
  if (record.assumptions.length) panel.append(disclosure("Assumptions", renderAssumptions(record.assumptions)));
  if (doc.document_checks.length || doc.document_flags.length) {
    panel.append(disclosure("Document checks & flags", renderChecks(doc.document_checks), renderFlags(doc.document_flags)));
  }
  if (row?.review_state === "rejected" && openMatches.length) {
    panel.append(
      h(
        "div",
        { class: "blocker-card", role: "note" },
        h("div", { class: "blocker-kicker" }, "Match decisions blocked"),
        h("div", { class: "blocker-title" }, "This record is rejected"),
        h(
          "p",
          { class: "blocker-body" },
          "Confirm match stays unavailable while this record is rejected. Reopen it first if you want to confirm the payment relationship.",
        ),
      ),
    );
  } else if (blocked) {
    panel.append(
      h("p", { class: "muted small" }, "Approval stays unavailable until the open match is confirmed or kept separate."),
    );
  }
  panel.append(renderTechnical(doc));
  return panel;
}

function renderMatchBlocker(record, link) {
  const other = otherSummary(link, record);
  const evidence = matchEvidence(link).slice(0, 3);
  const cautions = matchCautions(link).slice(0, 3);
  return h(
    "div",
    { class: "blocker-card", role: "region", "aria-label": "Approval blocked by open match" },
    h("div", { class: "blocker-kicker" }, "Approval blocked"),
    h("div", { class: "blocker-title" }, "Possible payment match"),
    h("p", { class: "blocker-body" }, shortMatchBlurb(link), " Confirm or keep separate before approving, so the same money isn’t counted twice."),
    h(
      "div",
      { class: "blocker-other" },
      h("div", { class: "blocker-other-label" }, roleLabel(other, link.features)),
      h("strong", {}, other.counterparty || other.filename || "Related record"),
      h(
        "div",
        { class: "blocker-other-meta" },
        other.amount != null ? h("span", {}, formatMoney(other.amount, other.currency)) : null,
        other.date ? h("span", {}, other.date) : null,
        other.filename
          ? h(
              "a",
              {
                href: `#/b/${encodeURIComponent(ctx.batchId)}/review/${encodeURIComponent(other.source_id)}`,
                onclick: (event) => {
                  event.preventDefault();
                  ctx.selection = {
                    ...ctx.selection,
                    sourceId: other.source_id,
                    recordKey: other.key || null,
                    fieldPath: null,
                  };
                  go(ctx.batchId, "review", other.source_id);
                },
              },
              other.filename,
            )
          : null,
      ),
    ),
    evidence.length
      ? h("ul", { class: "blocker-list evidence" }, evidence.map((t) => h("li", {}, t)))
      : null,
    cautions.length
      ? h("ul", { class: "blocker-list caution" }, cautions.map((t) => h("li", {}, t)))
      : null,
    h(
      "div",
      { class: "btn-row", style: { marginTop: "0.75rem" } },
      h(
        "button",
        {
          class: "btn btn-primary",
          type: "button",
          onclick: () =>
            goToMatch(link.link_id, {
              sourceId: ctx.selection.sourceId,
              recordKey: record.key,
            }),
        },
        "Review potential match",
      ),
    ),
  );
}

function fieldBy(record, name) {
  return record.fields.find((f) => f.name === name) || null;
}

function plainExplanation(text) {
  // Drop internal rule/formula identifiers from reviewer-facing copy.
  return String(text)
    .replace(/\bASM_[A-Z0-9_]+\b/g, "")
    .replace(/\bby\s+[a-z0-9_]+/gi, "")
    .replace(/\s{2,}/g, " ")
    .replace(/\s+\./g, ".")
    .trim();
}

function childTitle(child) {
  return `${fieldLabel(child.list.replace(/s$/, ""))} ${child.id}` + (child.attributes.kind ? ` · ${child.attributes.kind}` : "");
}

function disclosure(title, ...children) {
  return h("details", { class: "disclosure" }, h("summary", {}, title), h("div", { class: "disclosure-body" }, ...children));
}

function renderSummaryFields(doc, record) {
  const fields = summaryFields(record);
  return h(
    "div",
    { class: "summary-fields", role: "list" },
    fields.map((field) => {
      const active = ctx.selection.fieldPath === field.path;
      const missing = field.current?.value == null || field.kind === "absent" || field.kind === "unreadable" || field.kind === "ambiguous";
      return h(
        "button",
        {
          type: "button",
          class: ["summary-row", active && "active"],
          role: "listitem",
          onclick: () => selectField(doc, record, field),
        },
        h("span", { class: "label" }, fieldDisplayName(field)),
        h("span", { class: ["value", missing && "missing"] }, missing && field.kind !== "observed" ? kindInfo(field.kind).label : fmtValue(field.current?.value)),
        kindBadge(field),
      );
    }),
  );
}

function selectField(doc, record, field) {
  ctx.selection.recordKey = record.key;
  ctx.selection.fieldPath = field.path;
  const scroll = window.scrollY;
  const main = document.querySelector("main.view");
  clear(main);
  renderDocuments(main);
  window.scrollTo({ top: scroll });
}

function renderDerivation(record, field) {
  const resolution = field.verdict?.resolution;
  const result = fmtValue(field.current?.value);
  if (!resolution || resolution.origin !== "derived") {
    return h(
      "div",
      { class: "derivation" },
      h("div", { class: "derivation-title" }, `${fieldDisplayName(field)} ${result} was calculated`),
      h("p", { class: "derivation-note", style: { margin: 0 } }, "This value was not read from the page. It is not a confirmed cash payment."),
    );
  }
  const parts = [];
  for (const path of resolution.input_fields || []) {
    const input = allFields(record).find((f) => f.path === path);
    if (input) parts.push(`${fieldDisplayName(input)} ${fmtValue(input.current?.value)}`);
  }
  const assumption = (field.assumptions || []).map((a) => a.explanation).filter(Boolean)[0]
    || (record.assumptions || []).map((a) => a.explanation).filter(Boolean)[0];
  return h(
    "div",
    { class: "derivation", role: "note" },
    h("div", { class: "derivation-title" }, `${fieldDisplayName(field)} ${result} — calculated, not printed`),
    h(
      "div",
      { class: "derivation-formula" },
      describeFormula(resolution.formula_id) || "Fixed formula from printed amounts.",
      parts.length ? h("div", { class: "tabular", style: { marginTop: "0.35rem", fontWeight: "650" } }, `${parts.join("  +  ")}  =  ${result}`) : null,
    ),
    assumption ? h("p", { class: "derivation-note" }, "Assumption: ", assumption) : null,
    h(
      "p",
      { class: "derivation-note" },
      "Confirm against the source before treating this as cash. Derived totals never auto-approve.",
    ),
  );
}

export function reviewBadge(state) {
  const labels = { unreviewed: "Not reviewed", approved: "Approved", rejected: "Rejected", needs_info: "Needs info" };
  const tones = { unreviewed: "muted", approved: "ok", rejected: "danger", needs_info: "warn" };
  return badge(labels[state] || state || "—", tones[state] || "neutral");
}

export function approvalButtons(row, record = null) {
  const blocked = approvalBlocked(ctx.state, row);
  const act = (action) => async () => {
    if (action === "approve" && blocked) {
      toast("Decide the open payment match before approving.", "warn");
      const link = blocked.links[0];
      if (link) {
        goToMatch(link.link_id, {
          sourceId: ctx.selection.sourceId,
          recordKey: record?.key || ctx.selection.recordKey,
        });
      }
      return;
    }
    const actor = requireReviewer();
    if (!actor) return;
    await sendEvent({ type: "approval", actor, entry_id: row.entry_id, action, expected_revisions: row.revisions });
  };
  const box = h("div", { class: "btn-row" });
  if (row.review_state === "approved") {
    box.append(h("button", { class: "btn btn-small", type: "button", onclick: act("withdraw") }, "Withdraw approval"));
    return box;
  }

  if (blocked) {
    const link = blocked.links[0];
    box.append(
      h(
        "button",
        {
          class: "btn btn-small btn-primary",
          type: "button",
          onclick: () =>
            goToMatch(link.link_id, {
              sourceId: ctx.selection.sourceId,
              recordKey: record?.key || ctx.selection.recordKey,
            }),
        },
        "Review potential match",
      ),
      h(
        "button",
        {
          class: "btn btn-small",
          type: "button",
          disabled: true,
          title: "Unavailable until the open payment match is confirmed or kept separate.",
        },
        "Approve",
      ),
    );
  } else {
    box.append(h("button", { class: "btn btn-small btn-primary", type: "button", onclick: act("approve") }, "Approve"));
  }

  if (row.review_state !== "needs_info") {
    box.append(h("button", { class: "btn btn-small", type: "button", onclick: act("needs_info") }, "Needs info"));
  }
  if (row.review_state !== "rejected") {
    box.append(
      h(
        "button",
        {
          class: "btn btn-small btn-ghost",
          type: "button",
          title: blocked
            ? "Rejecting now will also block confirming the open payment match until you reopen this record."
            : "Mark this record as not usable for posting.",
          onclick: async () => {
            if (blocked) {
              const ok = window.confirm(
                "This record has an open payment match. Rejecting it will block Confirm match until you reopen the record.\n\nReject anyway?",
              );
              if (!ok) return;
            }
            await act("reject")();
          },
        },
        "Reject",
      ),
    );
  } else {
    box.append(
      h(
        "button",
        {
          class: "btn btn-small",
          type: "button",
          title: blocked ? "Reopen so you can confirm or keep separate the open payment match." : "Return this record to unreviewed.",
          onclick: act("withdraw"),
        },
        "Reopen",
      ),
    );
  }
  return box;
}

export async function sendEvent(payload) {
  try {
    const result = await api.postEvent(ctx.batchId, payload);
    const message = eventOutcomeMessage({ ...result, ...payload, event_type: payload.type });
    if (result?.outcome === "applied" && payload.type === "link_decision") {
      const suffix = ctx.selection.returnTo
        ? " Use Back to record when you’re ready to approve."
        : " Linked records are ready for review.";
      toast(`${message.text}${suffix}`, message.tone);
    } else if (result?.outcome === "applied" && payload.type === "approval" && payload.action === "withdraw") {
      const row = (ctx.state?.worksheet || []).find((w) => w.entry_id === payload.entry_id);
      const openOnRow = row ? openLinksForRow(ctx.state, row) : [];
      toast(
        openOnRow.length
          ? "Record reopened. You can confirm or keep separate the open payment match."
          : "Record reopened.",
        "ok",
      );
    } else {
      toast(message.text, message.tone);
    }
    // Keep focus on the match after a decision so next-step guidance stays visible.
    if (result?.outcome === "applied" && payload.type === "link_decision" && payload.link_id) {
      ctx.selection.focusLinkId = payload.link_id;
    }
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
    h("ul", { class: "plain-list" }, extra.map((c) => h("li", {}, describeFlag(c) || c))),
  );
}

// --------------------------------------------------------------------------- field table / detail

function kindBadge(field) {
  const info = kindInfo(field.kind);
  return badge(info.label, KIND_TONE[field.kind] || "neutral", info.text);
}

function supportBadge(field) {
  if (!field.verdict) return badge("Not verified", "muted");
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
  if (field.kind === "assumed") cell.append(h("div", { class: "small assumed-text" }, "declared"));
  if (field.kind === "inherited") cell.append(h("div", { class: "small muted" }, "from header"));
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
    tbody.append(
      h(
        "tr",
        {
          class: ["field-row", selected && "field-row-active", field.required && "field-required"],
          tabindex: "0",
          dataset: { path: field.path, record: record ? record.key : "" },
          "aria-selected": selected ? "true" : "false",
          onclick: () => selectField(doc, record, field),
          onkeydown: (event) => {
            if (event.key === "Enter" || event.key === " ") {
              event.preventDefault();
              selectField(doc, record, field);
            }
          },
        },
        h("th", { scope: "row" }, fieldLabel(field.name), field.required ? h("span", { class: "req", title: "Required" }, " *") : null),
        valueCell(field),
        h("td", { class: "raw-cell" }, field.observation.raw_text == null ? h("span", { class: "muted" }, "—") : h("span", { class: "raw" }, field.observation.raw_text)),
        h("td", {}, kindBadge(field)),
        h("td", {}, supportBadge(field)),
      ),
    );
  }
  return h(
    "div",
    { class: "table-scroll" },
    h(
      "table",
      { class: "table fields" },
      h("thead", {}, h("tr", {}, ["Field", "Value", "Printed", "Status", "Evidence"].map((t) => h("th", { scope: "col" }, t)))),
      tbody,
    ),
  );
}

function fieldGuidance(field) {
  if (field.kind === "ambiguous") {
    return "More than one reading is plausible. Pick the correct value with a correction, or leave it unresolved.";
  }
  if (field.kind === "unreadable") {
    return "The document has something here, but it could not be read. Enter the value from the source if you can verify it.";
  }
  if (field.kind === "absent" && field.required) {
    return "Required for posting and not found on the document. Declare or correct it only if you can verify from the source.";
  }
  if (field.kind === "derived") {
    return "Calculated from other printed amounts — not a confirmed cash payment. Check the inputs before relying on it.";
  }
  if (field.kind === "assumed") {
    return "Declared by a reviewer (for example currency). Confirm it matches the source.";
  }
  if (field.name === "currency" && (field.current?.value == null || field.kind === "absent")) {
    return "Currency is unknown, so matching and posting stay blocked until it is declared.";
  }
  return null;
}

function renderFieldDetail(doc, record, field) {
  const obs = field.observation;
  const verdict = field.verdict;
  const info = kindInfo(field.kind);
  const guidance = fieldGuidance(field);
  const box = h("div", { class: "field-detail", role: "region", "aria-label": `Detail of ${fieldLabel(field.name)}` });
  box.append(
    h("div", { class: "detail-head" }, h("h4", {}, fieldLabel(field.name)), kindBadge(field)),
    h("p", { class: "small muted" }, info.text),
    guidance ? h("p", { class: "field-guidance" }, guidance) : null,
  );
  const dl = h("dl", { class: "kv" });
  const put = (label, ...value) => dl.append(h("dt", {}, label), h("dd", {}, ...value));
  put("Value in use", fmtValue(field.current.value), " ", h("span", { class: "muted small" }, `(${field.current.origin.replaceAll("_", " ")})`));
  put("Original reading", `status ${obs.status}`, obs.value != null ? ` · ${obs.value}` : "", obs.raw_text != null ? h("span", {}, " · printed ", h("q", { class: "raw" }, obs.raw_text)) : "");
  if (obs.normalization) {
    put("Normalisation", obs.normalization.outcome, obs.normalization.rule_id ? h("span", {}, " ", code(obs.normalization.rule_id)) : "");
  }
  if (verdict) {
    put("Verifier support", supportBadge(field), " ", supportInfo(verdict.support).text);
    const resolution = verdict.resolution;
    if (resolution?.origin === "derived") {
      const inputs = resolution.input_fields.map((path) => {
        const input = allFields(record).find((f) => f.path === path);
        return h("li", {}, input ? `${fieldLabel(input.name)} = ${fmtValue(input.current.value)}` : path);
      });
      put("Formula", describeFormula(resolution.formula_id) || "", h("ul", { class: "plain-list" }, inputs));
    }
  }
  for (const a of field.assumptions) put("Assumption", assumptionText(a));
  box.append(dl);
  if (field.corrections.length) {
    box.append(
      h("h5", {}, "Corrections"),
      h(
        "ol",
        { class: "plain-list" },
        field.corrections.map((c) =>
          h("li", {}, `${c.actor} · ${new Date(c.at).toLocaleString()} · `, h("s", {}, fmtValue(c.old_value)), " → ", fmtValue(c.new_value), c.reason ? h("div", { class: "muted small" }, c.reason) : null),
        ),
      ),
    );
  }
  if (record && !record.added) box.append(correctionForm(record, field));
  else if (!record) box.append(h("p", { class: "muted small" }, "Statement-level facts cannot be corrected in contract v0.1."));
  return box;
}

function assumptionText(a) {
  const authority = { batch_policy: "Reviewer declaration", document_context: "From the document", owner_instruction: "Owner instruction" }[a.authority] || a.authority;
  return h("span", {}, h("strong", {}, `${a.kind}: ${a.value}`), " · ", authority, h("div", { class: "small muted" }, a.explanation));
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
  const hint = field.name.includes("date")
    ? "Dates as YYYY-MM-DD."
    : /amount|total|price|quantity|balance|tendered|change/.test(field.name)
      ? "Amounts as plain decimals, e.g. 12.50."
      : field.name === "currency"
        ? "Three-letter ISO code."
        : null;
  add(
    form,
    h("h5", {}, "Correct this field"),
    h("p", { class: "muted small" }, "The original reading stays visible."),
    radios,
    valueInput,
    hint ? h("p", { class: "muted small" }, hint) : null,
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

function cssId(text) {
  return String(text).replace(/[^A-Za-z0-9_-]/g, "_");
}

// --------------------------------------------------------------------------- checks, flags, routing

function checkMatterNote(status) {
  if (status === "fail") return "This failed check needs a human look before the row can be treated as clean.";
  if (status === "unverifiable") return "Not enough evidence to verify automatically — confirm from the document.";
  return null;
}

export function renderChecks(checks) {
  if (!checks || !checks.length) return emptyNote("No checks were run.");
  const rows = checks.map((c) => {
    const st = checkStatus(c.status);
    const matter = checkMatterNote(c.status);
    return h(
      "tr",
      { class: `check-${c.status}` },
      h("td", {}, badge(`${st.icon} ${st.label}`, CHECK_TONE[c.status] || "neutral", st.text)),
      h("td", {}, h("div", {}, describeCheck(c.check_id) || c.check_id)),
      h("td", { class: "num" }, fmtValue(c.observed)),
      h("td", { class: "num" }, fmtValue(c.expected)),
      h(
        "td",
        {},
        c.explanation ? plainExplanation(c.explanation) : "—",
        matter ? h("div", { class: "muted small" }, matter) : null,
      ),
    );
  });
  return h(
    "div",
    { class: "table-scroll" },
    h(
      "table",
      { class: "table checks" },
      h("thead", {}, h("tr", {}, ["Result", "Check", "Observed", "Expected", "What this means"].map((t) => h("th", { scope: "col" }, t)))),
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
        f.explanation ? h("div", { class: "muted small" }, f.explanation) : null,
      ),
    ),
  );
}

export function renderRouting(routings) {
  if (!routings || !routings.length) return emptyNote("No routing decision.");
  const ordered = [...routings].sort((a, b) => (a.policy_id === primaryPolicy() ? -1 : b.policy_id === primaryPolicy() ? 1 : 0));
  return h(
    "div",
    { class: "routing" },
    ordered.map((r) =>
      h(
        "div",
        { class: ["routing-item", r.policy_id === primaryPolicy() && "routing-primary"] },
        h("div", {}, routeBadge(r.route), " ", h("strong", {}, r.policy_id === primaryPolicy() ? "Worksheet policy" : "Comparison policy")),
        h("p", { class: "small muted" }, routeInfo(r.route).text),
        r.reasons.length
          ? h("ul", { class: "plain-list" }, r.reasons.map((reason) => h("li", {}, describeReason(reason) || reason)))
          : h("p", { class: "small muted" }, "No reasons — every clean-route condition is met."),
      ),
    ),
  );
}

function renderTechnical(doc) {
  const ex = doc.extraction;
  const details = h("details", { class: "technical disclosure" }, h("summary", {}, "Technical details"));
  const dl = h("dl", { class: "kv" });
  const put = (k, ...v) => dl.append(h("dt", {}, k), h("dd", {}, ...v));
  put("Source ID", code(doc.source_id));
  if (doc.source) put("SHA-256", code(doc.source.content_sha256));
  if (ex) {
    put("Run", code(ex.run.run_id), ` · ${ex.run.mode}`);
    if (ex.run.model) put("Model", code(ex.run.model.model));
    put("Inputs shown", (ex.run.inputs_used || []).join(", ") || "—");
  }
  if (doc.timings_ms) put("Timings (ms)", Object.entries(doc.timings_ms).map(([k, v]) => `${k} ${v}`).join(" · ") || "—");
  if (doc.rules_version) put("Rules", code(doc.rules_version));
  details.append(h("div", { class: "disclosure-body" }, dl));
  return details;
}
