// Reconcile & export: proposed matches, cash worksheet, downloads.

import * as api from "./api.js";
import { ctx, requireReviewer } from "./app.js";
import { badge, code, emptyNote, fmtValue, h, section } from "./dom.js";
import { describeFlag, featureLabel, fieldLabel, linkStatus } from "./glossary.js";
import { approvalButtons, recordTitle, reviewBadge, routeBadge, sendEvent } from "./documents.js";
import { batchStats, openLinks } from "./state.js";

const LINK_TONE = { proposed: "info", ambiguous: "warn", confirmed: "ok", rejected: "muted" };
const KNOWN_LINK_KEYS = new Set([
  "link_id",
  "relation",
  "a",
  "b",
  "status",
  "score",
  "features",
  "competing",
  "policy_id",
  "policy_version",
  "explanation",
  "a_summary",
  "b_summary",
  "competing_summaries",
  "expected_revisions",
  "decisions",
]);
const ORIGIN_NOTE = {
  derived: "derived — not a confirmed payment",
  human_corrected: "corrected",
  assumed: "declared",
  declared: "declared by reviewer",
  document_context: "from document header",
  unresolved: "unresolved",
};

function originNote(origin) {
  const note = ORIGIN_NOTE[origin];
  return note ? h("span", { class: "origin-note" }, ` (${note})`) : null;
}

function documentLink(summary) {
  if (!summary) return "—";
  return h(
    "a",
    { href: `#/b/${encodeURIComponent(ctx.batchId)}/review/${encodeURIComponent(summary.source_id)}` },
    summary.filename || summary.source_id,
  );
}

export function renderWorksheet(main) {
  const s = ctx.state;
  const stats = batchStats(s);
  const open = openLinks(s);

  main.append(
    h(
      "div",
      { class: "reconcile" },
      h(
        "div",
        { class: "reconcile-intro" },
        h(
          "div",
          {},
          h("h1", {}, "Reconcile & export"),
          h(
            "p",
            { class: "muted", style: { margin: 0 } },
            open.length
              ? `${open.length} proposed match${open.length === 1 ? "" : "es"} may double-count the same money until you decide.`
              : "Confirm the worksheet, then export structured records for your books.",
          ),
        ),
      ),
      renderExportBar(stats, open.length),
      open.length ? renderOpenLinks(open) : null,
      renderTable(s),
      s.links.some((l) => l.status === "confirmed" || l.status === "rejected") ? renderSettledLinks(s) : null,
      renderExtras(s),
    ),
  );
}

function renderExportBar(stats, openCount) {
  const unresolved = stats.unreviewed;
  return h(
    "div",
    { class: "export-bar" },
    h(
      "p",
      {},
      openCount
        ? `Exports include every row. ${openCount} open match${openCount === 1 ? "" : "es"} still block posting eligibility on linked rows.`
        : unresolved
          ? `Exports include every row. ${unresolved} worksheet row${unresolved === 1 ? "" : "s"} still unreviewed.`
          : "Exports include the full batch state (JSON) and the cash review worksheet (CSV).",
    ),
    h(
      "div",
      { class: "btn-row" },
      h("a", { class: "btn btn-primary", href: api.batchUrl(ctx.batchId, "/export.csv"), download: "" }, "Export CSV"),
      h("a", { class: "btn", href: api.batchUrl(ctx.batchId, "/export.json"), download: "" }, "Export JSON"),
    ),
  );
}

function renderOpenLinks(links) {
  return h(
    "section",
    { class: "section" },
    h("h3", { class: "section-title" }, "Matches to decide"),
    h("div", { class: "link-stack" }, links.map((link) => renderLink(link, true))),
  );
}

function renderSettledLinks(s) {
  const settled = s.links.filter((l) => l.status === "confirmed" || l.status === "rejected");
  if (!settled.length) return null;
  return h(
    "details",
    { class: "disclosure", style: { marginTop: "1rem" } },
    h("summary", {}, `Settled matches (${settled.length})`),
    h("div", { class: "disclosure-body link-stack" }, settled.map((link) => renderLink(link, false))),
  );
}

function renderExtras(s) {
  if (!s.recordless_sources.length && !s.batch_flags.length) return null;
  return section(
    "Not on the worksheet",
    s.recordless_sources.length
      ? h(
          "ul",
          { class: "plain-list" },
          s.recordless_sources.map((r) =>
            h(
              "li",
              {},
              documentLink({ source_id: r.source_id, filename: r.filename }),
              " — ",
              r.outcome === "failed" ? "processing failed" : "no records found",
              r.reason ? h("span", { class: "muted small" }, ` (${r.reason})`) : null,
            ),
          ),
        )
      : null,
    s.batch_flags.length
      ? h(
          "ul",
          { class: "flag-list" },
          s.batch_flags.map((f) =>
            h(
              "li",
              {},
              badge(f.severity, f.severity === "blocking" ? "danger" : f.severity === "review" ? "warn" : "neutral"),
              " ",
              describeFlag(f.code) || f.code,
              h("div", { class: "muted small" }, f.explanation),
            ),
          ),
        )
      : null,
  );
}

function renderTable(s) {
  if (!s.worksheet.length) return emptyNote("No worksheet rows: no records were extracted.");
  const linksById = Object.fromEntries(s.links.map((l) => [l.link_id, l]));
  const rows = s.worksheet.map((row) => {
    const members = row.members.filter(Boolean);
    const first = members[0] || {};
    const links = row.link_ids.map((id) => linksById[id]).filter(Boolean);
    return h(
      "tr",
      { class: [row.possible_double_counting && "row-double", row.review_state === "approved" && "row-approved"] },
      h(
        "td",
        {},
        row.possible_double_counting
          ? h("div", { style: { marginBottom: "0.25rem" } }, badge("Possible double counting", "warn"))
          : null,
        members.map((m) =>
          h("div", { class: "member" }, documentLink(m), h("span", { class: "muted small" }, ` · ${recordTitle(m)}`)),
        ),
      ),
      h("td", {}, fmtValue(row.entry_date), h("div", { class: "muted small" }, row.date_type)),
      h("td", {}, fmtValue(row.description || first.counterparty)),
      h(
        "td",
        { class: "num" },
        row.signed_amount == null
          ? h("span", { class: "muted", title: "No cash movement can be asserted yet." }, "unresolved")
          : row.signed_amount,
        h("div", { class: "muted small" }, fmtValue(row.currency)),
      ),
      h("td", {}, row.transaction_kind, h("div", { class: "muted small" }, row.payment_state)),
      h("td", {}, routeBadge(row.route)),
      h("td", {}, reviewBadge(row.review_state), row.posting_eligible ? h("div", { class: "small ok-text" }, "posting eligible") : null),
      h(
        "td",
        {},
        links.length
          ? links.map((l) =>
              h(
                "div",
                {},
                badge(linkStatus(l.status).label, LINK_TONE[l.status]),
                " ",
                h(
                  "button",
                  {
                    type: "button",
                    class: "btn-link small",
                    onclick: () => {
                      const target = document.getElementById(`link-${l.link_id}`);
                      if (target) {
                        target.scrollIntoView({ behavior: "smooth", block: "start" });
                        target.focus({ preventScroll: true });
                      }
                    },
                  },
                  "view",
                ),
              ),
            )
          : h("span", { class: "muted small" }, "—"),
      ),
      h("td", {}, approvalButtons(row)),
    );
  });
  return section(
    "Cash review worksheet",
    h(
      "p",
      { class: "muted small" },
      "One row per record, or per confirmed same-money group. Proposed links never hide a row.",
    ),
    h(
      "div",
      { class: "table-scroll" },
      h(
        "table",
        { class: "table worksheet" },
        h(
          "thead",
          {},
          h(
            "tr",
            {},
            ["Records", "Date", "Description", "Amount", "Kind", "Route", "Review", "Links", ""].map((t) =>
              h("th", { scope: "col" }, t),
            ),
          ),
        ),
        h("tbody", {}, rows),
      ),
    ),
  );
}

function summaryBlock(title, summary) {
  if (!summary) return h("div", { class: "side" }, h("h5", {}, title), emptyNote("Record not found."));
  const dl = h("dl", { class: "kv kv-tight" });
  const put = (k, ...v) => dl.append(h("dt", {}, k), h("dd", {}, ...v));
  put("File", documentLink(summary));
  put("Record", recordTitle(summary));
  put(fieldLabel(summary.date_field), fmtValue(summary.date), originNote(summary.date_origin));
  put(fieldLabel(summary.amount_field), fmtValue(summary.amount), originNote(summary.amount_origin));
  put("Counterparty", fmtValue(summary.counterparty), originNote(summary.counterparty_origin));
  put("Currency", fmtValue(summary.currency), originNote(summary.currency_origin));
  return h("div", { class: "side" }, h("h5", {}, title), dl);
}

function renderLink(link, emphasize) {
  const status = linkStatus(link.status);
  const features = Object.entries(link.features || {});
  const warnings = features.filter(([k]) => /warn/i.test(k));
  const plain = features.filter(([k]) => !/warn/i.test(k));
  const extra = Object.entries(link).filter(([k]) => !KNOWN_LINK_KEYS.has(k));
  const decide = (decision) => async () => {
    const actor = requireReviewer();
    if (!actor) return;
    await sendEvent({ type: "link_decision", actor, link_id: link.link_id, decision, expected_revisions: link.expected_revisions });
  };

  const a = link.a_summary || {};
  const b = link.b_summary || {};
  const sameAmount = a.amount != null && b.amount != null && String(a.amount).replace(/^-/, "") === String(b.amount).replace(/^-/, "");

  const card = h(
    "article",
    { class: ["link", `link-${link.status}`], id: `link-${link.link_id}`, tabindex: "-1" },
    h(
      "header",
      { class: "link-head" },
      badge(status.label, LINK_TONE[link.status], status.text),
      h("strong", {}, plainRelation(link.relation)),
      sameAmount ? badge("Matching amount", "ok") : null,
      h("span", { class: "spacer" }),
      h(
        "div",
        { class: "btn-row" },
        link.status !== "confirmed" ? h("button", { class: "btn btn-small btn-primary", type: "button", onclick: decide("confirm") }, "Confirm") : null,
        link.status !== "rejected" ? h("button", { class: "btn btn-small", type: "button", onclick: decide("reject") }, "Reject") : null,
      ),
    ),
    h(
      "p",
      { class: "explanation" },
      emphasize
        ? "These two records may describe the same payment. Confirming counts them once; rejecting keeps both as separate money."
        : status.text,
    ),
    link.explanation ? h("p", { class: "small muted" }, link.explanation) : null,
    h("div", { class: "sides" }, summaryBlock("Document", link.a_summary), summaryBlock("Bank", link.b_summary)),
  );

  const warnItems = [
    ...warnings.filter(([, v]) => v != null && v !== "" && !(Array.isArray(v) && !v.length)),
    ...extra.filter(([k, v]) => /warn/i.test(k) && v != null && v !== "" && !(Array.isArray(v) && !v.length)),
  ];
  if (warnItems.length) {
    card.append(
      h(
        "div",
        { class: "warn-box" },
        h("strong", {}, "Warnings"),
        h(
          "ul",
          { class: "plain-list" },
          warnItems.map(([k, v]) => h("li", {}, featureLabel(k), ": ", renderValue(v))),
        ),
      ),
    );
  }

  if (plain.length) {
    card.append(
      h(
        "details",
        { class: "disclosure" },
        h("summary", {}, "Matching details"),
        h("div", { class: "disclosure-body" }, featureList(plain)),
      ),
    );
  }

  if (link.competing && link.competing.length) {
    card.append(
      h("h5", {}, "Other candidates"),
      h(
        "ul",
        { class: "plain-list" },
        link.competing.map((c, i) => {
          const summary = link.competing_summaries[i];
          return h(
            "li",
            {},
            summary ? documentLink(summary) : c.record.record_id,
            summary ? ` · ${recordTitle(summary)} · ${fmtValue(summary.date)} · ${fmtValue(summary.amount)}` : "",
            c.reason ? h("div", { class: "muted small" }, c.reason) : null,
          );
        }),
      ),
    );
  }

  if (link.decisions.length) {
    card.append(
      h("h5", {}, "Decisions"),
      h(
        "ul",
        { class: "plain-list small" },
        link.decisions.map((d) =>
          h("li", {}, `${d.decision} by ${d.actor} on ${new Date(d.at).toLocaleString()}`, d.reason ? ` — ${d.reason}` : ""),
        ),
      ),
    );
  }
  return card;
}

function plainRelation(relation) {
  return String(relation || "match").replaceAll("_", " ");
}

function featureList(entries) {
  const dl = h("dl", { class: "kv features" });
  for (const [k, v] of entries) dl.append(h("dt", {}, featureLabel(k)), h("dd", {}, renderValue(v)));
  return dl;
}

function renderValue(value) {
  if (Array.isArray(value)) {
    return value.length
      ? h("ul", { class: "plain-list" }, value.map((v) => h("li", {}, typeof v === "object" ? JSON.stringify(v) : String(v))))
      : "—";
  }
  if (value && typeof value === "object") return code(JSON.stringify(value));
  return fmtValue(value);
}
