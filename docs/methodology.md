# Methodology

This document describes how each stage works and why. Measured results are in `docs/evaluation.md`.

## 1. PDF and file handling

- A PDF page is first read through its **native text layer** (PyMuPDF words with boxes). The layer counts as usable when the page has at least 40 characters, at least 8 words and an alphanumeric ratio of at least 0.5. Only pages that fail are rendered (200 dpi) and OCR'd, so a mixed PDF is handled page by page and a digital PDF never pays for OCR.
- Page rotation stored in the PDF is applied before boxes are normalised, so overlays line up with what the viewer draws.
- Encrypted, corrupt, empty or oversized files are refused at upload with a reason.

## 2. Image preprocessing

Preprocessing is **measured and conditional**, not a fixed filter chain. `analyze()` computes noise level, illumination unevenness, contrast, skew angle and whether a document quadrilateral is visible; each correction runs only when its metric justifies it, and the steps applied are stored in the page metadata and shown in the UI.

| Step | Trigger and method |
|---|---|
| Resize | Upscale small images toward a size where Tesseract reads well; cap very large ones |
| Orientation | Tesseract OSD; accepted only at confidence 2 or higher; rotates by 90 degree steps |
| Perspective | A document quadrilateral is found by contour analysis and warped to a rectangle (photos); only applied when a clear quadrilateral exists |
| Deskew | Skew angle estimated from the ink distribution; the page is rotated by the measured angle |
| Denoising | Non-local means or a median filter, depending on how high the measured noise is |
| Illumination | Background estimation and division when unevenness is high (shadows) |
| Contrast | CLAHE when contrast is low |
| Binarisation | A **binary** variant is produced (adaptive Gaussian threshold when the page is unevenly lit or noisy, Otsu otherwise); the **gray** variant is always kept |

Every geometric step contributes to one cumulative 3x3 **homography**. OCR boxes are mapped back through its inverse, so every word, line, field and evidence box is expressed as 0..1 coordinates in the **original** page frame.

## 3. OCR

Tesseract 5 (LSTM engine, `--oem 1`, `preserve_interword_spaces=1`) behind an `OCREngine` interface.

- **OCR-in-the-loop variant choice.** The preferred variant (gray or binary, chosen from the measured noise and lighting) is read first. If its mean word confidence is below 70 or it found fewer than five words, the other variant is read too and the one with the higher **quality** wins. Quality is the sum of the confidences of the words recognised at 50 or above, divided by 100, so it rewards reading more text confidently. If the mean confidence is still below 70, a single-block read (page segmentation mode 6) is tried and kept only when its quality is more than 5 percent higher.
- **Unread-ink check.** Tesseract's automatic page segmentation can drop a whole column of a table while staying confident. After reading, the share of the page's ink (connected components, by area) that lies outside every recognised word box is computed. If it exceeds 8 percent, segmentation modes 4 and 6 are tried and accepted only when they read clearly more confident text (quality at least 3 percent higher) **without** losing more than 3 points of mean confidence. The confidence condition was added after a measured regression: on photographs the other modes add background-noise words, which raised the quality score while accuracy fell.
- Tokens that contain no letter or digit (stray punctuation, scanning specks) are dropped, except common symbols such as `$`, `%` and `&`.

## 4. Layout reconstruction

Tesseract's own blocks often separate a label from its value on forms. Lines are therefore **rebuilt geometrically** (visual rows in the deskewed frame) so that labels and values on the same row share a line. A gap wider than 1.4 line heights splits a line into **cells**, rendered as a double space in the line text; this lets the extractor tell `Invoice Number:  INV-2026-9737` (two cells) from prose. Genuine multi-column prose is detected and keeps the engine's block order instead.

## 5. Document classification

Not a trained model. Two signals are blended:

1. **Rules**: weighted regular expressions per type over the text (for example "invoice number", "bill to", "subtotal" for invoices).
2. **Zero-shot embedding similarity**: cosine similarity between the document text embedding (MiniLM) and a short prototype description of each type.

Blend 0.65 rules + 0.35 embedding. Form button captions printed on a fillable PDF ("Reset Form", "Save Form", "Print Form", "Submit", "Email Form") are removed before scoring, because they say nothing about the document type. Purchase orders count as invoices (a "purchase order" phrase and "vendor" / "ship to" are invoice evidence). If the best score is below 0.22, or the embedding prefers "other" while rules are weak, the document is classified as **other** (abstention). The reported confidence is a softmax (temperature 0.1) over the blended scores: a **relative match score, not a calibrated probability**, and the UI says so.

Why not train? No labelled real documents were available. A classifier trained on the synthetic generator would only learn the generator, and its accuracy would say nothing about real documents.

## 6. Information extraction

Per type, a set of fields is extracted with **label/value association over cells**. Strategies, each with a fixed weight (a field's rule tries them in the order that suits it):

| Strategy | Weight | Example |
|---|---|---|
| value in the same cell as the label | 0.95 | `Invoice Date: March 16, 2026` |
| value in the cell to the right | 0.93 | `Invoice Number:   INV-2026-9737` |
| phrase pattern (no label) | 0.88 | `... confirm that Faris Hakim ...` |
| value below the label | 0.85 | label on one line, value on the next |
| header position | 0.80 | company name at the top of an invoice |
| largest text | 0.55 | last-resort header heuristic |

Template scaffolding is not data. Placeholder text such as `<Company Name>`, `[Your Name]`, `{{date}}` or the format hint `mm/dd/yyyy` is detected and never reported as a value, a heading, an entity or a keyword. Generic words that only head a block ("Information", "Details", "Name", "Address") are not accepted as a value either, and the scan moves on to the next occurrence of the label. A line of small capital captions sitting above a larger value line ("VENDOR NAME" over "ABC Office Supplies") is recognised as a caption row, so the caption is not read as the value of the label to its left and the value below it is used instead. A percentage cell next to a bare number ("Taxes (%)  12  37.92") is skipped so the amount, not the rate, is read as the tax. Section headings must be a single run of text: table cells, addresses, amounts and small captions are not headings. Main topics are built only from words that sit next to each other in one phrase, so words in neighbouring table cells or on both sides of a comma are never joined.

Guards: a right-hand cell that ends with a colon or starts with a label word is not taken as a value (so `Bill To:` next to `Invoice Number:` is not misread); values are validated against type patterns (dates, money, IDs, names); totals are distinguished from subtotals and line totals.

**Confidence** = strategy weight x an OCR quality factor from the line's word confidences. It is a heuristic and the UI labels it as one. If no rule finds a field, the transformer QA model is asked as a **fallback** (setting `qa_field_fallback`); its span is accepted only when its probability is at least 0.30 and it has at most 8 words, and the confidence is 0.8 x the span probability. A field that is still not found is stored as `null`; values are never invented.

Beyond the type's own fields the system extracts generic entities (dates, amounts, emails, phones, organisations), the section headings and the main topics, each with page and boxes. Course tables on transcripts are parsed row by row (code, title, credits, grade, term).

A **grounded summary** is built from the extracted fields for invoices, transcripts, university documents, certificates and forms; other documents get an extractive summary (the sentences closest to the centroid of the sentence embeddings). It never contains text that is not in the document.

## 7. Chunking, embeddings and retrieval

- **Chunks** are line-aware: about 90 words (maximum 140), never splitting a line, with a one-line overlap, and they remember page, line range and line boxes so evidence can be highlighted.
- **Embeddings**: `sentence-transformers/all-MiniLM-L6-v2` (384 dimensions), L2-normalised.
- **Index**: one FAISS `IndexFlatIP` (exact inner product = cosine) per document, stored in `storage/vector_store/<id>.faiss`.
- **Search score** = cosine similarity + 0.08 x the share of the question's content words found in the chunk (a small lexical boost that helps exact terms such as codes).

## 8. Question answering

Routing order, so the best-suited component answers:

1. **Summary** intent ("what is this document about") -> the stored grounded summary.
2. **List** intents ("list the dates", "which courses") -> the extracted lists, one line per item with its page.
3. **Field** intent -> the extracted field's **current** value (including user corrections). Matching is by regular expression first, then by embedding similarity of the question to field descriptions (threshold 0.72).
4. **Retrieval + extractive QA**: the top chunks are retrieved, each is read by `distilbert-base-cased-distilled-squad` with a sliding window (384 tokens, stride 128) over long passages, and the best span (score = P(start) x P(end)) wins.

**Abstention.** A SQuAD-v1 model always returns a span and has no "no answer" output, so abstention is built around it:

- retrieval cosine of the best chunk must reach a threshold (default 0.20);
- the span must pass a **type check** (a "when" question needs a date or year; a "how much / how many" question needs a digit; a money question needs a currency marker in the answer or passage; a "who" question needs a capitalised name);
- at least one **key term of the question** must occur in the passage, unless the passage is very similar to the question (cosine 0.45 or more, for paraphrases);
- the span probability must reach a threshold (the application ships with **0.10**; the evaluation's dev sweep picked 0.0 because the score separates answerable from unanswerable questions poorly, and both settings were measured on the held-out questions, see `docs/evaluation.md`).

When any check fails the assistant says it could not find the answer, explains why, and shows the closest passages. Every answer carries its **evidence**: page, the passage with the answer span marked, and the boxes to highlight. The number labelled "model score" is the span probability, not a calibrated confidence.

**Conversation context.** A question is treated as a follow-up only when it cannot stand alone: three words or fewer, an explicit continuation ("and ...", "what about ...", "also ..."), or a pronoun reference in a short question. Then the previous user question is prepended to the **retrieval** query (the type and support checks still use the question as asked). A short but complete question is deliberately not a follow-up: an earlier version used a five-word rule and let an unrelated previous question pull a wrong passage into retrieval. History is stored per document.

## 9. Known methodological limits

- Rules and templates were written by one author against synthetic documents; real-world layouts will expose gaps.
- Classification confidence, extraction confidence and the QA score are uncalibrated.
- English only (`eng` OCR data, English models). No handwriting.
- Extractive QA only: it can return a span that exists in the document, never a synthesised answer, so questions that need arithmetic or combination of facts are not answered by the model path.
