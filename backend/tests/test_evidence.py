"""Traceable evidence, ambiguity, corrections, summaries, failure cleanup and analytics scoping."""
import io
from datetime import timedelta
from types import SimpleNamespace

import pymupdf
import pytest
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from app.services import answering as ans
from app.services.extraction_service import Hit, _result, extract_courses, extract_fields, Ctx
from app.services.pdf_service import native_layout
from tests.conftest import fields_of, upload, upload_sample, wait_done


def pdf_pages(pages: list[list[str]]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    for p in pages:
        y = 780
        for ln in p:
            c.setFont("Helvetica", 12)
            c.drawString(60, y, ln)
            y -= 22
        c.showPage()
    c.save()
    return buf.getvalue()


def layouts_of(pdf: bytes):
    with pymupdf.open(stream=pdf, filetype="pdf") as d:
        return [native_layout(p, i + 1).layout for i, p in enumerate(d)]


def ask(client, doc_id, q):
    return client.post(f"/api/documents/{doc_id}/ask", json={"question": q}).json()["assistant_message"]


# ----------------------------------------------------------------------------- extraction evidence (no server needed)
def test_field_on_later_page_is_found_with_its_page_and_evidence():
    lays = layouts_of(pdf_pages([["Invoice", "Thank you for your business."],
                                 ["Invoice Number: INV-2026-77", "Invoice Date: 5 March 2026", "Total: $1,250.00"]]))
    f = {x.name: x for x in extract_fields("invoice", lays)}
    assert f["invoice_number"].value == "INV-2026-77" and f["invoice_number"].page == 2
    assert f["invoice_number"].boxes and f["invoice_number"].boxes[0]["page"] == 2
    assert f["invoice_number"].supporting and "INV-2026-77" in f["invoice_number"].supporting
    assert f["invoice_number"].ocr_quality == 1.0 and f["invoice_number"].state == "extracted"


def test_course_confidence_comes_from_course_rows_not_page_one():
    lays = layouts_of(pdf_pages([["Official Transcript", "Student Name: Samir Sabry"],
                                 ["Fall 2023", "Code  Course Title  Credits  Grade", "CSE401  Machine Learning  4  C+",
                                  "CSE305  Database Systems  3  B"]]))
    for l in lays[0].lines:  # page one is badly read; the rows on page two are fine
        l.conf = 20.0
        for w in l.words:
            w.conf = 20.0
    r = extract_courses(Ctx(lays))
    assert r.value and r.page == 2 and len(r.items) == 2
    assert r.confidence >= 0.85 and r.ocr_quality == 1.0 and r.state == "extracted"
    assert all(it["page"] == 2 and it["text"] and it["box"] for it in r.items)  # row-to-page evidence
    # and the reverse: poorly read rows lower it, regardless of a clean page one
    lays2 = layouts_of(pdf_pages([["Official Transcript"], ["CSE401  Machine Learning  4  C+"]]))
    for l in lays2[1].lines:
        l.conf = 30.0
    r2 = extract_courses(Ctx(lays2))
    assert r2.ocr_quality == 0.3 and r2.confidence < 0.4 and r2.state == "low_quality"


def test_confidence_uses_supporting_words_and_state_reflects_quality():
    lay = layouts_of(pdf_pages([["Invoice Number: INV-9"]]))[0]
    words = [w for w in lay.words if "INV" in w.text]
    for w in words:
        w.conf = 40.0
    r = _result("invoice_number", "Invoice number", Hit("INV-9", words, 1, 0, "same", 0.95, "Invoice Number: INV-9"))
    assert r.ocr_quality == 0.4 and r.state == "low_quality" and r.confidence < 0.4
    h = Hit("A", words, 1, 0, "same", 0.95, "x", alts=["B"])
    assert _result("x", "X", h).state == "ambiguous" and _result("x", "X", h).alternatives == ["B"]
    assert _result("x", "X", None).state == "missing"


def test_ambiguous_label_keeps_first_value_but_flags_candidates():
    lays = layouts_of(pdf_pages([["Invoice Number: INV-1", "Invoice Number: INV-2", "Total: $5.00"]]))
    f = {x.name: x for x in extract_fields("invoice", lays)}
    assert f["invoice_number"].value == "INV-1" and f["invoice_number"].state == "ambiguous"
    assert f["invoice_number"].alternatives == ["INV-2"]


def test_qa_fallback_searches_every_page():
    class FakeQA:
        def answer(self, q, ctx):
            if "Acme Holdings" in ctx:
                i = ctx.index("Acme Holdings")
                return SimpleNamespace(text="Acme Holdings", score=0.9, start=i, end=i + 13)
            return None
    lays = layouts_of(pdf_pages([["Invoice", "Total: $5.00"], ["Prepared on behalf of", "Acme Holdings"]]))
    f = {x.name: x for x in extract_fields("invoice", lays, qa=FakeQA())}
    assert f["buyer_name"].value == "Acme Holdings" and f["buyer_name"].page == 2
    assert f["buyer_name"].method == "transformer-qa" and f["buyer_name"].boxes[0]["page"] == 2


# ----------------------------------------------------------------------------- intent ambiguity and follow-ups
def _avail(**kw):
    return {k: SimpleNamespace(value=v, label=k) for k, v in kw.items()}


def test_ambiguous_question_matches_several_fields_and_clear_ones_one():
    av = _avail(total_amount="$10", tax_amount="$1", date_of_birth="1 Jan 2000", issue_date="2 Feb 2020")
    assert len(ans.match_intents("What is the total tax?", av, use_embeddings=False)) == 2
    assert len(ans.match_intents("What is the total amount due?", av, use_embeddings=False)) == 1
    m = ans.match_intents("What is the date of birth?", av, use_embeddings=False)
    assert len(m) == 1 and m[0].fields == ["date_of_birth"]


def test_followup_detection_does_not_swallow_complete_questions():
    assert ans._is_followup("And the student ID?") and ans._is_followup("What about the tax?") and ans._is_followup("Who signed it?")
    assert not ans._is_followup("When did the new warehouse open?")
    assert not ans._is_followup("What is the total budget for the fourth quarter?")


# ----------------------------------------------------------------------------- API behaviour
def test_correction_drives_answers_and_summary_and_revert_restores(client):
    d = upload_sample(client, "invoice_digital.pdf")
    f = fields_of(client, d["id"])
    old_total = f["total_amount"]["value"]
    assert old_total and old_total in d["summary"]
    r = client.patch(f"/api/documents/{d['id']}/fields/{f['total_amount']['id']}", json={"value": "$9,999.99"})
    assert r.status_code == 200 and r.json()["state"] == "corrected"
    # the stored summary follows the correction
    doc = client.get(f"/api/documents/{d['id']}").json()
    assert "$9,999.99" in doc["summary"] and old_total not in doc["summary"]
    # field answer uses the corrected value and says so
    a = ask(client, d["id"], "What is the total amount?")
    assert "$9,999.99" in a["content"] and a["meta"]["uses_correction"] is True
    ev = a["sources"][0]
    assert ev["corrected"] is True and ev["original_value"] == old_total
    # summary answer: current values, one citation per claim
    s = ask(client, d["id"], "What is this document about?")
    assert "$9,999.99" in s["content"] and old_total not in s["content"] and s["meta"]["uses_correction"] is True
    claimed = {e["field_name"]: e["claim"] for e in s["sources"] if e.get("claim")}
    assert "total_amount" in claimed and "9,999.99" in claimed["total_amount"]
    assert len({e["field_name"] for e in s["sources"]}) == len(s["sources"]) >= 2  # distinct sources, not one generic chunk
    # revert restores both
    client.post(f"/api/documents/{d['id']}/fields/{f['total_amount']['id']}/revert")
    assert old_total in client.get(f"/api/documents/{d['id']}").json()["summary"]
    assert ask(client, d["id"], "What is the total amount?")["meta"]["uses_correction"] is False


def test_ambiguous_question_asks_for_clarification(client):
    d = upload_sample(client, "invoice_digital.pdf")
    a = ask(client, d["id"], "What is the total tax?")
    assert a["meta"]["needs_clarification"] and a["meta"]["answerable"] is False and a["meta"]["method"] == "clarification"
    assert len(a["meta"]["clarification"]) >= 2 and "Which one do you mean" in a["content"]
    # the suggested follow-up question is answered directly
    b = ask(client, d["id"], a["meta"]["clarification"][0])
    assert b["meta"]["answerable"] and b["meta"]["method"] == "extracted-field"


def test_unanswerable_and_cross_type_questions_abstain_with_a_reason(client):
    d = upload_sample(client, "invoice_digital.pdf")
    for q in ("What is the student's GPA?", "What is the warranty period of the engine?"):
        a = ask(client, d["id"], q)
        assert a["meta"]["answerable"] is False and a["meta"]["abstain_code"]
        assert "could not find" in a["content"].lower()


def test_complete_new_question_is_not_contaminated_by_the_previous_one(client):
    pdf = pdf_pages([["Quarterly Operations Report", "The new warehouse in Port Said opened on 5 September 2026."],
                     ["The total budget for the fourth quarter is 250,000 dollars.", "The finance director is Mrs. Dina Lotfy."]])
    r = upload(client, "ops.pdf", pdf, "application/pdf").json()
    assert wait_done(client, r["id"])["status"] == "completed"
    a1 = ask(client, r["id"], "When did the new warehouse open?")
    assert a1["meta"]["answerable"] and a1["sources"][0]["page"] == 1
    a2 = ask(client, r["id"], "What is the total budget for the fourth quarter?")
    assert a2["meta"]["answerable"] and "250,000" in a2["content"] and a2["sources"][0]["page"] == 2


def test_citation_contains_the_answer_and_points_to_its_page(client):
    pdf = pdf_pages([["Overview", "The report covers logistics."],
                     ["Warehouse", "The new warehouse in Alexandria opened on 12 March 2026 and employs sixty staff."]])
    r = upload(client, "wh.pdf", pdf, "application/pdf").json()
    assert wait_done(client, r["id"])["status"] == "completed"
    a = ask(client, r["id"], "When did the new warehouse in Alexandria open?")
    assert a["meta"]["answerable"] and a["meta"]["method"] == "transformer-qa"
    e = a["sources"][0]
    assert a["content"] in e["text"] and e["page"] == 2 and e["span"] and e["boxes"] and all(b["page"] == 2 for b in e["boxes"])
    assert e["text"][e["span"][0]:e["span"][1]] == a["content"]
    assert a["meta"]["score_kind"] == "model_span_score"


def test_failed_processing_leaves_no_partial_results(client):
    blank = io.BytesIO()
    c = canvas.Canvas(blank, pagesize=A4)
    c.showPage()
    c.save()
    r = upload(client, "blank.pdf", blank.getvalue(), "application/pdf").json()
    st = wait_done(client, r["id"])
    assert st["status"] == "failed"
    doc = client.get(f"/api/documents/{r['id']}").json()
    assert doc["summary"] is None and doc["document_type"] is None and doc["page_count"] == 0 and doc["pages"] == []
    assert client.get(f"/api/documents/{r['id']}/fields").json() == []
    assert any(x["count"] >= 1 for x in client.get("/api/stats/analytics?days=7").json()["failures_by_stage"])


def test_reprocess_replaces_every_derived_result(client):
    d = upload_sample(client, "invoice_digital.pdf")
    f = fields_of(client, d["id"])
    client.patch(f"/api/documents/{d['id']}/fields/{f['total_amount']['id']}", json={"value": "$1.00"})
    ask(client, d["id"], "What is the invoice number?")
    assert client.get(f"/api/documents/{d['id']}/chat").json()
    assert client.post(f"/api/documents/{d['id']}/reprocess").status_code == 200
    assert wait_done(client, d["id"])["status"] == "completed"
    f2 = fields_of(client, d["id"])
    assert f2["total_amount"]["is_edited"] is False and f2["total_amount"]["value"] == f["total_amount"]["value"]
    assert client.get(f"/api/documents/{d['id']}/chat").json() == []  # citations of the old run are gone with it


def test_fields_expose_ocr_quality_state_and_heuristic_label(client):
    d = upload_sample(client, "invoice_digital.pdf")
    for f in client.get(f"/api/documents/{d['id']}/fields").json():
        assert f["confidence_kind"] == "heuristic" and f["state"] in ("extracted", "low_quality", "ambiguous", "missing", "corrected")
        if f["value"] and f["group"] == "core":
            assert f["ocr_quality"] is not None and 0 <= f["ocr_quality"] <= 1
    assert d["classification_detail"]["status"] in ("confident", "uncertain", "abstained")


# ----------------------------------------------------------------------------- analytics
def test_analytics_range_applies_to_everything_and_excludes_incomplete_runs(client, samples):
    from app.database.database import SessionLocal
    from app.models import ChatMessage, Document, utcnow

    old = utcnow() - timedelta(days=90)
    with SessionLocal() as db:
        base = client.get("/api/stats/analytics?days=14").json()
        life0 = base["lifetime"]["total"]
        db.add(Document(original_filename="old.pdf", stored_filename="old_x1.pdf", storage_path="uploads/old_x1.pdf", mime_type="application/pdf",
                        file_size=111, status="completed", document_type="invoice", processing_ms=900_000, uploaded_at=old))
        db.add(Document(original_filename="stuck.pdf", stored_filename="stuck_x2.pdf", storage_path="uploads/stuck_x2.pdf",
                        mime_type="application/pdf", file_size=222, status="failed", processing_stage="ocr", processing_ms=800_000,
                        document_type="invoice"))
        db.add(Document(original_filename="half.pdf", stored_filename="half_x3.pdf", storage_path="uploads/half_x3.pdf",
                        mime_type="application/pdf", file_size=333, status="processing", processing_ms=700_000))
        db.flush()
        did = db.query(Document.id).filter_by(original_filename="stuck.pdf").scalar()
        db.add(ChatMessage(document_id=did, role="assistant", content="x", created_at=old, meta={"answerable": True, "method": "none"}))
        db.commit()
    a = client.get("/api/stats/analytics?days=14").json()
    assert a["lifetime"]["total"] == life0 + 3
    assert a["totals"]["total"] == base["totals"]["total"] + 2          # the 90-day-old upload is outside the range
    assert a["totals"]["failed"] == base["totals"]["failed"] + 1 and a["totals"]["processing"] == base["totals"]["processing"] + 1
    assert a["totals"]["avg_processing_ms"] == base["totals"]["avg_processing_ms"]  # failed/unfinished runs never enter the average
    assert a["assistant"]["questions"] == base["assistant"]["questions"]            # the old question is outside the range too
    assert sum(x["documents"] for x in a["processing_time_distribution"]) == sum(x["documents"] for x in base["processing_time_distribution"])
    assert {"stage": "ocr", "count": 1} in a["failures_by_stage"] or any(x["stage"] == "ocr" and x["count"] >= 1 for x in a["failures_by_stage"])
    wide = client.get("/api/stats/analytics?days=180").json()
    assert wide["totals"]["total"] == a["totals"]["total"] + 1
    assert a["range"]["basis"] == "uploaded_at" and a["totals"]["upload_bytes"] == a["totals"]["storage_bytes"]
    assert a["extraction_by_type"] and {"coverage", "low_quality", "ambiguous"} <= set(a["extraction_by_type"][0])
