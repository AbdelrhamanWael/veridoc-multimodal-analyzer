"""End-to-end lifecycle with real OCR and real transformer models."""
import json

from sqlalchemy import text

from tests.conftest import SAMPLES, fields_of, upload, wait_done


def truth(name):
    return json.loads((SAMPLES / "ground_truth" / (name.rsplit(".", 1)[0] + ".json")).read_text())


def norm(s):
    return "".join(ch for ch in (s or "").lower() if ch.isalnum())


def test_invoice_lifecycle(client, samples, data_dir):
    d = samples["invoice_digital.pdf"]
    t = truth("invoice_digital.pdf")["fields"]
    assert d["document_type"] == "invoice" and d["status"] == "completed" and d["page_count"] == 1
    assert d["text_source"] == "native" and d["ocr_confidence"] is None
    f = fields_of(client, d["id"])
    for k in ("invoice_number", "invoice_date", "due_date", "seller_name", "buyer_name", "subtotal", "tax_amount", "total_amount"):
        assert norm(f[k]["value"]) == norm(t[k]), (k, f[k]["value"], t[k])
    assert f["total_amount"]["boxes"] and f["total_amount"]["source_page"] == 1
    # all five stages were really executed and timed
    st = client.get(f"/api/documents/{d['id']}/status").json()
    assert [s["key"] for s in st["stages"]] == ["preprocessing", "ocr", "classification", "extraction", "indexing"]
    assert all(s["state"] in ("done", "skipped") for s in st["stages"])
    # question answering with evidence and page reference
    r = client.post(f"/api/documents/{d['id']}/ask", json={"question": "What is the total amount of this invoice?"}).json()
    a = r["assistant_message"]
    assert norm(t["total_amount"]) in norm(a["content"]) and a["meta"]["answerable"]
    assert a["sources"][0]["page"] == 1 and a["sources"][0]["boxes"]
    # correction persists and is used for later answers
    fld = f["total_amount"]
    up = client.patch(f"/api/documents/{d['id']}/fields/{fld['id']}", json={"value": "EUR 1.00"}).json()
    assert up["value"] == "EUR 1.00" and up["is_edited"] and up["original_value"] == fld["value"]
    assert fields_of(client, d["id"])["total_amount"]["value"] == "EUR 1.00"
    a2 = client.post(f"/api/documents/{d['id']}/ask", json={"question": "What is the total amount?"}).json()["assistant_message"]
    assert "1.00" in a2["content"]
    rv = client.post(f"/api/documents/{d['id']}/fields/{fld['id']}/revert").json()
    assert rv["value"] == fld["value"] and not rv["is_edited"]
    assert len(client.get(f"/api/documents/{d['id']}/chat").json()) == 4


def test_delete_leaves_nothing(client, data_dir):
    from app.database.database import SessionLocal
    r = upload(client, "temp.pdf", (SAMPLES / "certificate.pdf").read_bytes())
    doc = r.json()
    assert wait_done(client, doc["id"])["status"] == "completed"
    client.post(f"/api/documents/{doc['id']}/ask", json={"question": "Who is the recipient of this certificate?"})
    i = doc["id"]
    assert (data_dir / "vector_store" / f"{i}.faiss").exists() and list((data_dir / "uploads").glob(f"{i}.*"))
    assert client.delete(f"/api/documents/{i}").status_code == 204
    assert client.get(f"/api/documents/{i}").status_code == 404
    assert not (data_dir / "vector_store" / f"{i}.faiss").exists()
    assert not list((data_dir / "uploads").glob(f"{i}.*")) and not (data_dir / "processed" / i).exists()
    with SessionLocal() as db:
        for tbl in ("documents", "document_pages", "extracted_fields", "document_chunks", "chat_messages"):
            col = "id" if tbl == "documents" else "document_id"
            assert db.execute(text(f"select count(*) from {tbl} where {col}=:i"), {"i": i}).scalar() == 0, tbl
