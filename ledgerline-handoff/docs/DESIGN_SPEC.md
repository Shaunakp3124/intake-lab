# Design spec

**Look:** warm paper ground (#F2F1EC), white working surface, ink text, one brand green (#0E5A49) for primary actions.
Typography: Newsreader for headlines and big numbers, Geist for UI, Geist Mono for source documents. Tabular numerals on money.
Restraint: no charts, no gradients (the only pattern is the hatch on unreadable values), no decorative badges.

**Layout:** top bar 54px · left rail 290px (navigation, "N decisions left", queue) · main card. Review is a two-pane layout:
source document on the left (44%), question + extracted fields + actions on the right. The match decision uses one wide column.

**Value kinds** (never rely on colour alone: each also differs in styling and has a text label)
| Kind | Label | Value styling |
|---|---|---|
| observed | Read from document | plain |
| derived | Calculated | indigo, dotted underline |
| ambiguous | Two readings | amber highlight |
| unreadable | Unreadable | red hatch |
| absent | Not on document | grey italic label |
| declared | Declared | teal, dashed underline |
| corrected | Corrected by you | green, bold |
| inherited | From statement | grey |

**Interaction rules**
- Queue is ordered by what blocks work. "Continue" jumps to the next decision, then to approval, then to export.
- Approve is disabled with a reason until the question above it is answered.
- Matching: Confirm match / Keep separate / Leave unresolved, each with its consequence under the button. Undecided matches block approval and are flagged in the export.
- Derived values are labelled provisional and exported as derived. Corrections record a reason and appear in History.
- Hovering a field highlights its line in the source document. Technical details sit in collapsed "Evidence and history" / "Technical details".
- Export is always allowed; the dialog lists what is unfinished. QuickBooks is shown as "Not yet".
- Loading: per-file spinners, then a summary. Failure: `corrupt-source.pdf` keeps its original and offers a replacement.

**Accessibility:** real buttons/inputs/labels, visible focus ring (2px brand green), text contrast ≥ 4.5:1.
