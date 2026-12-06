# Integration guide

## 1. Screens → your routes
| Prototype state | Your route | Notes |
|---|---|---|
| `screen:'home'` | `#/` | New batch (POST /api/batches) or synthetic demo (POST /api/demo) |
| `screen:'proc'` | after create, poll `GET /batches/{id}/status` | Per-file rows = documents; "Here's what we found" = counts from /state |
| `screen:'work'` + `nav:'review'` | `#/b/:id/review[/:sourceId]` | `sel` = focused queue item |
| match decision (`sel:'match'`) | `#/b/:id/reconcile/:linkId` | |
| `nav:'sheet'` | `#/b/:id/reconcile` (worksheet) | |
| `nav:'files'` | `#/b/:id/overview` | |
| `nav:'history'` | `#/b/:id/history` | `GET /events` |
| export dialog | action on any screen | `GET /export.csv`, `GET /export.json` |

## 2. Data → view model
`component.js` holds sample data at the top (`FILES`, `BANK`) and builds records in `renderVals()` (`recs`). Replace with an adapter:
- Queue "Needs your decision" = records with route `review`/`exception` plus links with status `proposed`/`ambiguous`.
- "Ready to approve" = route `clean` and `review_state:'unreviewed'` and no open link.
- Worksheet rows come from `/state` `worksheet`; a `confirmed` link collapses two rows into one; sources stay visible via "Show sources".
- Field kind → UI: `observed`, `derived`, `ambiguous`, `unreadable`, `absent`, `assumed/declared`, `human_corrected`, `inherited`
  (labels and styles in `KIND` and `VC` in component.js; `inherited` maps to "From statement").
- Document preview: use `GET /sources/{id}/reps/{repId}` (page image) or `/text`. The prototype draws synthetic pages in HTML.
  Highlights come from the field the user hovers; wire to your real coordinates and never invent them (contract rule 4).

## 3. Actions → events (`POST /api/batches/{id}/events`, include `actor`)
| UI action | Event |
|---|---|
| Approve / Withdraw / Needs info / Reject | `approval` with `approve` / `withdraw` / `needs_info` / `reject` + `entry_id` |
| Confirm match / Keep separate | `link_decision` with `confirm` / `reject`, `link_id`, `expected_revisions` |
| Leave unresolved | no event (UI-only; link stays `proposed`) |
| Accept derived total / Enter total / Choose date / Declare currency | field correction events with a reason (match your current correction form) |
Stale `expected_revisions` → show a plain-language "this changed, refreshed" message, never raw ids.
Backend rules the UI must respect: approve is rejected on an unconfirmed link; confirm is rejected if either side is `rejected`.

## 4. Replace the hand-rolled state
The prototype keeps decisions in `this.state` (`dec`, `date`, `teaMode`, `tansy`, `approved`, ...). In the product, derive these from `/state`
after each event instead, and keep only UI state locally (`sel`, `nav`, `hov`, `legend`, `exp`, `open`, `excl`).

## 5. Porting off dc-lite
Handlers are closures returned from `renderVals()`; dc-lite binds them. In React/Vue/Svelte render the same tree and call the same functions.
Copy the markup structure and class names unchanged.
