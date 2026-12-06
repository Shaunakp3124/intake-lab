// Batch overview: what was accomplished and what needs attention next.

import { ctx, go } from "./app.js";
import { badge, emptyNote, fmtValue, h } from "./dom.js";
import { linkStatus, routeInfo } from "./glossary.js";
import { batchStats, formatMoney, openLinks, reviewQueue } from "./state.js";

export function renderOverview(main) {
  const state = ctx.state;
  const stats = batchStats(state);
  const queue = reviewQueue(state).slice(0, 8);
  const links = openLinks(state);

  const primaryAction = stats.attention
    ? h(
        "button",
        {
          class: "btn btn-primary",
          type: "button",
          onclick: () => go(ctx.batchId, "review"),
        },
        stats.exception || stats.review ? "Start review" : "Review open items",
      )
    : links.length
      ? h(
          "button",
          {
            class: "btn btn-primary",
            type: "button",
            onclick: () => go(ctx.batchId, "reconcile"),
          },
          "Resolve matches",
        )
      : h(
          "button",
          {
            class: "btn btn-primary",
            type: "button",
            onclick: () => go(ctx.batchId, "reconcile"),
          },
          "Review worksheet & export",
        );

  const secondary =
    links.length && stats.attention
      ? h(
          "button",
          {
            class: "btn",
            type: "button",
            onclick: () => go(ctx.batchId, "reconcile"),
          },
          `${links.length} proposed match${links.length === 1 ? "" : "es"}`,
        )
      : null;

  main.append(
    h(
      "div",
      { class: "overview" },
      h(
        "div",
        { class: "overview-hero" },
        h(
          "div",
          {},
          h("h1", {}, state.batch.name || "Batch overview"),
          h(
            "p",
            { class: "muted", style: { margin: "0" } },
            stats.attention
              ? `${stats.attention} item${stats.attention === 1 ? "" : "s"} need your attention before this batch is ready to export.`
              : links.length
                ? "Extraction looks solid. Confirm or reject proposed payment matches, then export."
                : "No open exceptions. Review the worksheet and export when ready.",
          ),
        ),
        h("div", { class: "btn-row" }, primaryAction, secondary),
      ),
      h(
        "div",
        { class: "stat-row" },
        statCard("Documents", String(stats.documents), stats.failed ? `${stats.failed} failed` : "Processed"),
        statCard("Records", String(stats.records), `${stats.clean} clean`),
        statCard("Needs review", String(stats.attention), attentionNote(stats), true),
        statCard("Proposed matches", String(stats.openLinks), stats.doubleCounting ? `${stats.doubleCounting} rows marked` : "Awaiting decision"),
      ),
      h(
        "div",
        { class: "overview-grid" },
        h(
          "section",
          { class: "panel" },
          h("h2", {}, "Review queue"),
          h("p", { class: "panel-lead" }, "Exceptions and uncertain records, ordered by urgency."),
          queue.length ? renderQueue(queue) : emptySuccess(),
        ),
        h(
          "div",
          {},
          h(
            "section",
            { class: "panel", style: { marginBottom: "1rem" } },
            h("h2", {}, "Proposed matches"),
            h("p", { class: "panel-lead" }, "Possible double-counting until you confirm or reject."),
            links.length ? renderMatches(links) : emptyNote("No proposed payment matches in this batch."),
            links.length
              ? h(
                  "div",
                  { class: "actions", style: { justifyContent: "flex-start" } },
                  h("button", { class: "btn btn-secondary", type: "button", onclick: () => go(ctx.batchId, "reconcile") }, "Open reconcile"),
                )
              : null,
          ),
          h(
            "section",
            { class: "panel" },
            h("h2", {}, "Documents"),
            renderDocStatuses(state),
          ),
        ),
      ),
    ),
  );
}

function attentionNote(stats) {
  const parts = [];
  if (stats.exception) parts.push(`${stats.exception} exception${stats.exception === 1 ? "" : "s"}`);
  if (stats.review) parts.push(`${stats.review} to review`);
  return parts.join(" · ") || "All clear";
}

function statCard(label, value, note, attention = false) {
  return h(
    "div",
    { class: ["stat", attention && Number(value) > 0 && "attention"] },
    h("div", { class: "stat-label" }, label),
    h("div", { class: "stat-value" }, value),
    h("div", { class: "stat-note" }, note),
  );
}

function emptySuccess() {
  return h(
    "div",
    { class: "empty-state" },
    h("strong", {}, "Nothing waiting in the queue"),
    h("span", {}, "Clean records can be approved from the worksheet when you are ready."),
  );
}

function renderQueue(queue) {
  return h(
    "ul",
    { class: "queue-list" },
    queue.map((item) =>
      h(
        "li",
        {},
        h(
          "button",
          {
            type: "button",
            class: "queue-item",
            onclick: () => {
              if (item.kind === "record") {
                ctx.selection = { sourceId: item.sourceId, recordKey: item.record.key, fieldPath: null };
              } else {
                ctx.selection = { sourceId: item.sourceId, recordKey: null, fieldPath: null };
              }
              go(ctx.batchId, "review", item.sourceId);
            },
          },
          h("span", { class: ["status-dot", item.route === "exception" ? "danger" : item.route === "review" ? "warn" : "info"] }),
          h(
            "div",
            { class: "queue-item-body" },
            h("div", { class: "queue-item-title" }, item.title),
            h("div", { class: "queue-item-sub" }, item.subtitle),
          ),
          item.amount?.current?.value != null
            ? h("div", { class: "queue-item-amount" }, formatMoney(item.amount.current.value))
            : badge(routeInfo(item.route).label, item.route === "exception" ? "danger" : "warn"),
        ),
      ),
    ),
  );
}

function renderMatches(links) {
  return h(
    "div",
    {},
    links.map((link) => {
      const a = link.a_summary || {};
      const b = link.b_summary || {};
      return h(
        "div",
        { class: "match-preview" },
        h("div", {}, badge(linkStatus(link.status).label, link.status === "ambiguous" ? "warn" : "info"), " ", h("span", { class: "small muted" }, (link.relation || "").replaceAll("_", " "))),
        h(
          "div",
          { class: "match-preview-sides" },
          h(
            "div",
            { class: "match-side" },
            h("strong", {}, a.counterparty || a.filename || "Document"),
            h("div", { class: "small muted" }, [fmtValue(a.date), fmtValue(a.amount)].filter((x) => x !== "—").join(" · ")),
          ),
          h("div", { class: "match-vs" }, "VS"),
          h(
            "div",
            { class: "match-side" },
            h("strong", {}, b.counterparty || b.filename || "Bank"),
            h("div", { class: "small muted" }, [fmtValue(b.date), fmtValue(b.amount)].filter((x) => x !== "—").join(" · ")),
          ),
        ),
      );
    }),
  );
}

function renderDocStatuses(state) {
  return h(
    "ul",
    { class: "doc-status-list" },
    state.documents.map((doc) => {
      const n = doc.records.length;
      const failed = doc.status === "failed";
      const routes = {};
      for (const r of doc.records) routes[r.entry_route] = (routes[r.entry_route] || 0) + 1;
      let note = failed ? "Failed" : n ? `${n} record${n === 1 ? "" : "s"}` : "No records";
      if (!failed && routes.exception) note += ` · ${routes.exception} exception`;
      else if (!failed && routes.review) note += ` · ${routes.review} review`;
      return h(
        "li",
        {},
        h("span", { class: ["status-dot", failed ? "danger" : routes.exception ? "danger" : routes.review ? "warn" : "ok"] }),
        h(
          "button",
          {
            type: "button",
            class: "btn-link",
            onclick: () => {
              ctx.selection = { sourceId: doc.source_id, recordKey: null, fieldPath: null };
              go(ctx.batchId, "review", doc.source_id);
            },
          },
          doc.filename,
        ),
        h("span", { class: "spacer" }),
        h("span", { class: "muted small" }, note),
      );
    }),
  );
}
