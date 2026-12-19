"""Upload validation, safe handling of bad input, and API error shapes."""
import io

import pytest

from tests.conftest import SAMPLES, upload


def test_rejects_unsupported_extension(client):
    r = upload(client, "malware.exe", b"MZ....", "application/octet-stream")
    assert r.status_code == 415 and r.json()["error"]["code"] == "unsupported_file"


def test_rejects_mime_mismatch(client):
    r = upload(client, "a.pdf", (SAMPLES / "transcript.pdf").read_bytes(), "image/png")
    assert r.status_code == 415 and r.json()["error"]["code"] == "mime_mismatch"


def test_rejects_content_that_is_not_the_claimed_type(client):
    r = upload(client, "fake.png", b"%PDF-1.4 this is not a png", "image/png")
    assert r.status_code == 415 and r.json()["error"]["code"] == "content_mismatch"


def test_rejects_empty_file(client):
    r = upload(client, "empty.pdf", b"", "application/pdf")
    assert r.status_code in (415, 422)


def test_rejects_corrupted_pdf_and_image(client):
    r = upload(client, "broken.pdf", b"%PDF-1.7\n garbage garbage", "application/pdf")
    assert r.status_code == 415 and r.json()["error"]["code"] == "corrupted_file"
    r = upload(client, "broken.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 50, "image/png")
    assert r.status_code == 415 and r.json()["error"]["code"] == "corrupted_file"


def test_rejects_oversized_upload(client):
    big = b"%PDF-" + b"0" * (26 * 1024 * 1024)
    r = upload(client, "big.pdf", big, "application/pdf")
    assert r.status_code == 413 and r.json()["error"]["code"] == "file_too_large"


def test_encrypted_pdf_is_rejected(client):
    import pymupdf
    d = pymupdf.open()
    d.new_page().insert_text((72, 72), "secret")
    data = d.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="o", user_pw="u")
    r = upload(client, "locked.pdf", data, "application/pdf")
    assert r.status_code == 415 and r.json()["error"]["code"] == "encrypted_pdf"


def test_path_traversal_in_filename_is_neutralised(client, data_dir):
    r = upload(client, "../../../evil.png", (SAMPLES / "application_form_scan.png").read_bytes(), "image/png")
    assert r.status_code == 201
    doc = r.json()
    assert doc["original_filename"] == "evil.png"
    stored = list((data_dir / "uploads").glob(f"{doc['id']}.*"))
    assert len(stored) == 1 and stored[0].parent == data_dir / "uploads"
    client.delete(f"/api/documents/{doc['id']}")


@pytest.mark.parametrize("bad", ["../etc/passwd", "zzz", "1" * 31, "g" * 32])
def test_invalid_ids_are_404_not_500(client, bad):
    assert client.get(f"/api/documents/{bad}").status_code == 404
    assert client.get(f"/api/documents/{bad}/file").status_code == 404


def test_unknown_document_and_validation_errors(client):
    ghost = "0" * 32
    assert client.get(f"/api/documents/{ghost}/status").status_code == 404
    assert client.post(f"/api/documents/{ghost}/ask", json={"question": "hi there"}).status_code == 404
    r = client.get("/api/documents?sort=bogus")
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_failed"
    r = client.put("/api/settings", json={"preprocessing": "sometimes"})
    assert r.status_code == 422


def test_ask_requires_completed_document_and_valid_question(client, samples):
    d = samples["certificate.pdf"]
    assert client.post(f"/api/documents/{d['id']}/ask", json={"question": ""}).status_code == 422
    assert client.post(f"/api/documents/{d['id']}/ask", json={"question": "x" * 1001}).status_code == 422


def test_search_filter_sort_pagination(client, samples):
    inv = samples["invoice_digital.pdf"]
    r = client.get("/api/documents", params={"type": "invoice"}).json()
    assert r["total"] >= 2 and all(i["document_type"] == "invoice" for i in r["items"])
    r = client.get("/api/documents", params={"search": inv["original_filename"][:8]}).json()
    assert any(i["id"] == inv["id"] for i in r["items"])
    # search looks inside extracted values too, and wildcard characters are escaped
    seller = next(f for f in client.get(f"/api/documents/{inv['id']}/fields").json() if f["name"] == "seller_name")["value"]
    assert any(i["id"] == inv["id"] for i in client.get("/api/documents", params={"search": seller}).json()["items"])
    # LIKE wildcards are escaped: "%%%" must not match every document
    assert client.get("/api/documents", params={"search": "%%%"}).json()["total"] == 0
    p1 = client.get("/api/documents", params={"page_size": 2, "page": 1, "sort": "name", "order": "asc"}).json()
    p2 = client.get("/api/documents", params={"page_size": 2, "page": 2, "sort": "name", "order": "asc"}).json()
    assert len(p1["items"]) == 2 and {i["id"] for i in p1["items"]}.isdisjoint({i["id"] for i in p2["items"]})
    assert client.get("/api/documents", params={"status": "failed"}).json()["total"] == 0


def test_spa_serves_module_scripts_with_a_javascript_mime_type(tmp_path):
    """Regression: on Windows `.mjs` was served as text/plain, so the browser refused the PDF.js worker."""
    import mimetypes

    import app.main  # noqa: F401  (registers the mappings on import)
    assert mimetypes.guess_type("pdf.worker.min.mjs")[0] == "text/javascript"
    assert mimetypes.guess_type("index.js")[0] == "text/javascript"


def test_security_headers_present_and_docs_exempt_from_csp(client):
    r = client.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"] and "object-src 'none'" in r.headers["content-security-policy"]
    assert "content-security-policy" not in client.get("/docs").headers  # Swagger UI needs its CDN assets


def test_unknown_api_path_is_a_json_404_not_the_spa_shell(client):
    r = client.get("/api/this/does/not/exist")
    assert r.status_code == 404 and r.headers["content-type"].startswith("application/json")
    assert r.json()["error"]["code"] in ("not_found", "NotFound", "not-found") or "error" in r.json()


def test_frame_ancestors_are_configurable_and_closed_by_default(monkeypatch):
    from fastapi.testclient import TestClient

    from app.core.config import get_settings
    from app.main import create_app

    monkeypatch.setenv("IDA_FRAME_ANCESTORS", "https://huggingface.co")
    get_settings.cache_clear()
    try:
        r = TestClient(create_app()).get("/api/health")  # no lifespan: the headers do not need the database
    finally:
        monkeypatch.delenv("IDA_FRAME_ANCESTORS")
        get_settings.cache_clear()
    csp = r.headers["content-security-policy"]
    assert "frame-ancestors https://huggingface.co" in csp and "frame-ancestors 'none'" not in csp
    assert "x-frame-options" not in r.headers  # it cannot express an allow-list, so it must not contradict the CSP
