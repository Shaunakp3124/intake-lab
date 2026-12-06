// History: applied and rejected review events, plus batch setting changes.

import { ctx } from "./app.js";
import { badge, code, emptyNote, fmtTime, fmtValue, h, section } from "./dom.js";
import { fieldLabel } from "./glossary.js";
import { recordTitle } from "./documents.js";

const REJECTION = {
  stale_revision: "The record changed after the page was loaded, so this change would have overwritten a newer one.",
  duplicate_event: "This event was already applied.",
  unknown_target: "The record, entry or link no longer exists.",
  invalid: "The change is not valid for this field or state.",
};

function target(item) {
  if (item.event_type === "correction") {
    const t = item.target;
    const field = fieldLabel(item.field.split("/").pop());
    return h("span", {}, t ? `${t.filename} · ${recordTitle(t)} · ` : "", h("strong", {}, field));
  }
  if (item.event_type === "approval") {
    return h(
      "span",
      {},
      "Worksheet row ",
      code(item.entry_id),
      (item.target_records || []).filter(Boolean).map((t) => h("div", { class: "muted small" }, `${t.filename} · ${recordTitle(t)}`)),
    );
  }
  if (item.event_type === "link_decision") {
    return h(
      "span",
      {},
      "Link ",
      code(item.link_id),
      (item.target_records || []).filter(Boolean).map((t) => h("div", { class: "muted small" }, `${t.filename} · ${recordTitle(t)}`)),
    );
  }
  return code(item.event_type);
}

function change(item) {
  if (item.event_type === "correction") {
    const marked = /^\[marked (unreadable|absent)\]/.exec(item.reason || "");
    return h("span", {}, h("s", {}, fmtValue(item.before)), " → ", item.after == null ? h("em", {}, marked ? `marked ${marked[1]}` : "blank") : item.after);
  }
  if (item.event_type === "approval") return item.action.replaceAll("_", " ");
  if (item.event_type === "link_decision") return item.decision;
  return "—";
}

function revisions(item) {
  if (item.event_type === "correction") return `expected revision ${item.expected_revision}`;
  const list = item.expected_revisions || [];
  return list.map((r) => `${r.record.record_id}@${r.revision}`).join(", ");
}

function eventTable(items, rejected) {
  const head = ["When", "Who", "Action", "Target", "Before → after", "Reason"];
  if (rejected) head.push("Why not applied");
  return h(
    "div",
    { class: "table-scroll" },
    h(
      "table",
      { class: "table history" },
      h("thead", {}, h("tr", {}, head.map((t) => h("th", { scope: "col" }, t)))),
      h(
        "tbody",
        {},
        items.map((item) =>
          h(
            "tr",
            {},
            h("td", {}, fmtTime(item.at)),
            h("td", {}, item.actor),
            h("td", {}, badge(item.event_type.replaceAll("_", " "), rejected ? "danger" : "neutral")),
            h("td", {}, target(item)),
            h("td", {}, change(item)),
            h("td", {}, fmtValue(item.reason)),
            rejected
              ? h("td", {}, REJECTION[item.reason_code] || item.reason_code, item.detail ? h("div", { class: "muted small" }, item.detail) : null)
              : null,
          ),
        ),
      ),
    ),
  );
}

export function renderHistory(main) {
  const history = ctx.state.history;
  main.append(
    h(
      "div",
      { class: "reconcile" },
      h("h1", {}, "Audit history"),
      h("p", { class: "muted" }, "Every applied correction, approval and match decision — and every change the engine refused."),
      section("Applied events", history.applied.length ? eventTable([...history.applied].reverse(), false) : emptyNote("No review event has been applied yet.")),
      section("Rejected events", history.rejected.length ? eventTable([...history.rejected].reverse(), true) : emptyNote("No event has been rejected.")),
      section(
        "Batch settings",
        history.settings.length
          ? h(
              "ul",
              { class: "plain-list" },
              history.settings.map((e) =>
                h(
                  "li",
                  {},
                  `${fmtTime(e.at)} · ${e.actor} · declared currency ${fmtValue(e.before)} → ${fmtValue(e.after)}`,
                  h("div", { class: "muted small" }, e.effect),
                ),
              ),
            )
          : emptyNote("No batch setting was changed after processing."),
      ),
    ),
  );
}
