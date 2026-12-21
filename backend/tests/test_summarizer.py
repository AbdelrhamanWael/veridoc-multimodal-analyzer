from __future__ import annotations

from app.services.summarizer import _LOW_OCR_NOTE, _is_noisy_sentence, extractive_summary


def test_is_noisy_sentence_detects_garbled_ocr():
    assert _is_noisy_sentence("Sur of the abe il | Weight (kg) ... Ne ic 71.6 3") is True
    assert _is_noisy_sentence("12.4 45.6 78.9 10.1 22.3") is True
    assert _is_noisy_sentence("This agreement outlines the consulting services provided to the client.") is False


def test_extractive_summary_returns_low_ocr_note_when_all_noisy():
    noisy = "Sur of the abe il | Weight (kg) ... Ne ic 71.6 3. ||| ## %% 12 34 56."
    summary, method = extractive_summary(noisy, ocr_confidence=48.0)
    assert method == "extractive"
    assert summary == _LOW_OCR_NOTE


def test_extractive_summary_filters_noise_and_flags_low_ocr():
    text = (
        "Sur of the abe il | Weight (kg) ... Ne ic 71.6 3.\n"
        "The applicant submitted a complete medical clearance form for university enrollment."
    )
    summary, method = extractive_summary(text, ocr_confidence=58.0)
    assert method == "extractive"
    assert summary.startswith(_LOW_OCR_NOTE)
    assert "medical clearance form" in summary
    assert "Sur of the abe" not in summary


def test_extractive_summary_clean_document_has_no_warning():
    text = (
        "The vendor agrees to deliver all software deliverables by December 31.\n"
        "Payment terms are net thirty days from the invoice date."
    )
    summary, method = extractive_summary(text, ocr_confidence=94.0)
    assert method == "extractive"
    assert _LOW_OCR_NOTE not in summary
    assert "software deliverables" in summary
