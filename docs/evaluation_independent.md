# Independent evaluation

Generated 2026-12-19T11:51:50 by `python -m evaluation.run_independent`. 11 documents (4 degraded scans, the rest native PDFs), written as a separate set with its own organisations, labels, layouts and sentences. Details and limits: `backend/evaluation/independent_set.py`.

**Read this first.** The set is synthetic and was written by the same author as the code, so it is independent in templates and wording, not in authorship. It is small; differences of a few points are noise. The application ran with its shipped thresholds and nothing was tuned on this set. The first run is frozen in `backend/evaluation/frozen/independent_first_run.json`; if code was changed after seeing a run, later numbers are no longer independent. No accuracy claim about real-world documents follows from it.

## First run (frozen) versus this run

The first run found real defects, which were then fixed in the code: an embedding-matched question was answered from a field without the document text agreeing with it, a wrong passage could be preferred over the one that shares the question's words, spans were cut inside numbers (`5,494` for `5,494.80`), number words (`ninety days`, `four`) failed the quantity check, spans running across table cells were accepted, and the intents for `amount payable` and certificate numbers were missing. **Because those fixes were made after seeing the first run, this run is no longer an independent measurement**; it shows the fixes work on the documents that exposed them, not that the system generalises. The first-run figures are the independent ones.

| Measure | First run (independent) | After fixes (not independent) |
|---|---|---|
| Classification accuracy | 1.0 | 1.0 |
| Extraction F1 (precision / recall) | 0.792 (0.833 / 0.755) | 0.792 (0.833 / 0.755) |
| Answerable: coverage / accuracy / precision when answered | 0.84 / 0.76 / 0.905 | 0.88 / 0.84 / 0.955 |
| False answers on absent-field and cross-type questions | 3 of 26 | 2 of 26 |
| Citation correct (of answered) | 0.952 | 0.955 |

## Classification

11 documents, accuracy **1.0** (native 1.0, scans 1.0); 2 flagged uncertain or abstained. Confusions: none.

| Type | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| invoice | 1.0 | 1.0 | 1.0 | 2 |
| form | 1.0 | 1.0 | 1.0 | 2 |
| university_document | 1.0 | 1.0 | 1.0 | 1 |
| academic_transcript | 1.0 | 1.0 | 1.0 | 2 |
| certificate | 1.0 | 1.0 | 1.0 | 2 |
| business_document | 1.0 | 1.0 | 1.0 | 1 |
| other | 1.0 | 1.0 | 1.0 | 1 |

## Field extraction

Overall precision 0.833, recall 0.755, F1 0.792 (TP 40, FP 8, FN 13). Wrong values: 8, of which 5 were flagged low-quality or ambiguous.

| Slice | Precision | Recall | F1 | TP | FP | FN |
|---|---|---|---|---|---|---|
| source: native | 0.944 | 0.944 | 0.944 | 34 | 2 | 2 |
| source: scan | 0.5 | 0.353 | 0.414 | 6 | 6 | 11 |
| type: invoice | 0.615 | 0.571 | 0.593 | 8 | 5 | 6 |
| type: academic_transcript | 0.923 | 0.75 | 0.828 | 12 | 1 | 4 |
| type: certificate | 0.857 | 0.75 | 0.8 | 6 | 1 | 2 |
| type: university_document | 1.0 | 1.0 | 1.0 | 5 | 0 | 0 |
| type: form | 0.875 | 0.875 | 0.875 | 7 | 1 | 1 |
| type: business_document | 1.0 | 1.0 | 1.0 | 2 | 0 | 0 |
| type: other | 0.0 | 0.0 | 0.0 | 0 | 0 | 0 |
| field: academic_term | 1.0 | 1.0 | 1.0 | 1 | 0 | 0 |
| field: buyer_name | 0.5 | 0.5 | 0.5 | 1 | 1 | 1 |
| field: certificate_number | 1.0 | 1.0 | 1.0 | 1 | 0 | 0 |
| field: certificate_title | 1.0 | 1.0 | 1.0 | 1 | 0 | 0 |
| field: courses | 1.0 | 0.714 | 0.833 | 5 | 0 | 2 |
| field: credit_hours | 1.0 | 1.0 | 1.0 | 1 | 0 | 0 |
| field: date_of_birth | 1.0 | 1.0 | 1.0 | 2 | 0 | 0 |
| field: due_date | 1.0 | 1.0 | 1.0 | 2 | 0 | 0 |
| field: effective_date | 1.0 | 1.0 | 1.0 | 1 | 0 | 0 |
| field: email | 0.5 | 0.5 | 0.5 | 1 | 1 | 1 |
| field: expiration_date | 0.0 | 0.0 | 0.0 | 0 | 0 | 1 |
| field: faculty | 1.0 | 1.0 | 1.0 | 2 | 0 | 0 |
| field: form_title | 1.0 | 1.0 | 1.0 | 1 | 0 | 0 |
| field: full_name | 1.0 | 1.0 | 1.0 | 2 | 0 | 0 |
| field: gpa | 1.0 | 1.0 | 1.0 | 3 | 0 | 0 |
| field: invoice_date | 0.5 | 0.5 | 0.5 | 1 | 1 | 1 |
| field: invoice_number | 0.5 | 0.5 | 0.5 | 1 | 1 | 1 |
| field: issue_date | 1.0 | 1.0 | 1.0 | 2 | 0 | 0 |
| field: issuing_organization | 0.0 | 0.0 | 0.0 | 0 | 1 | 1 |
| field: national_id | 1.0 | 1.0 | 1.0 | 1 | 0 | 0 |
| field: recipient_name | 1.0 | 1.0 | 1.0 | 2 | 0 | 0 |
| field: reference_number | 1.0 | 1.0 | 1.0 | 1 | 0 | 0 |
| field: seller_name | 1.0 | 1.0 | 1.0 | 1 | 0 | 0 |
| field: student_id | 1.0 | 0.667 | 0.8 | 2 | 0 | 1 |
| field: student_name | 0.5 | 0.5 | 0.5 | 1 | 1 | 1 |
| field: subtotal | 0.5 | 0.5 | 0.5 | 1 | 1 | 1 |
| field: tax_amount | 0.0 | 0.0 | 0.0 | 0 | 1 | 1 |
| field: total_amount | 1.0 | 0.5 | 0.667 | 1 | 0 | 1 |
| field: university_name | 1.0 | 1.0 | 1.0 | 2 | 0 | 0 |

Wrong values:

- inv_ledger / tax_amount: got `674.80`, wanted `674.80 EGP` (state extracted)
- inv_scan / invoice_number: got `INVOICE`, wanted `DOS-20417` (state low_quality)
- inv_scan / invoice_date: got `3 December 2026`, wanted `3 November 2026` (state extracted)
- inv_scan / buyer_name: got `” a`, wanted `Sphinx Printing House` (state low_quality)
- inv_scan / subtotal: got `2`, wanted `3,800.00 EGP` (state low_quality)
- tr_scan / student_name: got `"Student a oe vant oo oo Student`, wanted `Mariam Gaber` (state low_quality)
- cert_prose / issuing_organization: got `ALEXANDRIA INSTITUTE`, wanted `Alexandria Institute for Data Science` (state extracted)
- form_scan / email: got `tarek.elsayed@exampie.org`, wanted `tarek.elsayed@example.org` (state low_quality)

Missed fields:

- inv_scan / total_amount: wanted `3,800.00 EGP`
- tr_scan / student_id: wanted `40228816`
- cert_scan / expiration_date: wanted `21 April 2028`

## Assistant

Answerable questions: 25. **Coverage** (answered) 0.88; **accuracy** over all questions 0.84; **precision when answered** 0.955; **citation correct** (cited text contains the answer and the page is right) for 0.955 of answered; answers with highlight boxes 1.0. 'Correct' means the expected text appears in the answer; no person judged it.

| Slice | Questions | Coverage | Accuracy | Precision when answered |
|---|---|---|---|---|
| source: native | 20 | 0.9 | 0.9 | 1.0 |
| source: scan | 5 | 0.8 | 0.6 | 0.75 |
| type: invoice | 6 | 0.833 | 0.667 | 0.8 |
| type: form | 3 | 1.0 | 1.0 | 1.0 |
| type: university_document | 2 | 1.0 | 1.0 | 1.0 |
| type: academic_transcript | 4 | 1.0 | 1.0 | 1.0 |
| type: certificate | 4 | 0.75 | 0.75 | 1.0 |
| type: business_document | 4 | 0.75 | 0.75 | 1.0 |
| type: other | 2 | 1.0 | 1.0 | 1.0 |
| wording: field-wording | 12 | 0.917 | 0.833 | 0.909 |
| wording: free-form | 10 | 0.9 | 0.9 | 1.0 |
| wording: paraphrase | 3 | 0.667 | 0.667 | 1.0 |

Answers by route: {'extracted-field': 12, 'transformer-qa': 10}.

Absent-field and cross-type questions: 26, correctly declined 24, **false answers 2**. Decline reasons: {'no_related_passage': 16, 'unsupported_terms': 3, 'low_model_score': 2, 'conflicting_evidence': 2, 'type_mismatch': 1}.

- false answer in cert_prose: *Who signed the certificate?* -> `Omar Fathy Barakat` (extracted-field)
- false answer in cert_scan: *What is the certificate number?* -> `CERTIFICATE` (transformer-qa)

Ambiguous questions: 2, asked for clarification 2, answered anyway 0.

Answerable questions that were declined:

- inv_ledger: *Who pays this invoice?* (type_mismatch)
- cert_scan: *When does it expire?* (no_related_passage)
- biz_mou: *How much notice is needed to terminate the agreement?* (type_mismatch)

Wrong answers:

- inv_scan: *What is the invoice number?* -> `INVOICE` (extracted-field)

Runtime 0.5 minutes.
