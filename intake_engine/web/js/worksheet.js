// Worksheet (one row per entry) and the relationships panel (every link).

import { ctx, requireReviewer } from "./app.js";
import { add, badge, code, emptyNote, fmtValue, h, section } from "./dom.js";
import { describeFlag, featureLabel, fieldLabel, linkStatus } from "./glossary.js";
import { approvalButtons, recordTitle, reviewBadge, routeBadge, sendEvent } from "./documents.js";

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
  derived: "derived",
  human_corrected: "corrected",
  assumed: "declared",
  declared: "declared by reviewer",
  document_context: "from the document's header",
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
    { href: `#/b/${encodeURIComponent(ctx.batchId)}/documents/${encodeURIComponent(summary.source_id)}` },
    summary.filename || summary.source_id,
  );
}

export function renderWorksheet(main) {
  const s = ctx.state;
  const open = s.links.filter((l) => l.status === "proposed" || l.status === "ambiguous");
  add(main, 
    h(
      "div",
      { class: "ws-intro" },
      h("p", {}, "The worksheet is a provisional cash-basis review: one row per record, or one row per group of records a reviewer has confirmed describe the same money. A proposed link never hides or merges a row."),
      open.length
        ? h("p", { class: "warn-text" }, `${open.length} open link${open.length === 1 ? "" : "s"}: the marked rows may count the same money twice until each link is confirmed or rejected.`)
        : null,
    ),
    renderTable(s),
    renderRelationships(s),
  );
  if (s.recordless_sources.length || s.batch_flags.length) {
    main.append(
      section(
        "Not on the worksheet",
        s.recordless_sources.length
          ? h(
              "ul",
              { class: "plain-list" },
              s.recordless_sources.map((r) =>
                h("li", {}, documentLink({ source_id: r.source_id, filename: r.filename }), " — ", r.outcome === "failed" ? "processing failed" : "no records found", r.reason ? h("span", { class: "muted small" }, ` (${r.reason})`) : null),
              ),
            )
          : null,
        s.batch_flags.length
          ? h(
              "ul",
              { class: "flag-list" },
              s.batch_flags.map((f) => h("li", {}, badge(f.severity, f.severity === "blocking" ? "danger" : f.severity === "review" ? "warn" : "neutral"), " ", describeFlag(f.code) || f.code, " ", code(f.code), h("div", { class: "muted small" }, f.explanation))),
            )
          : null,
      ),
    );
  }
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
        row.possible_double_counting ? h("div", {}, badge("Possible double counting", "warn", "An open link joins this row to another row. Both rows stay until the link is decided.")) : null,
        members.map((m) => h("div", { class: "member" }, documentLink(m), h("span", { class: "muted small" }, ` · ${recordTitle(m)}`))),
      ),
      h("td", {}, fmtValue(row.entry_date), h("div", { class: "muted small" }, row.date_type)),
      h("td", {}, fmtValue(row.description || first.counterparty)),
      h("td", { class: "num" }, row.signed_amount == null ? h("span", { class: "muted", title: "No cash movement can be asserted from this row yet." }, "unresolved") : row.signed_amount, h("div", { class: "muted small" }, fmtValue(row.currency))),
      h("td", {}, row.transaction_kind, h("div", { class: "muted small" }, row.payment_state)),
      h("td", {}, routeBadge(row.route)),
      h("td", {}, reviewBadge(row.review_state), row.posting_eligible ? h("div", { class: "small ok-text" }, "posting eligible") : null),
      h(
        "td",
        {},
        links.length
          ? links.map((l) => h("div", {}, badge(linkStatus(l.status).label, LINK_TONE[l.status]), " ", h(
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
                "see link",
              )))
          : h("span", { class: "muted small" }, "none"),
      ),
      h(
        "td",
        {},
        row.flags.length
          ? h("details", {}, h("summary", { class: "small" }, `${row.flags.length} flag${row.flags.length === 1 ? "" : "s"}`), h("ul", { class: "plain-list small" }, row.flags.map((f) => h("li", {}, describeFlag(f) || f, " ", code(f)))))
          : h("span", { class: "muted small" }, "none"),
      ),
      h("td", {}, approvalButtons(row)),
    );
  });
  return section(
    "Worksheet",
    h(
      "div",
      { class: "table-scroll" },
      h(
        "table",
        { class: "table worksheet" },
        h("thead", {}, h("tr", {}, ["Records", "Date", "Description", "Amount", "Kind", "Route", "Review", "Links", "Flags", ""].map((t) => h("th", { scope: "col" }, t)))),
        h("tbody", {}, rows),
      ),
    ),
  );
}

function summaryBlock(title, summary) {
  if (!summary) return h("div", { class: "side" }, h("h5", {}, title), emptyNote("Record not found."));
  const dl = h("dl", { class: "kv kv-tight" });
  const add = (k, ...v) => dl.append(h("dt", {}, k), h("dd", {}, ...v));
  add("File", documentLink(summary));
  add("Record", recordTitle(summary));
  add(fieldLabel(summary.date_field), fmtValue(summary.date), originNote(summary.date_origin));
  add(fieldLabel(summary.amount_field), fmtValue(summary.amount), originNote(summary.amount_origin));
  add("Counterparty", fmtValue(summary.counterparty), originNote(summary.counterparty_origin));
  add("Currency", fmtValue(summary.currency), originNote(summary.currency_origin));
  return h("div", { class: "side" }, h("h5", {}, title), dl);
}

function renderRelationships(s) {
  const wrap = section("Relationships");
  if (!s.links.length) {
    wrap.append(emptyNote("The reconciler found no relationships between records in this batch."));
    return wrap;
  }
  const order = { proposed: 0, ambiguous: 1, confirmed: 2, rejected: 3 };
  const links = [...s.links].sort((a, b) => (order[a.status] ?? 9) - (order[b.status] ?? 9));
  for (const link of links) wrap.append(renderLink(link));
  return wrap;
}

function renderValue(value) {
  if (Array.isArray(value)) return value.length ? h("ul", { class: "plain-list" }, value.map((v) => h("li", {}, typeof v === "object" ? JSON.stringify(v) : String(v)))) : "—";
  if (value && typeof value === "object") return code(JSON.stringify(value));
  return fmtValue(value);
}

function renderLink(link) {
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
  const card = h(
    "article",
    { class: ["link", `link-${link.status}`], id: `link-${link.link_id}`, tabindex: "-1" },
    h(
      "header",
      { class: "link-head" },
      badge(status.label, LINK_TONE[link.status], status.text),
      h("strong", {}, link.relation.replaceAll("_", " ")),
      link.score != null ? h("span", { class: "muted small" }, `score ${link.score}`) : null,
      code(link.link_id),
      h("span", { class: "spacer" }),
      h(
        "div",
        { class: "btn-row" },
        link.status !== "confirmed" ? h("button", { class: "btn btn-small btn-primary", type: "button", onclick: decide("confirm") }, "Confirm link") : null,
        link.status !== "rejected" ? h("button", { class: "btn btn-small", type: "button", onclick: decide("reject") }, "Reject link") : null,
      ),
    ),
    h("p", { class: "small" }, status.text, link.status === "proposed" || link.status === "ambiguous" ? " Both rows stay on the worksheet and are marked as possible double counting." : ""),
    h("div", { class: "sides" }, summaryBlock("Document side", link.a_summary), summaryBlock("Bank side", link.b_summary)),
    link.explanation ? h("p", { class: "explanation" }, link.explanation) : null,
  );
  if (warnings.length || extra.some(([k]) => /warn/i.test(k))) {
    card.append(
      h(
        "div",
        { class: "warn-box" },
        h("strong", {}, "Warnings"),
        h(
          "ul",
          { class: "plain-list" },
          warnings.map(([k, v]) => h("li", {}, featureLabel(k), ": ", renderValue(v))),
          extra.filter(([k]) => /warn/i.test(k)).map(([k, v]) => h("li", {}, featureLabel(k), ": ", renderValue(v))),
        ),
      ),
    );
  }
  if (plain.length) {
    const dl = h("dl", { class: "kv features" });
    for (const [k, v] of plain) dl.append(h("dt", {}, featureLabel(k), " ", code(k)), h("dd", {}, renderValue(v)));
    card.append(h("h5", {}, "Matching features"), dl);
  }
  const others = extra.filter(([k]) => !/warn/i.test(k));
  if (others.length) {
    const dl = h("dl", { class: "kv kv-tight" });
    for (const [k, v] of others) dl.append(h("dt", {}, featureLabel(k), " ", code(k)), h("dd", {}, renderValue(v)));
    card.append(h("h5", {}, "Other details"), dl);
  }
  if (link.competing && link.competing.length) {
    card.append(
      h("h5", {}, "Competing candidates"),
      h(
        "ul",
        { class: "plain-list" },
        link.competing.map((c, i) => {
          const summary = link.competing_summaries[i];
          return h("li", {}, summary ? documentLink(summary) : c.record.record_id, summary ? ` · ${recordTitle(summary)} · ${fmtValue(summary.date)} · ${fmtValue(summary.amount)}` : "", c.score != null ? ` · score ${c.score}` : "", c.reason ? h("div", { class: "muted small" }, c.reason) : null);
        }),
      ),
    );
  }
  if (link.decisions.length) {
    card.append(
      h("h5", {}, "Decisions"),
      h("ul", { class: "plain-list small" }, link.decisions.map((d) => h("li", {}, `${d.decision} by ${d.actor} on ${new Date(d.at).toLocaleString()}`, d.reason ? ` — ${d.reason}` : ""))),
    );
  }
  card.append(h("p", { class: "muted small" }, "Policy ", code(`${link.policy_id} ${link.policy_version}`)));
  return card;
}
