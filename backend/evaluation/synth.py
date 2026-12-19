"""Synthetic, privacy-safe document generator with ground truth known by construction.

Two layout families exist per category:
  * variant "A": used while developing the extraction rules,
  * variant "B": different label wording / positions, never used for tuning (held-out evaluation).
All names, companies and numbers are fictitious.
"""
from __future__ import annotations

import io
import json
import re
import random
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
import pymupdf
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

FIRST = ["Amira", "Omar", "Layla", "Karim", "Nadine", "Yusuf", "Salma", "Tariq", "Hana", "Mostafa", "Dina", "Faris",
         "Rania", "Samir", "Noor", "Adel", "Mariam", "Hassan", "Jana", "Zaid"]
LAST = ["Haddad", "Mansour", "Farouk", "Nasser", "Khalil", "Saeed", "Barakat", "Fahmy", "Ziadeh", "Rahman",
        "Shalaby", "Darwish", "Hakim", "Sabry", "Tawfik", "Abbas", "Younes", "Kamal", "Lotfy", "Qasim"]
SELLERS = ["Brightwave Solutions Ltd", "Cedar & Pine Supplies LLC", "Altus Logistics Inc.", "Marlowe Systems Co.",
           "Orchid Valley Foods Ltd", "Pioneer Office Supply LLC", "Skyline Print Works Inc.", "Harbor Light Trading Co."]
BUYERS = ["Delta Construction Group", "Nile Bakery Co.", "Greenfield Clinic", "Summit Education Services",
          "Falcon Auto Parts Ltd", "Lotus Design Studio", "Riverside Pharmacy", "Oasis Travel Agency"]
UNIVERSITIES = ["Nile Valley University", "Delta Institute of Technology", "Harborview University",
                "Northern Plains University", "Cedar Hills University", "Lakeshore Technical University"]
FACULTIES = ["Faculty of Engineering", "Faculty of Computer Science", "Faculty of Business Administration",
             "Faculty of Science", "Faculty of Medicine", "Faculty of Arts"]
COURSES = [("CSE101", "Introduction to Programming"), ("MTH201", "Linear Algebra"), ("PHY110", "General Physics"),
           ("CSE210", "Data Structures"), ("ENG120", "Technical Writing"), ("MTH202", "Probability and Statistics"),
           ("CSE305", "Database Systems"), ("CSE320", "Operating Systems"), ("ECO101", "Principles of Economics"),
           ("CSE401", "Machine Learning"), ("MTH301", "Numerical Methods"), ("CSE330", "Computer Networks")]
GRADES = {"A": 4.0, "A-": 3.7, "B+": 3.3, "B": 3.0, "B-": 2.7, "C+": 2.3, "C": 2.0}
ITEMS = [("Laser printer toner cartridge", 64.0), ("A4 copy paper, 5 reams", 28.5), ("Ergonomic office chair", 189.0),
         ("Wireless keyboard and mouse set", 45.9), ("Standing desk frame", 320.0), ("LED desk lamp", 24.99),
         ("Monitor arm bracket", 58.0), ("Filing cabinet, 3 drawer", 134.0), ("Whiteboard 120x90 cm", 76.5)]
CERT_COURSES = ["Applied Data Analysis", "Cloud Infrastructure Fundamentals", "Project Management Essentials",
                "Cybersecurity Awareness", "Advanced Technical Communication", "Introduction to Machine Learning"]
CERT_ORGS = ["Meridian Training Institute", "Northgate Professional Academy", "Aurora Skills Foundation",
             "Cobalt Learning Centre", "Evergreen Institute of Management"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]

UNANSWERABLE = ["What is the patient's blood type?", "Which airline operated the flight?",
                "What is the warranty period of the engine?", "Who is the head coach of the team?",
                "What is the speed of the vehicle?"]


# ----------------------------------------------------------------------------- helpers
def money(x: float, cur: str) -> str:
    return {"USD": "$", "GBP": "GBP ", "EUR": "EUR "}[cur] + f"{x:,.2f}"


def fmt_date(rng: random.Random, y: int, m: int, d: int, style: str) -> str:
    return {"iso": f"{y}-{m:02d}-{d:02d}", "long": f"{MONTHS[m - 1]} {d}, {y}", "dmy": f"{d} {MONTHS[m - 1]} {y}",
            "slash": f"{d:02d}/{m:02d}/{y}"}[style]


def rand_date(rng: random.Random, year: int = 2026) -> tuple[int, int, int]:
    return year, rng.randint(1, 12), rng.randint(1, 27)


def add_days(y: int, m: int, d: int, n: int) -> tuple[int, int, int]:
    import datetime as dt
    t = dt.date(y, m, d) + dt.timedelta(days=n)
    return t.year, t.month, t.day


class Doc:
    """Minimal reportlab wrapper that records the text drawn, in reading order, as OCR ground truth."""

    def __init__(self) -> None:
        self.buf = io.BytesIO()
        self.W, self.H = A4
        self.c = canvas.Canvas(self.buf, pagesize=A4)
        self.pages: list[list[tuple[float, float, str]]] = [[]]

    def t(self, x: float, top: float, s: str, size: float = 10, bold: bool = False, align: str = "l",
          font: str = "Helvetica") -> None:
        f = {"Helvetica": "Helvetica-Bold", "Times-Roman": "Times-Bold"}[font] if bold else font
        self.c.setFont(f, size)
        w = stringWidth(s, f, size)
        x0 = {"l": x, "r": x - w, "c": x - w / 2}[align]
        self.c.drawString(x0, self.H - top, s)
        self.pages[-1].append((top, x0, s))

    def rule(self, x0: float, top: float, x1: float) -> None:
        self.c.setLineWidth(0.8)
        self.c.line(x0, self.H - top, x1, self.H - top)

    def band(self, top: float, h: float, gray: float = 0.9) -> None:
        self.c.setFillGray(gray)
        self.c.rect(40, self.H - top - h, self.W - 80, h, stroke=0, fill=1)
        self.c.setFillGray(0)

    def new_page(self) -> None:
        self.c.showPage()
        self.pages.append([])

    def finish(self) -> tuple[bytes, list[str]]:
        self.c.save()
        out = []
        for items in self.pages:
            rows: list[list[tuple[float, float, str]]] = []
            for it in sorted(items, key=lambda i: (i[0], i[1])):
                if rows and abs(rows[-1][0][0] - it[0]) < 2.5:
                    rows[-1].append(it)
                else:
                    rows.append([it])
            out.append("\n".join("  ".join(s for _, _, s in sorted(r, key=lambda i: i[1])) for r in rows))
        return self.buf.getvalue(), out


@dataclass
class SynthDoc:
    category: str
    variant: str
    pdf: bytes
    page_text: list[str]
    fields: dict
    qa: list[dict] = field(default_factory=list)
    name: str = ""

    def truth(self) -> dict:
        return {"category": self.category, "variant": self.variant, "fields": self.fields, "qa": self.qa,
                "page_text": self.page_text}


def person(rng: random.Random) -> str:
    return f"{rng.choice(FIRST)} {rng.choice(LAST)}"


# ----------------------------------------------------------------------------- invoices
def make_invoice(rng: random.Random, variant: str = "A") -> SynthDoc:
    d = Doc()
    cur = rng.choice(["USD", "USD", "EUR", "GBP"])
    seller, buyer = rng.choice(SELLERS), rng.choice(BUYERS)
    n = rng.randint(1000, 9999)
    y, m, dd = rand_date(rng)
    due = add_days(y, m, dd, rng.choice([14, 30, 45]))
    items = rng.sample(ITEMS, rng.randint(3, 5))
    rows = [(name, q := rng.randint(1, 6), price, q * price) for name, price in items]
    sub = round(sum(r[3] for r in rows), 2)
    rate = rng.choice([5, 10, 14])
    tax = round(sub * rate / 100, 2)
    total = round(sub + tax, 2)
    if variant == "A":
        inv_no = f"INV-{y}-{n}"
        ds = rng.choice(["iso", "long"])
        d.t(40, 60, seller, 18, True)
        d.t(40, 78, f"{rng.randint(10, 99)} Market Street, Springfield", 9)
        d.t(555, 60, "INVOICE", 22, True, "r")
        d.t(360, 110, "Invoice Number:", 10, True)
        d.t(460, 110, inv_no)
        d.t(360, 126, "Invoice Date:", 10, True)
        d.t(460, 126, fmt_date(rng, y, m, dd, ds))
        d.t(360, 142, "Due Date:", 10, True)
        d.t(460, 142, fmt_date(rng, *due, ds))
        d.t(40, 110, "Bill To:", 10, True)
        d.t(40, 126, buyer, 11)
        d.t(40, 142, f"{rng.randint(10, 99)} Lake Road, Riverton", 9)
        top = 200
        d.band(top - 14, 20)
        for x, lab, al in ((46, "Description", "l"), (350, "Qty", "r"), (440, "Unit Price", "r"), (545, "Amount", "r")):
            d.t(x, top, lab, 10, True, al)
        top += 24
        for name, q, price, amt in rows:
            d.t(46, top, name)
            d.t(350, top, str(q), align="r")
            d.t(440, top, money(price, cur), align="r")
            d.t(545, top, money(amt, cur), align="r")
            top += 18
        d.rule(360, top, 555)
        top += 20
        d.t(440, top, "Subtotal", 10, True, "r"); d.t(545, top, money(sub, cur), align="r"); top += 18
        d.t(440, top, f"Tax ({rate}%)", 10, True, "r"); d.t(545, top, money(tax, cur), align="r"); top += 18
        d.t(440, top, "Total", 12, True, "r"); d.t(545, top, money(total, cur), 12, True, "r")
        d.t(40, top + 60, "Payment terms: bank transfer within the due date. Thank you for your business.", 9)
    else:  # variant B: different wording and a label-above-value header block
        inv_no = f"{rng.choice(['SI', 'BL', 'FA'])}{n}/{str(y)[2:]}"
        ds = rng.choice(["dmy", "slash"])
        d.t(40, 55, seller.upper(), 16, True, font="Times-Roman")
        d.t(40, 72, "Tax Invoice", 12, font="Times-Roman")
        d.t(40, 120, "Inv. No.", 9, True); d.t(40, 134, inv_no, 11)
        d.t(200, 120, "Issued", 9, True); d.t(200, 134, fmt_date(rng, y, m, dd, ds), 11)
        d.t(360, 120, "Payment due", 9, True); d.t(360, 134, fmt_date(rng, *due, ds), 11)
        d.t(40, 175, "Billed To", 9, True); d.t(40, 190, buyer, 11)
        top = 240
        d.t(46, top, "Item", 10, True); d.t(380, top, "Qty", 10, True, "r"); d.t(555, top, "Line total", 10, True, "r")
        d.rule(40, top + 6, 555)
        top += 24
        for name, q, price, amt in rows:
            d.t(46, top, name); d.t(380, top, str(q), align="r"); d.t(555, top, money(amt, cur), align="r"); top += 18
        top += 14
        d.t(470, top, "Net amount", 10, True, "r"); d.t(555, top, money(sub, cur), align="r"); top += 18
        d.t(470, top, f"VAT ({rate}%)", 10, True, "r"); d.t(555, top, money(tax, cur), align="r"); top += 18
        d.t(470, top, "Amount Due", 12, True, "r"); d.t(555, top, money(total, cur), 12, True, "r")
    pdf, texts = d.finish()
    fields = {"invoice_number": inv_no, "invoice_date": fmt_date(rng, y, m, dd, ds), "due_date": fmt_date(rng, *due, ds),
              "seller_name": seller, "buyer_name": buyer, "subtotal": money(sub, cur), "tax_amount": money(tax, cur),
              "total_amount": money(total, cur), "currency": cur}
    qa = [
        {"q": "What is the total amount of this invoice?", "a": [money(total, cur)], "field": "total_amount"},
        {"q": "What is the invoice number?", "a": [inv_no], "field": "invoice_number"},
        {"q": "Who issued the invoice?", "a": [seller], "field": "seller_name"},
        {"q": "What is the due date?", "a": [fmt_date(rng, *due, ds)], "field": "due_date"},
        {"q": "Who is the invoice billed to?", "a": [buyer], "field": "buyer_name"},
    ]
    return SynthDoc("invoice", variant, pdf, texts, fields, qa)


# ----------------------------------------------------------------------------- transcripts / university docs
def make_transcript(rng: random.Random, variant: str = "A") -> SynthDoc:
    d = Doc()
    uni, fac, student = rng.choice(UNIVERSITIES), rng.choice(FACULTIES), person(rng)
    sid = str(rng.randint(20200000, 20269999))
    terms = ["Fall 2023", "Spring 2024"] if variant == "A" else ["Autumn Semester 2023", "Spring Semester 2024"]
    picks = rng.sample(COURSES, 8)
    courses, pts, creds = [], 0.0, 0
    for i, (code, title) in enumerate(picks):
        g = rng.choice(list(GRADES))
        cr = rng.choice([2, 3, 3, 4])
        courses.append({"code": code, "title": title, "credits": cr, "grade": g, "term": terms[i // 4]})
        pts += GRADES[g] * cr
        creds += cr
    gpa = f"{pts / creds:.2f}"
    d.t(297, 60, uni.upper(), 18, True, "c")
    d.t(297, 80, "OFFICIAL ACADEMIC TRANSCRIPT" if variant == "A" else "Academic Record", 12, True, "c")
    d.rule(40, 92, 555)
    if variant == "A":
        d.t(40, 120, "Student Name:", 10, True); d.t(140, 120, student)
        d.t(330, 120, "Student ID:", 10, True); d.t(410, 120, sid)
        d.t(40, 138, "Faculty:", 10, True); d.t(140, 138, fac)
        d.t(40, 156, "Program:", 10, True); d.t(140, 156, "Bachelor of Science")
    else:
        d.t(40, 120, "Name", 10, True); d.t(140, 120, student)
        d.t(330, 120, "ID No.", 10, True); d.t(410, 120, sid)
        d.t(40, 138, "College", 10, True); d.t(140, 138, fac.replace("Faculty", "College"))
    top = 200
    for ti, term in enumerate(terms):
        d.t(40, top, term, 12, True); top += 16
        d.band(top - 12, 18)
        for x, lab, al in ((46, "Code", "l"), (120, "Course Title", "l"), (440, "Credits", "r"), (520, "Grade", "r")):
            d.t(x, top, lab, 9, True, al)
        top += 20
        for c in [c for c in courses if c["term"] == term]:
            d.t(46, top, c["code"]); d.t(120, top, c["title"]); d.t(440, top, str(c["credits"]), align="r")
            d.t(520, top, c["grade"], align="r"); top += 16
        top += 24
    d.rule(40, top - 6, 555)
    gl = "Cumulative GPA:" if variant == "A" else "CGPA"
    d.t(40, top + 14, gl, 11, True); d.t(150, top + 14, gpa, 11, True)
    d.t(300, top + 14, "Total Credit Hours:", 11, True); d.t(440, top + 14, str(creds), 11)
    d.t(40, top + 70, "Registrar's Office - this transcript is issued for informational purposes.", 8)
    pdf, texts = d.finish()
    fields = {"student_name": student, "student_id": sid, "university_name": uni,
              "faculty": fac if variant == "A" else fac.replace("Faculty", "College"), "gpa": gpa,
              "courses": [c["title"] for c in courses]}
    qa = [
        {"q": "What is the student's GPA?", "a": [gpa], "field": "gpa"},
        {"q": "What is the student's name?", "a": [student], "field": "student_name"},
        {"q": "What is the student ID?", "a": [sid], "field": "student_id"},
        {"q": "Which university issued this transcript?", "a": [uni], "field": "university_name"},
        {"q": "Which courses are listed in the transcript?", "a": [c["title"] for c in courses], "field": "courses",
         "kind": "list"},
    ]
    return SynthDoc("academic_transcript", variant, pdf, texts, fields, qa)


def make_university_doc(rng: random.Random, variant: str = "A") -> SynthDoc:
    d = Doc()
    uni, fac, student = rng.choice(UNIVERSITIES), rng.choice(FACULTIES), person(rng)
    sid = str(rng.randint(20200000, 20269999))
    term = rng.choice(["Fall 2025", "Spring 2026"]) if variant == "A" else rng.choice(["Autumn Semester 2025", "Spring Semester 2026"])
    gpa = f"{rng.uniform(2.4, 3.9):.2f}"
    y, m, dd = rand_date(rng, 2026)
    ds = "long" if variant == "A" else "dmy"
    d.t(297, 60, uni, 18, True, "c")
    d.t(297, 80, "Office of Student Affairs", 11, align="c")
    d.rule(40, 92, 555)
    d.t(40, 125, f"Date: {fmt_date(rng, y, m, dd, ds)}", 10)
    d.t(297, 165, "ENROLLMENT VERIFICATION LETTER" if variant == "A" else "Letter of Student Status", 14, True, "c")
    d.t(40, 205, "To whom it may concern,", 11)
    d.t(40, 230, f"This letter confirms that {student} (Student ID: {sid}) is currently enrolled as a full-time", 11)
    d.t(40, 246, f"student in the {fac} at {uni} for the {term} term.", 11)
    d.t(40, 272, f"The student's current cumulative GPA is {gpa} on a 4.0 scale and the student is in good", 11)
    d.t(40, 288, "academic standing. This letter was issued upon the student's request.", 11)
    d.t(40, 340, "Sincerely,", 11)
    d.t(40, 380, "University Registrar", 11, True)
    pdf, texts = d.finish()
    fields = {"student_name": student, "student_id": sid, "university_name": uni, "faculty": fac,
              "academic_term": term, "gpa": gpa}
    qa = [
        {"q": "What is the student's GPA?", "a": [gpa], "field": "gpa"},
        {"q": "What academic term does this document belong to?", "a": [term], "field": "academic_term"},
        {"q": "What is the student's name?", "a": [student], "field": "student_name"},
    ]
    return SynthDoc("university_document", variant, pdf, texts, fields, qa)


# ----------------------------------------------------------------------------- certificates
def make_certificate(rng: random.Random, variant: str = "A") -> SynthDoc:
    d = Doc()
    name, org, course = person(rng), rng.choice(CERT_ORGS), rng.choice(CERT_COURSES)
    y, m, dd = rand_date(rng, 2026)
    ds = "long" if variant == "A" else "dmy"
    kind = rng.choice(["Achievement", "Completion", "Excellence"])
    expiry = fmt_date(rng, y + 2, m, dd, ds) if rng.random() < 0.5 else None
    d.t(297, 120, org.upper(), 14, True, "c", "Times-Roman")
    d.t(297, 175, f"CERTIFICATE OF {kind.upper()}", 24, True, "c", "Times-Roman")
    if variant == "A":
        d.t(297, 235, "This is to certify that", 13, align="c", font="Times-Roman")
        d.t(297, 285, name, 26, True, "c", "Times-Roman")
        d.t(297, 330, f"has successfully completed the course {course}", 13, align="c", font="Times-Roman")
        d.t(297, 350, "and has met all requirements of the program.", 13, align="c", font="Times-Roman")
        d.t(60, 470, f"Date of Issue: {fmt_date(rng, y, m, dd, ds)}", 11)
        d.t(60, 488, f"Certificate No: CRT-{rng.randint(10000, 99999)}", 11)
        if expiry:
            d.t(60, 506, f"Valid until: {expiry}", 11)
        d.t(555, 470, f"Issued by: {org}", 11, align="r")
    else:
        d.t(297, 235, "Proudly presented to", 13, align="c", font="Times-Roman")
        d.t(297, 285, name, 26, True, "c", "Times-Roman")
        d.t(297, 330, f"in recognition of completing {course}", 13, align="c", font="Times-Roman")
        d.t(60, 470, f"Awarded on {fmt_date(rng, y, m, dd, ds)}", 11)
        d.t(60, 488, f"Credential ID: CRT-{rng.randint(10000, 99999)}", 11)
        if expiry:
            d.t(60, 506, f"Expires on {expiry}", 11)
        d.t(555, 470, f"Awarded by {org}", 11, align="r")
    pdf, texts = d.finish()
    fields = {"recipient_name": name, "issuing_organization": org, "certificate_title": f"Certificate of {kind}",
              "issue_date": fmt_date(rng, y, m, dd, ds), "expiration_date": expiry}
    qa = [
        {"q": "Who is the recipient of this certificate?", "a": [name], "field": "recipient_name"},
        {"q": "Who issued this document?", "a": [org], "field": "issuing_organization"},
        {"q": "When was this document issued?", "a": [fmt_date(rng, y, m, dd, ds)], "field": "issue_date"},
    ]
    return SynthDoc("certificate", variant, pdf, texts, fields, qa)


# ----------------------------------------------------------------------------- forms
def make_form(rng: random.Random, variant: str = "A") -> SynthDoc:
    d = Doc()
    name = person(rng)
    y, m, dd = 1990 + rng.randint(0, 14), rng.randint(1, 12), rng.randint(1, 27)
    nid = str(rng.randint(10 ** 13, 10 ** 14 - 1))
    email = f"{name.split()[0].lower()}.{name.split()[1].lower()}{rng.randint(1, 99)}@example.com"
    phone = f"+20 10{rng.randint(10000000, 99999999)}"
    prog = rng.choice(["Computer Science", "Mechanical Engineering", "Business Administration", "Data Science"])
    ty, tm, td = rand_date(rng, 2026)
    if variant == "A":
        title = "STUDENT REGISTRATION FORM"
        d.t(297, 70, title, 18, True, "c")
        d.t(297, 90, "Please complete all fields in block letters", 9, align="c")
        labels = [("Full Name", name), ("Date of Birth", fmt_date(rng, y, m, dd, "iso")), ("National ID", nid),
                  ("Email", email), ("Phone", phone), ("Program", prog), ("Date", fmt_date(rng, ty, tm, td, "iso"))]
        fields_truth = {"form_title": title, "full_name": name, "date_of_birth": fmt_date(rng, y, m, dd, "iso"),
                        "national_id": nid, "email": email}
        top = 140
        for lab, val in labels:
            d.t(60, top, f"{lab}:", 11, True); d.t(210, top, val, 11); d.rule(205, top + 4, 540); top += 34
        d.t(60, top + 20, "[x] I confirm the information above is correct", 10)
        d.t(60, top + 40, "[ ] I would like to receive email updates", 10)
    else:
        title = "Application for Admission"
        d.t(60, 70, title, 18, True, font="Times-Roman")
        labels = [("Applicant Name", name), ("DOB", fmt_date(rng, y, m, dd, "slash")), ("Passport No.", f"P{rng.randint(1000000, 9999999)}"),
                  ("E-mail", email), ("Mobile", phone), ("Intended Major", prog)]
        fields_truth = {"form_title": title, "full_name": name, "date_of_birth": fmt_date(rng, y, m, dd, "slash"),
                        "national_id": labels[2][1], "email": email}
        top = 130
        for lab, val in labels:
            d.t(60, top, lab, 10, True); d.t(60, top + 15, val, 11); top += 40
        d.t(60, top + 20, "Signature: ____________________", 10)
    pdf, texts = d.finish()
    qa = [
        {"q": "What is the applicant's full name?", "a": [name], "field": "full_name"},
        {"q": "What is the date of birth?", "a": [fields_truth["date_of_birth"]], "field": "date_of_birth"},
        {"q": "What is the email address?", "a": [email], "field": "email"},
    ]
    return SynthDoc("form", variant, pdf, texts, fields_truth, qa)


# ----------------------------------------------------------------------------- business / other
def make_business(rng: random.Random, variant: str = "A") -> SynthDoc:
    d = Doc()
    a, b = rng.choice(SELLERS), rng.choice(BUYERS)
    y, m, dd = rand_date(rng)
    ref = f"REF-{rng.randint(1000, 9999)}"
    amount = money(rng.randint(5, 90) * 1000.0, "USD")
    title = "SERVICE AGREEMENT" if variant == "A" else "Memorandum of Understanding"
    d.t(297, 70, title, 18, True, "c")
    d.t(40, 105, f"Reference: {ref}", 10)
    d.t(40, 121, f"Effective Date: {fmt_date(rng, y, m, dd, 'long')}", 10)
    d.t(40, 160, "1. Parties", 12, True)
    d.t(40, 178, f"This agreement is made between {a} (the Provider) and {b} (the Client).", 10)
    d.t(40, 214, "2. Scope of Services", 12, True)
    d.t(40, 232, "The Provider shall deliver consulting and maintenance services as described in Schedule A.", 10)
    d.t(40, 268, "3. Fees and Payment", 12, True)
    d.t(40, 286, f"The Client shall pay a fixed fee of {amount} in two equal installments.", 10)
    d.t(40, 322, "4. Confidentiality", 12, True)
    d.t(40, 340, "Both parties agree to keep all commercial information confidential for the term of this agreement.", 10)
    d.t(40, 376, "5. Termination", 12, True)
    d.t(40, 394, "Either party may terminate this agreement with thirty days written notice.", 10)
    pdf, texts = d.finish()
    fields = {"parties": [a, b], "reference_number": ref}
    qa = [{"q": "What is the reference number?", "a": [ref], "field": "reference_number"},
          {"q": "What fee must the client pay?", "a": [amount], "field": "fee"}]
    return SynthDoc("business_document", variant, pdf, texts, fields, qa)


def make_other(rng: random.Random, variant: str = "A") -> SynthDoc:
    d = Doc()
    topic = rng.choice([
        ("Tips for Growing Tomatoes at Home", ["Tomatoes need at least six hours of direct sunlight every day.",
                                             "Water deeply but less often so that the roots grow downward.",
                                             "Support the plants with stakes and remove the lower leaves."]),
        ("A Short History of the Bicycle", ["The first pedal driven bicycles appeared in the nineteenth century.",
                                           "Rubber tyres and chain drives made riding faster and more comfortable.",
                                           "Today the bicycle is a common form of transport in many cities."]),
        ("Hiking the Northern Ridge Trail", ["The trail is eleven kilometres long and takes about five hours.",
                                            "Bring water, sun protection and sturdy shoes for the rocky sections.",
                                            "The summit offers wide views over the valley and the lake."]),
    ])
    d.t(40, 70, topic[0], 18, True)
    top = 110
    for para in topic[1]:
        d.t(40, top, para, 11); top += 24
    pdf, texts = d.finish()
    return SynthDoc("other", variant, pdf, texts, {}, [])


MAKERS = {"invoice": make_invoice, "academic_transcript": make_transcript, "university_document": make_university_doc,
          "certificate": make_certificate, "form": make_form, "business_document": make_business, "other": make_other}


def make_doc(category: str, variant: str, seed: int) -> SynthDoc:
    doc = MAKERS[category](random.Random(f"{category}-{variant}-{seed}"), variant)
    doc.name = f"{category}_{variant}_{seed:03d}"
    return doc


# ----------------------------------------------------------------------------- rendering and degradation
def render_pdf(pdf: bytes, dpi: int = 150) -> list[np.ndarray]:
    out = []
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        for p in doc:
            pix = p.get_pixmap(matrix=pymupdf.Matrix(dpi / 72, dpi / 72), alpha=False)
            out.append(np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, 3)[:, :, ::-1].copy())
    return out


def _lighting(img: np.ndarray, strength: float, rng: random.Random) -> np.ndarray:
    h, w = img.shape[:2]
    ang = rng.uniform(0, np.pi * 2)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    g = (np.cos(ang) * (xx / w - 0.5) + np.sin(ang) * (yy / h - 0.5)) + 0.5
    mask = 1.0 - strength * np.clip(g, 0, 1)
    return np.clip(img.astype(np.float32) * mask[:, :, None], 0, 255).astype(np.uint8)


def _noise(img: np.ndarray, sigma: float, seed: int) -> np.ndarray:
    nrng = np.random.default_rng(seed)
    out = img.astype(np.float32) + nrng.normal(0, sigma, img.shape)
    sp = nrng.random(img.shape[:2])
    out[sp < 0.004] = 0
    out[sp > 0.996] = 255
    return np.clip(out, 0, 255).astype(np.uint8)


def degrade(img: np.ndarray, kind: str, seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """Return (degraded image, 3x3 matrix mapping clean pixel coords -> degraded pixel coords)."""
    rng = random.Random(seed)
    h, w = img.shape[:2]
    T = np.eye(3)
    if kind == "clean":
        return img, T
    if kind == "skew":
        ang = rng.choice([-1, 1]) * rng.uniform(3.0, 7.0)
        M = cv2.getRotationMatrix2D((w / 2, h / 2), ang, 1.0)
        cos, sin = abs(M[0, 0]), abs(M[0, 1])
        nw, nh = int(h * sin + w * cos), int(h * cos + w * sin)
        M[0, 2] += nw / 2 - w / 2
        M[1, 2] += nh / 2 - h / 2
        out = cv2.warpAffine(img, M, (nw, nh), borderValue=(255, 255, 255))
        T[:2, :] = M
        return _noise(out, 4, seed), T
    if kind == "noise":
        out = cv2.GaussianBlur(img, (3, 3), 0.8)
        return _noise(out, 22, seed), T
    if kind == "lighting":
        return _noise(_lighting(img, 0.55, rng), 3, seed), T
    if kind == "lowres":
        out = cv2.resize(img, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
        ok, enc = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, 35])
        T[0, 0] = T[1, 1] = 0.5
        return cv2.imdecode(enc, cv2.IMREAD_COLOR), T
    if kind == "photo":
        pad = int(0.10 * max(h, w))
        canvas_ = np.full((h + 2 * pad, w + 2 * pad, 3), 70, np.uint8)
        nz = np.random.default_rng(seed).integers(-12, 12, canvas_.shape[:2])
        canvas_ = np.clip(canvas_.astype(np.int16) + nz[:, :, None], 0, 255).astype(np.uint8)
        canvas_[pad:pad + h, pad:pad + w] = img
        T0 = np.eye(3)
        T0[0, 2] = T0[1, 2] = pad
        H2, W2 = canvas_.shape[:2]
        src = np.float32([[0, 0], [W2, 0], [W2, H2], [0, H2]])
        j = lambda: rng.uniform(0.0, 0.05)  # noqa: E731
        dst = np.float32([[j() * W2, j() * H2], [W2 - j() * W2, j() * H2], [W2 - j() * W2, H2 - j() * H2], [j() * W2, H2 - j() * H2]])
        P = cv2.getPerspectiveTransform(src, dst)
        out = cv2.warpPerspective(canvas_, P, (W2, H2), borderValue=(70, 70, 70))
        out = _noise(_lighting(out, 0.35, rng), 6, seed)
        return out, P.astype(np.float64) @ T0
    raise ValueError(kind)


def map_box(box_norm: tuple, clean_wh: tuple[int, int], T: np.ndarray, out_wh: tuple[int, int]) -> tuple:
    """Map a normalised box of the clean render into the normalised frame of the degraded image."""
    cw, ch = clean_wh
    x0, y0, x1, y1 = box_norm[0] * cw, box_norm[1] * ch, box_norm[2] * cw, box_norm[3] * ch
    pts = cv2.perspectiveTransform(np.array([[[x0, y0], [x1, y0], [x1, y1], [x0, y1]]], np.float32), T)[0]
    ow, oh = out_wh
    return (pts[:, 0].min() / ow, pts[:, 1].min() / oh, pts[:, 0].max() / ow, pts[:, 1].max() / oh)


def image_only_pdf(images: list[np.ndarray]) -> bytes:
    """A scanned-style PDF: pages contain only raster images (no text layer)."""
    doc = pymupdf.open()
    for im in images:
        h, w = im.shape[:2]
        page = doc.new_page(width=w * 72 / 150, height=h * 72 / 150)
        ok, enc = cv2.imencode(".png", im)
        page.insert_image(page.rect, stream=enc.tobytes())
    return doc.tobytes()


def to_png(img: np.ndarray) -> bytes:
    return cv2.imencode(".png", img)[1].tobytes()


def to_jpg(img: np.ndarray, q: int = 85) -> bytes:
    return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, q])[1].tobytes()


def write_samples(out: Path) -> list[str]:
    """Create the demo documents (privacy-safe, fictitious) with their ground-truth JSON."""
    out.mkdir(parents=True, exist_ok=True)
    gt = out / "ground_truth"
    gt.mkdir(exist_ok=True)
    written: list[str] = []

    def save(name: str, data: bytes, doc: SynthDoc) -> None:
        (out / name).write_bytes(data)
        (gt / (Path(name).stem + ".json")).write_text(json.dumps(doc.truth(), indent=2), encoding="utf-8")
        written.append(name)

    inv = make_doc("invoice", "A", 7)
    save("invoice_digital.pdf", inv.pdf, inv)
    inv_photo = make_doc("invoice", "A", 11)
    save("invoice_photo.jpg", to_jpg(degrade(render_pdf(inv_photo.pdf)[0], "photo", 3)[0]), inv_photo)
    tr = make_doc("academic_transcript", "A", 5)
    save("transcript.pdf", tr.pdf, tr)
    form = make_doc("form", "A", 4)
    save("application_form_scan.png", to_png(degrade(render_pdf(form.pdf)[0], "skew", 2)[0]), form)
    cert = make_doc("certificate", "A", 9)
    save("certificate.pdf", cert.pdf, cert)
    cert2 = make_doc("certificate", "B", 3)
    scans = [degrade(i, "lighting", 5)[0] for i in render_pdf(cert2.pdf)]
    save("certificate_scanned.pdf", image_only_pdf(scans), cert2)
    return written


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2] / "sample_documents"
    print("\n".join(write_samples(root)))


# ============================================================================= variant C (held-out, written blind)
def make_invoice_c(rng: random.Random) -> SynthDoc:
    d = Doc()
    cur = rng.choice(["USD", "EUR", "GBP"])
    seller, buyer = rng.choice(SELLERS), rng.choice(BUYERS)
    y, m, dd = rand_date(rng, 2025)
    due = add_days(y, m, dd, 30)
    n = rng.randint(100, 999)
    inv_no = f"{rng.choice(['A', 'K', 'T'])}-{y}-{n:04d}"
    items = rng.sample(ITEMS, rng.randint(2, 4))
    rows = [(nm, q := rng.randint(1, 4), pr, q * pr) for nm, pr in items]
    sub = round(sum(r[3] for r in rows), 2)
    tax = round(sub * 0.08, 2)
    total = round(sub + tax, 2)
    ds = "long"
    d.t(40, 60, "TAX INVOICE", 20, True)
    d.t(555, 60, seller, 12, True, "r")
    d.t(555, 76, f"{rng.randint(1, 90)} Industrial Avenue", 9, align="r")
    d.t(40, 120, "Supplier:", 10, True); d.t(110, 120, seller)
    d.t(40, 138, "Customer:", 10, True); d.t(110, 138, buyer)
    d.t(330, 120, "Invoice #", 10, True); d.t(420, 120, inv_no)
    d.t(330, 138, "Date of invoice", 10, True); d.t(420, 138, fmt_date(rng, y, m, dd, ds))
    d.t(330, 156, "Payment due date", 10, True); d.t(420, 156, fmt_date(rng, *due, ds))
    top = 210
    d.t(46, top, "Product", 10, True); d.t(360, top, "Qty", 10, True, "r"); d.t(450, top, "Rate", 10, True, "r"); d.t(545, top, "Total", 10, True, "r")
    d.rule(40, top + 6, 555)
    top += 24
    for nm, q, pr, amt in rows:
        d.t(46, top, nm); d.t(360, top, str(q), align="r"); d.t(450, top, money(pr, cur), align="r"); d.t(545, top, money(amt, cur), align="r")
        top += 18
    top += 12
    d.t(450, top, "Sub Total", 10, True, "r"); d.t(545, top, money(sub, cur), align="r"); top += 18
    d.t(450, top, "Sales Tax 8%", 10, True, "r"); d.t(545, top, money(tax, cur), align="r"); top += 18
    d.t(450, top, "Invoice Total", 12, True, "r"); d.t(545, top, money(total, cur), 12, True, "r")
    pdf, texts = d.finish()
    fields = {"invoice_number": inv_no, "invoice_date": fmt_date(rng, y, m, dd, ds), "due_date": fmt_date(rng, *due, ds),
              "seller_name": seller, "buyer_name": buyer, "subtotal": money(sub, cur), "tax_amount": money(tax, cur),
              "total_amount": money(total, cur), "currency": cur}
    qa = [{"q": "What is the total amount of this invoice?", "a": [money(total, cur)], "field": "total_amount"},
          {"q": "What is the invoice number?", "a": [inv_no], "field": "invoice_number"},
          {"q": "Who issued the invoice?", "a": [seller], "field": "seller_name"},
          {"q": "What is the due date?", "a": [fmt_date(rng, *due, ds)], "field": "due_date"}]
    return SynthDoc("invoice", "C", pdf, texts, fields, qa)


def make_transcript_c(rng: random.Random) -> SynthDoc:
    d = Doc()
    uni, fac, student = rng.choice(UNIVERSITIES), rng.choice(FACULTIES), person(rng)
    sid = str(rng.randint(100000, 999999))
    terms = ["Spring 2024", "Summer 2024"]
    picks = rng.sample(COURSES, 6)
    courses, pts, creds = [], 0.0, 0
    for i, (code, title) in enumerate(picks):
        g, cr = rng.choice(list(GRADES)), rng.choice([2, 3, 4])
        courses.append({"code": code, "title": title, "credits": cr, "grade": g, "term": terms[i // 3]})
        pts += GRADES[g] * cr
        creds += cr
    gpa = f"{pts / creds:.2f}"
    d.t(40, 60, uni, 17, True)
    d.t(40, 80, "Statement of Academic Results", 12)
    d.rule(40, 92, 555)
    d.t(40, 120, "Student:", 10, True); d.t(110, 120, student)
    d.t(330, 120, "Student No:", 10, True); d.t(410, 120, sid)
    d.t(40, 138, "School:", 10, True); d.t(110, 138, fac.replace("Faculty", "School"))
    top = 190
    for term in terms:
        d.t(40, top, term, 12, True); top += 18
        d.t(46, top, "Code", 9, True); d.t(120, top, "Title", 9, True); d.t(440, top, "Cr", 9, True, "r"); d.t(520, top, "Grade", 9, True, "r")
        top += 18
        for c in [c for c in courses if c["term"] == term]:
            d.t(46, top, c["code"]); d.t(120, top, c["title"]); d.t(440, top, str(c["credits"]), align="r"); d.t(520, top, c["grade"], align="r")
            top += 16
        top += 20
    d.t(40, top + 10, "Cumulative Grade Point Average:", 11, True); d.t(260, top + 10, gpa, 11, True)
    d.t(40, top + 28, "Credits Earned:", 11, True); d.t(260, top + 28, str(creds), 11)
    pdf, texts = d.finish()
    fields = {"student_name": student, "student_id": sid, "university_name": uni, "faculty": fac.replace("Faculty", "School"),
              "gpa": gpa, "courses": [c["title"] for c in courses]}
    qa = [{"q": "What is the student's GPA?", "a": [gpa], "field": "gpa"},
          {"q": "What is the student's name?", "a": [student], "field": "student_name"},
          {"q": "Which university issued this transcript?", "a": [uni], "field": "university_name"}]
    return SynthDoc("academic_transcript", "C", pdf, texts, fields, qa)


def make_university_doc_c(rng: random.Random) -> SynthDoc:
    d = Doc()
    uni, fac, student = rng.choice(UNIVERSITIES), rng.choice(FACULTIES), person(rng)
    sid = str(rng.randint(100000, 999999))
    term = rng.choice(["Spring Term 2026", "Fall Term 2026"])
    d.t(40, 60, uni, 16, True)
    d.t(40, 78, "Student Records Office", 10)
    d.t(40, 130, "Dear Sir or Madam,", 11)
    d.t(40, 156, f"We hereby confirm that {student}, holder of student number {sid}, is registered in the", 11)
    d.t(40, 172, f"{fac} during the {term}. The student has maintained a GPA of {rng.choice(['3.10', '3.55', '2.85'])}.", 11)
    d.t(40, 220, "Yours faithfully,", 11); d.t(40, 255, "Head of Student Records", 11, True)
    pdf, texts = d.finish()
    gpa = re.search(r"GPA of ([\d.]+)", " ".join(texts)).group(1)  # type: ignore[union-attr]
    fields = {"student_name": student, "student_id": sid, "university_name": uni, "faculty": fac, "academic_term": term, "gpa": gpa}
    qa = [{"q": "What is the student's GPA?", "a": [gpa], "field": "gpa"}, {"q": "What is the student's name?", "a": [student], "field": "student_name"}]
    return SynthDoc("university_document", "C", pdf, texts, fields, qa)


def make_certificate_c(rng: random.Random) -> SynthDoc:
    d = Doc()
    name, org, course = person(rng), rng.choice(CERT_ORGS), rng.choice(CERT_COURSES)
    y, m, dd = rand_date(rng, 2026)
    kind = rng.choice(["Completion", "Participation", "Appreciation"])
    d.t(297, 150, f"Certificate of {kind}", 26, True, "c", "Times-Roman")
    d.t(297, 200, "This certificate is proudly given to", 13, align="c", font="Times-Roman")
    d.t(297, 250, name, 28, True, "c", "Times-Roman")
    d.t(297, 295, f"for completing the training programme {course}", 13, align="c", font="Times-Roman")
    d.t(297, 440, org, 13, True, "c", "Times-Roman")
    d.t(297, 460, f"Date: {fmt_date(rng, y, m, dd, 'dmy')}", 11, align="c")
    pdf, texts = d.finish()
    fields = {"recipient_name": name, "issuing_organization": org, "certificate_title": f"Certificate of {kind}",
              "issue_date": fmt_date(rng, y, m, dd, "dmy"), "expiration_date": None}
    qa = [{"q": "Who is the recipient of this certificate?", "a": [name], "field": "recipient_name"},
          {"q": "When was this document issued?", "a": [fmt_date(rng, y, m, dd, "dmy")], "field": "issue_date"},
          {"q": "Which training programme was completed?", "a": [course]}]            # free-form: answered by the transformer
    return SynthDoc("certificate", "C", pdf, texts, fields, qa)


def make_form_c(rng: random.Random) -> SynthDoc:
    d = Doc()
    name = person(rng)
    y, m, dd = 1985 + rng.randint(0, 15), rng.randint(1, 12), rng.randint(1, 27)
    emp = f"EMP-{rng.randint(10000, 99999)}"
    email = f"{name.split()[1].lower()}{rng.randint(1, 99)}@example.org"
    title = "Employee Information Sheet"
    d.t(60, 70, title, 18, True)
    rows = [("Name of Employee", name), ("Date of Birth", fmt_date(rng, y, m, dd, "long")), ("ID No.", emp),
            ("Email Address", email), ("Department", rng.choice(["Finance", "Logistics", "Support"]))]
    top = 130
    for lab, val in rows:
        d.t(60, top, f"{lab}:", 11, True); d.t(230, top, val, 11); top += 30
    d.t(60, top + 20, "[x] I agree to the data protection policy", 10)
    pdf, texts = d.finish()
    fields = {"form_title": title, "full_name": name, "date_of_birth": fmt_date(rng, y, m, dd, "long"), "national_id": emp, "email": email}
    qa = [{"q": "What is the applicant's full name?", "a": [name], "field": "full_name"},
          {"q": "What is the email address?", "a": [email], "field": "email"}]
    return SynthDoc("form", "C", pdf, texts, fields, qa)


def make_business_c(rng: random.Random) -> SynthDoc:
    d = Doc()
    a = rng.choice(SELLERS)
    ref = f"MIN-{rng.randint(100, 999)}"
    y, m, dd = rand_date(rng)
    d.t(40, 70, "Meeting Minutes", 18, True)
    d.t(40, 100, f"Ref. No: {ref}", 10)
    d.t(40, 116, f"Held on {fmt_date(rng, y, m, dd, 'dmy')} at the offices of {a}", 10)
    d.t(40, 160, "AGENDA", 12, True)
    d.t(40, 178, "The board reviewed the quarterly results and approved the revised procurement policy.", 10)
    d.t(40, 214, "DECISIONS", 12, True)
    d.t(40, 232, "The committee agreed to renew the supplier contract for another twelve months.", 10)
    pdf, texts = d.finish()
    qa = [{"q": "What is the reference number?", "a": [ref], "field": "reference_number"},
          {"q": "What did the committee agree to?", "a": ["supplier contract"]},          # free-form: answered by the transformer
          {"q": "What did the board approve?", "a": ["procurement policy"]}]
    return SynthDoc("business_document", "C", pdf, texts, {"reference_number": ref}, qa)


def make_other_c(rng: random.Random) -> SynthDoc:
    d = Doc()
    t = rng.choice([("Weekend Pancake Recipe", ["Mix two cups of flour with a pinch of salt and one tablespoon of sugar.",
                                                "Whisk in milk and eggs until the batter is smooth.", "Cook on a hot pan until golden on both sides."]),
                    ("Notes on Urban Gardening", ["Balcony gardens can supply fresh herbs throughout the year.",
                                                  "Choose containers with drainage holes and use light potting soil.", "Rotate the pots weekly for even sunlight."])])
    d.t(40, 70, t[0], 17, True)
    top = 110
    for p in t[1]:
        d.t(40, top, p, 11); top += 22
    pdf, texts = d.finish()
    return SynthDoc("other", "C", pdf, texts, {}, [])


MAKERS_C = {"invoice": make_invoice_c, "academic_transcript": make_transcript_c, "university_document": make_university_doc_c,
            "certificate": make_certificate_c, "form": make_form_c, "business_document": make_business_c, "other": make_other_c}


def make_doc_any(category: str, variant: str, seed: int) -> SynthDoc:
    if variant == "C":
        doc = MAKERS_C[category](random.Random(f"{category}-C-{seed}"))
        doc.name = f"{category}_C_{seed:03d}"
        return doc
    return make_doc(category, variant, seed)
