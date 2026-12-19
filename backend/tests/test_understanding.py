"""Classification and structured extraction on synthetic documents (native text layer)."""
import pymupdf
import pytest

from app.services.classification_service import classify
from app.services.extraction_service import extract_fields
from app.services.layout import PageLayout, Word, lines_from_geometry
from app.services.pdf_service import native_layout
from evaluation import synth
from evaluation.metrics import canon

CATS = ["invoice", "academic_transcript", "university_document", "certificate", "form", "business_document", "other"]


def layouts_of(doc):
    with pymupdf.open(stream=doc.pdf, filetype="pdf") as pdf:
        return [native_layout(p, i + 1).layout for i, p in enumerate(pdf)]


@pytest.mark.parametrize("variant", ["A", "B"])
@pytest.mark.parametrize("cat", CATS)
def test_classification(cat, variant):
    for seed in range(3):
        d = synth.make_doc(cat, variant, seed)
        c = classify("\n".join(l.text for l in layouts_of(d)))
        assert c.category == cat, (cat, variant, seed, c.scores)
        assert 0.0 <= c.confidence <= 1.0 and c.method == "rules+embedding-prototypes"


@pytest.mark.parametrize("variant", ["A", "B"])
@pytest.mark.parametrize("cat", [c for c in CATS if c not in ("other",)])
def test_field_extraction_matches_ground_truth(cat, variant):
    for seed in range(3):
        d = synth.make_doc(cat, variant, seed)
        got = {f.name: f for f in extract_fields(cat, layouts_of(d))}
        for k, v in d.fields.items():
            if k in ("courses", "parties"):
                continue
            g = got[k].value if k in got else None
            assert canon(g) == canon(v), (d.name, k, v, g)


def test_every_field_carries_evidence_fields():
    d = synth.make_doc("invoice", "A", 1)
    for f in extract_fields("invoice", layouts_of(d)):
        if f.group == "core" and f.value:
            assert 0 < f.confidence <= 1 and f.page == 1 and f.supporting and f.method != "not-found" and f.boxes
            b = f.boxes[0]
            assert 0 <= b["x0"] < b["x1"] <= 1 and 0 <= b["y0"] < b["y1"] <= 1


def test_missing_values_are_null_not_invented():
    """Certificates without an expiry date, invoices without any due date: the field must be None."""
    certs = [synth.make_doc("certificate", "A", s) for s in range(8)]
    no_expiry = [d for d in certs if d.fields["expiration_date"] is None]
    assert no_expiry, "generator must produce certificates without expiry"
    for d in no_expiry:
        got = {f.name: f for f in extract_fields("certificate", layouts_of(d))}
        assert got["expiration_date"].value is None and got["expiration_date"].confidence is None
    # a bare page with no invoice content yields no invoice fields at all
    words = [Word(w, (0.1 + i * 0.05, 0.1, 0.14 + i * 0.05, 0.12), 99.0) for i, w in enumerate("Just some unrelated words here".split())]
    lay = PageLayout(1, 1000, 1400, "ocr", lines_from_geometry(words, 1000, 1400))
    f = {x.name: x.value for x in extract_fields("invoice", [lay])}
    assert f["total_amount"] is None and f["invoice_number"] is None and f["due_date"] is None


def test_transcript_course_table_with_grades_and_terms():
    d = synth.make_doc("academic_transcript", "A", 2)
    got = {f.name: f for f in extract_fields("academic_transcript", layouts_of(d))}
    items = got["courses"].items
    assert [i["title"] for i in items] == d.fields["courses"]
    assert all(i["grade"] and i["credits"] and i["term"] for i in items)
    assert got["courses"].group == "table" and len({i["term"] for i in items}) == 2


def test_label_value_below_and_right_neighbour_strategies():
    a = {f.name: f for f in extract_fields("invoice", layouts_of(synth.make_doc("invoice", "A", 0)))}
    b = {f.name: f for f in extract_fields("invoice", layouts_of(synth.make_doc("invoice", "B", 0)))}
    assert a["buyer_name"].method == "label-below" and b["buyer_name"].method == "label-below"
    assert a["invoice_number"].method in ("label-right", "label-same") and b["invoice_number"].method == "label-below"


def test_generic_entities_are_extracted():
    f = {x.name: x for x in extract_fields("form", layouts_of(synth.make_doc("form", "A", 0)))}
    assert f["dates"].items and all("boxes" in i for i in f["dates"].items) and f["emails"].value
    assert f["form_title"].value.upper().endswith("FORM")


def test_total_not_confused_with_subtotal_or_line_total():
    for variant in ("A", "B"):
        for seed in range(4):
            d = synth.make_doc("invoice", variant, seed)
            got = {f.name: f for f in extract_fields("invoice", layouts_of(d))}
            assert canon(got["total_amount"].value) == canon(d.fields["total_amount"]) != canon(d.fields["subtotal"])
