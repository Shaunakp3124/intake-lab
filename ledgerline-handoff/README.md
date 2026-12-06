# Ledgerline — developer handoff

Approved high-fidelity prototype of the Intake reviewer UI, as plain HTML, CSS and JavaScript. No build step, no dependencies.
Open `index.html` (double-click works), or serve it: `python3 -m http.server 8080` then http://localhost:8080.
Fonts load from Google Fonts, so use a connection for the first load.

## What's in the bundle
```
index.html                  shell + the full UI markup inside <template id="tpl">
src/styles/app.css          approved component styles (pixel-exact, extracted verbatim)
src/styles/tokens.css       design tokens as CSS variables (use these in new code)
src/app/component.js        screen logic, state machine and SAMPLE DATA (replace with /state)
src/app/template.html       same markup as index.html's <template>, kept as a standalone file
src/runtime/dc-lite.js      ~150-line renderer for the template ({{ }}, sc-if, sc-for, handlers)
tokens/                     tokens.css + tokens.json
icons/                      logo.svg, upload.svg, notes on glyphs and fonts
docs/                       INTEGRATION.md, DESIGN_SPEC.md
reference/                  the original design files (Main.dc.html, Concepts.dc.html)
AGENTS.md                   instructions for Claude Code / Cursor
```

## The journey it implements
Home (upload / synthetic demo) → Reading files (loading) → Extracted summary → Review workspace
(queue of decisions, source beside answer) → Reconcile decision → Approve → Cash worksheet / Files / History → Export dialog.

## Two ways to adopt it
1. **Keep dc-lite.** Replace the sample data in `component.js` with your `/state` payload and POST your events. Fastest.
2. **Port to your framework.** `template.html` is declarative: every `{{x}}` maps to a field of the object `renderVals()` returns;
   `sc-if` is a conditional and `sc-for` a loop. All logic is in `renderVals()`, so it ports 1:1 to components.
   Read `docs/INTEGRATION.md` first.

## Known gaps (prototype, not product)
- Data is hard-coded sample data; nothing calls your backend yet.
- QuickBooks is shown as "Not yet" on purpose. It is not implemented.
- After the last clean records are approved, the "Clean records" view still shows an empty "0 records" panel instead of a done state. Fix when wiring.
- Desktop/laptop layout (≈1280–1440 wide). No narrow-screen layout was designed.
- The CSV/JSON download builds files in the browser from sample data. Use `/export.csv` and `/export.json` in the real app.
