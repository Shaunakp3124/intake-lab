// Application shell: routing, header, start page, processing progress.

import * as api from "./api.js";
import { add, badge, clear, code, emptyNote, fmtBytes, fmtTime, h, storageGet, storageSet } from "./dom.js";
import { describeError } from "./glossary.js";
import { renderDocuments } from "./documents.js";
import { renderWorksheet } from "./worksheet.js";
import { renderHistory } from "./history.js";

export const ctx = {
  config: null,
  batchId: null,
  tab: "documents",
  state: null,
  selection: { sourceId: null, recordKey: null, fieldPath: null },
  pollTimer: null,
};

const root = document.getElementById("app");
const toastBox = document.getElementById("toasts");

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
    toast("Enter your name in the Reviewer box at the top before taking review actions.", "warn");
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
    return { batchId: parts[1], tab: parts[2] || "documents", sourceId: parts[3] || null };
  }
  return { batchId: null, tab: null, sourceId: null };
}

export function go(batchId, tab = "documents", sourceId = null) {
  const parts = ["#", "b", encodeURIComponent(batchId), tab];
  if (sourceId) parts.push(encodeURIComponent(sourceId));
  location.hash = parts.join("/");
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
  ctx.tab = ["documents", "worksheet", "history"].includes(route.tab) ? route.tab : "documents";
  if (route.sourceId) ctx.selection.sourceId = route.sourceId;
  if (changed) {
    ctx.state = null;
    ctx.selection = { sourceId: route.sourceId, recordKey: null, fieldPath: null };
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
  if (!spend || !spend.readable) return "Spend: ledger unreadable";
  return `Spend $${spend.total_usd} of $${spend.cap_usd}`;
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
  const right = h(
    "div",
    { class: "header-right" },
    h("label", { class: "reviewer" }, h("span", { class: "muted small" }, "Reviewer"), reviewer),
    h("span", { class: "header-meta", title: "Recorded in the spend ledger; the cap is enforced before every live call." }, spendText(config.spend)),
  );
  const left = h(
    "div",
    { class: "header-left" },
    h("a", { class: "brand", href: "#/" }, "Intake review"),
    meta ? h("span", { class: "header-sep", "aria-hidden": "true" }, "/") : null,
    meta ? h("span", { class: "batch-name", title: meta.batch_id }, meta.name) : null,
  );
  const details = h("div", { class: "header-details" });
  if (meta) {
    add(details, 
      badge(meta.mode === "replay" ? "Replay" : "Live", meta.mode === "replay" ? "demo" : "neutral"),
      h("span", { class: "header-meta" }, "Model ", code(meta.model), " · arm ", code(meta.arm)),
      meta.cost_usd != null
        ? h("span", { class: "header-meta" }, meta.mode === "replay" ? `Recorded cost $${meta.cost_usd} (not spent now)` : `Cost $${meta.cost_usd}`)
        : null,
    );
    if (ctx.state && ctx.state.ready) {
      add(details, 
        h("button", { class: "btn btn-small", type: "button", onclick: openSettings }, "Batch settings"),
        h("a", { class: "btn btn-small", href: api.batchUrl(meta.batch_id, "/export.json"), download: "" }, "Export JSON"),
        h("a", { class: "btn btn-small", href: api.batchUrl(meta.batch_id, "/export.csv"), download: "" }, "Export CSV"),
      );
    }
  } else if (config.model) {
    details.append(h("span", { class: "header-meta" }, "Configured model ", code(config.model), " · arm ", code(config.arm)));
  }
  const header = h("header", { class: "app-header" }, h("div", { class: "header-row" }, left, right), h("div", { class: "header-row header-row-2" }, details));
  const banners = [];
  if (meta && meta.synthetic_demo && meta.mode === "replay") {
    banners.push(
      h("div", { class: "banner banner-demo", role: "note" }, "SYNTHETIC DEMONSTRATION — recorded model responses, no live inference"),
    );
  } else if (meta && meta.synthetic_demo) {
    banners.push(h("div", { class: "banner banner-demo", role: "note" }, "SYNTHETIC DOCUMENTS — live recording run"));
  }
  if (meta && meta.declared_currency) {
    const d = meta.declared_currency;
    banners.push(
      h("div", { class: "banner banner-assumption", role: "note" }, `Reviewer declaration: batch currency ${d.code}, declared by ${d.declared_by} on ${fmtTime(d.declared_at)}. Applied only where no currency is printed.`),
    );
  }
  return [header, ...banners];
}

function renderTabs() {
  const tabs = [
    ["documents", "Documents"],
    ["worksheet", "Worksheet and relationships"],
    ["history", "History"],
  ];
  const counts = ctx.state ? tabCounts() : {};
  return h(
    "nav",
    { class: "tabs", "aria-label": "Views" },
    tabs.map(([id, label]) =>
      h(
        "a",
        {
          class: ["tab", ctx.tab === id && "tab-active"],
          href: `#/b/${encodeURIComponent(ctx.batchId)}/${id}`,
          "aria-current": ctx.tab === id ? "page" : null,
        },
        label,
        counts[id] ? h("span", { class: "tab-count" }, counts[id]) : null,
      ),
    ),
  );
}

function tabCounts() {
  const s = ctx.state;
  const open = s.links.filter((l) => l.status === "proposed" || l.status === "ambiguous").length;
  return {
    documents: String(s.documents.length),
    worksheet: open ? `${open} open link${open === 1 ? "" : "s"}` : String(s.worksheet.length),
    history: String(s.history.applied.length + s.history.rejected.length),
  };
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
      toast("Batch currency updated. Verification and reconciliation were re-run from the stored extractions, with no model call.", "ok");
      await reloadState();
    } catch (error) {
      message.textContent = error.message;
    }
  };
  append(dialog, [
    h("h2", { id: "settings-title" }, "Batch settings"),
    h("p", { class: "small" }, "Declared currency is your statement, as the reviewer, of the currency this batch is in. The verifier applies it only where the document itself prints no currency, and only to the records its rules allow; it never overrides a printed currency. Saving re-runs verification and reconciliation from the stored extractions, with no model call. It is shown everywhere as a declaration, not as something read."),
    h("label", { class: "field-label", for: "settings-currency" }, "Declared currency (ISO code, blank for none)"),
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
  const list = h("ul", { class: "file-list" });
  const name = h("input", { class: "input", type: "text", id: "batch-name", placeholder: "Optional", maxlength: "120" });
  const currency = h("input", { class: "input input-small", type: "text", id: "batch-currency", placeholder: "e.g. USD", maxlength: "3" });
  const submit = h("button", { class: "btn btn-primary", type: "button", disabled: true }, "Process batch");

  function renderList() {
    clear(list);
    chosen.forEach((file, index) => {
      list.append(
        h(
          "li",
          {},
          h("span", { class: "file-name" }, file.name),
          h("span", { class: "muted small" }, fmtBytes(file.size)),
          h("button", { class: "btn btn-small btn-ghost", type: "button", "aria-label": `Remove ${file.name}`, onclick: () => { chosen.splice(index, 1); renderList(); } }, "Remove"),
        ),
      );
    });
    submit.disabled = !chosen.length || !config.live_available;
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
    h("strong", {}, "Drop documents here"),
    h("span", { class: "muted" }, "or click to choose. PDF, images (PNG, JPEG, WebP, TIFF), text and email (.eml)."),
    h("span", { class: "muted small" }, `Up to ${limits.max_files ?? "?"} files, ${fmtBytes(limits.max_file_bytes)} and ${limits.max_pages ?? "?"} pages per file.`),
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
      go(result.batch_id);
    } catch (error) {
      toast(error.message, "danger");
      submit.disabled = false;
    }
  });

  const uploadPanel = h(
    "section",
    { class: "panel" },
    h("h2", {}, "New batch"),
    h("p", { class: "muted" }, "Files uploaded together are processed as one batch, so documents can be reconciled with each other. Processing uses the configured model ", code(config.model || "—"), " with arm ", code(config.arm || "—"), ". No call is retried automatically."),
    config.live_available ? null : h("p", { class: "lock-note" }, config.live_unavailable_reason || "Live processing is unavailable."),
    drop,
    fileInput,
    list,
    h(
      "div",
      { class: "form-grid" },
      h("label", { class: "field-label", for: "batch-name" }, "Batch name"),
      name,
      h("label", { class: "field-label", for: "batch-currency" }, "Declared currency"),
      h("div", {}, currency, h("p", { class: "muted small" }, "Optional. Your declaration as reviewer; applied only where no currency is printed. Can be changed until the first review action.")),
    ),
    h("div", { class: "actions" }, submit),
  );

  const demo = config.demo || {};
  const recorded = demo.recorded_config;
  const demoButton = h("button", { class: "btn", type: "button" }, "Run synthetic demonstration");
  demoButton.addEventListener("click", async () => {
    demoButton.disabled = true;
    try {
      const result = await api.postJson("/api/demo", {});
      go(result.batch_id);
    } catch (error) {
      toast(error.message, "danger");
      demoButton.disabled = false;
    }
  });
  const demoPanel = h(
    "section",
    { class: "panel" },
    h("h2", {}, "Synthetic demonstration"),
    h("p", { class: "muted" }, `Processes the ${demo.documents ? demo.documents.length : 0} synthetic documents through the same pipeline, using recorded model responses. Nothing is sent to a model and nothing is spent.`),
    h(
      "p",
      { class: "small" },
      demo.recordings
        ? `${demo.recordings} recorded response${demo.recordings === 1 ? "" : "s"} available` + (recorded ? ` (model ${recorded.model}, arm ${recorded.arm}, recorded ${fmtTime(recorded.recorded_at)}).` : ".")
        : "No recorded responses yet. Each document will report that its recording is missing. Record them with: python -m intake_engine.api record-demo",
    ),
    h("div", { class: "actions" }, demoButton),
  );

  const batchesPanel = h("section", { class: "panel panel-wide" }, h("h2", {}, "Earlier batches"));
  api
    .get("/api/batches")
    .then((result) => {
      if (!result.batches.length) {
        batchesPanel.append(emptyNote("No batches yet."));
        return;
      }
      batchesPanel.append(
        h(
          "table",
          { class: "table" },
          h("thead", {}, h("tr", {}, ["Name", "Created", "Mode", "Model", "Documents", "Status", "Review events"].map((t) => h("th", { scope: "col" }, t)))),
          h(
            "tbody",
            {},
            result.batches.map((b) =>
              h(
                "tr",
                {},
                h("td", {}, h("a", { href: `#/b/${encodeURIComponent(b.batch_id)}/documents` }, b.name || b.batch_id)),
                h("td", {}, fmtTime(b.created_at)),
                h("td", {}, b.synthetic_demo ? badge(b.mode === "replay" ? "Synthetic demo" : "Synthetic, live", "demo") : badge("Live", "neutral")),
                h("td", {}, code(b.model || "—")),
                h("td", {}, `${b.document_count}${b.failed_count ? ` (${b.failed_count} failed)` : ""}`),
                h("td", {}, statusBadge(b.status)),
                h("td", {}, String(b.event_count || 0)),
              ),
            ),
          ),
        ),
      );
    })
    .catch((error) => batchesPanel.append(emptyNote(error.message)));

  main.append(h("div", { class: "start-grid" }, uploadPanel, demoPanel), batchesPanel);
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
  return h("div", { class: "error-box" }, h("strong", {}, plain || "Processing error."), " ", code(`${error.code}${error.kind && error.kind !== error.code ? ` / ${error.kind}` : ""}`), h("div", { class: "small muted" }, error.message));
}

// --------------------------------------------------------------------------- progress

function renderProgress(status) {
  clear(root);
  const done = status.documents.filter((d) => d.status === "done" || d.status === "failed").length;
  const main = h(
    "main",
    { class: "progress-page" },
    h("h2", {}, "Processing batch"),
    h("p", { class: "muted" }, `${done} of ${status.documents.length} documents finished. Documents are processed concurrently, then reconciled as one batch.`),
    h("progress", { max: String(status.documents.length), value: String(done), "aria-label": "Documents finished" }),
    h(
      "table",
      { class: "table" },
      h("thead", {}, h("tr", {}, ["File", "Size", "Status", "Records", "Detail"].map((t) => h("th", { scope: "col" }, t)))),
      h(
        "tbody",
        {},
        status.documents.map((d) =>
          h("tr", {}, h("td", {}, d.filename), h("td", {}, fmtBytes(d.byte_size)), h("td", {}, statusBadge(d.status)), h("td", {}, d.records ?? "—"), h("td", {}, errorText(d.error))),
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
  if (ctx.tab === "worksheet") renderWorksheet(main);
  else if (ctx.tab === "history") renderHistory(main);
  else renderDocuments(main);
  root.append(main);
}

window.addEventListener("hashchange", () => onRoute());
onRoute();
