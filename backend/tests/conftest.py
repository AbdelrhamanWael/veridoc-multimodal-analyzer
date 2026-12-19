"""Test configuration: an isolated data directory is selected BEFORE the app is imported (settings are read at import)."""
import os
import tempfile
import time
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="ida_test_")
os.environ["IDA_DATA_DIR"] = _TMP
os.environ["IDA_AUTO_MIGRATE"] = "true"
os.environ["IDA_WARMUP_MODELS"] = "false"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

SAMPLES = Path(__file__).resolve().parents[2] / "sample_documents"
MIME = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}


@pytest.fixture(scope="session")
def client():
    from app.workers.processor import queue

    with TestClient(app) as c:
        yield c
        queue.wait_idle(120)  # a still-running worker would otherwise log after pytest has closed its streams


@pytest.fixture(scope="session")
def data_dir() -> Path:
    return Path(_TMP)


def upload(client, name: str, data: bytes, mime: str | None = None):
    mime = mime or MIME[Path(name).suffix.lower()]
    return client.post("/api/documents", files={"file": (name, data, mime)})


def wait_done(client, doc_id: str, timeout: float = 240.0) -> dict:
    t0 = time.time()
    while time.time() - t0 < timeout:
        st = client.get(f"/api/documents/{doc_id}/status").json()
        if st["status"] in ("completed", "failed"):
            return st
        time.sleep(0.5)
    raise TimeoutError(f"document {doc_id} did not finish in {timeout}s")


def upload_sample(client, name: str) -> dict:
    r = upload(client, name, (SAMPLES / name).read_bytes())
    assert r.status_code == 201, r.text
    doc = r.json()
    st = wait_done(client, doc["id"])
    assert st["status"] == "completed", st
    return client.get(f"/api/documents/{doc['id']}").json()


@pytest.fixture(scope="session")
def samples(client):
    """All demo documents processed once per test session (real OCR + real models)."""
    names = ["invoice_digital.pdf", "invoice_photo.jpg", "transcript.pdf", "application_form_scan.png", "certificate.pdf",
             "certificate_scanned.pdf"]
    ids = {}
    for n in names:
        r = upload(client, n, (SAMPLES / n).read_bytes())
        assert r.status_code == 201, r.text
        ids[n] = r.json()["id"]
    out = {}
    for n, i in ids.items():
        st = wait_done(client, i)
        assert st["status"] == "completed", (n, st)
        out[n] = client.get(f"/api/documents/{i}").json()
    return out


def fields_of(client, doc_id: str) -> dict:
    return {f["name"]: f for f in client.get(f"/api/documents/{doc_id}/fields").json()}
