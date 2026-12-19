"""Multi-page PDFs, scanned PDFs, low-quality images, multiple documents, unanswerable questions, reprocess, stats."""
import io
import json
import re

import pytest
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from evaluation import synth
from tests.conftest import SAMPLES, fields_of, upload, upload_sample, wait_done
from evaluation.metrics import canon


def ask(client, doc_id, q):
    return client.post(f"/api/documents/{doc_id}/ask", json={"question": q}).json()["assistant_message"]


def multipage_pdf() -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    pages = [
        ["Quarterly Operations Report", "Section 1. Overview", "This report summarises the activities of the logistics team during the third quarter."],
        ["Section 2. Warehouse", "The new warehouse in Port Said opened on 5 September 2026 and employs forty staff members.",
         "Average delivery time was reduced to two days."],
        ["Section 3. Budget", "The total budget for the fourth quarter is 250,000 dollars.", "The finance director is Mrs. Dina Lotfy."],
    ]
    for p in pages:
        y = 780
        for ln in p:
            c.setFont("Helvetica", 12)
            c.drawString(60, y, ln)
            y -= 24
        c.showPage()
    c.save()
    return buf.getvalue()


def test_multipage_pdf_page_references(client):
    r = upload(client, "report.pdf", multipage_pdf(), "application/pdf")
    d = r.json()
    assert wait_done(client, d["id"])["status"] == "completed"
    doc = client.get(f"/api/documents/{d['id']}").json()
    assert doc["page_count"] == 3 and [p["page_number"] for p in doc["pages"]] == [1, 2, 3]
    a = ask(client, d["id"], "When did the new warehouse open?")
    assert a["meta"]["answerable"] and "5 September 2026" in a["content"] and a["sources"][0]["page"] == 2
    a = ask(client, d["id"], "What is the total budget for the fourth quarter?")
    assert a["meta"]["answerable"] and "250,000" in a["content"] and a["sources"][0]["page"] == 3
    # page-level text and page images
    assert "Port Said" in client.get(f"/api/documents/{d['id']}/pages/2").json()["text"]
    img = client.get(f"/api/documents/{d['id']}/pages/3/image?w=600")
    assert img.status_code == 200 and img.headers["content-type"] == "image/jpeg"
    assert client.get(f"/api/documents/{d['id']}/pages/9").status_code == 404
    assert client.get(f"/api/documents/{d['id']}/pages/1/image?variant=processed").status_code == 404  # native page: not preprocessed
    # summary question is grounded in the document
    s = ask(client, d["id"], "What is this document about?")
    assert s["meta"]["method"] == "summary" and s["content"]


def test_scanned_pdf_uses_ocr_and_keeps_page_references(client, samples):
    d = samples["certificate_scanned.pdf"]
    assert d["text_source"] == "ocr" and d["ocr_confidence"] and all(p["source"] == "ocr" for p in d["pages"])
    assert d["pages"][0]["has_processed_image"]
    assert client.get(f"/api/documents/{d['id']}/pages/1/image?variant=processed").headers["content-type"] == "image/png"
    t = json.loads((SAMPLES / "ground_truth" / "certificate_scanned.json").read_text())["fields"]
    f = fields_of(client, d["id"])
    assert canon(f["issuing_organization"]["value"]) == canon(t["issuing_organization"])
    assert canon(f["issue_date"]["value"]) == canon(t["issue_date"])
    assert canon(f["recipient_name"]["value"]) == canon(t["recipient_name"])


def test_low_quality_photo_is_preprocessed_and_extracted(client, samples):
    d = samples["invoice_photo.jpg"]
    steps = d["pages"][0]["page_metadata"]["steps"]
    assert "perspective correction" in steps
    t = json.loads((SAMPLES / "ground_truth" / "invoice_photo.json").read_text())["fields"]
    f = fields_of(client, d["id"])
    ok = sum(canon(f[k]["value"]) == canon(v) for k, v in t.items() if k in f)
    assert ok >= 8, (ok, {k: f[k]["value"] for k in t if k in f})
    # OCR word boxes are served in the original frame
    page = client.get(f"/api/documents/{d['id']}/pages/1?words=true").json()
    assert page["lines"] and page["lines"][0]["words"][0]["box"]


def test_unanswerable_questions_abstain_with_reason(client, samples):
    for name in ("invoice_digital.pdf", "transcript.pdf", "certificate.pdf"):
        for q in synth.UNANSWERABLE[:3]:
            a = ask(client, samples[name]["id"], q)
            assert a["meta"]["answerable"] is False and "could not find" in a["content"].lower(), (name, q, a["content"])
            assert a["meta"]["reason"]


def test_answers_never_mix_documents_and_history_is_per_document(client, samples):
    inv, tr = samples["invoice_digital.pdf"], samples["transcript.pdf"]
    f_inv, f_tr = fields_of(client, inv["id"]), fields_of(client, tr["id"])
    n0 = len(client.get(f"/api/documents/{tr['id']}/chat").json())
    a = ask(client, tr["id"], "What is the invoice number?")
    assert not a["meta"]["answerable"] or f_inv["invoice_number"]["value"] not in a["content"]
    a = ask(client, inv["id"], "What is the student's GPA?")
    assert not a["meta"]["answerable"]
    assert len(client.get(f"/api/documents/{tr['id']}/chat").json()) == n0 + 2
    assert all(f_inv["total_amount"]["value"] not in m["content"] for m in client.get(f"/api/documents/{tr['id']}/chat").json())
    # evidence always names the document it came from
    a = ask(client, inv["id"], "Who issued the invoice?")
    assert a["sources"][0]["document_id"] == inv["id"] and a["sources"][0]["filename"] == inv["original_filename"]


def test_follow_up_question_uses_conversation_context(client, samples):
    d = samples["transcript.pdf"]
    ask(client, d["id"], "What is the student's name?")
    a = ask(client, d["id"], "And the student ID?")
    assert a["meta"]["answerable"] and fields_of(client, d["id"])["student_id"]["value"] in a["content"]


def test_a_short_complete_question_is_not_treated_as_a_follow_up(client, samples):
    """Regression: any question of five words or fewer used to inherit the previous question, which pulled an unrelated
    passage into retrieval and made the assistant answer ('DELTA') instead of abstaining."""
    d = samples["transcript.pdf"]
    ask(client, d["id"], "Which courses are listed?")
    a = ask(client, d["id"], "Which airline operated the flight?")
    assert not a["meta"]["answerable"] and a["sources"], a["content"]
    a = ask(client, d["id"], "Who is the pilot?")
    assert not a["meta"]["answerable"]


def test_list_questions_return_items_with_pages(client, samples):
    d = samples["transcript.pdf"]
    titles = json.loads((SAMPLES / "ground_truth" / "transcript.json").read_text())["fields"]["courses"]
    a = ask(client, d["id"], "Which courses are listed in the transcript?")
    assert a["meta"]["kind"] == "list" and all(t in a["content"] for t in titles)
    a = ask(client, samples["invoice_digital.pdf"]["id"], "List the important dates.")
    assert a["meta"]["kind"] == "list" and "(page 1)" in a["content"]


def test_suggested_questions_follow_document_type_and_fields(client, samples):
    inv = client.get(f"/api/documents/{samples['invoice_digital.pdf']['id']}/suggestions").json()
    tr = client.get(f"/api/documents/{samples['transcript.pdf']['id']}/suggestions").json()
    assert "What is the total amount?" in inv and any("GPA" in q for q in tr) and not any("GPA" in q for q in inv)


def test_reprocess_and_no_duplicate_work(client):
    r = upload(client, "re.pdf", (SAMPLES / "certificate.pdf").read_bytes())
    i = r.json()["id"]
    wait_done(client, i)
    r1 = client.post(f"/api/documents/{i}/reprocess")
    assert r1.status_code == 200
    assert client.post(f"/api/documents/{i}/reprocess").status_code == 409  # already queued/processing
    assert wait_done(client, i)["status"] == "completed"
    assert client.get(f"/api/documents/{i}").json()["attempts"] == 2
    assert len(fields_of(client, i)) > 3
    client.delete(f"/api/documents/{i}")


def test_delete_while_processing_is_clean(client, data_dir):
    r = upload(client, "race.png", (SAMPLES / "application_form_scan.png").read_bytes())
    i = r.json()["id"]
    assert client.delete(f"/api/documents/{i}").status_code == 204
    import time
    time.sleep(4)  # let the worker notice and clean up
    assert not list((data_dir / "uploads").glob(f"{i}.*")) and not (data_dir / "processed" / i).exists()
    assert not (data_dir / "vector_store" / f"{i}.faiss").exists()


def test_stats_and_analytics_come_from_real_data(client, samples):
    ov = client.get("/api/stats/overview").json()
    assert ov["total"] >= 6 and ov["completed"] >= 6 and ov["category_count"] >= 3 and ov["by_category"]["invoice"] >= 2
    an = client.get("/api/stats/analytics?days=14").json()
    assert sum(p["uploads"] for p in an["uploads_over_time"]) >= 6 and len(an["uploads_over_time"]) == 14
    assert {x["type"] for x in an["type_distribution"]} >= {"invoice", "certificate"}
    assert an["stage_durations"] and an["ocr_confidence_distribution"] and sum(x["documents"] for x in an["ocr_confidence_distribution"]) >= 2
    assert an["assistant"]["answered"] + an["assistant"]["abstained"] >= 1


def test_settings_roundtrip_and_validation(client):
    s = client.put("/api/settings", json={"display_name": "Test User", "preprocessing": "off", "ocr_psm": 6}).json()["values"]
    assert s["display_name"] == "Test User" and s["preprocessing"] == "off" and s["ocr_psm"] == 6
    assert client.put("/api/settings", json={"qa_min_score": 5}).status_code == 422
    assert client.put("/api/settings", json={"unknown_key": 1}).status_code == 422
    s = client.post("/api/settings/reset").json()["values"]
    assert s["preprocessing"] == "auto" and s["ocr_psm"] == 3


def test_models_info_and_health_endpoints(client):
    m = {x["key"]: x for x in client.get("/api/system/models").json()}
    assert set(m) == {"ocr", "embedding", "qa"} and m["ocr"]["loaded"]
    assert m["embedding"]["name"] == "sentence-transformers/all-MiniLM-L6-v2" and m["qa"]["name"] == "distilbert-base-cased-distilled-squad"
    info = client.get("/api/system/info").json()
    assert info["storage"]["documents"] >= 1 and client.get("/api/health").json()["status"] == "ok"
