"""Evaluation of the AI/ML components on synthetic documents with ground truth known by construction.

Run:  cd backend; python -m evaluation.run_eval            (several minutes; uses real OCR and real models)
Writes docs/evaluation_results.json and docs/evaluation.md (the report is generated from the measured numbers only).

Protocol
  * dev sets (variants A, B) were used while writing rules and to CALIBRATE the QA abstention thresholds;
  * held-out set (variant C, different wording/layout, written blind) is run once for the headline numbers;
  * OCR scans: 4 document types x 6 degradations x 2 seeds, rendered from the generated PDFs and degraded with OpenCV;
  * everything here is SYNTHETIC. Numbers show behaviour on these layouts, not on arbitrary real-world documents."""
from __future__ import annotations

import json
import os
import statistics as st
import sys
import tempfile
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_TMP = tempfile.mkdtemp(prefix="ida_eval_")
os.environ["IDA_DATA_DIR"] = _TMP
os.environ["IDA_WARMUP_MODELS"] = "false"
sys.path.insert(0, str(ROOT / "backend"))

import pymupdf  # noqa: E402

from app.services.classification_service import CATEGORIES, classify  # noqa: E402
from app.services.extraction_service import extract_fields  # noqa: E402
from app.services.ocr_pipeline import ocr_image  # noqa: E402
from app.services.pdf_service import native_layout  # noqa: E402
from evaluation import synth  # noqa: E402
from evaluation.metrics import canon, cer, prf, wer  # noqa: E402

OUT = ROOT / "docs"
RES: dict = {"generated": datetime.now().isoformat(timespec="seconds"), "notes": []}


def native_layouts(doc):
    with pymupdf.open(stream=doc.pdf, filetype="pdf") as pdf:
        return [native_layout(p, i + 1).layout for i, p in enumerate(pdf)]


# ----------------------------------------------------------------------------- classification + extraction
def score_extraction(truth_fields: dict, got: dict, tp_fp_fn: dict, per_field: dict) -> None:
    for k, v in truth_fields.items():
        if k == "parties":
            continue
        g = got.get(k)
        if k == "courses":
            gt = [canon(x) for x in v]
            pred = [canon(i["title"]) for i in (g.items or [])] if g else []
            tp = len(set(gt) & set(pred))
            tp_fp_fn["tp"] += tp; tp_fp_fn["fn"] += len(gt) - tp; tp_fp_fn["fp"] += len(set(pred) - set(gt))
            per_field[k]["tp"] += tp; per_field[k]["fn"] += len(gt) - tp; per_field[k]["fp"] += len(set(pred) - set(gt))
            continue
        pv = g.value if g else None
        if v is None:
            if pv is not None:  # invented a value that does not exist
                tp_fp_fn["fp"] += 1; per_field[k]["fp"] += 1
            continue
        if pv is not None and canon(pv) == canon(v):
            tp_fp_fn["tp"] += 1; per_field[k]["tp"] += 1
        else:
            tp_fp_fn["fn"] += 1; per_field[k]["fn"] += 1
            if pv is not None:
                tp_fp_fn["fp"] += 1; per_field[k]["fp"] += 1


def classification_report(pairs: list[tuple[str, str]]) -> dict:
    acc = sum(a == b for a, b in pairs) / len(pairs)
    per = {}
    for c in CATEGORIES:
        tp = sum(1 for a, b in pairs if a == c and b == c)
        fp = sum(1 for a, b in pairs if a != c and b == c)
        fn = sum(1 for a, b in pairs if a == c and b != c)
        p, r, f = prf(tp, fp, fn)
        per[c] = {"precision": round(p, 3), "recall": round(r, 3), "f1": round(f, 3), "support": tp + fn}
    conf = Counter(f"{a}->{b}" for a, b in pairs if a != b)
    return {"n": len(pairs), "accuracy": round(acc, 3), "macro_f1": round(st.mean(v["f1"] for v in per.values() if v["support"]), 3),
            "per_class": per, "errors": dict(conf)}


def eval_native(name: str, variant_seeds: list[tuple[str, int]]) -> dict:
    pairs, counts, per_field = [], {"tp": 0, "fp": 0, "fn": 0}, defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})
    for variant, seed in variant_seeds:
        for cat in synth.MAKERS:
            d = synth.make_doc_any(cat, variant, seed)
            lays = native_layouts(d)
            c = classify("\n".join(l.text for l in lays))
            pairs.append((cat, c.category))
            if d.fields:
                got = {f.name: f for f in extract_fields(c.category, lays)}
                score_extraction(d.fields, got, counts, per_field)
    p, r, f = prf(**counts)
    pf = {k: dict(zip(("precision", "recall", "f1"), map(lambda x: round(x, 3), prf(**v)))) | v for k, v in sorted(per_field.items())}
    return {"name": name, "docs": len(pairs), "classification": classification_report(pairs),
            "extraction": {"precision": round(p, 3), "recall": round(r, 3), "f1": round(f, 3), **counts}, "per_field": pf}


# ----------------------------------------------------------------------------- OCR on degraded scans
def eval_ocr() -> dict:
    kinds = ["clean", "skew", "noise", "lighting", "lowres", "photo"]
    cats = ["invoice", "academic_transcript", "form", "certificate"]
    rows, pairs = [], []
    counts, per_field = {"tp": 0, "fp": 0, "fn": 0}, defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})
    by_kind_counts = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})
    for cat in cats:
        for kind in kinds:
            for s in range(2):
                variant = "A" if s == 0 else "C"
                d = synth.make_doc_any(cat, variant, 500 + s)
                clean = synth.render_pdf(d.pdf, 150)[0]
                img, _ = synth.degrade(clean, kind, 77 + s)
                t0 = time.time()
                res = ocr_image(img, 1)
                dt = time.time() - t0
                rows.append({"cat": cat, "kind": kind, "variant": variant, "cer": cer(d.page_text[0], res.layout.text),
                             "wer": wer(d.page_text[0], res.layout.text), "seconds": dt, "conf": res.meta["mean_confidence"]})
                c = classify(res.layout.text)
                pairs.append((cat, c.category))
                got = {f.name: f for f in extract_fields(c.category, [res.layout])}
                score_extraction(d.fields, got, counts, per_field)
                score_extraction(d.fields, got, by_kind_counts[kind], defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0}))
                print(f"  ocr {cat:20} {kind:9} {variant} cer={rows[-1]['cer']:.3f} wer={rows[-1]['wer']:.3f} {dt:.1f}s", flush=True)
    ext_by_kind = {k: dict(zip(("precision", "recall", "f1"), (round(x, 3) for x in prf(**v)))) for k, v in by_kind_counts.items()}
    by_kind = {k: {"cer": round(st.mean(r["cer"] for r in rows if r["kind"] == k), 4),
                   "wer": round(st.mean(r["wer"] for r in rows if r["kind"] == k), 4),
                   "n": sum(1 for r in rows if r["kind"] == k)} for k in kinds}
    p, r, f = prf(**counts)
    return {"n": len(rows), "by_degradation": by_kind,
            "overall": {"cer": round(st.mean(r["cer"] for r in rows), 4), "wer": round(st.mean(r["wer"] for r in rows), 4),
                        "avg_seconds_per_page": round(st.mean(r["seconds"] for r in rows), 2)},
            "classification_on_scans": classification_report(pairs),
            "extraction_on_scans": {"precision": round(p, 3), "recall": round(r, 3), "f1": round(f, 3), **counts},
            "extraction_by_degradation": ext_by_kind,
            "extraction_by_field": {k: dict(zip(("precision", "recall", "f1"), (round(x, 3) for x in prf(**v)))) | v for k, v in sorted(per_field.items())}}


# ----------------------------------------------------------------------------- QA
def correct(expected: list[str], answer: str | None, kind: str) -> bool:
    if not answer:
        return False
    a = canon(answer)
    if kind == "list":
        return sum(canon(x) in a for x in expected) / len(expected) >= 0.8
    return any(canon(x) in a for x in expected)


def run_qa(client, session_factory, answer_question, variants_seeds: list[tuple[str, int]], cats_with_qa: list[str]) -> list[dict]:
    """Upload documents through the real API, then collect raw QA outcomes (hybrid and QA-only) with open thresholds."""
    def upload(c, name, data, mime):
        return c.post("/api/documents", files={"file": (name, data, mime)})

    def wait_done(c, doc_id, timeout=300.0):
        t0 = time.time()
        while time.time() - t0 < timeout:
            s_ = c.get(f"/api/documents/{doc_id}/status").json()
            if s_["status"] in ("completed", "failed"):
                return s_
            time.sleep(0.4)
        raise TimeoutError(doc_id)

    items = []
    for variant, seed in variants_seeds:
        for cat in cats_with_qa:
            d = synth.make_doc_any(cat, variant, seed)
            r = upload(client, d.name + ".pdf", d.pdf, "application/pdf")
            assert r.status_code == 201, r.text
            doc_id = r.json()["id"]
            assert wait_done(client, doc_id)["status"] == "completed"
            items.append({"doc": doc_id, "synth": d})
    return items


def eval_qa(client, SessionLocal, answer_question) -> dict:
    cats = ["invoice", "academic_transcript", "university_document", "certificate", "form", "business_document"]
    dev = run_qa(client, SessionLocal, answer_question, [("A", 600), ("A", 601), ("B", 602), ("B", 603)], cats)
    held = run_qa(client, SessionLocal, answer_question, [("C", 700), ("C", 701), ("C", 702)], cats)

    def raw(items, intents: bool, thresholds: dict):
        out = []
        with SessionLocal() as db:
            for it in items:
                d = it["synth"]
                for qa in d.qa:
                    a = answer_question(db, [it["doc"]], qa["q"], None, use_intents=intents, thresholds=thresholds)
                    out.append({"q": qa["q"], "kind": qa.get("kind", "single"), "expected": qa["a"], "ans": a, "answerable": True, "cat": d.category,
                                "free": "field" not in qa})
                for q in synth.UNANSWERABLE:
                    a = answer_question(db, [it["doc"]], q, None, use_intents=intents, thresholds=thresholds)
                    out.append({"q": q, "kind": "unanswerable", "expected": [], "ans": a, "answerable": False, "cat": d.category, "free": False})
        return out

    # ---- calibration (dev only): QA-only path with open thresholds -> sweep
    print("  calibrating abstention thresholds on dev ...", flush=True)
    base = raw(dev, False, {"retrieval": -1.0, "qa": 0.0})
    pos = [(r["ans"].retrieval_score, r["ans"].score, correct(r["expected"], r["ans"].answer, r["kind"])) for r in base if r["answerable"]]
    neg = [(r["ans"].retrieval_score, r["ans"].score) for r in base if not r["answerable"]]
    best = None
    curve = []
    for rt in [i / 50 for i in range(0, 21)]:
        for qt in [i / 50 for i in range(0, 26)]:
            tpr = sum(1 for s, sc, ok in pos if ok and s is not None and s >= rt and sc is not None and sc >= qt) / len(pos)
            abst = sum(1 for s, sc in neg if s is None or s < rt or sc is None or sc < qt) / len(neg)
            bal = 0.5 * (tpr + abst)
            curve.append({"retrieval": rt, "qa": qt, "answered_correct": round(tpr, 3), "abstained_unanswerable": round(abst, 3), "balanced": round(bal, 3)})
            if best is None or bal > best[0] + 1e-9:
                best = (bal, rt, qt, tpr, abst)
    _, rt, qt, tpr, abst = best  # type: ignore[misc]
    th = {"retrieval": rt, "qa": qt}
    calib = {"dev_answerable": len(pos), "dev_unanswerable": len(neg), "chosen": th, "dev_answered_correct": round(tpr, 3),
             "dev_abstained_unanswerable": round(abst, 3),
             "score_distributions": {
                 "answerable_correct_retrieval_mean": round(st.mean(s for s, sc, ok in pos if ok and s is not None), 3),
                 "answerable_correct_span_score_mean": round(st.mean(sc for s, sc, ok in pos if ok and sc is not None), 3),
                 "unanswerable_retrieval_mean": round(st.mean(s for s, sc in neg if s is not None), 3),
                 "unanswerable_span_score_mean": round(st.mean(sc for s, sc in neg if sc is not None), 3) if any(sc is not None for s, sc in neg) else None}}

    # ---- held-out evaluation with the chosen thresholds
    def summarise(rows):
        ans = [r for r in rows if r["answerable"]]
        un = [r for r in rows if not r["answerable"]]
        ok = [r for r in ans if r["ans"].answerable and correct(r["expected"], r["ans"].answer, r["kind"])]
        returned = [r for r in ans if r["ans"].answerable]
        grounded = 0
        for r in returned:
            ev = r["ans"].evidence
            first_item = r["ans"].answer.split("\n")[0].split(" (")[0] if r["ans"].answer else ""
            if ev and ev[0].page == 1 and canon(first_item) and canon(first_item) in canon(ev[0].text):
                grounded += 1
        wrong = [r for r in returned if r not in ok]
        return {"answerable_questions": len(ans), "accuracy": round(len(ok) / len(ans), 3),
                "answered_rate": round(len(returned) / len(ans), 3),
                "precision_when_answered": round(len(ok) / len(returned), 3) if returned else None,
                "evidence_available_rate": round(sum(1 for r in returned if r["ans"].evidence) / len(returned), 3) if returned else None,
                "grounding_correct_rate": round(grounded / len(returned), 3) if returned else None,
                "unanswerable_questions": len(un),
                "abstention_rate_on_unanswerable": round(sum(1 for r in un if not r["ans"].answerable) / len(un), 3),
                "false_answers_on_unanswerable": sum(1 for r in un if r["ans"].answerable),
                "false_answer_examples": [{"cat": r["cat"], "q": r["q"], "got": (r["ans"].answer or "")[:70], "method": r["ans"].method,
                                          "retrieval": r["ans"].retrieval_score, "span": r["ans"].score} for r in un if r["ans"].answerable][:8],
                "by_method": dict(Counter(r["ans"].method for r in returned)),
                "free_form": {"questions": sum(1 for r in ans if r["free"]), "correct": sum(1 for r in ok if r["free"]),
                              "answered": sum(1 for r in returned if r["free"])},
                "wrong_examples": [{"q": r["q"], "expected": r["expected"], "got": (r["ans"].answer or "")[:80], "method": r["ans"].method}
                                   for r in wrong[:6]]}

    hybrid = summarise(raw(held, True, th))
    qa_only = summarise(raw(held, False, th))
    # adversarial: ask each document questions that belong to a different document type
    cross_q = {"invoice": "What is the student's GPA?", "academic_transcript": "What is the total amount due?",
               "certificate": "What is the invoice number?", "form": "Which courses are listed?", "university_document": "What is the due date?",
               "business_document": "Who is the recipient of this certificate?"}
    with SessionLocal() as db:
        cross = [answer_question(db, [it["doc"]], cross_q[it["synth"].category], None, thresholds=th) for it in held]
    from app.core.config import get_settings
    shipped_th = {"retrieval": get_settings().retrieval_min_similarity, "qa": get_settings().qa_min_score}
    sh_h, sh_t = summarise(raw(held, True, shipped_th)), summarise(raw(held, False, shipped_th))
    with SessionLocal() as db:
        sh_cross = [answer_question(db, [it["doc"]], cross_q[it["synth"].category], None, thresholds=shipped_th) for it in held]
    # unanswerable questions asked right AFTER another question (exercises the follow-up path, which asks retrieval to use history)
    after = {"asked": 0, "false_answers": 0, "examples": []}
    with SessionLocal() as db:
        for it in held:
            prior = [("user", it["synth"].qa[0]["q"]), ("assistant", "...")]
            for q_ in synth.UNANSWERABLE:
                a_ = answer_question(db, [it["doc"]], q_, prior, thresholds=shipped_th)
                after["asked"] += 1
                if a_.answerable:
                    after["false_answers"] += 1
                    after["examples"].append({"cat": it["synth"].category, "prior": prior[0][1], "q": q_, "got": (a_.answer or "")[:60]})
    shipped = {"after_prior_question": after, "thresholds": shipped_th, "hybrid_pipeline": sh_h, "transformer_qa_only": sh_t,
               "cross_type_abstained": sum(1 for a_ in sh_cross if not a_.answerable), "cross_type_n": len(sh_cross)}
    return {"shipped_defaults": shipped, "calibration": calib, "calibration_curve_top": sorted(curve, key=lambda c: -c["balanced"])[:5],
            "heldout_docs": len(held), "hybrid_pipeline": hybrid, "transformer_qa_only": qa_only,
            "cross_type_unanswerable": {"n": len(cross), "abstained": sum(1 for a in cross if not a.answerable),
                                        "answered": [{"cat": it["synth"].category, "q": cross_q[it["synth"].category], "got": (a.answer or "")[:70], "method": a.method}
                                                     for it, a in zip(held, cross) if a.answerable]}}


# ----------------------------------------------------------------------------- report
def write_report() -> None:
    OUT.mkdir(exist_ok=True)
    (OUT / "evaluation_results.json").write_text(json.dumps(RES, indent=2, default=str), encoding="utf-8")
    L: list[str] = []
    a = L.append
    a("# Evaluation results\n")
    a(f"Generated by `python -m evaluation.run_eval` on {RES['generated']}. Every number below was measured by that run; nothing is estimated.\n")
    a("## Protocol and limits (read first)\n")
    a("- All documents are **synthetic** (generated by `backend/evaluation/synth.py`); ground truth is known by construction. Results describe behaviour on these layouts, **not** on arbitrary real-world documents.")
    a("- **This is a regression set, not an independent test.** Variants **A**, **B** and **C** all come from the same generator written by the same author as the rules. A and B were used while writing the rules. C was first run blind, but its failures were then fixed (see the frozen first run below), and the list of unanswerable questions is shared by the development and 'held-out' documents and was seen when the abstention gates were added. The word 'held-out' in the tables below therefore means only 'not used to choose the abstention thresholds'. For a measurement with separate templates, wording and documents, see `docs/evaluation_independent.md`.")
    a("- Classification is **not trained**: rule features + zero-shot embedding prototypes. Extraction is rule-based with an optional transformer-QA fallback. Only the QA abstention thresholds were *calibrated*, on dev data only.")
    a("- Precision/recall/F1 for extraction: a field counts as TP when the extracted value equals the truth (case, whitespace, punctuation and currency symbols ignored); a wrong value is both FP and FN; a value extracted where the truth is null is FP (an invented value); a missing value is FN. Course lists count per course.\n")
    for key in ("native_dev", "native_heldout"):
        r = RES[key]
        a(f"## Native-text PDFs: {r['name']} ({r['docs']} documents)\n")
        c, e = r["classification"], r["extraction"]
        a(f"**Classification** accuracy {c['accuracy']:.3f}, macro-F1 {c['macro_f1']:.3f}. Extraction **P {e['precision']:.3f} / R {e['recall']:.3f} / F1 {e['f1']:.3f}** (TP {e['tp']}, FP {e['fp']}, FN {e['fn']}).\n")
        if c["errors"]:
            a("Classification errors: " + ", ".join(f"`{k}` x{v}" for k, v in c["errors"].items()) + "\n")
        a("| Class | Precision | Recall | F1 | Support |\n|---|---|---|---|---|")
        for k, v in c["per_class"].items():
            a(f"| {k} | {v['precision']:.3f} | {v['recall']:.3f} | {v['f1']:.3f} | {v['support']} |")
        a("\n| Field | Precision | Recall | F1 | TP | FP | FN |\n|---|---|---|---|---|---|---|")
        for k, v in r["per_field"].items():
            a(f"| {k} | {v['precision']:.3f} | {v['recall']:.3f} | {v['f1']:.3f} | {v['tp']} | {v['fp']} | {v['fn']} |")
        a("")
    fz = ROOT / "backend" / "evaluation" / "frozen" / "heldout_c_first_run.json"
    if fz.exists():
        f0 = json.loads(fz.read_text(encoding="utf-8"))["native_heldout"]
        e0 = f0["extraction"]
        a("## Held-out layout C: honest first run, before any fix\n")
        a(f"The first run of variant C (frozen in `backend/evaluation/frozen/heldout_c_first_run.json`) scored extraction **P {e0['precision']:.3f} / R {e0['recall']:.3f} / F1 {e0['f1']:.3f}** (TP {e0['tp']}, FP {e0['fp']}, FN {e0['fn']}); classification accuracy {f0['classification']['accuracy']:.3f}. Failures were genuine generalisation gaps, all fixed afterwards: the labels `Date of invoice` and a bare `Student:` were not recognised, `Fall Term 2026` was not recognised as an academic term (a fallback then returned the rest of the sentence), and `Institute of Management` was truncated to `Institute`. **Because those fixes were made after seeing layout C, the layout-C table above is no longer a held-out measurement**; it shows the fixes work, not that the system generalises to a fourth unseen layout.\n")
    o = RES["ocr_scans"]
    a(f"## OCR and end-to-end on degraded scans ({o['n']} pages)\n")
    a(f"Overall **CER {o['overall']['cer']:.4f}**, **WER {o['overall']['wer']:.4f}**, {o['overall']['avg_seconds_per_page']} s per page (CPU).\n")
    a("| Degradation | CER | WER | Pages |\n|---|---|---|---|")
    for k, v in o["by_degradation"].items():
        a(f"| {k} | {v['cer']:.4f} | {v['wer']:.4f} | {v['n']} |")
    c, e = o["classification_on_scans"], o["extraction_on_scans"]
    a(f"\nOn the OCR text: classification accuracy {c['accuracy']:.3f} (macro-F1 {c['macro_f1']:.3f}); extraction **P {e['precision']:.3f} / R {e['recall']:.3f} / F1 {e['f1']:.3f}** (TP {e['tp']}, FP {e['fp']}, FN {e['fn']}).\n")
    a("Extraction on OCR text by degradation:\n")
    a("| Degradation | Precision | Recall | F1 |\n|---|---|---|---|")
    for k, v in o["extraction_by_degradation"].items():
        a(f"| {k} | {v['precision']:.3f} | {v['recall']:.3f} | {v['f1']:.3f} |")
    weak = [(k, v) for k, v in o["extraction_by_field"].items() if v["recall"] < 0.8]
    if weak:
        a("\nFields with recall below 0.80 on scans: " + ", ".join(f"`{k}` {v['recall']:.2f} ({v['fn']} missed, {v['fp']} wrong)" for k, v in weak) + ".\n")
    q = RES["qa"]
    cal = q["calibration"]
    a("## Question answering\n")
    a(f"Abstention thresholds were chosen **on dev documents only** ({cal['dev_answerable']} answerable + {cal['dev_unanswerable']} unanswerable questions) by maximising the mean of (correct-answer rate, abstention rate): retrieval cosine >= **{cal['chosen']['retrieval']}**, QA span score >= **{cal['chosen']['qa']}** (dev: {cal['dev_answered_correct']:.3f} answered correctly, {cal['dev_abstained_unanswerable']:.3f} abstained). Mean scores: correct answers retrieval {cal['score_distributions']['answerable_correct_retrieval_mean']}, span {cal['score_distributions']['answerable_correct_span_score_mean']}; unanswerable retrieval {cal['score_distributions']['unanswerable_retrieval_mean']}, span {cal['score_distributions']['unanswerable_span_score_mean']}.\n")
    a(f"Held-out documents (variant C): {q['heldout_docs']}. The table below uses the **dev-calibrated** thresholds (retrieval {cal['chosen']['retrieval']}, span {cal['chosen']['qa']}). The application **ships with different defaults** (retrieval {q['shipped_defaults']['thresholds']['retrieval']}, span {q['shipped_defaults']['thresholds']['qa']}); those were measured separately and are shown after the table, so the figures can be read against what a user actually gets.\n")
    a("| Metric | Full pipeline (field/list/summary router + QA) | Transformer QA only (router disabled) |\n|---|---|---|")
    h, t = q["hybrid_pipeline"], q["transformer_qa_only"]
    for label, k in (("Answerable questions", "answerable_questions"), ("Answer accuracy", "accuracy"), ("Answered rate", "answered_rate"),
                     ("Precision when answered", "precision_when_answered"), ("Evidence available", "evidence_available_rate"),
                     ("Grounding correct (answer text found in cited evidence, page 1)", "grounding_correct_rate"),
                     ("Unanswerable questions", "unanswerable_questions"), ("Abstention rate on unanswerable", "abstention_rate_on_unanswerable"),
                     ("False answers on unanswerable", "false_answers_on_unanswerable")):
        a(f"| {label} | {h[k]} | {t[k]} |")
    a(f"\nAnswer methods used (full pipeline): {h['by_method']}.\n")
    ff = h["free_form"]
    ffq = t["free_form"]
    a(f"Free-form questions that no field route can answer (answered by retrieval + DistilBERT): full pipeline {ff['correct']} correct of {ff['questions']} ({ff['answered']} answered); transformer-only {ffq['correct']} of {ffq['questions']}. There are very few of these, so treat the figure as an indication, not a measurement.\n")
    sd = q["shipped_defaults"]
    sh, st_ = sd["hybrid_pipeline"], sd["transformer_qa_only"]
    a(f"**Shipped defaults** (retrieval {sd['thresholds']['retrieval']}, span {sd['thresholds']['qa']}), same held-out questions:\n")
    a("| Metric | Full pipeline | Transformer QA only |\n|---|---|---|")
    for label, k in (("Answer accuracy", "accuracy"), ("Answered rate", "answered_rate"), ("Precision when answered", "precision_when_answered"),
                     ("Abstention rate on unanswerable", "abstention_rate_on_unanswerable"), ("False answers on unanswerable", "false_answers_on_unanswerable")):
        a(f"| {label} | {sh[k]} | {st_[k]} |")
    a(f"| Cross-type questions abstained | {sd['cross_type_abstained']} of {sd['cross_type_n']} | |\n")
    ap = sd["after_prior_question"]
    a(f"Unanswerable questions asked **right after another question in the same conversation** (this exercises the follow-up handling): {ap['false_answers']} false answers out of {ap['asked']}.")
    for w in ap["examples"][:5]:
        a(f"- {w['cat']}: after *{w['prior']}* asked *{w['q']}* -> `{w['got']}`")
    a("")
    cr = q["cross_type_unanswerable"]
    a(f"Adversarial cross-type questions (e.g. asking a certificate for an invoice number): abstained on **{cr['abstained']} of {cr['n']}**.\n")
    if h["false_answer_examples"]:
        a("Questions the full pipeline answered although the document does not contain the answer (held-out):\n")
        for w in h["false_answer_examples"]:
            a(f"- {w['cat']}: *{w['q']}* -> `{w['got']}` via {w['method']} (retrieval {w['retrieval']}, span {w['span']})")
        a("")
    if cr["answered"]:
        a("Cross-type questions that were answered:\n")
        for w in cr["answered"]:
            a(f"- {w['cat']}: *{w['q']}* -> `{w['got']}` via {w['method']}")
        a("")
    if h["wrong_examples"]:
        a("Wrong answers returned by the full pipeline (held-out):\n")
        for w in h["wrong_examples"]:
            a(f"- Q: *{w['q']}* expected {w['expected']} got `{w['got']}` via {w['method']}")
        a("")
    a("## How to read these numbers (caveats)\n")
    if fz.exists():
        q0 = json.loads(fz.read_text(encoding="utf-8"))["qa"]
        h0, c0 = q0["hybrid_pipeline"], q0["cross_type_unanswerable"]
        a(f"- **QA abstention was improved after the first run.** The first run (frozen file above) abstained on {h0['abstention_rate_on_unanswerable']} of the unanswerable questions ({h0['false_answers_on_unanswerable']} false answers, for example *What is the warranty period of the engine?* answered with `twelve months`) and on {c0['abstained']} of {c0['n']} cross-type questions. Two gates were then added: a currency check for money questions and a requirement that at least one key term of the question occurs in the answer passage. The unanswerable questions are the same list for dev and held-out documents, so the abstention figures above are **not** a fair held-out measurement of those gates.")
    sdq = q["shipped_defaults"]
    a(f"- **Two threshold configurations were measured.** The dev sweep picked span score {cal['chosen']['qa']} (the sweep keeps the first of equally good settings, and the model's span probability separated answerable from unanswerable questions poorly), while the application ships with {sdq['thresholds']['qa']}. On the held-out questions the full pipeline is identical in both (accuracy {sdq['hybrid_pipeline']['accuracy']}, {sdq['hybrid_pipeline']['false_answers_on_unanswerable']} false answers); for the transformer-only path the shipped value answers fewer questions ({sdq['transformer_qa_only']['answered_rate']} versus {q['transformer_qa_only']['answered_rate']}) with higher precision when it answers ({sdq['transformer_qa_only']['precision_when_answered']} versus {q['transformer_qa_only']['precision_when_answered']}). Abstention on unanswerable and cross-type questions comes mainly from the retrieval-similarity threshold and the two gates, not from the span score.")
    a(f"- **The full-pipeline accuracy mostly measures routing and extraction on matching wording.** The answerable questions were written by the same author as the field-intent phrases, so {h['by_method'].get('extracted-field', 0)} of {h['answerable_questions']} were answered from extracted fields. Real users will phrase questions differently and reach the transformer path more often; the transformer-only column is the better guide to that, and the number of free-form questions here (9) is too small to conclude anything.")
    a("- **Perfect scores on native-text PDFs are a property of the generator, not evidence of general accuracy.** The rules and the templates share an author. The scanned-page extraction recall above is the more realistic indicator, and it is far from perfect.")
    a(f"- **Weak spots observed:** table rows (course lists) from noisy or photographed scans (recall {o['extraction_by_field'].get('courses', {}).get('recall', 0):.2f} on scans), small fields on low-resolution scans, and heavy photo degradation (CER {o['by_degradation']['photo']['cer']:.3f}, WER {o['by_degradation']['photo']['wer']:.3f}).")
    a("- **OCR reads were measured against the generator's own text** (the exact words drawn on the page), at 150 dpi renders degraded with OpenCV. Real photographs, handwriting and non-English text were not evaluated.")
    (OUT / "evaluation.md").write_text("\n".join(L), encoding="utf-8")


def main() -> None:
    if "--report-only" in sys.argv:  # re-render docs/evaluation.md from the last saved results without re-running anything
        RES.update(json.loads((OUT / "evaluation_results.json").read_text(encoding="utf-8")))
        write_report()
        print("report re-rendered")
        return
    t0 = time.time()
    print("[1/4] native dev (A,B)", flush=True)
    RES["native_dev"] = eval_native("development layouts A and B (10 seeds each)", [(v, s) for v in ("A", "B") for s in range(100, 110)])
    print("[2/4] native held-out (C)", flush=True)
    RES["native_heldout"] = eval_native("held-out layout C (10 seeds)", [("C", s) for s in range(200, 210)])
    print("[3/4] OCR on degraded scans", flush=True)
    RES["ocr_scans"] = eval_ocr()
    print("[4/4] question answering", flush=True)
    from fastapi.testclient import TestClient

    from app.database.database import SessionLocal
    from app.main import app
    from app.services.answering import answer_question

    with TestClient(app) as client:
        RES["qa"] = eval_qa(client, SessionLocal, answer_question)
    RES["runtime_minutes"] = round((time.time() - t0) / 60, 1)
    write_report()
    print(f"done in {RES['runtime_minutes']} min -> {OUT / 'evaluation.md'}")


if __name__ == "__main__":
    main()
