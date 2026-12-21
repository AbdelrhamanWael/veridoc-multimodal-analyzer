# Veridoc Live Defense Demo Guide (`demo_docs/`)

## 1. `01_student_registration_form.png`
- **Best Tab:** `Rules` + `LayoutLMv3`
- **What it demonstrates:** Clean scanned form where both `Rules` and `LayoutLMv3` extract structured key-value pairs.
- **Chat QA:** `What is this document about?` / `What is the applicant's full name?`

## 2. `02_sample_invoice.pdf`
- **Best Tab:** `Rules` + `LayoutLMv3` (Multi-row Table)
- **What it demonstrates:** Crisp native PDF invoice with 5 line items grouped into a complete `LayoutLMv3` table plus 7 paired fields.
- **Chat QA:** `What is the invoice number?` / `What is the total amount?`

## 3. `03_academic_transcript.pdf`
- **Best Tab:** `Rules` + `LayoutLMv3` + `Chat`
- **What it demonstrates:** Academic transcript with tabular course rows, grades, credit hours, and GPA.
- **Chat QA:** `What is the student's GPA?` / `List all courses.`

## 4. `04_certificate_sample.png`
- **Best Tab:** `Rules` + `LayoutLMv3`
- **What it demonstrates:** Clean certificate image with OCR + field extraction + citation jump.
- **Chat QA:** `Who issued this certificate?` / `When does it expire?`

## 5. `05_unseen_lab_or_fitness_report.png`
- **Best Tab:** `LayoutLMv3` (vs `Rules` abstention)
- **What it demonstrates:** Unseen template where `Rules` abstains (`other`, `0` fields) while `LayoutLMv3` extracts `HEADER`, `QUESTION`, and `ANSWER` pairs.
- **Chat QA:** `What is the resting heart rate?` / `Which airline operated the flight?`

## 6. `06_signed_contract_with_stamp.png`
- **Best Tab:** `Combined AI` (YOLO + HSV + LayoutLMv3 + IoU Overlap)
- **What it demonstrates:** Handwritten signature, round red stamp overlapping approval text, and yellow highlighter marks. Triggers HSV ink detection, YOLO signature/stamp detection (when `best.pt` is present), and `IoU` overlap warnings.
- **Chat QA:** `What is the contract value?` / `What are the payment terms?`

## 7. `07_highlighted_invoice_scan.png`
- **Best Tab:** `Combined AI` + `Rules`
- **What it demonstrates:** Scan-style invoice with a red `PAID` stamp and yellow highlighter over `Total Amount: $1,496.00` — tests HSV colored-ink suppression before OCR.
- **Chat QA:** `What is the total amount?` / `What is the invoice number?`

## 8. `08_long_multi_section_form.png`
- **Best Tab:** `LayoutLMv3` + `Combined AI`
- **What it demonstrates:** Dense multi-section form with key-value fields, a 4-row budget table, and a signature block at the bottom.
- **Chat QA:** `What is the ethics approval code?` / `What is the project duration?`

## 9. `09_certificate_with_seal.png`
- **Best Tab:** `Combined AI` + `LayoutLMv3`
- **What it demonstrates:** Formal certificate with a blue `VERIFIED` seal and handwritten signature line.
- **Chat QA:** `Who issued this certificate?` / `What is the certificate number?`
