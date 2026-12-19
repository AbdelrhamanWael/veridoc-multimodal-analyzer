"""Fillable templates and purchase orders: template scaffolding is never reported as content, captions are not values."""
import io

import pymupdf
import pytest
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from app.services.classification_service import classify
from app.services.extraction_service import extract_fields, sections_and_keywords
from app.services.pdf_service import native_layout
from app.utils.text import is_placeholder, keyword_counts, strip_placeholders


def purchase_order_pdf() -> bytes:
    """A fillable-template style purchase order: placeholders, PDF button captions, small caption rows above larger values."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    W, H = letter
    c.setFont("Helvetica-Bold", 18); c.drawString(60, H - 60, "<Company Name>")
    c.setFont("Helvetica-Bold", 14); c.drawString(380, H - 80, "PURCHASE ORDER")
    c.setFont("Helvetica", 8)
    for i, t in enumerate(["<Company Address>", "<Phone Number>", ">Email Address>"]):
        c.drawString(60, H - 80 - 12 * i, t)
    for x, t in ((380, "Reset Form"), (440, "Save Form"), (500, "Print Form")):
        c.drawString(x, H - 100, t)
    c.drawString(380, H - 125, "DATE:"); c.drawString(440, H - 125, "mm/dd/yyyy")
    c.drawString(380, H - 140, "PURCHASE ORDER NO.:"); c.drawString(480, H - 140, "8365234")
    c.setFont("Helvetica-Bold", 9); c.drawString(60, H - 175, "VENDOR INFORMATION")
    c.setFont("Helvetica", 5.5); c.drawString(60, H - 190, "VENDOR NAME"); c.drawString(320, H - 190, "SALES PERSON")
    c.setFont("Helvetica-Bold", 9); c.drawString(60, H - 202, "ABC Office Supplies"); c.drawString(320, H - 202, "John Smith")
    c.drawString(60, H - 230, "CUSTOMER INFORMATION")
    c.setFont("Helvetica", 5.5); c.drawString(60, H - 245, "CUSTOMER NAME"); c.drawString(320, H - 245, "CONTACT PERSON")
    c.setFont("Helvetica-Bold", 9); c.drawString(60, H - 257, "Franklin Middle School"); c.drawString(320, H - 257, "Helen Wilson")
    c.setFont("Helvetica-Bold", 8)
    for x, t in ((60, "Item No."), (120, "Details"), (300, "Unit"), (350, "Quantity"), (420, "Unit Price"), (500, "Total")):
        c.drawString(x, H - 300, t)
    c.setFont("Helvetica", 8)
    rows = [("1)", "Pencils HB", "Dozen", "5", "10.00", "50.00"), ("2)", "Paper - A4, Photo copier, 70 gram", "Ream", "10", "3.00", "30.00")]
    for i, r in enumerate(rows):
        for x, t in zip((60, 120, 300, 350, 420, 500), r):
            c.drawString(x, H - 316 - 14 * i, t)
    c.drawString(380, H - 380, "Subtotal"); c.drawString(500, H - 380, "316.00")
    c.drawString(380, H - 394, "Taxes (%)"); c.drawString(450, H - 394, "12"); c.drawString(500, H - 394, "37.92")
    c.setFont("Helvetica-Bold", 8); c.drawString(380, H - 408, "Total"); c.drawString(500, H - 408, "338.12")
    c.save()
    return buf.getvalue()


@pytest.fixture(scope="module")
def po():
    with pymupdf.open(stream=purchase_order_pdf(), filetype="pdf") as pdf:
        layouts = [native_layout(p, i + 1).layout for i, p in enumerate(pdf)]
    return layouts, "\n".join(l.text for l in layouts)


def test_placeholder_detection():
    for v in ("<Phone Number>", ">Email Address>", "[Your Name]", "{{date}}", "mm/dd/yyyy", "dd-mm-yyyy", "<Company Name>"):
        assert is_placeholder(v), v
    for v in ("John Smith", "ABC Office Supplies", "2026-03-14", "5 < 10", "Taxes (%)", "INV-2026-9737", None, ""):
        assert not is_placeholder(v), v
    assert "Company" not in strip_placeholders("<Company Name> ABC Office")


def test_a_purchase_order_is_an_invoice_family_document_not_a_form(po):
    _, text = po
    c = classify(text)
    assert c.category == "invoice", c.scores
    assert c.scores["invoice"] > c.scores["form"] + 0.15, c.scores  # not a close call


def test_pdf_button_captions_are_not_form_evidence():
    only_buttons = "Reset Form  Save Form  Print Form  Subtotal 10.00  Total 11.00  Unit Price  Qty  Invoice number INV-1"
    assert classify(only_buttons).category == "invoice"


def test_purchase_order_fields_are_found_and_nothing_is_invented(po):
    layouts, text = po
    got = {f.name: f for f in extract_fields("invoice", layouts)}
    assert got["invoice_number"].value == "8365234"            # "PURCHASE ORDER NO." is the number label
    assert got["seller_name"].value == "ABC Office Supplies"   # not "INFORMATION", not the caption "VENDOR NAME"
    assert got["buyer_name"].value == "Franklin Middle School"
    assert got["subtotal"].value == "316.00" and got["total_amount"].value == "338.12"
    assert got["tax_amount"].value == "37.92"                  # the amount, not the 12 (%) rate cell
    assert got["invoice_date"].value is None                   # only the "mm/dd/yyyy" hint is printed: nothing to report
    for f in extract_fields("invoice", layouts) + extract_fields("form", layouts):
        assert not is_placeholder(f.value), (f.name, f.value)
        assert "<" not in (f.value or "") and ">" not in (f.value or ""), (f.name, f.value)


def test_form_extraction_does_not_report_template_scaffolding_either(po):
    layouts, _ = po
    for f in extract_fields("form", layouts):
        assert not is_placeholder(f.value) and (f.value or "").lower() not in ("information", "name", "address"), (f.name, f.value)


def test_topics_ignore_placeholders_and_do_not_join_words_across_numbers(po):
    layouts, _ = po
    _, keywords = sections_and_keywords(layouts)
    joined = " ".join(keywords)
    assert "company" not in joined.split() and "gram ream" not in keywords and "copier gram" not in keywords
    assert "copier gram" not in keyword_counts("Paper - A4, Photo copier, 70 gram\nReam of paper, photo copier, 80 gram\n", 10)
    assert "photo copier" in keyword_counts("Photo copier paper. Photo copier toner. Photo copier drum.", 10)


def test_purchase_order_through_the_api_shows_type_shares_and_clean_fields(client):
    from tests.conftest import fields_of, upload, wait_done

    r = upload(client, "purchase_order.pdf", purchase_order_pdf())
    assert r.status_code == 201
    doc_id = r.json()["id"]
    assert wait_done(client, doc_id)["status"] == "completed"
    d = client.get(f"/api/documents/{doc_id}").json()
    assert d["document_type"] == "invoice"
    shares = d["classification_detail"]["shares"]  # the UI shows the runner-up so a close call is visible
    assert abs(sum(shares.values()) - 1.0) < 0.02 and max(shares, key=shares.get) == "invoice"
    assert shares["invoice"] == pytest.approx(d["classification_confidence"], abs=0.001)
    f = fields_of(client, doc_id)
    assert f["invoice_number"]["value"] == "8365234" and f["seller_name"]["value"] == "ABC Office Supplies"
    assert "ABC Office Supplies" in d["summary"] and "<" not in d["summary"] and "INFORMATION" not in d["summary"]
    topics = [x for x in client.get(f"/api/documents/{doc_id}/fields").json() if x["name"] == "main_topics"][0]["value"]
    assert "gram ream" not in topics and "company" not in topics.split("; ")
