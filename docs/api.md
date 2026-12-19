# API

Base path `/api`. JSON in and out, except uploads (multipart) and file/image endpoints. Interactive reference: `/docs` (Swagger UI) and `/openapi.json`. The TypeScript contract is `frontend/src/types/api.ts`.

Errors always look like `{"error": {"code": "...", "message": "..."}}` with an appropriate status: 404 not found, 409 conflict (already processing), 413 file too large, 415 unsupported file, 422 validation, 500 unexpected (generic message, logged).

## Documents

| Method and path | Purpose |
|---|---|
| `POST /documents` | Upload one file (`file` form field). Validates extension, MIME type, magic bytes, size, readability, encryption. Returns 201 with the document (status `uploaded`) and queues it. |
| `GET /documents` | List. Query: `search` (file name, summary, field values, page text), `type`, `status`, `sort` (`uploaded_at`, `name`, `type`, `size`), `order`, `page`, `page_size`. |
| `GET /documents/{id}` | Detail: classification detail (method, rule and embedding scores, evidence, and `shares`: each type's relative share of the match, which sums to 1 and is not a probability), stage timings, pages with preprocessing metadata. |
| `DELETE /documents/{id}` | Remove the document, its file, processed images, rows and index (204). |
| `POST /documents/bulk-delete` | `{"ids": [...]}` -> `{"deleted": n}`. |
| `GET /documents/{id}/status` | Pipeline state for polling: five stages with state (pending, active, done, skipped, failed), duration and note; progress 0..1. |
| `POST /documents/{id}/reprocess` | Run the pipeline again (409 if already queued or running). |
| `GET /documents/{id}/file` | The original upload. |
| `GET /documents/{id}/thumbnail` | JPEG thumbnail of page 1. |
| `GET /documents/{id}/pages` | Page summaries. |
| `GET /documents/{id}/pages/{n}` | Page text and lines with boxes; `?words=true` adds word boxes and confidences. |
| `GET /documents/{id}/pages/{n}/image` | Page image: `variant=original` or `processed`, `w` = target width. Processed is 404 for native-text pages. |
| `GET /documents/{id}/text` | The full recognized text. |

## Fields

| Method and path | Purpose |
|---|---|
| `GET /documents/{id}/fields` | All fields with value, `items` (structured rows or list members), page, supporting text, method, boxes and four separate quality signals: `confidence` / `confidence_level` (a **heuristic**, `confidence_kind` is always `heuristic`), `ocr_quality` (0..1, mean OCR word confidence of the supporting words only, kept apart from confidence), `state` (`extracted`, `low_quality`, `ambiguous`, `missing`, `corrected`) and `alternatives` (other candidate values when `state` is `ambiguous`). Table rows carry their own `page`, `box`, `text` and `ocr_quality`. |
| `PATCH /documents/{id}/fields/{fid}` | `{"value": "..." }` corrects a core field (null clears it). Table and entity groups are read-only. |
| `POST /documents/{id}/fields/{fid}/revert` | Restore the extracted value. |

## Assistant

| Method and path | Purpose |
|---|---|
| `POST /documents/{id}/ask` | `{"question": "..."}` -> `{user_message, assistant_message}`. The assistant message has `content`, `sources` (evidence with page, text, boxes and answer span) and `meta` (`answerable`, `method`, `kind`, `score` + `score_kind`, `retrieval_score`, `reason`, `abstain_code`, `uses_correction`, `needs_clarification`, `clarification`, `elapsed_ms`). `sources` items also carry `field_label`, `claim` (the summary claim that evidence supports), `corrected` / `original_value` (a user correction versus what the document says) and `ocr_quality`. When the answer is not in the document, `meta.answerable` is false, `content` says so, `meta.abstain_code` says why (`no_related_passage`, `low_model_score`, `type_mismatch`, `unsupported_terms`, `low_ocr_quality`, `conflicting_evidence`, `no_document`) and `sources` holds the closest passages. When the question could mean several fields, `meta.method` is `clarification`, `content` asks which one and `meta.clarification` lists concrete questions to ask instead. `meta.score` is the QA model's own span score (`score_kind: model_span_score`); it is not a probability that the answer is correct. `answerable: true` means an answer with evidence was returned, not that it is correct. |
| `GET /documents/{id}/chat` / `DELETE` | History for this document / clear it. |
| `GET /documents/{id}/suggestions` | Suggested questions that fit the document type and its extracted fields. |

## Statistics, settings, system

| Method and path | Purpose |
|---|---|
| `GET /stats/overview` | Counts, success rate, average processing time, week-over-week uploads. |
| `GET /stats/analytics?days=` | Everything on the Analytics page, for one range (7 to 180 days, default 30). **Every block except `lifetime` and `evaluation` follows the range**: documents are included by upload time (`range.basis = uploaded_at`) and assistant messages by the time they were asked. Blocks: `totals` (range), `lifetime`, `uploads_over_time`, `type_distribution`, `stage_durations` and `processing_time_distribution` (completed runs only), `failures_by_stage`, `ocr_confidence_distribution`, `page_sources`, `extraction_by_type` (coverage and low-quality/ambiguous counts), `field_states`, `field_confidence` (heuristic), `assistant` (answered / declined / clarifications / reasons; none of these is correctness) and `evaluation` (labelled results from the evaluation files, the only place correctness appears). `definitions` repeats the wording. `storage_bytes` is the size of the original uploads (alias `upload_bytes`). |
| `GET /settings`, `PUT /settings`, `POST /settings/reset` | Runtime preferences and thresholds (validated; unknown keys rejected). |
| `GET /system/models`, `POST /system/models/{key}/warmup` | Model status (ocr, embedding, qa) and explicit load. |
| `GET /system/info` | Versions, paths, storage breakdown, limits. |
| `GET /health` | Liveness. |

## Answer routing

`POST /ask` tries, in order: **summary** intent, **list** intents (dates, courses, amounts, organisations, form fields, sections), **field** intents (a regex match, then an embedding fallback with similarity >= 0.72), and otherwise **retrieval + extractive QA**. `meta.method` tells which route answered: `summary`, `list`, `extracted-field`, `transformer-qa`, or `clarification`. Only `transformer-qa` carries a span score; the UI labels it "model score".

Details of the evidence-first flow:

- **Summary** answers are rebuilt claim by claim from the current field values (so a user correction is never contradicted by a stale stored summary) and every claim cites its own field, page and boxes. Unstructured documents get an extractive summary whose sentences each cite the passage they were copied from. Editing or reverting a field also regenerates the stored `summary`.
- **Field** questions answer from the current value (the user's correction if there is one; the evidence then shows the document's original value). If several fields could answer ("What is the total tax?", a bare "What is the date?" with several date fields, several fields of one intent holding different values) the assistant asks which one is meant instead of taking the first.
- **Retrieval** is hybrid (dense MiniLM similarity plus lexical stem overlap over every chunk). Chunks that start inside a table or section carry the nearest heading or table header as embedding-only context, and table rows are kept together where they fit. A previous question is added to retrieval only when the new one cannot stand alone ("and the ID?", pronouns with little content of its own).
- **Abstention** gates: retrieval similarity, model span score, answer-type check, key-term support, span inside its cited chunk, OCR quality of the page (< 50 declines), and disagreement between passages. All thresholds are hand-set, not calibrated on independent labelled data.
- Reprocessing, and any processing failure, removes every derived result (pages, fields including corrections, chunks, vector index, summary, chat), so nothing stale or partial stays visible. A failed document keeps the stage that was running for the failure statistics.
