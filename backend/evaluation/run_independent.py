"""Runs the independent evaluation set (evaluation/independent_set.py) through the real pipeline and the real API.

    cd backend; PYTHONPATH=. python -m evaluation.run_independent

Protocol (fixed before running; nothing here may be tuned against the results):
  * the application runs with its SHIPPED defaults (retrieval and span thresholds are not changed);
  * every question is asked on a cleared chat, so earlier questions cannot influence later ones;
  * classification, extraction, answering, citation and abstention are scored separately;
  * results are written to docs/evaluation_independent.{json,md}; the first run of a code state is also frozen in
    evaluation/frozen/independent_first_run.json. Any fix made after seeing a run means later numbers are no longer independent.
Everything is synthetic and small; the report states the exact sample sizes."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
os.environ["IDA_DATA_DIR"] = tempfile.mkdtemp(prefix="ida_indep_")
os.environ["IDA_WARMUP_MODELS"] = "false"
os.environ["IDA_AUTO_MIGRATE"] = "true"
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from evaluation import independent_set as iset  # noqa: E402
from evaluation import synth  # noqa: E402
from evaluation.metrics import canon, prf  # noqa: E402

OUT = ROOT / "docs"
CATS = ["invoice", "form", "university_document", "academic_transcript", "certificate", "business_document", "other"]


def build_pdf(spec: dict) -> bytes:
    pdf = iset.render(spec["pages"])
    if spec["source"].startswith("scan:"):
        kind = spec["source"].split(":", 1)[1]
        imgs = [synth.degrade(im, kind, 91 + i)[0] for i, im in enumerate(synth.render_pdf(pdf, 150))]
        return synth.image_only_pdf(imgs)
    return pdf


def wait(client, doc_id: str, timeout: float = 600.0) -> dict:
    t0 = time.time()
    while time.time() - t0 < timeout:
        s = client.get(f"/api/documents/{doc_id}/status").json()
        if s["status"] in ("completed", "failed"):
            return s
        time.sleep(0.5)
    raise TimeoutError(doc_id)


def ask(client, doc_id: str, q: str) -> dict:
    client.delete(f"/api/documents/{doc_id}/chat")
    return client.post(f"/api/documents/{doc_id}/ask", json={"question": q}).json()["assistant_message"]


def score_fields(spec: dict, fields: dict, acc: dict) -> list[dict]:
    rows = []
    for name, truth in spec["fields"].items():
        g = fields.get(name)
        if name == "courses":
            gt = {canon(x) for x in truth}
            pred = {canon(i.get("title")) for i in (g["items"] or [])} if g and g["items"] else set()
            tp, fn, fp = len(gt & pred), len(gt - pred), len(pred - gt)
            for k, v in (("tp", tp), ("fn", fn), ("fp", fp)):
                acc[name][k] += v
            rows.append({"field": name, "outcome": "partial" if fn or fp else "correct", "state": g["state"] if g else "missing"})
            continue
        pv = g["value"] if g else None
        if pv is not None and canon(pv) == canon(truth):
            acc[name]["tp"] += 1
            outcome = "correct"
        elif pv is None:
            acc[name]["fn"] += 1
            outcome = "missing"
        else:
            acc[name]["fn"] += 1
            acc[name]["fp"] += 1
            outcome = "wrong"
        rows.append({"field": name, "outcome": outcome, "state": g["state"] if g else "missing", "got": pv, "want": truth,
                     "heuristic_confidence": g["confidence"] if g else None})
    return rows


def prf_dict(c: dict) -> dict:
    p, r, f = prf(c["tp"], c["fp"], c["fn"])
    return {"precision": round(p, 3), "recall": round(r, 3), "f1": round(f, 3), **c}


def main() -> None:
    from app.main import app

    t_start = time.time()
    specs = iset.documents()
    res: dict = {"generated": datetime.now().isoformat(timespec="seconds"), "documents": len(specs), "per_document": []}
    cls_pairs: list[tuple[str, str, str, str]] = []
    f_all = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})
    f_src = defaultdict(lambda: defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0}))
    f_cat = defaultdict(lambda: defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0}))
    f_rows: list[dict] = []
    qa_rows: list[dict] = []

    with TestClient(app) as client:
        for spec in specs:
            src = "scan" if spec["source"].startswith("scan") else "native"
            print(f"[{spec['id']}] {spec['category']} {spec['source']}", flush=True)
            r = client.post("/api/documents", files={"file": (spec["id"] + ".pdf", build_pdf(spec), "application/pdf")})
            assert r.status_code == 201, r.text
            did = r.json()["id"]
            st = wait(client, did)
            if st["status"] != "completed":
                res["per_document"].append({"id": spec["id"], "status": "failed", "error": st.get("error_message")})
                cls_pairs.append((spec["category"], "FAILED", spec["id"], src))
                continue
            doc = client.get(f"/api/documents/{did}").json()
            fields = {f["name"]: f for f in client.get(f"/api/documents/{did}/fields").json()}
            cls_pairs.append((spec["category"], doc["document_type"], spec["id"], src))
            rows = score_fields(spec, fields, f_all)
            score_fields(spec, fields, f_src[src])
            score_fields(spec, fields, f_cat[spec["category"]])
            for x in rows:
                x.update(doc=spec["id"], category=spec["category"], source=src)
            f_rows += rows
            res["per_document"].append({"id": spec["id"], "category": spec["category"], "source": src, "predicted_type": doc["document_type"],
                                        "classification_status": (doc.get("classification_detail") or {}).get("status"),
                                        "ocr_confidence": doc["ocr_confidence"], "pages": doc["page_count"]})

            def record(kind: str, q: str, exp=None, page=None, tag=None) -> None:
                a = ask(client, did, q)
                m = a["meta"] or {}
                answered = bool(m.get("answerable"))
                row = {"doc": spec["id"], "category": spec["category"], "source": src, "kind": kind, "tag": tag, "q": q,
                       "answered": answered, "method": m.get("method"), "abstain_code": m.get("abstain_code"),
                       "clarified": m.get("method") == "clarification", "answer": a["content"] if answered else None}
                if kind == "answerable":
                    ans = canon(a["content"]) if answered else ""
                    row["correct"] = answered and any(canon(e) in ans for e in exp)
                    ev = (a["sources"] or [None])[0] if answered else None
                    row["citation_supports_answer"] = bool(ev and any(canon(e) in canon(ev["text"]) for e in exp))
                    row["citation_page_correct"] = bool(ev and ev["page"] == page)
                    row["citation_correct"] = row["citation_supports_answer"] and row["citation_page_correct"]
                    row["has_highlight_boxes"] = bool(ev and ev.get("boxes"))
                qa_rows.append(row)

            for qa in spec["qa"]:
                record("answerable", qa["q"], qa["a"], qa["page"], qa["tag"])
            for q in spec["unanswerable"]:
                record("unanswerable", q)
            record("cross_type", iset.CROSS[spec["category"]])
            for q in spec["ambiguous"]:
                record("ambiguous", q)

    # ---- classification
    n = len(cls_pairs)
    correct = sum(a == b for a, b, _, _ in cls_pairs)
    per = {}
    for c in CATS:
        tp = sum(1 for a, b, _, _ in cls_pairs if a == c and b == c)
        fp = sum(1 for a, b, _, _ in cls_pairs if a != c and b == c)
        fn = sum(1 for a, b, _, _ in cls_pairs if a == c and b != c)
        if tp + fn:
            p, r, f = prf(tp, fp, fn)
            per[c] = {"precision": round(p, 3), "recall": round(r, 3), "f1": round(f, 3), "support": tp + fn}
    res["classification_summary"] = {
        "n": n, "accuracy": round(correct / n, 3), "per_class": per,
        "confusion": dict(Counter(f"{a}->{b}" for a, b, _, _ in cls_pairs if a != b)),
        "accuracy_by_source": {s: round(sum(a == b for a, b, _, x in cls_pairs if x == s) / max(1, sum(1 for *_, x in cls_pairs if x == s)), 3)
                               for s in ("native", "scan")},
        "uncertain_or_abstained": sum(1 for d in res["per_document"] if d.get("classification_status") in ("uncertain", "abstained")),
    }

    # ---- extraction
    ex = prf_dict({k: sum(v[k] for v in f_all.values()) for k in ("tp", "fp", "fn")})
    wrong = [r for r in f_rows if r["outcome"] == "wrong"]
    res["extraction_summary"] = {
        "overall": ex, "per_field": {k: prf_dict(v) for k, v in sorted(f_all.items())},
        "by_source": {s: prf_dict({k: sum(v[k] for v in d.values()) for k in ("tp", "fp", "fn")}) for s, d in f_src.items()},
        "by_document_type": {c: prf_dict({k: sum(v[k] for v in d.values()) for k in ("tp", "fp", "fn")}) for c, d in f_cat.items()},
        "wrong_values": len(wrong), "wrong_values_flagged_for_review": sum(1 for r in wrong if r["state"] in ("low_quality", "ambiguous")),
        "wrong_examples": [{k: r.get(k) for k in ("doc", "field", "got", "want", "state", "heuristic_confidence")} for r in wrong][:15],
        "missed_examples": [{k: r.get(k) for k in ("doc", "field", "want")} for r in f_rows if r["outcome"] == "missing"][:15],
    }

    # ---- QA (answering, correctness, citation, abstention and coverage are separate numbers)
    def rate(a: int, b: int) -> float | None:
        return round(a / b, 3) if b else None

    ans_rows = [r for r in qa_rows if r["kind"] == "answerable"]
    neg_rows = [r for r in qa_rows if r["kind"] in ("unanswerable", "cross_type")]
    amb_rows = [r for r in qa_rows if r["kind"] == "ambiguous"]
    answered = [r for r in ans_rows if r["answered"]]

    def block(rows: list[dict]) -> dict:
        ans = [r for r in rows if r["answered"]]
        return {"questions": len(rows), "answered": len(ans), "coverage": rate(len(ans), len(rows)),
                "correct": sum(r["correct"] for r in rows), "accuracy": rate(sum(r["correct"] for r in rows), len(rows)),
                "precision_when_answered": rate(sum(r["correct"] for r in ans), len(ans)),
                "citation_correct": sum(r["citation_correct"] for r in ans)}

    res["qa_summary"] = {
        "answerable": block(ans_rows),
        "citation_correct_rate_of_answered": rate(sum(r["citation_correct"] for r in answered), len(answered)),
        "citation_has_highlight_boxes_rate": rate(sum(r["has_highlight_boxes"] for r in answered), len(answered)),
        "by_source": {s: block([r for r in ans_rows if r["source"] == s]) for s in ("native", "scan")},
        "by_document_type": {c: block([r for r in ans_rows if r["category"] == c]) for c in CATS if any(r["category"] == c for r in ans_rows)},
        "by_wording": {t: block([r for r in ans_rows if r["tag"] == t]) for t in sorted({r["tag"] for r in ans_rows})},
        "by_method": dict(Counter(r["method"] for r in answered)),
        "unanswerable_and_cross_type": {
            "questions": len(neg_rows), "correctly_declined": sum(not r["answered"] for r in neg_rows),
            "false_answers": sum(r["answered"] for r in neg_rows),
            "false_answer_examples": [{"doc": r["doc"], "q": r["q"], "answer": r["answer"], "method": r["method"]} for r in neg_rows if r["answered"]],
            "decline_reasons": dict(Counter(r["abstain_code"] for r in neg_rows if not r["answered"]))},
        "ambiguous": {"questions": len(amb_rows), "asked_for_clarification": sum(r["clarified"] for r in amb_rows),
                      "answered_anyway": sum(r["answered"] for r in amb_rows)},
        "declined_answerable": [{"doc": r["doc"], "q": r["q"], "reason": r["abstain_code"]} for r in ans_rows if not r["answered"]],
        "wrong_answers": [{"doc": r["doc"], "q": r["q"], "answer": r["answer"], "method": r["method"]} for r in answered if not r["correct"]],
        "thresholds": "application defaults (not tuned on this set)",
    }
    res["runtime_minutes"] = round((time.time() - t_start) / 60, 1)
    res["notes"] = ["Synthetic documents written by the same author as the code: independent templates and wording, not independent authorship.",
                    "Sample sizes are small; differences of a few points are noise.",
                    "QA correctness means the expected text is inside the answer; it was not judged by a person."]

    OUT.mkdir(exist_ok=True)
    (OUT / "evaluation_independent.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    fz = ROOT / "backend" / "evaluation" / "frozen" / "independent_first_run.json"
    if not fz.exists():
        fz.write_text(json.dumps(res, indent=1), encoding="utf-8")
        print("froze first run:", fz.name)
    write_md(res)
    print(json.dumps({"classification": res["classification_summary"]["accuracy"], "extraction_f1": ex["f1"],
                      "qa": res["qa_summary"]["answerable"], "negatives": res["qa_summary"]["unanswerable_and_cross_type"]["false_answers"]}, indent=1))


def write_md(r: dict) -> None:
    c, e, q = r["classification_summary"], r["extraction_summary"], r["qa_summary"]
    L: list[str] = []
    a = L.append
    a("# Independent evaluation\n")
    a(f"Generated {r['generated']} by `python -m evaluation.run_independent`. {r['documents']} documents "
      f"({sum(1 for d in r['per_document'] if d.get('source') == 'scan')} degraded scans, the rest native PDFs), written as a separate set "
      "with its own organisations, labels, layouts and sentences. Details and limits: `backend/evaluation/independent_set.py`.\n")
    a("**Read this first.** The set is synthetic and was written by the same author as the code, so it is independent in templates and "
      "wording, not in authorship. It is small; differences of a few points are noise. The application ran with its shipped thresholds and "
      "nothing was tuned on this set. The first run is frozen in `backend/evaluation/frozen/independent_first_run.json`; if code was "
      "changed after seeing a run, later numbers are no longer independent. No accuracy claim about real-world documents follows from it.\n")
    fz = ROOT / "backend" / "evaluation" / "frozen" / "independent_first_run.json"
    if fz.exists():
        f0 = json.loads(fz.read_text(encoding="utf-8"))
        if f0.get("generated") != r["generated"]:
            q0, q1 = f0["qa_summary"], r["qa_summary"]
            a("## First run (frozen) versus this run\n")
            a("The first run found real defects, which were then fixed in the code: an embedding-matched question was answered from a field "
              "without the document text agreeing with it, a wrong passage could be preferred over the one that shares the question's words, "
              "spans were cut inside numbers (`5,494` for `5,494.80`), number words (`ninety days`, `four`) failed the quantity check, spans "
              "running across table cells were accepted, and the intents for `amount payable` and certificate numbers were missing. "
              "**Because those fixes were made after seeing the first run, this run is no longer an independent measurement**; it shows the fixes work "
              "on the documents that exposed them, not that the system generalises. The first-run figures are the independent ones.\n")
            a("| Measure | First run (independent) | After fixes (not independent) |\n|---|---|---|")
            a(f"| Classification accuracy | {f0['classification_summary']['accuracy']} | {r['classification_summary']['accuracy']} |")
            a(f"| Extraction F1 (precision / recall) | {f0['extraction_summary']['overall']['f1']} ({f0['extraction_summary']['overall']['precision']} / {f0['extraction_summary']['overall']['recall']}) | {r['extraction_summary']['overall']['f1']} ({r['extraction_summary']['overall']['precision']} / {r['extraction_summary']['overall']['recall']}) |")
            a(f"| Answerable: coverage / accuracy / precision when answered | {q0['answerable']['coverage']} / {q0['answerable']['accuracy']} / {q0['answerable']['precision_when_answered']} | {q1['answerable']['coverage']} / {q1['answerable']['accuracy']} / {q1['answerable']['precision_when_answered']} |")
            a(f"| False answers on absent-field and cross-type questions | {q0['unanswerable_and_cross_type']['false_answers']} of {q0['unanswerable_and_cross_type']['questions']} | {q1['unanswerable_and_cross_type']['false_answers']} of {q1['unanswerable_and_cross_type']['questions']} |")
            a(f"| Citation correct (of answered) | {q0['citation_correct_rate_of_answered']} | {q1['citation_correct_rate_of_answered']} |\n")
    a("## Classification\n")
    a(f"{c['n']} documents, accuracy **{c['accuracy']}** (native {c['accuracy_by_source']['native']}, scans {c['accuracy_by_source']['scan']}); "
      f"{c['uncertain_or_abstained']} flagged uncertain or abstained. Confusions: {c['confusion'] or 'none'}.\n")
    a("| Type | Precision | Recall | F1 | Support |\n|---|---|---|---|---|")
    for k, v in c["per_class"].items():
        a(f"| {k} | {v['precision']} | {v['recall']} | {v['f1']} | {v['support']} |")
    a("\n## Field extraction\n")
    o = e["overall"]
    a(f"Overall precision {o['precision']}, recall {o['recall']}, F1 {o['f1']} (TP {o['tp']}, FP {o['fp']}, FN {o['fn']}). "
      f"Wrong values: {e['wrong_values']}, of which {e['wrong_values_flagged_for_review']} were flagged low-quality or ambiguous.\n")
    a("| Slice | Precision | Recall | F1 | TP | FP | FN |\n|---|---|---|---|---|---|---|")
    for title, d in (("source", e["by_source"]), ("type", e["by_document_type"]), ("field", e["per_field"])):
        for k, v in d.items():
            a(f"| {title}: {k} | {v['precision']} | {v['recall']} | {v['f1']} | {v['tp']} | {v['fp']} | {v['fn']} |")
    if e["wrong_examples"]:
        a("\nWrong values:\n")
        for x in e["wrong_examples"]:
            a(f"- {x['doc']} / {x['field']}: got `{x['got']}`, wanted `{x['want']}` (state {x['state']})")
    if e["missed_examples"]:
        a("\nMissed fields:\n")
        for x in e["missed_examples"]:
            a(f"- {x['doc']} / {x['field']}: wanted `{x['want']}`")
    a("\n## Assistant\n")
    ab = q["answerable"]
    a(f"Answerable questions: {ab['questions']}. **Coverage** (answered) {ab['coverage']}; **accuracy** over all questions {ab['accuracy']}; "
      f"**precision when answered** {ab['precision_when_answered']}; **citation correct** (cited text contains the answer and the page is right) "
      f"for {q['citation_correct_rate_of_answered']} of answered; answers with highlight boxes {q['citation_has_highlight_boxes_rate']}. "
      "'Correct' means the expected text appears in the answer; no person judged it.\n")
    a("| Slice | Questions | Coverage | Accuracy | Precision when answered |\n|---|---|---|---|---|")
    for title, d in (("source", q["by_source"]), ("type", q["by_document_type"]), ("wording", q["by_wording"])):
        for k, v in d.items():
            a(f"| {title}: {k} | {v['questions']} | {v['coverage']} | {v['accuracy']} | {v['precision_when_answered']} |")
    a(f"\nAnswers by route: {q['by_method']}.\n")
    n = q["unanswerable_and_cross_type"]
    a(f"Absent-field and cross-type questions: {n['questions']}, correctly declined {n['correctly_declined']}, **false answers {n['false_answers']}**. "
      f"Decline reasons: {n['decline_reasons']}.\n")
    for x in n["false_answer_examples"]:
        a(f"- false answer in {x['doc']}: *{x['q']}* -> `{x['answer']}` ({x['method']})")
    am = q["ambiguous"]
    a(f"\nAmbiguous questions: {am['questions']}, asked for clarification {am['asked_for_clarification']}, answered anyway {am['answered_anyway']}.\n")
    if q["declined_answerable"]:
        a("Answerable questions that were declined:\n")
        for x in q["declined_answerable"]:
            a(f"- {x['doc']}: *{x['q']}* ({x['reason']})")
    if q["wrong_answers"]:
        a("\nWrong answers:\n")
        for x in q["wrong_answers"]:
            a(f"- {x['doc']}: *{x['q']}* -> `{x['answer']}` ({x['method']})")
    a(f"\nRuntime {r['runtime_minutes']} minutes.\n")
    (OUT / "evaluation_independent.md").write_text("\n".join(L), encoding="utf-8")


if __name__ == "__main__":
    main()
