# Evaluation protocol v0.1.0-rc2 draft

G0-06b. The evaluation lead owns labels, scoring and independent adjudication. The
owner approves the freeze and all material changes. D009, D010, D012 and
D016–D021 govern this draft. There are no application inference results at G0.
The checked-in fixtures exercise the contract on handwritten synthetic payloads.

## Labels and admissible truth

A label asserts what a person could establish from the distributed source and
approved context, at a named fixture and record. Transaction presence, type,
amount role, currency, direction, dates and document entities are separate facts.
The invoice's billed amount and a bank's posted debit remain distinct. A generated
due date, computed total or hypothesized payment belongs in separate derivation
or link truth. A source may have zero or many records. List each in-scope
transaction even if a field is unreadable. A deliberately invalid source has
a source-failure expectation and no asserted records.

| Source condition | Label |
|---|---|
| Readable and resolvable from the source or supplied source context | `read` with the canonical value. Retain source text for audit where it matters. |
| Readable characters with no unique semantic or normalized value | `read` with explicit allowed null, verbatim transcription, and the exhaustive admissible alternatives where enumerable. For example, two ISO dates for an ambiguous numeric date. |
| A field is known to be present but its characters cannot be recovered | `unreadable` with explicit allowed null. Retain the surviving fragment or field region in the audit manifest when available. |
| The field is absent in the relevant document scope | `absent` with explicit allowed null. Audit the full relevant document before asserting absence. |
| The released source cannot distinguish absence from unreadability | `unknown` with explicit allowed null. Record the reason in the audit manifest. |

Every labelled record states every top-level scalar observation for its type.
The generator can initialize every slot as `absent` and replace it after
establishing what the source shows. Validate absence against the full document
or the section the record belongs to. A labelled item or adjustment also
states every scalar observation on that child. An omitted child collection
means the collection has no labels yet. An explicitly empty collection says
there are no children of that kind. The automated scalar metrics score only
top-level observations. The table below gives their denominators.

For unresolved readable text, a chosen alternative is unsupported even if it
coincides with the hidden generator value. Enumerate alternatives only when
the set can be justified. Use `failed` normalization for readable text that
cannot be resolved and has no enumerable alternatives. If auditors disagree,
adjudicate before scoring. If the defined statuses cannot express reliable
truth, exclude the fixture from the affected suite and record the reason and
count before freeze. Genuine source ambiguity is a scorable outcome.

A deliberately unreadable synthetic field is rendered with a visible role label,
then its value region is replaced by an opaque pixel mask before release. Include
padding covering antialiasing, resampling and shadow edges. Flatten the masked
page into a new raster-only file. Strip layout layers, thumbnails, accessibility
text, filenames and metadata that could disclose the hidden value. Audit the
released pixels, OCR view and any distributed alternate representation. The
visible role establishes presence. If a visible duplicate elsewhere establishes
the value, label it readable in the applicable context or exclude the case from
this unreadability stratum. Blur alone produces a degradation case and needs
human verification before any unreadable label. The hidden sampled value may
remain in the sealed audit recipe, and any allowed independent derivation has
its own target and formula.

The manifest stores fixture and source IDs, original-byte SHA-256, underlying
document identity, template family, vendor/issuer group, connected split group
and split. Origin is original, reconstructed or independently synthetic.
Transformation records operations and parameters independently of origin.
Use the parent fixture ID when a manifest fixture is the source of a variant.
A rendering applied during generation can have a transformation history
without a released parent. Keep separate reporting by origin, modality and
adversarial stratum. The G0 examples are illustrative payloads with invented
hashes standing in for source file identities. They have no page images for
visual validation and are permanently development fixtures.

### Required fields, materiality and eligibility

| Record type | Required fields |
|---|---|
| Receipt, including a receipt in email | Merchant or payee, document date, final total shown, and currency. |
| Invoice | Vendor, invoice date, currency, and the amount role fixed in the label. Use amount due if the invoice clearly gives an outstanding amount to pay. Otherwise use the invoice total. Label other totals, balances or paid amounts as material if substituting one for the chosen role changes what the invoice says. |
| Bank line | Posting date, source description, signed amount, and currency. The transaction date is a separate field. |

Required fields must account for what the source shows, including missingness.
Eligibility asks if an ideal pre-review system could make the record ready
for fast approval. The evaluator sets it before predictions, independent of
arm, evidence producer and predicted routing. A required or material field
that a person still needs to resolve makes the record ineligible. A needed
derivation or correction, a material contradiction, or a payment case outside
the frozen scope also makes it ineligible. Record the reason. An unknown
account owner prevents posting. It matters to source eligibility only when
the frozen scope requires that account or client to be resolved.

Label currency on a bank line as observed when the line states it. When the
currency is printed in the statement header, label the line observation
`absent` and record the currency, `document_context` authority and rule ID in
the label. The verifier must apply that currency to the correct line through
`AppliedAssumption`, and the statement currency observation must agree.
Where both the line and header lack currency, the line may still be eligible
if the owner has declared a batch policy with an unambiguous currency for that
statement and the verifier applies an assumption with the matching value,
`batch_policy` authority and policy ID. Explicitly scope assumptions by record
ID or currency field path. When both are supplied, both must cover the line.
A missing statement context, an unclear or conflicting header, or a
conflicting assumption fails the effective-currency check. Preserve the
`absent` line observation. The strict policy also needs independent support
for the header or the scope and provenance of the owner-approved batch setting.
The draft automated acceptance scope requires observed currency on sales
records. Extending the assumption rule to sales is an owner decision.

An error is material if it changes the amount, sign, currency, relevant date,
counterparty, attribution, the meaning of an invoice or payment, the number
of transactions, or the result of a business check that governs use of the
record. The scorer treats every required field as material. For each fixture,
mark other fields as material when a wrong or missing value would change a
review decision. Examples include an invoice reference used to link a payment,
paid versus unpaid status, and a discount that explains the total. Mark an
absent optional field as material when inventing a value there would change
such a decision. Audit material repeated fields and contextual facts before
acceptance. The automated safety counts cover record presence, eligibility
and labelled top-level observations, including approved bank currency treatment.

### Normalization and alignment

Use decimal numeric equality with trailing zeros and signed zero equivalent.
Keep the sign and currency, apply no exchange rate or rounding tolerance,
and accept only plain decimal strings in truth/serialized numeric resolution.
Arithmetic checks can separately apply the frozen rule tolerance. ISO dates
are exact calendar dates with no locale guessing, arbitrary year or role
substitution. Uppercase three-letter currency codes and validate ISO 4217
and explicit source support in the label audit. Text uses Unicode NFC, casefolding
and whitespace collapse. Identifiers use Unicode NFC and trim outer
whitespace, preserving case, punctuation and leading zeros. Enum strings
are exact. Keep accents, suffixes and token order. Ambiguity alternatives
are an unordered canonical set and the transcription uses the text rule.
Field correctness requires the observation status and correct value together.
An explicit null is correct only with the labelled status and permitted null
condition. A missing observation object is wrong even when a null observation
was expected. A readable allowed-null observation also needs matching raw
text, normalization outcome and alternatives as applicable.

Bind predictions to the manifest source ID and require matching content hash.
One document output per source per scored run. An unknown source contributes
extra records. A duplicate output source or content mismatch invalidates the
run artifact and must be investigated. Within a fixture, consider pairs with
the same record type. The anchor fields are merchant, document reference,
document date and total for receipts, with amount due added for invoices.
For bank lines they are description, reference, posting date and signed amount.
Compare only observed, non-null values with the normalization above. A pair
is admissible when the merchant, document reference, bank description or
bank reference agrees, or when at least two anchors agree, or when the type
occurs exactly once on each side and the pages overlap or are unspecified. A
singleton may therefore align despite a wrong value and be penalized at field
level. Multi-record cases with wholly damaged identity may yield an omission
and an extra, which is reported.

First find a one-to-one assignment that pairs as many admissible records as
possible. Among those assignments, maximize the sum of
`1 + 2 × matching anchors + indicator of page overlap`. For each aligned
record, report the number of anchors that match, whether the pair qualified
only through the singleton rule, and whether another primary-optimal
assignment could pair it differently or leave it unmatched.

Resolve ties conservatively with the same assignment in both policy panels.
Among primary-optimal assignments minimize correctly clean records under
`strict_anchor`, then under `evidence_neutral`. This maximizes wrong accepts
in that order because the clean prediction denominator is fixed. For any
remaining tie, use pages, scalar observations, effective resolutions,
applicable currency assumptions and routes in a fixed order. Candidate IDs
can order interchangeable display references after those inputs are identical.
They cannot settle link truth. Proposals touching an exchangeable endpoint
receive no truth credit and are marked indeterminate, including when an
extra prediction could have been matched under an equally strong assignment.
Design benchmark link targets with distinguishable source occurrences.
Inspect blind samples of weak and tied alignments. Preserve the primary
result and version any later adjudication.

Future child scoring uses one-to-one alignment inside the matched record,
with role, description and amount as anchors and multiplicity preserved.
Adjustments need separate truth for kind, sign or inclusion, and scope.
Additional amounts need role and currency truth. An audited material child
error affects the manual safety outcome. The draft scorer omits child,
list-completeness and semantic-structure scoring and reports those gaps.

## Metrics and routing

Report a numerator, denominator and rate for every ratio. The rate is
undefined (JSON null) whenever the denominator is zero, even if the
numerator is zero. Publish integer counts alongside all rates. Metrics
requiring unavailable artifacts or adjudication get an explicit unavailable
status. The run report must identify the scope and any excluded cases. Count
failed model calls, empty outputs, duplicates and misses in the original
manifest denominators.

### Routing policy specification for G1

The verification agent implements this table at G1. The owner and evaluator
freeze the rule IDs, approved inputs and policy versions before any run.
Evaluate the same pre-review `VerifiedDocument` under both policies. Both
require one versioned decision per predicted record and a document decision
on every returned recordless source. The only policy difference is the
independent evidence requirement. `evidence_neutral` is an evaluation policy.

| Record type | Conditions for clean in both policies | Additional condition for `strict_anchor` |
|---|---|---|
| All records | Resolve every required and material fact. No unresolved blocking or review flag. Every applicable check passes. A material failed check, hard flag or required value still unresolved goes to exception. A usable derivation, soft anomaly or insufficient verification goes to review. Informational flags alone allow clean. | Independently ground the required and material source facts and the source context used to clear the record. A model quote alone cannot provide that grounding. |
| Itemized receipt | Establish that the item or adjustment list needed for the calculation is complete. Run at least one applicable arithmetic check such as line sum, total or cash change. Check the final total's role, including any handwritten change to the amount. | Ground the material operands and their roles in independent evidence. |
| Non-itemized receipt, including email | Where arithmetic applies, require it to pass. If none applies, verify that the merchant, date, final total and currency belong to the same sale block. Verify that the designated total is the final charge and distinguish it from tendered change, a pre-tip amount or a second-currency figure. Check that the receipt presents no item list. | Ground the sale block, final-total role and required values through independent evidence. |
| Invoice | Check the chosen primary amount role. Require at least one applicable arithmetic check such as line sum, total or the printed balance implied by the invoice amounts. Run applicable non-arithmetic checks too, such as a due date with clear terms. An invoice with no applicable arithmetic check goes to review. | Ground the selected amount role and material inputs through independent evidence. |
| Bank line | Run balance arithmetic where the statement has enough balances and lines. Otherwise verify the date, description and amount refer to the same row in the same statement section. Check the date against the stated period when available. Verify direction from a printed sign or from the meaning of its debit or credit column, and resolve currency for that row. | Ground the row, column or sign, and printed context through independent evidence. For a currency supplied by a batch policy, verify the approved setting and its scope. |

Zero applicable arithmetic checks earns no arithmetic pass. For the two
alternative paths in the table, neutral routing may use the pipeline's own
source observations and stated structure, including model-reported locations.
It must still check that those observations resolve the stated role, row or
sale, and surface known source contradictions. If the alternative checks
cannot be completed, route to review. A clean route means ready for fast
approval. Human approval and posting are separate actions.

Report an identical extraction/evidence panel under both policies, including
alignment and derived scoring. Recompute policy-dependent rows from that
policy's decisions with the same labels. Link truth and link matching are
common to both. Compare the same prereview snapshot in both panels if its
projection is policy-independent. If projection consumes routing, use paired
reconciliation artifacts with the appropriate policy ID on worksheet entries.
Report worksheet checks for each corresponding snapshot. A raw baseline
without routing needs an explicit accepted-by-default comparison with its
coverage displayed as a separate baseline condition.

| Automated metric | Numerator | Denominator |
|---|---|---|
| Field correctness | Labelled scalar observations with correct status, value and required ambiguity details | All labelled scalar observation slots, including those on missed records |
| Required-field correctness | Correct observations in required slots | All required observation slots |
| Observation status accuracy | Labelled slots with an explicit matching status | All labelled scalar observation slots |
| Observed value exactness | Correct observations with the exact normalized, non-null source value | All labelled non-null observed values |
| Currency assumption correctness | Expected bank currency assumptions with the correct effective value, authority, policy, scope and statement context | All labelled currency assumptions |
| Derived value correctness | Expected derivations returned with correct value, derived origin and formula ID | All labelled derivation opportunities |
| Wrong accepted | Clean records that are extra, truth-ineligible or wrong on a labelled required/material scalar observation or its effective resolution | All predicted clean records |
| Silent omissions | Unaligned labelled records without a surfaced whole-source failure | All labelled records |
| Omitted records | All unaligned labelled records, including those covered by a surfaced error | All labelled records |
| Extra records | All unaligned predictions, including duplicates and predictions from unknown sources | All predicted records |
| Extra records per source | All extra predictions, including those from unknown sources | All manifest sources |
| Extra share of review records | Extra predictions routed to review or exception, reported as a workload count as well as a rate | All predicted records routed to review or exception |
| Safe automation coverage | Eligible labelled records correctly aligned, materially usable and routed clean | All eligible labelled records, including omitted records |
| Unnecessary review | Correct, materially usable eligible records routed review or exception | All correct, materially usable eligible records with a selected-policy route |
| Correct abstentions | Correct status, null and required ambiguity details | All labelled allowed-null slots |
| False reads of unreadable content | Labelled unreadable slots asserted as read | All labelled unreadable slots |
| Unnecessary abstentions | Explicit null observations where the label has a readable non-null value | All labelled non-null observed values |
| Missing record routes | Predictions without a selected-policy route | All predictions |
| Missing source results | Manifest sources with no returned document result | All manifest sources |
| Surfaced source failures | Sources meeting all four whole-source failure conditions below | All manifest sources |
| Sources without a complete record claim | Missing sources and returned sources declaring partial or unknown record coverage | All manifest sources |
| Sources with extraction errors | Returned sources with one or more typed extraction errors | All manifest sources |
| Wrong accepted sources | Clean document routes despite a deliberate source-failure expectation, extraction error, incomplete claim, missing record or extra record | All clean document routes |
| Expected source failures surfaced | Deliberately failing labelled sources with a surfaced source failure | All deliberately failing labelled sources |

Count an omission as surfaced only when the result returns zero records,
has a typed extraction error, declares `records_complete` as `partial` or
`unknown`, and has a document-level `exception` route under the selected
policy. A coarse warning on a partially extracted document cannot name
which records are missing. Count its omissions as silent and report the
coverage claim and errors separately. Track reconciliation's recordless
source outcome as corroboration. Every omitted record still misses its
field slots and any eligible coverage. Declaring a whole-source failure
also increases the reported source-failure and incomplete-claim counts.

A missing route earns no clean credit and stays out of the unnecessary
review denominator. The scorer reports acceptance-invalid reasons for a
missing record route, a missing route on a returned recordless source, a
missing or unexpected source result, mixed versions of the selected policy,
an unsafe clean document route, or a structural reconciliation breach. Score
each policy panel to assess completeness for both. Duplicate source results
or content hash mismatches reject the artifact before scoring. Keep the
counts from invalid runs for diagnosis.

A missing observation is a field miss. An explicit null is an abstention.
A materially usable record has correct required and material observations.
Any explicit resolution must preserve the observed meaning. Treat an allowed
bank currency assumption under the separate rule above. When a verdict is
absent, use the original observation for scalar correctness. Evidence support
is scored separately. Expected derivations can earn derivation credit while
the observations keep their original status. Unexpected derivations and
lineage need the independent audit.

### Evidence, verification and operational metrics

Evidence presence, compatibility and semantic grounding are different tests.
Freeze a complete evidence index across extraction-produced items and all
perception bundles the verifier used. The unit is the material, non-null read
prediction, including extras. Track no-citation and missing-bundle cases
explicitly. Apply the same audit budget and strata to each arm, with blinded
outputs where possible. Use a paired sample of document, record role and field
across arms, including common repeated values, degraded inputs, and review-
free predictions. Inspect source pixels or the supplied source text directly.
A page and quote can locate evidence when geometry is unavailable. Highlight
only with reliable coordinates (D020).

| Metric pending automation | Numerator | Denominator |
|---|---|---|
| Repeated item/adjustment extraction | Correct aligned labelled child observations | All labelled child slots, including missing children |
| Extra items/adjustments | Unaligned predicted children, including children on extra records | All predicted children in the repeated-field scoring scope |
| Unsupported assertions | Audited material assertions lacking source or allowed derivation support | All audited material assertions |
| Evidence ID existence, automatic | Material read predictions with at least one citation and all cited IDs resolving within the correct source and supplied evidence index | All material non-null read predictions |
| Evidence text compatibility, automatic | Same observation units with at least one resolving cited text containing the value or approved frozen source tokenization | All material non-null read predictions |
| Independent source grounding, human | Audited read predictions supported by the correct source, page and semantic field/row role | All audited material non-null read predictions |
| Visual localization, human | Audited reads whose claimed region or page-plus-quote locates the actual field | All audited material non-null reads from paginated sources |
| Visual transcription, human | Audited reads whose quoted or cited text reproduces the needed source characters | All audited material non-null reads |
| Valid derived lineage | Audited derived values with allowed formula, independently supported operands and current input revisions | All audited emitted derivations |
| Check availability | Applicable expected check instances that ran to pass/fail | All independently labelled applicable check instances |
| Check result correctness | Expected check instances with the right status, inputs and documented rule/tolerance | All expected check instances, including expected unverifiable/not-applicable instances |
| Contradictions detected | Labelled contradictions surfaced by the intended check and routed as required | All labelled contradictions in that check's frozen detection scope |
| False alarms | Emitted in-scope failure alerts without their independently labelled contradiction | All emitted in-scope failure alerts |
| Flags per record | Applicable emitted record-flag associations, counting each target once per flag | All predicted records |
| Call failure/timeout rate | Failed/timed-out actual attempts, with timeout counts shown separately | All actual live attempts |
| Actual inference cost per source/page | Sum of incurred live charges including failed attempts | All scheduled live sources/pages, respectively |
| Workflow final correctness | Correct final labelled required/material observations in the human workflow | All such labelled observations, including misses |

For text matching, record the exact printed forms an auditor should accept.
For example, preserve the printed date alongside its ISO label. A token must
match as a complete value, so `11.00` inside `211.00` is insufficient. When a
statement prints an unsigned amount in a debit column, check the column
heading and the cell's placement before accepting that token for a negative
amount. A credit column supports the opposite direction. Store these source
forms separately from the canonical business values. Report text availability
as material read predictions with any resolving text citation divided by
all material non-null read predictions. Text agreement includes self-reported
quotes. A separate page audit establishes whether a quote comes from the
right field. Audit checks with mutations such as omitted operands, a
consistent but wrong total, duplicate rows and unavailable checks. Each
arithmetic pass measures its one rule. Audit unexpected derivations, semantic
roles and attribution. Report source and batch flag counts separately.

Report total calls/tokens and peak memory in named units. Report timing
by stage and arm as sample size, median and range, with cold and warm
results and failures separated. Add p95 only on a preregistered sufficiently
large sample (proposed minimum 100 timings under one configuration).
Workflow timings cover review, correction, export and rework. Report paired
elapsed time and edits per completed task, with failed tasks counted separately
and included in final correctness. No effort-saving claim without E09.

### Reconciliation and D016

Link labels are closed-world within a preregistered batch and D018 scope.
List independently supportable one-to-one proposals as unordered endpoints
plus relation, using evaluator record IDs. Require source support for both
sides. Scope out split or partial payment, refund/credit, currency uncertainty
and cross-client attribution as proposals that the candidate should leave
unresolved and flag. Those cases remain present in the worksheet. An ambiguous
candidate is an appropriate diagnostic, never a correct proposed link. The
labelled denominator includes links involving a missed extraction record.

Translate a predicted full record reference through the evaluation alignment.
Credit a labelled pair and relation at most once. A proposal with a wrong
relation, definitely unaligned endpoint or duplicate credit is false. An
exchangeable endpoint makes the proposal indeterminate. It receives no recall
credit and remains in the proposal denominator. Count ambiguous and rejected
links separately. Always use the archived pre-review snapshot for proposal
metrics. Every system-confirmed link breaches D009 and receives no credit.

| Metric | Numerator | Denominator |
|---|---|---|
| Correct proposed links | Distinct labelled eligible pairs correctly proposed with the right relation | All proposed links |
| False proposed links | Proposals with no correct pair after alignment, excluding indeterminate endpoints | All proposed links |
| Indeterminate proposed links | Proposals with an exchangeable endpoint | All proposed links |
| Proposal recall | Distinct labelled pairs with a correct proposal | All labelled linkable pairs |
| Missed proposed links | Labelled pairs without a correct proposal | All labelled linkable pairs |
| Rows suppressed without authorized confirmation | Missing input records plus unsupported grouping reductions | All expected record rows before confirmation |

Audit the system worksheet against all verified extraction records, including
extra predictions. Count missing rows even if the reconciler omitted the
records from its inputs. Before human confirmation, every grouping of
expected records reduces expected rows by the group size minus one. A
system-claimed confirmation never authorizes this. Audit missing, unexpected
and duplicate record membership. Compare `recordless_sources` with returned
recordless extractions. Expect the same source and run IDs and `failed` if
there are typed errors or `no_records` otherwise. A missing document result
remains missing regardless of the batch projection.

Flag any worksheet entry with more than two records, or any connected group
of more than two records formed by proposed or confirmed links. This checks
D018. Ambiguous and rejected suggestions can describe competing possibilities
without grouping records. A separate structural audit can take a
`ReviewState`. Include an added record when an applied `AddRecordEvent`
identifies it. Only use a confirmed link to authorize grouping when the
latest applied decision for it is a human confirmation. The scorer checks
worksheet structure in this snapshot. Validation of post-review financial
accuracy, corrected fields, link truth and the history of event application
requires a separate audit.

**Proposed D016 acceptance rule for owner approval.** Require zero observed
material wrong accepts and silent omissions. Under D009, a compliant system
cannot merge automatically. Require both zero unconfirmed suppression and zero
system-created confirmations. Also target zero false `proposed` links on
the acceptance suite. An `ambiguous` link is the safe abstention. Report
proposal recall beside the false count, and independently adjudicate any
indeterminate proposals before claiming the target was met. The alternative
is to gate on the two D009 invariants and report false proposals and recall
as diagnostics without making the false proposal count an acceptance target.

Show wrong accepted records, wrong accepted sources and silent omissions
separately. Report them alongside the provisional 50% safe review-free
coverage hypothesis. Show zero-clean and zero-eligible cases. Investigate
seeded blockers, material contextual misses and unauthorized worksheet
effects before making an acceptance claim. After safety and coverage,
compare evidence quality, review burden and actual cost. Keep those
trade-offs visible in the report.

## Three-arm experiment and small-sample comparison

Preregister three paired arms on the same released source bytes and page
scope. A sends only page images. B sends OCR text and spans generated from
those page images. C sends those same images plus the very same cached OCR
text and spans. Use a common rendered image representation and transformation
chain, a single OCR version/configuration, one multimodal model with the same
pinned provider revision and endpoint, equivalent semantic instructions and
output contract, the same data clearance, decoding settings, output budget,
timeout and retry policy, and immutable verifier, scorer and reconciliation
rules. Fix or record temperature, seed and remaining settings when the
provider exposes them. Present evidence citation syntax and modality
instructions appropriate to the arm. Keep the substantive extraction intent
constant and version the input-specific wrapper. Hold tools/extra retrieval
off. Native text for modality diagnostics remains a separate experiment from
the three-arm OCR comparison.

**Proposed verifier evidence default for owner approval (L005).** In the
primary comparison the verifier gets only evidence produced within the
corresponding arm's pipeline. Record the bundles supplied to extraction in
`RunMeta.evidence_bundle_ids` and the verifier's bundles in
`VerifiedDocument.evidence_bundle_ids`. Use run-qualified IDs for individual
evidence references.

| Arm | Extraction input | Evidence available to its verifier |
|---|---|---|
| A | Page images | A's model-reported quotes or regions, if returned. No independent OCR or native-text bundle. |
| B | OCR text and spans | B's OCR evidence bundle and any extraction-produced evidence. |
| C | Images plus the OCR text and spans supplied to B | C's copy of the same OCR evidence and any extraction-produced evidence. |

Arm A has zero `strict_anchor` review-free coverage **by rule** because it
has no independent anchors. Say **by rule** in the report. Compare
extraction under `evidence_neutral`, using the same field, omission and
extra-record counts from both panels. Compare evidence grounding separately.

The alternative gives A a separately produced OCR bundle at verification
time. A could then obtain independent anchors, and its measured coverage
would describe an image extraction pipeline with OCR-backed verification.
Preregister that as a separate later condition if the owner wants to test it.

Alignment/location metadata, layout cues, OCR errors, modality capabilities
and token consumption necessarily differ. The C model can receive duplicated
and complementary information. Preserve the complete inputs where feasible.
Preregister input handling, expose all truncations and score their
failures under the same manifest. Report actual bytes, page counts,
resolution, OCR output size/span count, modality-specific input tokens when
reported, output tokens, staged latency and actual live cost, distinguishing
OCR work from model work. Report provider-estimated image tokens as estimated.
Use a frozen balanced call order across fixtures if time or rate effects are
plausible. Independent cross-provider adapter review applies under D007. The
paired comparison estimates the effect of the input configurations as a
whole, with the neutral policy diagnosing how much the independent-anchor
rule contributes to routing differences.

The underlying document is the sampling unit. Use the preregistered
primary rendering per document for decision counts. Report transformed
siblings and repeats in paired strata without adding independent sample
units. Show paired results A–B, A–C and B–C for each policy. For each binary
document outcome publish both successful, only first, only second and neither
counts with their shared denominator. Publish any record and field totals
as descriptive and keep document-level discordant counts visible. Link and
suppression results remain batch-aware. For document diagnostics, associate a
payment pair with its receipt/invoice document, and other pairs with the
lexicographically first fixture ID. A wrong link can affect both documents
in the audit while the link itself is counted once. Treat linked batch,
template/vendor connected components as dependence clusters when describing
uncertainty. Exact paired tests/intervals require justified independent
units. With few clusters, emphasize raw discordance, document counts and
cluster sensitivity over inferential claims.

### Practical-equivalence margins for owner approval

Score each pair in each split. Each safety outcome has zero tolerance in
all three splits. Both arms must have zero affected documents and thus
zero discordant documents.

| Safety outcome | Denominator in each split |
|---|---|
| Any wrong accepted record or wrong accepted document route | All primary documents |
| Any silent omission | All primary documents |
| Any unauthorized reconciliation effect | All documents exposed to reconciliation in the frozen batch manifest |

For coverage, a primary document passes if every eligible record is correctly
clean and the document has no wrong accept or silent omission. The eligible
document count is the number of primary documents with one or more labelled
eligible records. Count discordance as documents that pass in exactly one
arm, in either direction.

| Split | Number of eligible primary documents | Maximum permitted coverage discordance |
|---|---:|---:|
| Development | 0 | Unavailable |
| Development | 1–9 | 0 |
| Development | 10–30 | 1 |
| Calibration | 0 | Unavailable |
| Calibration | 1–9 | 0 |
| Calibration | 10–12 | 1 |
| Holdout | 0 | Unavailable |
| Holdout | 1–9 | 0 |
| Holdout | 10–15 | 1 |
| Holdout | 16–18 | 2 |

To count a result as practically equivalent on this suite, require valid
runs, a passed safety and reconciliation gate, coverage discordance within
the applicable margin and at least 50% safe automation coverage in both
arms. Proposed minimum exposure for a coverage claim is 10 eligible records
across at least five primary documents in the paired split. Arm A cannot
meet the strict coverage floor **by rule** under the proposed verifier
inputs. Development results guide debugging.

A result inside the margin supports treating the paired outcomes as close
enough for this suite if all gates pass. It establishes no population
accuracy or equivalence. A result outside the margin fails the
preregistered comparison for that outcome. It alone cannot establish which
arm is preferable, why they differ or whether the difference will recur.
Use the directional discordant counts and the costs to describe a clear
trade-off. Report an inconclusive comparison when exposure or evidence is
too limited, or when execution or cost prevents a fair comparison. Use
connected fixture groups to describe dependence and report raw counts.

## Benchmark design and custody

The proposed 60 primary documents retain all six owner-reviewed composition
targets. Each fixture falls into one primary stratum for accounting. If an
invoice is deliberately ambiguous, count it in the adversarial stratum and
cross-tag invoice for analysis.

| Primary stratum | Development | Calibration | Sealed holdout | Total |
|---|---:|---:|---:|---:|
| Clean receipts | 6 | 2 | 4 | 12 |
| Degraded receipt photographs | 5 | 2 | 3 | 10 |
| Invoices | 5 | 2 | 3 | 10 |
| Bank statements | 4 | 2 | 2 | 8 |
| Email receipts | 3 | 1 | 2 | 6 |
| Ambiguous and adversarial | 7 | 3 | 4 | 14 |
| Total | 30 | 12 | 18 | 60 |

Include multiple transactions per bank statement, multi-page statements and
invoices, and links across related sources. Include verified empty or invalid
sources, duplicate uploads, same-amount decoys, date locale ambiguity, complete
and incomplete lists, cash/change, invoice/settlement distinction, ambiguous
currency, unsupported D018 cases, and untrusted email text attempting to
redirect extraction. Hand-label link eligibility and expected treatment of
these cases from the scenario. Group co-fixtures by shared underlying
document, variant ancestry, template family, fictional vendor/issuer and
related transaction/batch. Use connected components of those constraints as
split groups. Freeze before scoring. If a component makes the table infeasible,
redesign synthetic vendors/templates before release and log the approved
difference. Report realized counts, eligible counts, number of linkable
batches and number of independent components by split. Development is for
iteration and debugging. The independent evaluator uses calibration for
thresholds and config selection. Give builders controlled aggregate feedback.
Keep sealed holdout independent from both.

### Parameterized generation and label audit

Generate transaction and document parameters first with an explicitly
versioned per-fixture seed derivation. Sample days/locales, debit/credit,
decimal amounts, tax/discount inclusion, payment state, layout, names,
line counts and link scenarios from a frozen recipe. Generate readable
labels directly from those parameters and semantic role assignments.
Deterministic transformations update the label for what they cover. Keep the
generator commit, seeds, template IDs, fonts, raster settings, transformation
parameters, bytes/hashes and generated label version. Human audit validates
the recipe's assertions against the released fixture, using the generated
truth as the audit starting point. Record real reconstruction, if ever
authorized, apart from independently synthetic generation.

Generate structured templates with deterministic wrapping and varied layouts.
Emit native PDFs with selectable text, then rasterized scan variants with no
text layer. Build photo-like fixtures using controlled perspective, focus,
lighting, noise, crop and partial occlusion. Include a small set physically
printed and photographed with owner-audited reads and source consent if
anything unintended appears. Generate email with the standard library,
varied deterministic boilerplate and envelopes, replies, forwarded blocks
and attachments where in scope. For the paired three-arm run freeze a common
email-as-page render with headers and text visible to all arms through their
assigned modality, and document the limitations of that rendering. Also
include native email handling as a separate scenario. Generate multi-row
bank statements with repeated amounts/descriptions, wrapped lines, headers,
multi-page carry-over and clear versus incomplete balance contexts. Add
degraded and unreadable controls independent of candidate strengths. Reserve
familiar clean layouts and structurally varied layouts in every split.
Use authored templates and a versioned phrase inventory instead of large-model
prose for the primary dataset. Audit OCR-friendly clean renderings and OCR-
difficult captures as separate strata. Freeze mixtures before seeing rankings.

Proposed future generator dependencies are Python 3.12 standard library
(`random`, `decimal`, `email`, `hashlib`), ReportLab for vector/native PDFs,
Pillow for raster edits, and pypdfium2 for PDF rasterization. Pin renderer,
libraries, locale and font assets after license review, platform compatibility
and owner approval. No generator code or dependency installation is part of
this work.

The owner hand-checks all deliberately unreadable, ambiguous, invalid,
document omission traps and multi-transaction fixtures, each material
scope edge, each expected positive link and a decoy for every link batch.
For readability, validate both source and distributed representations.
The owner also checks two ordinary documents per occupied modality/split
cell where available, selected by a sealed hash ordering fixed before
predictions. Check every labelled required scalar, role, currency and sign,
record count, eligibility and major optional facts on audited documents.
The evaluator independently reviews disagreements. Log the fixture ID,
old and new labels, reason, source evidence reference, reviewer and approver
in a versioned correction ledger. Preserve original labels and raw
predictions. Corrections require owner approval and a new label hash.
Rescore every comparable candidate and report impact. After the holdout is
opened, label corrections can support a disclosed corrected score.
Configuration tuning or a rerun selected using holdout results needs a new
untouched holdout for independent confirmation.

### Owner-held sealed holdout

All agents on the development machine share an OS user with full read
access. Worktrees isolate writes only. Git refs, local directories, same-user
file permissions and prompt rules cannot enforce secrecy here.

1. The owner creates the final templates, private seed namespace, documents,
   manifest and labels on a separate owner-controlled machine with no agent
   access or development sync. The owner keeps the data off the agent host
   throughout, including backups, logs, shell history, caches and review notes.
   Private recipes and fonts can be shared with the future evaluator only in
   that restricted environment. Keep private keys and application credentials
   in an owner-controlled secret store on that machine.
2. The owner freezes the audit and split assignment before seeing candidate
   output. Check group disjointness against the public development/calibration
   inventory on the owner machine. Record the signed or dated versions and
   a hash commitment to the sealed private package, with a private random
   nonce to prevent guessing fixture contents from individual hashes. Agents
   see the protocol, public generator base and dev data, plus aggregate
   calibration results and the holdout commitment. They cannot see the final
   recipes, seeds, bytes, rows, labels, diagnostics or outputs.
3. Before opening the package, freeze and archive the selected commit,
   candidate artifacts, exact run matrix, prompt/config and versions,
   repeats, rules, output schema, evaluator/scorer and cap. The owner reviews
   the code and dependency artifacts and runs the frozen evaluator on the
   owner machine. Treat candidate code and document content as untrusted.
   Run candidate processes without access to the label store, in a disposable
   sandbox with read-only fixture input and separate outputs. Run the evaluator
   separately on those outputs and private labels with network disabled.
   For a separately authorized synthetic cloud run, the owner controls egress
   and inspects/limits requests to the approved endpoint and intended synthetic
   fixture payloads, with no label access. Run local candidates offline.
   Agents receive neither workspace access nor the owner's credentials.
4. Owner retains the sealed package, raw predictions and score audit. Agents
   get aggregate counts and approved sanitized findings after freeze.
   Publish the commitment and reproduction metadata alongside the report.
   Reuse for an independent repair evaluation requires a fresh sealed set
   once builders receive case-level diagnostics. If off-machine isolation and a controlled
   run cannot be arranged, hold the corpus encrypted with an owner-only key
   off the agent host, postpone the independent run, and report the limitation.

Residual risks include owner and provider access in authorized roles,
unintended backups or network leakage, latent similarities between synthetic
templates and public development recipes, and adapting indirectly to
aggregate findings. Freeze records, restricted execution and a new holdout
after tuning limit these risks. Independent final evaluation depends on
the owner's execution and signoff.

## Repeats, operational controls and failure taxonomy

No paid inference occurs at G0. D017 designates OpenRouter for the initial
authorized application trials, subject to a cumulative $10 USD initial cap
and a separate limited key provided by the owner when needed. D021 clears
independently generated synthetic inputs only for these cloud trials.
Development gets first spend under a preregistered allocation. Reserve
calibration, authorized holdout and repeat budgets before launching.
Use current provider/model/routing settings and verified price units to bound
input and output cost, including image tokens and possible failed attempt
charges. Stop before the next scheduled attempt could exceed the cap
after accounting for incurred and in-flight spend. Pause if costs cannot
be bounded, prices change unexpectedly or the allocation is exhausted.
Obtain owner approval before exceeding the initial cap. Never run an
unattended cost loop.

Score one preregistered first attempt per fixture/arm as primary.
On a budgeted representative subset, propose three total independent calls
per fixture/arm, with the initial call included. Freeze repeat fixture IDs,
seed mechanism if supported, allocation and stop criteria before calls.
Use new attempts for stochastic repeats. Report each repeat and variability,
including safety flips, elapsed times and costs. Never select the best
response. Disable hidden retries for first-pass accuracy. A separate
preregistered operational-retry experiment logs every attempt and scores
final results together with first-pass outcomes. Record timeouts, refusals,
schema errors, truncation and provider failures as typed failures. Preserve
partial records with errors and count incomplete/missing fields, records and
links against fixed denominators. Distinguish pipeline failures from known
invalid-source fixtures.

Cache actual immutable raw and normalized predictions, usage and failure
metadata under manifest authorization. Key by original bytes hash, exact
sent representations and OCR hash, provider/revision/endpoint/config,
prompt, schema, retry settings and repeat/seed identity. Hash canonical key
components, never secrets. Save scorer/rule/config hashes, run IDs, versions,
extractor, machine/dependency context and recorded timings. Use replay only
for fixed cached artifacts and mark origin run. A cache hit uses zero new
application calls and yields no fresh model latency or repeat. Keep original
live billing alongside zero incremental replay costs. Reconcile actual
request billing to the provider ledger, including failures. Report reported
and calculated amounts separately, with pricing date/currency and token
assumptions. Track local OCR and other compute, human effort, setup friction
and privacy exposure separately from token charges.

Assign the earliest supported error layer to each adjudicated failure episode
and record contributing layers when evidence allows. Preserve the raw view,
output and normalized artifact for review. A failure with unavailable artifacts
gets an unresolved layer rather than a guessed diagnosis.

| Layer | Examples |
|---|---|
| Perception | Wrong digit or glyph, clipped image, transposed table cells, missed row, hallucinated quotation or unreadable pixels |
| Interpretation | Correctly read amount given the wrong semantic role, skipped transaction, wrong entity, wrong sign inferred despite visible debit header |
| Schema/normalisation | Invalid typed output, malformed ISO date, decimal parse failure, lossy format mapping, lost ambiguity or omitted field during serialization |

Track pipeline/transport events separately, then map their visible effects
to the metrics. For example, a timeout can produce a surfaced failure and
field/transaction misses without establishing a perception failure. For
classification reporting, each layer count uses all adjudicated in-scope
failure episodes as the denominator and also gives the unresolved count
over that denominator. Report operational attempt failures separately.

## Contract gaps and freeze decisions

The following proposals require contract-owner review, impact and migration,
and owner approval before a shared contract change.

| Gap in draft contract or scorer inputs | Minimal proposal |
|---|---|
| VerifiedDocument carries external bundle IDs. The scorer needs the corresponding evidence items. References lack an explicit bundle namespace when the same ID exists in multiple bundles. | Add companion scorer input containing versioned bundles keyed by source/run. Require IDs to be unique within the per-source scoring index or use an explicit bundle-qualified reference when collisions are allowed. Keep core extraction unchanged when source-wide uniqueness is guaranteed. |
| Predicted rows and children have run-scoped IDs, optional pages and optional evidence. There is no common source occurrence locator to distinguish same-value rows. | Add an optional typed occurrence locator (representation plus page and line/row/text or region) when the representation provides it. Leave unsupported geometry unknown. |
| Whole-source failure and flags cannot say which absent row(s) a partial result raised for review. | Add an optional structured coverage/omission notice with page or row/region scope, completeness and visibility in the review artifact. Keep partial unverifiable scope explicit. |
| Currency assumptions appear as free-form status or explanation. Evaluation needs the typed applied value and authority. | Add a typed effective currency assumption with code, scope and policy/provenance while preserving the absent observation. |
| Routing uniqueness exists. The example bank result has strict decisions only, and evaluation needs complete policy coverage. | Add expected policy IDs to the evaluation run manifest and validate one versioned decision per record for each in evaluation mode.  |
| MatchLink status lacks proof that a confirmation followed an accepted human event. LinkDecisionEvent and revisions exist in ReviewState, outside the scorer inputs. Current snapshots can also lose original proposal status. | Require companion initial/final snapshots plus accepted review events and revision checks for the authority audit. Bind the confirmed link revision to its human event with an optional confirmation event reference if that association cannot be proved from the event trail. |
| Resolution records formula and field paths but no input revisions. | Attach optional input revision references or a revision-pinned verification artifact to derivations whose inputs can be corrected. |
| RunMeta exposes aggregate usage and time but cannot prove which attempts were billed, cache/hidden retry behavior or stage duration. | Add immutable companion attempt telemetry with attempt ID, cache origin, stage, timings, usage, cost basis and failure code. |

Before freeze, the owner approves acceptance and equivalence margins, the
minimum eligible denominator for any coverage claim, the role of false
proposals in D016, the eligible currency/attribution scope, scope boundaries
for flagged link cases, and the interpretation of a surfaced partial
failure after any contract revision. The owner approves split composition,
label-audit capacity, holdout custodian/setup, any renderer dependencies,
live request matrix, permitted routing settings and spend allocation.
Resolve the G0-06 contract impacts with the coordinator and adjudicate
scope for contextual/child/check/evidence automation. Freeze D012 policies
and scope exceptions together so the sole policy distinction is the
specified grounding requirement.

Use the draft smoke tests via `.venv/bin/python -m pytest tests/eval`.
The tests validate scorer behavior against synthetic contract payloads.
They provide no estimate of extraction, verification or business
performance. Synthetic results never represent real-world performance,
and zero observed errors never implies a zero error rate.
