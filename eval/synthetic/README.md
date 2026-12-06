# `smoke-v1` development fixtures

From the repository root, using the locked development environment, regenerate the dataset byte-for-byte with this command.

```sh
.venv/bin/python -m eval.synthetic.generate --seed 20261205
```

The output is in `data/synthetic/smoke-v1/`. Use `--output PATH` to write to a different directory. The first stratum tag is the primary stratum. Use the email PDF in the paired suite and the native `.eml` in a separate native-input run. When scoring a subset, select the same fixtures from `labels.json`.

| File | What it tests |
|---|---|
| `receipt-itemized.pdf` | Item quantities, unit prices, subtotal and tax |
| `receipt-tip.pdf` | Final total after tip, card suffix and bank payment link |
| `receipt-cash.pdf` | Cash tendered and change versus final total |
| `receipt-photo.png` | Rotated, blurred and noisy raster with the total value masked |
| `invoice-discount.pdf` | Line items, discount, terms and due date, full payment link |
| `invoice-partial.pdf` | Ambiguous numeric date and separate total, amount paid and amount due |
| `bank-statement.pdf` | Two-page running balances, header currency, two true links and a same-date, same-card, same-amount decoy |
| `email-receipt-rendered.pdf` | Visible email headers, forwarded sale and an untrusted instruction |
| `email-receipt.eml` | The same content through native email ingestion |
| `marketing-letter.pdf` | Valid source with zero transactions |
| `corrupt-source.pdf` | Deliberate PDF parse failure |

For the bank rows, keep the line currency absent and apply the `statement-header-currency` policy with `document_context` authority. The manifest carries statement facts for manual audit beyond what the record labels express.
