"""Image preprocessing, OCR accuracy, coordinate back-mapping and PDF handling."""
import cv2
import numpy as np
import pymupdf
import pytest

from app.services import image_processing as ip
from app.services.layout import norm_token
from app.services.ocr_pipeline import ocr_image
from app.services.pdf_service import native_layout, render_page
from evaluation import synth
from evaluation.metrics import cer, wer


@pytest.fixture(scope="module")
def invoice():
    d = synth.make_doc("invoice", "A", 7)
    clean = synth.render_pdf(d.pdf, 150)[0]
    with pymupdf.open(stream=d.pdf, filetype="pdf") as pdf:
        truth = native_layout(pdf[0], 1).layout
    return d, clean, truth


def test_analyze_reports_quality_measurements(invoice):
    _, clean, _ = invoice
    noisy, _ = synth.degrade(clean, "noise", 1)
    m_clean, m_noisy = ip.analyze(clean), ip.analyze(noisy)
    assert m_noisy["noise"] > m_clean["noise"] * 2
    dark, _ = synth.degrade(clean, "lighting", 1)
    assert ip.analyze(dark)["unevenness"] > ip.analyze(clean)["unevenness"]


def test_skew_estimation_and_deskew(invoice):
    _, clean, _ = invoice
    for ang in (-5.0, 3.0, 7.5):
        M = cv2.getRotationMatrix2D((clean.shape[1] / 2, clean.shape[0] / 2), ang, 1.0)
        rot = cv2.warpAffine(clean, M, (clean.shape[1], clean.shape[0]), borderValue=(255, 255, 255))
        est = ip.estimate_skew(cv2.cvtColor(rot, cv2.COLOR_BGR2GRAY))
        assert abs(est - (-ang)) < 0.6 or abs(est - ang) < 0.6  # magnitude recovered within 0.6 degrees
        assert abs(abs(est) - abs(ang)) < 0.6


def test_clean_image_is_not_blindly_processed(invoice):
    _, clean, _ = invoice
    pi = ip.preprocess(clean, detect_rotation=False)
    assert not any(s.startswith(("perspective", "non-local", "illumination", "deskew")) for s in pi.steps)


def test_perspective_detected_for_photo_and_not_for_flat_scan(invoice):
    _, clean, _ = invoice
    photo, _ = synth.degrade(clean, "photo", 3)
    assert ip.detect_quad(photo) is not None
    assert ip.detect_quad(clean) is None


def _localisation(deg, T, clean, truth, kind_ocr=None):
    res = ocr_image(deg, 1)
    ch, cw = clean.shape[:2]
    dh, dw = deg.shape[:2]
    got = [(norm_token(w.text), w.box) for w in res.layout.words if norm_token(w.text)]
    used, inside, matched = set(), 0, 0
    for tw in truth.words:
        t = norm_token(tw.text)
        if not t:
            continue
        eb = synth.map_box(tw.box, (cw, ch), T, (dw, dh))
        pad_y = 0.25 * (eb[3] - eb[1])
        for j, (g, gb) in enumerate(got):
            if g == t and j not in used:
                cx, cy = (gb[0] + gb[2]) / 2, (gb[1] + gb[3]) / 2
                if eb[0] <= cx <= eb[2] and eb[1] - pad_y <= cy <= eb[3] + pad_y:
                    inside += 1
                used.add(j)
                matched += 1
                break
    return res, matched, inside


@pytest.mark.parametrize("kind", ["skew", "photo", "lighting"])
def test_ocr_boxes_map_back_to_original_frame(invoice, kind):
    """Word centres recovered by OCR must fall inside the true word box after back-mapping (>= 95%)."""
    _, clean, truth = invoice
    deg, T = synth.degrade(clean, kind, 3)
    res, matched, inside = _localisation(deg, T, clean, truth)
    assert matched >= 0.75 * len([w for w in truth.words if norm_token(w.text)])
    assert inside / matched >= 0.95, (kind, inside, matched)


def test_ocr_accuracy_on_degraded_scans(invoice):
    d, clean, _ = invoice
    for kind, max_cer in (("clean", 0.03), ("skew", 0.06), ("noise", 0.10), ("lighting", 0.06)):
        deg, _ = synth.degrade(clean, kind, 5)
        res = ocr_image(deg, 1)
        c, w = cer(d.page_text[0], res.layout.text), wer(d.page_text[0], res.layout.text)
        assert c <= max_cer, (kind, c, w)


def test_90_degree_rotation_is_corrected(invoice):
    d, clean, _ = invoice
    rot = cv2.rotate(clean, cv2.ROTATE_90_CLOCKWISE)
    res = ocr_image(rot, 1)
    assert any("rotate" in s for s in res.meta["steps"]), res.meta["steps"]
    assert cer(d.page_text[0], res.layout.text) < 0.08


def test_pdf_native_text_has_boxes_and_page_text():
    d = synth.make_doc("academic_transcript", "A", 1)
    with pymupdf.open(stream=d.pdf, filetype="pdf") as pdf:
        n = native_layout(pdf[0], 1)
    assert n.sufficient and n.layout.source == "native" and n.layout.words
    assert all(0 <= v <= 1 for w in n.layout.words for v in w.box)
    assert "GPA" in n.layout.text


def test_native_boxes_follow_rotated_pages():
    """With /Rotate 90 the text layer boxes must still sit on the ink of the displayed page."""
    d = synth.make_doc("certificate", "A", 2)
    doc = pymupdf.open(stream=d.pdf, filetype="pdf")
    doc[0].set_rotation(90)
    n = native_layout(doc[0], 1)
    img = cv2.cvtColor(render_page(doc[0], 100), cv2.COLOR_BGR2GRAY)
    h, w = img.shape
    ink = (img < 140).astype(np.float32)
    page_ink = ink.mean()
    big = sorted(n.layout.words, key=lambda x: (x.box[2] - x.box[0]) * (x.box[3] - x.box[1]), reverse=True)[:5]
    for wd in big:
        x0, y0, x1, y1 = int(wd.box[0] * w), int(wd.box[1] * h), int(wd.box[2] * w), int(wd.box[3] * h)
        assert ink[y0:y1, x0:x1].mean() > 2 * page_ink
    doc.close()


def test_scanned_pdf_pages_use_ocr_and_text_pdf_uses_native():
    d = synth.make_doc("invoice", "A", 3)
    scan = synth.image_only_pdf([synth.degrade(i, "skew", 1)[0] for i in synth.render_pdf(d.pdf, 150)])
    with pymupdf.open(stream=scan, filetype="pdf") as pdf:
        assert not native_layout(pdf[0], 1).sufficient
    with pymupdf.open(stream=d.pdf, filetype="pdf") as pdf:
        assert native_layout(pdf[0], 1).sufficient
