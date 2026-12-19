"""A separate evaluation set that shares no template, wording or generated data with evaluation/synth.py.

Why it exists: the synthetic set in synth.py was written by the same author as the extraction rules, and its layout-C templates and
unanswerable questions were looked at while fixing the system, so it can only be used as a regression set. These documents use
different organisations, labels, page layouts and sentence wording, include multi-page documents (facts on later pages), degraded
scans, paraphrased questions, absent fields, cross-type questions and ambiguous questions.

Honest limits: it was still written by the same author as the code, it is small (see the report for exact counts) and it is
synthetic. It is meant to be run ONCE per code state at the shipped thresholds; nothing may be tuned against it. The first run is
frozen in evaluation/frozen/independent_first_run.json.

Spec of one document (dict):
  id, category, source ("native" | "scan:<kind>"), pages (list of pages; a page is a list of rows),
  fields {name: value | [course titles]}, qa [ {q, a:[accepted substrings], page, tag} ],
  unanswerable [questions absent from this document], ambiguous [questions that must trigger a clarification]
A row is a str (left aligned), or a list of (x, text) cells, or a tuple (text, size)."""
from __future__ import annotations

import io

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

TAG_FIELD, TAG_PARA, TAG_FREE = "field-wording", "paraphrase", "free-form"


def render(pages: list[list]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    for rows in pages:
        y = 790
        for row in rows:
            if isinstance(row, str):
                c.setFont("Helvetica", 11); c.drawString(60, y, row)
            elif isinstance(row, tuple):
                text, size = row
                c.setFont("Helvetica-Bold" if size >= 14 else "Helvetica", size); c.drawString(60, y, text); y -= size - 11
            else:
                c.setFont("Helvetica", 11)
                for x, t in row:
                    c.drawString(x, y, t)
            y -= 22
        c.showPage()
    c.save()
    return buf.getvalue()


CROSS = {  # a question belonging to a different document type: must be declined
    "invoice": "What is the student's GPA?", "academic_transcript": "What is the invoice number?",
    "certificate": "What is the total amount due?", "university_document": "What is the due date?",
    "form": "Which courses are listed?", "business_document": "What is the student ID?", "other": "What is the invoice number?",
}


def documents() -> list[dict]:
    docs: list[dict] = []

    # 1. invoice, native, two pages; the totals are on page 2 ------------------------------------------------------------
    docs.append({
        "id": "inv_ledger", "category": "invoice", "source": "native",
        "pages": [
            [("NORTHWIND LOGISTICS LLC", 16), ("TAX INVOICE", 13), "",
             [(60, "Document No"), (190, "NW-55812")], [(60, "Issued"), (190, "14 February 2026")],
             [(60, "Supplier"), (190, "Northwind Logistics LLC")], [(60, "Customer"), (190, "Helwan Trading Co.")],
             [(60, "Pay by"), (190, "31 March 2026")], "",
             [(60, "Description"), (300, "Qty"), (380, "Unit price"), (480, "Amount")],
             [(60, "Pallet freight Cairo to Aswan"), (300, "12"), (380, "250.00"), (480, "3,000.00")],
             [(60, "Cold storage, per week"), (300, "4"), (380, "455.00"), (480, "1,820.00")]],
            [[(60, "Subtotal"), (430, "4,820.00 EGP")], [(60, "VAT (14%)"), (430, "674.80 EGP")],
             [(60, "Amount payable"), (430, "5,494.80 EGP")], "",
             "Payment is accepted by bank transfer only.", "Late payments incur a charge of two percent per month."]],
        "fields": {"invoice_number": "NW-55812", "invoice_date": "14 February 2026", "due_date": "31 March 2026",
                   "seller_name": "Northwind Logistics LLC", "buyer_name": "Helwan Trading Co.", "subtotal": "4,820.00 EGP",
                   "tax_amount": "674.80 EGP", "total_amount": "5,494.80 EGP"},
        "qa": [{"q": "What is the amount payable?", "a": ["5,494.80"], "page": 2, "tag": TAG_FIELD},
               {"q": "Who pays this invoice?", "a": ["Helwan Trading"], "page": 1, "tag": TAG_PARA},
               {"q": "How are payments accepted?", "a": ["bank transfer"], "page": 2, "tag": TAG_FREE},
               {"q": "What charge applies to late payments?", "a": ["two percent"], "page": 2, "tag": TAG_FREE}],
        "unanswerable": ["Who is the truck driver?", "What is the delivery address?"],
        "ambiguous": ["What is the date?", "What is the total tax?"],
    })

    # 2. invoice, scanned (degraded), different labels -----------------------------------------------------------------
    docs.append({
        "id": "inv_scan", "category": "invoice", "source": "scan:photo",
        "pages": [[("DELTA OFFICE SUPPLIES", 16), ("INVOICE", 13), "",
                   [(60, "Invoice number"), (210, "DOS-20417")], [(60, "Invoice date"), (210, "3 November 2026")],
                   [(60, "Due date"), (210, "3 December 2026")], [(60, "Bill to"), (210, "Sphinx Printing House")], "",
                   [(60, "Description"), (330, "Qty"), (400, "Amount")],
                   [(60, "A4 paper, box of 5"), (330, "20"), (400, "860.00")],
                   [(60, "Toner cartridge"), (330, "3"), (400, "2,940.00")], "",
                   [(60, "Subtotal"), (400, "3,800.00 EGP")], [(60, "Total"), (400, "3,800.00 EGP")]]],
        "fields": {"invoice_number": "DOS-20417", "invoice_date": "3 November 2026", "due_date": "3 December 2026",
                   "buyer_name": "Sphinx Printing House", "subtotal": "3,800.00 EGP", "total_amount": "3,800.00 EGP"},
        "qa": [{"q": "When is the payment due?", "a": ["3 December 2026"], "page": 1, "tag": TAG_FIELD},
               {"q": "What is the invoice number?", "a": ["DOS-20417"], "page": 1, "tag": TAG_FIELD}],
        "unanswerable": ["What is the warranty period?"], "ambiguous": [],
    })

    # 3. transcript, native, two pages (term headings differ from the synthetic set) -----------------------------------------
    docs.append({
        "id": "tr_blocks", "category": "academic_transcript", "source": "native",
        "pages": [
            [("RIVERSIDE UNIVERSITY", 16), ("Office of the Registrar - Academic Record", 12), "",
             [(60, "Student Name:"), (170, "Laila Mansour")], [(60, "Student ID:"), (170, "30417758")],
             "Faculty of Engineering", "", "Spring Semester 2025",
             [(60, "Code"), (140, "Course Title"), (400, "Credits"), (480, "Grade")],
             [(60, "MEC210"), (140, "Thermodynamics"), (400, "3"), (480, "A-")],
             [(60, "EEE240"), (140, "Circuit Analysis"), (400, "4"), (480, "B+")],
             [(60, "MTH310"), (140, "Numerical Methods"), (400, "3"), (480, "A")]],
            ["Fall Semester 2025",
             [(60, "Code"), (140, "Course Title"), (400, "Credits"), (480, "Grade")],
             [(60, "MEC330"), (140, "Fluid Mechanics"), (400, "3"), (480, "B")],
             [(60, "EEE350"), (140, "Control Systems"), (400, "4"), (480, "A-")], "",
             "Cumulative GPA: 3.41", "Total Credit Hours: 17", "",
             "The student was placed on the Dean's list in Spring Semester 2025."]],
        "fields": {"student_name": "Laila Mansour", "student_id": "30417758", "university_name": "Riverside University",
                   "faculty": "Faculty of Engineering", "gpa": "3.41", "credit_hours": "17",
                   "courses": ["Thermodynamics", "Circuit Analysis", "Numerical Methods", "Fluid Mechanics", "Control Systems"]},
        "qa": [{"q": "What is the cumulative GPA?", "a": ["3.41"], "page": 2, "tag": TAG_FIELD},
               {"q": "Which faculty does the student belong to?", "a": ["Engineering"], "page": 1, "tag": TAG_FIELD},
               {"q": "When was the student placed on the Dean's list?", "a": ["Spring Semester 2025"], "page": 2, "tag": TAG_FREE}],
        "unanswerable": ["What is the student's thesis title?", "Who is the academic advisor?"],
        "ambiguous": [],
    })

    # 4. transcript, scanned ----------------------------------------------------------------------------------------------
    docs.append({
        "id": "tr_scan", "category": "academic_transcript", "source": "scan:skew",
        "pages": [[("HARBOUR TECHNICAL INSTITUTE", 16), ("OFFICIAL TRANSCRIPT", 13), "",
                   [(60, "Student:"), (170, "Mariam Gaber")], [(60, "Student ID:"), (170, "40228816")], "Fall Term 2024",
                   [(60, "Code"), (140, "Course Title"), (400, "Credits"), (480, "Grade")],
                   [(60, "CHM101"), (140, "General Chemistry"), (400, "3"), (480, "B+")],
                   [(60, "PHY120"), (140, "Mechanics and Waves"), (400, "4"), (480, "A")], "",
                   "Cumulative GPA: 3.65"]],
        "fields": {"student_name": "Mariam Gaber", "student_id": "40228816", "gpa": "3.65",
                   "courses": ["General Chemistry", "Mechanics and Waves"]},
        "qa": [{"q": "What is the student's GPA?", "a": ["3.65"], "page": 1, "tag": TAG_FIELD}],
        "unanswerable": ["What is the graduation date?"], "ambiguous": [],
    })

    # 5. certificate, native, prose layout ---------------------------------------------------------------------------------
    docs.append({
        "id": "cert_prose", "category": "certificate", "source": "native",
        "pages": [[("ALEXANDRIA INSTITUTE FOR DATA SCIENCE", 14), ("Certificate of Completion", 16), "",
                   "This certifies that", ("Omar Fathy Barakat", 14),
                   "has successfully completed the Applied Machine Learning programme comprising 120 instructional hours.", "",
                   "Issued on 9 June 2026", "Certificate No. AIDS-2026-0457"]],
        "fields": {"recipient_name": "Omar Fathy Barakat", "issue_date": "9 June 2026", "certificate_title": "Certificate of Completion",
                   "certificate_number": "AIDS-2026-0457", "issuing_organization": "Alexandria Institute for Data Science"},
        "qa": [{"q": "Who is the recipient of this certificate?", "a": ["Omar Fathy Barakat"], "page": 1, "tag": TAG_FIELD},
               {"q": "How many instructional hours does the programme comprise?", "a": ["120"], "page": 1, "tag": TAG_FREE},
               {"q": "Who completed the programme?", "a": ["Omar Fathy Barakat"], "page": 1, "tag": TAG_PARA}],
        "unanswerable": ["Who signed the certificate?", "What grade did the recipient obtain?"], "ambiguous": [],
    })

    # 6. certificate, scanned ---------------------------------------------------------------------------------------------
    docs.append({
        "id": "cert_scan", "category": "certificate", "source": "scan:lighting",
        "pages": [[("CAIRO SAFETY COUNCIL", 14), ("CERTIFICATE OF ACHIEVEMENT", 16), "", "Proudly presented to",
                   ("Nadia Samir Hegazy", 14), "for outstanding performance in the first aid course.", "",
                   "Date of issue: 21 April 2026", "Valid until: 21 April 2028"]],
        "fields": {"recipient_name": "Nadia Samir Hegazy", "issue_date": "21 April 2026", "expiration_date": "21 April 2028"},
        "qa": [{"q": "When does it expire?", "a": ["21 April 2028"], "page": 1, "tag": TAG_FIELD}],
        "unanswerable": ["What is the certificate number?"], "ambiguous": [],
    })

    # 7. university letter in prose ----------------------------------------------------------------------------------------
    docs.append({
        "id": "uni_letter", "category": "university_document", "source": "native",
        "pages": [[("NILE VALLEY UNIVERSITY", 16), "Office of Student Affairs", "", "Date: 3 May 2026", "",
                   "To whom it may concern,", "",
                   "This letter confirms that Karim Adel Soliman (Student ID: 20259134) is currently enrolled",
                   "in the Faculty of Commerce at Nile Valley University for the Fall Semester 2026.",
                   "The student's cumulative GPA is 3.12.", "", "Registrar"]],
        "fields": {"student_id": "20259134", "university_name": "Nile Valley University", "faculty": "Faculty of Commerce",
                   "academic_term": "Fall Semester 2026", "gpa": "3.12"},
        "qa": [{"q": "Which semester is the student enrolled for?", "a": ["Fall Semester 2026"], "page": 1, "tag": TAG_PARA},
               {"q": "What is the student ID?", "a": ["20259134"], "page": 1, "tag": TAG_FIELD}],
        "unanswerable": ["What is the tuition fee?"], "ambiguous": [],
    })

    # 8. application form, native ---------------------------------------------------------------------------------------------
    docs.append({
        "id": "form_scholar", "category": "form", "source": "native",
        "pages": [[("SCHOLARSHIP APPLICATION FORM", 16), "Please complete every section in block capitals.", "",
                   "Full name: Hana Yasser Ibrahim", "Date of birth: 22 July 2003", "National ID: 30307220101234",
                   "Email: hana.ibrahim@example.org", "Phone: +20 100 555 0142", "Preferred campus: New Cairo"]],
        "fields": {"form_title": "SCHOLARSHIP APPLICATION FORM", "full_name": "Hana Yasser Ibrahim", "date_of_birth": "22 July 2003",
                   "national_id": "30307220101234", "email": "hana.ibrahim@example.org"},
        "qa": [{"q": "What is the applicant's email address?", "a": ["hana.ibrahim@example.org"], "page": 1, "tag": TAG_FIELD},
               {"q": "Which campus does the applicant prefer?", "a": ["New Cairo"], "page": 1, "tag": TAG_FREE}],
        "unanswerable": ["What is the applicant's blood type?"], "ambiguous": [],
    })

    # 9. form, scanned ----------------------------------------------------------------------------------------------------------
    docs.append({
        "id": "form_scan", "category": "form", "source": "scan:noise",
        "pages": [[("STUDENT HOUSING REQUEST FORM", 16), "",
                   "Full name: Tarek Mounir Elsayed", "Date of birth: 5 January 2002", "Email: tarek.elsayed@example.org",
                   "Phone: +20 111 555 0178", "Room type: Single"]],
        "fields": {"full_name": "Tarek Mounir Elsayed", "date_of_birth": "5 January 2002", "email": "tarek.elsayed@example.org"},
        "qa": [{"q": "What is the date of birth?", "a": ["5 January 2002"], "page": 1, "tag": TAG_FIELD}],
        "unanswerable": ["What is the applicant's passport number?"], "ambiguous": [],
    })

    # 10. business memorandum, three pages ------------------------------------------------------------------------------------
    docs.append({
        "id": "biz_mou", "category": "business_document", "source": "native",
        "pages": [
            [("MEMORANDUM OF UNDERSTANDING", 16), "Ref: DGC-SM-7741", "Effective date: 1 October 2026", "",
             "This memorandum is made between Delta Grain Cooperative and Sahara Mills.",
             "The initial term of the agreement is 24 months."],
            ["Section 2. Payment", "The total contract value is 1,200,000 Egyptian pounds, payable in four equal instalments.",
             "Deliveries are made to the Sahara Mills depot in Giza every second Sunday."],
            ["Section 3. Termination", "Either party may terminate this agreement with ninety days written notice.",
             "Disputes are first referred to the joint committee."]],
        "fields": {"reference_number": "DGC-SM-7741", "effective_date": "1 October 2026"},
        "qa": [{"q": "What is the initial term of the agreement?", "a": ["24 months"], "page": 1, "tag": TAG_FREE},
               {"q": "How many instalments is the contract value paid in?", "a": ["four"], "page": 2, "tag": TAG_FREE},
               {"q": "How much notice is needed to terminate the agreement?", "a": ["ninety days"], "page": 3, "tag": TAG_FREE},
               {"q": "What is the reference number?", "a": ["DGC-SM-7741"], "page": 1, "tag": TAG_FIELD}],
        "unanswerable": ["Who is the arbitrator?", "What is the penalty for late delivery?"], "ambiguous": [],
    })

    # 11. article (no known document type), two pages -------------------------------------------------------------------------
    docs.append({
        "id": "other_article", "category": "other", "source": "native",
        "pages": [
            [("The River Restoration Project", 16), "",
             "Over three years the municipality restored 14 kilometres of riverbank along the eastern canal.",
             "Volunteers planted native reeds and removed illegal dumping from the banks."],
            ["Local fishermen report that fish populations have started to recover.",
             "The programme will be extended to the western canal next spring."]],
        "fields": {},
        "qa": [{"q": "How many kilometres of riverbank were restored?", "a": ["14"], "page": 1, "tag": TAG_FREE},
               {"q": "What will happen to the programme next spring?", "a": ["western canal"], "page": 2, "tag": TAG_FREE}],
        "unanswerable": ["Who funded the project?"], "ambiguous": [],
    })
    return docs
