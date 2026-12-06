// Reconcile & export: proposed matches as financial decisions, then worksheet.

import * as api from "./api.js";
import { ctx, go, goBackToReview, requireReviewer, toast } from "./app.js";
import { badge, code, emptyNote, fmtValue, h, section } from "./dom.js";
import { describeFlag, fieldLabel, linkStatus } from "./glossary.js";
import {
  matchCautions,
  matchEvidence,
  merchantHeadline,
  roleLabel,
  warningCodesFromFeatures,
} from "./messages.js";
import { approvalButtons, recordTitle, reviewBadge, routeBadge, sendEvent } from "./documents.js";
import { batchStats, linkById, linkConfirmBlocked, openLinks, rowsForLink } from "./state.js";

const LINK_TONE = { proposed: "info", ambiguous: "warn", confirmed: "ok", rejected: "muted" };

function documentLink(summary) {
  if (!summary) return "—";
  return h(
    "a",
    {
      href: `#/b/${encodeURIComponent(ctx.batchId)}/review/${encodeURIComponent(summary.source_id)}`,
      onclick: (event) => {
        event.preventDefault();
        ctx.selection.sourceId = summary.source_id;
        ctx.selection.recordKey = summary.key || null;
        go(ctx.batchId, "review", summary.source_id);
      },
    },
    summary.filename || summary.source_id,
  );
}

export function renderWorksheet(main) {
  const s = ctx.state;
  const stats = batchStats(s);
  const open = openLinks(s);
  const focusId = ctx.selection.focusLinkId;
  const focus = focusId ? linkById(s, focusId) : null;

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
              ? `${open.length} payment match${open.length === 1 ? "" : "es"} ${open.length === 1 ? "needs" : "need"} a decision before linked rows can be approved.`
              : "No open matches. Review the worksheet and export when ready.",
          ),
        ),
      ),
      renderExportBar(stats, open.length),
      ctx.selection.returnTo ? renderReturnBanner() : null,
      focus
        ? h(
            "section",
            { class: "section" },
            h(
              "h3",
              { class: "section-title" },
              focus.status === "proposed" || focus.status === "ambiguous" ? "Match to decide" : "Decision saved",
            ),
            renderDecisionCard(focus, true),
          )
        : null,
      open.length
        ? h(
            "section",
            { class: "section" },
            h("h3", { class: "section-title" }, focus ? "Other open matches" : "Matches to decide"),
            h(
              "div",
              { class: "link-stack" },
              open
                .filter((l) => !focus || l.link_id !== focus.link_id)
                .map((link) => renderDecisionCard(link, false)),
            ),
          )
        : null,
      !open.length ? h("div", { class: "empty-state" }, h("strong", {}, "All matches decided"), h("span", {}, "You can approve eligible worksheet rows and export.")) : null,
      renderTable(s),
      renderSettledLinks(s),
      renderExtras(s),
    ),
  );

  if (focusId) {
    requestAnimationFrame(() => {
      const el = document.getElementById(`link-${focusId}`);
      if (el) {
        el.scrollIntoView({ behavior: "smooth", block: "start" });
        el.classList.add("link-focus");
      }
    });
  }
}

function renderReturnBanner() {
  const ret = ctx.selection.returnTo;
  return h(
    "div",
    { class: "return-banner" },
    h("span", {}, "Finish this match, then continue reviewing the record you started from."),
    h(
      "button",
      {
        class: "btn btn-small",
        type: "button",
        onclick: () => goBackToReview(),
      },
      ret?.sourceId ? "Back to record" : "Back to review",
    ),
  );
}

function renderExportBar(stats, openCount) {
  const unresolved = stats.unreviewed;
  return h(
    "div",
    { class: ["export-bar", openCount && "export-bar-secondary"] },
    h(
      "p",
      {},
      openCount
        ? `Exports always include every row. ${openCount} open match${openCount === 1 ? "" : "es"} still ${openCount === 1 ? "blocks" : "block"} approval on linked rows.`
        : unresolved
          ? `Exports include every row. ${unresolved} worksheet row${unresolved === 1 ? "" : "s"} still unreviewed.`
          : "Exports include full batch JSON and the cash review CSV.",
    ),
    h(
      "div",
      { class: "btn-row" },
      h("a", { class: ["btn", !openCount && "btn-primary"], href: api.batchUrl(ctx.batchId, "/export.csv"), download: "" }, "Export CSV"),
      h("a", { class: "btn", href: api.batchUrl(ctx.batchId, "/export.json"), download: "" }, "Export JSON"),
    ),
  );
}

function renderDecisionCard(link, featured) {
  const a = link.a_summary || {};
  const b = link.b_summary || {};
  const evidence = matchEvidence(link);
  const cautions = matchCautions(link);
  const merchant = merchantHeadline(link);
  const status = linkStatus(link.status);
  const confirmBlock = linkConfirmBlocked(ctx.state, link);
  const open = link.status === "proposed" || link.status === "ambiguous";

  const decide = (decision) => async () => {
    if (decision === "confirm" && confirmBlock) {
      toast(confirmBlock.reason + " " + confirmBlock.action, "warn");
      return;
    }
    const actor = requireReviewer();
    if (!actor) return;
    await sendEvent({
      type: "link_decision",
      actor,
      link_id: link.link_id,
      decision,
      expected_revisions: link.expected_revisions,
    });
  };

  return h(
    "article",
    {
      class: ["decision-card", `link-${link.status}`, featured && "decision-featured"],
      id: `link-${link.link_id}`,
      tabindex: "-1",
    },
    h(
      "header",
      { class: "decision-head" },
      h("div", {}, badge(status.label, LINK_TONE[link.status]), link.status === "ambiguous" ? badge("Multiple candidates", "warn") : null),
      h("h2", { class: "decision-merchant" }, merchant),
      h(
        "p",
        { class: "decision-question" },
        open
          ? "Do these records represent the same payment?"
          : link.status === "confirmed"
            ? "Confirmed as the same payment."
            : "Kept as unrelated records.",
      ),
    ),
    h(
      "div",
      { class: "decision-sides" },
      summaryCard(a, link.features, "left"),
      h("div", { class: "decision-vs", "aria-hidden": "true" }, "or"),
      summaryCard(b, link.features, "right"),
    ),
    h(
      "div",
      { class: "decision-columns" },
      h(
        "div",
        { class: "decision-col" },
        h("h3", {}, "Why this was proposed"),
        evidence.length
          ? h("ul", { class: "decision-list" }, evidence.map((t) => h("li", {}, t)))
          : h("p", { class: "muted small" }, "Amount and supporting details lined up."),
      ),
      h(
        "div",
        { class: ["decision-col", cautions.length && "decision-col-caution"] },
        h("h3", {}, "Review carefully"),
        cautions.length
          ? h("ul", { class: "decision-list" }, cautions.map((t) => h("li", {}, t)))
          : h("p", { class: "muted small" }, "No special cautions beyond a normal human check."),
      ),
    ),
    confirmBlock && open ? renderConfirmBlocker(link, confirmBlock) : null,
    open
      ? h(
          "div",
          { class: "decision-consequences" },
          h(
            "p",
            {},
            h("strong", {}, "Confirm match:"),
            " Treat them as one payment. Linked rows can then be approved without double-counting.",
          ),
          h(
            "p",
            {},
            h("strong", {}, "Keep separate:"),
            a.record_type === "invoice" || link.features?.document_role === "obligation"
              ? " Do not treat the bank line as payment of this invoice. The invoice obligation and the bank outflow stay unrelated — this does not create two cash payments."
              : " Do not link them. Each record stays on its own; this does not invent additional cash movements.",
          ),
        )
      : null,
    h(
      "div",
      { class: "decision-actions" },
      open
        ? h(
            "button",
            {
              class: "btn btn-primary",
              type: "button",
              disabled: Boolean(confirmBlock),
              title: confirmBlock ? `${confirmBlock.reason} ${confirmBlock.action}` : "",
              onclick: decide("confirm"),
            },
            "Confirm match",
          )
        : null,
      open
        ? h("button", { class: "btn", type: "button", onclick: decide("reject") }, "Keep separate")
        : null,
      open
        ? h(
            "button",
            {
              class: "btn btn-ghost",
              type: "button",
              onclick: () => {
                ctx.selection.focusLinkId = null;
                go(ctx.batchId, "reconcile");
              },
            },
            "Leave unresolved",
          )
        : null,
      open && ctx.selection.returnTo
        ? h("button", { class: "btn btn-secondary", type: "button", onclick: () => goBackToReview() }, "Back to record")
        : null,
    ),
    confirmBlock && open
      ? h("p", { class: "action-unavailable muted small" }, confirmBlock.reason, " ", confirmBlock.action)
      : null,
    !open ? renderSettledNextSteps(link) : null,
    h(
      "details",
      { class: "disclosure technical-disclosure" },
      h("summary", {}, "Technical details"),
      h(
        "div",
        { class: "disclosure-body" },
        link.explanation ? h("p", { class: "small muted" }, link.explanation) : null,
        featureTable(link),
        link.competing?.length ? competingBlock(link) : null,
        link.decisions?.length
          ? h(
              "ul",
              { class: "plain-list small" },
              link.decisions.map((d) =>
                h("li", {}, `${d.decision} by ${d.actor} on ${new Date(d.at).toLocaleString()}`),
              ),
            )
          : null,
        h("p", { class: "muted small" }, "Policy ", code(`${link.policy_id} ${link.policy_version}`), " · ", code(link.link_id)),
      ),
    ),
  );
}

function renderConfirmBlocker(link, block) {
  const rejectedRows = block.rows || [];
  return h(
    "div",
    { class: "blocker-card decision-blocker", role: "region", "aria-label": "Confirm match unavailable" },
    h("div", { class: "blocker-kicker" }, "Confirm match unavailable"),
    h("div", { class: "blocker-title" }, block.reason),
    h("p", { class: "blocker-body" }, block.action),
    h(
      "div",
      { class: "btn-row", style: { marginTop: "0.5rem" } },
      rejectedRows.map((row) => {
        const member = row.members?.[0];
        return h(
          "button",
          {
            class: "btn btn-small btn-secondary",
            type: "button",
            onclick: async () => {
              const actor = requireReviewer();
              if (!actor) return;
              await sendEvent({
                type: "approval",
                actor,
                entry_id: row.entry_id,
                action: "withdraw",
                expected_revisions: row.revisions,
              });
            },
          },
          member ? `Reopen ${member.counterparty || member.filename || "record"}` : "Reopen rejected record",
        );
      }),
      rejectedRows[0]?.members?.[0]?.source_id
        ? h(
            "button",
            {
              class: "btn btn-small",
              type: "button",
              onclick: () => {
                const m = rejectedRows[0].members[0];
                ctx.selection = {
                  ...ctx.selection,
                  sourceId: m.source_id,
                  recordKey: m.key || null,
                  fieldPath: null,
                  focusLinkId: link.link_id,
                  returnTo: ctx.selection.returnTo || {
                    sourceId: ctx.selection.sourceId,
                    recordKey: ctx.selection.recordKey,
                  },
                };
                go(ctx.batchId, "review", m.source_id);
              },
            },
            "Open rejected record",
          )
        : null,
    ),
  );
}

function renderSettledNextSteps(link) {
  const rows = rowsForLink(ctx.state, link).filter((r) => r.review_state !== "approved" && r.review_state !== "rejected");
  return h(
    "div",
    { class: "next-steps" },
    h(
      "p",
      {},
      link.status === "confirmed"
        ? "Match confirmed — linked rows can be approved without double-counting."
        : "Kept separate — each record stays on its own for approval.",
    ),
    h(
      "div",
      { class: "btn-row" },
      ctx.selection.returnTo
        ? h("button", { class: "btn btn-primary", type: "button", onclick: () => goBackToReview() }, "Back to record")
        : null,
      rows[0]?.members?.[0]?.source_id
        ? h(
            "button",
            {
              class: "btn",
              type: "button",
              onclick: () => {
                const m = rows[0].members[0];
                ctx.selection.sourceId = m.source_id;
                ctx.selection.recordKey = m.key || null;
                go(ctx.batchId, "review", m.source_id);
              },
            },
            "Review linked records",
          )
        : h("button", { class: "btn", type: "button", onclick: () => go(ctx.batchId, "review") }, "Go to review"),
    ),
  );
}

function summaryCard(summary, features, side) {
  if (!summary) {
    return h("div", { class: "compare-card" }, emptyNote("Record not found."));
  }
  const role = roleLabel(summary, features);
  const amountLabel =
    summary.amount_field === "amount_due"
      ? "Amount due"
      : summary.amount_field === "amount_paid"
        ? "Amount paid"
        : summary.record_type === "bank_line"
          ? "Bank amount"
          : fieldLabel(summary.amount_field || "amount");
  return h(
    "div",
    { class: ["compare-card", `compare-${side}`, summary.record_type === "invoice" && "compare-obligation", summary.record_type === "bank_line" && "compare-bank"] },
    h("div", { class: "compare-role" }, role),
    h("div", { class: "compare-amount" }, fmtValue(summary.amount), summary.currency ? h("span", { class: "compare-ccy" }, summary.currency) : null),
    h("div", { class: "compare-merchant" }, fmtValue(summary.counterparty)),
    h(
      "dl",
      { class: "compare-meta" },
      h("dt", {}, fieldLabel(summary.date_field || "date")),
      h("dd", {}, fmtValue(summary.date)),
      h("dt", {}, amountLabel),
      h("dd", {}, fmtValue(summary.amount)),
      originNote(summary.amount_origin) ? h("dt", {}, "") : null,
      originNote(summary.amount_origin) ? h("dd", { class: "muted small" }, originNote(summary.amount_origin)) : null,
    ),
    h("div", { class: "compare-file" }, documentLink(summary), h("span", { class: "muted small" }, ` · ${recordTitle(summary)}`)),
  );
}

function originNote(origin) {
  if (origin === "derived") return "Derived — not a confirmed cash payment";
  if (origin === "assumed" || origin === "declared") return "Declared by reviewer";
  if (origin === "human_corrected") return "Corrected";
  return null;
}

function featureTable(link) {
  const f = link.features || {};
  const rows = Object.entries(f).filter(([k]) => k !== "warnings");
  const warns = warningCodesFromFeatures(f);
  const dl = h("dl", { class: "kv features" });
  for (const [k, v] of rows) {
    dl.append(h("dt", {}, k.replaceAll("_", " ")), h("dd", {}, fmtValue(v)));
  }
  if (warns.length) {
    dl.append(h("dt", {}, "warning codes"), h("dd", {}, warns.join(", ")));
  }
  return dl;
}

function competingBlock(link) {
  return h(
    "div",
    {},
    h("h5", {}, "Other candidates"),
    h(
      "ul",
      { class: "plain-list" },
      link.competing.map((c, i) => {
        const summary = link.competing_summaries?.[i];
        return h(
          "li",
          {},
          summary ? documentLink(summary) : c.record?.record_id,
          summary ? ` · ${fmtValue(summary.date)} · ${fmtValue(summary.amount)}` : "",
          c.reason ? h("div", { class: "muted small" }, c.reason) : null,
        );
      }),
    ),
  );
}

function renderSettledLinks(s) {
  const settled = s.links.filter((l) => l.status === "confirmed" || l.status === "rejected");
  if (!settled.length) return null;
  return h(
    "details",
    { class: "disclosure", style: { marginTop: "1rem" } },
    h("summary", {}, `Settled matches (${settled.length})`),
    h(
      "div",
      { class: "disclosure-body link-stack" },
      settled.map((link) =>
        h(
          "div",
          { class: "settled-row" },
          badge(linkStatus(link.status).label, LINK_TONE[link.status]),
          " ",
          h("strong", {}, merchantHeadline(link)),
          h("span", { class: "muted small" }, ` · ${(link.a_summary && link.a_summary.amount) || "—"} / ${(link.b_summary && link.b_summary.amount) || "—"}`),
        ),
      ),
    ),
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
              f.explanation
                ? h(
                    "div",
                    { class: "muted small" },
                    String(f.explanation)
                      .replace(/\bLink\s+lk-[a-f0-9]+\s*\([^)]*\)\s*:\s*.+$/gim, "Open match pending a decision.")
                      .replace(/\bOpen match pending a decision\.?\s+and\s+\S+/gi, "Open match pending a decision.")
                      .replace(/\bSource\s+b-[a-z0-9-]+\b/gi, "A source file")
                      .replace(/\bb-[a-z0-9-]+\/[a-z0-9-]+\/r\d+\b/gi, "a linked record")
                      .replace(/\blk-[a-f0-9]+\b/gi, "this match")
                      .replace(/\s{2,}/g, " ")
                      .trim(),
                  )
                : null,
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
    const open = links.filter((l) => l.status === "proposed" || l.status === "ambiguous");
    return h(
      "tr",
      { class: [row.possible_double_counting && "row-double", row.review_state === "approved" && "row-approved"] },
      h(
        "td",
        {},
        open.length ? h("div", { style: { marginBottom: "0.25rem" } }, badge("Match to decide", "warn")) : null,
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
        open.length
          ? h(
              "button",
              {
                type: "button",
                class: "btn btn-small btn-secondary",
                onclick: () => {
                  ctx.selection.focusLinkId = open[0].link_id;
                  go(ctx.batchId, "reconcile", open[0].link_id);
                },
              },
              "Review match",
            )
          : h("span", { class: "muted small" }, "—"),
      ),
      h("td", {}, approvalButtons(row, members[0] ? { key: members[0].key, record_id: members[0].record_id, ref: members[0].ref } : null)),
    );
  });
  return section(
    "Cash review worksheet",
    h("p", { class: "muted small" }, "One row per record, or per confirmed same-money group. Proposed matches never hide a row."),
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
            ["Records", "Date", "Description", "Amount", "Kind", "Route", "Review", "Match", ""].map((t) =>
              h("th", { scope: "col" }, t),
            ),
          ),
        ),
        h("tbody", {}, rows),
      ),
    ),
  );
}
