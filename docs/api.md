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
| `GET /documents/{id}/fields` | All fields with value, confidence and level (high/medium/low/none), page, supporting text, method, boxes. |
| `PATCH /documents/{id}/fields/{fid}` | `{"value": "..." }` corrects a core field (null clears it). Table and entity groups are read-only. |
| `POST /documents/{id}/fields/{fid}/revert` | Restore the extracted value. |

## Assistant

| Method and path | Purpose |
|---|---|
| `POST /documents/{id}/ask` | `{"question": "..."}` -> `{user_message, assistant_message}`. The assistant message has `content`, `sources` (evidence with page, text, boxes and answer span) and `meta` (answerable, method, kind, span score, retrieval score, reason, elapsed ms). When the answer is not in the document, `meta.answerable` is false, `content` says so and `sources` holds the closest passages. |
| `GET /documents/{id}/chat` / `DELETE` | History for this document / clear it. |
| `GET /documents/{id}/suggestions` | Suggested questions that fit the document type and its extracted fields. |

## Statistics, settings, system

| Method and path | Purpose |
|---|---|
| `GET /stats/overview` | Counts, success rate, average processing time, week-over-week uploads. |
| `GET /stats/analytics?days=` | Time series and distributions used by the Analytics page. |
| `GET /settings`, `PUT /settings`, `POST /settings/reset` | Runtime preferences and thresholds (validated; unknown keys rejected). |
| `GET /system/models`, `POST /system/models/{key}/warmup` | Model status (ocr, embedding, qa) and explicit load. |
| `GET /system/info` | Versions, paths, storage breakdown, limits. |
| `GET /health` | Liveness. |

## Answer routing

`POST /ask` tries, in order: **summary** intent, **list** intents (dates, courses, amounts, organisations, form fields, sections), **field** intents (a regex match, then an embedding fallback with similarity >= 0.72), and otherwise **retrieval + extractive QA**. `meta.method` tells which route answered: `summary`, `list`, `extracted-field`, `transformer-qa`. Only `transformer-qa` carries a span score; the UI labels it "model score".
