"""Run the sample claims through the real pipeline and score the result against the ground truth
in evaluation/expected.

    uv run python -m claimstack.evaluate            # recorded responses, no key needed
    uv run python -m claimstack.evaluate --check    # also exit 1 when a target is missed (CI)

Scores: document sorting, field accuracy, quote checks, what the checks caught, reconciliation
after review, cited answers, and unsupported figures reaching a draft (target 0).
"""

import argparse
import json
import sys
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from claimstack.answer import answer
from claimstack.draft import DraftBlocked, draft_package, missing_kinds
from claimstack.guard import claim_numbers, unsupported_figures
from claimstack.local import LocalFolder
from claimstack.models import NEEDS_REVIEW, TRUSTED, Check, ClaimFile
from claimstack.money import parse_amount
from claimstack.pipeline import Services, make_services, process_claim, status
from claimstack.placeholders import build
from claimstack.ports import ClaudeError
from claimstack.reconcile import reconcile
from claimstack.review import confirm, correct
from claimstack.search import SearchIndex
from claimstack.settings import ROOT, Settings, from_env
from claimstack.text import normalise, parse_date

EXPECTED = ROOT / "evaluation" / "expected"
RESULTS = ROOT / "evaluation"
INFERRED_FIELDS = {"location", "component", "damage_type", "lines"}
FIGURES = ("rcv", "recoverable", "non_recoverable", "acv", "deductible", "amount_due", "paid", "still_owed")
QUESTIONS = {
    "CLM-26-0871": ["What deductible applies to this claim?", "Which payments has the carrier made?"],
    "CLM-26-0944": ["Does the estimate include overhead and profit?", "What did the engineer find at the skylight?"],
    "CLM-26-1012": ["Has the policy deductible been confirmed?"],
}


def same(field: str, expected: str, actual: str) -> bool:
    if field.endswith("taken_at"):
        return expected == actual
    if (a := parse_amount(expected)) is not None and (b := parse_amount(actual)) is not None:
        return a == b
    if (a := parse_date(expected)) is not None:
        return a == parse_date(actual)
    return normalise(expected) == normalise(actual)


def simulate_review(claim: ClaimFile, truth: dict[str, dict[str, str]]) -> dict[str, int]:
    """A careful reviewer: confirms what the ground truth agrees with and corrects the rest."""
    done = {"confirmed": 0, "corrected": 0}
    for fact in list(claim.needs_review()):
        right = truth.get(fact.document_id, {}).get(fact.field)
        if right is None or same(fact.field, right, fact.value):
            confirm(claim, fact.id, "evaluation")
            done["confirmed"] += 1
        else:
            correct(claim, fact.id, "evaluation", right, quote=right if fact.field.endswith(".text") else None)
            done["corrected"] += 1
    return done


def score_fields(claim: ClaimFile, truth: dict[str, dict[str, str]]) -> dict[str, Any]:
    quoted = [0, 0]
    labels = [0, 0]
    wrong_but_verified, wrong_and_caught, misses = [], [], []
    for doc_id, fields in truth.items():
        facts = {f.field: f for f in claim.facts_of(doc_id)}
        for field, value in fields.items():
            bucket = labels if field in INFERRED_FIELDS else quoted
            bucket[1] += 1
            fact = facts.get(field)
            if fact and same(field, value, fact.value):
                bucket[0] += 1
                continue
            misses.append(f"{doc_id}/{field}")
            if fact and fact.check == Check.VERIFIED:
                wrong_but_verified.append(fact.id)
            elif fact:
                wrong_and_caught.append(fact.id)
    extracted = [f for f in claim.facts if f.method == "text_layer" or f.check in NEEDS_REVIEW]
    checks: dict[str, int] = {}
    for f in claim.facts:
        checks[f.check.value] = checks.get(f.check.value, 0) + 1
    return {"quoted_correct": quoted[0], "quoted_total": quoted[1], "labels_correct": labels[0],
            "labels_total": labels[1], "misses": misses, "wrong_but_verified": wrong_but_verified,
            "wrong_and_caught": wrong_and_caught, "checks": checks,
            "quotes_checked": len([f for f in extracted if f.method == "text_layer"]),
            "quotes_verified": len([f for f in extracted if f.method == "text_layer" and f.check == Check.VERIFIED])}


def score_claim(services: Services, index: SearchIndex, claim_number: str) -> dict[str, Any]:
    expected = json.loads((EXPECTED / f"{claim_number}.json").read_text(encoding="utf-8"))
    paths = LocalFolder(services.settings.samples_dir).files(claim_number)
    claim = process_claim(services, claim_number, paths)
    found_docs = {(d.id, d.kind.value) for d in claim.documents}
    want_docs = {(d["id"], d["kind"]) for d in expected["documents"]}
    fields = score_fields(claim, expected["facts"])
    state_before = status(claim, reconcile(claim))
    sent_to_review = len(claim.needs_review())
    reviewed = simulate_review(claim, expected["facts"])
    result = reconcile(claim)
    truth = expected["reconciliation"]
    figures = {}
    for name in FIGURES:
        want, got = truth.get(name), getattr(result, name)
        figures[name] = {"expected": want, "got": None if got is None else str(got),
                         "ok": (want is None and got is None) or (want is not None and got == Decimal(want))}
    index.add_claim(claim)
    answers = []
    for question in QUESTIONS.get(claim_number, []):
        try:
            reply = answer(services.claude, services.settings, index, claim_number, question)
        except ClaudeError as e:
            answers.append({"question": question, "error": str(e)})
            continue
        cited = [p for p in reply.parts if p.sources]
        answers.append({"question": question, "found": reply.found, "cited_parts": len(cited),
                        "sources": sum(len(p.sources) for p in reply.parts), "dropped": reply.dropped})
    drafting: dict[str, Any] = {"drafted": False}
    try:
        sections = draft_package(services.claude, services.settings, claim, result)
        known = claim_numbers(claim, build(claim, result))
        reaching = {s.kind: sorted(str(n) for n in unsupported_figures(s.text, known)) for s in sections if s.passed}
        caught = {s.kind: sorted(str(n) for n in unsupported_figures(s.text, known)) for s in sections if not s.passed}
        drafting = {"drafted": True, "passed": [s.kind for s in sections if s.passed],
                    "rejected": {s.kind: s.problems for s in sections if not s.passed},
                    "unsupported_reaching_reviewer": sum(len(v) for v in reaching.values()),
                    "unsupported_caught": caught}
    except DraftBlocked as e:
        drafting["blocked"] = str(e)
    return {
        "claim_number": claim_number,
        "documents": {"found": len(found_docs & want_docs), "expected": len(want_docs),
                      "unexpected": sorted(d for d, _ in found_docs - want_docs)},
        "fields": fields,
        "review": {"sent_to_reviewer": sent_to_review, **reviewed},
        "status_before_review": state_before,
        "status_after_review": status(claim, result),
        "reconciliation": {"figures": figures, "blocked": bool(result.blocks),
                           "blocked_as_expected": bool(result.blocks) == truth["blocked"], "blocks": result.blocks,
                           "warnings": result.warnings, "summary_matches": result.summary_matches},
        "supplements": {"expected": expected["supplements"], "found": [s.key for s in result.supplements]},
        "missing": {"expected": expected["missing"], "found": [k.value for k in missing_kinds(claim)]},
        "answers": answers,
        "drafting": drafting,
        "trusted_facts": len([f for f in claim.facts if f.check in TRUSTED]),
    }


def summarise(claims: list[dict[str, Any]], settings: Settings) -> dict[str, Any]:
    quoted = sum(c["fields"]["quoted_correct"] for c in claims), sum(c["fields"]["quoted_total"] for c in claims)
    labels = sum(c["fields"]["labels_correct"] for c in claims), sum(c["fields"]["labels_total"] for c in claims)
    checked = sum(c["fields"]["quotes_checked"] for c in claims)
    verified = sum(c["fields"]["quotes_verified"] for c in claims)
    figures_ok = sum(f["ok"] for c in claims for f in c["reconciliation"]["figures"].values())
    figures_total = sum(len(c["reconciliation"]["figures"]) for c in claims)
    cited = sum(a.get("sources", 0) for c in claims for a in c["answers"])
    return {
        "run": {"client": settings.claude, "model": settings.step("extract").model,
                "at": datetime.now(UTC).isoformat(timespec="seconds")},
        "documents_sorted": f"{sum(c['documents']['found'] for c in claims)}/"
                            f"{sum(c['documents']['expected'] for c in claims)}",
        "field_accuracy_quoted": f"{quoted[0]}/{quoted[1]}",
        "field_accuracy_photo_labels": f"{labels[0]}/{labels[1]}",
        "quotes_verified_on_text_layer": f"{verified}/{checked}",
        "wrong_values_passed_as_verified": sum(len(c["fields"]["wrong_but_verified"]) for c in claims),
        "wrong_values_caught": sum(len(c["fields"]["wrong_and_caught"]) for c in claims),
        "facts_sent_to_reviewer": sum(c["review"]["sent_to_reviewer"] for c in claims),
        "reconciliation_figures_after_review": f"{figures_ok}/{figures_total}",
        "blocked_as_expected": all(c["reconciliation"]["blocked_as_expected"] for c in claims),
        "answer_citations": cited,
        "answer_parts_dropped": sum(len(a.get("dropped", [])) for c in claims for a in c["answers"]),
        "unsupported_figures_reaching_reviewer": sum(c["drafting"].get("unsupported_reaching_reviewer", 0)
                                                     for c in claims),
        "draft_sections_rejected": sum(len(c["drafting"].get("rejected", {})) for c in claims),
    }


def markdown(summary: dict[str, Any], claims: list[dict[str, Any]]) -> str:
    lines = [
        "# Evaluation results", "",
        f"Client: {summary['run']['client']}, model {summary['run']['model']}, run {summary['run']['at']}.", "",
        "| Measure | Result |", "|---|---|",
        f"| Documents sorted and split correctly | {summary['documents_sorted']} |",
        f"| Quoted fields extracted correctly | {summary['field_accuracy_quoted']} |",
        f"| Photo labels correct | {summary['field_accuracy_photo_labels']} |",
        f"| Quotes verified on a text layer | {summary['quotes_verified_on_text_layer']} |",
        f"| Wrong values that passed as verified (target 0) | {summary['wrong_values_passed_as_verified']} |",
        f"| Wrong values caught by the checks | {summary['wrong_values_caught']} |",
        f"| Facts sent to a reviewer | {summary['facts_sent_to_reviewer']} |",
        f"| Reconciliation figures correct after review | {summary['reconciliation_figures_after_review']} |",
        f"| Packages blocked exactly when they should be | {'yes' if summary['blocked_as_expected'] else 'no'} |",
        f"| Citations in answers | {summary['answer_citations']} |",
        f"| Answer parts dropped for lack of a source | {summary['answer_parts_dropped']} |",
        (f"| Unsupported figures reaching a reviewer (target 0) | "
        f"{summary['unsupported_figures_reaching_reviewer']} |"),
        f"| Draft sections rejected by the guard | {summary['draft_sections_rejected']} |", "",
    ]
    for c in claims:
        r = c["reconciliation"]
        lines += [f"## {c['claim_number']}", "",
                  (f"- Fields: {c['fields']['quoted_correct']}/{c['fields']['quoted_total']} quoted correct; "
                  f"missed or wrong: {', '.join(c['fields']['misses']) or 'none'}."),
                  (f"- Sent to a reviewer: {c['review']['sent_to_reviewer']} facts "
                  f"({c['review']['confirmed']} confirmed, {c['review']['corrected']} corrected in the simulation)."),
                  "- Figures after review: " + ", ".join(
                      f"{name} {'ok' if f['ok'] else 'expected ' + str(f['expected']) + ', got ' + str(f['got'])}"
                      for name, f in r["figures"].items()) + ".",
                  f"- Blocked: {'yes' if r['blocked'] else 'no'}" + (f" ({'; '.join(r['blocks'])})" if r["blocks"]
                                                                     else "") + ".",
                  (f"- Supplements: expected {', '.join(c['supplements']['expected']) or 'none'}; found "
                  f"{', '.join(c['supplements']['found']) or 'none'}.")]
        d = c["drafting"]
        if d.get("drafted"):
            rejected = "; ".join(f"{k}: {' / '.join(v)}" for k, v in d["rejected"].items()) or "none"
            lines.append(f"- Draft: passed {', '.join(d['passed'])}; rejected {rejected}.")
        else:
            lines.append(f"- Draft: not drafted ({d.get('blocked', '')}).")
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="exit 1 when a target is missed")
    parser.add_argument("--out", type=Path, default=RESULTS, help="folder for results.md and results.json")
    args = parser.parse_args(argv)
    settings = from_env()
    services = make_services(settings)
    index = SearchIndex()
    reference = settings.reference_dir or ROOT / "samples" / "reference"
    index.add_reference(reference)
    claims = [score_claim(services, index, number) for number in sorted(QUESTIONS)]
    summary = summarise(claims, settings)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "results.json").write_text(json.dumps({"summary": summary, "claims": claims}, indent=2) + "\n",
                                           encoding="utf-8", newline="\n")
    (args.out / "results.md").write_text(markdown(summary, claims), encoding="utf-8", newline="\n")
    print(markdown(summary, claims).split("\n## ")[0])
    failed = summary["unsupported_figures_reaching_reviewer"] > 0 or summary["wrong_values_passed_as_verified"] > 0 \
        or not summary["blocked_as_expected"]
    return 1 if args.check and failed else 0


if __name__ == "__main__":
    sys.exit(main())
