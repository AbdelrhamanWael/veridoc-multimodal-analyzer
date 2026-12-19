"""Chunking, embeddings, FAISS retrieval and transformer QA."""
import re

import numpy as np
import pymupdf
import pytest

from app.services import retrieval_service as rs
from app.services.chunking import chunk_pages
from app.services.embedding_service import get_embedder
from app.services.pdf_service import native_layout
from app.services.qa_model import get_qa
from evaluation import synth


def layouts_of(doc):
    with pymupdf.open(stream=doc.pdf, filetype="pdf") as pdf:
        return [native_layout(p, i + 1).layout for i, p in enumerate(pdf)]


def test_chunks_keep_page_numbers_line_ranges_and_boxes():
    d = synth.make_doc("academic_transcript", "A", 0)
    lays = layouts_of(d)
    chunks = chunk_pages(lays)
    assert chunks and all(c.page == 1 and c.boxes and c.line_start <= c.line_end for c in chunks)
    assert [c.index for c in chunks] == list(range(len(chunks)))
    assert all(len(c.text.split()) <= 160 for c in chunks)
    covered = {i for c in chunks for i in range(c.line_start, c.line_end + 1)}
    assert covered == {l.index for l in lays[0].lines}  # nothing is lost between chunks


def test_embeddings_are_normalised_and_semantic():
    e = get_embedder().encode(["What is the total amount due on the invoice?", "How much must be paid in total?",
                               "The cat sat on the warm windowsill."])
    assert e.shape == (3, 384) and np.allclose(np.linalg.norm(e, axis=1), 1.0, atol=1e-4)
    assert e[0] @ e[1] > e[0] @ e[2] + 0.2


def test_faiss_retrieval_ranks_relevant_chunk_first_and_delete_removes_index(data_dir):
    texts = ["Payment must be made by bank transfer within thirty days.", "The student completed Linear Algebra with grade A.",
             "Hiking boots and sunscreen are recommended for the trail.", "The invoice total is 1,200 dollars including tax."]
    vecs = get_embedder().encode(texts)
    did = "ab" * 16
    rs.build_index(did, vecs)
    assert rs.index_exists(did)
    q = get_embedder().encode(["Which grade did the student get in algebra?"])[0]
    hits = rs.search([did], q, 3, question="grade student algebra", texts={(did, i): t for i, t in enumerate(texts)})
    assert hits[0].row == 1 and hits[0].dense > hits[-1].dense
    rs.delete_index(did)
    assert not rs.index_exists(did) and rs.search([did], q, 3) == []


def test_multi_document_search_labels_each_hit_with_its_document():
    a, b = "a1" * 16, "b2" * 16
    rs.build_index(a, get_embedder().encode(["The seller is Alpha Traders."]))
    rs.build_index(b, get_embedder().encode(["The seller is Beta Supplies."]))
    q = get_embedder().encode(["Who is the seller?"])[0]
    hits = rs.search([a, b], q, 5)
    assert {h.document_id for h in hits} == {a, b}
    rs.delete_index(a); rs.delete_index(b)


def test_extractive_qa_returns_span_and_score():
    ctx = "The conference will be held in Alexandria on 14 March 2027 and is organised by the Delta Society."
    s = get_qa().answer("Where will the conference be held?", ctx)
    assert s and "Alexandria" in s.text and 0.1 < s.score <= 1.0 and ctx[s.start:s.end].strip() == s.text
    s2 = get_qa().answer("Who organises the conference?", ctx)
    assert "Delta" in s2.text


def test_qa_handles_long_context_with_sliding_window():
    filler = " ".join(f"Sentence number {i} talks about nothing important." for i in range(120))
    ctx = filler + " The warranty period of the engine is five years. " + filler
    s = get_qa().answer("What is the warranty period of the engine?", ctx)
    assert s and "five years" in s.text
