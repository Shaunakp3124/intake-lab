// Application shell: routing, header, intake, processing progress.

import * as api from "./api.js";
import { badge, clear, code, emptyNote, fmtBytes, fmtTime, h, storageGet, storageSet } from "./dom.js";
import { describeError } from "./glossary.js";
import { renderDocuments } from "./documents.js";
import { renderHistory } from "./history.js";
import { renderOverview } from "./overview.js";
import { batchStats, fileKind, openLinks } from "./state.js";
import { renderWorksheet } from "./worksheet.js";

export const ctx = {
  config: null,
  batchId: null,
  tab: "overview",
  state: null,
  selection: {
    sourceId: null,
    recordKey: null,
    fieldPath: null,
    focusLinkId: null,
    returnTo: null, // { sourceId, recordKey } after resolving a match from review
  },
  pollTimer: null,
  viewMode: null,
};

const root = document.getElementById("app");
const toastBox = document.getElementById("toasts");
const TABS = ["overview", "review", "reconcile", "history"];

// --------------------------------------------------------------------------- utilities

export function toast(message, tone = "info") {
  const item = h("div", { class: ["toast", `tone-${tone}`], role: "status" }, message);
  toastBox.append(item);
  setTimeout(() => item.remove(), tone === "danger" ? 9000 : 5000);
}

export function reviewerName() {
  return storageGet("intake.reviewer", "").trim();
}

export function requireReviewer() {
  const name = reviewerName();
  if (!name) {
    toast("Enter your name in the Reviewer box before taking review actions.", "warn");
    const input = document.getElementById("reviewer-input");
    if (input) input.focus();
    return null;
  }
  return name;
}

export async function reloadState() {
  if (!ctx.batchId) return;
  ctx.state = await api.get(api.batchUrl(ctx.batchId, "/state"));
  await refreshConfig();
  render();
}

async function refreshConfig() {
  try {
    ctx.config = await api.get("/api/config");
  } catch (error) {
    toast(`Could not load configuration: ${error.message}`, "danger");
  }
}

// --------------------------------------------------------------------------- routing

function parseHash() {
  const parts = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean).map(decodeURIComponent);
  if (parts[0] === "b" && parts[1]) {
    let tab = parts[2] || "overview";
    // Back-compat with previous routes
    if (tab === "documents") tab = "review";
    if (tab === "worksheet") tab = "reconcile";
    const focus = parts[3] || null;
    return {
      batchId: parts[1],
      tab,
      sourceId: tab === "review" ? focus : null,
      linkId: tab === "reconcile" ? focus : null,
    };
  }
  return { batchId: null, tab: null, sourceId: null, linkId: null };
}

export function go(batchId, tab = "overview", focusId = null) {
  const parts = ["#", "b", encodeURIComponent(batchId), tab];
  if (focusId) parts.push(encodeURIComponent(focusId));
  location.hash = parts.join("/");
}

/** Open a specific proposed match, optionally remembering where to return. */
export function goToMatch(linkId, returnTo = null) {
  if (returnTo) ctx.selection.returnTo = returnTo;
  ctx.selection.focusLinkId = linkId;
  go(ctx.batchId, "reconcile", linkId);
}

export function goBackToReview() {
  const ret = ctx.selection.returnTo;
  ctx.selection.focusLinkId = null;
  if (ret?.sourceId) {
    ctx.selection.sourceId = ret.sourceId;
    ctx.selection.recordKey = ret.recordKey || null;
    go(ctx.batchId, "review", ret.sourceId);
    return;
  }
  go(ctx.batchId, "review");
}

async function onRoute() {
  clearTimeout(ctx.pollTimer);
  const route = parseHash();
  if (!route.batchId) {
    ctx.batchId = null;
    ctx.state = null;
    await refreshConfig();
    render();
    return;
  }
  const changed = route.batchId !== ctx.batchId;
  ctx.batchId = route.batchId;
  ctx.tab = TABS.includes(route.tab) ? route.tab : "overview";
  if (route.sourceId) ctx.selection.sourceId = route.sourceId;
  ctx.selection.focusLinkId = route.linkId || null;
  if (changed) {
    ctx.state = null;
    ctx.selection = {
      sourceId: route.sourceId,
      recordKey: null,
      fieldPath: null,
      focusLinkId: route.linkId || null,
      returnTo: null,
    };
  }
  try {
    if (changed || !ctx.state) await loadBatch();
    else render();
  } catch (error) {
    ctx.state = null;
    render();
    toast(error.message, "danger");
  }
}

async function loadBatch() {
  const status = await api.get(api.batchUrl(ctx.batchId, "/status"));
  if (status.status === "queued" || status.status === "processing") {
    renderProgress(status);
    ctx.pollTimer = setTimeout(() => loadBatch().catch((e) => toast(e.message, "danger")), 1000);
    return;
  }
  await reloadState();
}

// --------------------------------------------------------------------------- header

function spendText(spend) {
  if (!spend || !spend.readable) return null;
  const total = Number(spend.total_usd);
  const cap = Number(spend.cap_usd);
  if (Number.isFinite(total) && Number.isFinite(cap)) {
    return `Spend $${total.toFixed(2)} / $${cap.toFixed(2)}`;
  }
  return `Spend $${spend.total_usd} of $${spend.cap_usd}`;
}

function brandLink() {
  return h(
    "a",
    { class: "brand", href: "#/", "aria-label": "Intake home" },
    h("span", { class: "brand-mark", "aria-hidden": "true" }),
    "Intake",
  );
}

function renderHeader() {
  const config = ctx.config || {};
  const meta = ctx.state && ctx.state.batch;
  const reviewer = h("input", {
    id: "reviewer-input",
    class: "input input-small",
    type: "text",
    placeholder: "Your name",
    value: reviewerName(),
    maxlength: "80",
    "aria-label": "Reviewer name",
    oninput: (event) => storageSet("intake.reviewer", event.target.value),
  });
  const spend = spendText(config.spend);
  const right = h(
    "div",
    { class: "header-right" },
    h("label", { class: "reviewer" }, h("span", { class: "muted small" }, "Reviewer"), reviewer),
    spend ? h("span", { class: "header-meta", title: "Cumulative live spend against the configured cap." }, spend) : null,
  );
  const left = h(
    "div",
    { class: "header-left" },
    brandLink(),
    meta ? h("span", { class: "header-sep", "aria-hidden": "true" }, "/") : null,
    meta ? h("span", { class: "batch-name", title: meta.batch_id }, meta.name) : null,
  );

  const details = [];
  if (meta) {
    details.push(badge(meta.mode === "replay" ? "Replay" : "Live", meta.mode === "replay" ? "demo" : "neutral"));
    if (meta.declared_currency) {
      details.push(h("span", { class: "header-meta" }, `Currency ${meta.declared_currency.code}`));
    }
    if (ctx.state && ctx.state.ready) {
      details.push(
        h("button", { class: "btn btn-small btn-ghost", type: "button", onclick: openSettings }, "Settings"),
      );
    }
  }

  const header = h(
    "header",
    { class: "app-header" },
    h("div", { class: "header-row" }, left, details.length ? h("div", { class: "header-details" }, ...details) : null, right),
  );

  const banners = [];
  if (meta && meta.synthetic_demo && meta.mode === "replay") {
    banners.push(
      h("div", { class: "banner banner-demo", role: "note" }, "Synthetic demonstration — recorded model responses, no live inference"),
    );
  } else if (meta && meta.synthetic_demo) {
    banners.push(h("div", { class: "banner banner-demo", role: "note" }, "Synthetic documents — live recording run"));
  }
  if (meta && meta.declared_currency) {
    const d = meta.declared_currency;
    banners.push(
      h(
        "div",
        { class: "banner banner-assumption", role: "note" },
        `Declared currency ${d.code} (by ${d.declared_by}). Applied only where no currency is printed.`,
      ),
    );
  }
  return [header, ...banners];
}

function renderTabs() {
  const stats = ctx.state ? batchStats(ctx.state) : null;
  const open = ctx.state ? openLinks(ctx.state).length : 0;
  const tabs = [
    ["overview", "Overview", null],
    ["review", "Review", stats && stats.attention ? String(stats.attention) : null, stats && stats.attention > 0],
    ["reconcile", "Reconcile", open ? String(open) : null, open > 0],
    ["history", "History", null],
  ];
  return h(
    "nav",
    { class: "tabs", "aria-label": "Batch stages" },
    tabs.map(([id, label, count, attention]) =>
      h(
        "a",
        {
          class: ["tab", ctx.tab === id && "tab-active"],
          href: `#/b/${encodeURIComponent(ctx.batchId)}/${id}`,
          "aria-current": ctx.tab === id ? "page" : null,
        },
        label,
        count ? h("span", { class: ["tab-count", attention && "attention"] }, count) : null,
      ),
    ),
  );
}

// --------------------------------------------------------------------------- settings dialog

function openSettings() {
  const s = ctx.state.settings;
  const dialog = h("dialog", { class: "dialog", "aria-labelledby": "settings-title" });
  const currency = h("input", {
    class: "input",
    id: "settings-currency",
    type: "text",
    maxlength: "3",
    placeholder: "e.g. USD",
    value: (s.declared_currency && s.declared_currency.code) || "",
    disabled: s.locked,
  });
  const message = h("p", { class: "small", role: "alert" });
  const save = async () => {
    const name = requireReviewer();
    if (!name) return;
    try {
      await api.postJson(api.batchUrl(ctx.batchId, "/settings"), { currency: currency.value.trim() || null, declared_by: name }, "PUT");
      dialog.close();
      toast("Batch currency updated. Verification re-ran from stored extractions — no model call.", "ok");
      await reloadState();
    } catch (error) {
      message.textContent = error.message;
    }
  };
  append(dialog, [
    h("h2", { id: "settings-title" }, "Batch settings"),
    h(
      "p",
      { class: "muted small" },
      "Declared currency is your statement of the batch currency. It applies only where the document prints none, and never overrides a printed currency.",
    ),
    h("label", { class: "field-label", for: "settings-currency" }, "Declared currency (ISO code)"),
    currency,
    s.locked ? h("p", { class: "lock-note" }, "Locked: ", s.lock_reason) : null,
    message,
    h(
      "div",
      { class: "dialog-actions" },
      h("button", { class: "btn", type: "button", onclick: () => dialog.close() }, "Close"),
      s.locked ? null : h("button", { class: "btn btn-primary", type: "button", onclick: save }, "Save and re-verify"),
    ),
  ]);
  dialog.addEventListener("close", () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
}

function append(el, children) {
  for (const child of children) if (child) el.append(child);
}

// --------------------------------------------------------------------------- start page

let chosen = [];

function renderStart() {
  const config = ctx.config || {};
  const limits = config.limits || {};
  const main = h("main", { class: "start" });

  const fileInput = h("input", {
    type: "file",
    multiple: true,
    id: "file-input",
    class: "visually-hidden",
    accept: ".pdf,.png,.jpg,.jpeg,.webp,.tif,.tiff,.txt,.text,.md,.eml",
    onchange: (event) => {
      addFiles(event.target.files);
      event.target.value = "";
    },
  });
  const list = h("ul", { class: "file-list", "aria-label": "Selected files" });
  const name = h("input", { class: "input", type: "text", id: "batch-name", placeholder: "e.g. March client receipts", maxlength: "120" });
  const currency = h("input", { class: "input", type: "text", id: "batch-currency", placeholder: "USD", maxlength: "3" });
  const submit = h("button", { class: "btn btn-primary", type: "button", disabled: true }, "Process batch");

  function renderList() {
    clear(list);
    chosen.forEach((file, index) => {
      const kind = fileKind(file.name);
      list.append(
        h(
          "li",
          { class: "file-chip" },
          h("span", { class: ["file-type", kind.toLowerCase()] }, kind),
          h(
            "div",
            { class: "file-meta" },
            h("span", { class: "file-name" }, file.name),
            h("span", { class: "muted small" }, fmtBytes(file.size)),
          ),
          h(
            "button",
            {
              class: "btn btn-small btn-ghost",
              type: "button",
              "aria-label": `Remove ${file.name}`,
              onclick: () => {
                chosen.splice(index, 1);
                renderList();
              },
            },
            "Remove",
          ),
        ),
      );
    });
    submit.disabled = !chosen.length || !config.live_available;
    submit.textContent = chosen.length ? `Process ${chosen.length} file${chosen.length === 1 ? "" : "s"}` : "Process batch";
  }

  function addFiles(files) {
    for (const file of files) chosen.push(file);
    renderList();
  }

  const drop = h(
    "div",
    {
      class: "dropzone",
      tabindex: "0",
      role: "button",
      "aria-label": "Add files: drop them here or press Enter to choose",
      onclick: () => fileInput.click(),
      onkeydown: (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          fileInput.click();
        }
      },
      ondragover: (event) => {
        event.preventDefault();
        drop.classList.add("dropzone-over");
      },
      ondragleave: () => drop.classList.remove("dropzone-over"),
      ondrop: (event) => {
        event.preventDefault();
        drop.classList.remove("dropzone-over");
        addFiles(event.dataTransfer.files);
      },
    },
    h("div", { class: "dropzone-icon", "aria-hidden": "true" }, "↑"),
    h("strong", {}, "Drop receipts, invoices and statements"),
    h("span", { class: "muted" }, "PDF, images, text or email (.eml). Related documents belong in one batch."),
    h("span", { class: "muted small" }, `Up to ${limits.max_files ?? "?"} files · ${fmtBytes(limits.max_file_bytes)} · ${limits.max_pages ?? "?"} pages each`),
  );

  submit.addEventListener("click", async () => {
    const declaredCurrency = currency.value.trim();
    const reviewer = reviewerName();
    if (declaredCurrency && !reviewer) {
      requireReviewer();
      return;
    }
    const form = new FormData();
    chosen.forEach((file) => form.append("files", file, file.name));
    if (name.value.trim()) form.append("name", name.value.trim());
    if (declaredCurrency) {
      form.append("currency", declaredCurrency);
      form.append("declared_by", reviewer);
    }
    submit.disabled = true;
    try {
      const result = await api.upload(form);
      chosen = [];
      go(result.batch_id, "overview");
    } catch (error) {
      toast(error.message, "danger");
      submit.disabled = false;
    }
  });

  const uploadPanel = h(
    "section",
    { class: "panel" },
    h("h2", {}, "New batch"),
    h("p", { class: "panel-lead" }, "Upload related documents together so payments can be matched across receipts, invoices and bank lines."),
    config.live_available ? null : h("p", { class: "lock-note" }, config.live_unavailable_reason || "Live processing is unavailable."),
    drop,
    fileInput,
    list,
    h(
      "div",
      { class: "form-grid" },
      h("div", {}, h("label", { class: "field-label", for: "batch-name" }, "Batch name"), name),
      h(
        "div",
        {},
        h("label", { class: "field-label", for: "batch-currency" }, "Declared currency"),
        currency,
        h("p", { class: "muted small", style: { margin: "0.35rem 0 0" } }, "Optional. Used only when a document prints none."),
      ),
    ),
    h("div", { class: "actions" }, submit),
  );

  const demo = config.demo || {};
  const recorded = demo.recorded_config;
  const demoButton = h("button", { class: "btn btn-secondary", type: "button" }, "Run synthetic demo");
  demoButton.addEventListener("click", async () => {
    demoButton.disabled = true;
    try {
      const result = await api.postJson("/api/demo", {});
      go(result.batch_id, "overview");
    } catch (error) {
      toast(error.message, "danger");
      demoButton.disabled = false;
    }
  });
  const demoPanel = h(
    "section",
    { class: "panel demo-card" },
    h("h2", {}, "Try a synthetic demo"),
    h(
      "p",
      { class: "panel-lead" },
      `Walk the full pipeline on ${demo.documents ? demo.documents.length : 0} synthetic documents using recorded model responses — no API key, no spend.`,
    ),
    h(
      "p",
      { class: "small muted" },
      demo.recordings
        ? `${demo.recordings} recording${demo.recordings === 1 ? "" : "s"} ready` +
            (recorded ? ` · ${recorded.model}` : "")
        : "No recordings yet. Create them with: python -m intake_engine.api record-demo",
    ),
    h("div", { class: "actions" }, demoButton),
  );

  const batchesPanel = h("section", { class: "panel panel-wide" }, h("h2", {}, "Recent batches"), h("div", { class: "batch-list", id: "batch-list" }));
  api
    .get("/api/batches")
    .then((result) => {
      const host = batchesPanel.querySelector("#batch-list");
      if (!result.batches.length) {
        host.append(emptyNote("No batches yet. Process documents or run the synthetic demo."));
        return;
      }
      for (const b of result.batches) {
        host.append(
          h(
            "a",
            { class: "batch-row", href: `#/b/${encodeURIComponent(b.batch_id)}/overview` },
            h(
              "div",
              {},
              h("div", { class: "batch-row-name" }, b.name || b.batch_id),
              h("div", { class: "muted small" }, fmtTime(b.created_at)),
            ),
            h(
              "div",
              { class: "muted small" },
              `${b.document_count} doc${b.document_count === 1 ? "" : "s"}`,
              b.failed_count ? ` · ${b.failed_count} failed` : "",
            ),
            b.synthetic_demo
              ? badge(b.mode === "replay" ? "Demo" : "Synthetic", "demo")
              : badge("Live", "neutral"),
            statusBadge(b.status),
          ),
        );
      }
    })
    .catch((error) => batchesPanel.append(emptyNote(error.message)));

  main.append(
    h(
      "div",
      { class: "hero" },
      h("div", { class: "hero-kicker" }, h("span", { class: "brand-mark", "aria-hidden": "true", style: { width: "14px", height: "14px", borderRadius: "4px" } }), "Financial document intake"),
      h("h1", {}, "Turn messy documents into trustworthy books"),
      h(
        "p",
        { class: "hero-lead" },
        "Extract receipts, invoices and statements with evidence, verify the arithmetic, catch double-counting, and export only what you are ready to stand behind.",
      ),
    ),
    h("div", { class: "start-grid" }, uploadPanel, demoPanel),
    batchesPanel,
  );
  renderList();
  return main;
}

export function statusBadge(status) {
  const tones = { ready: "ok", done: "ok", processing: "info", queued: "neutral", failed: "danger", interrupted: "warn" };
  const labels = { ready: "Ready", done: "Done", processing: "Processing", queued: "Queued", failed: "Failed", interrupted: "Interrupted" };
  return badge(labels[status] || status, tones[status] || "neutral");
}

export function errorText(error) {
  if (!error) return null;
  const plain = describeError(error.kind) || describeError(error.code);
  return h(
    "div",
    { class: "error-box" },
    h("strong", {}, plain || "Processing error."),
    " ",
    code(`${error.code}${error.kind && error.kind !== error.code ? ` / ${error.kind}` : ""}`),
    h("div", { class: "small muted" }, error.message),
  );
}

// --------------------------------------------------------------------------- progress

function renderProgress(status) {
  clear(root);
  const done = status.documents.filter((d) => d.status === "done" || d.status === "failed").length;
  const main = h(
    "main",
    { class: "progress-page" },
    h("h2", {}, "Processing batch"),
    h("p", { class: "muted" }, `${done} of ${status.documents.length} documents finished. Documents process concurrently, then the batch is reconciled.`),
    h("progress", { max: String(status.documents.length), value: String(done), "aria-label": "Documents finished" }),
    h(
      "div",
      { class: "table-scroll" },
      h(
        "table",
        { class: "table" },
        h("thead", {}, h("tr", {}, ["File", "Size", "Status", "Records", "Detail"].map((t) => h("th", { scope: "col" }, t)))),
        h(
          "tbody",
          {},
          status.documents.map((d) =>
            h(
              "tr",
              {},
              h("td", {}, d.filename),
              h("td", {}, fmtBytes(d.byte_size)),
              h("td", {}, statusBadge(d.status)),
              h("td", { class: "num" }, d.records ?? "—"),
              h("td", {}, errorText(d.error)),
            ),
          ),
        ),
      ),
    ),
  );
  root.append(...renderHeader(), main);
}

// --------------------------------------------------------------------------- render

export function render() {
  clear(root);
  root.append(...renderHeader());
  if (!ctx.batchId) {
    root.append(renderStart());
    return;
  }
  const s = ctx.state;
  if (!s) {
    root.append(h("main", { class: "start" }, emptyNote("This batch could not be loaded.")));
    return;
  }
  if (!s.ready) {
    root.append(
      h(
        "main",
        { class: "progress-page" },
        h("h2", {}, "This batch is not reviewable"),
        h("p", {}, statusBadge(s.batch.status), " ", s.batch.status_detail || ""),
        h("ul", {}, s.documents.map((d) => h("li", {}, d.filename, " ", statusBadge(d.status), errorText(d.error)))),
      ),
    );
    return;
  }
  root.append(renderTabs());
  const main = h("main", { class: ["view", `view-${ctx.tab}`] });
  if (ctx.tab === "overview") renderOverview(main);
  else if (ctx.tab === "reconcile") renderWorksheet(main);
  else if (ctx.tab === "history") renderHistory(main);
  else renderDocuments(main);
  root.append(main);
}

window.addEventListener("hashchange", () => onRoute());
onRoute();
