# Database schema

SQLite in WAL mode with a busy timeout, managed with SQLAlchemy 2 and Alembic (migration `0001_initial_schema`, applied at startup). Foreign keys cascade on delete, so deleting a document removes everything that belongs to it. The file lives at `storage/app.db`.

```
documents 1 --- * document_pages
          1 --- * extracted_fields
          1 --- * document_chunks
          1 --- * chat_messages
app_settings (independent key/value)
```

## documents

| Column | Type | Notes |
|---|---|---|
| id | string(32) PK | UUID hex |
| original_filename | string(255) | display only |
| stored_filename | string(80) unique | random UUID name on disk |
| storage_path | string(300) | relative to the data folder |
| mime_type, file_size, page_count | | |
| document_type | string(40), indexed | invoice, form, university_document, academic_transcript, certificate, business_document, other |
| classification_confidence | float | relative match score (softmax), not calibrated |
| classification_detail | JSON | method, blended/rule/embedding scores, matched evidence, `status` (`confident`, `uncertain`: weak score or a runner-up within 0.08, `abstained`: no type convincing, so `other`), `margin`, `confidence_kind: heuristic` |
| summary, keywords | text, JSON | grounded summary and top terms |
| text_source | string(10) | native, ocr or mixed |
| ocr_confidence | float | mean word confidence 0-100 (OCR pages only) |
| status | string(12), indexed | uploaded, processing, completed, failed |
| processing_stage | string(16) | queued, preprocessing, ocr, classification, extraction, indexing, done |
| stage_timings | JSON | stage -> milliseconds |
| error_message, attempts | | readable failure reason; processing attempts (max 3 on restart recovery) |
| uploaded_at (indexed), processing_started_at, processed_at (indexed), processing_ms | | UTC. `processing_ms` is only meaningful for completed runs; analytics averages ignore the rest |

## document_pages (unique document_id + page_number)

| Column | Notes |
|---|---|
| text | full page text in reading order |
| width, height | pixel size of the original-frame render that all boxes are normalised to |
| source | native or ocr |
| ocr_confidence, word_count | |
| page_metadata | JSON: preprocessing steps and measured metrics, page segmentation mode, image variant used, every OCR attempt with its mean confidence |
| layout | JSON (deferred): lines and words with normalised boxes (0..1, original frame) and confidences |

## extracted_fields

| Column | Notes |
|---|---|
| name, label | machine key (`invoice_number`) and display label |
| group | core (the document type's fields), entity (dates, amounts, emails, organisations, sections, topics) or table (course rows) |
| value, original_value | current value (possibly user-corrected) and the extracted value |
| items | JSON: rows of a table field or the members of an entity list |
| confidence | float or null: strategy weight times OCR quality. A labelled **heuristic**, not a probability |
| ocr_quality | float 0..1 or null: mean OCR word confidence of the words that support the value (1.0 for native text; for table fields the mean over the course rows) |
| state | `extracted`, `low_quality` (supporting words read poorly or heuristic confidence < 0.5), `ambiguous` (the same label found different values; see `alternatives`), `missing`, `corrected` (edited by the user) |
| alternatives | JSON list of other candidate values when `state` is `ambiguous` |
| source_page, supporting_text | evidence |
| extraction_method | how the value was found: `label-same`, `label-right`, `label-below` (value next to a label), `header-*` and `*-pattern` (header position or phrase pattern), `table-rows`, `layout-prominent`, `transformer-qa` (QA fallback), `not-found` |
| boxes | JSON list of `{page, x0, y0, x1, y1}` normalised boxes |
| is_edited, position, updated_at | |

A value that is not in the document is stored as `null` with method `not-found`; it is never guessed.

## document_chunks

`page_number`, `chunk_index`, `text`, `line_start`, `line_end` (the lines of the page the chunk covers), `embedding_ref` (row in the document's FAISS index), `boxes` (line boxes, used to highlight evidence).

## chat_messages

`document_id`, `role` (user or assistant), `content`, `created_at`, `sources` (JSON list of evidence: document, page, text, boxes, answer span, field name, retrieval score) and `meta` (JSON: answerable, method, kind, span score and `score_kind`, retrieval score, reason, `abstain_code`, `uses_correction`, `needs_clarification`, `clarification`, elapsed ms). `created_at` is indexed (analytics range). Conversation context is per document and is deleted when the document is reprocessed.

## app_settings

`key` (PK) and a JSON `value`: display_name, default_view, preprocessing (auto/off), ocr_psm (3/4/6), qa_field_fallback, show_ocr_boxes, retrieval_min_similarity, qa_min_score.

## Files outside the database

| Path | Content |
|---|---|
| `storage/uploads/<id>.<ext>` | the original upload |
| `storage/processed/<id>/page_N.png` (and gray/binary variants) | corrected page images, kept for the Processed view |
| `storage/vector_store/<id>.faiss` | one inner-product FAISS index of the document's chunk embeddings |

Deleting a document removes the row (cascade), the upload, the processed folder and the index. A startup sweep removes any of these that have no row.
