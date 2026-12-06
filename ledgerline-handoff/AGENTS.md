# Instructions for Claude Code / Cursor

Goal: implement this UI in the existing Intake app (vanilla JS SPA, FastAPI backend) without changing how it looks or behaves.

1. Read README.md, docs/INTEGRATION.md and docs/DESIGN_SPEC.md first. Then read the app's own UI_CONTRACT.md and PRODUCT_BRIEF.md.
2. Treat `src/styles/app.css` and `index.html` markup as the visual source of truth. Do not restyle, rename classes or "improve" spacing.
   New CSS should use the variables in `src/styles/tokens.css`.
3. Keep the existing hash routes (`#/`, `#/b/:id/overview`, `/review[/:sourceId]`, `/reconcile[/:linkId]`, `/history`). Map screens per INTEGRATION.md.
4. Replace sample data only through an adapter (`/state` → the view-model shape `renderVals()` expects). Do not hard-code merchants, amounts, dates or row counts in UI logic.
5. Non-negotiable finance rules (from the contract): never auto-confirm matches; derived totals are not confirmed cash;
   proposed links never hide rows; approving a record that touches an unconfirmed link must be disabled; keep technical details collapsed.
6. After each screen, compare it with `reference/Main.dc.html` opened in a browser (or `index.html`) at 1440x900.
